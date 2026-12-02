import pytest
from sqlalchemy import func, select

from app.models.activity import DailyEdition
from tests.conftest import find_article, onboard, register


def sections(ed):
    return {s["section"]: s["stories"] for s in ed["sections"]}


def all_stories(ed):
    return [st for s in ed["sections"] for st in s["stories"]]


async def get_edition(client, h, **params):
    r = await client.get("/api/editions/today", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def test_edition_is_finite_and_structured(client, news):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology", "Startups", "India"))
    ed = await get_edition(client, h)
    secs = sections(ed)
    assert ed["is_fallback"] is False and ed["reading_budget"] == 10
    assert ed["story_count"] == 12 == len(all_stories(ed))  # the "12 stories selected for you" edition
    assert len(secs["MAIN_STORY"]) == 1
    assert secs["YOUR_INTERESTS"] and secs["BEYOND_YOUR_BUBBLE"]
    assert [s["section"] for s in ed["sections"]][0] == "MAIN_STORY" and [s["section"] for s in ed["sections"]][-1] == "BEYOND_YOUR_BUBBLE"
    ids = [st["article"]["id"] for st in all_stories(ed)]
    assert len(ids) == len(set(ids))  # no story twice
    assert [st["position"] for st in all_stories(ed)] == list(range(12))


async def test_every_story_links_to_original_and_explains_itself(client, news):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"))
    for st in all_stories(await get_edition(client, h)):
        assert st["article"]["url"].startswith("http") and st["article"]["source_name"]
        assert st["summary"] and st["reasons"] and st["why_recommended"]


async def test_main_story_reflects_interests_and_interests_section_matches(client, news):
    h = await register(client)
    await onboard(client, h, ("Sports",))
    ed = await get_edition(client, h)
    interest_titles = " ".join(s["article"]["title"].lower() for s in sections(ed)["YOUR_INTERESTS"])
    assert any(w in interest_titles for w in ("cricket", "tennis", "striker", "transfer", "final"))
    reasons = " ".join(r for s in sections(ed)["YOUR_INTERESTS"] for r in s["reasons"])
    assert "You follow Sports" in reasons


async def test_beyond_bubble_is_outside_interests_with_honest_explanation(client, news):
    h = await register(client)
    await onboard(client, h, ("Sports",))
    bubble = sections(await get_edition(client, h))["BEYOND_YOUR_BUBBLE"]
    assert bubble
    for st in bubble:
        assert "don't usually read this topic" in st["reasons"][0]
        assert st["story_type"] == "outside"


@pytest.mark.parametrize("budget,total", [(2, 6), (5, 9), (10, 12), (20, 21)])
async def test_reading_time_modes_change_size(client, news, budget, total):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology", "Business"))
    ed = await get_edition(client, h, budget=budget)
    assert ed["reading_budget"] == budget and ed["story_count"] == total


async def test_summary_length_scales_with_budget(client, news):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"))
    short = await get_edition(client, h, budget=2)
    assert all(st["section"] != "QUICK_READS" for st in all_stories(short))
    assert all(st["summary"].count(". ") < 1 for st in all_stories(short))  # one sentence
    long = await get_edition(client, h, budget=20)
    assert "QUICK_READS" in sections(long)


async def test_invalid_budget_rejected(client, news):
    h = await register(client)
    assert (await client.get("/api/editions/today", headers=h, params={"budget": 7})).status_code == 422


async def test_edition_generated_once_per_day_then_cached(client, news, session):
    h = await register(client)
    await onboard(client, h)
    first = await get_edition(client, h)
    second = await get_edition(client, h)
    assert first["id"] == second["id"] and first["generated_at"] == second["generated_at"]
    assert (await session.execute(select(func.count()).select_from(DailyEdition))).scalar_one() == 1


async def test_force_regenerate_bumps_version(client, news, session):
    h = await register(client)
    await onboard(client, h)
    first = await get_edition(client, h)
    r = await client.post("/api/editions/generate", headers=h, json={"force": True})
    assert r.status_code == 200 and r.json()["version"] == first["version"] + 1
    assert (await session.execute(select(func.count()).select_from(DailyEdition))).scalar_one() == 1
    same = await client.post("/api/editions/generate", headers=h, json={})
    assert same.json()["id"] == r.json()["id"]  # without force: no regeneration


async def test_editions_are_per_user(client, news):
    a, b = await register(client, "a@example.com"), await register(client, "b@example.com")
    await onboard(client, a, ("Sports",))
    await onboard(client, b, ("Finance",))
    ea, eb = await get_edition(client, a), await get_edition(client, b)
    assert ea["id"] != eb["id"]
    assert sections(ea)["MAIN_STORY"][0]["reasons"] != [] and [s["article"]["id"] for s in all_stories(ea)] != [s["article"]["id"] for s in all_stories(eb)]


async def test_what_changed_after_reading_an_earlier_story(client, news, session):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"))
    old = await find_article(session, "unveils Atlas-2")
    await client.post("/api/interactions", headers=h, json={"article_id": str(old.id), "interaction_type": "READ", "reading_duration": 120})
    ed = await get_edition(client, h)
    changed = sections(ed).get("WHAT_CHANGED")
    assert changed, "a follow-up to a story the user read should surface as an update"
    wc = changed[0]["what_changed"]
    assert "Atlas-2" in changed[0]["article"]["title"] or "Lumen" in changed[0]["article"]["title"]
    assert wc["previous_title"] == old.title and wc["yesterday"] and wc["today"] and wc["new"]
    assert wc["ai_generated"] is False
    assert "follows up on a story you read" in " ".join(changed[0]["reasons"])
    # the story the user already read does not reappear as new
    assert str(old.id) not in [s["article"]["id"] for s in all_stories(ed)]


async def test_no_what_changed_without_history(client, news):
    h = await register(client)
    await onboard(client, h)
    assert "WHAT_CHANGED" not in sections(await get_edition(client, h))


async def test_disliked_stories_never_return(client, news, session):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"))
    first = await get_edition(client, h)
    victim = sections(first)["MAIN_STORY"][0]["article"]["id"]
    await client.post("/api/interactions", headers=h, json={"article_id": victim, "interaction_type": "DISLIKE"})
    again = (await client.post("/api/editions/generate", headers=h, json={"force": True})).json()
    assert victim not in [s["article"]["id"] for s in all_stories(again)]


async def test_cold_start_user_still_gets_an_edition(client, news):
    h = await register(client)  # no onboarding at all
    ed = await get_edition(client, h)
    assert ed["story_count"] == 12 and not ed["is_fallback"]


async def test_no_news_yet_returns_friendly_empty_edition(client):
    h = await register(client)
    ed = await get_edition(client, h)
    assert ed["story_count"] == 0 and ed["notice"] and ed["is_fallback"]


async def test_planner_failure_falls_back_to_latest_stories(client, news, monkeypatch):
    from app.services import edition_service

    async def boom(*a, **k):
        raise RuntimeError("retrieval exploded")

    monkeypatch.setattr(edition_service, "plan_edition", boom)
    h = await register(client)
    ed = await get_edition(client, h)
    assert ed["is_fallback"] and "couldn't generate your personalized edition" in ed["notice"]
    assert ed["story_count"] > 0 and all(s["article"]["url"] for s in all_stories(ed))


async def test_fallback_edition_is_retried_later_not_frozen_for_the_day(client, news, monkeypatch, session):
    from datetime import datetime, timedelta, timezone

    from app.services import edition_service

    h = await register(client)
    real = edition_service.plan_edition
    monkeypatch.setattr(edition_service, "plan_edition", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    assert (await get_edition(client, h))["is_fallback"]
    monkeypatch.setattr(edition_service, "plan_edition", real)
    row = (await session.execute(select(DailyEdition))).scalar_one()
    row.generated_at = datetime.now(timezone.utc) - timedelta(minutes=10)
    await session.commit()
    assert (await get_edition(client, h))["is_fallback"] is False


class FakeLLM:
    """Returns well-formed JSON; optionally invents a number to prove grounding rejects it."""

    is_mock = False
    name = "fake"

    def __init__(self, invent=False):
        self.invent, self.calls = invent, 0

    async def generate_json(self, system, user, *, max_tokens=2500):
        import re

        self.calls += 1
        if '"explanations"' in system:
            ids = re.findall(r"id: ([0-9a-f-]{36})", user)
            return {"explanations": [{"article_id": i, "why_recommended": "Picked because it matches what you read."} for i in ids]}
        if "has_meaningful_change" in system:
            return {"has_meaningful_change": True, "yesterday": "Lumen Labs announced Atlas-2.", "today": "Registration opened.",
                    "new": "Pricing and registration details.", "still_unclear": "International availability."}
        ids = re.findall(r"\[id: ([0-9a-f-]{36})\]", user)
        extra = " It cost 999 billion dollars." if self.invent else ""
        return {"stories": [{"article_id": i, "summary": "LLM-written summary of the story." + extra, "why_it_matters": "It matters for readers."} for i in ids] + [
            {"article_id": "hallucinated-id", "summary": "Not a real article at all.", "why_it_matters": ""}]}


async def test_llm_copy_is_validated_and_used(client, news, monkeypatch, session):
    fake = FakeLLM()
    monkeypatch.setattr("app.services.edition_copy.get_llm", lambda: fake)
    h = await register(client)
    await onboard(client, h)
    old = await find_article(session, "unveils Atlas-2")
    await client.post("/api/interactions", headers=h, json={"article_id": str(old.id), "interaction_type": "READ"})
    ed = await get_edition(client, h)
    stories = all_stories(ed)
    assert all(s["summary"] == "LLM-written summary of the story." for s in stories if s["section"] != "WHAT_CHANGED" or True)
    assert all(s["why_it_matters"] == "It matters for readers." for s in stories)
    assert all(s["why_recommended"] == "Picked because it matches what you read." for s in stories)
    wc = sections(ed)["WHAT_CHANGED"][0]["what_changed"]
    assert wc["ai_generated"] and wc["still_unclear"] == "International availability."


async def test_ungrounded_llm_numbers_fall_back_to_publisher_text(client, news, monkeypatch):
    monkeypatch.setattr("app.services.edition_copy.get_llm", lambda: FakeLLM(invent=True))
    h = await register(client)
    await onboard(client, h)
    ed = await get_edition(client, h)
    for st in all_stories(ed):
        assert "999 billion" not in st["summary"]
        assert st["summary"]  # replaced by the publisher's own words, never blank


async def test_llm_outage_degrades_to_extractive_edition(client, news, monkeypatch):
    from app.ai.base import AIProviderError

    class Down(FakeLLM):
        async def generate_json(self, *a, **k):
            raise AIProviderError("down")

    monkeypatch.setattr("app.services.edition_copy.get_llm", lambda: Down())
    h = await register(client)
    await onboard(client, h)
    ed = await get_edition(client, h)
    assert not ed["is_fallback"] and ed["story_count"] == 12 and all(s["summary"] for s in all_stories(ed))


async def test_malformed_llm_json_is_rejected(client, news, monkeypatch):
    class Garbage(FakeLLM):
        async def generate_json(self, *a, **k):
            return {"stories": [{"article_id": "x"}], "junk": True}

    monkeypatch.setattr("app.services.edition_copy.get_llm", lambda: Garbage())
    h = await register(client)
    ed = await get_edition(client, h)
    assert ed["story_count"] == 12 and all(s["summary"] for s in all_stories(ed))
