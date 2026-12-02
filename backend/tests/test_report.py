import re
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.activity import InteractionType, UserInteraction
from app.models.archive import EditionSnapshot
from app.models.article import Article, ArticleTopic
from app.models.user import User
from app.personalization import report as r
from app.services import edition_service
from app.services.report_service import _pick_snapshots, _walk_shown
from tests.conftest import onboard, register

# ------------------------------------------------------------------ pure logic


def test_wording_helpers():
    assert r.stories(1) == "1 story" and r.stories(2) == "2 stories" and r.plural(1, "edition") == "1 edition" and r.plural(3, "outlet") == "3 outlets"
    assert [r.amount_word(x) for x in (0.9, 0.5, 0.49, 0.25, 0.24, 0.1, 0.09, 0.0)] == ["most", "most", "a good share", "a good share", "some", "some", "a little", "a little"]


def test_primary_topic_is_stable_and_handles_empty():
    assert r.primary_topic({}) is None
    assert r.primary_topic({"AI": 0.6, "Technology": 0.9}) == "Technology"
    assert r.primary_topic({"Science": 0.5, "AI": 0.5}) == "AI"  # ties: alphabetical, so the answer never flips between runs


def test_count_by_topic_counts_each_article_once_and_skips_untagged():
    topics = {"a": {"AI": 0.9, "Technology": 0.8}, "b": {"AI": 0.7}, "c": {}}
    assert r.count_by_topic(topics, {"a", "b", "c", "missing"}) == Counter({"AI": 2})


def test_reading_headline():
    assert r.reading_headline(Counter()) == "Nothing to report yet."
    assert r.reading_headline(Counter({"AI": 6, "Science": 2})) == "Most of your reading this week was about AI (6 stories of 8)."
    assert r.reading_headline(Counter({"AI": 5})) == "Most of your reading this week was about AI (5 stories of 5)."
    assert r.reading_headline(Counter({"AI": 3, "Science": 2, "Sports": 2})) == "Your reading was spread across 3 topics, led by AI (3 stories)."


def test_shifts_need_real_movement_backed_by_more_than_one_story():
    now, before = Counter({"AI": 3, "Science": 2, "Sports": 1}), Counter({"Sports": 3, "AI": 1})
    got = {s["topic"]: s["direction"] for s in r.compute_shifts(now, before)}
    assert got == {"Sports": "less", "Science": "new", "AI": "more"}
    # a single story is never a trend, and an unchanged count is never "more" or "less" just because the mix changed
    assert r.compute_shifts(Counter({"AI": 4, "Health": 1}), Counter({"AI": 4})) == []
    # AI's share of your reading rose (25% to 75%) but you read fewer AI stories, so it is not "more"; Science really did fall
    out = r.compute_shifts(Counter({"AI": 3, "Sci": 1}), Counter({"AI": 4, "Sci": 8}))
    assert [(x["topic"], x["direction"]) for x in out] == [("Sci", "less")]
    # a one-story difference is noise even when the shares moved
    assert r.compute_shifts(Counter({"Sports": 3, "Ent": 2, "Gaming": 1}), Counter({"Sports": 4, "Ent": 1})) == []
    # steady reading says nothing
    assert r.compute_shifts(Counter({"AI": 3, "Sports": 3}), Counter({"AI": 3, "Sports": 3})) == []
    # a topic read twice last week and not at all now has "dropped off"
    out = r.compute_shifts(Counter({"AI": 5}), Counter({"AI": 3, "Sports": 2}))
    assert {s["topic"]: s["direction"] for s in out} == {"Sports": "dropped", "AI": "more"}  # AI rose from 3 to 5 stories as well
    assert r.compute_shifts(Counter(), Counter({"AI": 3})) == [] and r.compute_shifts(Counter({"AI": 3}), Counter()) == []


def test_shift_wording_is_plain():
    assert r.shift_text("Science", "new", 2, 0) == "Science is new in your reading this week (2 stories)."
    assert r.shift_text("Sports", "dropped", 0, 3) == "You read no Sports this week, after 3 stories the week before."
    assert r.shift_text("AI", "more", 4, 1) == "You read more AI than the week before: 4 stories this week, 1 story last week."
    assert r.shift_text("AI", "less", 1, 4) == "You read less AI than the week before: 1 story this week, 4 stories last week."
    assert r.shifts_headline([]) == "Your reading was steady compared with last week."


@pytest.mark.parametrize("reasons,section,kind", [
    (["You follow this story: “Lumen Labs”", "You follow AI"], "WHAT_CHANGED", "followed_story"),  # most specific wins
    (["You follow AI", "It follows up on a story you read: “X”"], "WHAT_CHANGED", "follow_up"),
    (["You don't usually read this topic, but we included it because it is significant today."], "BEYOND_YOUR_BUBBLE", "beyond_bubble"),
    (["You follow AI"], "BEYOND_YOUR_BUBBLE", "beyond_bubble"),  # the section decides even if a reason also matches
    (["You follow Science", "This is a recent development"], "YOUR_INTERESTS", "followed_topic"),
    (["You've shown interest in Health"], "YOUR_INTERESTS", "learned_interest"),
    (["You have recently read related stories"], "YOUR_INTERESTS", "learned_interest"),
    (["This topic has become more relevant to you"], "YOUR_INTERESTS", "learned_interest"),
    (["It is being reported by 3 outlets", "This is a recent development"], "QUICK_READS", "widely_reported"),
    ([], "QUICK_READS", "widely_reported"),
])
def test_driver_classification(reasons, section, kind):
    assert r.classify_driver(reasons, section) == kind


def test_followed_topic_names_ignore_followed_stories():
    reasons = ["You follow this story: “Lumen Labs”", "You follow AI", "You follow Startups", "You've shown interest in Health"]
    assert r.followed_topic_names(reasons) == ["AI", "Startups"]


def test_driver_text_agrees_with_the_count():
    assert r.driver_text("beyond_bubble", 3) == "3 stories were beyond your usual topics, included because they were significant."
    assert r.driver_text("followed_topic", 2) == "2 stories came from topics you follow."
    assert r.driver_text("beyond_bubble", 1) == "1 story was beyond your usual topics, included because it was significant."
    assert r.driver_text("widely_reported", 1) == "1 story was included because it was widely reported."
    assert r.driver_text("widely_reported", 4) == "4 stories were included because they were widely reported."
    assert r.edition_headline(1, 12) == "Across 1 edition you opened, we printed 12 stories."


@pytest.mark.parametrize("counts,verdict", [
    (Counter({"A": 7, "B": 2, "C": 1}), "narrow"),  # one outlet is most of it
    (Counter({"A": 3, "B": 3}), "narrow"),  # only two outlets
    (Counter({"A": 2, "B": 2, "C": 1, "D": 1}), "wide"),
    (Counter({"A": 2, "B": 2, "C": 1}), "balanced"),
    (Counter({"A": 3}), "balanced"),  # too little to judge
    (Counter(), "balanced"),
])
def test_source_verdict(counts, verdict):
    assert r.source_verdict(counts) == verdict


def test_sources_headline():
    assert r.sources_headline(Counter({"Harbor Wire": 7, "B": 3}), "narrow") == "Most of what you read came from Harbor Wire (7 of 10 stories)."
    assert r.sources_headline(Counter({"A": 1, "B": 1, "C": 1, "D": 1}), "wide") == "You read stories from 4 different outlets, a wide spread."
    assert r.sources_headline(Counter({"A": 1, "B": 1, "C": 1}), "balanced") == "You read stories from 3 outlets."


def test_blind_spots_compare_with_your_own_usual_rate():
    major = {"w1": "World", "w2": "World", "f1": "Finance", "f2": "Finance", "t1": "Tech", "t2": "Tech"}
    shown = set(major) | {"x1", "x2", "x3", "x4"}
    opened = {"t1", "t2", "f1", "x1", "x2", "x3", "x4"}  # overall rate 7/10 = 0.7
    out = {b["topic"]: b for b in r.find_blind_spots(major, shown, opened, set())}
    # World: 0 of 2 opened. Finance: 1 of 2 (0.5) is above half of your usual 0.7 (0.35), so it is not flagged. Tech: all opened.
    assert set(out) == {"World"}
    assert out["World"]["opened"] == 0 and out["World"]["text"] == "2 big stories about World appeared in your editions and you opened none of them."


def test_blind_spot_boundaries():
    shown = {f"a{i}" for i in range(10)}
    # a topic with a single big story is never a blind spot
    assert r.find_blind_spots({"a0": "World"}, shown, {"a1"}, set()) == []
    # you opened nothing from your editions: there is no "usual" to compare with
    assert r.find_blind_spots({"a0": "World", "a1": "World"}, shown, set(), set()) == []
    assert r.find_blind_spots({}, set(), {"a1"}, set()) == []
    # exactly half your usual rate qualifies, a little above does not
    major = {"a0": "World", "a1": "World"}
    opened = {"a0"} | {f"a{i}" for i in range(2, 10)}  # overall 9/10 = 0.9; World 1/2 = 0.5 > 0.45
    assert r.find_blind_spots(major, shown, opened, set()) == []
    opened = {"a0"} | {f"a{i}" for i in range(2, 6)}  # overall 5/10 = 0.5; World 1/2 = 0.5 > 0.25
    assert r.find_blind_spots(major, shown, opened, set()) == []
    major4 = {"a0": "World", "a1": "World", "a2": "World", "a3": "World"}
    opened = {"a0"} | {f"a{i}" for i in range(4, 10)}  # overall 7/10 = 0.7; World 1/4 = 0.25 <= 0.35
    only = r.find_blind_spots(major4, shown, opened, set())
    assert [b["topic"] for b in only] == ["World"] and only[0]["text"].endswith("you opened only 1 of them.") and only[0]["unopened"] == ["a1", "a2", "a3"]


def test_blind_spots_respect_dislikes_and_are_capped_and_ordered():
    shown = {f"s{i}" for i in range(30)}
    topics = ["A", "B", "C", "D", "E"]
    major = {f"s{i}": topics[i // 2] for i in range(10)}  # five topics, two big stories each, none opened
    opened = {f"s{i}" for i in range(10, 30)}
    got = r.find_blind_spots(major, shown, opened, {"A"})
    assert [b["topic"] for b in got] == ["B", "C", "D"]  # A excluded (disliked); capped at 3; ties in name order
    assert r.find_blind_spots(major, shown, opened, set(topics)) == []


# ------------------------------------------------------------------ snapshot helpers


def snap(day, budget, version, content=None):
    return SimpleNamespace(edition_date=day, reading_budget=budget, version=version, content=content or {"id": f"{day}-{budget}-{version}"})


def test_one_snapshot_per_day_reader_length_latest_printing():
    d1, d2 = datetime(2026, 10, 1).date(), datetime(2026, 10, 2).date()
    rows = [snap(d1, 2, 1), snap(d1, 10, 1), snap(d1, 10, 2), snap(d2, 5, 1), snap(d2, 20, 1)]
    got = [c["id"] for c in _pick_snapshots(rows, 10)]
    assert got == ["2026-10-01-10-2", "2026-10-02-5-1"]  # d1: your own length, latest printing; d2: 5 minutes is closer to 10 than 20
    assert _pick_snapshots([], 10) == []


def test_malformed_snapshots_are_skipped_not_fatal():
    good = {"sections": [{"section": "MAIN_STORY", "stories": [{"reasons": ["You follow AI"], "article": {"id": "a1", "coverage_count": 3}}]}]}
    shown = _walk_shown([{"nope": 1}, good, {"sections": [{"stories": [{"article": None}]}]}, {"sections": "x"}])
    assert [(s["id"], s["section"], s["coverage"]) for s in shown] == [("a1", "MAIN_STORY", 3)]


def test_a_story_printed_on_two_days_counts_once_with_its_first_reasons():
    day = lambda reason: {"sections": [{"section": "YOUR_INTERESTS", "stories": [{"reasons": [reason], "article": {"id": "a1"}}]}]}  # noqa: E731
    shown = _walk_shown([day("You follow AI"), day("You follow Science")])
    assert len(shown) == 1 and shown[0]["reasons"] == ["You follow AI"] and shown[0]["coverage"] == 1


# ------------------------------------------------------------------ API


async def uid(session) -> uuid.UUID:
    return (await session.execute(select(User.id))).scalar_one()


async def article(session, title, topic, source="Harbor Wire", coverage=1, extra_topics=None):
    a = Article(title=title, description=title, url=f"https://example.com/{uuid.uuid4().hex}", source_name=source, content_hash=uuid.uuid4().hex,
                published_at=datetime.now(timezone.utc) - timedelta(hours=3), coverage_count=coverage)
    session.add(a)
    await session.flush()
    session.add(ArticleTopic(article_id=a.id, topic=topic, confidence=0.9))
    for t, c in (extra_topics or {}).items():
        session.add(ArticleTopic(article_id=a.id, topic=t, confidence=c))
    await session.commit()
    return a


async def interact(session, user_id, art, days_ago, kind=InteractionType.OPEN):
    session.add(UserInteraction(user_id=user_id, article_id=art.id, interaction_type=kind, created_at=datetime.now(timezone.utc) - timedelta(days=days_ago, minutes=1)))
    await session.commit()


async def printed(session, user_id, items, days_ago=0, budget=10, version=1):
    """items: [(article, section, reasons)] stored the way the archive stores an opened edition."""
    sections: dict = {}
    for art, section, reasons in items:
        sections.setdefault(section, []).append({"reasons": reasons, "article": {"id": str(art.id), "title": art.title, "source_name": art.source_name, "url": art.url, "coverage_count": art.coverage_count}})
    day = edition_service.edition_today() - timedelta(days=days_ago)
    session.add(EditionSnapshot(user_id=user_id, edition_date=day, reading_budget=budget, version=version, content={
        "edition_date": day.isoformat(), "story_count": len(items), "sections": [{"section": s, "stories": st} for s, st in sections.items()]}))
    await session.commit()


async def report(client, h):
    res = await client.get("/api/reports/weekly", headers=h)
    assert res.status_code == 200, res.text
    return res.json()


async def read_many(session, user_id, specs, days_ago=1):
    out = []
    for title, topic, source in specs:
        a = await article(session, title, topic, source)
        await interact(session, user_id, a, days_ago)
        out.append(a)
    return out


async def test_report_requires_login(client):
    assert (await client.get("/api/reports/weekly")).status_code == 401


async def test_new_reader_gets_a_plain_message_not_an_empty_page(client):
    h = await register(client)
    rep = await report(client, h)
    assert rep["status"] == "not_enough" and rep["opened"] == 0 and rep["min_required"] == 5
    assert "Open a few more stories" in rep["message"] and "at least 5" in rep["message"]
    assert all(rep[k] is None for k in ("reading", "shifts", "edition", "sources", "blind_spots"))
    today = edition_service.edition_today()
    assert rep["period_end"] == today.isoformat() and rep["period_start"] == (today - timedelta(days=6)).isoformat()


async def test_the_report_fills_in_at_five_opened_stories(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"Story {i}", "AI", f"Outlet {i}") for i in range(4)])
    rep = await report(client, h)
    assert rep["status"] == "not_enough" and rep["opened"] == 4 and "opened 4 this week" in rep["message"]
    await read_many(session, u, [("Story 5", "AI", "Outlet 5")])
    rep = await report(client, h)
    assert rep["status"] == "ok" and rep["opened"] == 5 and rep["message"] is None


async def test_only_opening_a_story_counts_as_reading_it(client, session):
    h = await register(client)
    u = await uid(session)
    arts = await read_many(session, u, [(f"Story {i}", "AI", "Harbor Wire") for i in range(5)])
    for a in arts:  # likes, saves, follows, skips and shares on top of the opens must not inflate "opened"
        for kind in (InteractionType.LIKE, InteractionType.SAVE, InteractionType.FOLLOW, InteractionType.SKIP, InteractionType.SHARE):
            await interact(session, u, a, 1, kind)
    extra = await article(session, "Only liked", "Science")
    await interact(session, u, extra, 1, InteractionType.LIKE)
    assert (await report(client, h))["opened"] == 5
    await interact(session, u, extra, 1, InteractionType.READ)  # READ counts like OPEN
    assert (await report(client, h))["opened"] == 6


async def test_reading_by_topic_uses_counts_and_plain_amounts(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"AI {i}", "AI", f"O{i}") for i in range(3)] + [(f"Sci {i}", "Science", "S") for i in range(2)] + [("Sport", "Sports", "P")])
    reading = (await report(client, h))["reading"]
    assert [(t["topic"], t["count"], t["amount"]) for t in reading["topics"]] == [("AI", 3, "most"), ("Science", 2, "a good share"), ("Sports", 1, "some")]
    assert reading["headline"] == "Most of your reading this week was about AI (3 stories of 6)."


async def test_a_story_counts_once_even_if_opened_many_times(client, session):
    h = await register(client)
    u = await uid(session)
    arts = await read_many(session, u, [(f"Story {i}", "AI", "H") for i in range(5)])
    for _ in range(4):
        await interact(session, u, arts[0], 2, InteractionType.READ)
    rep = await report(client, h)
    assert rep["opened"] == 5 and rep["reading"]["topics"][0]["count"] == 5


async def test_this_week_versus_last_week(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"AI {i}", "AI", f"O{i}") for i in range(3)] + [(f"Sci {i}", "Science", "S") for i in range(2)] + [("Sport", "Sports", "P")], days_ago=1)
    await read_many(session, u, [(f"Old sport {i}", "Sports", "P") for i in range(3)] + [("Old AI", "AI", "O1")], days_ago=9)
    shifts = (await report(client, h))["shifts"]
    assert {s["topic"]: s["direction"] for s in shifts["items"]} == {"Sports": "less", "Science": "new", "AI": "more"}
    assert [s["topic"] for s in shifts["items"]] == ["Sports", "Science", "AI"]  # biggest movement first
    sports = next(s for s in shifts["items"] if s["topic"] == "Sports")
    assert (sports["this_week"], sports["last_week"]) == (1, 3)
    assert sports["text"] == "You read less Sports than the week before: 1 story this week, 3 stories last week."
    assert shifts["headline"] == "Here is what changed compared with last week."


async def test_shifts_say_so_when_last_week_is_too_thin_to_compare(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"AI {i}", "AI", "H") for i in range(5)])
    await read_many(session, u, [("Old 1", "Sports", "P"), ("Old 2", "Sports", "P")], days_ago=9)
    shifts = (await report(client, h))["shifts"]
    assert shifts["items"] == [] and shifts["headline"] == "There isn't enough reading from last week to compare with yet."


async def test_the_week_boundary_and_the_two_week_horizon(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"Now {i}", "AI", "H") for i in range(5)], days_ago=6.5)  # inside the last 7 days
    await read_many(session, u, [(f"Edge {i}", "Science", "H") for i in range(3)], days_ago=7.5)  # last week: not this week
    await read_many(session, u, [(f"Ancient {i}", "Sports", "H") for i in range(4)], days_ago=15)  # beyond two weeks: ignored entirely
    rep = await report(client, h)
    assert rep["opened"] == 5 and [t["topic"] for t in rep["reading"]["topics"]] == ["AI"]
    assert {s["topic"] for s in rep["shifts"]["items"]} <= {"AI", "Science"} and "Sports" not in str(rep["shifts"])


async def test_source_diversity(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"H{i}", "AI", "Harbor Wire") for i in range(7)] + [("N1", "AI", "Northlight Times"), ("N2", "AI", "Meridian Post")])
    src = (await report(client, h))["sources"]
    assert src["verdict"] == "narrow" and src["outlets"] == 3
    assert src["headline"] == "Most of what you read came from Harbor Wire (7 of 9 stories)."
    assert src["top"][0] == {"name": "Harbor Wire", "count": 7}


async def test_a_wide_spread_of_outlets(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"S{i}", "AI", f"Outlet {i % 5}") for i in range(10)])
    src = (await report(client, h))["sources"]
    assert src["verdict"] == "wide" and src["outlets"] == 5 and src["headline"] == "You read stories from 5 different outlets, a wide spread."


async def test_what_shaped_your_editions_from_the_saved_reasons(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"R{i}", "AI", "H") for i in range(5)])
    mk = lambda t, topic="AI", cov=1: article(session, t, topic, coverage=cov)  # noqa: E731
    items = [
        (await mk("Followed thread"), "WHAT_CHANGED", ["You follow this story: “Lumen Labs”", "This is a recent development"]),
        (await mk("Follow up"), "WHAT_CHANGED", ["It follows up on a story you read: “X”"]),
        (await mk("Topic A", "AI"), "YOUR_INTERESTS", ["You follow AI"]),
        (await mk("Topic B", "Science"), "YOUR_INTERESTS", ["You follow Science", "You follow AI"]),
        (await mk("Learned", "Health"), "YOUR_INTERESTS", ["You've shown interest in Health"]),
        (await mk("Bubble", "World", 3), "BEYOND_YOUR_BUBBLE", ["You don't usually read this topic, but we included it because it is significant today."]),
        (await mk("Wide", "Finance", 4), "QUICK_READS", ["It is being reported by 4 outlets"]),
    ]
    await printed(session, u, items)
    ed = (await report(client, h))["edition"]
    assert ed["editions"] == 1 and ed["stories"] == 7 and ed["headline"] == "Across 1 edition you opened, we printed 7 stories."
    assert {d["kind"]: d["count"] for d in ed["drivers"]} == {"followed_story": 1, "follow_up": 1, "beyond_bubble": 1, "followed_topic": 2, "learned_interest": 1, "widely_reported": 1}
    assert sum(d["count"] for d in ed["drivers"]) == ed["stories"]  # every printed story is accounted for exactly once
    assert [d["kind"] for d in ed["drivers"]][:2] == ["followed_story", "follow_up"]  # stable, meaningful order
    assert ed["followed_topics"] == ["AI", "Science"]


async def test_editions_you_did_not_open_are_not_counted(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"R{i}", "AI", "H") for i in range(5)])
    assert (await report(client, h))["edition"] is None  # no snapshot: nothing was printed for you to open
    assert (await report(client, h))["blind_spots"] is None


async def test_blind_spots_gently_name_big_stories_in_topics_you_skipped(client, session):
    h = await register(client)
    u = await uid(session)
    read = await read_many(session, u, [(f"Tech {i}", "Technology", f"O{i}") for i in range(6)])
    w1, w2 = await article(session, "Six nations sign corridor deal", "World", "Meridian Post", 3), await article(session, "Ceasefire talks resume", "World", "Northlight Times", 2)
    f1 = await article(session, "Central bank signals cut", "Finance", "Pioneer", 2)  # a single big Finance story: not enough to call a blind spot
    small = await article(session, "Minor World item", "World", "X", 1)  # not "big", so not counted
    items = [(a, "YOUR_INTERESTS", ["You follow Technology"]) for a in read] + [(w1, "BEYOND_YOUR_BUBBLE", ["You don't usually read this topic, but we included it because it is significant today."]),
             (w2, "QUICK_READS", ["It is being reported by 2 outlets"]), (f1, "QUICK_READS", []), (small, "QUICK_READS", [])]
    await printed(session, u, items)
    bs = (await report(client, h))["blind_spots"]
    assert bs["headline"] == "Blind spots" and "may have good reasons to skip" in bs["note"] and "nothing here changes your edition" in bs["note"]
    assert [b["topic"] for b in bs["items"]] == ["World"]
    world = bs["items"][0]
    assert (world["shown"], world["opened"]) == (2, 0)
    assert world["text"] == "2 big stories about World appeared in your editions and you opened none of them."
    assert {e["title"] for e in world["examples"]} == {"Six nations sign corridor deal", "Ceasefire talks resume"}


async def test_no_blind_spots_when_you_opened_across_the_big_topics(client, session):
    h = await register(client)
    u = await uid(session)
    read = await read_many(session, u, [(f"Tech {i}", "Technology", f"O{i}") for i in range(5)])
    w1, w2 = await article(session, "World one", "World", "A", 3), await article(session, "World two", "World", "B", 3)
    await interact(session, u, w1, 1)
    await interact(session, u, w2, 1)
    await printed(session, u, [(a, "YOUR_INTERESTS", []) for a in read] + [(w1, "QUICK_READS", []), (w2, "QUICK_READS", [])])
    bs = (await report(client, h))["blind_spots"]
    assert bs["items"] == [] and bs["headline"] == "No blind spots this week" and "No blind spots this week" in bs["note"]


async def test_a_topic_you_told_us_you_dislike_is_not_flagged(client, session):
    h = await register(client)
    u = await uid(session)
    read = await read_many(session, u, [(f"Tech {i}", "Technology", f"O{i}") for i in range(5)])
    w1, w2 = await article(session, "World one", "World", "A", 3), await article(session, "World two", "World", "B", 3)
    await interact(session, u, w1, 1, InteractionType.DISLIKE)
    await printed(session, u, [(a, "YOUR_INTERESTS", []) for a in read] + [(w1, "QUICK_READS", []), (w2, "QUICK_READS", [])])
    assert (await report(client, h))["blind_spots"]["items"] == []


async def test_one_malformed_snapshot_does_not_break_the_report(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"R{i}", "AI", "H") for i in range(5)])
    session.add(EditionSnapshot(user_id=u, edition_date=edition_service.edition_today(), reading_budget=10, version=1, content={"garbage": True}))
    await session.commit()
    rep = await report(client, h)
    assert rep["status"] == "ok" and rep["edition"] is None


async def test_readers_never_see_each_others_reading(client, session):
    a, b = await register(client, "a@example.com"), await register(client, "b@example.com")
    ids = (await session.execute(select(User.id).order_by(User.email))).scalars().all()
    await read_many(session, ids[0], [(f"A{i}", "AI", "H") for i in range(6)])
    assert (await report(client, a))["opened"] == 6
    rep_b = await report(client, b)
    assert rep_b["opened"] == 0 and rep_b["status"] == "not_enough" and rep_b["reading"] is None


async def test_the_report_never_exposes_raw_scores(client, session):
    h = await register(client)
    u = await uid(session)
    await read_many(session, u, [(f"AI {i}", "AI", f"O{i}") for i in range(4)] + [("Sci", "Science", "S")])
    await read_many(session, u, [(f"Old {i}", "Sports", "P") for i in range(3)], days_ago=9)
    body = (await client.get("/api/reports/weekly", headers=h)).text
    assert "score" not in body.lower() and "%" not in body and not re.search(r"\b0\.\d", body) and not re.search(r"\d\.\d+", body)
    walk = lambda o: [k for x in o for k in ([x] + walk(o[x]) if isinstance(o[x], dict) else [x])] if isinstance(o, dict) else []  # noqa: E731
    assert not any("score" in str(k).lower() or "confidence" in str(k).lower() for k in walk((await client.get("/api/reports/weekly", headers=h)).json()))


async def test_end_to_end_with_a_real_edition(client, news):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology", "Startups", "India"))
    ed = (await client.get("/api/editions/today", headers=h)).json()  # opening it saves the snapshot the report reads
    stories = [s for sec in ed["sections"] for s in sec["stories"]]
    for st in stories[:7]:
        res = await client.post("/api/interactions", headers=h, json={"article_id": st["article"]["id"], "interaction_type": "OPEN"})
        assert res.status_code == 201
    rep = await report(client, h)
    assert rep["status"] == "ok" and rep["opened"] == 7
    assert rep["edition"]["stories"] == ed["story_count"] == 12
    assert sum(d["count"] for d in rep["edition"]["drivers"]) == 12
    assert rep["reading"]["topics"] and sum(t["count"] for t in rep["reading"]["topics"]) <= 7
    assert rep["sources"]["outlets"] >= 1 and rep["shifts"]["items"] == []
    assert rep["blind_spots"] is not None
    # reasons shown in the paper are the same ones the report sums up
    assert any(d["kind"] == "beyond_bubble" for d in rep["edition"]["drivers"])
