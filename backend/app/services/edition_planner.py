"""Decides WHICH stories go in a user's edition and in which section.

Pipeline: query construction -> pgvector retrieval -> rerank -> score -> dedupe -> section selection.
Pure ranking maths lives in app/personalization/; this module wires it to the database.
"""
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.base import AIProviderError, EmbeddingProvider
from app.ai.embeddings import cosine, mean_vector
from app.ai.factory import get_embedder, get_reranker
from app.news import geo
from app.core.config import Settings, get_settings
from app.core.logging import log_event
from app.models.activity import DailyEdition, EditionStory, InteractionType, Section, UserInteraction
from app.models.article import Article
from app.models.base import as_utc
from app.models.user import User
from app.news.dedup import is_same_story
from app.personalization.composer import BudgetCfg, allocate
from app.personalization.ranking import (
    Candidate,
    Scored,
    Weights,
    drop_near_duplicates,
    score_candidates,
    select_diverse,
)
from app.repositories import article_repo
from app.services import edition_copy, explain, preference_service, thread_service

logger = logging.getLogger(__name__)

CROSS_SECTION_SIMILARITY = 0.75  # don't put near-identical stories in two sections
_topic_vec_cache: dict[tuple[str, str], list[float]] = {}


@dataclass
class ChangedPair:
    new: Article
    previous: Article
    similarity: float
    thread_id: uuid.UUID | None = None  # set for updates from a thread the reader follows
    thread_title: str | None = None
    change: edition_copy.ChangeResult | None = None  # already written for the thread; don't regenerate


@dataclass
class Planned:
    article: Article
    section: Section
    story_type: str
    reasons: list[str]
    related_ids: list[str] = field(default_factory=list)
    previous: Article | None = None
    thread_id: uuid.UUID | None = None
    thread_title: str | None = None
    change: edition_copy.ChangeResult | None = None


class NoArticlesError(Exception):
    pass


async def _topic_vectors(embedder: EmbeddingProvider, topics: list[str]) -> dict[str, list[float]]:
    missing = [t for t in topics if (embedder.model, t) not in _topic_vec_cache]
    if missing:
        vecs = await embedder.embed([f"{t} news" for t in missing])
        for t, v in zip(missing, vecs):
            _topic_vec_cache[(embedder.model, t)] = v
    return {t: _topic_vec_cache[(embedder.model, t)] for t in topics}


def user_place(user: User) -> article_repo.Place:
    """The reader's country filter as (country, region), or None for Global."""
    if not geo.is_country(user.country):
        return None
    return str(user.country), str(user.region) if geo.is_region(user.country, user.region) else ""


async def _history(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> tuple[set[uuid.UUID], set[uuid.UUID]]:
    """(seen ids to penalise, disliked ids to exclude)."""
    seen: set[uuid.UUID] = set()
    disliked: set[uuid.UUID] = set()
    rows = await db.execute(
        select(UserInteraction.article_id, UserInteraction.interaction_type, UserInteraction.created_at)
        .where(UserInteraction.user_id == user_id)
    )
    for aid, kind, ts in rows.all():
        if kind == InteractionType.DISLIKE:
            disliked.add(aid)
        elif kind == InteractionType.SKIP or as_utc(ts) >= now - timedelta(days=7):
            seen.add(aid)
    prev = await db.execute(
        select(EditionStory.article_id).join(DailyEdition, DailyEdition.id == EditionStory.edition_id)
        .where(DailyEdition.user_id == user_id, DailyEdition.edition_date >= (now - timedelta(days=3)).date(),
               DailyEdition.is_fallback.is_(False))
    )
    seen.update(aid for (aid,) in prev.all())
    return seen, disliked


async def _candidates(
    db: AsyncSession, qvec: list[float] | None, cfg: BudgetCfg, s: Settings, now: datetime, exclude: set[uuid.UUID],
    place: article_repo.Place = None,
) -> tuple[list[Article], dict[uuid.UUID, float]]:
    pool: dict[uuid.UUID, Article] = {}
    sims: dict[uuid.UUID, float] = {}
    for window in (2, s.article_max_age_days):
        since = now - timedelta(days=window)
        if qvec:
            for a, sim in await article_repo.nearest(db, qvec, since=since, limit=s.candidate_pool_size, canonical_only=True, exclude_ids=exclude or None, place=place):
                pool[a.id], sims[a.id] = a, max(sim, 0.0)
        place_cond = article_repo.about_place(place)
        important = await db.execute(
            select(Article).where(Article.duplicate_of_id.is_(None), Article.published_at >= since, Article.published_at <= now,
                                  *([place_cond] if place_cond is not None else []))
            .order_by(Article.coverage_count.desc(), Article.source_priority.desc(), Article.published_at.desc()).limit(40)
        )
        for a in important.scalars():
            if a.id not in exclude:
                pool.setdefault(a.id, a)
        if len(pool) >= cfg.total * 3:
            break
    return list(pool.values()), sims


async def _build_scored(
    db: AsyncSession, user: User, cfg: BudgetCfg, now: datetime, prefs_eff: dict, engaged: list[tuple[Article, datetime]],
    seen: set[uuid.UUID], disliked: set[uuid.UUID],
) -> list[Scored]:
    s, embedder = get_settings(), get_embedder()
    prefs = {t: p.score for t, p in prefs_eff.items() if p.score > 0.02}
    top = sorted(prefs.items(), key=lambda kv: kv[1], reverse=True)[:6]

    # 1. query vector from interests + recent reading
    qvec: list[float] | None = None
    try:
        if top or engaged:
            topic_vecs = await _topic_vectors(embedder, [t for t, _ in top]) if top else {}
            engaged_emb = await article_repo.embeddings_for(db, [a.id for a, _ in engaged[:10]])
            vecs = [topic_vecs[t] for t, _ in top]
            weights = [score for _, score in top]
            boost = 0.5 * (sum(weights) or 1.0) / max(len(engaged_emb), 1)
            for emb in engaged_emb.values():
                vecs.append(emb)
                weights.append(boost)
            qvec = mean_vector(vecs, weights)
    except AIProviderError as exc:
        log_event(logger, "edition_query_embedding_failed", logging.WARNING, error=str(exc))

    # 2. retrieve
    # Disliked and already-read stories are never re-served; merely-listed ones are only penalised.
    arts, sims = await _candidates(db, qvec, cfg, s, now, disliked | {a.id for a, _ in engaged}, user_place(user))
    arts = [a for a in arts if as_utc(a.published_at) <= now]  # a paper never contains tomorrow's news
    if not arts:
        raise NoArticlesError()
    ids = [a.id for a in arts]
    topics = await article_repo.topics_for(db, ids)
    embs = await article_repo.embeddings_for(db, ids)
    for a in arts:
        if a.id not in sims:
            sims[a.id] = max(cosine(qvec, embs[a.id]), 0.0) if (qvec and a.id in embs) else 0.0

    # 3. rerank (optional, blended into the semantic score)
    query_text = " ".join([t for t, _ in top] + [a.title for a, _ in engaged[:5]]).strip()
    rerank_scores = [0.0] * len(arts)
    if query_text and s.reranker_blend > 0:
        try:
            rerank_scores = await get_reranker().rerank(query_text, [f"{a.title}. {a.description or ''}" for a in arts])
        except Exception as exc:  # noqa: BLE001 - reranking is an enhancement, never a requirement
            log_event(logger, "rerank_failed", logging.WARNING, error=type(exc).__name__)

    cands = [
        Candidate(
            article_id=str(a.id), title=a.title, source_name=a.source_name, published_at=as_utc(a.published_at),
            topics=topics.get(a.id, {}), semantic=(1 - s.reranker_blend) * sims[a.id] + s.reranker_blend * rr,
            coverage=a.coverage_count, priority=a.source_priority, embedding=embs.get(a.id), category=a.category,
        )
        for a, rr in zip(arts, rerank_scores)
    ]
    scored = score_candidates(cands, prefs, {str(i) for i in seen}, Weights.from_settings(s), now)
    return drop_near_duplicates(scored[:100], embedder.duplicate_similarity, s.duplicate_title_threshold)


async def _detect_changes(
    db: AsyncSession, engaged: list[tuple[Article, datetime]], now: datetime, limit: int, disliked: set[uuid.UUID],
    place: article_repo.Place = None,
) -> list[ChangedPair]:
    """Find fresh articles that continue a story the user already read."""
    if not engaged or limit <= 0:
        return []
    s, embedder = get_settings(), get_embedder()
    engaged_ids = {a.id for a, _ in engaged}
    embs = await article_repo.embeddings_for(db, [a.id for a, _ in engaged[:12]])
    best: dict[uuid.UUID, ChangedPair] = {}
    for prev, _ in engaged[:12]:
        emb = embs.get(prev.id)
        if emb is None:
            continue
        cluster_ids = {prev.id, prev.duplicate_of_id} - {None}
        prev_pub = as_utc(prev.published_at)
        hits = await article_repo.nearest(db, emb, since=prev_pub, limit=6, exclude_ids=engaged_ids | disliked | cluster_ids, canonical_only=True, place=place)
        for new, sim in hits:
            new_pub = as_utc(new.published_at)
            if sim < embedder.story_similarity or new_pub <= prev_pub + timedelta(hours=1) or new_pub < now - timedelta(hours=36) or new_pub > now:
                continue
            if is_same_story(prev.title, new.title, sim, embedder.duplicate_similarity, s.duplicate_title_threshold):
                continue  # a rewrite of the same report, not an update
            if new.id not in best or sim > best[new.id].similarity:
                best[new.id] = ChangedPair(new, prev, sim)
    return sorted(best.values(), key=lambda p: p.similarity, reverse=True)[:limit]


def _primary_topic(sc: Scored, prefs: dict[str, float]) -> str | None:
    best = max(((t, c * prefs.get(t, 0.0)) for t, c in sc.cand.topics.items()), key=lambda x: x[1], default=(None, 0.0))
    return best[0] if best[1] > 0 else None


async def plan_edition(db: AsyncSession, user: User, cfg: BudgetCfg, now: datetime) -> list[Planned]:
    """Return the ordered stories (without copy)."""
    s = get_settings()
    prefs_eff = await preference_service.effective_prefs(db, user.id, now)
    prefs = {t: p.score for t, p in prefs_eff.items() if p.score > 0.02}
    counts = await preference_service.recent_topic_counts(db, user.id)
    engaged = await preference_service.recent_interacted_articles(db, user.id, days=7)
    seen, disliked = await _history(db, user.id, now)

    scored = await _build_scored(db, user, cfg, now, prefs_eff, engaged, seen, disliked)
    by_id = {sc.cand.article_id: sc for sc in scored}

    pairs = await _detect_changes(db, engaged, now, cfg.changed_max + 2, disliked, user_place(user))
    # Followed threads come first: significant, fresh, unread updates outrank inferred follow-ups.
    updates = await thread_service.updates_for_user(db, user.id, now, {a.id for a, _ in engaged} | disliked)
    if (place := user_place(user)) is not None:  # a country filter means that country's news only, followed threads included
        local = set((await db.execute(select(Article.id).where(Article.id.in_([u.article.id for u in updates]), article_repo.about_place(place)))).scalars()) if updates else set()
        updates = [u for u in updates if u.article.id in local]
    followed = [ChangedPair(u.article, u.previous, 1.0, u.thread.id, u.thread.title, u.change) for u in updates]
    taken = {p.new.id for p in followed}
    pairs = followed + [p for p in pairs if p.new.id not in taken]
    alloc = allocate(cfg, len(pairs), s.mix_strongest, s.mix_other, s.mix_important, s.mix_bubble)
    pairs = pairs[: alloc.changed]
    changed_ids = {str(p.new.id) for p in pairs}

    used: set[str] = set(changed_ids)
    chosen_embs: list[list[float]] = [by_id[i].cand.embedding for i in changed_ids if i in by_id and by_id[i].cand.embedding]
    weights = Weights.from_settings(s)

    def available(pool: list[Scored]) -> list[Scored]:
        out = []
        for sc in pool:
            if sc.cand.article_id in used:
                continue
            if sc.cand.embedding and any(cosine(sc.cand.embedding, e) >= CROSS_SECTION_SIMILARITY for e in chosen_embs):
                continue
            out.append(sc)
        return out

    def take(pool: list[Scored], k: int, key=lambda x: x.score) -> list[Scored]:
        if k <= 0:
            return []
        picks = select_diverse(available(pool), k, weights, key=key)
        for p in picks:
            used.add(p.cand.article_id)
            if p.cand.embedding:
                chosen_embs.append(p.cand.embedding)
        return picks

    art_rows = await article_repo.get_many(db, [uuid.UUID(sc.cand.article_id) for sc in scored])
    articles = {str(k): v for k, v in art_rows.items()}

    plan: list[Planned] = []

    def add(sc_list: list[Scored], section: Section, stype: str, **kw) -> None:
        for sc in sc_list:
            a = articles[sc.cand.article_id]
            plan.append(Planned(a, section, stype, explain.build_reasons(
                sc.cand.topics, prefs_eff, counts, as_utc(a.published_at), a.coverage_count, now,
                bubble=section == Section.BEYOND_YOUR_BUBBLE, **kw)))

    # MAIN STORY: best blend of personal relevance and general importance
    main = take(scored[:30], 1, key=lambda x: x.score + 0.6 * x.importance)
    add(main, Section.MAIN_STORY, "lead")

    # YOUR INTERESTS
    top3 = [t for t, _ in sorted(prefs.items(), key=lambda kv: kv[1], reverse=True)[:3]]
    strongest_pool = [x for x in scored if _primary_topic(x, prefs) in top3]
    other_pool = [x for x in scored if x.affinity > 0 and _primary_topic(x, prefs) not in top3]
    add(take(strongest_pool, alloc.strongest), Section.YOUR_INTERESTS, "standard")
    add(take(other_pool, alloc.other), Section.YOUR_INTERESTS, "standard")

    # WHAT CHANGED
    for p in pairs:
        sc = by_id.get(str(p.new.id))
        topics = sc.cand.topics if sc else {}
        plan.append(Planned(p.new, Section.WHAT_CHANGED, "update", explain.build_reasons(
            topics, prefs_eff, counts, as_utc(p.new.published_at), p.new.coverage_count, now, follows_up_on=p.previous.title,
            follows_thread=p.thread_title),
            previous=p.previous, thread_id=p.thread_id, thread_title=p.thread_title, change=p.change))

    # BEYOND YOUR BUBBLE: significant stories the user wouldn't normally see
    outside = [x for x in scored if x.affinity < s.bubble_pref_threshold and (x.cand.coverage >= 2 or x.cand.priority >= 7)]
    if not available(outside):
        outside = sorted(scored[:40], key=lambda x: x.affinity)[:15]
    bubble = take(outside, alloc.bubble, key=lambda x: x.importance)
    # QUICK READS: remaining important stories
    quick = take(scored, alloc.important, key=lambda x: x.importance + 0.3 * x.score)

    # top up if pools were too small
    target = cfg.total
    have = len(plan) + len(bubble) + len(quick)
    topup = take(scored, max(target - have, 0))
    add(topup, Section.QUICK_READS if cfg.quick else Section.YOUR_INTERESTS, "brief" if cfg.quick else "standard")
    add(quick, Section.QUICK_READS, "brief")
    add(bubble, Section.BEYOND_YOUR_BUBBLE, "outside")

    order = [Section.MAIN_STORY, Section.YOUR_INTERESTS, Section.WHAT_CHANGED, Section.QUICK_READS, Section.BEYOND_YOUR_BUBBLE]
    plan.sort(key=lambda p: order.index(p.section))

    # Other outlets covering the same story (for "also reported by" attribution)
    ids = [p.article.id for p in plan]
    if ids:
        dups = await db.execute(select(Article.duplicate_of_id, Article.id).where(Article.duplicate_of_id.in_(ids)))
        cluster: dict[uuid.UUID, list[str]] = {}
        for canon, did in dups.all():
            cluster.setdefault(canon, []).append(str(did))
        for p in plan:
            p.related_ids = cluster.get(p.article.id, [])[:3]
    return plan

