"""News source providers. Add a provider by subclassing NewsProvider and registering it in get_provider()."""
import calendar
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone

import feedparser
import httpx

from app.core.config import get_settings
from app.models.article import NewsSource
from app.news.dedup import normalize_text

logger = logging.getLogger(__name__)

_IMG = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)
MAX_EXCERPT = 2000  # we store excerpts and link out; never full republication


@dataclass
class RawArticle:
    title: str
    url: str
    source_name: str
    published_at: datetime
    description: str | None = None
    content: str | None = None
    source_url: str | None = None
    author: str | None = None
    image_url: str | None = None
    category: str | None = None


class NewsProvider(ABC):
    @abstractmethod
    async def fetch(self, source: NewsSource) -> list[RawArticle]: ...


def _entry_time(entry) -> datetime:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc)
    return datetime.now(timezone.utc)


def _entry_image(entry) -> str | None:
    for key in ("media_content", "media_thumbnail"):
        for m in entry.get(key, []) or []:
            if m.get("url"):
                return m["url"]
    for link in entry.get("links", []) or []:
        if link.get("rel") == "enclosure" and str(link.get("type", "")).startswith("image"):
            return link.get("href")
    m = _IMG.search(entry.get("summary", "") or "")
    return m.group(1) if m else None


class RSSProvider(NewsProvider):
    async def fetch(self, source: NewsSource) -> list[RawArticle]:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers={"User-Agent": "News4meBot/1.0"}) as client:
            resp = await client.get(source.url)
            resp.raise_for_status()
        feed = feedparser.parse(resp.content)
        out: list[RawArticle] = []
        for e in feed.entries:
            title, link = normalize_text(e.get("title", "")), e.get("link")
            if not title or not link:
                continue
            body = normalize_text(e.get("summary", ""))
            full = normalize_text((e.get("content") or [{}])[0].get("value", ""))
            out.append(
                RawArticle(
                    title=title, url=link, source_name=source.name, source_url=feed.feed.get("link"),
                    published_at=_entry_time(e), description=body[:MAX_EXCERPT] or None,
                    content=full[:MAX_EXCERPT] or None, author=e.get("author"), image_url=_entry_image(e),
                    category=source.category,
                )
            )
        return out


class NewsAPIProvider(NewsProvider):
    """newsapi.org-compatible endpoint. The source url holds the full query URL."""

    async def fetch(self, source: NewsSource) -> list[RawArticle]:
        key = get_settings().news_api_key
        if not key:
            raise RuntimeError("NEWS_API_KEY is not configured")
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(source.url, headers={"X-Api-Key": key})
            resp.raise_for_status()
        out: list[RawArticle] = []
        for a in resp.json().get("articles", []):
            if not a.get("title") or not a.get("url") or a["title"] == "[Removed]":
                continue
            published = datetime.fromisoformat(a["publishedAt"].replace("Z", "+00:00")) if a.get("publishedAt") else datetime.now(timezone.utc)
            out.append(
                RawArticle(
                    title=normalize_text(a["title"]), url=a["url"], source_name=(a.get("source") or {}).get("name") or source.name,
                    published_at=published, description=normalize_text(a.get("description") or "")[:MAX_EXCERPT] or None,
                    content=normalize_text(a.get("content") or "")[:MAX_EXCERPT] or None, author=a.get("author"),
                    image_url=a.get("urlToImage"), category=source.category,
                )
            )
        return out


class MockProvider(NewsProvider):
    async def fetch(self, source: NewsSource) -> list[RawArticle]:
        from app.news.sample_data import sample_articles

        return sample_articles()


def get_provider(source: NewsSource) -> NewsProvider:
    if get_settings().use_mock_news:
        return MockProvider()
    return NewsAPIProvider() if source.kind == "newsapi" else RSSProvider()
