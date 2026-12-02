# News4me — *The news that matters to you.*

An AI-assisted **personalized daily newspaper**. Not an infinite feed: each user gets a finite *Today's Edition* with a
main story, their interests, what changed in stories they read, quick reads, and one important story from beyond their bubble.

```
News ingestion → embeddings → vector retrieval → reranking → personalization → LLM editorial copy → newspaper
```

## Features

- Email/password auth (Argon2, 15‑min access JWT, rotating single‑use refresh token in an httpOnly cookie with reuse detection), email verification, password reset, optional Google OAuth
- Onboarding, behaviour‑learned preferences (gradual, capped, decaying), and a **“What News4me Knows About You”** page with add / remove / reset
- Daily edition per user, generated once and cached; reading‑time modes **2 / 5 / 10 / 20 min**
- **What Changed?** (yesterday → today → new → still unclear), **Beyond Your Bubble**, **Why this story?**
- **Reader discussions**: posts and nested replies under every story, with votes, sorting, paging, edit and delete for your own words, and reporting; readers appear only by a chosen display name
- **Weekly reading report**: your last 7 days in plain words (what you read, how it shifted, what shaped your editions, where it came from, blind spots), worked out from your own reading
- **Audio edition**: listen to the paper read aloud with the browser's built-in speech (play/pause, skip, speed, progress); plain fallbacks when a voice is missing
- **Tamil and Hindi, whole site**: choose your language and the interface, headlines and summaries all change; translations come from the number-checked English text, are labelled, keep the publisher's original headline, and fall back to English with a note
- **Past Editions Archive**: every paper you opened is kept as printed (all lengths and reprints) for 90 days, in a calendar
- **Story Threads**: follow an ongoing story (shared timeline, per-user follows); significant updates are prioritised in your edition
- Hybrid search (PostgreSQL full‑text + pgvector, fused with reciprocal‑rank fusion), saved articles, reading history
- Duplicate clustering across outlets (shown once, with “also reported by”)
- Grounded AI: schema‑validated LLM output, numbers checked against source text, extractive fallback; never blank on failure

## Architecture

```
React (Vite, TS, Tailwind, TanStack Query) ──REST──▶ FastAPI ──▶ PostgreSQL + pgvector
                                                       │  └────▶ Redis (cache, rate limits)
                                         Worker ───────┘  ingestion · embedding backfill · edition pre‑generation
```

Backend layout (`backend/app`): `api/` thin routes · `services/` business logic · `repositories/` the only SQL/pgvector code ·
`ai/` provider interfaces (`LLMProvider`, `EmbeddingProvider`, `RerankerProvider`) + factory · `news/` sources, providers, dedup, topics ·
`personalization/` learning, ranking, composer (pure functions) · `prompts/` prompt modules · `workers/` background jobs.

**Swapping things later:** LLM / embeddings / reranker via env vars (`LLM_PROVIDER=openai|anthropic`, any OpenAI‑compatible
`*_BASE_URL`); add a news provider by subclassing `NewsProvider`; sources are DB rows (`news_sources`: name, url, category, enabled, priority);
the DB is just `DATABASE_URL`. Vector SQL is isolated in `repositories/article_repo.py`.

## RAG pipeline

1. **Query**: top interests (embedded) + embeddings of recently read stories, weighted.
2. **Retrieve**: pgvector cosine top‑k over recent canonical articles, plus “important” stories (multi‑outlet coverage, source priority).
3. **Rerank**: optional (heuristic BM25 / HTTP rerank API) blended into the semantic score.
4. **Score** (`personalization/ranking.py`, all weights in env/config):
   `semantic × (1 + w·affinity) + freshness + topic_relevance + source_diversity − duplicate_penalty − already_seen_penalty`
5. **Dedupe + diversify**: near‑duplicate drop, then greedy selection rewarding new sources, penalising topic pile‑ups.
6. **Compose** by budget with a configurable mix (default 40% strongest interests / 25% other / 20% important / 15% outside bubble).
7. **Write**: one LLM call per length group returns JSON → Pydantic validation → number‑grounding check → else extractive text.

Already‑read and disliked stories are never re‑served; previously listed ones are only penalised.

## Personalization

`effective score = clamp(base + decayed learned_delta, 0, 1)`. Deltas: open +0.02, read +0.04, save +0.08, like +0.10,
dislike −0.10, skip −0.03 (configurable), scaled by topic confidence, capped at ±0.4, half‑life 30 days; repeats within 10 minutes are ignored.
“Reset learned preferences” zeroes learned deltas and removes learned‑only topics; topics you chose stay.

## Database

`users`, `user_preferences`, `articles`, `article_embeddings` (pgvector), `article_topics`, `user_interactions`, `saved_articles`,
`daily_editions`, `edition_stories` as specified, plus `news_sources`, `refresh_tokens`, `auth_tokens`, and the thread tables
`threads`, `thread_articles`, `thread_developments`, `user_thread_follows`. Small additions beyond the spec:
`articles.duplicate_of_id/coverage_count/ai_summary`, `user_preferences.learned_delta`, `edition_stories.reasons/what_changed/why_it_matters`.
Migration `0001` creates the extension, HNSW cosine index, and a GIN full‑text index; `0002` adds user appearance; `0003` adds story threads, `0004` the edition archive, `0005` summary language and the translation cache, and `0006` reader discussions (all additive).

## Local setup

### Without Docker (quickest)

Needs Python 3.12+ and Node 20+. SQLite is used; vector search runs in Python (fine for dev/demo, not for production scale).

```bash
cd backend
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
export DATABASE_URL=sqlite+aiosqlite:///./dev.db          # PowerShell: $env:DATABASE_URL="sqlite+aiosqlite:///./dev.db"
python -m app.seed                                        # sample articles + demo users + editions
uvicorn app.main:app --port 8000

cd ../frontend && npm install && npm run dev              # http://localhost:5173
```

If port 8000 is taken, run the API elsewhere and start the UI with `VITE_PROXY_TARGET=http://127.0.0.1:8010 npm run dev`.

Demo logins (password `demo-pass-123`): `asha@news4me.dev` (AI/Tech/Startups/India, has reading history so “What Changed” shows), `sam@news4me.dev`.
Seed data is a **fictional** wire (invented publishers, `example.com` URLs) so no real outlet is misattributed.

### With PostgreSQL + pgvector

Use `pgvector/pgvector:pg16` (or any Postgres with the extension), set `DATABASE_URL=postgresql+asyncpg://…`, then `alembic upgrade head`.

### Real news / real AI

Set `USE_MOCK_NEWS=false` (63 default RSS feeds, including regional ones, are seeded into `news_sources`; add `NEWS_API_KEY` for NewsAPI sources), and e.g.
`LLM_PROVIDER=anthropic LLM_API_KEY=… EMBEDDING_PROVIDER=openai EMBEDDING_API_KEY=…`. Run the worker: `python -m app.workers.run`.
Embedding model/dimension changes require re‑embedding and a new migration (`EMBEDDING_DIM`). Retune
`SEMANTIC_MIN_SCORE`, `STORY_SIMILARITY_MIN`, `DUPLICATE_SEMANTIC_THRESHOLD` for your model (see `.env.example`).

### Docker

`docker compose up --build` starts db, redis, backend (runs migrations), worker, and the nginx‑served frontend at http://localhost:8080
(API proxied same‑origin so the refresh cookie works). **Not yet exercised in this repo's development** — see “Status”.

## Environment variables

See [.env.example](.env.example). Never commit `.env`. The app refuses to start in `APP_ENV=production` with default JWT secrets.

## API (interactive docs at `/api/docs` outside production)

| Area | Endpoints |
|---|---|
| Auth | `POST /api/auth/{register,login,refresh,logout,verify-email,forgot-password,reset-password}` · `GET /api/auth/google/{login,callback}` |
| User | `GET /api/users/me` |
| News | `GET /api/news` · `GET /api/news/search?q&mode=hybrid\|keyword\|semantic&sort&page` · `GET /api/news/{id}` |
| Edition | `GET /api/editions/today?budget=2\|5\|10\|20` · `POST /api/editions/generate {budget, force}` |
| Preferences | `GET/PUT /api/preferences` · `POST /api/preferences/topics` · `DELETE /api/preferences/topics/{topic}` · `PUT /api/preferences/reading-budget` |
| Personalization | `GET /api/personalization` · `POST /api/personalization/reset` |
| Threads | `GET /api/threads` · `GET /api/threads/{id}` · `POST /api/threads/follow {article_id \| query}` · `DELETE /api/threads/{id}/follow` · `GET /api/threads/article-ids` |
| Editions (language override) | `GET /api/editions/today?language=en\|ta\|hi` · `GET /api/archive/{date}?language=en\|ta\|hi` |
| Discussion | `GET/POST /api/discussion/articles/{id}/posts` · `GET/PATCH/DELETE /api/discussion/posts/{id}` · `GET/POST /api/discussion/posts/{id}/comments` · `PATCH/DELETE /api/discussion/comments/{id}` · `PUT /api/discussion/{posts\|comments}/{id}/vote` · `POST .../report` · `PUT /api/users/me/display-name` |
| Report | `GET /api/reports/weekly` |
| Language | `PUT /api/users/me/language {language: en\|ta\|hi}` |
| Archive | `GET /api/archive?month=YYYY-MM` · `GET /api/archive/{date}?budget=&version=` |
| Activity | `POST /api/interactions` · `GET /api/history` · `GET /api/saved` · `GET /api/saved/ids` · `POST/DELETE /api/saved/{id}` |

All except auth, health and `/api/auth/providers` require a bearer token; every user‑data query is scoped to the caller. Cache keys for private data include the user id (`edition:user_<id>:<date>:<budget>`).

## Story Threads

A thread is a shared, public record of one ongoing story; a follow is per-user. Follow from a story card, the article page, or a phrase in
*Recently explored*. Only threads with followers are updated (worker job `update_threads`, after each ingestion); when the last follower
leaves, maintenance stops but history is kept. Development notes reuse the *What Changed* logic, so they are schema-validated,
number-grounded, and fall back to the publishers' own text. Significant, fresh, unread updates (2+ outlets or a high-priority source,
last 36 h; tunable via `THREAD_MIN_COVERAGE`, `THREAD_MIN_PRIORITY`, `THREAD_RECENT_HOURS`) take the first *What Changed Today* slots.
Following adds a Save-weighted learning signal (`PREF_DELTA_FOLLOW`); unfollowing adds none. Following never rebuilds today's edition.

## Past Editions Archive

A snapshot is saved when a reader **opens** an edition (never merely because the worker pre-generated it), so the archive holds only
papers actually read. Snapshots are frozen copies (immutable), one per length and printing; the first is "Printed", later ones "Reprint".
Reprints are capped per user per day across all lengths (`ARCHIVE_MAX_REPRINTS_PER_DAY`, default 5); every version is kept for
`ARCHIVE_RETENTION_DAYS` (default 90), enforced by the worker's prune job. Fallback and empty editions are not archived.
The archive starts from the release that added it (there is no backfill of earlier editions).

## Tamil and Hindi (whole site)

The interface text lives in `frontend/src/i18n/` (`ta.ts`, `hi.ts`, looked up by the English text). Headlines are translated with the same checks as summaries and keep `original_title`. Real news needs a real LLM key to be translated; the ~470 interface strings are unreviewed by a native speaker. Sections below describe the summary pipeline.

Editions are generated once, in English, and number-checked exactly as before. For a Tamil or Hindi reader the checked English text is
**translated when the edition is read** (summaries, "why it matters", What Changed cards; headlines stay in the publisher's wording).
A translation is accepted only if it contains exactly the same numbers as the English (digits of every script are normalised) and is really
in the target script; otherwise that card stays English with a note. Accepted translations are cached by English text and shared across readers; failures
are not cached and are not retried for 5 minutes (`TRANSLATION_RETRY_AFTER_SECONDS`). The worker pre-translates for these readers. Archive snapshots stay
English and are translated on read. Each summary carries a label (language; publisher text / AI-written / AI-translated).
Fonts: Noto Tamil and Devanagari fallbacks in all 5 themes (loaded from Google Fonts like the other typefaces).
Demo mode (no LLM) uses hand-written sample translations in `app/news/sample_translations.py`, labelled "sample translation (demo)";
**a native speaker should review them before any public demo.** Tamil/Hindi without an LLM key and outside the sample wire falls back to English.

## Reader profiles, following and notifications

Readers who choose a display name get a public profile (`/app/readers/<name>`) and can follow each other. Each followed person has an independent bell; with it on, you are notified when they start a discussion or add a top-level contribution (never for replies or votes, and at most 3 per person per hour). Notifications live in `/app/notifications`; people are managed in `/app/following`. Avatars are drawn from the name (no uploads). Code: `app/models/social.py`, `app/services/social_service.py`, `app/api/social.py`, `frontend/src/pages/SocialPages.tsx`. Web push is not built yet.

## Reactions, mentions, saved and followed discussions

On top of votes, a post or reply can get three quiet reactions (*insightful*, *helpful*, *interesting*); only counts are shown and nothing is totalled per person.
`@name` mentions are resolved on the server against real display names (longest match, up to 5 per item) and notify the named reader, linking to the exact reply
(`/app/discussion/<post>?comment=<id>`). You can follow one discussion at *all* or *important* replies, save posts and replies (Saved > Discussions), and sort posts
by *most replied* or *most active*. A new reply tells each person once, by the most direct reason (mention > reply to you > followed discussion), with per-hour caps
(`NOTIFY_DIRECT_PER_HOUR`, `NOTIFY_THREAD_PER_HOUR`) and a per-kind switch in Settings. Nothing is ever sent for words that were deleted, hidden or removed.
Tables: `discussion_reactions`, `discussion_bookmarks`, `discussion_follows`, `discussion_mentions` (each row points at exactly one post or comment; unique per reader), plus
`reply_count` and `last_activity_at` on posts.

## Discover: trending, top and the Following feed

`/app/discover` lists Trending, Top (day / week / month), Most active, Most discussed, and a Following feed (people you follow). It is separate from Today's Edition.
Ranking (`app/services/trending_rules.py`, weights as named constants): engagement from *different* readers (reply 3, reaction 1, save 1, with a reader's replies capped at 3),
a small log bonus for net upvotes, author activity ignored, at least `TREND_MIN_READERS` (2) other readers required, open reports halve the score, trending cools with
a `TREND_HALF_LIFE_HOURS` (12) half-life. Scores are stored on the post (`trend_score`, `top_score`), updated on activity and by the worker every `TREND_REFRESH_MINUTES`.

## Country and regional news

Global is the default. A reader can pick a country (India, US, UK, Canada, Australia, Singapore, Germany, France, Japan, South Africa, Nigeria) and, for India, a state or city, from the masthead, search or Settings. The edition, the browse list and search then show news from that country's own outlets.

- **What counts**: stories from that country's own local outlets. `app/news/sources.py` lists each feed with its country, region and scope (`global`, `national`, `regional`, `mixed`); only `national`/`regional` feeds make their stories a country's. Stories that merely mention a country are not included.
- **Storage**: `article_countries` (story to country/region) and `daily_editions.scope`. Run `app.news.ingestion.backfill_places` once for stories stored earlier.
- **Adding a source**: add a row to `DEFAULT_SOURCES` (URL must parse as a feed; `tests/test_countries.py` checks the list is well-formed). It is picked up on the next ingestion.

## Audio edition

The player (`frontend/src/audio/`) builds a finite script from the edition (intro, then each story in section order: section name once, headline, source,
summary, then a closing line), splits it into small pieces, and speaks them through a `SpeechProvider`. The only provider today is the browser's
speech synthesis; implement `SpeechProvider` to add a server-side voice later. Headlines are read in English, summaries in your language. With no
voice for your language the player offers to read the English edition instead (`?language=en`, one-off). If the engine never starts (for example no voices
installed) it stops with a message after 5 seconds. Speech was tested with a fake engine; real voices vary by browser and device.

## Weekly reading report

`GET /api/reports/weekly` builds a report from the last 7 days of what you opened (and the 7 days before, for comparison) and from the
saved snapshots of the editions you opened. It is plain arithmetic over stored data (no model), speaks in counts and words rather than
scores, and says so when there isn't enough reading to say anything (`REPORT_MIN_OPENED`, default 5; `REPORT_MIN_PRIOR`, default 3).
Blind spots are topics with big stories in your editions that you opened at under half your usual rate; topics you disliked are skipped, and the
report never changes your edition by itself. Pure logic is in `app/personalization/report.py`, data access in `app/services/report_service.py`.
Weekly email is not built (needs SMTP and an opt-in decision). English only for now.

## Reader discussions

Each story has one conversation (copies of the same story from different outlets share it). A post is a title and text; replies nest to 4 levels
(`DISCUSSION_MAX_DEPTH`). Votes are up or down with a single net number; there is no karma. Sorting: *relevant* (votes blended with recency in a number
that does not depend on the current time, so cursors never skip or repeat), *newest*, *most upvoted*. Paging is by cursor over top-level items, each with its
whole thread. Authors can edit and delete only their own words (checked on the server); deleting erases the text but keeps the place so replies stay.
Integrity is in the database: one vote and one report per reader per item, votes of only +1 or -1, a reply's parent on the same post.
Readers are shown only by a unique **display name**; account names and emails never appear. Text is plain and never rendered as HTML.
After `DISCUSSION_HIDE_AFTER_REPORTS` (default 3) different readers report an item it is hidden pending review. Moderators (`python -m app.make_admin <email>`)
use `/api/admin/discussion/*` to restore or remove items; there is no moderator screen yet. Limits are settings (`DISCUSSION_*`).

## Testing

```bash
cd backend && pytest            # 319 tests: auth, ranking, learning, dedup, search, editions, isolation, LLM-failure paths
cd frontend && npm test         # 162 tests: login, register, onboarding, route guards, newspaper, saving, tracking, appearance, threads
```

## Deployment (instructions; not yet performed)

1. **Services:** PostgreSQL with pgvector (a *new, empty* database, not the development one), Redis, the API, **one** worker (`python -m app.workers.run`), and the built frontend served on the same domain as `/api`, over HTTPS.
2. **Settings** (see [.env.example](.env.example)): `APP_ENV=production`, two different `JWT_*` secrets of 32+ characters, `COOKIE_SECURE=true`, `FRONTEND_URL=https://…`, `DATABASE_URL`, `REDIS_URL`, `SMTP_*`, `USE_MOCK_NEWS=false`, `LLM_*`, `EMBEDDING_*`, `OPERATOR_NAME`, `CONTACT_EMAIL`.
3. **Proxies:** `TRUSTED_PROXY_HOPS` is the number of reverse proxies in front of the API that append to `X-Forwarded-For` (1 for the bundled nginx, 2 with a TLS proxy in front of it). Set too high, visitors can fake their address; at 0 the header is ignored. Do not expose the API port publicly.
4. **Release:** `alembic upgrade head`. Never run `python -m app.seed` (it refuses in production).
5. **Check:** `python -m app.preflight` lists what is still unsafe; `python -m app.send_test_email you@yourdomain` proves email works. With `APP_ENV=production` the API and worker refuse to start on unsafe settings or if demo accounts exist.
6. **Switching embedding model:** `python -m app.reembed` (preview), then `--yes`. The vector column's size is fixed, so settle `EMBEDDING_DIM` before creating the database or add a migration.
7. **Demo content:** `python -m app.remove_demo` previews; `--yes` deletes the demo accounts and fictional stories, including discussions on those stories. Back up first.
8. **Before opening up:** complete and get legal review of [LegalPages.tsx](frontend/src/pages/LegalPages.tsx) (`/privacy`, `/terms`), and set up backups with a tested restore.

## Status / known limitations

- **Verified:** 319 backend + 162 frontend tests, frontend production build, live API run on SQLite with seeded data.
- **Not verified:** Postgres/pgvector at runtime (SQL and migration generated and reviewed, `alembic --sql` output checked, never executed), Docker compose, real LLM/embedding providers, real RSS fetching, Google OAuth, Redis, and a visual check of the UI in a browser.
- The offline embedder is lexical; rewrites of one story from different outlets can score below the duplicate threshold, so the same event can occasionally appear twice. A real embedding model fixes this.
- Edition timezone is server‑side (`EDITION_TIMEZONE`, default UTC), not per user.
- Email/password reset links print to the console unless SMTP is configured.

## Future improvements

Detailed design notes and effort estimates for the next ideas are in [docs/phase-6-design-notes.md](docs/phase-6-design-notes.md).

Per‑user timezones · embedding‑based topic prototypes · story‑level “follow” · push/email delivery of the edition · rate‑limit/abuse dashboards · admin UI for sources · A/B tuning of ranking weights.

## Screenshots

_Add after first run: landing, today's edition (desktop + mobile), What Changed, profile._
