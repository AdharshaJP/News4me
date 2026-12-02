# Phase 6: design notes (plan only, nothing built)

Nine ideas, each checked against News4me's principles (calm and finished; honest; plain words, never raw scores; AI may only use the article's own text; never a blank screen; one edition per day; every reader sees only their own data; works offline with fictional demo data). Estimates are focused engineer-days for one engineer who knows this codebase, including tests, docs and demo data, but **not** waiting on outside parties (API approvals, licences). Treat them as ranges, not promises.

## At a glance

| # | Idea | Effort | Outside dependency | Main risk | Suggested order |
|---|------|--------|--------------------|-----------|-----------------|
| 8 | Accessibility (dyslexia font, reduced motion, read-aloud for articles) | 4 to 10 days | none | low | 1 |
| 1 | Mute list (topics, then entities) | 5 to 7 days | none | false matches on entities | 2 |
| 3 | Corrections box and "Report a problem" | 3 to 5 days (+3 to 4 for a moderator screen) | none | needs someone to review reports | 3 |
| 2 | Follow people and companies, significance-only alerts | 5 to 8 days | none (email digest +2 to 3) | alert fatigue | 4 |
| 6 | Delivery: email, PDF, offline mode, sharing, WhatsApp | email 3 to 4, PDF 3 to 5, offline 4 to 6, sharing 4 to 6, WhatsApp 5 to 8 | WhatsApp Business approval | privacy of shared links | 5 (email, PDF, offline first) |
| 7 | Highlights and notes with export | 5 to 7 days | none | highlights only on summaries, not full text | 6 |
| 9 | Fact vs opinion labels; Explain this / Ask the paper | labels 3 to 4 (publisher signals); Ask the paper 8 to 12 | none, but needs a real LLM | answers that overreach; prompt injection | 7 (after an evaluation set exists) |
| 4 | End-of-paper extras (quiz, Today in history) | quiz 4 to 6, history 3 to 5 | a licensed or open "on this day" dataset | invented history; "gamification" creep | 8 |
| 5 | City news (Chennai) and India widgets | city news 5 to 7; widgets 2 to 4 each | live data providers and their licences | stale or wrong numbers; recurring cost | 9 |

Rough total if everything were built: 70 to 110 engineer-days. Nothing here depends on throwing away existing work; every idea is additive (new tables and endpoints, no changes to existing ones).

## Decisions only you can make (hard to reverse or outward-facing)

1. **Data sources and licences** for city news, cricket, Sensex/Nifty, fuel and gold prices, and "Today in history". Each is a recurring cost or a licence term, and a wrong number in a newspaper is a trust problem.
2. **WhatsApp**: it needs a WhatsApp Business account, approved message templates, per-reader opt-in, and per-message cost. It is outward-facing and policy-bound.
3. **Public share links**: anyone with a link can read a mini-paper. Decide whether links expire, can be revoked, and what they may contain.
4. **Mute semantics**: does "never show me X" hide a story that merely mentions X, or only stories mainly about X?
5. **Ask the paper scope**: it can only answer from the excerpts we store (up to 2,000 characters per article), not full articles. Are you comfortable with that limit, and with the cost of a real language model?
6. **Who reviews reports** (corrections and discussions): today moderation has an API but no screen.

---

## 1. Mute list ("never show me X")

**Goal.** A reader can mute topics and, later, people, companies or phrases, and be certain they never appear.

**How it fits today.** Topics already exist (14 fixed ones, with per-article confidence). Entities do not: `personalization/keyphrases.py` pulls capitalised phrases from titles, which is approximate, not real entity recognition. Stories reach a reader through the edition planner (`_build_scored`), search, threads and the weekly report, so a mute must be applied in each, not just the edition.

**Design.**
- Table `user_mutes(user_id, kind: topic|phrase, value, created_at)`, unique per reader and value. A shared `is_muted(article, mutes)` helper, used by the edition planner (filter candidates before ranking), search, thread updates, and the "browse all" list. Muted stories never appear and are not counted as "blind spots" in the report.
- Topics: exact and cheap. Phrases: case-insensitive whole-word match on title and description (so "Apple" does not mute "Pineapple"). Real entity recognition is a later upgrade.
- UI: a "Muted" section in Settings and a "Mute this topic" / "Mute 'X'" action on a story, with an undo, and plain feedback ("Hidden from your next edition").
- Honest behaviour: a story that is muted but unusually big is **not** shown (the reader's word wins), and the report can say how many stories were held back this week, without naming them.

**Principle checks.** Reader stays in control; no scoring shown; failure handling is trivial (a failed filter must fail closed, i.e. hide, not show). Archive snapshots are frozen, so past papers are unchanged.

**Risks.** Phrase matching misses synonyms and can over-match short names; say so in the UI. Muting every topic leaves an empty paper: show the existing "no stories" message with a pointer to Settings.

**Effort.** Topics only: 2 to 3 days. With phrase muting, search and thread integration, tests and demo data: 5 to 7 days.

## 2. Follow people and companies, with significance-only alerts

**Goal.** Follow "Satya Nadella" or "Lumen Labs" and be told only when something significant happens.

**How it fits today.** Story threads already follow a story and decide significance (`is_significant`: two or more outlets, or a high-priority source) and prioritise updates in "What Changed Today". Following an entity is the same idea keyed on a name instead of a seed article.

**Design.**
- Table `user_entity_follows(user_id, name, kind: person|company)`; match like phrase muting (whole word, title and description). A matching, significant, unread article gets the top "What Changed Today" slot with the reason "You follow Lumen Labs".
- "Alerts" must not become notifications. The calm default is **in the next edition only**. An optional email digest (at most one a day, only if something significant matched, with one-click unsubscribe) can come later through the existing mailer.
- Cap follows per reader (say 20) and cap alerts per edition (say 2) so nothing floods the paper.

**Principle checks.** No streaks, no push. Nothing is AI-written; alerts show the publisher's headline and link. Following adds a Save-weighted learning signal like thread follows, with the same cap and fade.

**Risks.** Name ambiguity (two people with the same name), and companies mentioned in passing. Mitigate with "also reported by N outlets" and a visible "not this one" control that adds a mute.

**Effort.** 5 to 8 days; plus 2 to 3 for the email digest (SMTP exists; opt-in, templates, scheduling, unsubscribe).

## 3. Corrections box and "Report a problem" on summaries

**Goal.** If a summary is wrong, a reader can say so, and the paper responds visibly.

**How it fits today.** Every edition story records its summary and where it came from (`summary_source`: publisher text or AI). Discussions already have reports, auto-hiding after several reports, and moderator API endpoints; this reuses the pattern for summaries.

**Design.**
- Table `summary_reports(user_id, article_id, edition_story_id, reason: wrong_fact|missing_context|bad_translation|other, note, created_at, resolved_at)`; one per reader per story. A "Report a problem with this summary" link under every summary (and on translated summaries, "report a bad translation").
- Resolution is the honest part: a reviewer can **replace an AI summary with the publisher's own text** for that article and add a visible correction note ("Corrected: an earlier summary misstated the figure"). Corrections are stored, shown on the story and in archived papers (as a note beside the frozen text; the frozen text itself is never edited).
- A "Corrections" page lists recent corrections, like a real newspaper.
- A pattern of reports against one article's summary (say 3) automatically falls back to publisher text until reviewed.

**Principle checks.** Fits fact safety directly. Needs a human: reports are only useful if someone reads them, so a simple moderator screen (3 to 4 extra days) is effectively part of this.

**Effort.** 3 to 5 days for reports, fallback and the Corrections page; +3 to 4 days for the review screen (which can also serve discussion reports).

## 4. End-of-paper extras: a quiz and "Today in history"

**Goal.** A small, optional finish to the paper, after "You've reached the end".

**Quiz.**
- 3 questions from today's own edition, each answerable from the printed summary text. No scores kept, no streaks, no leaderboard (those break the calm principle): you answer, you see the answer with the sentence it came from, and that is all.
- Generation: a model may only write questions whose answers are quoted from the edition text; the backend checks that the quoted answer span really exists in the source and that any number matches, otherwise the question is dropped. With no model (demo mode), questions are built extractively from the numbers and names in the sample articles.
- Cost: one small call per edition, generated with the edition, not per view.

**Today in history.**
- Must come from a real dataset, never from a model's memory (a model can invent a plausible but false date). Candidates: Wikimedia's "On this day" feed (attribution required) or a curated file we ship.
- Shown with its source and a link. Demo mode uses a small fictional file clearly marked as sample.

**Risks.** Quiz tone can drift towards a game; keep it plain and optional. History needs editorial care (sensitive dates).

**Effort.** Quiz 4 to 6 days; history 3 to 5 days (mostly data sourcing and attribution).

## 5. City-level news (Chennai) and India widgets

**Goal.** Local stories, plus cricket scores, Sensex/Nifty, and fuel and gold prices.

**Tension with the product.** Editions are generated once a day and archived as frozen snapshots. Live numbers do not fit that. They must be a **separate "as of" panel**, labelled with the time they were fetched, never stored inside the edition or the archive.

**City news.**
- A reader sets a city. Articles are tagged by matching place names from a small gazetteer (Chennai, T. Nagar, Tamil Nadu districts) in title and description, plus city-specific RSS sources. Tagged local stories get a "Near you" section (or weight) in the edition. Needs real local sources; in demo mode, fictional local stories.
- Effort 5 to 7 days.

**Widgets.**
- A `DataProvider` interface (like the AI providers), one implementation per widget: cricket, equity indices, fuel prices, gold. Each caches for a few minutes, stamps "as of", and degrades to "unavailable right now" instead of an old number shown as current.
- Reality check: real-time market and cricket data is almost always licensed or rate-limited, and fuel and gold prices differ by city and by source. This is the largest recurring-cost and trust risk in Phase 6.
- Effort 2 to 4 days per widget, plus the provider interface (1 to 2 days). Total about 12 to 18 days including city news.

## 6. Delivery: email, WhatsApp, PDF, offline mode, mini-paper sharing

**Email (3 to 4 days).** Opt-in, one email a day at the reader's chosen time, built from the same edition (headlines, our summaries, "Read original" links). Uses the existing mailer and needs SMTP configured; includes an unsubscribe link and a plain-text version. Language follows the reader's setting.

**PDF (3 to 5 days).** A print-style rendering of today's edition (or an archived one) in the reader's current theme, produced server-side from the same data, with page breaks that respect sections. Always includes original-source links and "Generated for [display name]'s paper" without exposing account details.

**Offline mode (4 to 6 days).** A service worker that caches today's edition and the stories' summaries so the paper opens without a connection, with a plain "Offline: showing the edition saved at 7:00" banner. Votes, saves and discussion writes queue and retry, or are disabled offline (decide which). Audio already uses the browser's speech, which works offline if voices are installed.

**Mini-paper sharing (4 to 6 days).** A reader picks a few stories and gets a link to a small page: headlines, summaries, and "Read original" links. Rules: never includes personal reasons, follows, notes or anything private; unguessable token, optional expiry, revocable; a "shared by [display name]" line only if the reader opts in. This is the item with the sharpest privacy edge, so it needs your decision on the link rules.

**WhatsApp (5 to 8 days of engineering, plus approval time).** WhatsApp Business Cloud API, pre-approved message templates, per-reader opt-in with an easy "stop", and a daily message with a few headlines and one link. It is outward-facing, cost-bearing and policy-bound, so it should wait until email proves the format.

## 7. Highlights and notes, with export

**Goal.** Mark passages and add private notes; export them.

**Key limit.** We store excerpts (up to 2,000 characters) and our own summaries, not full articles, and we do not host the publisher's text. So highlights can only anchor to **text we show**: the summary and the stored excerpt. Highlighting the full article on the publisher's site is out of scope (it would need a browser extension).

**Design.**
- Table `highlights(user_id, article_id, source: summary|excerpt, start, end, quote, note, created_at)`. Store the quoted text as well as offsets, so a highlight survives if the summary is later regenerated (it re-anchors by the quote, or shows "the text changed").
- UI: select text, choose Highlight or Add note; a "My notes" page grouped by story; search within notes.
- Export: Markdown and JSON, each note with the quote, your note, the story headline, publisher, date and original link.
- Strictly private: scoped to the reader like saved stories; never used for personalization unless you decide a highlight should count as a learning signal (suggest: no, keep it separate).

**Effort.** 5 to 7 days.

## 8. Accessibility

**Dyslexia-friendly font (about 1 day).** Add a "Reading font" option beside theme and text size (stored in the existing `appearance` setting with a default, so it is backward compatible): Atkinson Hyperlegible or OpenDyslexic loaded from the same font host, applied through the existing font variables. Add wider letter and line spacing options. Tamil and Devanagari already have their own fallbacks; confirm legibility with each.

**Reduced motion (0.5 to 1 day).** There is no handling today. The few animations (spinners, progress bars, hover transitions) should respect `prefers-reduced-motion` and offer a manual switch in Settings.

**Text-to-speech (2 to 3 days).** The audio edition already reads the edition through the browser's speech engine. Extend the same player to a single article (summary, then "Why it matters"), reusing the speech provider interface and the existing "no voice for your language" fallback.

**Recommended extra (3 to 5 days).** A proper accessibility pass: keyboard-only navigation for the discussion tree and the audio player, focus order and visible focus, screen-reader names for icon buttons, colour-contrast checks for all five themes (the High Contrast theme should be verified against WCAG AA), and an automated check in the test suite. Most of the groundwork exists (labels, roles, live regions), but it has never been audited.

**Effort.** 4 days for the three asked-for items; 7 to 10 with the audit.

## 9. Fact vs opinion labels; Explain this / Ask the paper

**Fact vs opinion labels (3 to 4 days for the safe version).**
- Do not ask a model to guess. Use **publisher signals first**: the feed category or URL path ("opinion", "editorial", "analysis", "live blog", "sponsored"), stored at ingestion, giving each article a type: *news report*, *analysis*, *opinion*, *live*, *sponsored*, or *unlabelled* (the default, and honest). Show the label on the story and the article page, and in the weekly report's "where it came from".
- Sentence-level "this sentence is a claim vs a stated opinion" is a research problem (8 to 12 days and an evaluation set) and easy to get wrong in a way that looks authoritative. Not recommended for a first version.

**Explain this / Ask the paper (8 to 12 days).**
- Reader selects a term, or types a question about a story or about today's edition.
- Retrieval uses what already exists: embeddings of stored articles. Context is only the stored excerpts of the retrieved stories.
- The model must answer **only from those excerpts**, quote the supporting sentences, and say "the stories in this edition don't say" when they do not. The backend then verifies every quoted span exists in the context (exact text), every number in the answer appears in the quotes, and every citation maps to a real story with a "Read original" link. Anything that fails validation is replaced with "I couldn't find that in the stories, here are the closest ones" and links, never a guess.
- Needs a real language model (the demo's offline mock cannot do this). A demo mode could show only retrieval ("closest passages") with no generated answer.
- Hard parts: prompt injection (article text is untrusted and can contain instructions: delimit it, never let it change the rules, and test with hostile fixtures), cost control (per-reader daily limits, answer caching), and the 2,000-character excerpt limit meaning many questions will honestly be unanswerable. Needs an evaluation set of question and expected-citation pairs before launch.

**Effort.** Labels 3 to 4 days; Ask the paper 8 to 12 days including the evaluation set and injection tests.

---

## Suggested sequence

1. **Accessibility**: cheap, valuable for everyone, no dependencies.
2. **Mute list** and **corrections**: they strengthen the "reader is in control" and "honest" promises; the report-review screen serves both corrections and discussions.
3. **Follow people and companies**: builds directly on threads.
4. **Email and PDF delivery, then offline mode**: all reuse the existing edition; defer WhatsApp until email shows demand.
5. **Highlights and notes**.
6. **Fact vs opinion labels**, then **Ask the paper** once a real model and an evaluation set are in place.
7. **Quiz and history, then city news and India widgets**, last, because they depend on your decisions about data sources, licences and recurring cost.

Nothing in Phase 6 has been started. Each phase above should get its own short plan and a go-ahead before code, as in Phases 1 to 5.
