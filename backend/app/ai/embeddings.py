import hashlib
import logging
import math
import re

from app.ai.base import AIProviderError, EmbeddingProvider
from app.ai.llm import _post_with_retry

logger = logging.getLogger(__name__)

STOPWORDS = frozenset(
    "a an and are as at be but by for from has have he her his i in is it its of on or our she that the their them "
    "they this to was we were what when where which who will with you your not no more new after about over says said "
    "also than into can could would out up all one two".split()
)
_TOKEN = re.compile(r"[a-z0-9][a-z0-9\-']+")


def tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOPWORDS and len(t) > 1]


def normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]


class HashingEmbeddings(EmbeddingProvider):
    """Deterministic offline embeddings (signed feature hashing over unigrams + bigrams).

    Lexical rather than truly semantic, but good enough for development, tests and
    demos without an API key. Use a real model in production (EMBEDDING_PROVIDER=openai).
    """

    name = "mock"
    min_similarity = 0.10
    story_similarity = 0.28
    duplicate_similarity = 0.55

    def __init__(self, dim: int):
        self.dim = dim
        self.model = f"hashing-{dim}"

    def _vec(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = tokenize(text)
        feats = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "big")
            vec[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        return normalize(vec)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]


class OpenAICompatibleEmbeddings(EmbeddingProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, dim: int, base_url: str = "", timeout: float = 30.0):
        self.api_key, self.dim, self.timeout = api_key, dim, timeout
        self.model = model or "text-embedding-3-small"
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")

    async def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), 64):
            batch = [t[:8000] or " " for t in texts[i : i + 64]]
            payload: dict = {"model": self.model, "input": batch}
            if "api.openai.com" in self.base_url and self.model.startswith("text-embedding-3"):
                payload["dimensions"] = self.dim
            data = await _post_with_retry(
                f"{self.base_url}/embeddings", {"Authorization": f"Bearer {self.api_key}"}, payload, self.timeout
            )
            try:
                vectors = [d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])]
            except (KeyError, TypeError) as exc:
                raise AIProviderError("unexpected embedding response shape") from exc
            if any(len(v) != self.dim for v in vectors):
                raise AIProviderError(f"embedding dimension mismatch (expected {self.dim}); set EMBEDDING_DIM")
            out.extend(normalize(v) for v in vectors)
        return out


def cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity; vectors are normally already normalised."""
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def mean_vector(vectors: list[list[float]], weights: list[float] | None = None) -> list[float] | None:
    if not vectors:
        return None
    weights = weights or [1.0] * len(vectors)
    total = sum(weights) or 1.0
    dim = len(vectors[0])
    acc = [0.0] * dim
    for v, w in zip(vectors, weights):
        for i in range(dim):
            acc[i] += v[i] * w
    return normalize([x / total for x in acc])

