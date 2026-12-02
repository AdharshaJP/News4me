from app.core.config import is_pooled, normalize_database_url

NEON = "postgresql://owner:s3cret@ep-cool-sky-123456.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"


def test_neon_connection_string_becomes_an_asyncpg_url():
    out = normalize_database_url(NEON)
    assert out == "postgresql+asyncpg://owner:s3cret@ep-cool-sky-123456.us-east-2.aws.neon.tech/neondb?ssl=require"


def test_postgres_scheme_and_plain_urls():
    assert normalize_database_url("postgres://u:p@h/db").startswith("postgresql+asyncpg://u:p@h/db")
    assert normalize_database_url("postgresql+asyncpg://u:p@localhost:5432/db") == "postgresql+asyncpg://u:p@localhost:5432/db"
    assert normalize_database_url("sqlite+aiosqlite:///./dev.db") == "sqlite+aiosqlite:///./dev.db"


def test_password_with_special_characters_survives():
    out = normalize_database_url("postgresql://u:p%40ss%2Fword@h/db?sslmode=require")
    assert "u:p%40ss%2Fword@h" in out and out.endswith("ssl=require")


def test_pooled_endpoint_is_detected():
    assert is_pooled("postgresql+asyncpg://u:p@ep-cool-sky-123456-pooler.us-east-2.aws.neon.tech/db")
    assert not is_pooled("postgresql+asyncpg://u:p@ep-cool-sky-123456.us-east-2.aws.neon.tech/db")
