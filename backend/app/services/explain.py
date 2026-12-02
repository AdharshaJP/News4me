"""Human-readable "Why this story?" reasons built from real signals. Never exposes raw scores."""
from collections import Counter
from datetime import datetime, timezone

from app.services.preference_service import EffPref

BUBBLE_REASON = "You don't usually read this topic, but we included it because it is significant today."


def build_reasons(
    topics: dict[str, float],
    prefs: dict[str, EffPref],
    recent_counts: Counter,
    published_at: datetime,
    coverage: int,
    now: datetime | None = None,
    *,
    bubble: bool = False,
    follows_up_on: str | None = None,
    follows_thread: str | None = None,
    limit: int = 4,
) -> list[str]:
    now = now or datetime.now(timezone.utc)
    if published_at.tzinfo is None:
        published_at = published_at.replace(tzinfo=timezone.utc)
    reasons: list[str] = []

    if bubble:
        reasons.append(BUBBLE_REASON)
    else:
        ranked = sorted(((t, prefs[t]) for t in topics if t in prefs and prefs[t].score > 0.2), key=lambda tp: tp[1].score, reverse=True)
        for topic, p in ranked[:2]:
            reasons.append(f"You follow {topic}" if p.source != "BEHAVIOR" else f"You've shown interest in {topic}")
        if any(recent_counts.get(t, 0) >= 2 for t in topics):
            reasons.append("You have recently read related stories")
        if any(prefs[t].delta > 0.06 for t in topics if t in prefs):
            reasons.append("This topic has become more relevant to you")

    if follows_thread:
        reasons.insert(0, f"You follow this story: “{follows_thread}”")
    if follows_up_on:
        reasons.append(f"It follows up on a story you read: “{follows_up_on}”")
    if (now - published_at).total_seconds() < 24 * 3600:
        reasons.append("This is a recent development")
    if coverage >= 3:
        reasons.append(f"It is being reported by {coverage} outlets")
    if not reasons:
        reasons.append("It is one of today's most-covered stories")
    return reasons[:limit]


def one_line(reasons: list[str]) -> str:
    """Deterministic single-sentence fallback when no LLM phrases the explanation."""
    if reasons == [BUBBLE_REASON]:
        return BUBBLE_REASON
    return "Because " + "; ".join(r[0].lower() + r[1:] for r in reasons).rstrip(".") + "."
