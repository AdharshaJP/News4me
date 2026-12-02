"""How a discussion earns a place in Trending and Top. Pure rules: no database, no clock of their own.

Design goals, in order:
1. Raw upvotes alone never make a discussion trend. What counts is how many DIFFERENT readers engaged (replying, reacting,
   saving), and votes only add a small, logarithmic bonus on top.
2. One reader cannot push a discussion up: the author's own activity is ignored, each reader counts once per kind of
   engagement, and a reader's replies stop adding after the third.
3. A discussion needs at least `min_readers` different people besides its author before it can trend or rank.
4. Trending cools down with time (half-life, default 12 hours); Top uses the same engagement without cooling.
5. Open reports halve the score each, so a contested discussion does not get amplified.
Weights are named constants below, so they can be read, argued about and tuned in one place.
"""
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone

W_REPLIER = 3.0  # a different reader who replied (the strongest signal: someone took the time to write)
W_REPLY_EXTRA = 0.75  # each further reply by the same reader, up to MAX_REPLIES_COUNTED in total
MAX_REPLIES_COUNTED = 3
W_REACTOR = 1.0  # a different reader who reacted (any kind, once)
W_SAVER = 1.0  # a different reader who saved it for later (counted up to MAX_SAVERS)
MAX_SAVERS = 10
W_VOTES = 0.5  # applied to log(1 + net upvotes): a bonus, never the main reason to rank
REPORT_HALVING = 0.5  # multiplied in for each open report


@dataclass
class Engagement:
    """What readers other than the author did with one discussion. Built by the service; read by `score`."""

    replies: dict = field(default_factory=dict)  # reader id -> how many visible replies they wrote
    reactors: set = field(default_factory=set)
    savers: set = field(default_factory=set)
    net_up: int = 0  # up_count - down_count of the post and its replies, never below zero
    open_reports: int = 0

    def distinct_readers(self) -> int:
        return len(set(self.replies) | self.reactors | self.savers)


def raw(e: Engagement) -> float:
    total = 0.0
    for n in e.replies.values():
        total += W_REPLIER + W_REPLY_EXTRA * (min(n, MAX_REPLIES_COUNTED) - 1)
    total += W_REACTOR * len(e.reactors)
    total += W_SAVER * min(len(e.savers), MAX_SAVERS)
    total += W_VOTES * math.log1p(max(0, e.net_up))
    return total * (REPORT_HALVING ** e.open_reports)


def top_score(e: Engagement, min_readers: int) -> float:
    """Engagement with no cooling. Zero until enough different readers took part."""
    if e.distinct_readers() < min_readers:
        return 0.0
    return round(math.log1p(raw(e)), 6)


def trend_score(e: Engagement, last_activity: datetime, now: datetime, half_life_hours: float, min_readers: int) -> float:
    base = top_score(e, min_readers)
    if base == 0.0:
        return 0.0
    if last_activity.tzinfo is None:
        last_activity = last_activity.replace(tzinfo=timezone.utc)
    age_hours = max(0.0, (now - last_activity).total_seconds() / 3600)
    return round(base * 0.5 ** (age_hours / max(half_life_hours, 0.1)), 6)


def since(period: str, now: datetime) -> datetime:
    from datetime import timedelta

    return now - {"day": timedelta(days=1), "week": timedelta(days=7), "month": timedelta(days=30)}[period]
