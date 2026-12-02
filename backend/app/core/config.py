"""Application settings. Everything provider- or environment-specific lives here."""
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    """Accept the connection string exactly as a host such as Neon prints it
    (postgresql://user:pass@host/db?sslmode=require&channel_binding=require) and turn it into what the async driver expects.
    SQLite and already-correct URLs pass through unchanged."""
    url = url.strip()
    if url.startswith("sqlite"):
        return url
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+asyncpg://" + url[len(prefix):]
            break
    parts = urlsplit(url)
    if not parts.scheme.startswith("postgresql+asyncpg"):
        return url
    query = []
    for key, value in parse_qsl(parts.query, keep_blank_values=True):
        if key == "sslmode":  # asyncpg spells it `ssl`
            query.append(("ssl", value))
        elif key in ("channel_binding", "options"):  # asyncpg does not understand these libpq settings
            continue
        else:
            query.append((key, value))
    return urlunsplit(parts._replace(query=urlencode(query)))


def is_pooled(url: str) -> bool:
    """Neon's pooled endpoint (host contains "-pooler") runs PgBouncer, which cannot keep prepared statements."""
    return "-pooler" in (urlsplit(url).hostname or "")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    @field_validator("database_url")
    @classmethod
    def _clean_database_url(cls, v: str) -> str:
        return normalize_database_url(v)

    app_env: str = "development"  # development | production | test
    log_level: str = "INFO"
    frontend_url: str = "http://localhost:5173"
    backend_url: str = "http://localhost:8000"
    cors_origins: str = ""  # comma separated; defaults to frontend_url

    # --- infrastructure ---
    database_url: str = "postgresql+asyncpg://news4me:news4me@localhost:5432/news4me"
    redis_url: str = ""  # empty => caching disabled, rate limits fall back to in-process

    # --- auth ---
    jwt_secret: str = "dev-only-change-me-access-secret-0123456789"
    jwt_refresh_secret: str = "dev-only-change-me-refresh-secret-0123456789"
    access_token_minutes: int = 15
    refresh_token_days: int = 30
    cookie_secure: bool = False  # True in production (HTTPS)
    cookie_samesite: str = "lax"
    min_password_length: int = 8
    google_client_id: str = ""
    google_client_secret: str = ""
    smtp_host: str = ""  # empty => emails are printed to the console in development
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "News4me <no-reply@news4me.local>"
    smtp_security: str = "starttls"  # starttls (usually port 587) | ssl (usually port 465) | none (local test servers only)
    require_email_verification: bool | None = None  # None => required in production only

    # --- rate limiting ---
    rate_limit_enabled: bool = True
    rate_limit_auth_per_minute: int = 10
    rate_limit_default_per_minute: int = 240
    rate_limit_login_per_account: int = 10  # sign-in attempts per email address per minute, whatever address they come from
    rate_limit_email_per_account: int = 3  # reset / verification emails per address per minute
    trusted_proxy_hops: int = 0  # reverse proxies in front of the API that append to X-Forwarded-For; 0 => ignore the header

    # --- AI providers (swap via env; see app/ai/factory.py) ---
    llm_provider: str = "mock"  # mock | openai | anthropic
    llm_model: str = ""
    llm_base_url: str = ""  # any OpenAI-compatible endpoint
    llm_api_key: str = ""
    llm_timeout_seconds: float = 45.0
    allow_mock_ai: bool = False  # production refuses mock AI unless this is set on purpose

    embedding_provider: str = "mock"  # mock | openai
    embedding_model: str = ""
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    embedding_dim: int = 384
    semantic_min_score: float = 0.0  # 0 => provider default (search/related cut-off)
    story_similarity_min: float = 0.0  # 0 => provider default ("same ongoing story" cut-off)

    reranker_provider: str = "heuristic"  # none | heuristic | http (Cohere-style /rerank)
    reranker_model: str = ""
    reranker_base_url: str = ""
    reranker_api_key: str = ""
    reranker_blend: float = 0.3  # share of reranker score in the semantic score

    # --- news ---
    use_mock_news: bool = True
    news_api_key: str = ""
    ingest_interval_minutes: int = 30  # pause between the end of one pass and the start of the next
    ingest_fetch_concurrency: int = 10  # feeds downloaded at the same time
    article_max_age_days: int = 5
    duplicate_semantic_threshold: float = 0.0  # 0 => provider default (same-report cut-off)
    duplicate_title_threshold: float = 0.80

    # --- ranking weights (all tunable) ---
    w_personalization: float = 1.0
    w_freshness: float = 0.25
    w_source_diversity: float = 0.10
    w_topic_relevance: float = 0.45
    w_duplicate_penalty: float = 0.30
    w_seen_penalty: float = 0.60
    freshness_half_life_hours: float = 20.0
    candidate_pool_size: int = 150
    # story threads
    thread_min_coverage: int = 2  # a development is 'significant' if reported by this many outlets...
    thread_min_priority: int = 7  # ...or published by a source of at least this priority
    thread_max_articles: int = 40
    thread_recent_hours: int = 36  # an update is edition-worthy while its article is this fresh
    edition_timezone: str = "UTC"
    # archive of past editions
    archive_retention_days: int = 90  # applies to every saved version
    archive_max_reprints_per_day: int = 5  # per user, across all reading lengths
    # reader discussions
    discussion_max_depth: int = 4  # reply levels under a post (top-level comment = level 1)
    discussion_post_title_max: int = 200
    discussion_post_body_max: int = 5000
    discussion_comment_max: int = 3000
    discussion_hide_after_reports: int = 3  # distinct readers who must report an item before it is hidden pending review
    discussion_max_thread_size: int = 300  # comments under one top-level comment
    discussion_page_size: int = 10
    follow_per_minute: int = 15  # follow / unfollow / switch notifications, per reader
    max_following: int = 2000  # people one reader can follow
    notify_burst_per_hour: int = 3  # most notifications one person can cause for one reader in an hour
    notify_direct_per_hour: int = 10  # mentions and replies one person can send one reader in an hour
    notify_thread_per_hour: int = 5  # followed-discussion notifications one reader gets from one discussion in an hour
    max_followed_discussions: int = 500
    trend_half_life_hours: float = 12.0  # how fast a discussion cools once people stop engaging
    trend_min_readers: int = 2  # different readers (not the author) who must engage before a discussion can trend or rank as top
    trend_refresh_minutes: int = 10
    discover_page_size: int = 10
    notification_retention_days: int = 60
    people_page_size: int = 20  # readers per page in follower / following / search lists
    notification_page_size: int = 20
    discussion_write_per_minute: int = 20  # posts, comments, edits and votes, per reader
    # weekly reading report
    report_min_opened: int = 5  # stories opened in the last 7 days before a report is meaningful
    report_min_prior: int = 3  # stories opened the week before, needed to talk about shifts
    # translation (Tamil / Hindi)
    translation_timeout_seconds: float = 40.0
    translation_batch_size: int = 20
    translation_retry_after_seconds: int = 300  # don't re-ask the model about a text that just failed

    # --- edition mix (fractions; normalised at use) ---
    mix_strongest: float = 0.40
    mix_other: float = 0.25
    mix_important: float = 0.20
    mix_bubble: float = 0.15
    bubble_pref_threshold: float = 0.15

    # --- personalization learning ---
    pref_delta_open: float = 0.02
    pref_delta_read: float = 0.04
    pref_delta_save: float = 0.08
    pref_delta_like: float = 0.10
    pref_delta_dislike: float = -0.10
    pref_delta_skip: float = -0.03
    pref_delta_share: float = 0.06
    pref_delta_follow: float = 0.08  # following a story weighs like a Save
    pref_learned_cap: float = 0.40
    pref_decay_half_life_days: float = 30.0
    pref_onboarding_score: float = 0.70

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def allowed_origins(self) -> list[str]:
        raw = self.cors_origins or self.frontend_url
        return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]

    @property
    def verification_required(self) -> bool:
        return self.is_production if self.require_email_verification is None else self.require_email_verification

    def production_problems(self) -> list[str]:
        """Everything about these settings that must not reach real readers. Empty means safe to start."""
        out: list[str] = []
        for name, value in (("JWT_SECRET", self.jwt_secret), ("JWT_REFRESH_SECRET", self.jwt_refresh_secret)):
            if "dev-only" in value:
                out.append(f"{name} is still the default JWT secret.")
            elif len(value) < 32:
                out.append(f"{name} must be at least 32 characters.")
        if self.jwt_secret == self.jwt_refresh_secret:
            out.append("JWT_SECRET and JWT_REFRESH_SECRET must be different.")
        if not self.cookie_secure:
            out.append("COOKIE_SECURE must be true (the site must be served over HTTPS).")
        if self.database_url.startswith("sqlite"):
            out.append("DATABASE_URL must point at PostgreSQL, not SQLite.")
        if not self.frontend_url.startswith("https://") or "localhost" in self.frontend_url:
            out.append("FRONTEND_URL must be your public https:// address (it is used in email links).")
        if not self.smtp_host:
            out.append("SMTP_HOST is empty, so verification and password reset emails would never arrive.")
        elif "news4me.local" in self.smtp_from or "example.com" in self.smtp_from:
            out.append("SMTP_FROM must be an address on your own domain.")
        if self.smtp_host and self.smtp_security == "none":
            out.append("SMTP_SECURITY=none would send passwords and reset links unencrypted.")
        if not self.verification_required:
            out.append("REQUIRE_EMAIL_VERIFICATION must not be false.")
        if not self.rate_limit_enabled:
            out.append("RATE_LIMIT_ENABLED must be true.")
        if self.use_mock_news:
            out.append("USE_MOCK_NEWS must be false (the sample wire is fictional).")
        if not self.allow_mock_ai:
            if self.llm_provider == "mock" or not self.llm_api_key:
                out.append("LLM_PROVIDER and LLM_API_KEY must name a real language model.")
            if self.embedding_provider == "mock" or not self.embedding_api_key:
                out.append("EMBEDDING_PROVIDER and EMBEDDING_API_KEY must name a real embedding model.")
        return out

    def assert_production_safe(self) -> None:
        if not self.is_production:
            return
        problems = self.production_problems()
        if problems:
            raise RuntimeError("Refusing to start in production:\n- " + "\n- ".join(problems))


@lru_cache
def get_settings() -> Settings:
    return Settings()
