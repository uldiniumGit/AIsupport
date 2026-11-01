from collections.abc import Sequence
from math import isfinite
from typing import Any
import json

import httpx
from pydantic import SecretStr


OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class OpenRouterError(RuntimeError):
    """Raised for provider errors or malformed OpenRouter responses."""


class OpenRouterConfigurationError(RuntimeError):
    """Raised when a required OpenRouter setting is missing."""


class OpenRouterService:
    def __init__(
        self,
        api_key: SecretStr,
        embedding_model: str,
        *,
        timeout_seconds: float = 30,
        http_referer: str = "",
        app_title: str = "AI Support",
        client: httpx.AsyncClient | None = None,
        chat_model: str = "",
        stream_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._embedding_model = embedding_model
        self._chat_model = chat_model
        self._timeout_seconds = timeout_seconds
        self._http_referer = http_referer
        self._app_title = app_title
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)
        self._owns_client = client is None
        self._stream_client = stream_client or self._client
        self._owns_stream_client = stream_client is not None

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()
        if self._owns_stream_client:
            await self._stream_client.aclose()

    def _headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self._api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "X-Title": self._app_title,
        }
        if self._http_referer:
            headers["HTTP-Referer"] = self._http_referer
        return headers

    async def create_embeddings(self, texts: Sequence[str]) -> list[list[float]]:
        if not self._api_key.get_secret_value():
            raise OpenRouterConfigurationError("OPENROUTER_API_KEY is not configured")
        if not self._embedding_model:
            raise OpenRouterConfigurationError("OPENROUTER_EMBEDDING_MODEL is not configured")
        if not texts or any(not text.strip() for text in texts):
            raise ValueError("Embedding input must contain non-empty texts")

        payload: dict[str, Any] = {"model": self._embedding_model, "input": list(texts)}
        try:
            response = await self._client.post(
                f"{OPENROUTER_BASE_URL}/embeddings",
                headers=self._headers(),
                json=payload,
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
            body = response.json()
            data = body.get("data") if isinstance(body, dict) else None
            if not isinstance(data, list) or len(data) != len(texts):
                raise OpenRouterError("OpenRouter returned an invalid embeddings response")
            ordered: list[list[float] | None] = [None] * len(texts)
            for item in data:
                if not isinstance(item, dict):
                    raise OpenRouterError("OpenRouter returned an invalid embedding item")
                index = item.get("index")
                vector = item.get("embedding")
                if not isinstance(index, int) or index < 0 or index >= len(texts):
                    raise OpenRouterError("OpenRouter returned an invalid embedding index")
                if ordered[index] is not None or not isinstance(vector, list) or not vector:
                    raise OpenRouterError("OpenRouter returned an invalid embedding vector")
                if any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not isfinite(value)
                    for value in vector
                ):
                    raise OpenRouterError("OpenRouter returned an invalid numeric embedding vector")
                ordered[index] = [float(value) for value in vector]
            if any(vector is None for vector in ordered):
                raise OpenRouterError("OpenRouter omitted an embedding")
            dimensions = {len(vector) for vector in ordered if vector is not None}
            if len(dimensions) != 1:
                raise OpenRouterError("OpenRouter returned inconsistent embedding dimensions")
            return [vector for vector in ordered if vector is not None]
        except httpx.HTTPError as exc:
            raise OpenRouterError(f"OpenRouter embeddings request failed: {type(exc).__name__}") from exc
        except (ValueError, TypeError) as exc:
            raise OpenRouterError("OpenRouter returned malformed JSON") from exc

    async def create_chat_completion(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_tokens: int,
        temperature: float,
    ) -> str:
        if not self._api_key.get_secret_value():
            raise OpenRouterConfigurationError("OPENROUTER_API_KEY is not configured")
        if not self._chat_model:
            raise OpenRouterConfigurationError("OPENROUTER_CHAT_MODEL is not configured")
        if not messages or any(not item.get("content", "").strip() for item in messages):
            raise ValueError("Chat messages must contain non-empty content")

        try:
            response = await self._client.post(
                f"{OPENROUTER_BASE_URL}/chat/completions",
                headers=self._headers(),
                json={
                    "model": self._chat_model,
                    "messages": list(messages),
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                    "stream": False,
                },
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
            body = response.json()
            choices = body.get("choices") if isinstance(body, dict) else None
            if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                raise OpenRouterError("OpenRouter returned an invalid chat response")
            message = choices[0].get("message")
            content = message.get("content") if isinstance(message, dict) else None
            if not isinstance(content, str) or not content.strip():
                raise OpenRouterError("OpenRouter returned an empty chat response")
            return content.strip()
        except httpx.HTTPError as exc:
            raise OpenRouterError(f"OpenRouter chat request failed: {type(exc).__name__}") from exc
        except (ValueError, TypeError) as exc:
            raise OpenRouterError("OpenRouter returned malformed chat JSON") from exc

    async def stream_chat_completion(
        self,
        messages: Sequence[dict[str, str]],
        *,
        max_tokens: int,
        temperature: float,
    ):
        if not self._api_key.get_secret_value():
            raise OpenRouterConfigurationError("OPENROUTER_API_KEY is not configured")
        if not self._chat_model:
            raise OpenRouterConfigurationError("OPENROUTER_CHAT_MODEL is not configured")

        payload = {
            "model": self._chat_model,
            "messages": list(messages),
            "max_tokens": max_tokens,
            "temperature": temperature,
            "stream": True,
        }
        try:
            async with self._stream_client.stream(
                "POST",
                f"{OPENROUTER_BASE_URL}/chat/completions",
                headers=self._headers(),
                json=payload,
                timeout=self._timeout_seconds,
            ) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    try:
                        event = json.loads(data)
                    except json.JSONDecodeError as exc:
                        raise OpenRouterError("OpenRouter returned malformed SSE data") from exc
                    if isinstance(event, dict) and event.get("error"):
                        raise OpenRouterError("OpenRouter returned a streaming error")
                    choices = event.get("choices") if isinstance(event, dict) else None
                    if not isinstance(choices, list) or not choices:
                        continue
                    delta = choices[0].get("delta", {}) if isinstance(choices[0], dict) else {}
                    content = delta.get("content") if isinstance(delta, dict) else None
                    if isinstance(content, str) and content:
                        yield content
        except httpx.HTTPError as exc:
            raise OpenRouterError(f"OpenRouter streaming request failed: {type(exc).__name__}") from exc
