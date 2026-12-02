"""Unit tests for the pure (no I/O) building blocks: learning, ranking, composing, dedup, grounding."""
from datetime import datetime, timedelta, timezone

import pytest

from app.ai.embeddings import HashingEmbeddings, cosine
from app.ai.grounding import extractive_summary, numbers_grounded
from app.core.config import Settings
from app.models.activity import InteractionType
from app.news import dedup
from app.news.topics import classify
from app.personalization import learning
from app.personalization.composer import BUDGETS, allocate
from app.personalization.keyphrases import extract_keyphrases
from app.personalization.ranking import (
    Candidate,
    Weights,
    drop_near_duplicates,
    freshness,
    score_candidates,
    select_diverse,
    topic_affinity,
)

S = Settings()
NOW = datetime(2026, 10, 1, 12, tzinfo=timezone.utc)


# ---------- learning ----------
def test_single_interaction_is_a_small_nudge():
    d = learning.apply_interaction(0.0, None, NOW, InteractionType.LIKE, 1.0, S)
    assert 0 < d <= 0.1 + 1e-9


def test_dislike_lowers_and_confidence_scales():
    full = learning.apply_interaction(0.0, None, NOW, InteractionType.DISLIKE, 1.0, S)
    half = learning.apply_interaction(0.0, None, NOW, InteractionType.DISLIKE, 0.5, S)
    assert full < half < 0


def test_learning_is_capped():
    d = 0.0
    for _ in range(100):
        d = learning.apply_interaction(d, NOW, NOW, InteractionType.LIKE, 1.0, S)
    assert d == pytest.approx(S.pref_learned_cap)


def test_old_signal_decays():
    old = NOW - timedelta(days=S.pref_decay_half_life_days)
    assert learning.decayed_delta(0.2, old, NOW, S) == pytest.approx(0.1)
    assert learning.effective_score(0.5, 0.2, old, NOW, S) == pytest.approx(0.6)


def test_effective_score_clamped():
    assert learning.effective_score(0.9, 0.4, NOW, NOW, S) == 1.0
    assert learning.effective_score(0.1, -0.4, NOW, NOW, S) == 0.0


# ---------- ranking ----------
def cand(i, title="t", source="A", hours=1, topics=None, sem=0.5, cov=1, prio=5, emb=None):
    return Candidate(str(i), title, source, NOW - timedelta(hours=hours), topics or {"AI": 1.0}, sem, cov, prio, emb)


W = Weights.from_settings(S)


def test_freshness_halves_per_half_life():
    assert freshness(NOW - timedelta(hours=W.freshness_half_life_hours), NOW, W.freshness_half_life_hours) == pytest.approx(0.5)


def test_personal_topics_outrank_others_at_equal_similarity():
    ranked = score_candidates([cand(1, topics={"Sports": 1.0}), cand(2, topics={"AI": 1.0})], {"AI": 0.8}, set(), W, NOW)
    assert ranked[0].cand.article_id == "2"


def test_already_seen_is_penalised():
    ranked = score_candidates([cand(1), cand(2)], {"AI": 0.8}, {"1"}, W, NOW)
    assert ranked[0].cand.article_id == "2"


def test_topic_affinity_uses_best_match():
    assert topic_affinity({"AI": 0.5, "Sports": 1.0}, {"AI": 0.8}) == pytest.approx(0.4)
    assert topic_affinity({}, {"AI": 1}) == 0


def test_select_diverse_prefers_new_sources():
    scored = score_candidates([cand(1, source="A", sem=.62), cand(2, source="A", sem=.61), cand(3, source="B", sem=.60)], {}, set(), W, NOW)
    picks = select_diverse(scored, 2, W)
    assert {p.cand.source_name for p in picks} == {"A", "B"}


def test_select_diverse_penalises_near_duplicate_embeddings():
    e = HashingEmbeddings(64)._vec
    same = e("lumen labs atlas pricing agents")
    other = e("cricket championship final riverside")
    scored = score_candidates([cand(1, source="A", sem=.9, emb=same), cand(2, source="B", sem=.89, emb=same), cand(3, source="C", sem=.7, emb=other)], {}, set(), W, NOW)
    picks = select_diverse(scored, 2, W)
    assert "3" in {p.cand.article_id for p in picks}


def test_drop_near_duplicates_keeps_best():
    a = cand(1, title="Lumen Labs opens Atlas-2 registration", sem=.9)
    b = cand(2, title="Lumen Labs opens Atlas-2 registration today", sem=.8)
    c = cand(3, title="Cricket final won by Riverside", sem=.7)
    scored = score_candidates([a, b, c], {}, set(), W, NOW)
    kept = drop_near_duplicates(scored, 0.95, 0.7)
    assert [k.cand.article_id for k in kept] == ["1", "3"]


# ---------- composer ----------
@pytest.mark.parametrize("budget", [2, 5, 10, 20])
def test_allocation_fills_budget_and_always_has_a_bubble(budget):
    cfg = BUDGETS[budget]
    a = allocate(cfg, 5, S.mix_strongest, S.mix_other, S.mix_important, S.mix_bubble)
    assert a.bubble >= 1
    assert 1 + a.strongest + a.other + a.important + a.bubble + a.changed == cfg.total
    assert a.changed <= cfg.changed_max


def test_two_minute_edition_has_no_quick_reads_slots():
    a = allocate(BUDGETS[2], 0, .4, .25, .2, .15)
    assert a.important == 0


def test_budgets_grow_monotonically():
    totals = [BUDGETS[b].total for b in (2, 5, 10, 20)]
    assert totals == sorted(totals) and BUDGETS[10].total == 12
    assert BUDGETS[2].summary_sentences == 1 <= BUDGETS[20].summary_sentences


# ---------- dedup / topics / grounding ----------
def test_url_normalisation_strips_tracking():
    assert dedup.normalize_url("HTTPS://Example.com/a/b/?utm_source=x&id=3#frag") == "https://example.com/a/b?id=3"


def test_content_hash_ignores_case_and_punctuation():
    assert dedup.content_hash("Big News!", "Something happened.") == dedup.content_hash("big news", "something   happened")


def test_title_similarity():
    assert dedup.title_similarity("Six nations sign trade corridor deal", "Trade corridor deal signed by six nations") > 0.6
    assert dedup.title_similarity("Cricket final", "Central bank holds rates") < 0.3


def test_classify_assigns_expected_topics():
    t = classify("Lumen Labs unveils AI agent model", "A new LLM for enterprise", "technology")
    assert "AI" in t and "Technology" in t
    assert "World" in classify("zzz qqq")  # never untagged


async def test_hashing_embeddings_are_normalised_and_related_texts_closer():
    emb = HashingEmbeddings(384)
    a, b, c = await emb.embed(["AI agent pricing announced", "pricing for the AI agent", "cricket final result"])
    assert cosine(a, a) == pytest.approx(1.0) and cosine(a, b) > cosine(a, c)


def test_numbers_grounding():
    assert numbers_grounded("It raised $40 million", "raised $40 million in Series B")
    assert not numbers_grounded("It raised $50 million", "raised $40 million in Series B")
    assert numbers_grounded("4,000 jobs", "cut 4000 jobs")


def test_extractive_summary_uses_only_source_text():
    out = extractive_summary("T", "First sentence here. Second one follows. Third.", None, 2)
    assert out == "First sentence here. Second one follows."
    assert extractive_summary("Only title", None, None, 2) == "Only title"


def test_keyphrases_prefer_repeated_proper_nouns():
    out = extract_keyphrases(["Lumen Labs opens Atlas-2 registration", "Lumen Labs prices Atlas-2", "Cricket final"], 3)
    assert out[0] == "Lumen Labs"
