import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import func, select, update

from app.core.config import get_settings
from app.models.archive import EditionSnapshot
from app.models.article import Article
from app.models.user import User
from app.services import edition_service
from app.workers import jobs
from tests.conftest import onboard, register


async def open_edition(client, h, budget=None):
    r = await client.get("/api/editions/today", headers=h, params={"budget": budget} if budget else {})
    assert r.status_code == 200, r.text
    return r.json()


async def reprint(client, h, budget=None):
    return await client.post("/api/editions/generate", headers=h, json={"force": True, **({"budget": budget} if budget else {})})


def today() -> str:
    return edition_service.edition_today().isoformat()


async def archive_day(client, h, day=None, **params):
    return await client.get(f"/api/archive/{day or today()}", headers=h, params=params)


async def count_snapshots(session, *where):
    return (await session.execute(select(func.count()).select_from(EditionSnapshot).where(*where))).scalar_one()


def set_limit(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k.upper(), str(v))
    get_settings.cache_clear()


# ------------------------------------------------------------------ opening freezes a snapshot

async def test_opening_an_edition_archives_it_exactly_as_shown(client, news):
    h = await register(client)
    await onboard(client, h)
    shown = await open_edition(client, h)
    month = (await client.get("/api/archive", headers=h)).json()
    assert [d["date"] for d in month["days"]] == [today()] and month["days"][0]["story_count"] == 12
    assert month["today"] == today() and month["retention_days"] == 90
    day = (await archive_day(client, h)).json()
    assert day["edition"] == shown and day["kind"] == "printed" and day["version"] == 1
    for sec in day["edition"]["sections"]:
        for st in sec["stories"]:
            assert st["article"]["url"].startswith("http")  # archived papers still link to the original


async def test_opening_twice_does_not_duplicate(client, news, session):
    h = await register(client)
    await onboard(client, h)
    await open_edition(client, h)
    await open_edition(client, h)
    assert await count_snapshots(session) == 1


async def test_snapshots_are_immutable_when_articles_change_later(client, news, session):
    h = await register(client)
    await onboard(client, h)
    ed = await open_edition(client, h)
    main = ed["sections"][0]["stories"][0]["article"]
    await session.execute(update(Article).where(Article.id == uuid.UUID(main["id"])).values(title="Edited after publication"))
    await session.commit()
    day = (await archive_day(client, h)).json()
    assert day["edition"]["sections"][0]["stories"][0]["article"]["title"] == main["title"]  # frozen
    live = (await client.get(f"/api/news/{main['id']}", headers=h)).json()
    assert live["title"] == "Edited after publication"  # while the live article moved on


async def test_pre_generated_editions_are_not_archived_until_opened(client, news, session):
    h = await register(client)
    await onboard(client, h)
    await session.execute(update(User).values(last_login_at=datetime.now(timezone.utc)))
    await session.commit()
    assert await jobs.prepare_daily_editions() == 1  # the worker built it in the background
    assert (await client.get("/api/archive", headers=h)).json()["days"] == []
    await open_edition(client, h)  # the reader opens it
    assert len((await client.get("/api/archive", headers=h)).json()["days"]) == 1


async def test_fallback_and_empty_editions_are_not_archived(client, news, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("retrieval exploded")

    monkeypatch.setattr(edition_service, "plan_edition", boom)
    h = await register(client)
    assert (await open_edition(client, h))["is_fallback"] is True
    assert (await client.get("/api/archive", headers=h)).json()["days"] == []


async def test_nothing_to_archive_when_there_is_no_news(client):
    h = await register(client)
    assert (await open_edition(client, h))["story_count"] == 0
    assert (await client.get("/api/archive", headers=h)).json()["days"] == []


# ------------------------------------------------------------------ lengths

async def test_every_opened_length_is_kept_with_the_readers_length_first(client, news):
    h = await register(client)
    await onboard(client, h, budget=10)
    for b in (2, 5, 10):
        await open_edition(client, h, b)
    day = (await archive_day(client, h)).json()
    assert day["budget"] == 10  # the reader's own length opens first
    assert [a["budget"] for a in day["available"]] == [10, 2, 5]
    assert [a["label"] for a in day["available"]] == ["10-minute edition", "2-minute edition", "5-minute edition"]
    assert (await archive_day(client, h, budget=2)).json()["edition"]["story_count"] == 6
    assert (await archive_day(client, h, budget=20)).status_code == 404
    entry = (await client.get("/api/archive", headers=h)).json()["days"][0]
    assert entry["budgets"] == [2, 5, 10] and entry["story_count"] == 12


async def test_default_length_falls_back_to_the_closest_opened_one(client, news):
    h = await register(client)
    await onboard(client, h, budget=10)
    await open_edition(client, h, 2)
    await open_edition(client, h, 20)
    assert (await archive_day(client, h)).json()["budget"] == 2  # |2-10| < |20-10|: the closest length opens first


# ------------------------------------------------------------------ reprints

async def test_every_reprint_is_kept_and_labelled(client, news):
    h = await register(client)
    await onboard(client, h)
    first = await open_edition(client, h)
    r = await reprint(client, h)
    assert r.status_code == 200 and r.json()["version"] == 2
    day = (await archive_day(client, h)).json()
    assert day["version"] == 2 and day["kind"] == "reprint"  # latest by default
    versions = day["available"][0]["versions"]
    assert [(v["version"], v["kind"]) for v in versions] == [(1, "printed"), (2, "reprint")]
    assert all(v["generated_at"] for v in versions)  # the client renders these as "Printed 8:00 AM" / "Reprint 2:15 PM"
    original = (await archive_day(client, h, version=1)).json()
    assert original["kind"] == "printed" and original["edition"] == first  # the first copy is untouched
    assert (await archive_day(client, h, version=9)).status_code == 404


async def test_reprints_are_capped_per_user_per_day_across_lengths(client, news, session, monkeypatch):
    set_limit(monkeypatch, archive_max_reprints_per_day=2)
    h = await register(client)
    await onboard(client, h)
    await open_edition(client, h, 10)
    assert (await reprint(client, h, 10)).status_code == 200  # reprint 1
    assert (await reprint(client, h, 5)).status_code == 200  # first copy of a new length: not a reprint
    assert (await reprint(client, h, 10)).status_code == 200  # reprint 2
    blocked = await reprint(client, h, 10)
    assert blocked.status_code == 429
    assert "reprint limit (2)" in blocked.json()["detail"] and "current edition is still here" in blocked.json()["detail"]
    assert (await open_edition(client, h, 10))["version"] == 3  # nothing was rebuilt or lost
    assert await count_snapshots(session) == 4


async def test_reprint_cap_is_per_user(client, news, monkeypatch):
    set_limit(monkeypatch, archive_max_reprints_per_day=1)
    a, b = await register(client, "a@example.com"), await register(client, "b@example.com")
    for h in (a, b):
        await onboard(client, h)
        await open_edition(client, h)
    assert (await reprint(client, a)).status_code == 200
    assert (await reprint(client, a)).status_code == 429
    assert (await reprint(client, b)).status_code == 200  # b's allowance is untouched


async def test_default_cap_is_five(client, news):
    assert get_settings().archive_max_reprints_per_day == 5 and get_settings().archive_retention_days == 90
    h = await register(client)
    await onboard(client, h)
    await open_edition(client, h)
    codes = [(await reprint(client, h)).status_code for _ in range(6)]
    assert codes == [200, 200, 200, 200, 200, 429]


async def test_non_forced_generate_is_never_blocked(client, news, monkeypatch):
    set_limit(monkeypatch, archive_max_reprints_per_day=0)
    h = await register(client)
    await onboard(client, h)
    assert (await client.post("/api/editions/generate", headers=h, json={})).status_code == 200
    assert (await reprint(client, h)).status_code == 429


# ------------------------------------------------------------------ retention

async def _old_snapshot(session, user_id, days_ago, version=1, budget=10):
    d = edition_service.edition_today() - timedelta(days=days_ago)
    session.add(EditionSnapshot(user_id=user_id, edition_date=d, reading_budget=budget, version=version, content={"story_count": 1}))
    await session.commit()
    return d


async def test_retention_removes_old_versions_and_keeps_recent_ones(client, news, session):
    h = await register(client)
    uid = (await session.execute(select(User.id))).scalar_one()
    old = await _old_snapshot(session, uid, 100)
    await _old_snapshot(session, uid, 100, version=2)  # every version is subject to retention
    recent = await _old_snapshot(session, uid, 80)
    await jobs.prune()
    session.expire_all()
    left = {r for (r,) in (await session.execute(select(EditionSnapshot.edition_date))).all()}
    assert left == {recent} and old not in left
    assert (await archive_day(client, h, day=old.isoformat())).status_code == 404


async def test_retention_is_configurable(client, news, session, monkeypatch):
    set_limit(monkeypatch, archive_retention_days=30)
    await register(client)
    uid = (await session.execute(select(User.id))).scalar_one()
    await _old_snapshot(session, uid, 40)
    keep = await _old_snapshot(session, uid, 10)
    await jobs.prune()
    session.expire_all()
    assert {r for (r,) in (await session.execute(select(EditionSnapshot.edition_date))).all()} == {keep}


async def test_other_months_can_be_browsed(client, news, session):
    h = await register(client)
    uid = (await session.execute(select(User.id))).scalar_one()
    d = await _old_snapshot(session, uid, 45)
    month = (await client.get("/api/archive", headers=h, params={"month": d.strftime("%Y-%m")})).json()
    assert [x["date"] for x in month["days"]] == [d.isoformat()] and month["month"] == d.strftime("%Y-%m")


# ------------------------------------------------------------------ access control & validation

async def test_archive_requires_login(client):
    assert (await client.get("/api/archive")).status_code == 401
    assert (await client.get(f"/api/archive/{today()}")).status_code == 401


async def test_archives_are_private_to_each_reader(client, news):
    a, b = await register(client, "a@example.com"), await register(client, "b@example.com")
    await onboard(client, a)
    await open_edition(client, a)
    assert (await client.get("/api/archive", headers=b)).json()["days"] == []
    assert (await archive_day(client, b)).status_code == 404
    assert (await archive_day(client, a)).status_code == 200


async def test_empty_and_invalid_days_get_clear_responses(client, news):
    h = await register(client)
    missing = await archive_day(client, h, day="2020-01-01")
    assert missing.status_code == 404 and missing.json()["detail"] == "No edition was saved for that day."
    assert (await archive_day(client, h, day="not-a-date")).status_code == 422
    assert (await client.get("/api/archive", headers=h, params={"month": "2026-13"})).status_code == 422
    assert (await client.get("/api/archive", headers=h, params={"month": "garbage"})).status_code == 422
    empty = (await client.get("/api/archive", headers=h)).json()
    assert empty["days"] == []  # a calm empty month, not an error


# ------------------------------------------------------------------ "as of" (demo past papers)

async def test_a_past_paper_contains_only_news_that_existed_then(client, news, session):
    h = await register(client)
    await onboard(client, h)
    user = (await session.execute(select(User))).scalar_one()
    as_of = datetime.now(timezone.utc) - timedelta(hours=60)
    out = await edition_service.generate_as_of(session, user, 10, as_of)
    await session.commit()
    assert out is not None and out.story_count > 0 and out.generated_at == as_of
    stories = [s for sec in out.sections for s in sec.stories]
    from app.models.base import as_utc

    assert all(as_utc(s.article.published_at) <= as_of for s in stories)  # a paper never contains tomorrow's news
    assert await edition_service.generate_as_of(session, user, 10, as_of) is None  # idempotent for that day
    assert out.edition_date == (as_of).astimezone(timezone.utc).date()


def test_snapshot_helpers_label_first_copy_as_printed():
    from app.models.archive import EditionSnapshot as S
    from app.services.snapshot_service import _default_budget, _kinds

    rows = [S(id=i, user_id=i, edition_date=date(2026, 10, 1), reading_budget=b, version=v, content={}, created_at=datetime(2026, 10, 1, h, tzinfo=timezone.utc))
            for i, (b, v, h) in enumerate([(10, 1, 8), (10, 2, 14), (5, 1, 9)], start=1)]
    kinds = _kinds(rows)
    assert [kinds[r.id] for r in rows] == ["printed", "reprint", "printed"]
    assert _default_budget([2, 5, 20], 10) == 5 and _default_budget([5, 20], 10) == 5 and _default_budget([20], 10) == 20 and _default_budget([10], 2) == 10
    assert _default_budget([2, 4], 3) == 4  # a tie goes to the longer paper
