import asyncio
import json
import logging
import re

import httpx

from app.ai.base import AIProviderError, LLMProvider
from app.core.logging import log_event

logger = logging.getLogger(__name__)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_object(text: str) -> dict:
    """Tolerant JSON extraction: strips code fences and surrounding prose."""
    cleaned = _FENCE.sub("", text.strip())
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise AIProviderError("LLM response contained no JSON object")
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AIProviderError("LLM response was not valid JSON") from exc
    if not isinstance(data, dict):
        raise AIProviderError("LLM JSON root must be an object")
    return data


async def _post_with_retry(url: str, headers: dict, payload: dict, timeout: float, attempts: int = 3) -> dict:
    last: Exception | None = None
    async with httpx.AsyncClient(timeout=timeout) as client:
        for attempt in range(attempts):
            try:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise AIProviderError(f"provider returned {resp.status_code}")
                resp.raise_for_status()
                return resp.json()
            except (httpx.HTTPError, AIProviderError) as exc:
                last = exc
                if attempt < attempts - 1:
                    await asyncio.sleep(0.8 * (2**attempt))
    raise AIProviderError(f"request failed: {type(last).__name__}") from last


class MockLLM(LLMProvider):
    """No model configured. Services see is_mock and use extractive (non-generative) fallbacks."""

    name = "mock"
    is_mock = True

    async def generate_json(self, system: str, user: str, *, max_tokens: int = 2500) -> dict:
        raise AIProviderError("no LLM provider configured")


class OpenAICompatibleLLM(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, base_url: str = "", timeout: float = 45.0):
        self.api_key, self.model, self.timeout = api_key, model or "gpt-4o-mini", timeout
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")

    async def generate_json(self, system: str, user: str, *, max_tokens: int = 2500) -> dict:
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        try:
            data = await _post_with_retry(
                f"{self.base_url}/chat/completions", {"Authorization": f"Bearer {self.api_key}"}, payload, self.timeout
            )
            return parse_json_object(data["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError("unexpected LLM response shape") from exc
        except AIProviderError as exc:
            log_event(logger, "llm_request_failed", logging.WARNING, provider=self.name, error=str(exc))
            raise


class AnthropicLLM(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str, base_url: str = "", timeout: float = 45.0):
        self.api_key, self.model, self.timeout = api_key, model or "claude-sonnet-5-5", timeout
        self.base_url = (base_url or "https://api.anthropic.com").rstrip("/")

    async def generate_json(self, system: str, user: str, *, max_tokens: int = 2500) -> dict:
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "system": system + "\n\nRespond with a single JSON object and nothing else.",
            "messages": [{"role": "user", "content": user}],
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
        try:
            data = await _post_with_retry(f"{self.base_url}/v1/messages", headers, payload, self.timeout)
            text = "".join(block.get("text", "") for block in data["content"] if block.get("type") == "text")
            return parse_json_object(text)
        except (KeyError, TypeError) as exc:
            raise AIProviderError("unexpected LLM response shape") from exc
        except AIProviderError as exc:
            log_event(logger, "llm_request_failed", logging.WARNING, provider=self.name, error=str(exc))
            raise
