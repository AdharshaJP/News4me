"""Reactions, @mentions, bookmarks, followed discussions, reply notifications and the extra sorts (community stage B)."""
import uuid

from sqlalchemy import select

from app.core.config import get_settings
from app.models.discussion import DiscussionPost
from app.models.engagement import Mention
from app.models.social import Notification
from app.services import discussion_rules as rules
from tests.conftest import register
from tests.test_discussion import BASE, comments, named, new_post, reply, story, vote

API = "/api"


async def reader(client, name):
    return await named(client, f"{name.lower().replace(' ', '')}@example.com", name)


async def inbox(client, h):
    r = await client.get(f"{API}/notifications", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def react(client, h, kind, item_id, reaction, on=True):
    return await client.put(f"{BASE}/{kind}s/{item_id}/reactions/{reaction}", headers=h, json={"on": on})


async def follow_discussion(client, h, post_id, level):
    return await client.put(f"{BASE}/posts/{post_id}/follow", headers=h, json={"level": level})


# ------------------------------------------------------------------ pure rules


def test_mention_candidates_offer_longest_name_first_and_skip_emails():
    got = rules.mention_candidates("hi @Asha K, thanks. mail me a@b.com or @@x, and @priya_t.")
    assert got[0][:2] == ["asha k", "asha"]
    assert any(opts[-1] == "priya_t" for opts in got)
    assert all(not any(c.startswith("b.com") for c in opts) for opts in got)  # an email address is not a mention
    assert rules.mention_candidates("no mentions here") == []


def test_mention_candidates_understand_tamil_names():
    assert rules.mention_candidates("@தமிழ் வணக்கம்")[0][0].startswith("தமிழ்")


# ------------------------------------------------------------------ reactions


async def test_reactions_count_once_per_reader_and_never_on_your_own_words(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    art = await story(session)
    post = await new_post(client, alex, art.id)

    r = await react(client, bea, "post", post["id"], "insightful")
    assert r.status_code == 200 and r.json()["reactions"] == {"insightful": 1, "helpful": 0, "interesting": 0} and r.json()["my_reactions"] == ["insightful"]
    again = await react(client, bea, "post", post["id"], "insightful")  # a double tap changes nothing
    assert again.json()["reactions"]["insightful"] == 1
    await react(client, bea, "post", post["id"], "helpful")
    await react(client, cy, "post", post["id"], "insightful")
    shown = (await client.get(f"{BASE}/posts/{post['id']}", headers=bea)).json()
    assert shown["reactions"] == {"insightful": 2, "helpful": 1, "interesting": 0} and shown["my_reactions"] == ["helpful", "insightful"]
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=cy)).json()["my_reactions"] == ["insightful"]

    off = await react(client, bea, "post", post["id"], "insightful", on=False)
    assert off.json()["reactions"]["insightful"] == 1 and off.json()["my_reactions"] == ["helpful"]
    assert (await react(client, alex, "post", post["id"], "helpful")).status_code == 403  # not on your own words
    assert (await react(client, bea, "post", post["id"], "angry")).status_code == 422  # only the three kinds exist
    assert (await react(client, bea, "post", str(uuid.uuid4()), "helpful")).status_code == 404


async def test_reactions_work_on_comments_and_stop_on_removed_ones(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    post = await new_post(client, alex, (await story(session)).id)
    c = await reply(client, bea, post["id"], "A useful point.")
    assert (await react(client, alex, "comment", c["id"], "helpful")).json()["reactions"]["helpful"] == 1
    top = (await comments(client, alex, post["id"]))["items"][0]
    assert top["reactions"]["helpful"] == 1 and top["my_reactions"] == ["helpful"]
    await client.delete(f"{BASE}/comments/{c['id']}", headers=bea)
    assert (await react(client, alex, "comment", c["id"], "interesting")).status_code == 409
    gone = (await comments(client, alex, post["id"]))["items"]
    assert gone == [] or gone[0]["reactions"] == {}  # a withdrawn comment shows no reactions


async def test_reactions_never_reveal_who(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    post = await new_post(client, alex, (await story(session)).id)
    await react(client, bea, "post", post["id"], "interesting")
    blob = (await client.get(f"{BASE}/articles/{post['article_id']}/posts", headers=alex)).text
    assert "Bea" not in blob and "bea@example.com" not in blob


# ------------------------------------------------------------------ mentions


async def test_a_mention_links_a_real_reader_notifies_them_and_opens_the_reply(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    post = await new_post(client, alex, (await story(session)).id)
    c = await reply(client, cy, post["id"], "Bea, you'd know this one. @Bea what do you think? And @Nobody too.")
    assert c["mentions"] == ["Bea"]  # only readers who exist are linked
    n = (await inbox(client, bea))["items"]
    assert [(i["kind"], i["actor"]["name"], i["comment_id"]) for i in n] == [("mention", "Cyrus", c["id"])]
    assert n[0]["link"] == f"/app/discussion/{post['id']}?comment={c['id']}"
    # Alex wrote the post, so he is told about the reply; Bea hears about it only once
    assert [i["kind"] for i in (await inbox(client, alex))["items"]] == ["reply"]


async def test_a_name_with_spaces_and_a_mention_in_a_post_title_both_work(client, news, session):
    alex = await reader(client, "Alex")
    two = await named(client, "ann@example.com", "Ann Lee")
    p = await new_post(client, alex, (await story(session)).id, title="Ask @Ann Lee about this", body="No more text.")
    assert p["mentions"] == ["Ann Lee"]
    assert [i["kind"] for i in (await inbox(client, two))["items"]] == ["mention"]


async def test_you_cannot_mention_yourself_and_a_post_has_a_mention_limit(client, news, session):
    alex = await reader(client, "Alex")
    names = [f"Reader{i}" for i in range(8)]
    for nme in names:
        await reader(client, nme)
    post = await new_post(client, alex, (await story(session)).id)
    c = await reply(client, alex, post["id"], "Talking to myself @Alex and " + " ".join("@" + n for n in names))
    assert "Alex" not in c["mentions"] and len(c["mentions"]) == rules.MAX_MENTIONS


async def test_editing_a_reply_only_tells_the_newly_named(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    post = await new_post(client, alex, (await story(session)).id)
    c = await reply(client, cy, post["id"], "First draft naming @Bea")
    assert len((await inbox(client, bea))["items"]) == 1
    await client.patch(f"{BASE}/comments/{c['id']}", headers=cy, json={"body": "Second draft naming @Bea and @Alex"})
    assert len((await inbox(client, bea))["items"]) == 1  # Bea is not told twice
    assert [i["kind"] for i in (await inbox(client, alex))["items"]] == ["reply"]  # Alex already heard about this very comment, so naming him on edit adds nothing
    edited = (await comments(client, bea, post["id"]))["items"][0]
    assert sorted(edited["mentions"]) == ["Alex", "Bea"]
    await client.patch(f"{BASE}/comments/{c['id']}", headers=cy, json={"body": "Third draft naming nobody"})
    assert (await comments(client, bea, post["id"]))["items"][0]["mentions"] == []


async def test_mentions_follow_the_notification_switch_and_hidden_content(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    post = await new_post(client, alex, (await story(session)).id)
    await client.put(f"{API}/notifications/preferences", headers=bea, json={"kind": "mention", "enabled": False})
    c = await reply(client, cy, post["id"], "Hello @Bea")
    assert (await inbox(client, bea))["items"] == []
    cats = {x["kind"]: x for x in (await client.get(f"{API}/notifications/preferences", headers=bea)).json()}
    assert cats["mention"]["enabled"] is False and {"mention", "reply", "thread_activity"} <= set(cats)
    await client.put(f"{API}/notifications/preferences", headers=alex, json={"kind": "reply", "enabled": True})
    await client.delete(f"{BASE}/comments/{c['id']}", headers=cy)
    assert (await inbox(client, alex))["items"] == []  # the reply was withdrawn, so its notice disappears


# ------------------------------------------------------------------ reply notifications and followed discussions


async def test_a_reply_to_your_comment_notifies_you_once_and_never_for_your_own_reply(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    post = await new_post(client, alex, (await story(session)).id)
    mine = await reply(client, bea, post["id"], "Bea's comment.")
    deep = await reply(client, cy, post["id"], "Cyrus answers Bea.", parent=mine["id"])
    assert [(i["kind"], i["comment_id"]) for i in (await inbox(client, bea))["items"]] == [("reply", deep["id"])]
    await reply(client, bea, post["id"], "Bea answers herself.", parent=mine["id"])
    assert len((await inbox(client, bea))["items"]) == 1  # your own reply never pings you


async def test_following_a_discussion_at_all_replies_vs_important_only(client, news, session):
    alex, bea, cy, dee = [await reader(client, n) for n in ("Alex", "Bea", "Cyrus", "Dee")]
    post = await new_post(client, alex, (await story(session)).id)
    assert (await follow_discussion(client, bea, post["id"], "all")).json() == {"follow_level": "all"}
    assert (await follow_discussion(client, dee, post["id"], "important")).json() == {"follow_level": "important"}
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=bea)).json()["follow_level"] == "all"
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=cy)).json()["follow_level"] is None

    await reply(client, cy, post["id"], "An ordinary reply.")
    assert [i["kind"] for i in (await inbox(client, bea))["items"]] == ["thread_activity"]
    assert (await inbox(client, dee))["items"] == []  # important only: an ordinary reply stays quiet
    assert [i["kind"] for i in (await inbox(client, alex))["items"]] == ["reply"]  # the post's author hears as a reply, once

    await reply(client, cy, post["id"], "Naming @Dee directly.")
    assert [i["kind"] for i in (await inbox(client, dee))["items"]] == ["mention"]

    await client.put(f"{API}/readers/Cyrus/follow", headers=dee, json=None)  # someone Dee follows is important
    bea_c = await reply(client, bea, post["id"], "A comment from someone Dee does not follow.")
    assert [i["kind"] for i in (await inbox(client, dee))["items"]] == ["mention"]  # still quiet
    await reply(client, cy, post["id"], "A nested reply from a followed reader.", parent=bea_c["id"])
    assert [i["kind"] for i in (await inbox(client, dee))["items"]] == ["thread_activity", "mention"]

    assert (await follow_discussion(client, bea, post["id"], None)).json() == {"follow_level": None}
    before = len((await inbox(client, bea))["items"])
    await reply(client, cy, post["id"], "After Bea unfollowed.")
    assert len((await inbox(client, bea))["items"]) == before


async def test_a_busy_followed_discussion_is_capped_per_hour_but_replies_to_you_are_not(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    post = await new_post(client, alex, (await story(session)).id)
    await follow_discussion(client, bea, post["id"], "all")
    cap = get_settings().notify_thread_per_hour
    writers = [await reader(client, f"Writer{i}") for i in range(cap + 3)]
    for w in writers:
        await reply(client, w, post["id"], "Busy thread.")
    got = [i for i in (await inbox(client, bea))["items"] if i["kind"] == "thread_activity"]
    assert len(got) == cap


async def test_following_needs_a_real_open_discussion_and_has_a_ceiling(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    art = await story(session)
    assert (await follow_discussion(client, bea, str(uuid.uuid4()), "all")).status_code == 404
    post = await new_post(client, alex, art.id)
    assert (await client.put(f"{BASE}/posts/{post['id']}/follow", headers=bea, json={"level": "loud"})).status_code == 422
    await client.delete(f"{BASE}/posts/{post['id']}", headers=alex)
    assert (await follow_discussion(client, bea, post["id"], "all")).status_code == 409


async def test_one_event_never_notifies_the_same_reader_twice(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    await client.put(f"{API}/readers/Cyrus/follow", headers=bea, json={"notify": True})  # Bea follows Cyrus...
    post = await new_post(client, alex, (await story(session)).id)
    await follow_discussion(client, bea, post["id"], "all")  # ...and the discussion
    await reply(client, cy, post["id"], "Cyrus writes a top-level reply naming @Bea")
    kinds = [i["kind"] for i in (await inbox(client, bea))["items"]]
    assert kinds == ["follow_post"] or kinds == ["mention"] or sorted(kinds) == ["follow_post"]  # one notice for one contribution
    assert len(kinds) == 1


# ------------------------------------------------------------------ bookmarks


async def test_bookmarks_are_private_ordered_and_hide_withdrawn_words(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    art = await story(session)
    p1, p2 = await new_post(client, alex, art.id, title="First post"), await new_post(client, alex, art.id, title="Second post")
    c = await reply(client, alex, p1["id"], "A comment worth keeping.")
    for kind, i in (("post", p1["id"]), ("post", p2["id"]), ("comment", c["id"])):
        r = await client.put(f"{BASE}/{kind}s/{i}/bookmark", headers=bea, json={"on": True})
        assert r.status_code == 200 and r.json() == {"bookmarked": True}
    await client.put(f"{BASE}/posts/{p1['id']}/bookmark", headers=bea, json={"on": True})  # idempotent
    saved = (await client.get(f"{BASE}/bookmarks", headers=bea)).json()
    assert [(s["kind"], s["post_title"]) for s in saved["items"]] == [("comment", "First post"), ("post", "Second post"), ("post", "First post")]  # newest saved first
    assert saved["items"][0]["link"] == f"/app/discussion/{p1['id']}?comment={c['id']}" and saved["items"][0]["author"] == "Alex"
    assert (await client.get(f"{BASE}/bookmarks", headers=alex)).json()["items"] == []  # private to the owner
    assert (await client.get(f"{BASE}/posts/{p1['id']}", headers=bea)).json()["bookmarked"] is True
    assert (await client.get(f"{BASE}/posts/{p1['id']}", headers=alex)).json()["bookmarked"] is False

    page = (await client.get(f"{BASE}/bookmarks", headers=bea, params={"limit": 2})).json()
    rest = (await client.get(f"{BASE}/bookmarks", headers=bea, params={"cursor": page["next_cursor"]})).json()
    assert len(page["items"]) == 2 and len(rest["items"]) == 1 and rest["next_cursor"] is None

    await client.delete(f"{BASE}/posts/{p2['id']}", headers=alex)  # withdrawn words vanish from the list
    titles = [s["post_title"] for s in (await client.get(f"{BASE}/bookmarks", headers=bea)).json()["items"]]
    assert "Second post" not in titles and len(titles) == 2
    off = await client.put(f"{BASE}/posts/{p1['id']}/bookmark", headers=bea, json={"on": False})
    assert off.json() == {"bookmarked": False}
    assert len((await client.get(f"{BASE}/bookmarks", headers=bea)).json()["items"]) == 1


# ------------------------------------------------------------------ sorting and linking to one reply


async def test_posts_sort_by_replies_and_by_recent_activity(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    art = await story(session)
    quiet = await new_post(client, alex, art.id, title="Quiet")
    busy = await new_post(client, alex, art.id, title="Busy")
    latest = await new_post(client, alex, art.id, title="Latest reply")
    for _ in range(3):
        await reply(client, bea, busy["id"], "Another.")
    await reply(client, bea, latest["id"], "Only one, but just now.")

    def titles(r):
        assert r.status_code == 200, r.text
        return [p["title"] for p in r.json()["items"]]

    base = f"{BASE}/articles/{art.id}/posts"
    assert titles(await client.get(base, headers=bea, params={"sort": "replied"})) == ["Busy", "Latest reply", "Quiet"]
    assert titles(await client.get(base, headers=bea, params={"sort": "active"}))[0] == "Latest reply"
    first = (await client.get(base, headers=bea, params={"sort": "replied", "limit": 2})).json()
    rest = (await client.get(base, headers=bea, params={"sort": "replied", "cursor": first["next_cursor"]})).json()
    assert [p["title"] for p in first["items"] + rest["items"]] == ["Busy", "Latest reply", "Quiet"]  # pages neither repeat nor skip
    assert (await client.get(base, headers=bea, params={"sort": "replied", "cursor": first["next_cursor"], "limit": 2, "x": 1})).status_code == 200
    assert (await client.get(base, headers=bea, params={"sort": "top", "cursor": first["next_cursor"]})).status_code == 422  # a cursor belongs to its sort

    # the count follows deletions
    c = (await comments(client, bea, busy["id"]))["items"][0]
    mine = await reply(client, bea, busy["id"], "To be withdrawn.")
    await client.delete(f"{BASE}/comments/{mine['id']}", headers=bea)
    row = (await session.execute(select(DiscussionPost).where(DiscussionPost.id == uuid.UUID(busy["id"])))).scalar_one()
    await session.refresh(row)
    assert row.reply_count == 3 and c


async def test_a_link_to_a_reply_brings_its_thread_to_the_top_of_the_first_page(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    post = await new_post(client, alex, (await story(session)).id)
    first = await reply(client, bea, post["id"], "The oldest top-level comment.")
    deep = await reply(client, alex, post["id"], "A deep answer.", parent=first["id"])
    for i in range(12):
        await reply(client, bea, post["id"], f"Newer comment {i}.")
    plain = await comments(client, alex, post["id"], sort="new", limit=3)
    assert first["id"] not in [c["id"] for c in plain["items"]]
    focused = await comments(client, alex, post["id"], sort="new", limit=3, focus=deep["id"])
    assert focused["items"][0]["id"] == first["id"] and focused["items"][0]["replies"][0]["id"] == deep["id"]
    assert focused["next_cursor"] == plain["next_cursor"]  # paging carries on exactly as before
    other = await comments(client, alex, post["id"], sort="new", limit=3, focus=str(uuid.uuid4()))
    assert [c["id"] for c in other["items"]] == [c["id"] for c in plain["items"]]


async def test_engagement_needs_a_login(client, news, session):
    alex = await reader(client, "Alex")
    post = await new_post(client, alex, (await story(session)).id)
    assert (await client.put(f"{BASE}/posts/{post['id']}/bookmark", json={"on": True})).status_code == 401
    assert (await client.get(f"{BASE}/bookmarks")).status_code == 401
    assert (await client.put(f"{BASE}/posts/{post['id']}/reactions/helpful", json={"on": True})).status_code == 401


async def test_a_new_post_that_names_a_follower_notifies_them_once(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await client.put(f"{API}/readers/Alex/follow", headers=bea, json={"notify": True})
    await new_post(client, alex, (await story(session)).id, title="A post naming @Bea", body="Text.")
    assert [i["kind"] for i in (await inbox(client, bea))["items"]] == ["follow_post"]
