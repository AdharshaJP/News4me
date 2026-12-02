"""Single place where configured providers are constructed. Swap providers via env only."""
from functools import lru_cache

from app.ai.base import EmbeddingProvider, LLMProvider, RerankerProvider
from app.ai.embeddings import HashingEmbeddings, OpenAICompatibleEmbeddings
from app.ai.llm import AnthropicLLM, MockLLM, OpenAICompatibleLLM
from app.ai.reranker import HeuristicReranker, HTTPReranker, NoReranker
from app.core.config import get_settings


@lru_cache
def get_llm() -> LLMProvider:
    s = get_settings()
    if s.llm_provider == "openai" and s.llm_api_key:
        return OpenAICompatibleLLM(s.llm_api_key, s.llm_model, s.llm_base_url, s.llm_timeout_seconds)
    if s.llm_provider == "anthropic" and s.llm_api_key:
        return AnthropicLLM(s.llm_api_key, s.llm_model, s.llm_base_url, s.llm_timeout_seconds)
    return MockLLM()


@lru_cache
def get_embedder() -> EmbeddingProvider:
    s = get_settings()
    if s.embedding_provider == "openai" and s.embedding_api_key:
        emb: EmbeddingProvider = OpenAICompatibleEmbeddings(s.embedding_api_key, s.embedding_model, s.embedding_dim, s.embedding_base_url)
    else:
        emb = HashingEmbeddings(s.embedding_dim)
    if s.semantic_min_score:
        emb.min_similarity = s.semantic_min_score
    if s.story_similarity_min:
        emb.story_similarity = s.story_similarity_min
    if s.duplicate_semantic_threshold:
        emb.duplicate_similarity = s.duplicate_semantic_threshold
    return emb


@lru_cache
def get_reranker() -> RerankerProvider:
    s = get_settings()
    if s.reranker_provider == "http" and s.reranker_base_url:
        return HTTPReranker(s.reranker_base_url, s.reranker_api_key, s.reranker_model)
    if s.reranker_provider == "none":
        return NoReranker()
    return HeuristicReranker()


def reset_providers() -> None:
    get_llm.cache_clear()
    get_embedder.cache_clear()
    get_reranker.cache_clear()
