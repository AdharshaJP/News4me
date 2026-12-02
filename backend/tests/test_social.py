"""Public reader profiles, following, per-person notification switches and the notification centre."""
import asyncio
import uuid

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.rate_limit import reset_local_limits
from app.models.discussion import DiscussionComment, DiscussionPost
from app.models.social import Notification, UserFollow
from app.models.user import User
from app.services import social_service
from tests.conftest import register
from tests.test_discussion import BASE, named, new_post, reply, story

API = "/api"


async def reader(client, name):
    return await named(client, f"{name.lower().replace(' ', '')}@example.com", name)


async def follow(client, h, name, notify=None):
    body = None if notify is None else {"notify": notify}
    return await client.put(f"{API}/readers/{name}/follow", headers=h, json=body)


async def inbox(client, h, **params):
    r = await client.get(f"{API}/notifications", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ profiles


async def test_a_public_profile_shows_counts_and_public_activity_but_never_private_data(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    art = await story(session)
    post = await new_post(client, alex, art.id, title="OpenAI's latest announcement")
    await reply(client, alex, post["id"], "A top-level thought about the launch.")
    await reply(client, bea, post["id"], "A reply that is not Alex's.")
    await follow(client, bea, "Alex")
    await follow(client, cy, "Alex")
    await client.put(f"{API}/users/me/profile", headers=alex, json={"bio": "Reads too much.\nSecond line.", "avatar_color": "plum"})

    r = await client.get(f"{API}/readers/alex", headers=bea)  # case-insensitive, like display names
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["name"], p["followers"], p["following"], p["posts"], p["is_you"], p["i_follow"]) == ("Alex", 2, 0, 1, False, True)
    assert p["bio"] == "Reads too much. Second line." and p["avatar"] == {"initial": "A", "color": "plum"} and p["joined"]
    kinds = {(a["kind"], a["text"][:12]) for a in p["recent"]}
    assert ("post", "OpenAI's lat") in kinds and ("comment", "A top-level ") in kinds and len(p["recent"]) == 2  # only Alex's own words
    blob = r.text
    assert "example.com" not in blob and "Real Name" not in blob and "email" not in blob and "password" not in blob

    me = (await client.get(f"{API}/readers/Alex", headers=alex)).json()
    assert me["is_you"] is True and me["i_follow"] is False


async def test_unknown_readers_and_readers_without_a_display_name_have_no_profile(client):
    h = await reader(client, "Alex")
    assert (await client.get(f"{API}/readers/Nobody", headers=h)).status_code == 404
    await register(client, "anon@example.com", "Anon Account")  # has an account, but never chose a public name
    assert (await client.get(f"{API}/readers/Anon Account", headers=h)).status_code == 404
    assert (await client.get(f"{API}/readers/Alex")).status_code == 401  # profiles need a sign-in


async def test_deleted_hidden_and_removed_items_are_not_public_activity(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    art = await story(session)
    keep = await new_post(client, alex, art.id, title="Keep")
    gone = await new_post(client, alex, art.id, title="Gone")
    hidden = await new_post(client, alex, art.id, title="Hidden")
    assert (await client.delete(f"{BASE}/posts/{gone['id']}", headers=alex)).status_code == 204
    await session.execute(update(DiscussionPost).where(DiscussionPost.id == uuid.UUID(hidden["id"])).values(removed=True))
    await session.commit()
    p = (await client.get(f"{API}/readers/Alex", headers=bea)).json()
    assert p["posts"] == 1 and [a["text"] for a in p["recent"]] == ["Keep"]


async def test_bio_and_avatar_are_checked(client):
    h = await reader(client, "Alex")
    assert (await client.put(f"{API}/users/me/profile", headers=h, json={"avatar_color": "hotpink"})).status_code == 422
    assert (await client.put(f"{API}/users/me/profile", headers=h, json={"bio": "x" * 401})).status_code == 422
    r = await client.put(f"{API}/users/me/profile", headers=h, json={"bio": "x" * 161})
    assert r.status_code == 422 and "too long" in r.json()["detail"]
    ok = await client.put(f"{API}/users/me/profile", headers=h, json={"bio": "<b>plain</b> text", "avatar_color": None})
    assert ok.status_code == 200 and ok.json()["bio"] == "<b>plain</b> text"  # plain text: shown literally, never run


# ------------------------------------------------------------------ following

async def test_follow_unfollow_and_counts(client):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    r = await follow(client, bea, "Alex")
    assert r.status_code == 200 and r.json() == {"name": "Alex", "i_follow": True, "notify": True, "followers": 1}
    again = await follow(client, bea, "alex")  # following twice is harmless and never double counts
    assert again.status_code == 200 and again.json()["followers"] == 1
    me = (await client.get(f"{API}/readers/Bea", headers=bea)).json()
    assert me["following"] == 1 and (await client.get(f"{API}/readers/Alex", headers=bea)).json()["followers"] == 1

    r = await client.delete(f"{API}/readers/Alex/follow", headers=bea)
    assert r.json() == {"name": "Alex", "i_follow": False, "notify": None, "followers": 0}
    assert (await client.delete(f"{API}/readers/Alex/follow", headers=bea)).status_code == 200  # idempotent
    assert (await client.get(f"{API}/readers/Bea", headers=bea)).json()["following"] == 0


async def test_you_cannot_follow_yourself_and_the_database_agrees(client, session):
    alex = await reader(client, "Alex")
    r = await follow(client, alex, "Alex")
    assert r.status_code == 422 and "yourself" in r.json()["detail"]
    uid = (await session.execute(select(User.id).where(User.display_name == "Alex"))).scalar_one()
    session.add(UserFollow(follower_id=uid, followee_id=uid))
    try:
        await session.flush()
        raised = False
    except IntegrityError:
        raised = True
        await session.rollback()
    assert raised  # even a bug elsewhere could not create a self-follow


async def test_following_needs_a_public_name_and_a_real_target(client):
    plain = await register(client, "plain@example.com", "Plain")
    await reader(client, "Alex")
    r = await follow(client, plain, "Alex")
    assert r.status_code == 409 and "display name" in r.json()["detail"]
    named_h = await reader(client, "Bea")
    assert (await follow(client, named_h, "Ghost")).status_code == 404


async def test_followers_and_following_lists_page_and_can_be_searched(client):
    me = await reader(client, "Zed")
    names = [f"Reader {c}" for c in "ABCDE"]
    for n in names:
        other = await reader(client, n)
        await follow(client, other, "Zed")  # they follow me
        await follow(client, me, n)  # and I follow them
    seen, cursor = [], None
    while True:
        r = await client.get(f"{API}/me/following", headers=me, params={"limit": 2, **({"cursor": cursor} if cursor else {})})
        page = r.json()
        assert len(page["items"]) <= 2
        seen += [i["name"] for i in page["items"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert sorted(seen) == names and len(set(seen)) == 5 and seen[0] == "Reader E"  # newest first, no repeats or gaps
    followers = (await client.get(f"{API}/me/followers", headers=me)).json()["items"]
    assert sorted(i["name"] for i in followers) == names and all(i["i_follow"] and i["follows_me"] for i in followers)
    found = (await client.get(f"{API}/me/following", headers=me, params={"q": "reader c"})).json()["items"]
    assert [i["name"] for i in found] == ["Reader C"]
    assert (await client.get(f"{API}/me/following", headers=me, params={"cursor": "junk"})).status_code == 400


async def test_lists_are_private_to_their_owner(client):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await follow(client, bea, "Alex")
    assert (await client.get(f"{API}/me/followers", headers=alex)).json()["items"][0]["name"] == "Bea"
    assert (await client.get(f"{API}/me/followers", headers=bea)).json()["items"] == []  # my list is mine only


async def test_search_finds_readers_by_display_name_only(client):
    me = await reader(client, "Zed")
    for n in ("Maya Rao", "Mayank", "Amaya"):
        await reader(client, n)
    await follow(client, me, "Mayank")
    r = (await client.get(f"{API}/readers/search", headers=me, params={"q": "MAY"})).json()
    assert [c["name"] for c in r] == ["Maya Rao", "Mayank", "Amaya"]  # names starting with it come first
    assert [c["i_follow"] for c in r] == [False, True, False]
    assert (await client.get(f"{API}/readers/search", headers=me, params={"q": "example.com"})).json() == []  # emails are not searchable
    assert (await client.get(f"{API}/readers/search", headers=me, params={"q": "z"})).json() == []  # too short to be useful
    assert all(c["name"] != "Zed" for c in (await client.get(f"{API}/readers/search", headers=me, params={"q": "ze"})).json())
    assert (await client.get(f"{API}/readers/search", params={"q": "may"})).status_code == 401


async def test_mutual_followers_are_shown_without_exposing_anyone_elses_list(client):
    me, a, b, c, target = [await reader(client, n) for n in ("Zed", "Ann", "Bob", "Cat", "Target")]
    for who in (a, b):
        await follow(client, me, "Ann" if who is a else "Bob")
        await follow(client, who, "Target")
    await follow(client, c, "Target")  # Cat follows Target, but I don't follow Cat
    p = (await client.get(f"{API}/readers/Target", headers=me)).json()
    assert p["mutual"] == {"count": 2, "names": ["Ann", "Bob"]}
    assert (await client.get(f"{API}/readers/Zed", headers=me)).json()["mutual"]["count"] == 0  # none on your own profile


async def test_mass_following_is_rate_limited(client, monkeypatch):
    me = await reader(client, "Zed")
    for n in ("One", "Two", "Three", "Four"):
        await reader(client, f"Reader {n}")
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("FOLLOW_PER_MINUTE", "3")
    get_settings.cache_clear()
    reset_local_limits()
    codes = [(await follow(client, me, f"Reader {n}")).status_code for n in ("One", "Two", "Three", "Four")]
    assert codes == [200, 200, 200, 429]


async def test_there_is_a_cap_on_how_many_people_one_reader_follows(client, monkeypatch):
    monkeypatch.setenv("MAX_FOLLOWING", "2")
    get_settings.cache_clear()
    me = await reader(client, "Zed")
    for n in ("Ann", "Bob", "Cat"):
        await reader(client, n)
    assert [(await follow(client, me, n)).status_code for n in ("Ann", "Bob")] == [200, 200]
    r = await follow(client, me, "Cat")
    assert r.status_code == 409 and "2 readers" in r.json()["detail"]
    assert (await follow(client, me, "Ann")).status_code == 200  # one you already follow is unaffected


async def test_two_simultaneous_follows_leave_exactly_one_row(client, session):
    me, _ = await reader(client, "Zed"), await reader(client, "Ann")
    await asyncio.gather(*[follow(client, me, "Ann") for _ in range(4)])
    assert (await session.execute(select(func.count()).select_from(UserFollow))).scalar_one() == 1


# ------------------------------------------------------------------ per-person notification switches


async def test_each_followed_person_has_their_own_independent_switch(client):
    me = await reader(client, "Zed")
    for n in ("Ann", "Bob", "Cat"):
        await reader(client, n)
    await follow(client, me, "Ann", True)
    await follow(client, me, "Bob", False)
    await follow(client, me, "Cat")  # defaults to on
    state = {c["name"]: c["notify"] for c in (await client.get(f"{API}/me/following", headers=me)).json()["items"]}
    assert state == {"Ann": True, "Bob": False, "Cat": True}

    r = await client.put(f"{API}/readers/Bob/notifications", headers=me, json={"notify": True})  # change one, without unfollowing anyone
    assert r.status_code == 200 and r.json()["notify"] is True and r.json()["i_follow"] is True
    await client.put(f"{API}/readers/Ann/notifications", headers=me, json={"notify": False})
    state = {c["name"]: c["notify"] for c in (await client.get(f"{API}/me/following", headers=me)).json()["items"]}
    assert state == {"Ann": False, "Bob": True, "Cat": True}
    assert (await client.get(f"{API}/readers/Bob", headers=me)).json()["notify"] is True  # the profile shows the same switch


async def test_you_can_only_set_a_switch_for_someone_you_follow_and_unfollowing_removes_it(client, session):
    me = await reader(client, "Zed")
    await reader(client, "Ann")
    r = await client.put(f"{API}/readers/Ann/notifications", headers=me, json={"notify": True})
    assert r.status_code == 404 and "Follow them first" in r.json()["detail"]
    await follow(client, me, "Ann")
    await client.delete(f"{API}/readers/Ann/follow", headers=me)
    assert (await session.execute(select(func.count()).select_from(UserFollow))).scalar_one() == 0  # the switch lived on the follow row
    assert (await client.put(f"{API}/readers/Ann/notifications", headers=me, json={"notify": True})).status_code == 404
    await follow(client, me, "Ann")  # following again starts fresh, with the default
    assert (await client.get(f"{API}/readers/Ann", headers=me)).json()["notify"] is True


# ------------------------------------------------------------------ notifications


async def test_a_followers_bell_rings_for_new_posts_and_top_level_contributions_only(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    await follow(client, bea, "Alex", True)
    await follow(client, cy, "Alex", False)  # follows, bell off
    art = await story(session)
    post = await new_post(client, alex, art.id, title="Atlas-2 pricing")
    top = await reply(client, alex, post["id"], "My top-level take.")
    await reply(client, alex, post["id"], "A nested reply.", parent=top["id"])  # replies never notify

    page = await inbox(client, bea)
    assert page["unread"] == 2 and len(page["items"]) == 2
    n = page["items"][0]
    assert n["kind"] == "follow_post" and n["actor"]["name"] == "Alex" and n["story_title"] == art.title and n["post_title"] == "Atlas-2 pricing"
    assert n["link"] == f"/app/discussion/{post['id']}?comment={top['id']}" and n["read"] is False and n["created_at"]
    assert page["items"][1]["link"] == f"/app/discussion/{post['id']}" and page["items"][1]["comment_id"] is None
    assert (await inbox(client, cy))["items"] == []  # their bell for Alex is off
    assert (await inbox(client, alex))["items"] == []  # nobody is told about their own activity
    assert "example.com" not in str(page) and "Real Name" not in str(page)


async def test_replies_to_someone_elses_post_by_a_followed_person_do_not_notify(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    await follow(client, cy, "Bea")
    art = await story(session)
    post = await new_post(client, alex, art.id)
    await reply(client, bea, post["id"], "A top-level contribution by Bea.")
    assert len((await inbox(client, cy))["items"]) == 1  # a top-level contribution from someone Cyrus follows
    top = (await client.get(f"{BASE}/posts/{post['id']}/comments", headers=cy)).json()["items"][0]
    await reply(client, bea, post["id"], "Bea answering herself.", parent=top["id"])
    assert len((await inbox(client, cy))["items"]) == 1


async def test_unfollowing_stops_future_notifications_and_clears_unread_ones(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await follow(client, bea, "Alex")
    art = await story(session)
    await new_post(client, alex, art.id, title="First")
    assert (await inbox(client, bea))["unread"] == 1
    await client.delete(f"{API}/readers/Alex/follow", headers=bea)
    assert (await inbox(client, bea))["items"] == []
    await new_post(client, alex, art.id, title="Second")
    assert (await inbox(client, bea))["items"] == []


async def test_one_person_cannot_spam_a_follower(client, news, session, monkeypatch):
    monkeypatch.setenv("NOTIFY_BURST_PER_HOUR", "3")
    get_settings.cache_clear()
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await follow(client, bea, "Alex")
    art = await story(session)
    for i in range(6):
        await new_post(client, alex, art.id, title=f"Post {i}")
    assert len((await inbox(client, bea))["items"]) == 3  # the rest are still on Alex's profile, just not rung


async def test_notifications_respect_the_category_switch(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await follow(client, bea, "Alex")
    prefs = (await client.get(f"{API}/notifications/preferences", headers=bea)).json()
    assert [(c["kind"], c["enabled"], c["default"]) for c in prefs] == [("follow_post", True, True), ("mention", True, True), ("reply", True, True), ("thread_activity", True, True)] and prefs[0]["label"]
    off = await client.put(f"{API}/notifications/preferences", headers=bea, json={"kind": "follow_post", "enabled": False})
    assert off.json()[0]["enabled"] is False and all(c["enabled"] for c in off.json()[1:])
    art = await story(session)
    await new_post(client, alex, art.id, title="Quiet")
    assert (await inbox(client, bea))["items"] == []
    await client.put(f"{API}/notifications/preferences", headers=bea, json={"kind": "follow_post", "enabled": True})
    await new_post(client, alex, art.id, title="Loud")
    assert len((await inbox(client, bea))["items"]) == 1
    assert (await client.put(f"{API}/notifications/preferences", headers=bea, json={"kind": "nonsense", "enabled": True})).status_code == 422


async def test_read_unread_mark_all_and_paging(client, news, session, monkeypatch):
    monkeypatch.setenv("NOTIFY_BURST_PER_HOUR", "50")
    get_settings.cache_clear()
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await follow(client, bea, "Alex")
    art = await story(session)
    for i in range(5):
        await new_post(client, alex, art.id, title=f"Post {i}")
    assert (await client.get(f"{API}/notifications/unread-count", headers=bea)).json() == {"unread": 5}
    first = await inbox(client, bea, limit=2)
    assert [i["post_title"] for i in first["items"]] == ["Post 4", "Post 3"] and first["next_cursor"]
    second = await inbox(client, bea, limit=2, cursor=first["next_cursor"])
    third = await inbox(client, bea, limit=2, cursor=second["next_cursor"])
    assert [i["post_title"] for i in second["items"] + third["items"]] == ["Post 2", "Post 1", "Post 0"] and third["next_cursor"] is None

    one = first["items"][0]["id"]
    assert (await client.post(f"{API}/notifications/{one}/read", headers=bea)).status_code == 204
    assert (await client.post(f"{API}/notifications/{one}/read", headers=bea)).status_code == 204  # idempotent
    assert (await inbox(client, bea))["unread"] == 4
    assert [i["post_title"] for i in (await inbox(client, bea, unread_only=True))["items"]] == ["Post 3", "Post 2", "Post 1", "Post 0"]
    assert (await client.post(f"{API}/notifications/{uuid.uuid4()}/read", headers=bea)).status_code == 404
    assert (await client.post(f"{API}/notifications/{one}/read", headers=alex)).status_code == 404  # somebody else's notification

    assert (await client.post(f"{API}/notifications/read-all", headers=bea)).status_code == 204
    assert (await inbox(client, bea))["unread"] == 0 and len((await inbox(client, bea))["items"]) == 5
    assert (await client.post(f"{API}/notifications/read-all", headers=alex)).status_code == 204  # and it only touches your own


async def test_deleted_or_removed_content_vanishes_from_notifications(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await follow(client, bea, "Alex")
    art = await story(session)
    keep, gone = await new_post(client, alex, art.id, title="Keep"), await new_post(client, alex, art.id, title="Gone")
    c = await reply(client, alex, keep["id"], "Top-level comment.")
    assert (await inbox(client, bea))["unread"] == 3
    await client.delete(f"{BASE}/posts/{gone['id']}", headers=alex)
    await client.delete(f"{BASE}/comments/{c['id']}", headers=alex)
    page = await inbox(client, bea)
    assert [i["post_title"] for i in page["items"]] == ["Keep"] and page["unread"] == 1
    await session.execute(update(DiscussionPost).where(DiscussionPost.id == uuid.UUID(keep["id"])).values(hidden_at=func.now()))
    await session.commit()
    assert (await inbox(client, bea)) == {"items": [], "next_cursor": None, "unread": 0}


async def test_notifications_are_private_and_need_a_login(client, news, session):
    alex, bea, cy = await reader(client, "Alex"), await reader(client, "Bea"), await reader(client, "Cyrus")
    await follow(client, bea, "Alex")
    await new_post(client, alex, (await story(session)).id)
    assert len((await inbox(client, bea))["items"]) == 1 and (await inbox(client, cy))["items"] == []
    for path in ("/notifications", "/notifications/unread-count", "/notifications/preferences", "/me/following", "/me/followers"):
        assert (await client.get(f"{API}{path}")).status_code == 401, path
    assert (await client.post(f"{API}/notifications/read-all")).status_code == 401


async def test_one_notification_per_event_even_if_it_is_attempted_twice(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await follow(client, bea, "Alex")
    art = await story(session)
    await new_post(client, alex, art.id)
    n = (await session.execute(select(Notification))).scalar_one()
    session.add(Notification(user_id=n.user_id, kind=n.kind, actor_id=n.actor_id, post_id=n.post_id, dedupe_key=n.dedupe_key))
    try:
        await session.flush()
        duplicated = True
    except IntegrityError:
        duplicated = False
        await session.rollback()
    assert not duplicated


async def test_deleting_an_account_leaves_no_dangling_follows_or_notifications(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    await follow(client, bea, "Alex")
    await new_post(client, alex, (await story(session)).id)
    uid = (await session.execute(select(User.id).where(User.display_name == "Alex"))).scalar_one()
    await session.execute(User.__table__.delete().where(User.id == uid))  # foreign keys cascade (SQLite needs them switched on by the app)
    await session.commit()
    assert (await client.get(f"{API}/readers/Alex", headers=bea)).status_code == 404
    assert (await inbox(client, bea))["items"] == []


def test_avatars_are_drawn_from_the_name_and_stable():
    u = User(name="x", email="x@example.com", display_name="தமிழ்மகன்")
    a1, a2 = social_service.avatar_of(u), social_service.avatar_of(u)
    assert a1 == a2 and a1.initial == "த" and a1.color in social_service.AVATAR_COLORS
    u.avatar_color = "forest"
    assert social_service.avatar_of(u).color == "forest"


async def test_discussion_authors_show_an_avatar_and_whether_you_follow_them(client, news, session):
    alex, bea = await reader(client, "Alex"), await reader(client, "Bea")
    art = await story(session)
    post = await new_post(client, alex, art.id)
    await reply(client, bea, post["id"], "From Bea.")
    posts = (await client.get(f"{BASE}/articles/{art.id}/posts", headers=bea)).json()["items"]
    assert posts[0]["author"] == {"name": "Alex", "avatar": {"initial": "A", "color": posts[0]["author"]["avatar"]["color"]}, "is_you": False, "i_follow": False}
    await follow(client, bea, "Alex")
    assert (await client.get(f"{BASE}/articles/{art.id}/posts", headers=bea)).json()["items"][0]["author"]["i_follow"] is True
    assert (await client.get(f"{BASE}/articles/{art.id}/posts", headers=alex)).json()["items"][0]["author"]["i_follow"] is False  # per reader
    comments = (await client.get(f"{BASE}/posts/{post['id']}/comments", headers=alex)).json()["items"]
    assert comments[0]["author"]["name"] == "Bea" and comments[0]["author"]["i_follow"] is False
