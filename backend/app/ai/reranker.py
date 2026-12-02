import math
from collections import Counter

from app.ai.base import AIProviderError, RerankerProvider
from app.ai.embeddings import tokenize
from app.ai.llm import _post_with_retry


class NoReranker(RerankerProvider):
    name = "none"

    async def rerank(self, query: str, documents: list[str]) -> list[float]:
        return [0.0] * len(documents)


class HeuristicReranker(RerankerProvider):
    """BM25-style lexical relevance between the user's interest query and each document.

    Complements dense retrieval: catches exact-term matches that embeddings blur.
    """

    name = "heuristic"

    async def rerank(self, query: str, documents: list[str]) -> list[float]:
        q_terms = set(tokenize(query))
        if not q_terms or not documents:
            return [0.0] * len(documents)
        doc_tokens = [tokenize(d) for d in documents]
        n = len(documents)
        df = Counter(t for toks in doc_tokens for t in set(toks) if t in q_terms)
        avg_len = (sum(len(t) for t in doc_tokens) / n) or 1.0
        raw: list[float] = []
        for toks in doc_tokens:
            tf = Counter(toks)
            score = 0.0
            for term in q_terms:
                if tf[term] == 0:
                    continue
                idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
                score += idf * (tf[term] * 2.2) / (tf[term] + 1.2 * (0.25 + 0.75 * len(toks) / avg_len))
            raw.append(score)
        top = max(raw) or 1.0
        return [r / top for r in raw]


class HTTPReranker(RerankerProvider):
    """Cohere/Jina/Voyage-style `/rerank` endpoint."""

    name = "http"

    def __init__(self, base_url: str, api_key: str, model: str, timeout: float = 20.0):
        self.base_url, self.api_key, self.model, self.timeout = base_url.rstrip("/"), api_key, model, timeout

    async def rerank(self, query: str, documents: list[str]) -> list[float]:
        payload = {"model": self.model, "query": query, "documents": documents, "top_n": len(documents)}
        data = await _post_with_retry(
            f"{self.base_url}/rerank", {"Authorization": f"Bearer {self.api_key}"}, payload, self.timeout
        )
        try:
            scores = [0.0] * len(documents)
            for r in data["results"]:
                scores[r["index"]] = float(r["relevance_score"])
            return scores
        except (KeyError, TypeError, IndexError) as exc:
            raise AIProviderError("unexpected rerank response shape") from exc
