"""Candidate scoring and diverse selection. Pure functions; weights come from Settings.

final_score = semantic * (1 + w_personalization * affinity)
            + w_freshness * freshness
            + w_topic_relevance * affinity
            + source_diversity_bonus          (applied during selection)
            - duplicate_penalty               (applied during selection)
            - already_seen_penalty
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.ai.embeddings import cosine
from app.core.config import Settings


@dataclass
class Candidate:
    article_id: str
    title: str
    source_name: str
    published_at: datetime
    topics: dict[str, float]
    semantic: float
    coverage: int = 1
    priority: int = 5
    embedding: list[float] | None = None
    category: str | None = None


@dataclass
class Scored:
    cand: Candidate
    score: float
    affinity: float
    freshness: float
    importance: float
    parts: dict[str, float] = field(default_factory=dict)


@dataclass
class Weights:
    personalization: float
    freshness: float
    source_diversity: float
    topic_relevance: float
    duplicate_penalty: float
    seen_penalty: float
    freshness_half_life_hours: float

    @classmethod
    def from_settings(cls, s: Settings) -> "Weights":
        return cls(s.w_personalization, s.w_freshness, s.w_source_diversity, s.w_topic_relevance,
                   s.w_duplicate_penalty, s.w_seen_penalty, s.freshness_half_life_hours)


def freshness(published_at: datetime, now: datetime, half_life_hours: float) -> float:
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    age_h = max((now - published_at).total_seconds() / 3600, 0.0)
    return 0.5 ** (age_h / half_life_hours)


def topic_affinity(topics: dict[str, float], prefs: dict[str, float]) -> float:
    """Best preference-weighted topic match for an article, in [0, 1]."""
    if not topics or not prefs:
        return 0.0
    return max((conf * prefs.get(topic, 0.0) for topic, conf in topics.items()), default=0.0)


def importance(c: Candidate, fresh: float) -> float:
    """How much the story matters to *everyone*: multi-source coverage + source priority + recency."""
    coverage = min(c.coverage, 6) / 6
    return 0.5 * coverage + 0.3 * (c.priority / 10) + 0.2 * fresh


def score_candidates(
    cands: list[Candidate],
    prefs: dict[str, float],
    seen_ids: set[str],
    w: Weights,
    now: datetime,
) -> list[Scored]:
    out: list[Scored] = []
    for c in cands:
        fresh = freshness(c.published_at, now, w.freshness_half_life_hours)
        aff = topic_affinity(c.topics, prefs)
        score = c.semantic * (1 + w.personalization * aff) + w.freshness * fresh + w.topic_relevance * aff
        seen = c.article_id in seen_ids
        if seen:
            score -= w.seen_penalty
        out.append(Scored(c, score, aff, fresh, importance(c, fresh),
                          {"semantic": c.semantic, "affinity": aff, "freshness": fresh, "seen": float(seen)}))
    out.sort(key=lambda s: s.score, reverse=True)
    return out


def select_diverse(
    ranked: list[Scored],
    k: int,
    w: Weights,
    *,
    duplicate_similarity: float = 0.75,
    topic_repeat_penalty: float = 0.06,
    key=lambda s: s.score,
) -> list[Scored]:
    """Greedy MMR-style selection: rewards new sources, penalises near-duplicates and topic pile-ups."""
    pool = sorted(ranked, key=key, reverse=True)
    chosen: list[Scored] = []
    source_counts: dict[str, int] = {}
    topic_counts: dict[str, int] = {}
    while pool and len(chosen) < k:
        best_i, best_val = 0, float("-inf")
        for i, s in enumerate(pool):
            val = key(s)
            val += w.source_diversity / (1 + source_counts.get(s.cand.source_name, 0))
            primary = next(iter(s.cand.topics), None)
            if primary:
                val -= topic_repeat_penalty * topic_counts.get(primary, 0)
            if s.cand.embedding:
                for c in chosen:
                    if c.cand.embedding:
                        sim = cosine(s.cand.embedding, c.cand.embedding)
                        if sim >= duplicate_similarity:
                            val -= w.duplicate_penalty * sim
            if val > best_val:
                best_i, best_val = i, val
        pick = pool.pop(best_i)
        chosen.append(pick)
        source_counts[pick.cand.source_name] = source_counts.get(pick.cand.source_name, 0) + 1
        primary = next(iter(pick.cand.topics), None)
        if primary:
            topic_counts[primary] = topic_counts.get(primary, 0) + 1
    return chosen


def drop_near_duplicates(scored: list[Scored], semantic_threshold: float, title_threshold: float) -> list[Scored]:
    """Keep the best-scored article of each story; `scored` must already be sorted best-first."""
    from app.news.dedup import title_similarity

    kept: list[Scored] = []
    for s in scored:
        dup = False
        for k in kept:
            if title_similarity(s.cand.title, k.cand.title) >= title_threshold:
                dup = True
            elif s.cand.embedding and k.cand.embedding and cosine(s.cand.embedding, k.cand.embedding) >= semantic_threshold:
                dup = True
            if dup:
                break
        if not dup:
            kept.append(s)
    return kept
