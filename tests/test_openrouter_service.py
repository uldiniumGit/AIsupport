import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from app.services.openrouter_service import OpenRouterError, OpenRouterService
from app.services.openrouter_service import OpenRouterConfigurationError


def make_service(response: httpx.Response) -> tuple[OpenRouterService, AsyncMock]:
    client = AsyncMock()
    client.post = AsyncMock(return_value=response)
    service = OpenRouterService(
        SecretStr("test-key"),
        "embedding/test-model",
        timeout_seconds=4,
        http_referer="https://example.test",
        client=client,
    )
    return service, client


def response_with_json(status: int, body: object) -> httpx.Response:
    return httpx.Response(
        status,
        json=body,
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/embeddings"),
    )


def test_openrouter_embeddings_validates_dimensions_orders_results_and_sets_timeout() -> None:
    service, client = make_service(
        response_with_json(
            200,
            {
                "data": [
                    {"index": 1, "embedding": [0.3, 0.4]},
                    {"index": 0, "embedding": [0.1, 0.2]},
                ]
            },
        )
    )

    vectors = asyncio.run(service.create_embeddings(["first", "second"]))

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]
    call = client.post.await_args
    assert call.args[0].endswith("/embeddings")
    assert call.kwargs["timeout"] == 4
    assert call.kwargs["headers"]["Authorization"] == "Bearer test-key"
    assert call.kwargs["headers"]["HTTP-Referer"] == "https://example.test"
    assert call.kwargs["json"]["model"] == "embedding/test-model"


@pytest.mark.parametrize(
    "body",
    [
        {"data": []},
        {"data": [{"index": 0, "embedding": []}]},
        {"data": [{"index": 0, "embedding": ["bad"]}]},
        {"data": [{"index": 3, "embedding": [0.1]}]},
    ],
)
def test_openrouter_embeddings_rejects_malformed_responses(body: object) -> None:
    service, _ = make_service(response_with_json(200, body))

    with pytest.raises(OpenRouterError):
        asyncio.run(service.create_embeddings(["query"]))


def test_openrouter_embeddings_hides_provider_error_body() -> None:
    response = httpx.Response(
        429,
        text=json.dumps({"error": {"message": "provider details"}}),
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/embeddings"),
    )
    service, _ = make_service(response)

    with pytest.raises(OpenRouterError, match="HTTPStatusError") as exc_info:
        asyncio.run(service.create_embeddings(["query"]))
    assert "provider details" not in str(exc_info.value)


def test_openrouter_embeddings_rejects_inconsistent_dimensions() -> None:
    service, _ = make_service(
        response_with_json(
            200,
            {
                "data": [
                    {"index": 0, "embedding": [0.1]},
                    {"index": 1, "embedding": [0.1, 0.2]},
                ]
            },
        )
    )

    with pytest.raises(OpenRouterError, match="inconsistent"):
        asyncio.run(service.create_embeddings(["one", "two"]))


def test_openrouter_embeddings_rejects_non_finite_values() -> None:
    service, client = make_service(response_with_json(200, {"data": []}))
    response = httpx.Response(
        200,
        content=b'{"data":[{"index":0,"embedding":[NaN]}]}',
        headers={"content-type": "application/json"},
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/embeddings"),
    )
    client.post = AsyncMock(return_value=response)

    with pytest.raises(OpenRouterError, match="invalid numeric"):
        asyncio.run(service.create_embeddings(["query"]))


def test_openrouter_embeddings_rejects_empty_input_without_request() -> None:
    service, client = make_service(response_with_json(200, {"data": []}))

    with pytest.raises(ValueError, match="non-empty"):
        asyncio.run(service.create_embeddings([" "]))
    client.post.assert_not_awaited()


def test_openrouter_chat_completion_uses_configured_model_and_returns_content() -> None:
    service, client = make_service(
        response_with_json(
            200,
            {"choices": [{"message": {"content": "  A safe answer.  "}}]},
        )
    )
    service._chat_model = "chat/model"

    answer = asyncio.run(
        service.create_chat_completion(
            [{"role": "system", "content": "Rules"}, {"role": "user", "content": "Hello"}],
            max_tokens=200,
            temperature=0.2,
        )
    )

    assert answer == "A safe answer."
    call = client.post.await_args
    assert call.args[0].endswith("/chat/completions")
    assert call.kwargs["json"]["model"] == "chat/model"
    assert call.kwargs["json"]["stream"] is False
    assert call.kwargs["json"]["max_tokens"] == 200


def test_openrouter_chat_completion_rejects_missing_model() -> None:
    service, client = make_service(response_with_json(200, {"choices": []}))

    with pytest.raises(OpenRouterConfigurationError, match="OPENROUTER_CHAT_MODEL"):
        asyncio.run(
            service.create_chat_completion(
                [{"role": "user", "content": "Hello"}],
                max_tokens=100,
                temperature=0.1,
            )
        )
    client.post.assert_not_awaited()


def test_openrouter_streaming_parses_tokens_and_done_marker() -> None:
    class FakeStreamResponse:
        def __init__(self):
            self.lines = [
                'data: {"choices":[{"delta":{"content":"Hello"}}]}',
                'data: {"choices":[{"delta":{"content":" world"}}]}',
                "data: [DONE]",
            ]

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            for line in self.lines:
                yield line

    class FakeClient:
        def stream(self, *args, **kwargs):
            return FakeStreamResponse()

    service = OpenRouterService(
        SecretStr("test-key"),
        "embedding/test-model",
        chat_model="chat/model",
        client=FakeClient(),
    )

    async def collect():
        return [
            token
            async for token in service.stream_chat_completion(
                [{"role": "user", "content": "Hi"}],
                max_tokens=100,
                temperature=0.1,
            )
        ]

    assert asyncio.run(collect()) == ["Hello", " world"]
