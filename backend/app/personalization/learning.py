"""Gradual, decaying preference learning. Pure functions; no I/O."""
from datetime import datetime

from app.core.config import Settings
from app.models.activity import InteractionType


def interaction_delta(kind: InteractionType, s: Settings) -> float:
    return {
        InteractionType.OPEN: s.pref_delta_open,
        InteractionType.READ: s.pref_delta_read,
        InteractionType.SAVE: s.pref_delta_save,
        InteractionType.LIKE: s.pref_delta_like,
        InteractionType.DISLIKE: s.pref_delta_dislike,
        InteractionType.SKIP: s.pref_delta_skip,
        InteractionType.SHARE: s.pref_delta_share,
        InteractionType.FOLLOW: s.pref_delta_follow,
    }[kind]


def decay_factor(last_updated: datetime | None, now: datetime, half_life_days: float) -> float:
    if last_updated is None:
        return 1.0
    if last_updated.tzinfo is None:
        last_updated = last_updated.replace(tzinfo=now.tzinfo)
    days = max((now - last_updated).total_seconds() / 86400, 0.0)
    return 0.5 ** (days / half_life_days)


def decayed_delta(delta: float, last_updated: datetime | None, now: datetime, s: Settings) -> float:
    return delta * decay_factor(last_updated, now, s.pref_decay_half_life_days)


def apply_interaction(
    current_delta: float,
    last_updated: datetime | None,
    now: datetime,
    kind: InteractionType,
    topic_confidence: float,
    s: Settings,
) -> float:
    """New learned delta after one interaction. Old signal decays first, then the nudge is
    added (scaled by how strongly the article belongs to the topic) and capped, so no single
    interaction can swing the profile."""
    base = decayed_delta(current_delta, last_updated, now, s)
    nudged = base + interaction_delta(kind, s) * max(0.0, min(1.0, topic_confidence))
    return max(-s.pref_learned_cap, min(s.pref_learned_cap, nudged))


def effective_score(base: float, delta: float, last_updated: datetime | None, now: datetime, s: Settings) -> float:
    return max(0.0, min(1.0, base + decayed_delta(delta, last_updated, now, s)))
