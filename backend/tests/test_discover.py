"""Trending, Top, Most active, Most discussed and the Following feed (community stage C)."""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.models.article import Article
from app.models.discussion import DiscussionPost
from app.services import trending_rules as tr
from app.services import trending_service
from tests.test_discussion import BASE, named, new_post, reply, story, vote

API = "/api"
D = f"{API}/discover"
NOW = datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc)


async def reader(client, name):
    return await named(client, f"{name.lower().replace(' ', '')}@example.com", name)


async def titles(client, h, path, **params):
    r = await client.get(f"{D}/{path}", headers=h, params=params)
    assert r.status_code == 200, r.text
    return [i["post"]["title"] for i in r.json()["items"]]


async def react(client, h, kind, item_id, reaction="helpful"):
    r = await client.put(f"{BASE}/{kind}s/{item_id}/reactions/{reaction}", headers=h, json={"on": True})
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------ the rules, with no database


def eng(**kw):
    return tr.Engagement(**kw)


def test_votes_alone_never_trend_and_one_reader_cannot_make_a_discussion_trend():
    assert tr.top_score(eng(net_up=500), 2) == 0.0  # many upvotes, nobody discussing
    assert tr.top_score(eng(replies={"a": 40}), 2) == 0.0  # one reader, however loud
    assert tr.top_score(eng(replies={"a": 1}, reactors={"b"}), 2) > 0  # two different readers is enough


def test_a_readers_replies_stop_counting_after_the_third_and_each_reader_counts_once():
    three = tr.raw(eng(replies={"a": 3}))
    assert tr.raw(eng(replies={"a": 30})) == three
    assert tr.raw(eng(replies={"a": 1, "b": 1})) > three  # two readers beat one reader writing more
    assert tr.raw(eng(reactors={"a"}, replies={"a": 1})) > tr.raw(eng(replies={"a": 1}))


def test_votes_are_only_a_small_logarithmic_bonus():
    base = eng(replies={"a": 1, "b": 1})
    boosted = eng(replies={"a": 1, "b": 1}, net_up=1000)
    assert tr.raw(boosted) < tr.raw(base) * 2  # a thousand votes cannot double what two readers' replies earn


def test_open_reports_cool_a_discussion_and_time_cools_it_too():
    e = eng(replies={"a": 1, "b": 1})
    flagged = eng(replies={"a": 1, "b": 1}, open_reports=2)
    assert tr.raw(flagged) == tr.raw(e) * 0.25
    fresh = tr.trend_score(e, NOW, NOW, 12, 2)
    assert tr.trend_score(e, NOW - timedelta(hours=12), NOW, 12, 2) == round(fresh / 2, 6)  # one half-life halves it
    assert tr.trend_score(e, NOW - timedelta(days=5), NOW, 12, 2) < fresh / 500
    assert tr.top_score(e, 2) > tr.trend_score(e, NOW - timedelta(hours=1), NOW, 12, 2)  # top does not cool


def test_periods():
    assert tr.since("day", NOW) == NOW - timedelta(days=1) and tr.since("month", NOW) == NOW - timedelta(days=30)


# ------------------------------------------------------------------ trending


async def make_talk(client, session, author, title, talkers):
    """A post by `author` that each of `talkers` replies to."""
    art = await story(session)
    post = await new_post(client, author, art.id, title=title)
    for t in talkers:
        await reply(client, t, post["id"], "My two cents.")
    return post


async def test_trending_needs_different_readers_and_ranks_wider_conversations_higher(client, news, session):
    alex, bea, cy, dee, eve = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus", "Dee", "Eve")]
    await make_talk(client, session, alex, "Wide conversation", [bea, cy, dee, eve])
    await make_talk(client, session, alex, "Narrow conversation", [bea, cy])
    await make_talk(client, session, alex, "One loud reader", [bea] * 12)
    lonely = await make_talk(client, session, alex, "Upvoted by the crowd", [])
    for h in (bea, cy, dee, eve):
        assert (await vote(client, h, "post", lonely["id"], 1)).status_code == 200
    assert await titles(client, bea, "discussions", mode="trending") == ["Wide conversation", "Narrow conversation"]  # votes alone and one loud reader never trend


async def test_the_authors_own_activity_and_votes_do_not_help(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    art = await story(session)
    post = await new_post(client, alex, art.id, title="Self promotion")
    for _ in range(5):
        await reply(client, alex, post["id"], "Bumping my own post.")
    await reply(client, bea, post["id"], "One real reply.")
    assert await titles(client, bea, "discussions", mode="trending") == []  # still only one reader besides the author


async def test_reactions_and_saves_count_as_readers_but_withdrawn_or_hidden_posts_vanish(client, news, session):
    alex, bea, cy, dee = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus", "Dee")]
    art = await story(session)
    post = await new_post(client, alex, art.id, title="Reacted and saved")
    await react(client, bea, "post", post["id"])
    assert await titles(client, cy, "discussions", mode="trending") == []  # one reader so far
    await client.put(f"{BASE}/posts/{post['id']}/bookmark", headers=cy, json={"on": True})
    assert await titles(client, dee, "discussions", mode="trending") == ["Reacted and saved"]
    await client.delete(f"{BASE}/posts/{post['id']}", headers=alex)
    assert await titles(client, dee, "discussions", mode="trending") == []


async def test_reports_hide_and_cool_a_trending_discussion(client, news, session):
    alex, bea, cy, dee, eve = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus", "Dee", "Eve")]
    calm = await make_talk(client, session, alex, "Calm", [bea, cy])
    contested = await make_talk(client, session, alex, "Contested", [bea, cy])
    await client.post(f"{BASE}/posts/{contested['id']}/report", headers=dee, json={"reason": "misleading"})
    assert (await titles(client, eve, "discussions", mode="trending"))[0] == "Calm"  # one open report halves its score
    for h in (eve, bea):
        await client.post(f"{BASE}/posts/{contested['id']}/report", headers=h, json={"reason": "spam"})
    assert await titles(client, dee, "discussions", mode="trending") == ["Calm"]  # three reports hide it from everyone
    assert calm


async def test_quiet_discussions_cool_down_when_the_worker_refreshes_them(client, news, session):
    alex, bea, cy, dee = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus", "Dee")]
    old = await make_talk(client, session, alex, "Old news", [bea, cy])
    fresh = await make_talk(client, session, alex, "Fresh talk", [bea, cy, dee])  # one more reader, so it starts ahead
    assert (await titles(client, bea, "discussions", mode="trending"))[0] == "Fresh talk"
    await session.execute(update(DiscussionPost).where(DiscussionPost.id == uuid.UUID(fresh["id"])).values(last_activity_at=datetime.now(timezone.utc) - timedelta(days=4)))
    await session.commit()
    changed = await trending_service.refresh_recent(session)
    await session.commit()
    assert changed >= 1
    assert await titles(client, bea, "discussions", mode="trending") == ["Old news", "Fresh talk"]  # the older conversation cooled; ranking is by now
    assert old


async def test_trending_pages_with_a_cursor_without_repeats(client, news, session):
    alex, bea, cy, dee = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus", "Dee")]
    for i in range(5):
        await make_talk(client, session, alex, f"Talk {i}", [bea, cy] + ([dee] if i % 2 else []))
    first = await client.get(f"{D}/discussions", headers=bea, params={"mode": "trending", "limit": 2})
    seen = [i["post"]["id"] for i in first.json()["items"]]
    cursor = first.json()["next_cursor"]
    while cursor:
        page = (await client.get(f"{D}/discussions", headers=bea, params={"mode": "trending", "limit": 2, "cursor": cursor})).json()
        seen += [i["post"]["id"] for i in page["items"]]
        cursor = page["next_cursor"]
    assert len(seen) == 5 == len(set(seen))
    assert (await client.get(f"{D}/discussions", headers=bea, params={"mode": "trending", "cursor": "nonsense"})).status_code == 422
    assert (await client.get(f"{D}/discussions", headers=bea, params={"cursor": first.json()["next_cursor"], "mode": "top"})).status_code == 422  # a cursor belongs to its view


# ------------------------------------------------------------------ top, most active, most discussed


async def test_top_respects_the_period_and_most_discussed_orders_by_replies(client, news, session):
    alex, bea, cy, dee = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus", "Dee")]
    a = await make_talk(client, session, alex, "Last month", [bea, cy, dee])
    await make_talk(client, session, alex, "This week", [bea, cy])
    await session.execute(update(DiscussionPost).where(DiscussionPost.id == uuid.UUID(a["id"])).values(created_at=datetime.now(timezone.utc) - timedelta(days=10), last_activity_at=datetime.now(timezone.utc) - timedelta(days=10)))
    await session.commit()
    assert await titles(client, bea, "discussions", mode="top", period="day") == ["This week"]
    assert await titles(client, bea, "discussions", mode="top", period="week") == ["This week"]
    assert await titles(client, bea, "discussions", mode="top", period="month") == ["Last month", "This week"]
    assert await titles(client, bea, "discussions", mode="discussed", period="month") == ["Last month", "This week"]
    assert await titles(client, bea, "discussions", mode="discussed", period="day") == ["This week"]


async def test_most_active_lists_recent_replies_newest_first(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    art = await story(session)
    quiet = await new_post(client, alex, art.id, title="No replies")
    first = await new_post(client, alex, art.id, title="Replied first")
    second = await new_post(client, alex, art.id, title="Replied second")
    await reply(client, bea, first["id"], "One.")
    await reply(client, bea, second["id"], "Two.")
    assert await titles(client, bea, "discussions", mode="active") == ["Replied second", "Replied first"]  # silent posts are not "active"
    assert quiet


async def test_category_filter_and_the_category_list(client, news, session):
    alex, bea, cy = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus")]
    art = await story(session)
    await make_talk(client, session, alex, "Has a category", [bea, cy])
    cats = (await client.get(f"{D}/categories", headers=bea)).json()
    cat = (await session.execute(select(Article.category).where(Article.id == art.id))).scalar_one()
    assert cat is None or cat in cats
    if cat:
        assert await titles(client, bea, "discussions", mode="trending", category=cat) == ["Has a category"]
    assert await titles(client, bea, "discussions", mode="trending", category="no-such-category") == []


async def test_discovery_shows_only_display_names_and_never_raw_scores(client, news, session):
    alex, bea, cy = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus")]
    await make_talk(client, session, alex, "Public talk", [bea, cy])
    text = (await client.get(f"{D}/discussions", headers=bea, params={"mode": "trending"})).text
    assert "example.com" not in text and "Real Name" not in text and "trend_score" not in text and "top_score" not in text


async def test_discovery_needs_a_login_and_a_known_view(client, news, session):
    assert (await client.get(f"{D}/discussions")).status_code == 401
    assert (await client.get(f"{D}/following")).status_code == 401
    assert (await client.get(f"{D}/categories")).status_code == 401
    alex = await reader(client, "Alex")
    assert (await client.get(f"{D}/discussions", headers=alex, params={"mode": "hot"})).status_code == 422
    assert (await client.get(f"{D}/following", headers=alex, params={"sort": "random"})).status_code == 422


# ------------------------------------------------------------------ the Following feed


async def test_the_feed_shows_what_people_you_follow_wrote_or_joined_and_says_who(client, news, session):
    alex, bea, cy, dee = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus", "Dee")]
    art = await story(session)
    mine = await new_post(client, alex, art.id, title="Alex's own post")
    theirs = await new_post(client, cy, art.id, title="Cyrus's post")
    await new_post(client, dee, art.id, title="Nobody follows Dee")
    await client.put(f"{API}/readers/Alex/follow", headers=bea, json={"notify": False})  # bell off: the feed still shows everything
    assert await titles(client, bea, "following") == ["Alex's own post"]
    await reply(client, alex, theirs["id"], "Alex joins Cyrus's thread.")
    r = (await client.get(f"{D}/following", headers=bea)).json()["items"]
    assert [i["post"]["title"] for i in r] == ["Cyrus's post", "Alex's own post"]  # newest followed activity first
    assert r[0]["why"] == ["Alex"] and r[1]["why"] == ["Alex"]
    assert (await titles(client, dee, "following")) == []  # nothing followed, nothing shown
    await client.delete(f"{API}/readers/Alex/follow", headers=bea)
    assert await titles(client, bea, "following") == []
    assert mine


async def test_the_feed_hides_withdrawn_words_and_pages_without_repeats(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    art = await story(session)
    await client.put(f"{API}/readers/Alex/follow", headers=bea, json={"notify": True})
    posts = [await new_post(client, alex, art.id, title=f"Post {i}") for i in range(5)]
    for sort in ("latest", "active", "relevant"):
        seen, cursor = [], None
        while True:
            params = {"sort": sort, "limit": 2, **({"cursor": cursor} if cursor else {})}
            page = (await client.get(f"{D}/following", headers=bea, params=params)).json()
            seen += [i["post"]["id"] for i in page["items"]]
            cursor = page["next_cursor"]
            if not cursor:
                break
        assert len(seen) == 5 == len(set(seen)), sort
    await client.delete(f"{BASE}/posts/{posts[0]['id']}", headers=alex)
    assert len(await titles(client, bea, "following")) == 4
    assert (await client.get(f"{D}/following", headers=bea, params={"sort": "latest", "cursor": "junk"})).status_code == 422
    assert (await client.get(f"{D}/following", headers=bea, params={"sort": "active", "cursor": (await client.get(f"{D}/following", headers=bea, params={"sort": "latest", "limit": 1})).json()["next_cursor"]})).status_code == 422


async def test_feed_sorts_by_activity_and_relevance(client, news, session):
    alex, bea, cy = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus")]
    art = await story(session)
    await client.put(f"{API}/readers/Alex/follow", headers=bea, json={"notify": True})
    old = await new_post(client, alex, art.id, title="Older post")
    await new_post(client, alex, art.id, title="Newer post")
    await reply(client, cy, old["id"], "A fresh reply arrives on the older post.")
    assert await titles(client, bea, "following", sort="latest") == ["Newer post", "Older post"]  # Alex wrote Newer last
    assert await titles(client, bea, "following", sort="active") == ["Older post", "Newer post"]  # but Older has the latest reply
    await vote(client, bea, "post", old["id"], 1)
    assert (await titles(client, bea, "following", sort="relevant"))[0] == "Older post"
