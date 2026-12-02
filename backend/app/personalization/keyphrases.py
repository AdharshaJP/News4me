"""Tiny keyphrase extractor for the "Recently explored" list (proper-noun phrases first)."""
import re
from collections import Counter

from app.ai.embeddings import tokenize

_PROPER = re.compile(r"\b([A-Z][\w\-]*(?:\s+[A-Z0-9][\w\-]*)+|[A-Z][\w\-]{3,})\b")
_GENERIC = {"The", "This", "That", "After", "Before", "With", "From", "Why", "How", "What", "New"}


def extract_keyphrases(titles: list[str], n: int = 8) -> list[str]:
    """`titles` should be ordered most-recent first; ties keep recency order."""
    counts: Counter[str] = Counter()
    order: dict[str, int] = {}
    for i, title in enumerate(titles):
        for m in _PROPER.findall(title):
            words = [w for w in m.split() if w not in _GENERIC]
            if not words:
                continue
            phrase = " ".join(words[:3])
            counts[phrase] += 1
            order.setdefault(phrase, i)
    phrases = sorted(counts, key=lambda p: (-counts[p], order[p]))
    if len(phrases) < n:  # top up with frequent plain terms
        terms = Counter(t for title in titles for t in set(tokenize(title)) if len(t) > 3)
        for term, _ in terms.most_common(n * 2):
            if not any(term in p.lower() for p in phrases):
                phrases.append(term.title())
    return phrases[:n]
