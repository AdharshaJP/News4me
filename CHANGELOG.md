# Changelog

## Continuous real news

- Feeds are downloaded in parallel (`INGEST_FETCH_CONCURRENCY`, 10) and saved and committed one feed at a time, so new stories appear while a pass is still running, and a broken feed or a stopped worker keeps what was already saved.
- `start.ps1` starts the API, worker and web app on Windows with logs in `logs/`.
- Local settings: `USE_MOCK_NEWS=false` and `INGEST_INTERVAL_MINUTES=5` are now saved in `backend/.env`, not passed by hand.

## Launch safety

**Fixed**
- Docker images no longer copy `.env`, local databases or virtual environments (new `.dockerignore` files). Compose no longer publishes the database or Redis, and the API port is bound to this machine only.
- Rate limits could be bypassed by sending a made-up `X-Forwarded-For`. It is now ignored unless `TRUSTED_PROXY_HOPS` says how many of our own proxies to believe. Sign-in also has a per-email limit (10 a minute), and reset / verification emails 3 a minute per address.
- Outgoing mail now verifies the server's TLS certificate; port 465 is supported with `SMTP_SECURITY=ssl`.
- SQLite (tests, no-Docker mode) now enforces foreign keys, as PostgreSQL does.

**Added**
- With `APP_ENV=production` the API and worker refuse to start on: default or short secrets, insecure cookies, SQLite, a non-HTTPS front-end address, no email server, sample news, mock AI (unless `ALLOW_MOCK_AI=true`), rate limiting or verification switched off, or demo accounts in the database. The demo seed refuses to run.
- `python -m app.preflight`, `app.send_test_email`, `app.reembed` and `app.remove_demo` (both of the last two only preview unless given `--yes`).
- **Email verification** is required in production before posting, replying, voting, reacting, reporting, saving or following discussions, following people, or setting a public name or profile. Reading is never blocked. A banner offers to resend the link; a password reset also verifies the address. Existing unverified accounts will see the banner once this is on.
- **Delete my account** (Settings): confirmed by password, or by email for Google-only accounts. Personal data is removed, votes are recounted, the reader's words are erased and other people's replies stay.
- **Privacy** and **Terms** pages (`/privacy`, `/terms`), linked from the footer, sign-up and Settings. They are drafts in English, marked as such until `OPERATOR_NAME` and `CONTACT_EMAIL` are set, and **need legal review**. There is no record of which version a reader accepted.

**Still needed from the operator:** an AI provider key, an email service, a clean production database, and the legal review. **Not built:** data export, a moderator screen.

**Tests**: backend 404 to 439 (new `tests/test_production.py`), frontend 226 to 234 (new `src/test/launch.test.tsx`). Production build passes. Not tried: Docker images, a real mail server, real AI providers.

## Community, stage C: Discover (trending, top, most active, most discussed) and the Following feed

Last of three stages. It adds a separate **Discover** page (`/app/discover`); it never touches Today's Edition.

**Added**
- **Trending** is not "most upvotes". A discussion earns a score from how many *different* readers engaged: a reply counts most (a reader's replies stop counting after the third), then a reaction, then a save; net upvotes add only a small logarithmic bonus (a thousand votes are worth about one extra reader). The author's own activity is ignored, a discussion needs at least 2 different readers besides its author (`TREND_MIN_READERS`) before it can trend or rank at all, each open report halves its score, and hidden, deleted or removed discussions score zero. Trending then cools with a 12-hour half-life (`TREND_HALF_LIFE_HOURS`). The weights are named constants at the top of `app/services/trending_rules.py`.
- **Top** (today / this week / this month) uses the same engagement without cooling, for discussions started in that period. **Most active** (newest replies first) and **Most discussed** (most replies first) take the same period choice. All four can be filtered by topic (the story's category).
- **Following feed**: posts written by people you follow, and posts they replied to, with who took part. Sort by Latest, Most active or Most relevant. A person's notification bell does not hide them from the feed.
- Scores live on the post (`trend_score`, `top_score`), so listing is an indexed query and cursor paging never repeats or skips. They refresh right after a reply, reaction, save, vote, deletion, hiding or removal, and the worker refreshes every recent discussion every 10 minutes (`TREND_REFRESH_MINUTES`) so quiet ones cool down. Raw scores are never sent to the browser.
- API: `GET /api/discover/discussions?mode=&period=&category=`, `/api/discover/following?sort=`, `/api/discover/categories`. Migration `0010` (additive): two float columns and their indexes on `discussion_posts`. Tamil and Hindi text for everything new.

**Not done**: the optional "trending on topics you follow" notification (it would need a per-reader topic-follow setting and its own opt-in; nothing is sent today), push notifications, and country-specific discovery.

**Tests**: backend 385 to 404 (new `tests/test_discover.py`), frontend 219 to 226 (new `src/test/discover.test.tsx`). Migration `0010` applied to the Neon database.

## Community, stage B: reactions, mentions, saved discussions and followed discussions

Second of three stages. It extends the existing discussions (same posts, comments, votes, reports and notification centre); no table or API was duplicated.

**Added**
- **Reactions**: *Insightful*, *Helpful*, *Interesting*, once each per reader per post or reply, never on your own words or on removed ones. Only counts are shown: never who gave them, and nothing is totalled per person (no leaderboards, no karma). They do not change the "most relevant" order.
- **@mentions**: type `@name`. The server finds real readers (display names with spaces work, Tamil and Hindi names work, email addresses are ignored), links only those, allows up to 5 per post or reply, and never lets you mention yourself. A mentioned reader gets a notification that opens the exact reply. Editing a reply only notifies people named for the first time.
- **Replies to you** and **followed discussions** in the notification centre. One reply tells each person at most once, by the most direct reason: mention, then reply to you, then a discussion you follow. A person can send one reader at most 10 mention/reply pings an hour (`NOTIFY_DIRECT_PER_HOUR`); a busy followed discussion sends each follower at most 5 an hour (`NOTIFY_THREAD_PER_HOUR`). Nothing is sent for deleted, hidden or removed words, and a withdrawn reply's notice disappears.
- **Follow a discussion** at *All replies* or *Important replies* (replies to you, mentions of you, and replies from people you follow), or not at all. Up to 500 at a time (`MAX_FOLLOWED_DISCUSSIONS`).
- **Notification settings** gain three switches: Mentions, Replies to you, Discussions you follow.
- **Saved discussions**: Save a post or reply and find it under Saved > Discussions, newest saved first, with paging. Private to you; withdrawn or hidden words drop out.
- **Sorting posts** under a story also by *Most replied* and *Most active* (most recent reply). Both are kept as columns (`reply_count`, `last_activity_at`) that follow replies being added, deleted, hidden or removed, so paging stays correct. Stage C will reuse them.
- **Reading long threads**: replies from the third level down start folded with a count, "Show N replies" / "Hide replies", and a link to one reply (`?comment=`) opens its whole thread, brings it to the top of the first page, folds nothing on its path, scrolls to it and marks it. **Copy link** gives the address of exactly this post or reply (only signed-in readers can open it).
- Migration `0009` (additive): `discussion_reactions`, `discussion_bookmarks`, `discussion_follows`, `discussion_mentions`, and two columns on `discussion_posts` (backfilled from existing replies). Tamil and Hindi text for everything new.

**Decisions**: reactions are counts only; following a discussion is explicit (no automatic following when you comment), so nothing surprises you.

**Not in this stage**: sorting replies inside a post by "most replied"/"most active" (the three simple sorts remain), @mention autocomplete while typing, push notifications. Stage C: the Following activity feed, trending / top / most-active discussions and their ranking, and the discovery page.

**Tests**: backend 365 to 385 (new `tests/test_engagement.py`), frontend 199 to 219 (new `src/test/engagement.test.tsx`). Production build passes. Migration `0009` applied to the Neon database.

## Community, stage A: reader profiles, following and notifications

First of three stages (A: following and notifications, B: richer discussions, C: trending and discovery). Built on the existing discussions; nothing was rebuilt.

**Added**
- **Public reader profiles** for anyone who has chosen a display name: avatar, short bio (160 characters), join month, follower / following / discussion-post counts, recent public discussion activity, and "N of the people you follow also follow them". Never an email, account name or internal id. Readers without a display name have no profile and cannot follow or be followed.
- **Avatars are drawn by the app** from the display name, in one of six ink colours the reader can choose. No image uploads, so no image storage or photo moderation.
- **Follow and unfollow**, one follow per pair (unique key), nobody can follow themselves (check constraint and API rule), idempotent, safe under simultaneous requests. Follower and following lists are private to their owner, paged by cursor, filterable by name. Search readers by display name (emails are not searchable). Follow buttons sit in every discussion byline and on profiles.
- **A bell per person.** Each follow carries its own notification switch, changeable on the person's profile, in the People page and without unfollowing. Unfollowing removes it, and also clears that person's unread notifications.
- **Notifications**: a follower hears when someone they follow (bell on) starts a discussion or adds a top-level contribution. Never for nested replies, votes, edits, deleted, hidden or removed content, or your own activity. At most 3 notifications per person per reader per hour (setting `NOTIFY_BURST_PER_HOUR`). One notification per event (unique key). Category switch in Settings.
- **Notification centre** (`/app/notifications`): sentences in the reader's language, unread marker, mark one / mark all read, All / Unread filter, cursor paging, link straight to the discussion, and an unread count on the bell in the header (polled every minute).
- **People page** (`/app/following`): Following, Followers and Find readers tabs.
- **Rate limits**: 15 follow actions per minute per reader and a cap of 2,000 people followed (`FOLLOW_PER_MINUTE`, `MAX_FOLLOWING`).
- Migration `0008` (additive): `user_follows`, `notifications`, `notification_preferences`, `users.bio`, `users.avatar_color`. Notifications older than 60 days are pruned by the worker.
- Discussion authors now carry an avatar and whether you follow them. Tamil and Hindi text for all new labels.

**Decisions** (confirmed with you): three stages; generated avatars; in-app notifications now with web push later (it needs VAPID keys, a service worker and HTTPS); profiles only for readers who chose a display name.

**Not yet** (stages B and C): the Following activity feed, reactions, @mentions, bookmarks and following a single discussion, trending / top / most-active discussions and their ranking, the discovery page, and web push.

**Tests**: backend 338 to 365 (profiles, privacy, follow rules, lists and paging, search, mutual followers, rate limit and cap, races, per-person switches, notification rules, spam cap, deleted content, isolation); frontend 179 to 199.

## Regional sources and country filters

Readers can now choose a country and get news about it. **Global stays the default** (their usual top stories, from everywhere).

**Added**
- **50 more RSS feeds (63 in all)**, each fetched and parsed before it was added: India deep (The Hindu by state and city, Indian Express, Hindustan Times, Times of India, NDTV, Scroll), plus the US, UK, Canada, Australia, Singapore, Germany, France, Japan (Japan Today), South Africa and Nigeria. Each source now records where it is based and how local it is (`global`, `national`, `regional`, `mixed`).
- **Country filter**: pick a country in the masthead, on the search page or in Settings. It applies to the daily edition, the browse list and search (`?country=IN&region=kerala`, or `GLOBAL`). India also offers states and big cities (12 of them).
- **What counts as a country's news**: stories published by that country's **own local outlets** (feeds marked `national` or `regional`). A story that merely mentions a country does not count, and neither do world-wire outlets based there (`mixed`, e.g. Times of India top stories and NDTV top stories, which carry world news). A local outlet's version of an event is never folded under a world-wire copy, so it stays visible in its own country; outlets of the same country are still grouped.
- **The paper follows the choice.** Each edition remembers the place it was built for; switching country rebuilds today's paper the next time it is opened. Switching is never blocked, but each rebuilt paper is kept in the archive as a reprint, so it counts towards the daily allowance of the Reprint button. A thin country gets a shorter edition with a plain note, never padded with other places; a country with no stories gets a calm notice, not a blank page.
- Migration `0007` (additive): `news_sources.country/region/scope`, `article_countries`, `users.country/region`, `daily_editions.scope`. `python -m` backfill: `app.news.ingestion.backfill_places`.
- `GET /api/geo/countries`, `PUT /api/users/me/country`. Tamil and Hindi text for all new labels, country and state names.

**Fixed**: in demo mode, ingestion could crash with a `KeyError` when a content hash matched an article stored under another URL.

**Honest limits**
- A country's news is only as broad as its feeds: India has 40-plus, most others have one to four, so a smaller country's paper is shorter. Japan has a single outlet (Japan Times), which also carries some wire stories.
- News *about* a country by outlets elsewhere (for example the BBC reporting on India) is deliberately not included.
- No UAE or Canada national broadcaster feeds: the feeds we tried were blocked or timed out, so those are not offered yet.
- Sources are English only. Native Tamil and Hindi outlets need a decision on how to treat non-English originals.
- A country paper is that country's news only, so updates to threads you follow appear in it only when they come from that country's outlets (they return in Global).
- The 63 feeds are fetched one after another every 5 minutes; if that grows, fetching should run in parallel.

**Tests**: backend 319 to 338 (scope, outlet rules, duplicate handling, backfill, API, paper rebuild, notices, isolation); frontend 173 to 179.

## Whole-site language (Tamil and Hindi)

Choosing a language now changes the whole paper, not just summaries.

**Added**
- **Interface:** every label, button, heading, message, date and "x minutes ago" is shown in the reader's language (English, Tamil, Hindi). New `frontend/src/i18n/` (`t("English text")` lookup, `{placeholders}`, English fallback, so a missing translation shows English, never a blank).
- **Headlines:** translated through the same checked pipeline as summaries (same numbers, right script, sane length; failures stay as the publisher wrote them). The publisher's wording is kept in `original_title` and shown on hover and under the article title. Applies to editions, archive, article pages, related stories, search, news and saved lists.
- **Server sentences** such as "You follow AI" and "Because ..." are translated by pattern.
- **Signed-out pages** (landing, sign in, register) have a language switch; the choice is remembered on the device.
- Tamil and Hindi dates, month names and weekdays; the audio player now reads translated headlines in their own language.
- Tamil/Hindi lead headlines are slightly smaller so they do not fill the screen.

**Changed**: the earlier rule "headlines always stay in the publisher's wording" is replaced by the above (original always kept).

**Honest limits**
- The ~470 interface strings were written by hand and have **not been reviewed by a native speaker**.
- With the mock AI model (default) only the fictional demo articles have translations. **Real news stays in English until a real LLM is configured** (`LLM_PROVIDER`, `LLM_API_KEY`).
- Not yet translated: the sentences in the weekly report, thread titles and notes, and some server error messages not in the table (shown in English).

**Tests**: frontend 162 to 173 (11 new: lookup, patterns, placeholders kept, script check, masthead, headline, language switch); backend 316 to 319+ (headline translation, lists, failed-check fallback).

## Phase 6: design notes (no code)

`docs/phase-6-design-notes.md` has a design note and effort estimate for each of the nine ideas (mute list, follow people and companies, corrections box, quiz and "Today in history", city news and India widgets, email/WhatsApp/PDF/offline/sharing, highlights and notes, accessibility, fact vs opinion labels and "Ask the paper"), a summary table, the decisions only the owner can make, and a suggested order. Nothing was built.

## Reader discussions

Readers can talk about a story, under the story. (Not one of the numbered phases.)

**Added**
- A "Readers' discussion" section under every story. Readers start posts (a title and text), reply to a post, and reply to replies up to **4 levels** deep.
- Up and down votes with one net number on every post and comment. No karma, no badges, no leaderboards, and nobody can vote on their own contribution.
- Sorting by **most relevant** (default), **newest** and **most upvoted**, for posts and, inside each conversation, for replies. "Most relevant" blends votes with recency in a number that does not depend on the current time, so pages stay stable.
- **Cursor paging** ("Show more posts / replies"): a page is a set of top-level posts or comments, each with its whole reply thread, and new activity never causes repeats or gaps.
- Authors can **edit** and **delete** their own posts and comments. Deleting erases the words but keeps the place, so replies underneath stay ("Deleted by the author."). Edits are marked "edited".
- **Report** any post or comment (spam, abusive, misleading, off topic, other, with an optional note). After **3 different readers** report an item it is hidden pending review ("Hidden after reports, waiting for review."); the threshold is a setting.
- Every contribution shows the author's **display name**, how long ago it was written (full date on hover), the words, and the controls that apply to it.
- A public **display name**, chosen once (Settings, or the first time you write). It is unique (case-insensitive), 3 to 24 characters, any script (Tamil and Devanagari included), and it is the *only* name other readers see. Account names and emails never appear.
- Moderation: a moderator can list reported items (with the original text and the reasons), restore one (it cannot be re-hidden by later reports) or remove one. `python -m app.make_admin someone@example.com` makes a moderator; there is no screen for it yet, only the API (`/api/admin/discussion/reports`).
- Demo mode: display names for the four demo readers and a short, civil, fictional conversation (two posts, a four-level thread, votes, and a deleted comment whose reply remains).

**Instant feedback, with a safety net**
- Posting, replying, editing, deleting and voting show their result at once. If the server refuses, the screen goes back exactly as it was, says why in plain words, and gives you back what you had written. Votes use the server's final number.
- Fixed while testing: the comment box under a post kept its text after a comment was sent.

**Safety and integrity (enforced on the server and by the database)**
- Only the author can edit or delete their own words. Everything else is refused (403), whatever the interface shows.
- One vote per reader per item (unique key) and only +1 or -1 (check constraint). Counts are updated atomically, so simultaneous votes all count and the same reader voting twice at once counts once.
- One report per reader per item (unique key). You cannot report your own contribution.
- A reply's parent must be on the same post (composite foreign key). Votes and reports are tied to real posts and comments by foreign keys.
- Text is plain: markup is stored and shown literally and never run; control characters and text-direction tricks are removed; the joiners Tamil and Hindi need are kept. Limits: title 200, post 5000, comment 3000 characters (settings).
- A per-reader writing allowance (20 writes a minute, a setting), a cap of 300 comments under one top-level comment, and login is required for everything.
- Nothing here is written by AI. Readers' posts are labelled as opinion, not News4me's reporting.

**Fixed while building**: the first vote on an item did not change its "relevant" ranking (the formula treated +1 and -1 the same as no votes); every vote now counts.

**Migration** `0006_reader_discussions` (additive): `users.display_name`, `users.display_name_key` (unique), `users.is_admin`, and six tables (`discussion_posts`, `discussion_comments`, `discussion_post_votes`, `discussion_comment_votes`, `discussion_post_reports`, `discussion_comment_reports`). SQLite dev databases need the three user columns added by hand (`ALTER TABLE`); the tables are created by `python -m app.seed`.

**API** (all need login): `GET/POST /api/discussion/articles/{id}/posts`, `GET/PATCH/DELETE /api/discussion/posts/{id}`, `GET/POST /api/discussion/posts/{id}/comments`, `PATCH/DELETE /api/discussion/comments/{id}`, `PUT /api/discussion/{posts|comments}/{id}/vote`, `POST /api/discussion/{posts|comments}/{id}/report`, `PUT /api/users/me/display-name`, and moderators-only `GET /api/admin/discussion/reports`, `POST /api/admin/discussion/{posts|comments}/{id}/{restore|remove}`. Comments under a duplicate outlet copy of a story are shown under the one canonical story.

**Not built**: notifications (deliberately, to stay calm), search inside discussions, blocking or muting a reader, a moderator screen, image or link previews, and per-reader daily limits. Reviewing reports is manual for now.

**Tests**: backend 242 to 319 (77 new); frontend 129 to 162 (33 new).

## Phase 5: Weekly reading report

"Your week in reading": a plain-language look back at the last 7 days.

**Added**
- A Report page (`/app/report`, desktop navigation, and a link from "What News4me Knows About You") with five sections:
  - **What you read:** topics by number of stories opened, each with a plain amount ("most", "a good share", "some", "a little").
  - **How your reading shifted:** this week against the week before: more, less, new this week, or dropped off. Only real movement is reported (see rules below); otherwise it says your reading was steady.
  - **What shaped your editions:** how many printed stories came from ongoing stories you follow, follow-ups to things you read, topics you follow, interests learned from your reading, stories beyond your usual topics, or stories that were widely reported. Every printed story is counted once.
  - **Where it came from:** which outlets you read, and whether one dominated.
  - **Blind spots:** topics with big stories in your editions that you opened much less than usual, with up to two unopened stories to read if you want. It says plainly that you may have good reasons to skip them and that nothing changes by itself.
- A closing "It's yours to change" block linking to "What News4me Knows About You" and Settings.
- Demo mode: 10 older fictional articles (8 to 14 days old) so demo readers have a "last week" of reading, reading history for the four demo readers, and a second outlet's copy of one World story so the demo can show a blind spot (Asha's report does).

**Rules (all plain arithmetic, no model involved, so nothing can be invented)**
- "Read" means you opened a story (OPEN or READ). Likes, saves, follows and skips do not count as reading. Each story counts once, under its main topic.
- Fewer than 5 opened stories in the week: the page says so ("You've opened 3 this week, and we need at least 5") instead of guessing. Fewer than 3 the week before: it says there isn't enough to compare. Both limits are settings (`REPORT_MIN_OPENED`, `REPORT_MIN_PRIOR`).
- A shift needs at least 2 stories behind it, a change of at least 2 stories, and a clear move in your share of reading. One story or a one-story difference is never called a trend.
- What shaped your editions comes from the saved snapshots of editions you opened (the same record as the archive), one edition per day: your own reading length, latest printing. Editions you never opened are not counted.
- A blind spot needs at least 2 big stories (reported by 2+ outlets, or placed in "Beyond Your Bubble") in one topic, opened at no more than half your own usual rate. Topics where you pressed dislike this week are left out. If you opened nothing from your editions there is nothing to compare with, so none are shown.
- No scores, percentages or decimals appear anywhere in the report (a test checks this).

**Also**
- Fixed while writing the shift rule: a topic whose share rose but whose story count fell would have been reported as "more"; counts must now move the same way as the share.
- Fixed wording: singular sentences read correctly ("1 story was included because it was widely reported").

**Migration**: none. The report is computed when you open it from data already stored; nothing new is saved.

**API**: `GET /api/reports/weekly` (login required, always about the signed-in reader only).

**Not built**: the optional weekly email. It is outward-facing and needs SMTP, so it was left for a decision. The report is English only for now (Tamil and Hindi readers are told so on the page). Past weeks cannot be browsed; it always shows the last 7 days.

**Tests**: backend 191 to 242 (51 new); frontend 119 to 129 (10 new).

## Phase 4: Audio edition

"Listen to today's edition" reads the paper aloud.

**Added**
- A Listen button on the front page and on archived papers. It never starts by itself and stops when you leave the page, close the player, or the edition changes (new length, language or reprint).
- It reads the edition in paper order at the reading-time length you picked: a short intro, then each section announced once, then for every story the headline, the source and the summary, then a closing line. It is finite, like the paper. "Why it matters" and What Changed text are not read (they would make it much longer).
- Controls: play/pause, previous and skip story, speed (0.75 to 2x, remembered on this device), a progress bar, and "Story 3 of 12".
- Languages: summaries are read in your language when the browser has a voice for it; headlines are read in the publisher's English. The short fixed phrases (intro, section names, closing line) exist in English, Tamil and Hindi.
- If the device has no Tamil or Hindi voice, it says so plainly and offers "Read it in English instead" (fetches the same edition in English for this one listen; your saved language is untouched). English is never reported as missing: a default voice always exists.
- If speech is unsupported, or the engine accepts speech but never starts (seen in a real browser with no voices installed), you get a plain message after 5 seconds instead of silence.

**Design**
- Speech goes through a `SpeechProvider` interface; today there is one implementation, the browser's built-in speech (free, private). A server-side voice can be added later by implementing the interface, without touching the player, script builder or UI. No server provider was built.
- Text is spoken in small pieces (about 180 characters, at sentence ends), because browsers cut off long utterances. This also makes pause, skip and speed changes immediate.

**API**: `GET /api/editions/today` and `GET /api/archive/{date}` accept an optional `language=en|ta|hi` that overrides the saved language for that one response. No migration.

**Tests**: backend 189 to 191 (2 new); frontend 78 to 119 (41 new, using a fake speech engine).

**Not verified**: actual speech on a real device. A headless browser has no voices, so only the no-voices path was seen for real. Tamil and Hindi voice availability varies by device. The Tamil and Hindi fixed phrases were written by the assistant and need a native speaker's review.

## Phase 3: Tamil and Hindi summaries

Read your summaries in English, Tamil or Hindi.

**Added**
- Language setting (English, தமிழ், हिन्दी) in Settings, saved to the account. Changing it never rebuilds an edition.
- Summaries, "why it matters" lines and What Changed cards are shown in the chosen language on the front page, article page and archived papers. Headlines stay in the publisher's wording and every story still links to the original.
- A small label under every summary: language, and whether it is publisher text, AI-written, or AI-translated ("Tamil · AI-translated from the publisher's text"). Demo text is labelled "sample translation (demo)".
- If a translation fails, that card shows English with a plain note ("English · publisher's text · Tamil translation unavailable right now"), plus one notice per edition. The page is never blank, and the edition itself never fails because of translation.
- Fonts: Noto Tamil and Noto Devanagari fallbacks in all 5 themes, `lang`-tagged text, taller line height, no letter-spacing, upper-casing or fake italics for Indic scripts. Verified by rendering all 5 themes with real Tamil and Hindi text in a headless browser.
- Demo mode: 124 hand-written sample Hindi and Tamil translations covering every sample headline and sentence. Two new demo readers: `priya@news4me.dev` (Tamil) and `vikram@news4me.dev` (Hindi).

**How fact safety works**
- A model never writes news in another language. Editions are produced and number-checked in English as before; only that checked text is translated.
- Every translation must contain exactly the same numbers as the English (digits of every script are normalised: ௪௦, ४०, 40 are the same number; changed, dropped or invented numbers are rejected) and must really be in the target script. Anything else falls back to the English card.
- Only validated translations are cached (by English text, shared across readers). Failures are not cached and are not retried for 5 minutes, so a failing model isn't hammered.
- Translation happens when an edition is read, and the worker pre-translates for Tamil and Hindi readers so opening is instant. Archive snapshots stay frozen in English and are translated on read.

**Also**
- Each edition story now records whether its summary is `publisher` text or `ai`-written (`summary_source`); older rows stay unknown and make no claim.
- Fixed: the demo wire was stamped once, so after 5 days every demo reader got an empty edition. In demo mode, re-seeding or re-ingesting now refreshes the sample articles' timestamps.

**Migration** `0005_language_and_translations` (additive): `users.language` (default `en`), `edition_stories.summary_source` (nullable), and a new `translation_cache` table. SQLite dev databases need the two columns added by hand (`ALTER TABLE`), as with earlier phases; the new table is created by `python -m app.seed`.

**API**: `PUT /api/users/me/language`. Existing responses gain optional fields (`language`, `translation_status`, per-story `summary_source`, `summary_language`, `translated_by`, `translation_failed`; the article page gains `summary_language`, `summary_translated_by`, `summary_translation_failed`). All backward compatible.

**Needs a human**: the Hindi and Tamil sample translations were written by the assistant for demo purposes and should be reviewed by a native speaker before any public demo.

**Tests**: backend 147 → 189 (42 new); frontend 46 → 78 (32 new).

## Phase 2: Past Editions Archive

Every edition you open is kept exactly as it was printed, and can be read again later.

**Added**
- `Archive` page: a month calendar where days with a saved paper are openable, month navigation, and a "Yesterday's paper" button. A "Yesterday's paper" and "Past editions" link also sits under the front page.
- Archived papers open read-only in your current theme and layout, with a banner showing the date, length and printing. Stories still link to the original publisher.
- Every length you opened that day is kept ("2-minute edition", "10-minute edition"), with your own default length shown first.
- Every version is kept. The first copy is labelled "Printed 8:00 AM", later ones "Reprint 2:15 PM" (in your local time). The latest version opens by default; the others are one click away.
- Reprints are capped at **5 per user per day** (`ARCHIVE_MAX_REPRINTS_PER_DAY`), counted across all lengths. At the limit you get a plain message and your current edition stays as it is.
- Retention is **90 days** for all versions (`ARCHIVE_RETENTION_DAYS`). The same setting now also governs how long generated editions are stored (previously a fixed 60 days).
- Demo data: 12 older sample articles, plus three past papers for the demo readers, each built "as of" its date so it contains only news that existed then.

**Design decisions**
- A snapshot is written when a reader **opens** an edition, not when it is generated. Background pre-generation never fills the archive, so only papers actually read are kept. Because of this there is no backfill: the archive starts from this release.
- Snapshots are immutable frozen copies, so they do not change when articles are later edited or deleted. No code path updates them.
- "Fallback" editions (latest stories shown when personalization failed) and empty editions are not archived.
- A reprint of a length you never opened is its first copy, not a reprint, so it doesn't count toward the cap.
- Edition generation now respects an "as of" time: a paper never includes articles published after it.

**Migration** `0004_edition_snapshots` (additive): one new table, `edition_snapshots`. No existing table is changed. SQLite dev databases pick it up via `python -m app.seed`.

**API**: `GET /api/archive?month=YYYY-MM`, `GET /api/archive/{date}?budget=&version=`. `POST /api/editions/generate` with `force` now returns 429 with a plain message at the reprint cap. Existing responses are unchanged.

**Tests**: backend 126 → 147 (21 new); frontend 35 → 46 (11 new).

## Phase 1: Story Threads

Follow an ongoing story and see how it develops.

**Added**
- Follow a story from any story card, the article page, or a "Recently explored" phrase. A short confirmation says "Added to your next edition." Following never rebuilds today's edition.
- `Threads` page (list, with last updated and open questions) and a thread page (where the story stands, plus a newest-first timeline with a link to each original article).
- Followed-thread updates take priority in "What Changed Today" when they are significant (reported by 2+ outlets or from a high-priority source), fresh (last 36 hours), and unread. The reason reads "You follow this story: ...". The What Changed card links back to its thread.
- Following counts as a learning signal weighted like a Save (+0.08), with the same per-topic cap, 10-minute de-duplicate and ~30-day fade. Unfollowing sends no negative signal.
- Worker job `update_threads` runs after every ingestion and extends only threads that have followers.
- Demo data: two older chapters for the Lumen Labs and Orbital Dynamics arcs; `asha@news4me.dev` follows both.

**Design decisions**
- Threads are **shared**: one set of developments, per-user follows. Titles are system-generated only (no renaming). There is no merging yet; if two threads overlap on an article it is logged as `thread_overlap`.
- When the last follower leaves, maintenance stops but all stored articles and developments are kept; a later refollow catches up on what was missed.
- Development notes reuse the existing "What Changed" logic, so they obey the fact-safety rules (schema validation, number grounding, publisher-text fallback). Only the newest development uses the model; older back-fill is extractive.
- Following by phrase requires an exact-word match first, then a "same story"-strength semantic match, so a loose nearest neighbour is never followed.

**Migration** `0003_story_threads` (additive only): new tables `threads`, `thread_articles`, `thread_developments`, `user_thread_follows`. No existing table is changed. A future `merged_into_thread_id` column can be added without a rewrite. SQLite dev databases pick the tables up with `python -m app.seed` (or any `create_all`).

**API**: `GET /api/threads`, `GET /api/threads/{id}`, `POST /api/threads/follow`, `DELETE /api/threads/{id}/follow`, `GET /api/threads/article-ids`. `ArticleDetail` gains an optional `thread`; edition `what_changed` gains optional `thread_id` and `thread_title`. All backward compatible.

**Tests**: backend 99 → 126 (27 new); frontend 21 → 35 (14 new).

## Earlier work
Initial release: auth, ingestion, retrieval and ranking, daily edition, What Changed, Beyond Your Bubble, reading-time modes, search, saved, profile, and the newspaper style system (themes, layouts, text size).
