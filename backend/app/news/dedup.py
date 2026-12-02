"""Duplicate detection helpers: URL normalisation, content hashing, title similarity."""
import hashlib
import re
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.ai.embeddings import tokenize

_TRACKING = re.compile(r"^(utm_|fbclid|gclid|mc_|ref$|ref_)", re.IGNORECASE)


def normalize_url(url: str) -> str:
    parts = urlsplit(url.strip())
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)])
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, query, ""))


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text or "")).strip()


def content_hash(title: str, description: str | None) -> str:
    base = " ".join(tokenize(f"{title} {description or ''}"))
    return hashlib.sha256(base.encode()).hexdigest()


def title_similarity(a: str, b: str) -> float:
    ta, tb = tokenize(a), tokenize(b)
    if not ta or not tb:
        return 0.0
    sa, sb = set(ta), set(tb)
    jaccard = len(sa & sb) / len(sa | sb)
    seq = SequenceMatcher(None, " ".join(ta), " ".join(tb)).ratio()
    return max(jaccard, seq)


def is_same_story(title_a: str, title_b: str, semantic: float, semantic_threshold: float, title_threshold: float) -> bool:
    return semantic >= semantic_threshold or title_similarity(title_a, title_b) >= title_threshold
