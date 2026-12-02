import os

os.environ.update(
    APP_ENV="test", RATE_LIMIT_ENABLED="false", USE_MOCK_NEWS="true", REDIS_URL="", LLM_PROVIDER="mock",
    EMBEDDING_PROVIDER="mock", EMBEDDING_DIM="384", LOG_LEVEL="WARNING",
)

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.ai.factory import reset_providers  # noqa: E402
from app.auth import mailer as mailer_mod  # noqa: E402
from app.core.cache import reset_cache  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import reset_local_limits  # noqa: E402
from app.db.session import dispose_engine, get_engine, get_sessionmaker  # noqa: E402
from app.models import Base  # noqa: E402
from app.news.ingestion import ingest_all  # noqa: E402
from app.services import translation_service  # noqa: E402


class CapturingMailer(mailer_mod.Mailer):
    outbox: list[tuple[str, str, str]] = []

    async def send(self, to, subject, body):
        self.outbox.append((to, subject, body))


@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    get_settings.cache_clear()
    reset_providers()
    reset_cache()
    reset_local_limits()
    translation_service.reset_failures()
    await dispose_engine()
    async with get_engine().begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    CapturingMailer.outbox = []
    monkeypatch.setattr("app.auth.service.get_mailer", lambda: CapturingMailer())

    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    await dispose_engine()


@pytest_asyncio.fixture
async def news(client):
    """Ingest the bundled sample wire so there is something to read."""
    async with get_sessionmaker()() as db:
        report = await ingest_all(db)
    return report


@pytest_asyncio.fixture
async def session(client):
    async with get_sessionmaker()() as db:
        yield db


async def register(client, email="reader@example.com", name="Reader", password="s3cretpass1"):
    r = await client.post("/api/auth/register", json={"name": name, "email": email, "password": password, "confirm_password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def onboard(client, headers, topics=("AI", "Technology", "Startups"), budget=10):
    r = await client.put("/api/preferences", headers=headers, json={"topics": list(topics), "reading_budget": budget, "complete_onboarding": True})
    assert r.status_code == 200, r.text
    return r.json()


async def find_article(session, title_part):
    from sqlalchemy import select

    from app.models.article import Article

    row = (await session.execute(select(Article).where(Article.title.contains(title_part)))).scalars().first()
    assert row is not None, title_part
    return row
