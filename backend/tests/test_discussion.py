import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.models.discussion import CommentReport, CommentVote, DiscussionComment, DiscussionPost, PostReport, PostVote
from app.models.user import User
from app.services import discussion_rules as rules
from app.services.discussion_rules import RuleError
from tests.conftest import find_article, register

# ------------------------------------------------------------------ pure rules


@pytest.mark.parametrize("raw,ok", [
    ("Asha K", True), ("asha_reads", True), ("A.B-C'd", True), ("தமிழ்மகன்", True), ("प्रिया शर्मा", True), ("  spaced   out  ", True),
    ("ab", False), ("x" * 25, False), ("", False), ("   ", False), ("name@mail.com", False), ("<b>bold</b>", False), ("emoji 😀 name", False),
    ("1234", False), ("_leading", False), ("trailing-", False), ("admin", False), ("Admin", False), ("N.e.w.s-4-me", False), ("Moderator", False),
])
def test_display_name_rules(raw, ok):
    if ok:
        name, key = rules.validate_display_name(raw)
        assert name == " ".join(raw.split()) and key == name.casefold()
    else:
        with pytest.raises(RuleError):
            rules.validate_display_name(raw)


def test_display_names_are_unique_regardless_of_case_and_width():
    assert rules.validate_display_name("Asha")[1] == rules.validate_display_name("ASHA")[1] == rules.validate_display_name("Ａsha")[1]


def test_text_cleaning_keeps_words_and_drops_tricks():
    assert rules.clean_text("  hello\r\nworld  ", 100, "x") == "hello\nworld"
    assert rules.clean_text("a\n\n\n\n\nb", 100, "x") == "a\n\nb"
    assert rules.clean_text("nul\x00 and bell\x07 gone", 100, "x") == "nul and bell gone"
    assert rules.clean_text("safe ‮evil‬ text", 100, "x") == "safe evil text"  # direction overrides can't disguise words
    assert rules.clean_text("<script>alert(1)</script> & <b>", 100, "x") == "<script>alert(1)</script> & <b>"  # plain text: shown literally, never run
    assert rules.clean_text("क्‍ष and தமிழ்", 100, "x") == "क्‍ष and தமிழ்"  # joiners needed by Hindi and Tamil survive
    with pytest.raises(RuleError, match="can't be empty"):
        rules.clean_text(" \n\t ", 100, "The post")
    with pytest.raises(RuleError, match="too long"):
        rules.clean_text("x" * 11, 10, "The post")
    assert rules.clean_text("", 10, "x", allow_empty=True) == ""


def test_relevance_blends_votes_and_age_without_depending_on_now():
    t0 = datetime(2026, 10, 1, 12, tzinfo=timezone.utc)
    assert rules.hot(10, t0) > rules.hot(0, t0) > rules.hot(-10, t0)
    assert rules.hot(0, t0 + timedelta(hours=1)) > rules.hot(0, t0)  # newer wins at equal votes
    assert rules.hot(10, t0) > rules.hot(0, t0 + timedelta(hours=12))  # ten net votes outweigh about half a day
    assert rules.hot(1, t0) == rules.hot(1, t0)  # same inputs, same answer: nothing reads the clock
    assert rules.hot(1, t0) > rules.hot(0, t0) > rules.hot(-1, t0)  # the very first vote already matters, in either direction
    assert rules.hot(100, t0) > rules.hot(10, t0) > rules.hot(2, t0)  # more votes keep ranking higher, with diminishing returns


def test_cursor_round_trip_and_tamper_resistance():
    c = rules.encode_cursor("top", [3, "2026-10-01T12:00:00+00:00", str(uuid.uuid4())])
    assert rules.decode_cursor(c, "top")[0] == 3
    for bad in ("", "!!!", "e30", rules.encode_cursor("new", ["x", "y"])):
        with pytest.raises(RuleError):
            rules.decode_cursor(bad, "top")
    with pytest.raises(RuleError):
        rules.parse_cursor_values("top", ["x", "y", "z"])
    assert rules.item_status(removed=True, deleted_at=1, hidden_at=1) == "removed"
    assert rules.item_status(removed=False, deleted_at=1, hidden_at=1) == "deleted"
    assert rules.item_status(removed=False, deleted_at=None, hidden_at=1) == "hidden"
    assert rules.item_status(removed=False, deleted_at=None, hidden_at=None) == "ok"


# ------------------------------------------------------------------ helpers

BASE = "/api/discussion"


async def named(client, email, name):
    h = await register(client, email, name="Real Name " + name)  # the account name differs from the public display name
    r = await client.put("/api/users/me/display-name", headers=h, json={"display_name": name})
    assert r.status_code == 200, r.text
    return h


async def story(session, fragment="unveils Atlas-2"):
    return await find_article(session, fragment)


async def new_post(client, h, article_id, title="Is $20 a seat fair?", body="The pricing looks steep for small teams."):
    r = await client.post(f"{BASE}/articles/{article_id}/posts", headers=h, json={"title": title, "body": body})
    assert r.status_code == 201, r.text
    return r.json()


async def reply(client, h, post_id, body="A reply.", parent=None):
    r = await client.post(f"{BASE}/posts/{post_id}/comments", headers=h, json={"body": body, "parent_id": parent})
    assert r.status_code == 201, r.text
    return r.json()


async def vote(client, h, kind, item_id, value):
    return await client.put(f"{BASE}/{kind}s/{item_id}/vote", headers=h, json={"value": value})


async def comments(client, h, post_id, **params):
    r = await client.get(f"{BASE}/posts/{post_id}/comments", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def posts(client, h, article_id, **params):
    r = await client.get(f"{BASE}/articles/{article_id}/posts", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def flat(items):
    for c in items:
        yield c
        yield from flat(c["replies"])


def set_env(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k.upper(), str(v))
    get_settings.cache_clear()


async def make_admin(session, email):
    await session.execute(update(User).where(User.email == email).values(is_admin=True))
    await session.commit()


# ------------------------------------------------------------------ identity and access


@pytest.mark.parametrize("method,path", [
    ("get", "/articles/{a}/posts"), ("post", "/articles/{a}/posts"), ("get", "/posts/{a}"), ("patch", "/posts/{a}"), ("delete", "/posts/{a}"),
    ("get", "/posts/{a}/comments"), ("post", "/posts/{a}/comments"), ("patch", "/comments/{a}"), ("delete", "/comments/{a}"),
    ("put", "/posts/{a}/vote"), ("put", "/comments/{a}/vote"), ("post", "/posts/{a}/report"), ("post", "/comments/{a}/report"),
])
async def test_everything_requires_login(client, method, path):
    assert (await getattr(client, method)(BASE + path.format(a=uuid.uuid4()))).status_code == 401


async def test_display_name_is_set_validated_and_unique(client):
    h = await register(client, "a@example.com")
    assert (await client.get("/api/users/me", headers=h)).json()["display_name"] is None
    r = await client.put("/api/users/me/display-name", headers=h, json={"display_name": "  Asha  K "})
    assert r.status_code == 200 and r.json()["display_name"] == "Asha K"
    assert (await client.get("/api/users/me", headers=h)).json()["display_name"] == "Asha K"
    for bad in ("ab", "no@way.com", "admin", "x" * 30):
        assert (await client.put("/api/users/me/display-name", headers=h, json={"display_name": bad})).status_code == 422
    other = await register(client, "b@example.com")
    taken = await client.put("/api/users/me/display-name", headers=other, json={"display_name": "ASHA k"})
    assert taken.status_code == 409 and "already taken" in taken.json()["detail"]  # case-insensitive
    assert (await client.put("/api/users/me/display-name", headers=h, json={"display_name": "ASHA K"})).status_code == 200  # your own name, other case
    assert (await client.put("/api/users/me/display-name", headers=other, json={"display_name": "தமிழ்மகன்"})).status_code == 200
    assert (await client.put("/api/users/me/display-name", json={"display_name": "Nobody"})).status_code == 401


async def test_you_must_choose_a_display_name_before_writing(client, news, session):
    h = await register(client)
    art = await story(session)
    r = await client.post(f"{BASE}/articles/{art.id}/posts", headers=h, json={"title": "t", "body": "b"})
    assert r.status_code == 409 and r.json()["detail"] == "Choose a display name before you join the discussion."
    assert (await client.get(f"{BASE}/articles/{art.id}/posts", headers=h)).status_code == 200  # reading needs no name
    named_h = await named(client, "n@example.com", "Namer")
    post = await new_post(client, named_h, art.id)
    assert (await client.post(f"{BASE}/posts/{post['id']}/comments", headers=h, json={"body": "hi"})).status_code == 409


async def test_only_the_display_name_is_ever_shown(client, news, session):
    h = await named(client, "private.person@example.com", "PenName")
    art = await story(session)
    post = await new_post(client, h, art.id)
    c = await reply(client, h, post["id"], "My reply")
    other = await named(client, "o@example.com", "Other")
    blob = (await client.get(f"{BASE}/articles/{art.id}/posts", headers=other)).text + (await client.get(f"{BASE}/posts/{post['id']}/comments", headers=other)).text
    assert "PenName" in blob and "private.person" not in blob and "Real Name" not in blob and "example.com" not in blob
    assert c["author"]["name"] == "PenName" and c["author"]["is_you"] is True
    assert set(c["author"]) == {"name", "avatar", "is_you", "i_follow"} and c["author"]["avatar"]["initial"] == "P"  # nothing else about the account


# ------------------------------------------------------------------ posts


async def test_create_and_read_a_post(client, news, session):
    h = await named(client, "a@example.com", "Asha")
    art = await story(session)
    post = await new_post(client, h, art.id)
    assert post["title"] == "Is $20 a seat fair?" and post["status"] == "ok" and post["score"] == 0 and post["my_vote"] == 0
    assert post["is_mine"] and post["author"]["name"] == "Asha" and post["comment_count"] == 0 and post["edited_at"] is None
    page = await posts(client, h, art.id)
    assert [p["id"] for p in page["items"]] == [post["id"]] and page["total"] == 1 and page["next_cursor"] is None
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=h)).json()["id"] == post["id"]
    assert (await client.get(f"{BASE}/posts/{uuid.uuid4()}", headers=h)).status_code == 404
    assert (await client.get(f"{BASE}/articles/{uuid.uuid4()}/posts", headers=h)).status_code == 404


async def test_post_validation_and_limits(client, news, session, monkeypatch):
    h = await named(client, "a@example.com", "Asha")
    art = await story(session)
    for payload in ({"title": "", "body": "b"}, {"title": "t", "body": ""}, {"title": "   ", "body": "b"}, {"title": "t", "body": " \n "}):
        assert (await client.post(f"{BASE}/articles/{art.id}/posts", headers=h, json=payload)).status_code == 422
    r = await client.post(f"{BASE}/articles/{art.id}/posts", headers=h, json={"title": "t" * 201, "body": "b"})
    assert r.status_code == 422 and "too long" in r.json()["detail"]
    set_env(monkeypatch, discussion_post_body_max=20)
    r = await client.post(f"{BASE}/articles/{art.id}/posts", headers=h, json={"title": "t", "body": "b" * 21})
    assert r.status_code == 422 and "limit is 20" in r.json()["detail"]
    ok = await client.post(f"{BASE}/articles/{art.id}/posts", headers=h, json={"title": "Line one\nline two", "body": "<b>raw</b> text\x00"})
    assert ok.status_code == 201 and ok.json()["title"] == "Line one line two" and ok.json()["body"] == "<b>raw</b> text"
    assert (await client.post(f"{BASE}/articles/{art.id}/posts", headers=h, json={"title": "t"})).status_code == 422


async def test_one_conversation_per_story_even_across_outlet_copies(client, news, session):
    h = await named(client, "a@example.com", "Asha")
    from app.models.article import Article

    copies = (await session.execute(select(Article).where(Article.title.contains("rade corridor")))).scalars().all()
    dup, canon = next(a for a in copies if a.duplicate_of_id), next(a for a in copies if a.duplicate_of_id is None)
    post = await new_post(client, h, dup.id)
    assert post["article_id"] == str(canon.id)
    assert [p["id"] for p in (await posts(client, h, canon.id))["items"]] == [post["id"]]
    assert [p["id"] for p in (await posts(client, h, dup.id))["items"]] == [post["id"]]


# ------------------------------------------------------------------ replies and nesting


async def test_replies_nest_and_know_their_depth(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    c1 = await reply(client, b, post["id"], "Top level")
    c2 = await reply(client, a, post["id"], "Another top level")
    c11 = await reply(client, a, post["id"], "Child", c1["id"])
    c111 = await reply(client, b, post["id"], "Grandchild", c11["id"])
    page = await comments(client, a, post["id"], sort="new")
    assert page["total"] == 4 and [c["id"] for c in page["items"]] == [c2["id"], c1["id"]]
    root = next(c for c in page["items"] if c["id"] == c1["id"])
    assert root["depth"] == 1 and root["replies"][0]["id"] == c11["id"] and root["replies"][0]["depth"] == 2
    assert root["replies"][0]["replies"][0]["id"] == c111["id"] and root["replies"][0]["replies"][0]["depth"] == 3
    assert [r["author"]["name"] for r in flat([root])] == ["Bala", "Asha", "Bala"]
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=a)).json()["comment_count"] == 4


async def test_reply_depth_is_limited_and_the_limit_is_configurable(client, news, session, monkeypatch):
    h = await named(client, "a@example.com", "Asha")
    post = await new_post(client, h, (await story(session)).id)
    parent, chain = None, []
    for level in range(1, 5):
        c = await reply(client, h, post["id"], f"level {level}", parent)
        assert c["depth"] == level and c["can_reply"] == (level < 4)
        chain.append(c)
        parent = c["id"]
    too_deep = await client.post(f"{BASE}/posts/{post['id']}/comments", headers=h, json={"body": "too deep", "parent_id": parent})
    assert too_deep.status_code == 422 and "4 levels deep" in too_deep.json()["detail"]
    set_env(monkeypatch, discussion_max_depth=2)
    assert (await client.post(f"{BASE}/posts/{post['id']}/comments", headers=h, json={"body": "x", "parent_id": chain[1]["id"]})).status_code == 422
    deepest = next(c for c in flat((await comments(client, h, post["id"]))["items"]) if c["depth"] == 2)
    assert deepest["can_reply"] is False


async def test_a_reply_must_belong_to_the_same_post(client, news, session):
    h = await named(client, "a@example.com", "Asha")
    art = await story(session)
    p1, p2 = await new_post(client, h, art.id, "One"), await new_post(client, h, art.id, "Two")
    c = await reply(client, h, p1["id"], "On post one")
    r = await client.post(f"{BASE}/posts/{p2['id']}/comments", headers=h, json={"body": "cross", "parent_id": c["id"]})
    assert r.status_code == 404 and "isn't part of this post" in r.json()["detail"]
    assert (await client.post(f"{BASE}/posts/{p1['id']}/comments", headers=h, json={"body": "x", "parent_id": str(uuid.uuid4())})).status_code == 404
    assert (await client.post(f"{BASE}/posts/{uuid.uuid4()}/comments", headers=h, json={"body": "x"})).status_code == 404
    assert (await client.post(f"{BASE}/posts/{p1['id']}/comments", headers=h, json={"body": "  "})).status_code == 422


async def test_database_refuses_a_parent_on_a_different_post(client, news, session):
    from sqlalchemy import event
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    h = await named(client, "a@example.com", "Asha")
    art = await story(session)
    p1, p2 = await new_post(client, h, art.id, "One"), await new_post(client, h, art.id, "Two")
    c = await reply(client, h, p1["id"])
    # SQLite only enforces foreign keys on connections that ask for it (PostgreSQL always does), so ask for it here.
    engine = create_async_engine(str(session.bind.url))

    @event.listens_for(engine.sync_engine, "connect")
    def _fk_on(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    cid, p1id, p2id = uuid.UUID(c["id"]), uuid.UUID(p1["id"]), uuid.UUID(p2["id"])
    try:
        async with AsyncSession(engine) as s2:
            s2.add(DiscussionComment(post_id=p1id, parent_id=cid, root_id=cid, depth=2, body="same post: allowed"))
            await s2.commit()
        async with AsyncSession(engine) as s3:
            s3.add(DiscussionComment(post_id=p2id, parent_id=cid, root_id=cid, depth=2, body="other post: refused"))
            with pytest.raises(IntegrityError):
                await s3.commit()
    finally:
        await engine.dispose()


async def test_thread_size_is_capped(client, news, session, monkeypatch):
    set_env(monkeypatch, discussion_max_thread_size=3)
    h = await named(client, "a@example.com", "Asha")
    post = await new_post(client, h, (await story(session)).id)
    root = await reply(client, h, post["id"])
    a = await reply(client, h, post["id"], "a", root["id"])
    await reply(client, h, post["id"], "b", a["id"])
    full = await client.post(f"{BASE}/posts/{post['id']}/comments", headers=h, json={"body": "one too many", "parent_id": root["id"]})
    assert full.status_code == 409 and "thread is full" in full.json()["detail"]
    assert (await client.post(f"{BASE}/posts/{post['id']}/comments", headers=h, json={"body": "new top level"})).status_code == 201  # other threads are unaffected


# ------------------------------------------------------------------ sorting and cursor paging


async def seed_posts(client, h, art_id, n):
    out = []
    for i in range(n):
        out.append(await new_post(client, h, art_id, f"Post {i}", f"Body {i}"))
        await asyncio.sleep(0.01)  # distinct timestamps
    return out


async def test_sorting_posts_newest_top_and_relevant(client, news, session):
    me = await named(client, "me@example.com", "Writer")
    voters = [await named(client, f"v{i}@example.com", f"Voter{i}") for i in range(3)]
    art = await story(session)
    old, mid, new = await seed_posts(client, me, art.id, 3)
    for v in voters:
        assert (await vote(client, v, "post", old["id"], 1)).status_code == 200  # the oldest post is the most upvoted
    assert (await vote(client, voters[0], "post", mid["id"], 1)).status_code == 200
    ids = lambda page: [p["id"] for p in page["items"]]  # noqa: E731
    assert ids(await posts(client, me, art.id, sort="new")) == [new["id"], mid["id"], old["id"]]
    assert ids(await posts(client, me, art.id, sort="top")) == [old["id"], mid["id"], new["id"]]
    rel = ids(await posts(client, me, art.id, sort="relevant"))
    assert rel[0] == old["id"] and set(rel) == {old["id"], mid["id"], new["id"]}  # three votes outweigh a few seconds of age
    assert ids(await posts(client, me, art.id)) == rel  # relevant is the default
    assert (await client.get(f"{BASE}/articles/{art.id}/posts", headers=me, params={"sort": "hot"})).status_code == 422


async def test_sorting_applies_inside_threads_too(client, news, session):
    me, v1, v2 = await named(client, "me@example.com", "Writer"), await named(client, "v1@example.com", "One"), await named(client, "v2@example.com", "Two")
    post = await new_post(client, me, (await story(session)).id)
    root = await reply(client, me, post["id"], "root")
    first = await reply(client, me, post["id"], "first reply", root["id"])
    second = await reply(client, me, post["id"], "second reply", root["id"])
    await vote(client, v1, "comment", first["id"], 1)
    await vote(client, v2, "comment", first["id"], 1)
    async def order(sort):
        return [r["id"] for r in (await comments(client, me, post["id"], sort=sort))["items"][0]["replies"]]

    assert await order("new") == [second["id"], first["id"]]
    assert await order("top") == [first["id"], second["id"]]
    assert (await order("relevant"))[0] == first["id"]


@pytest.mark.parametrize("sort", ["new", "top", "relevant"])
async def test_posts_page_with_a_cursor_without_gaps_or_repeats(client, news, session, sort):
    me = await named(client, "me@example.com", "Writer")
    voters = [await named(client, f"v{i}@example.com", f"Voter{i}") for i in range(2)]
    art = await story(session)
    made = await seed_posts(client, me, art.id, 7)
    await vote(client, voters[0], "post", made[2]["id"], 1)
    await vote(client, voters[1], "post", made[2]["id"], 1)
    await vote(client, voters[0], "post", made[4]["id"], -1)
    everything = [p["id"] for p in (await posts(client, me, art.id, sort=sort, limit=50))["items"]]
    assert len(everything) == 7
    seen, cursor, pages = [], None, 0
    while True:
        page = await posts(client, me, art.id, sort=sort, limit=3, **({"cursor": cursor} if cursor else {}))
        seen += [p["id"] for p in page["items"]]
        pages += 1
        assert page["total"] == 7
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert pages == 3 and seen == everything and len(set(seen)) == 7


async def test_a_post_arriving_between_pages_causes_no_repeats(client, news, session):
    me = await named(client, "me@example.com", "Writer")
    art = await story(session)
    await seed_posts(client, me, art.id, 5)
    first = await posts(client, me, art.id, sort="new", limit=2)
    await new_post(client, me, art.id, "Arrived mid-read", "late")
    rest, cursor = [], first["next_cursor"]
    while cursor:
        page = await posts(client, me, art.id, sort="new", limit=2, cursor=cursor)
        rest += [p["id"] for p in page["items"]]
        cursor = page["next_cursor"]
    assert not {p["id"] for p in first["items"]} & set(rest) and len(rest) == 3  # the newcomer is on page one next time, not repeated here


async def test_comments_page_by_top_level_thread_with_replies_attached(client, news, session):
    me = await named(client, "me@example.com", "Writer")
    post = await new_post(client, me, (await story(session)).id)
    roots = []
    for i in range(5):
        r = await reply(client, me, post["id"], f"root {i}")
        await reply(client, me, post["id"], f"child of {i}", r["id"])
        roots.append(r["id"])
        await asyncio.sleep(0.01)
    p1 = await comments(client, me, post["id"], sort="new", limit=2)
    assert len(p1["items"]) == 2 and all(len(c["replies"]) == 1 for c in p1["items"]) and p1["total"] == 10 and p1["next_cursor"]
    p2 = await comments(client, me, post["id"], sort="new", limit=2, cursor=p1["next_cursor"])
    p3 = await comments(client, me, post["id"], sort="new", limit=2, cursor=p2["next_cursor"])
    got = [c["id"] for p in (p1, p2, p3) for c in p["items"]]
    assert got == list(reversed(roots)) and p3["next_cursor"] is None


async def test_bad_cursors_are_refused_politely(client, news, session):
    me = await named(client, "me@example.com", "Writer")
    art = await story(session)
    await seed_posts(client, me, art.id, 3)
    cursor = (await posts(client, me, art.id, sort="new", limit=1))["next_cursor"]
    for bad in ("garbage", cursor[:-3] + "xyz", ""):
        r = await client.get(f"{BASE}/articles/{art.id}/posts", headers=me, params={"sort": "new", "cursor": bad, "limit": 1})
        assert r.status_code in (200, 422)
        if bad == "garbage":
            assert r.status_code == 422 and "no longer valid" in r.json()["detail"]
    wrong_sort = await client.get(f"{BASE}/articles/{art.id}/posts", headers=me, params={"sort": "top", "cursor": cursor})
    assert wrong_sort.status_code == 422
    assert (await client.get(f"{BASE}/articles/{art.id}/posts", headers=me, params={"limit": 0})).status_code == 422
    assert (await client.get(f"{BASE}/articles/{art.id}/posts", headers=me, params={"limit": 51})).status_code == 422


# ------------------------------------------------------------------ votes


async def test_voting_up_down_and_taking_it_back(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    pid = post["id"]
    assert (await vote(client, b, "post", pid, 1)).json() == {"score": 1, "my_vote": 1}
    assert (await vote(client, b, "post", pid, 1)).json() == {"score": 1, "my_vote": 1}  # repeating a vote changes nothing
    assert (await vote(client, b, "post", pid, -1)).json() == {"score": -1, "my_vote": -1}  # switching swings by two
    assert (await vote(client, b, "post", pid, 0)).json() == {"score": 0, "my_vote": 0}
    assert (await vote(client, b, "post", pid, 0)).json() == {"score": 0, "my_vote": 0}  # clearing twice is fine
    assert (await client.get(f"{BASE}/posts/{pid}", headers=b)).json()["my_vote"] == 0


async def test_each_reader_has_one_vote_and_sees_only_their_own(client, news, session):
    a = await named(client, "a@example.com", "Asha")
    others = [await named(client, f"o{i}@example.com", f"Other{i}") for i in range(3)]
    post = await new_post(client, a, (await story(session)).id)
    c = await reply(client, a, post["id"])
    for v in others[:2]:
        await vote(client, v, "post", post["id"], 1)
        await vote(client, v, "comment", c["id"], -1)
    await vote(client, others[2], "post", post["id"], -1)
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=a)).json()["score"] == 1
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=a)).json()["my_vote"] == 0  # the author did not vote
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=others[0])).json()["my_vote"] == 1
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=others[2])).json()["my_vote"] == -1
    page = await comments(client, others[1], post["id"])
    assert page["items"][0]["score"] == -2 and page["items"][0]["my_vote"] == -1
    assert (await comments(client, a, post["id"]))["items"][0]["my_vote"] == 0


async def test_the_database_itself_refuses_duplicate_and_invalid_votes(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    c = await reply(client, a, post["id"])
    bid = (await session.execute(select(User.id).where(User.email == "b@example.com"))).scalar_one()
    session.add(PostVote(post_id=uuid.UUID(post["id"]), user_id=bid, value=1))
    await session.commit()
    session.add(PostVote(post_id=uuid.UUID(post["id"]), user_id=bid, value=-1))
    with pytest.raises(IntegrityError):  # second vote by the same reader on the same post
        await session.commit()
    await session.rollback()
    session.add(CommentVote(comment_id=uuid.UUID(c["id"]), user_id=bid, value=1))
    await session.commit()
    session.add(CommentVote(comment_id=uuid.UUID(c["id"]), user_id=bid, value=1))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()
    aid = (await session.execute(select(User.id).where(User.email == "a@example.com"))).scalar_one()
    for bad in (0, 2, -5):
        session.add(PostVote(post_id=uuid.UUID(post["id"]), user_id=aid, value=bad))
        with pytest.raises(IntegrityError):  # only +1 or -1 can ever be stored
            await session.commit()
        await session.rollback()
    assert b is not None


async def test_voting_rules(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    c = await reply(client, a, post["id"])
    own = await vote(client, a, "post", post["id"], 1)
    assert own.status_code == 403 and "your own" in own.json()["detail"]
    assert (await vote(client, a, "comment", c["id"], 1)).status_code == 403
    for bad in (2, -2, "up", None):
        assert (await client.put(f"{BASE}/posts/{post['id']}/vote", headers=b, json={"value": bad})).status_code == 422
    assert (await vote(client, b, "post", str(uuid.uuid4()), 1)).status_code == 404
    assert (await vote(client, b, "comment", str(uuid.uuid4()), 1)).status_code == 404
    assert (await client.put(f"{BASE}/posts/{post['id']}/vote", json={"value": 1})).status_code == 401
    await client.delete(f"{BASE}/comments/{c['id']}", headers=a)
    assert (await vote(client, b, "comment", c["id"], 1)).status_code == 409  # deleted: closed to votes


async def test_simultaneous_votes_from_different_readers_all_count(client, news, session):
    a = await named(client, "a@example.com", "Asha")
    voters = [await named(client, f"v{i}@example.com", f"Voter{i}") for i in range(5)]
    post = await new_post(client, a, (await story(session)).id)
    results = await asyncio.gather(*[vote(client, v, "post", post["id"], 1) for v in voters])
    assert all(r.status_code == 200 for r in results)
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=a)).json()["score"] == 5


async def test_the_same_reader_voting_twice_at_once_still_counts_once(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    results = await asyncio.gather(*[vote(client, b, "post", post["id"], 1) for _ in range(4)])
    assert all(r.status_code == 200 for r in results)
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=a)).json()["score"] == 1
    assert (await session.execute(select(func.count()).select_from(PostVote))).scalar_one() == 1


async def test_cached_counts_match_the_votes_table(client, news, session):
    a = await named(client, "a@example.com", "Asha")
    vs = [await named(client, f"v{i}@example.com", f"Voter{i}") for i in range(4)]
    post = await new_post(client, a, (await story(session)).id)
    for v, val in zip(vs, (1, 1, -1, 1)):
        await vote(client, v, "post", post["id"], val)
    await vote(client, vs[0], "post", post["id"], -1)
    await vote(client, vs[1], "post", post["id"], 0)
    session.expire_all()
    row = (await session.execute(select(DiscussionPost))).scalar_one()
    real = (await session.execute(select(func.coalesce(func.sum(PostVote.value), 0), func.count(), func.coalesce(func.sum(PostVote.value > 0), 0)))).one()
    assert row.score == real[0] == -1 and row.up_count + row.down_count == real[1] and row.up_count == real[2]


# ------------------------------------------------------------------ edit and delete


async def test_only_the_author_can_edit(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    c = await reply(client, a, post["id"], "original")
    stranger = await client.patch(f"{BASE}/posts/{post['id']}", headers=b, json={"body": "hijacked"})
    assert stranger.status_code == 403 and stranger.json()["detail"] == "You can only change your own post."
    assert (await client.patch(f"{BASE}/comments/{c['id']}", headers=b, json={"body": "hijacked"})).status_code == 403
    assert (await client.patch(f"{BASE}/posts/{post['id']}", json={"body": "x"})).status_code == 401
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=a)).json()["body"] == "The pricing looks steep for small teams."  # untouched
    assert (await comments(client, a, post["id"]))["items"][0]["body"] == "original"
    mine = await client.patch(f"{BASE}/posts/{post['id']}", headers=a, json={"title": "Better title", "body": "Better body"})
    assert mine.status_code == 200 and mine.json()["title"] == "Better title" and mine.json()["edited_at"]
    mc = await client.patch(f"{BASE}/comments/{c['id']}", headers=a, json={"body": "revised"})
    assert mc.status_code == 200 and mc.json()["body"] == "revised" and mc.json()["edited_at"]
    assert (await client.patch(f"{BASE}/posts/{uuid.uuid4()}", headers=a, json={"body": "x"})).status_code == 404


async def test_edit_validation_and_no_op_edits(client, news, session):
    a = await named(client, "a@example.com", "Asha")
    post = await new_post(client, a, (await story(session)).id)
    assert (await client.patch(f"{BASE}/posts/{post['id']}", headers=a, json={})).status_code == 422
    assert (await client.patch(f"{BASE}/posts/{post['id']}", headers=a, json={"body": "  "})).status_code == 422
    same = await client.patch(f"{BASE}/posts/{post['id']}", headers=a, json={"body": post["body"]})
    assert same.status_code == 200 and same.json()["edited_at"] is None  # saving identical text isn't an "edit"
    only_title = await client.patch(f"{BASE}/posts/{post['id']}", headers=a, json={"title": "New"})
    assert only_title.json()["body"] == post["body"] and only_title.json()["title"] == "New"


async def test_deleting_removes_the_words_but_keeps_the_conversation(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    art = await story(session)
    post = await new_post(client, a, art.id, "Secret title", "Secret body")
    root = await reply(client, a, post["id"], "My comment")
    child = await reply(client, b, post["id"], "Bala replies to Asha", root["id"])
    lonely = await reply(client, a, post["id"], "No replies to this one")
    assert (await client.delete(f"{BASE}/comments/{root['id']}", headers=b)).status_code == 403  # not yours
    assert (await client.delete(f"{BASE}/comments/{root['id']}", headers=a)).status_code == 204
    assert (await client.delete(f"{BASE}/comments/{root['id']}", headers=a)).status_code == 204  # deleting twice is fine
    assert (await client.delete(f"{BASE}/comments/{lonely['id']}", headers=a)).status_code == 204
    page = await comments(client, b, post["id"])
    assert [c["id"] for c in page["items"]] == [root["id"]]  # the childless deleted comment simply disappears
    held = page["items"][0]
    assert held["status"] == "deleted" and held["body"] is None and held["author"] is None and held["can_reply"] is False
    assert held["replies"][0]["id"] == child["id"] and held["replies"][0]["body"] == "Bala replies to Asha"  # the reply keeps its place
    assert page["total"] == 1
    stored = (await session.execute(select(DiscussionComment).where(DiscussionComment.id == uuid.UUID(root["id"])))).scalar_one()
    assert stored.body == "" and stored.deleted_at is not None  # the words are erased at rest, not just hidden
    assert (await client.patch(f"{BASE}/comments/{root['id']}", headers=a, json={"body": "undo"})).status_code == 409
    assert (await client.post(f"{BASE}/posts/{post['id']}/comments", headers=b, json={"body": "x", "parent_id": root["id"]})).status_code == 409
    assert (await client.delete(f"{BASE}/posts/{post['id']}", headers=b)).status_code == 403
    assert (await client.delete(f"{BASE}/posts/{post['id']}", headers=a)).status_code == 204
    gone = (await client.get(f"{BASE}/posts/{post['id']}", headers=b)).json()
    assert gone["status"] == "deleted" and gone["title"] is None and gone["body"] is None and gone["author"] is None
    assert (await posts(client, b, art.id))["items"] == [] and (await posts(client, b, art.id))["total"] == 0
    assert (await client.post(f"{BASE}/posts/{post['id']}/comments", headers=b, json={"body": "late"})).status_code == 409
    assert (await client.patch(f"{BASE}/posts/{post['id']}", headers=a, json={"body": "undo"})).status_code == 409
    row = (await session.execute(select(DiscussionPost))).scalar_one()
    assert row.title == "" and row.body == ""


async def test_a_deleted_post_still_shows_the_replies_people_wrote(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    await reply(client, b, post["id"], "A reply to a post that is later withdrawn")
    await client.delete(f"{BASE}/posts/{post['id']}", headers=a)
    page = await comments(client, b, post["id"])
    assert page["items"][0]["body"] == "A reply to a post that is later withdrawn"


# ------------------------------------------------------------------ reports and moderation


async def test_reporting(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    c = await reply(client, a, post["id"])
    own = await client.post(f"{BASE}/posts/{post['id']}/report", headers=a, json={"reason": "spam"})
    assert own.status_code == 400 and "delete it instead" in own.json()["detail"]
    ok = await client.post(f"{BASE}/posts/{post['id']}/report", headers=b, json={"reason": "spam", "note": "  looks like an advert\x00 "})
    assert ok.status_code == 201 and ok.json() == {"reported": True}
    dup = await client.post(f"{BASE}/posts/{post['id']}/report", headers=b, json={"reason": "abusive"})
    assert dup.status_code == 409 and "already reported" in dup.json()["detail"]
    assert (await client.post(f"{BASE}/comments/{c['id']}/report", headers=b, json={"reason": "misleading"})).status_code == 201
    assert (await client.post(f"{BASE}/comments/{c['id']}/report", headers=b, json={"reason": "misleading"})).status_code == 409
    for bad in ({"reason": "rude"}, {}, {"reason": "spam", "note": "x" * 1001}):
        assert (await client.post(f"{BASE}/posts/{post['id']}/report", headers=a, json=bad)).status_code == 422
    assert (await client.post(f"{BASE}/posts/{uuid.uuid4()}/report", headers=b, json={"reason": "spam"})).status_code == 404
    assert (await client.post(f"{BASE}/posts/{post['id']}/report", json={"reason": "spam"})).status_code == 401
    stored = (await session.execute(select(PostReport))).scalar_one()
    assert stored.note == "looks like an advert" and (await session.execute(select(func.count()).select_from(CommentReport))).scalar_one() == 1
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=b)).json()["status"] == "ok"  # one report hides nothing


async def test_the_database_allows_one_report_per_reader_per_item(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    bid = (await session.execute(select(User.id).where(User.email == "b@example.com"))).scalar_one()
    session.add(PostReport(post_id=uuid.UUID(post["id"]), reporter_id=bid, reason="spam"))
    await session.commit()
    session.add(PostReport(post_id=uuid.UUID(post["id"]), reporter_id=bid, reason="other"))
    with pytest.raises(IntegrityError):
        await session.commit()
    await session.rollback()


async def test_enough_reports_from_different_readers_hides_an_item_pending_review(client, news, session):
    a = await named(client, "a@example.com", "Asha")
    reporters = [await named(client, f"r{i}@example.com", f"Reporter{i}") for i in range(3)]
    art = await story(session)
    post = await new_post(client, a, art.id, "Questionable", "Questionable body")
    c = await reply(client, a, post["id"], "Questionable comment")
    kid = await reply(client, reporters[0], post["id"], "A fine reply underneath", c["id"])
    for r in reporters[:2]:
        await client.post(f"{BASE}/comments/{c['id']}/report", headers=r, json={"reason": "abusive"})
    assert (await comments(client, a, post["id"]))["items"][0]["status"] == "ok"  # two of three
    await client.post(f"{BASE}/comments/{c['id']}/report", headers=reporters[2], json={"reason": "abusive"})
    page = await comments(client, reporters[0], post["id"])
    held = page["items"][0]
    assert held["status"] == "hidden" and held["body"] is None and held["author"] is None  # hidden from everyone
    assert held["replies"][0]["id"] == kid["id"] and held["replies"][0]["body"] == "A fine reply underneath"  # the thread survives
    assert (await vote(client, reporters[0], "comment", c["id"], 1)).status_code == 409
    for r in reporters:
        await client.post(f"{BASE}/posts/{post['id']}/report", headers=r, json={"reason": "spam"})
    assert (await posts(client, a, art.id))["items"] == []
    hidden_post = (await client.get(f"{BASE}/posts/{post['id']}", headers=a)).json()
    assert hidden_post["status"] == "hidden" and hidden_post["title"] is None and hidden_post["body"] is None
    assert (await client.post(f"{BASE}/posts/{post['id']}/comments", headers=a, json={"body": "x"})).status_code == 409


async def test_the_hiding_threshold_is_configurable(client, news, session, monkeypatch):
    set_env(monkeypatch, discussion_hide_after_reports=1)
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    await client.post(f"{BASE}/posts/{post['id']}/report", headers=b, json={"reason": "other"})
    assert (await client.get(f"{BASE}/posts/{post['id']}", headers=a)).json()["status"] == "hidden"


async def test_moderation_is_for_moderators_only(client, news, session):
    a = await named(client, "a@example.com", "Asha")
    for method, path in (("get", "/api/admin/discussion/reports"), ("post", f"/api/admin/discussion/posts/{uuid.uuid4()}/restore"),
                         ("post", f"/api/admin/discussion/comments/{uuid.uuid4()}/remove")):
        assert (await getattr(client, method)(path, headers=a)).status_code == 403
        assert (await getattr(client, method)(path)).status_code == 401


async def test_moderators_review_restore_and_remove(client, news, session, monkeypatch):
    set_env(monkeypatch, discussion_hide_after_reports=2)
    a, mod = await named(client, "a@example.com", "Asha"), await named(client, "mod@example.com", "Desk")
    rs = [await named(client, f"r{i}@example.com", f"Reporter{i}") for i in range(3)]
    await make_admin(session, "mod@example.com")
    art = await story(session)
    keep, drop = await new_post(client, a, art.id, "Fine really", "Original wording"), await new_post(client, a, art.id, "Nasty", "Nasty wording")
    for r, reason in zip(rs[:2], ("abusive", "spam")):
        await client.post(f"{BASE}/posts/{keep['id']}/report", headers=r, json={"reason": reason, "note": "n"})
        await client.post(f"{BASE}/posts/{drop['id']}/report", headers=r, json={"reason": "abusive"})
    queue = (await client.get("/api/admin/discussion/reports", headers=mod)).json()
    assert {q["id"] for q in queue} == {keep["id"], drop["id"]} and all(q["reports"] == 2 and q["status"] == "hidden" for q in queue)
    item = next(q for q in queue if q["id"] == keep["id"])
    assert item["text"] == "Fine really\n\nOriginal wording" and item["author"] == "Asha" and item["reasons"] == {"abusive": 1, "spam": 1}  # moderators see the original
    assert (await client.post(f"/api/admin/discussion/posts/{keep['id']}/restore", headers=mod)).json() == {"status": "ok"}
    assert (await client.get(f"{BASE}/posts/{keep['id']}", headers=a)).json()["body"] == "Original wording"
    await client.post(f"{BASE}/posts/{keep['id']}/report", headers=rs[2], json={"reason": "spam"})
    await client.post(f"{BASE}/posts/{keep['id']}/report", headers=mod, json={"reason": "spam"})
    assert (await client.get(f"{BASE}/posts/{keep['id']}", headers=a)).json()["status"] == "ok"  # a reviewed item can't be hidden again by new reports
    assert (await client.post(f"/api/admin/discussion/posts/{drop['id']}/remove", headers=mod)).json() == {"status": "removed"}
    gone = (await client.get(f"{BASE}/posts/{drop['id']}", headers=a)).json()
    assert gone["status"] == "removed" and gone["body"] is None
    raw = (await session.execute(select(DiscussionPost).where(DiscussionPost.id == uuid.UUID(drop["id"])))).scalar_one()
    assert raw.body == "" and raw.title == "" and raw.removed
    remaining = (await client.get("/api/admin/discussion/reports", headers=mod)).json()
    assert [q["id"] for q in remaining] == [keep["id"]]  # the new, unresolved reports on the restored post
    assert (await client.post(f"/api/admin/discussion/posts/{uuid.uuid4()}/restore", headers=mod)).status_code == 404
    assert (await client.post(f"/api/admin/discussion/posts/{keep['id']}/ban", headers=mod)).status_code == 422


async def test_moderators_can_handle_comments_too(client, news, session, monkeypatch):
    set_env(monkeypatch, discussion_hide_after_reports=1)
    a, mod, r = await named(client, "a@example.com", "Asha"), await named(client, "m@example.com", "Desk"), await named(client, "r@example.com", "Rep")
    await make_admin(session, "m@example.com")
    post = await new_post(client, a, (await story(session)).id)
    c = await reply(client, a, post["id"], "Questionable")
    await client.post(f"{BASE}/comments/{c['id']}/report", headers=r, json={"reason": "misleading"})
    queue = (await client.get("/api/admin/discussion/reports", headers=mod)).json()
    assert [(q["kind"], q["id"], q["post_id"]) for q in queue] == [("comment", c["id"], post["id"])] and queue[0]["text"] == "Questionable"
    assert (await client.post(f"/api/admin/discussion/comments/{c['id']}/remove", headers=mod)).json() == {"status": "removed"}
    assert (await client.get("/api/admin/discussion/reports", headers=mod)).json() == []


# ------------------------------------------------------------------ writing allowance


async def test_writing_allowance_is_per_reader(client, news, session, monkeypatch):
    set_env(monkeypatch, rate_limit_enabled="true", discussion_write_per_minute=3, rate_limit_default_per_minute=1000)
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    art = await story(session)
    codes = [(await client.post(f"{BASE}/articles/{art.id}/posts", headers=a, json={"title": f"t{i}", "body": "b"})).status_code for i in range(5)]
    assert codes == [201, 201, 201, 429, 429]
    blocked = await client.post(f"{BASE}/articles/{art.id}/posts", headers=a, json={"title": "t", "body": "b"})
    assert "writing very quickly" in blocked.json()["detail"]
    assert (await client.post(f"{BASE}/articles/{art.id}/posts", headers=b, json={"title": "t", "body": "b"})).status_code == 201  # someone else is unaffected
    assert (await client.get(f"{BASE}/articles/{art.id}/posts", headers=a)).status_code == 200  # reading is never limited by it


# ------------------------------------------------------------------ viewer-specific flags


async def test_ownership_flags_are_relative_to_the_viewer(client, news, session):
    a, b = await named(client, "a@example.com", "Asha"), await named(client, "b@example.com", "Bala")
    post = await new_post(client, a, (await story(session)).id)
    await reply(client, a, post["id"], "Asha's reply")
    await reply(client, b, post["id"], "Bala's reply")
    mine = {c["body"]: (c["is_mine"], c["author"]["is_you"]) for c in (await comments(client, a, post["id"]))["items"]}
    theirs = {c["body"]: (c["is_mine"], c["author"]["is_you"]) for c in (await comments(client, b, post["id"]))["items"]}
    assert mine == {"Asha's reply": (True, True), "Bala's reply": (False, False)}
    assert theirs == {"Asha's reply": (False, False), "Bala's reply": (True, True)}
    assert (await posts(client, a, (await story(session)).id))["items"][0]["is_mine"] is True
    assert (await posts(client, b, (await story(session)).id))["items"][0]["is_mine"] is False


async def test_relevance_changes_with_votes_and_stays_stable_when_nothing_changes(client, news, session):
    a, v = await named(client, "a@example.com", "Asha"), await named(client, "v@example.com", "Vee")
    post = await new_post(client, a, (await story(session)).id)
    before = (await session.execute(select(DiscussionPost.relevance))).scalar_one()
    await vote(client, v, "post", post["id"], 1)
    session.expire_all()
    up = (await session.execute(select(DiscussionPost.relevance))).scalar_one()
    await vote(client, v, "post", post["id"], -1)
    session.expire_all()
    down = (await session.execute(select(DiscussionPost.relevance))).scalar_one()
    assert up > before > down
    await vote(client, v, "post", post["id"], 0)
    session.expire_all()
    assert (await session.execute(select(DiscussionPost.relevance))).scalar_one() == before  # taking a vote back restores the order exactly
