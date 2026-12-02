"""Provider interfaces. The rest of the app only ever talks to these."""
from abc import ABC, abstractmethod


class AIProviderError(Exception):
    """Raised for any provider failure; callers degrade gracefully."""


class LLMProvider(ABC):
    name: str = "base"
    is_mock: bool = False

    @abstractmethod
    async def generate_json(self, system: str, user: str, *, max_tokens: int = 2500) -> dict:
        """Return a parsed JSON object. Raise AIProviderError on failure."""


class EmbeddingProvider(ABC):
    name: str = "base"
    model: str = ""
    dim: int = 0
    # Similarity cut-offs are model-specific; override with SEMANTIC_MIN_SCORE / STORY_SIMILARITY_MIN.
    min_similarity: float = 0.25  # below this a vector hit is not considered relevant
    story_similarity: float = 0.55  # at/above this two articles are about the same ongoing story
    duplicate_similarity: float = 0.88  # at/above this two articles are the same report (rewrites)

    @abstractmethod
    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one L2-normalised vector per input text."""

    async def embed_one(self, text: str) -> list[float]:
        return (await self.embed([text]))[0]


class RerankerProvider(ABC):
    name: str = "base"

    @abstractmethod
    async def rerank(self, query: str, documents: list[str]) -> list[float]:
        """Return a relevance score in [0, 1] for each document, same order."""
