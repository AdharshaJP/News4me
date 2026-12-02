"""Weekly reading report, computed from what the reader actually opened and what their editions actually showed.

Sources of truth:
- opened stories: user_interactions (OPEN / READ) in the last 7 days, and the 7 days before for comparison
- what was shown and why: the archive snapshots of editions the reader opened (immutable, with plain-language reasons)
- topics and outlets: article_topics and articles
No model is involved, so nothing in the report can be invented. Computed on request; nothing new is stored.
"""
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import log_event
from app.models.activity import InteractionType, UserInteraction
from app.models.archive import EditionSnapshot
from app.models.base import as_utc
from app.models.user import User
from app.personalization import report as logic
from app.repositories import article_repo
from app.schemas.report import (
    BlindSpot,
    BlindSpotSection,
    BlindSpotStory,
    Driver,
    EditionSection,
    ReadingSection,
    Shift,
    ShiftSection,
    SourceCount,
    SourceSection,
    TopicReading,
    WeeklyReport,
)
from app.services import edition_service
from app.services.snapshot_service import _default_budget

logger = logging.getLogger(__name__)

PERIOD_DAYS = 7
OPENED_KINDS = (InteractionType.OPEN, InteractionType.READ)


def _uuids(ids: set[str]) -> list:
    import uuid

    out = []
    for i in ids:
        try:
            out.append(uuid.UUID(i))
        except ValueError:
            continue
    return out


def _pick_snapshots(rows: list[EditionSnapshot], preferred_budget: int) -> list[dict]:
    """One snapshot per day: the reader's own length (or the closest they opened), latest printing."""
    by_day: dict = {}
    for r in rows:
        by_day.setdefault(r.edition_date, []).append(r)
    picked = []
    for day in sorted(by_day):
        snaps = by_day[day]
        budget = _default_budget(sorted({s.reading_budget for s in snaps}), preferred_budget)
        picked.append(max((s for s in snaps if s.reading_budget == budget), key=lambda s: s.version).content)
    return picked


def _walk_shown(contents: list[dict]) -> list[dict]:
    """Distinct stories printed across the editions, first appearance wins. Malformed snapshots are skipped, not fatal."""
    seen: dict[str, dict] = {}
    for content in contents:
        try:
            for sec in content["sections"]:
                for st in sec["stories"]:
                    art = st["article"]
                    aid = str(art["id"])
                    seen.setdefault(aid, {"id": aid, "section": sec.get("section"), "reasons": list(st.get("reasons") or []),
                                          "coverage": int(art.get("coverage_count") or 1)})
        except (KeyError, TypeError, ValueError, AttributeError):
            log_event(logger, "report_snapshot_skipped", logging.WARNING)
    return list(seen.values())


async def weekly_report(db: AsyncSession, user: User, now: datetime | None = None) -> WeeklyReport:
    s = get_settings()
    now = now or datetime.now(timezone.utc)
    today = edition_service.edition_today()
    since, prior_since = now - timedelta(days=PERIOD_DAYS), now - timedelta(days=2 * PERIOD_DAYS)
    base = dict(period_start=today - timedelta(days=PERIOD_DAYS - 1), period_end=today, min_required=s.report_min_opened)

    rows = (await db.execute(
        select(UserInteraction.article_id, UserInteraction.interaction_type, UserInteraction.created_at)
        .where(UserInteraction.user_id == user.id, UserInteraction.created_at >= prior_since)
    )).all()
    opened_now: set[str] = set()
    opened_before: set[str] = set()
    disliked: set[str] = set()
    for aid, kind, ts in rows:
        ts = as_utc(ts)
        if kind in OPENED_KINDS:
            (opened_now if ts >= since else opened_before).add(str(aid))
        elif kind == InteractionType.DISLIKE and ts >= since:
            disliked.add(str(aid))

    if len(opened_now) < s.report_min_opened:
        n = len(opened_now)
        return WeeklyReport(**base, status="not_enough", opened=n,
                            message=f"Open a few more stories and your report will fill in. You've opened {n} this week, and we need at least {s.report_min_opened}.")

    snapshots = (await db.execute(select(EditionSnapshot).where(
        EditionSnapshot.user_id == user.id, EditionSnapshot.edition_date >= base["period_start"], EditionSnapshot.edition_date <= today))).scalars().all()
    contents = _pick_snapshots(list(snapshots), user.default_reading_budget)
    shown = _walk_shown(contents)

    all_ids = opened_now | opened_before | disliked | {st["id"] for st in shown}
    topics = {str(k): v for k, v in (await article_repo.topics_for(db, _uuids(all_ids))).items()}

    # --- what you read
    counts_now = logic.count_by_topic(topics, opened_now)
    reading = None
    if counts_now:
        total = sum(counts_now.values())
        reading = ReadingSection(headline=logic.reading_headline(counts_now), topics=[
            TopicReading(topic=t, count=c, amount=logic.amount_word(c / total)) for t, c in sorted(counts_now.items(), key=lambda kv: (-kv[1], kv[0]))])

    # --- how it shifted
    if len(opened_before) >= s.report_min_prior:
        items = logic.compute_shifts(counts_now, logic.count_by_topic(topics, opened_before))[:5]
        shifts = ShiftSection(headline=logic.shifts_headline(items), items=[
            Shift(topic=i["topic"], direction=i["direction"], this_week=i["this_week"], last_week=i["last_week"], text=i["text"]) for i in items])
    else:
        shifts = ShiftSection(headline="There isn't enough reading from last week to compare with yet.", items=[])

    # --- what shaped your editions
    edition = None
    if shown:
        drivers = Counter(logic.classify_driver(st["reasons"], st["section"]) for st in shown)
        names: Counter = Counter(n for st in shown for n in logic.followed_topic_names(st["reasons"]))
        edition = EditionSection(
            headline=logic.edition_headline(len(contents), len(shown)), editions=len(contents), stories=len(shown),
            drivers=[Driver(kind=k, count=drivers[k], text=logic.driver_text(k, drivers[k])) for k in logic.DRIVER_ORDER if drivers[k]],
            followed_topics=[n for n, _ in sorted(names.items(), key=lambda kv: (-kv[1], kv[0]))[:4]],
        )

    # --- where it came from
    articles = await article_repo.get_many(db, _uuids(opened_now))
    outlets = Counter(a.source_name for a in articles.values())
    sources = None
    if outlets:
        verdict = logic.source_verdict(outlets)
        sources = SourceSection(headline=logic.sources_headline(outlets, verdict), outlets=len(outlets), verdict=verdict,
                                top=[SourceCount(name=n, count=c) for n, c in sorted(outlets.items(), key=lambda kv: (-kv[1], kv[0]))[:5]])

    # --- blind spots
    blind = None
    if shown:
        major = {st["id"]: logic.primary_topic(topics.get(st["id"], {})) for st in shown
                 if st["coverage"] >= s.thread_min_coverage or st["section"] == "BEYOND_YOUR_BUBBLE"}
        found = logic.find_blind_spots(
            {a: t for a, t in major.items() if t}, {st["id"] for st in shown}, opened_now,
            {t for t in (logic.primary_topic(topics.get(a, {})) for a in disliked) if t},
        )
        examples = await article_repo.get_many(db, _uuids({a for b in found for a in b["unopened"][:2]}))
        items = [BlindSpot(topic=b["topic"], shown=b["shown"], opened=b["opened"], text=b["text"], examples=[
            BlindSpotStory(id=examples[a].id, title=examples[a].title, source_name=examples[a].source_name)
            for a in map(_as_uuid, b["unopened"][:2]) if a in examples]) for b in found]
        blind = BlindSpotSection(headline="Blind spots" if items else "No blind spots this week", note=logic.BLIND_NOTE if items else logic.BLIND_NONE, items=items)

    return WeeklyReport(**base, status="ok", opened=len(opened_now), reading=reading, shifts=shifts, edition=edition, sources=sources, blind_spots=blind)


def _as_uuid(value: str):
    import uuid

    return uuid.UUID(value)
