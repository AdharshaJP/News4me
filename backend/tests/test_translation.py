import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update

from app.ai.grounding import normalize_digits, numbers_equal, numbers_grounded, script_ratio, sentences
from app.models.activity import EditionStory
from app.models.archive import EditionSnapshot
from app.models.translation import TranslationCache
from app.models.user import User
from app.news.sample_data import sample_articles
from app.news.sample_translations import TRANSLATIONS, translate_sample
from app.services import edition_service, translation_service
from app.services.translation_service import is_valid_translation
from app.workers import jobs
from tests.conftest import find_article, onboard, register

TAMIL_DIGITS = "௦௧௨௩௪௫௬௭௮௯"
DEVANAGARI_DIGITS = "०१२३४५६७८९"


# ------------------------------------------------------------------ pure validation

def test_digits_of_every_script_normalise_to_ascii():
    assert normalize_digits("௪௦ மில்லியன்") == "40 மில்லியன்"
    assert normalize_digits("४० मिलियन") == "40 मिलियन"
    assert normalize_digits(TAMIL_DIGITS) == "0123456789" == normalize_digits(DEVANAGARI_DIGITS)
    assert normalize_digits("abc 12") == "abc 12"


def test_number_equality_is_strict_but_script_agnostic():
    assert numbers_equal("raised $40 million", "४० मिलियन जुटाए")
    assert numbers_equal("raised $40 million", "௪௦ மில்லியன் திரட்டியது")
    assert numbers_equal("4,000 jobs", "4000 नौकरियाँ") and numbers_equal("3.1 percent", "३.१ प्रतिशत")
    assert not numbers_equal("raised $40 million", "$50 मिलियन")  # changed
    assert not numbers_equal("raised $40 million", "मिलियन जुटाए")  # dropped
    assert not numbers_equal("raised $40 million", "$40 मिलियन और 7 निवेशक")  # invented
    assert not numbers_equal("20 and 20", "20")  # repeats count
    assert numbers_equal("no numbers here", "कोई संख्या नहीं")


def test_grounding_check_now_understands_numerals_of_other_scripts():
    assert numbers_grounded("४० मिलियन", "raised 40 million")
    assert not numbers_grounded("५० मिलियन", "raised 40 million")


def test_script_ratio():
    assert script_ratio("இது தமிழ் உரை", "ta") > 0.95 and script_ratio("यह हिंदी पाठ है", "hi") > 0.95
    assert script_ratio("This is English", "ta") == 0.0 and script_ratio("", "hi") == 0.0
    assert script_ratio("Atlas-2 के लिए नया मॉडल", "hi") > 0.6  # names left in Latin are tolerated
    assert script_ratio("இது தமிழ்", "hi") == 0.0  # right language, wrong script family


@pytest.mark.parametrize("src,tr,lang,ok", [
    ("The company raised $40 million.", "कंपनी ने $40 मिलियन जुटाए।", "hi", True),
    ("The company raised $40 million.", "कंपनी ने ४० मिलियन जुटाए।", "hi", True),
    ("The company raised $40 million.", "The company raised $40 million.", "hi", False),  # reply left in English
    ("The company raised $40 million.", "कंपनी ने $50 मिलियन जुटाए।", "hi", False),  # number changed
    ("The company raised $40 million.", "कंपनी ने पैसे जुटाए।", "hi", False),  # number dropped
    ("The company raised $40 million.", "கம்பெனி $40 மில்லியன் திரட்டியது.", "hi", False),  # wrong script for the language
    ("The company raised $40 million.", "", "hi", False),
    ("The company raised $40 million.", "क", "hi", False),  # absurdly short
    ("The company raised $40 million.", "कंपनी ने " + "बहुत " * 200, "hi", False),  # absurdly long
])
def test_translation_validation_matrix(src, tr, lang, ok):
    assert is_valid_translation(src, tr, lang) is ok


def test_sample_table_covers_every_sample_title_and_sentence_in_both_languages():
    needed = {t for a in sample_articles() for t in [a.title, *sentences(a.description or "")]}
    assert needed <= set(TRANSLATIONS), sorted(needed - set(TRANSLATIONS))[:3]
    assert all({"hi", "ta"} <= set(v) for v in TRANSLATIONS.values())


def test_every_sample_translation_passes_the_same_guards_as_a_real_one():
    for en, langs in TRANSLATIONS.items():
        for lang, tr in langs.items():
            assert numbers_equal(en, tr), (lang, en)
            assert script_ratio(tr, lang) >= 0.5, (lang, en)


def test_sample_translation_is_all_or_nothing():
    first = "Registration is now open in the United States."
    assert translate_sample(first, "hi") == TRANSLATIONS[first]["hi"]
    two = "Capsule tests are still ahead."
    assert translate_sample(f"{first} {two}", "ta") == f"{TRANSLATIONS[first]['ta']} {TRANSLATIONS[two]['ta']}"
    assert translate_sample(f"{first} An unknown extra sentence.", "hi") is None  # never half-translated
    assert translate_sample("", "hi") is None


# ------------------------------------------------------------------ language setting

async def set_language(client, h, lang):
    return await client.put("/api/users/me/language", headers=h, json={"language": lang})


async def edition(client, h, **params):
    r = await client.get("/api/editions/today", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def stories(ed):
    return [s for sec in ed["sections"] for s in sec["stories"]]


async def test_language_defaults_to_english_saves_and_validates(client):
    h = await register(client)
    assert (await client.get("/api/users/me", headers=h)).json()["language"] == "en"
    r = await set_language(client, h, "ta")
    assert r.status_code == 200 and r.json()["language"] == "ta"
    assert (await client.get("/api/users/me", headers=h)).json()["language"] == "ta"
    for bad in ("fr", "", "english", "TA"):
        assert (await set_language(client, h, bad)).status_code == 422
    other = await register(client, "o@example.com")
    assert (await client.get("/api/users/me", headers=other)).json()["language"] == "en"  # per-user
    assert (await client.put("/api/users/me/language", json={"language": "hi"})).status_code == 401


# ------------------------------------------------------------------ demo mode (sample translations)

async def test_english_readers_see_no_translation_at_all(client, news):
    h = await register(client)
    await onboard(client, h)
    ed = await edition(client, h)
    assert ed["language"] == "en" and ed["translation_status"] == "off"
    for st in stories(ed):
        assert st["summary_language"] == "en" and st["translated_by"] is None and st["translation_failed"] is False
        assert st["summary_source"] == "publisher"  # no model configured: the publisher's own words, labelled


@pytest.mark.parametrize("lang", ["ta", "hi"])
async def test_demo_edition_is_shown_in_the_chosen_language(client, news, lang):
    h = await register(client)
    await onboard(client, h)
    english = await edition(client, h)
    await set_language(client, h, lang)
    ed = await edition(client, h)
    assert ed["language"] == lang and ed["translation_status"] == "ok"
    assert ed["id"] == english["id"] and ed["version"] == english["version"]  # switching language never rebuilds the edition
    by_id = {s["article"]["id"]: s for s in stories(english)}
    for st in stories(ed):
        assert st["summary_language"] == lang and st["translated_by"] == "sample"  # honestly labelled as demo text
        assert script_ratio(st["summary"], lang) >= 0.5 and st["translation_failed"] is False
        assert st["summary"] != by_id[st["article"]["id"]]["summary"]
        eng_title = by_id[st["article"]["id"]]["article"]["title"]
        assert st["article"]["title"] != eng_title and st["article"]["title_language"] == lang  # headlines are translated too
        assert script_ratio(st["article"]["title"], lang) >= 0.5
        assert st["article"]["original_title"] == eng_title  # the publisher's wording is always kept alongside
        assert st["article"]["url"].startswith("http") and st["summary_source"] == "publisher"


async def test_what_changed_card_is_translated_as_a_whole(client, news, session):
    h = await register(client)
    await onboard(client, h, ("AI", "Technology"))
    old = await find_article(session, "unveils Atlas-2")
    await client.post("/api/interactions", headers=h, json={"article_id": str(old.id), "interaction_type": "READ"})
    await set_language(client, h, "hi")
    ed = await edition(client, h)
    wc = next(s["what_changed"] for sec in ed["sections"] if sec["section"] == "WHAT_CHANGED" for s in sec["stories"])
    assert wc["language"] == "hi"
    for f in ("yesterday", "today", "new"):
        assert script_ratio(wc[f], "hi") >= 0.5
    assert wc["previous_title"] == old.title  # reference to the publisher's headline stays original


async def test_article_page_summary_is_translated_and_labelled(client, news, session):
    h = await register(client)
    art = await find_article(session, "unveils Atlas-2")
    english = (await client.get(f"/api/news/{art.id}", headers=h)).json()
    assert english["summary_language"] == "en" and english["summary_translated_by"] is None
    await set_language(client, h, "ta")
    d = (await client.get(f"/api/news/{art.id}", headers=h)).json()
    assert d["summary_language"] == "ta" and d["summary_translated_by"] == "sample" and script_ratio(d["ai_summary"], "ta") >= 0.5
    assert d["title"] != art.title and d["original_title"] == art.title and d["title_language"] == "ta"
    assert script_ratio(d["title"], "ta") >= 0.5 and d["url"] == english["url"]


async def test_archive_stays_english_in_storage_but_reads_in_your_language(client, news, session):
    h = await register(client)
    await onboard(client, h)
    english = await edition(client, h)  # opened in English: this is what gets frozen
    await set_language(client, h, "hi")
    day = (await client.get(f"/api/archive/{english['edition_date']}", headers=h)).json()
    assert day["edition"]["language"] == "hi" and day["edition"]["translation_status"] == "ok"
    assert script_ratio(stories(day["edition"])[0]["summary"], "hi") >= 0.5
    snap = (await session.execute(select(EditionSnapshot))).scalar_one()
    assert snap.content["language"] == "en"  # the frozen copy is the English original
    assert all(script_ratio(s["summary"], "hi") < 0.1 for sec in snap.content["sections"] for s in sec["stories"])


async def test_opening_in_another_language_still_archives_the_english_original(client, news, session):
    h = await register(client)
    await onboard(client, h)
    await set_language(client, h, "ta")
    await edition(client, h)
    snap = (await session.execute(select(EditionSnapshot))).scalar_one()
    assert snap.content["language"] == "en" and snap.content["translation_status"] == "off"


async def test_reprint_in_another_language_works(client, news):
    h = await register(client)
    await onboard(client, h)
    await set_language(client, h, "hi")
    await edition(client, h)
    r = await client.post("/api/editions/generate", headers=h, json={"force": True})
    assert r.status_code == 200 and r.json()["language"] == "hi" and r.json()["translation_status"] == "ok"


async def test_unknown_story_text_falls_back_to_english_with_a_clear_flag(client, news, session):
    h = await register(client)
    await onboard(client, h)
    await edition(client, h)  # builds the edition
    await session.execute(update(EditionStory).values(summary="A sentence that has no sample translation."))
    await session.commit()
    await set_language(client, h, "ta")
    ed = await edition(client, h)
    assert ed["translation_status"] == "unavailable"
    for st in stories(ed):
        assert st["summary_language"] == "en" and st["translation_failed"] is True and st["summary"]  # never blank


# ------------------------------------------------------------------ real model path

class FakeTranslator:
    """A model that 'translates' by writing target-script filler of similar length that keeps the numbers."""

    is_mock = False
    name = "fake-translator"

    def __init__(self, mode="good"):
        self.mode, self.calls = mode, 0

    async def generate_json(self, system, user, *, max_tokens=2500):
        from app.ai.base import AIProviderError

        self.calls += 1
        if self.mode == "down":
            raise AIProviderError("down")
        lang = "ta" if "into Tamil" in system else "hi"
        filler = ("தமிழ் " if lang == "ta" else "हिंदी ")
        items = []
        for m in re.finditer(r"\[id: (\w+)\] (.+)", user):
            iid, src = m.group(1), m.group(2)
            nums = " ".join(re.findall(r"\d[\d,]*(?:\.\d+)?", src))
            text = (filler * (len(src) // len(filler) + 1))[: max(len(src), 12)] + " " + nums
            if self.mode == "wrong_number":
                text = text.replace("0", "9")
            elif self.mode == "invented":
                text += " 999"
            elif self.mode == "english":
                text = src
            elif self.mode == "devanagari_digits" and lang == "hi":
                text = text.translate(str.maketrans("0123456789", DEVANAGARI_DIGITS))
            items.append({"id": iid, "text": text})
        if self.mode == "hallucinated_id":
            items = [{"id": "nope", "text": "कुछ भी"}]
        return {"items": items}


def use_translator(monkeypatch, llm):
    monkeypatch.setattr("app.services.translation_service.get_llm", lambda: llm)


async def count_cache(session):
    return (await session.execute(select(func.count()).select_from(TranslationCache))).scalar_one()


async def setup_reader(client, email="r@example.com", lang="hi"):
    h = await register(client, email)
    await onboard(client, h)
    await set_language(client, h, lang)
    return h


async def test_model_translation_is_validated_cached_and_labelled_ai(client, news, session, monkeypatch):
    llm = FakeTranslator()
    use_translator(monkeypatch, llm)
    h = await setup_reader(client)
    ed = await edition(client, h)
    assert ed["translation_status"] == "ok"
    assert all(s["translated_by"] == "ai" and s["summary_language"] == "hi" for s in stories(ed))
    assert llm.calls >= 1 and await count_cache(session) > 0
    before = llm.calls
    again = await edition(client, h)  # second read: everything comes from the cache
    assert llm.calls == before and [s["summary"] for s in stories(again)] == [s["summary"] for s in stories(ed)]


async def test_cache_is_shared_between_readers_and_keyed_by_language(client, news, monkeypatch):
    llm = FakeTranslator()
    use_translator(monkeypatch, llm)
    a, b = await setup_reader(client, "a@example.com", "hi"), await setup_reader(client, "b@example.com", "hi")
    await edition(client, a)
    calls = llm.calls
    await edition(client, b)  # identical English sentences: no new model calls for a second Hindi reader
    assert llm.calls == calls
    c = await setup_reader(client, "c@example.com", "ta")  # a different language is a different cache entry
    await edition(client, c)
    assert llm.calls > calls


@pytest.mark.parametrize("mode", ["wrong_number", "invented", "english", "hallucinated_id"])
async def test_bad_model_output_is_rejected_and_never_cached(client, news, session, monkeypatch, mode):
    use_translator(monkeypatch, FakeTranslator(mode))
    h = await setup_reader(client)
    ed = await edition(client, h)
    assert ed["translation_status"] in ("unavailable", "partial")
    for st in stories(ed):
        if st["summary_language"] == "en":  # rejected cards stay in the publisher's English
            assert st["translation_failed"] is True and st["translated_by"] is None and st["summary"]
        else:
            assert "999" not in st["summary"]
    assert ed["story_count"] == 12 and all(s["article"]["url"] for s in stories(ed))
    if mode != "wrong_number":
        assert await count_cache(session) == 0
    assert "999" not in " ".join(s["summary"] for s in stories(ed))


async def test_model_may_write_numerals_in_the_target_script(client, news, monkeypatch):
    use_translator(monkeypatch, FakeTranslator("devanagari_digits"))
    h = await setup_reader(client, lang="hi")
    ed = await edition(client, h)
    assert ed["translation_status"] == "ok"  # ४० for 40 is the same number, so it is accepted


async def test_model_outage_shows_english_with_a_notice_flag_not_an_error(client, news, monkeypatch):
    use_translator(monkeypatch, FakeTranslator("down"))
    h = await setup_reader(client)
    r = await client.get("/api/editions/today", headers=h)
    assert r.status_code == 200
    ed = r.json()
    assert ed["translation_status"] == "unavailable" and ed["language"] == "hi"
    assert ed["story_count"] == 12 and all(s["translation_failed"] and s["summary"] for s in stories(ed))
    art = stories(ed)[0]["article"]["id"]
    d = (await client.get(f"/api/news/{art}", headers=h)).json()
    assert d["summary_translation_failed"] is True and d["ai_summary"]


async def test_failures_are_not_retried_in_a_loop_but_do_recover(client, news, monkeypatch):
    llm = FakeTranslator("down")
    use_translator(monkeypatch, llm)
    h = await setup_reader(client)
    await edition(client, h)
    calls = llm.calls
    await edition(client, h)
    assert llm.calls == calls  # inside the retry window we don't hammer a failing model
    llm.mode = "good"
    translation_service.reset_failures()  # as if the retry window had passed
    ed = await edition(client, h)
    assert ed["translation_status"] == "ok" and llm.calls > calls


async def test_worker_pre_translates_for_tamil_and_hindi_readers(client, news, session, monkeypatch):
    llm = FakeTranslator()
    use_translator(monkeypatch, llm)
    h = await setup_reader(client, lang="ta")
    await session.execute(update(User).values(last_login_at=datetime.now(timezone.utc)))
    await session.commit()
    assert await jobs.prepare_daily_editions() == 1
    warmed = llm.calls
    assert warmed >= 1 and await count_cache(session) > 0
    ed = await edition(client, h)  # opening costs no further model calls
    assert llm.calls == warmed and ed["translation_status"] == "ok"


async def test_worker_does_not_translate_for_english_readers(client, news, session, monkeypatch):
    llm = FakeTranslator()
    use_translator(monkeypatch, llm)
    h = await register(client)
    await onboard(client, h)
    await session.execute(update(User).values(last_login_at=datetime.now(timezone.utc)))
    await session.commit()
    await jobs.prepare_daily_editions()
    assert llm.calls == 0 and await count_cache(session) == 0


async def test_old_cached_translations_are_pruned_with_the_archive_retention(client, news, session):
    old = datetime.now(timezone.utc) - timedelta(days=120)
    session.add_all([
        TranslationCache(source_hash="a" * 64, language="hi", text="पुराना", model="m", created_at=old),
        TranslationCache(source_hash="b" * 64, language="hi", text="नया", model="m"),
    ])
    await session.commit()
    await jobs.prune()
    session.expire_all()
    assert [r for (r,) in (await session.execute(select(TranslationCache.text))).all()] == ["नया"]


# ------------------------------------------------------------------ where each summary came from

class FakeEditionLLM:
    is_mock = False
    name = "fake"

    async def generate_json(self, system, user, *, max_tokens=2500):
        if '"explanations"' in system or "has_meaningful_change" in system:
            from app.ai.base import AIProviderError

            raise AIProviderError("not needed here")
        ids = re.findall(r"\[id: ([0-9a-f-]{36})\]", user)
        return {"stories": [{"article_id": i, "summary": "An AI-written summary of the story.", "why_it_matters": "It matters."} for i in ids]}


async def test_summary_source_distinguishes_ai_from_publisher_text(client, news, monkeypatch):
    monkeypatch.setattr("app.services.edition_copy.get_llm", lambda: FakeEditionLLM())
    h = await register(client)
    await onboard(client, h)
    ed = await edition(client, h)
    assert {s["summary_source"] for s in stories(ed)} == {"ai"}


async def test_older_editions_without_a_recorded_source_make_no_claim(client, news, session):
    h = await register(client)
    await onboard(client, h)
    await edition(client, h)
    await session.execute(update(EditionStory).values(summary_source=None))
    await session.commit()
    ed = await edition(client, h)
    assert {s["summary_source"] for s in stories(ed)} == {None}  # unknown, so the UI states nothing


async def test_fallback_edition_can_still_be_translated(client, news, monkeypatch):
    async def boom(*a, **k):
        raise RuntimeError("retrieval exploded")

    monkeypatch.setattr(edition_service, "plan_edition", boom)
    h = await register(client)
    await set_language(client, h, "hi")
    ed = await edition(client, h)
    assert ed["is_fallback"] and ed["story_count"] > 0 and ed["notice"]
    assert all(s["summary_language"] == "hi" for s in stories(ed))


# ------------------------------------------------------------------ one-off language override (audio "read in English instead")

async def test_language_query_overrides_the_saved_language_for_one_response(client, news):
    h = await register(client)
    await onboard(client, h)
    await set_language(client, h, "ta")
    tamil = await edition(client, h)
    english = await edition(client, h, language="en")
    assert tamil["language"] == "ta" and english["language"] == "en" and english["translation_status"] == "off"
    assert all(s["summary_language"] == "en" and s["translated_by"] is None for s in stories(english))
    assert english["id"] == tamil["id"]  # same edition, shown differently
    hindi = await edition(client, h, language="hi")
    assert hindi["language"] == "hi" and all(script_ratio(s["summary"], "hi") >= 0.5 for s in stories(hindi))
    assert (await client.get("/api/users/me", headers=h)).json()["language"] == "ta"  # the saved setting is untouched
    assert (await client.get("/api/editions/today", headers=h, params={"language": "fr"})).status_code == 422


async def test_language_override_works_on_archived_papers_too(client, news):
    h = await register(client)
    await onboard(client, h)
    await set_language(client, h, "hi")
    ed = await edition(client, h)
    day = (await client.get(f"/api/archive/{ed['edition_date']}", headers=h, params={"language": "en"})).json()
    assert day["edition"]["language"] == "en" and all(s["summary_language"] == "en" for s in stories(day["edition"]))
    assert (await client.get(f"/api/archive/{ed['edition_date']}", headers=h)).json()["edition"]["language"] == "hi"


async def test_headlines_in_lists_follow_the_language_and_english_stays_untouched(client, news, session):
    h = await register(client)
    english = (await client.get("/api/news?page_size=5", headers=h)).json()["items"]
    assert all(a["title_language"] == "en" and a["original_title"] is None for a in english)
    await set_language(client, h, "hi")
    items = (await client.get("/api/news?page_size=5", headers=h)).json()["items"]
    changed = [a for a in items if a["title_language"] == "hi"]
    assert changed and all(a["original_title"] and script_ratio(a["title"], "hi") >= 0.5 for a in changed)
    found = (await client.get("/api/news/search?q=Atlas-2", headers=h)).json()["items"]
    assert found and all(a["title"] and a["url"].startswith("http") for a in found)


async def test_a_headline_that_fails_the_checks_stays_as_the_publisher_wrote_it(client, news, session):
    from app.services.translation_service import is_valid_translation

    assert not is_valid_translation("Shares fall 12 percent", "பங்குகள் 15 சதவீதம் சரிவு", "ta")  # changed number
    assert not is_valid_translation("Shares fall 12 percent", "Shares fall 12 percent today", "ta")  # not in the target script
    assert is_valid_translation("Shares fall 12 percent", "பங்குகள் 12 சதவீதம் சரிவு", "ta")
