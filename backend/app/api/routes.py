"""User-facing resource routes. Handlers stay thin; logic lives in app/services."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import REFRESH_COOKIE
from app.core.rate_limit import user_rate_limit
from app.core.security import verify_password
from app.schemas.auth import DeleteAccountIn
from app.services import account_service
from app.api.deps import get_article_or_404, get_current_user, verified_user
from app.core.cache import get_cache
from app.core.config import get_settings
from app.core.rate_limit import default_rate_limit
from app.personalization.composer import VALID_BUDGETS
from app.db.session import get_db
from app.models.activity import InteractionType
from app.models.article import Article
from app.models.user import User
from app.news import geo
from app.repositories import article_repo
from app.schemas.auth import Appearance, CountryIn, LanguageIn, UserOut
from app.schemas.discussion import DisplayNameIn
from app.schemas.edition import EditionOut, GenerateEditionIn
from app.schemas.news import ArticleDetail, ArticlePage
from app.schemas.personalization import (
    InteractionIn,
    InterestOut,
    PersonalizationOut,
    PreferencesOut,
    PreferencesPut,
    ReadingBudgetIn,
    TopicIn,
    normalize_topic,
)
from app.services import discussion_service
from app.services import edition_planner as planner
from app.services import article_service, edition_service, preference_service, saved_service, search_service, snapshot_service, translation_service

router = APIRouter(prefix="/api", dependencies=[Depends(default_rate_limit)])
health = APIRouter(prefix="/api", tags=["health"])


@health.get("/health")
async def healthcheck(db: AsyncSession = Depends(get_db)):
    await db.execute(text("SELECT 1"))
    cache = get_cache()
    return {"status": "ok", "cache": "enabled" if cache.enabled else "disabled", "llm": get_settings().llm_provider}


# ---------- users ----------
@router.get("/users/me", response_model=UserOut, tags=["users"])
async def me(user: User = Depends(get_current_user)):
    return user


# ---------- news ----------
@router.post("/users/me/delete", status_code=204, tags=["users"])
async def delete_account(body: DeleteAccountIn, response: Response, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Close the account for good. The reader proves it is them: their password, or their email address if they only use Google."""
    await user_rate_limit("delete-account", user.id, 5, "Too many attempts. Please wait a minute and try again.")
    if user.password_hash:
        if not verify_password(body.password or "", user.password_hash):
            raise HTTPException(status_code=403, detail="That password isn't right.")
    elif (body.confirm_email or "").strip().lower() != user.email:
        raise HTTPException(status_code=403, detail="Type your account's email address to confirm.")
    await account_service.erase_account(db, user)
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")


@router.put("/users/me/appearance", response_model=UserOut, tags=["users"])
async def set_appearance(body: Appearance, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    user.appearance = body.model_dump()
    await db.flush()
    return user


@router.put("/users/me/language", response_model=UserOut, tags=["users"])
async def set_language(body: LanguageIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Summary language. Changing it never rebuilds an edition: summaries are translated when shown."""
    user.language = body.language
    await db.flush()
    return user


@router.get("/geo/countries", tags=["users"])
async def list_countries(user: User = Depends(get_current_user)):
    """The countries (and, for India, states/cities) a reader can filter the paper by."""
    return geo.listing()


@router.put("/users/me/country", response_model=UserOut, tags=["users"])
async def set_country(body: CountryIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Country filter. Empty = Global. Today's edition is rebuilt for the new place the next time it is opened."""
    country = (body.country or "").strip().upper() or None
    region = (body.region or "").strip().lower() or None
    if country is not None and not geo.is_country(country):
        raise HTTPException(status_code=422, detail="We don't cover that country yet.")
    if region is not None and not geo.is_region(country, region):
        raise HTTPException(status_code=422, detail="We don't have that state or city for that country.")
    user.country, user.region = country, region
    await db.flush()
    return user


def _place(user: User, country: str | None, region: str | None) -> article_repo.Place:
    """An explicit ?country= wins ('GLOBAL' = no filter); otherwise the reader's saved choice."""
    if country is None:
        return planner.user_place(user)
    code = country.strip().upper()
    if code in ("", "GLOBAL"):
        return None
    if not geo.is_country(code):
        raise HTTPException(status_code=422, detail="We don't cover that country yet.")
    reg = (region or "").strip().lower()
    if reg and not geo.is_region(code, reg):
        raise HTTPException(status_code=422, detail="We don't have that state or city for that country.")
    return code, reg


@router.put("/users/me/display-name", response_model=UserOut, tags=["users"])
async def set_display_name(body: DisplayNameIn, user: User = Depends(verified_user), db: AsyncSession = Depends(get_db)):
    """The only name other readers ever see. Unique, and never your account name or email."""
    try:
        return await discussion_service.set_display_name(db, user, body.display_name)
    except discussion_service.DiscussionError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.message)


@router.get("/news", response_model=ArticlePage, tags=["news"])
async def list_news(
    category: str | None = Query(default=None, max_length=64), page: int = Query(1, ge=1, le=100),
    page_size: int = Query(20, ge=1, le=50), country: str | None = Query(default=None, max_length=8),
    region: str | None = Query(default=None, max_length=40), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    place = _place(user, country, region)
    cache, key = get_cache(), None
    if category is None and page == 1 and page_size == 20 and place is None:
        key = "news:popular"
        if (hit := await cache.get_json(key)) is not None:
            page_ = ArticlePage.model_validate(hit)
            await translation_service.localize_briefs(db, user, page_.items)
            return page_
    result = await article_service.list_news(db, category=category, page=page, size=page_size, place=place)
    if key:
        await cache.set_json(key, result.model_dump(mode="json"), ttl=90)
    await translation_service.localize_briefs(db, user, result.items)
    return result


@router.get("/news/search", response_model=ArticlePage, tags=["news"])
async def search_news(
    q: str = Query(min_length=1, max_length=200), mode: Literal["hybrid", "keyword", "semantic"] = "hybrid",
    sort: Literal["relevance", "recent"] = "relevance", days: int = Query(14, ge=1, le=60),
    page: int = Query(1, ge=1, le=50), page_size: int = Query(12, ge=1, le=30),
    country: str | None = Query(default=None, max_length=8), region: str | None = Query(default=None, max_length=40),
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    result = await search_service.search(db, q, mode=mode, page=page, size=page_size, days=days, sort=sort, place=_place(user, country, region))
    await translation_service.localize_briefs(db, user, result.items)
    return result


@router.get("/news/{article_id}", response_model=ArticleDetail, tags=["news"])
async def news_detail(article_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    detail = await article_service.get_detail(db, user, article_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Article not found")
    return await translation_service.localize_article_detail(db, user, detail)


# ---------- editions ----------
@router.get("/editions/today", response_model=EditionOut, tags=["editions"])
async def edition_today(budget: int | None = Query(default=None), language: Literal["en", "ta", "hi"] | None = Query(default=None),
                        user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if budget is not None and budget not in VALID_BUDGETS:
        raise HTTPException(status_code=422, detail="Reading time must be 2, 5, 10 or 20 minutes.")
    edition = await edition_service.get_or_create(db, user, budget)
    await snapshot_service.record_open(db, user, edition)  # opening is what puts a paper in the archive (always the English original)
    return await translation_service.localize_edition(db, user, edition, language)


@router.post("/editions/generate", response_model=EditionOut, tags=["editions"])
async def edition_generate(body: GenerateEditionIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if body.force:
        try:
            await snapshot_service.ensure_reprint_allowed(db, user)
        except snapshot_service.ReprintLimitError as exc:
            raise HTTPException(status_code=429, detail=str(exc))
    edition = await edition_service.get_or_create(db, user, body.budget, force=body.force)
    await snapshot_service.record_open(db, user, edition)
    return await translation_service.localize_edition(db, user, edition)


# ---------- preferences & personalization ----------
async def _preferences_out(db: AsyncSession, user: User) -> dict:
    prefs = await preference_service.effective_prefs(db, user.id)
    interests = [
        InterestOut(topic=p.topic, score=round(p.score, 3), source=p.source, trending_up=p.delta > 0.05)
        for p in sorted(prefs.values(), key=lambda p: p.score, reverse=True) if p.score > 0.05
    ]
    return {"interests": interests, "available_topics": preference_service.available_topics(),
            "reading_budget": user.default_reading_budget, "onboarded": user.onboarded}


@router.get("/preferences", response_model=PreferencesOut, tags=["preferences"])
async def get_preferences(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await _preferences_out(db, user)


@router.put("/preferences", response_model=PreferencesOut, tags=["preferences"])
async def put_preferences(body: PreferencesPut, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    if body.complete_onboarding and not body.topics:
        raise HTTPException(status_code=422, detail="Pick at least one interest to continue.")
    await preference_service.set_explicit_topics(db, user, body.topics, body.reading_budget, body.complete_onboarding)
    await db.flush()
    return await _preferences_out(db, user)


@router.post("/preferences/topics", response_model=PreferencesOut, tags=["preferences"])
async def add_topic(body: TopicIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await preference_service.add_topic(db, user, body.topic)
    await db.flush()
    return await _preferences_out(db, user)


@router.delete("/preferences/topics/{topic}", response_model=PreferencesOut, tags=["preferences"])
async def remove_topic(topic: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        canonical = normalize_topic(topic)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    await preference_service.remove_topic(db, user, canonical)
    await db.flush()
    return await _preferences_out(db, user)


@router.put("/preferences/reading-budget", response_model=PreferencesOut, tags=["preferences"])
async def set_budget(body: ReadingBudgetIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    user.default_reading_budget = body.reading_budget
    await db.flush()
    return await _preferences_out(db, user)


@router.get("/personalization", response_model=PersonalizationOut, tags=["preferences"])
async def personalization(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    out = await _preferences_out(db, user)
    out["recently_explored"] = await preference_service.recently_explored(db, user.id)
    out["interactions_count"] = await preference_service.interaction_count(db, user.id)
    return out


@router.post("/personalization/reset", response_model=PersonalizationOut, tags=["preferences"])
async def reset_personalization(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await preference_service.reset_learned(db, user)
    await db.flush()
    return await personalization(user, db)


# ---------- interactions, saved, history ----------
@router.post("/interactions", status_code=201, tags=["interactions"])
async def create_interaction(body: InteractionIn, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    try:
        article_id = uuid.UUID(body.article_id)
    except ValueError:
        raise HTTPException(status_code=422, detail="Invalid article id")
    article = await db.get(Article, article_id)
    if article is None:
        raise HTTPException(status_code=404, detail="Article not found")
    if body.interaction_type == InteractionType.SAVE:
        recorded = await saved_service.save(db, user, article)
    else:
        recorded = await preference_service.record_interaction(db, user, article, body.interaction_type, body.reading_duration) is not None
    return {"recorded": recorded}


@router.get("/history", tags=["interactions"])
async def reading_history(page: int = Query(1, ge=1, le=100), page_size: int = Query(30, ge=1, le=100),
                          user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await saved_service.history(db, user, page, page_size)


@router.get("/saved", response_model=ArticlePage, tags=["saved"])
async def saved_list(q: str | None = Query(default=None, max_length=200), page: int = Query(1, ge=1, le=100),
                     page_size: int = Query(20, ge=1, le=50), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    result = await saved_service.list_saved(db, user, q, page, page_size)
    await translation_service.localize_briefs(db, user, result.items)
    return result


@router.get("/saved/ids", tags=["saved"])
async def saved_ids(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await saved_service.saved_ids(db, user)


@router.post("/saved/{article_id}", status_code=201, tags=["saved"])
async def save_article(article: Article = Depends(get_article_or_404), user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return {"saved": True, "newly_saved": await saved_service.save(db, user, article)}


@router.delete("/saved/{article_id}", status_code=204, tags=["saved"])
async def unsave_article(article_id: uuid.UUID, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await saved_service.unsave(db, user, article_id)
