import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from app.services.openrouter_service import OpenRouterError, OpenRouterService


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


def test_openrouter_embeddings_rejects_empty_input_without_request() -> None:
    service, client = make_service(response_with_json(200, {"data": []}))

    with pytest.raises(ValueError, match="non-empty"):
        asyncio.run(service.create_embeddings([" "]))
    client.post.assert_not_awaited()
