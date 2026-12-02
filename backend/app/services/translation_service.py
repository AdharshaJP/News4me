"""Tamil / Hindi for headlines, summaries, "why it matters" lines and What Changed cards.

Design (fact safety first):
- We never ask a model to write news in another language. Editions are produced and number-checked in English
  exactly as before; here we only TRANSLATE that already-checked English text.
- Each translation is validated before it is shown or cached: it must contain exactly the same numbers as the
  English (digits of every script are normalised), and it must really be in the target script. Anything that
  fails falls back to the English text for that card, never to a guess.
- Translations are cached by the English text, so a sentence is translated once and shared across readers.
  Only validated translations are ever stored.
- Headlines go through the same checks. A translated headline keeps the publisher's wording in `original_title`
  so the reader can always see it, and a headline that fails the checks simply stays as the publisher wrote it.
- If the model is unavailable the reader sees English with a plain notice, never a blank or broken page.
- With no model configured (demo mode) a small hand-written sample table is used and labelled as such.
"""
import asyncio
import hashlib
import logging
import time
from dataclasses import dataclass

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIProviderError
from app.ai.factory import get_llm
from app.ai.grounding import numbers_equal, script_ratio
from app.core.config import get_settings
from app.core.logging import log_event
from app.models.translation import TranslationCache
from app.models.user import User
from app.news.sample_translations import translate_sample
from app.prompts import translate as translate_prompt
from app.schemas.archive import ArchiveDay
from app.schemas.edition import EditionOut, StoryOut
from app.schemas.llm import TranslateLLM
from app.schemas.news import ArticleBrief, ArticleDetail

logger = logging.getLogger(__name__)

LANGUAGES = {"en": "English", "ta": "Tamil", "hi": "Hindi"}
TRANSLATED = ("ta", "hi")
MIN_SCRIPT_RATIO = 0.5
_failed: dict[tuple[str, str], float] = {}  # (hash, language) -> monotonic time of the last failure


def reset_failures() -> None:
    _failed.clear()


@dataclass
class Localized:
    text: str
    by: str | None  # None = original English; "ai" = model translation; "sample" = demo sample table


def text_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


def is_valid_translation(source: str, translated: str, language: str) -> bool:
    """The guard every translation must pass before it is shown or cached."""
    t = translated.strip()
    if not t or t == source.strip():
        return False
    if not numbers_equal(source, t):  # a changed, dropped or invented number is rejected
        return False
    if script_ratio(t, language) < MIN_SCRIPT_RATIO:  # e.g. the model answered in English
        return False
    return 0.25 <= len(t) / max(len(source.strip()), 1) <= 4.0


async def _cache_get(db: AsyncSession, hashes: list[str], language: str) -> dict[str, str]:
    if not hashes:
        return {}
    rows = await db.execute(select(TranslationCache.source_hash, TranslationCache.text).where(
        TranslationCache.source_hash.in_(hashes), TranslationCache.language == language))
    return {h: t for h, t in rows.all()}


async def _cache_put(db: AsyncSession, source: str, language: str, translated: str, model: str) -> None:
    try:
        async with db.begin_nested():
            db.add(TranslationCache(source_hash=text_hash(source), language=language, text=translated, model=model[:80]))
            await db.flush()
    except IntegrityError:  # another request cached it first
        pass


async def _translate_batch(batch: dict[str, str], language: str) -> dict[str, str]:
    """batch: id -> English. Returns English -> validated translation (possibly fewer than asked)."""
    s, llm = get_settings(), get_llm()
    system, user = translate_prompt.build([{"id": i, "text": t} for i, t in batch.items()], language)
    try:
        data = TranslateLLM.model_validate(
            await asyncio.wait_for(llm.generate_json(system, user, max_tokens=1200 * len(batch)), s.translation_timeout_seconds))
    except (AIProviderError, ValidationError, asyncio.TimeoutError) as exc:
        log_event(logger, "translation_failed", logging.WARNING, language=language, error=type(exc).__name__, count=len(batch))
        return {}
    good: dict[str, str] = {}
    for item in data.items:
        src = batch.get(item.id)
        if src is None or src in good:  # hallucinated or duplicate id
            continue
        if is_valid_translation(src, item.text, language):
            good[src] = item.text.strip()
        else:
            log_event(logger, "translation_rejected", logging.WARNING, language=language)
    return good


async def translate_texts(db: AsyncSession, texts: list[str], language: str) -> tuple[dict[str, Localized], str]:
    """Returns ({english_text: Localized}, status). status: off | ok | partial | unavailable."""
    unique = list(dict.fromkeys(t for t in texts if t and t.strip()))
    if language not in TRANSLATED or not unique:
        return {t: Localized(t, None) for t in unique}, "off"
    s, llm = get_settings(), get_llm()
    out: dict[str, Localized] = {}
    hashes = {t: text_hash(t) for t in unique}
    cached = await _cache_get(db, list(hashes.values()), language)
    for t in unique:
        if hashes[t] in cached:
            out[t] = Localized(cached[hashes[t]], "ai")

    missing = [t for t in unique if t not in out]
    if missing and llm.is_mock:
        for t in missing:  # demo mode: hand-written sample table, labelled as such
            sample = translate_sample(t, language)
            if sample:
                out[t] = Localized(sample, "sample")
    elif missing:
        now = time.monotonic()
        todo = [t for t in missing if now - _failed.get((hashes[t], language), -1e9) > s.translation_retry_after_seconds]
        size = s.translation_batch_size
        chunks = [todo[i : i + size] for i in range(0, len(todo), size)]
        results = await asyncio.gather(*[_translate_batch({f"t{j}": t for j, t in enumerate(c)}, language) for c in chunks])
        for res in results:
            for src, tr in res.items():
                out[src] = Localized(tr, "ai")
                await _cache_put(db, src, language, tr, llm.name)
        for t in todo:
            if t not in out:
                _failed[(hashes[t], language)] = now

    for t in unique:
        out.setdefault(t, Localized(t, None))
    done = sum(1 for t in unique if out[t].by)
    return out, "ok" if done == len(unique) else ("unavailable" if done == 0 else "partial")


# ---------------------------------------------------------------- edition / article localisation

_CHANGE_FIELDS = ("yesterday", "today", "new", "still_unclear")


def _story_texts(st: StoryOut) -> list[str]:
    texts = [st.summary or "", st.why_it_matters or ""]
    if st.what_changed:
        texts += [getattr(st.what_changed, f) for f in _CHANGE_FIELDS]
    return texts


def _apply_title(brief: ArticleBrief, table: dict[str, Localized], language: str) -> None:
    hit = table.get(brief.title)
    if hit and hit.by:
        brief.original_title, brief.title, brief.title_language = brief.title, hit.text, language


async def localize_briefs(db: AsyncSession, user: User, briefs: list[ArticleBrief], language: str | None = None) -> None:
    """Headlines in lists (search, saved, news, related). English readers get them untouched."""
    language = (language or user.language) if (language or user.language) in TRANSLATED else "en"
    if language == "en" or not briefs:
        return
    table, _ = await translate_texts(db, [b.title for b in briefs], language)
    for b in briefs:
        _apply_title(b, table, language)


async def localize_edition(db: AsyncSession, user: User, edition: EditionOut, language: str | None = None) -> EditionOut:
    """Show the edition in the reader's language. English readers get it untouched.
    Each card is all-or-nothing: if any of its texts can't be translated, the whole card stays English."""
    # `language` overrides the saved setting for this one response (e.g. the audio player asking for English).
    language = (language or user.language) if (language or user.language) in TRANSLATED else "en"
    edition.language = language
    if language == "en":
        return edition
    stories = [st for sec in edition.sections for st in sec.stories]
    table, _ = await translate_texts(db, [t for st in stories for t in _story_texts(st)] + [st.article.title for st in stories], language)

    translated_cards = 0
    for st in stories:
        _apply_title(st.article, table, language)
        parts = [t for t in (st.summary, st.why_it_matters) if t]
        if parts and all(table[t].by for t in parts):
            st.summary = table[st.summary].text if st.summary else st.summary
            st.why_it_matters = table[st.why_it_matters].text if st.why_it_matters else st.why_it_matters
            st.summary_language, st.translated_by = language, ("sample" if any(table[t].by == "sample" for t in parts) else "ai")
            translated_cards += 1
        elif parts:
            st.translation_failed = True
        wc = st.what_changed
        if wc:
            fields = [getattr(wc, f) for f in _CHANGE_FIELDS if getattr(wc, f)]
            if fields and all(table[t].by for t in fields):
                for f in _CHANGE_FIELDS:
                    if getattr(wc, f):
                        setattr(wc, f, table[getattr(wc, f)].text)
                wc.language = language
            elif fields:
                st.translation_failed = True
    total = sum(1 for st in stories if st.summary or st.why_it_matters)
    edition.translation_status = "off" if total == 0 else "ok" if translated_cards == total else "unavailable" if translated_cards == 0 else "partial"
    return edition


async def localize_archive_day(db: AsyncSession, user: User, day: ArchiveDay, language: str | None = None) -> ArchiveDay:
    day.edition = await localize_edition(db, user, day.edition, language)
    return day


async def localize_article_detail(db: AsyncSession, user: User, detail: ArticleDetail) -> ArticleDetail:
    language = user.language if user.language in TRANSLATED else "en"
    if language == "en":
        return detail
    texts = [detail.title, detail.description or "", detail.ai_summary or ""] + [r.title for r in detail.related]
    table, _ = await translate_texts(db, texts, language)
    _apply_title(detail, table, language)
    if detail.description and table[detail.description].by:
        detail.description = table[detail.description].text
    for r in detail.related:
        _apply_title(r, table, language)
    if detail.ai_summary:
        hit = table[detail.ai_summary]
        if hit.by:
            detail.ai_summary, detail.summary_language, detail.summary_translated_by = hit.text, language, hit.by
        else:
            detail.summary_translation_failed = True
    return detail


async def warm(db: AsyncSession, user: User, edition: EditionOut) -> None:
    """Pre-translate a reader's edition so opening it is instant (called by the worker)."""
    if user.language not in TRANSLATED:
        return
    stories = [st for sec in edition.sections for st in sec.stories]
    await translate_texts(db, [t for st in stories for t in _story_texts(st)] + [st.article.title for st in stories], user.language)


async def prune(db: AsyncSession, retention_days: int) -> int:
    from datetime import datetime, timedelta, timezone

    res = await db.execute(delete(TranslationCache).where(TranslationCache.created_at < datetime.now(timezone.utc) - timedelta(days=retention_days)))
    return res.rowcount or 0
