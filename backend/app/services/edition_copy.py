"""Editorial copy for an edition: summaries, "why it matters", "what changed", recommendation phrasing.

Every LLM response is schema-validated and number-checked against the source text. Anything that fails
validation (or any provider failure) silently degrades to extractive text taken from the publisher's own
description, so a model outage can never produce invented news or a blank edition.
"""
import asyncio
import logging
from dataclasses import dataclass
from datetime import timezone

from pydantic import ValidationError

from app.ai.base import AIProviderError
from app.ai.embeddings import tokenize
from app.ai.factory import get_llm
from app.ai.grounding import extractive_summary, numbers_grounded, sentences
from app.core.logging import log_event
from app.prompts import explain_recommendation, generate_edition, what_changed
from app.schemas.llm import EditionLLM, ExplainLLM, WhatChangedLLM

logger = logging.getLogger(__name__)
CHUNK = 8


@dataclass
class StoryInput:
    article_id: str
    title: str
    description: str | None
    content: str | None
    source_name: str
    published_at: str
    sentences: int

    @property
    def source_text(self) -> str:
        return f"{self.title} {self.description or ''} {self.content or ''}"

    def as_prompt_dict(self) -> dict:
        return {"id": self.article_id, "title": self.title, "description": self.description, "content": self.content,
                "source_name": self.source_name, "published_at": self.published_at}


async def _summaries_chunk(chunk: list[StoryInput], n_sentences: int) -> dict[str, tuple[str, str, str]]:
    sys_p, user_p = generate_edition.build([s.as_prompt_dict() for s in chunk], n_sentences)
    data = EditionLLM.model_validate(await get_llm().generate_json(sys_p, user_p, max_tokens=700 * len(chunk)))
    by_id = {s.article_id: s for s in chunk}
    out: dict[str, tuple[str, str, str]] = {}
    for st in data.stories:
        src = by_id.get(st.article_id)
        if src is None or st.article_id in out:
            continue  # hallucinated or duplicate id
        if not numbers_grounded(f"{st.summary} {st.why_it_matters}", src.source_text):
            log_event(logger, "edition_copy_ungrounded", logging.WARNING, article_id=st.article_id)
            continue
        out[st.article_id] = (st.summary.strip(), st.why_it_matters.strip(), "ai")
    return out


async def write_summaries(stories: list[StoryInput], use_llm: bool = True) -> dict[str, tuple[str, str, str]]:
    """article_id -> (summary, why_it_matters, source) where source is 'ai' or 'publisher' (extractive).
    Always returns an entry for every story."""
    result: dict[str, tuple[str, str, str]] = {}
    if use_llm and not get_llm().is_mock and stories:
        tasks, groups = [], sorted({s.sentences for s in stories})
        for n in groups:
            members = [s for s in stories if s.sentences == n]
            for i in range(0, len(members), CHUNK):
                tasks.append(_summaries_chunk(members[i : i + CHUNK], n))
        for res in await asyncio.gather(*tasks, return_exceptions=True):
            if isinstance(res, dict):
                result.update(res)
            elif isinstance(res, (AIProviderError, ValidationError)):
                log_event(logger, "edition_copy_failed", logging.WARNING, error=type(res).__name__)
            elif isinstance(res, BaseException):
                log_event(logger, "edition_copy_failed", logging.ERROR, error=type(res).__name__)
    for s in stories:
        if s.article_id not in result:
            result[s.article_id] = (extractive_summary(s.title, s.description, s.content, s.sentences), "", "publisher")
    return result


async def phrase_explanations(items: list[dict]) -> dict[str, str]:
    """items: [{article_id, title, reasons}] -> article_id -> one-sentence explanation (LLM-phrased, else {})."""
    llm = get_llm()
    if llm.is_mock or not items:
        return {}
    try:
        sys_p, user_p = explain_recommendation.build(items)
        data = ExplainLLM.model_validate(await llm.generate_json(sys_p, user_p, max_tokens=120 * len(items)))
    except (AIProviderError, ValidationError) as exc:
        log_event(logger, "explain_copy_failed", logging.WARNING, error=type(exc).__name__)
        return {}
    valid = {i["article_id"] for i in items}
    return {e.article_id: e.why_recommended.strip() for e in data.explanations if e.article_id in valid}


@dataclass
class ChangeResult:
    yesterday: str
    today: str
    new: str
    still_unclear: str
    ai_generated: bool


def article_dict(a) -> dict:
    """Prompt-ready view of an Article row."""
    pub = a.published_at if a.published_at.tzinfo else a.published_at.replace(tzinfo=timezone.utc)
    return {"id": str(a.id), "title": a.title, "description": a.description, "content": a.content,
            "source_name": a.source_name, "published_at": pub.isoformat()}


def _text(a: dict) -> str:
    return f"{a['title']} {a.get('description') or ''} {a.get('content') or ''}"


def _extractive_change(prev: dict, cur: dict) -> ChangeResult | None:
    old_tokens = set(tokenize(_text(prev)))
    cur_sents = sentences(cur.get("description") or "") or [cur["title"]]
    novel = ""
    for sent in cur_sents:
        toks = set(tokenize(sent))
        if toks and len(toks & old_tokens) / len(toks) < 0.5:
            novel = sent
            break
    if not novel:
        return None
    prev_first = (sentences(prev.get("description") or "") or [prev["title"]])[0]
    today = cur_sents[0] if novel != cur_sents[0] else cur["title"]  # avoid showing the same sentence twice
    return ChangeResult(prev_first, today, novel, "", False)


extractive_change = _extractive_change  # public alias: grounded, no-LLM comparison


async def what_changed_for(prev: dict, cur: dict) -> ChangeResult | None:
    """None => no meaningful change; the story is not presented as an update."""
    llm = get_llm()
    if llm.is_mock:
        return _extractive_change(prev, cur)
    try:
        sys_p, user_p = what_changed.build(prev, cur)
        data = WhatChangedLLM.model_validate(await llm.generate_json(sys_p, user_p, max_tokens=900))
    except (AIProviderError, ValidationError) as exc:
        log_event(logger, "what_changed_failed", logging.WARNING, error=type(exc).__name__)
        return _extractive_change(prev, cur)
    if not data.has_meaningful_change:
        return None
    combined = f"{data.yesterday} {data.today} {data.new} {data.still_unclear}"
    if not numbers_grounded(combined, _text(prev) + " " + _text(cur)):
        log_event(logger, "what_changed_ungrounded", logging.WARNING)
        return _extractive_change(prev, cur)
    return ChangeResult(data.yesterday, data.today, data.new, data.still_unclear, True)
