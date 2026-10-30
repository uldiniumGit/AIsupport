from collections.abc import Sequence
from typing import Any

import httpx
from pydantic import SecretStr


OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


class OpenRouterError(RuntimeError):
    """Raised for provider errors or malformed OpenRouter responses."""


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
    ) -> None:
        self._api_key = api_key
        self._embedding_model = embedding_model
        self._timeout_seconds = timeout_seconds
        self._http_referer = http_referer
        self._app_title = app_title
        self._client = client or httpx.AsyncClient(timeout=timeout_seconds)

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()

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
                if any(not isinstance(value, (int, float)) for value in vector):
                    raise OpenRouterError("OpenRouter returned a non-numeric embedding vector")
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
