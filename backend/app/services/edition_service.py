"""Daily edition lifecycle: load-or-generate once per day, cache, regenerate on request, degrade gracefully."""
import asyncio
import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.cache import edition_key, get_cache
from app.news import geo
from app.core.config import get_settings
from app.core.logging import log_event
from app.models.activity import DailyEdition, EditionStory, Section
from app.models.article import Article
from app.models.base import as_utc
from app.models.user import User
from app.personalization.composer import BUDGETS, VALID_BUDGETS
from app.repositories import article_repo
from app.schemas.edition import EditionOut, SectionOut, StoryOut, WhatChanged
from app.schemas.news import ArticleBrief
from app.services import edition_copy, explain
from app.services import edition_planner as planner
from app.services.edition_planner import NoArticlesError, Planned, plan_edition

logger = logging.getLogger(__name__)

SECTION_ORDER = [Section.MAIN_STORY, Section.YOUR_INTERESTS, Section.WHAT_CHANGED, Section.QUICK_READS, Section.BEYOND_YOUR_BUBBLE]
SECTION_TITLES = {
    Section.MAIN_STORY: "The Main Story",
    Section.YOUR_INTERESTS: "Your Interests",
    Section.WHAT_CHANGED: "What Changed Today",
    Section.QUICK_READS: "Quick Reads",
    Section.BEYOND_YOUR_BUBBLE: "Beyond Your Bubble",
}
FALLBACK_NOTICE = "We couldn't generate your personalized edition right now. Here are today's latest stories instead."
def _place_name(user: User) -> str | None:
    """'Tamil Nadu', 'India' ... or None when the reader has no country filter."""
    if not geo.is_country(user.country):
        return None
    if geo.is_region(user.country, user.region):
        return geo.region_name(str(user.country), str(user.region))
    return geo.COUNTRIES[str(user.country)].name


EMPTY_NOTICE = "There are no stories yet. Fresh news is on its way — check back shortly."
FALLBACK_RETRY_AFTER = timedelta(minutes=5)


def edition_today() -> date:
    return datetime.now(ZoneInfo(get_settings().edition_timezone)).date()


def normalize_budget(user: User, budget: int | None) -> int:
    b = budget or user.default_reading_budget or 10
    return b if b in VALID_BUDGETS else 10


async def _find(db: AsyncSession, user_id: uuid.UUID, day: date, budget: int) -> DailyEdition | None:
    return (await db.execute(
        select(DailyEdition).where(DailyEdition.user_id == user_id, DailyEdition.edition_date == day, DailyEdition.reading_budget == budget)
    )).scalar_one_or_none()


async def serialize(db: AsyncSession, edition: DailyEdition) -> EditionOut:
    stories = (await db.execute(
        select(EditionStory).where(EditionStory.edition_id == edition.id).order_by(EditionStory.position)
    )).scalars().all()
    related_ids = {uuid.UUID(r) for st in stories for r in (st.related_article_ids or [])}
    arts = await article_repo.get_many(db, list({st.article_id for st in stories} | related_ids))
    grouped: dict[Section, list[StoryOut]] = {}
    for st in stories:
        art = arts.get(st.article_id)
        if art is None:
            continue
        wc = WhatChanged(**st.what_changed) if st.what_changed else None
        grouped.setdefault(st.section, []).append(StoryOut(
            id=st.id, section=st.section.value, position=st.position, story_type=st.story_type, summary=st.summary, summary_source=st.summary_source,
            why_it_matters=st.why_it_matters or None, why_recommended=st.why_recommended, reasons=st.reasons or [],
            what_changed=wc, article=ArticleBrief.model_validate(art),
            related=[ArticleBrief.model_validate(arts[uuid.UUID(r)]) for r in (st.related_article_ids or []) if uuid.UUID(r) in arts],
        ))
    sections = [SectionOut(section=s.value, title=SECTION_TITLES[s], stories=grouped[s]) for s in SECTION_ORDER if s in grouped]
    return EditionOut(
        id=edition.id, edition_date=edition.edition_date, reading_budget=edition.reading_budget,
        generated_at=as_utc(edition.generated_at), version=edition.version, is_fallback=edition.is_fallback,
        scope=edition.scope or "", notice=edition.notice, story_count=sum(len(s.stories) for s in sections), sections=sections,
    )


async def _no_phrasing() -> dict[str, str]:
    return {}


async def _persist(db: AsyncSession, user: User, day: date, budget: int, plan: list[Planned], version: int, *, fallback: bool, notice: str | None) -> DailyEdition:
    cfg = BUDGETS[budget]
    inputs = [
        edition_copy.StoryInput(
            str(p.article.id), p.article.title, p.article.description, p.article.content, p.article.source_name,
            as_utc(p.article.published_at).isoformat(),
            cfg.main_sentences if p.section == Section.MAIN_STORY else (1 if p.section == Section.QUICK_READS else cfg.summary_sentences),
        ) for p in plan
    ]
    changed_inputs = [(p, _ready(p.change) if p.change else edition_copy.what_changed_for(
        _as_dict(p.previous), _as_dict(p.article))) for p in plan if p.section == Section.WHAT_CHANGED and p.previous]

    summaries_t = edition_copy.write_summaries(inputs, use_llm=not fallback)
    phrase_t = _no_phrasing() if fallback else edition_copy.phrase_explanations(
        [{"article_id": str(p.article.id), "title": p.article.title, "reasons": p.reasons} for p in plan])
    results = await asyncio.gather(summaries_t, phrase_t, *[c for _, c in changed_inputs])
    summaries, phrased = results[0], results[1]
    changes = {str(p.article.id): r for (p, _), r in zip(changed_inputs, results[2:])}

    edition = DailyEdition(user_id=user.id, edition_date=day, reading_budget=budget, version=version, is_fallback=fallback, notice=notice,
                           scope=geo.scope_of(user.country, user.region))
    db.add(edition)
    await db.flush()
    position = 0
    for p in plan:
        aid = str(p.article.id)
        section, stype, wc = p.section, p.story_type, None
        if section == Section.WHAT_CHANGED:
            res = changes.get(aid)
            if res is None:  # nothing materially new: show as an ordinary interest story instead
                section, stype = Section.YOUR_INTERESTS, "standard"
            else:
                wc = {"previous_article_id": str(p.previous.id), "previous_title": p.previous.title, "yesterday": res.yesterday,
                      "today": res.today, "new": res.new, "still_unclear": res.still_unclear, "ai_generated": res.ai_generated,
                      "thread_id": str(p.thread_id) if p.thread_id else None, "thread_title": p.thread_title}
        summary, matters, source = summaries[aid]
        db.add(EditionStory(
            edition_id=edition.id, article_id=p.article.id, section=section, position=position, summary=summary,
            summary_source=source, why_it_matters=matters or None, why_recommended=phrased.get(aid) or explain.one_line(p.reasons),
            reasons=p.reasons, story_type=stype, what_changed=wc, related_article_ids=p.related_ids,
        ))
        position += 1
    await db.flush()
    return edition


async def _ready(change):
    return change


def _as_dict(a: Article) -> dict:
    return {"id": str(a.id), "title": a.title, "description": a.description, "content": a.content,
            "source_name": a.source_name, "published_at": as_utc(a.published_at).isoformat()}


async def _fallback_plan(db: AsyncSession, budget: int, place: article_repo.Place = None) -> list[Planned]:
    """Latest, most-covered stories; used when personalisation can't run."""
    since = datetime.now(timezone.utc) - timedelta(days=get_settings().article_max_age_days)
    place_cond = article_repo.about_place(place)
    rows = (await db.execute(
        select(Article).where(Article.duplicate_of_id.is_(None), Article.published_at >= since, *([place_cond] if place_cond is not None else []))
        .order_by(Article.published_at.desc()).limit(min(BUDGETS[budget].total, 10))
    )).scalars().all()
    plan = []
    for i, a in enumerate(rows):
        plan.append(Planned(a, Section.MAIN_STORY if i == 0 else Section.QUICK_READS, "lead" if i == 0 else "brief", ["This is among today's latest stories"]))
    return plan


async def _generate(db: AsyncSession, user: User, day: date, budget: int, version: int, now: datetime | None = None) -> DailyEdition:
    now = now or datetime.now(timezone.utc)
    try:
        plan = await plan_edition(db, user, BUDGETS[budget], now)
        place = _place_name(user)
        short = place is not None and len(plan) < min(BUDGETS[budget].total, 8)  # honest about a thin country, never padded with other places
        notice = f"Only {len(plan)} recent {'story is' if len(plan) == 1 else 'stories are'} from {place} so far, so this edition is shorter." if short else None
        edition = await _persist(db, user, day, budget, plan, version, fallback=False, notice=notice)
        log_event(logger, "edition_generated", user_id=str(user.id), budget=budget, stories=len(plan), version=version)
        return edition
    except NoArticlesError:
        log_event(logger, "edition_no_articles", logging.WARNING, user_id=str(user.id))
        place = _place_name(user)
        return await _persist(db, user, day, budget, [], version, fallback=True,
                              notice=f"There are no recent stories from {place} yet. Check back soon, or switch to Global." if place else EMPTY_NOTICE)
    except Exception as exc:  # noqa: BLE001 - never leave the reader with a blank screen
        log_event(logger, "edition_generation_failed", logging.ERROR, user_id=str(user.id), error=type(exc).__name__)
        plan = await _fallback_plan(db, budget, planner.user_place(user))
        return await _persist(db, user, day, budget, plan, version, fallback=True, notice=FALLBACK_NOTICE if plan else EMPTY_NOTICE)


async def _purge(db: AsyncSession, edition: DailyEdition) -> None:
    await db.execute(delete(EditionStory).where(EditionStory.edition_id == edition.id))
    await db.delete(edition)
    await db.flush()


async def existing_edition(db: AsyncSession, user: User, day: date, budget: int) -> EditionOut | None:
    row = await _find(db, user.id, day, budget)
    return await serialize(db, row) if row is not None else None


async def generate_as_of(db: AsyncSession, user: User, budget: int, as_of: datetime) -> EditionOut | None:
    """Build the paper as it would have looked at a past moment (demo data, tests). None if that day already has one."""
    day = as_of.astimezone(ZoneInfo(get_settings().edition_timezone)).date()
    if await _find(db, user.id, day, budget) is not None:
        return None
    async with db.begin_nested():
        edition = await _generate(db, user, day, budget, 1, now=as_of)
        edition.generated_at = as_of
        await db.flush()
    return await serialize(db, edition)


async def get_or_create(db: AsyncSession, user: User, budget: int | None = None, force: bool = False) -> EditionOut:
    budget, day, cache = normalize_budget(user, budget), edition_today(), get_cache()
    scope = geo.scope_of(user.country, user.region)
    key = edition_key(user.id, day, budget, scope)  # always scoped to the user

    if not force and (cached := await cache.get_json(key)) is not None:
        return EditionOut.model_validate(cached)

    existing = await _find(db, user.id, day, budget)
    version = 1
    if existing is not None:
        stale_fallback = existing.is_fallback and datetime.now(timezone.utc) - as_utc(existing.generated_at) > FALLBACK_RETRY_AFTER
        moved = existing.scope != scope  # the reader switched country: build the paper for the new place
        if not force and not stale_fallback and not moved:
            out = await serialize(db, existing)
            await cache.set_json(key, out.model_dump(mode="json"), ttl=3600)
            return out
        version = existing.version + 1
        await _purge(db, existing)

    try:
        async with db.begin_nested():
            edition = await _generate(db, user, day, budget, version)
    except IntegrityError:  # another request generated it first
        existing = await _find(db, user.id, day, budget)
        if existing is None:
            raise
        edition = existing
    out = await serialize(db, edition)
    await cache.set_json(key, out.model_dump(mode="json"), ttl=3600 if not out.is_fallback else 120)
    return out

