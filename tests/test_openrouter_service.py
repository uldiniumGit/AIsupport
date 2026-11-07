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
        chat_model="test/model",
        timeout_seconds=4,
        http_referer="https://example.test",
        client=client,
    )
    return service, client


def test_openrouter_chat_requests_use_chat_api_not_embeddings() -> None:
    service, client = make_service(
        response_with_json(200, {"choices": [{"message": {"content": "Answer"}}]})
    )
    service._chat_model = "chat/model"
    asyncio.run(
        service.create_chat_completion(
            [{"role": "user", "content": "Hello"}],
            max_tokens=50,
            temperature=0,
        )
    )
    assert client.post.await_args.args[0].endswith("/chat/completions")


def response_with_json(status: int, body: object) -> httpx.Response:
    return httpx.Response(
        status,
        json=body,
        request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"),
    )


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
    service._chat_model = ""
    service._chat_model = ""
    service._chat_model = ""

    with pytest.raises(OpenRouterConfigurationError, match="OPENROUTER_CHAT_MODEL"):
        asyncio.run(
            service.create_chat_completion(
                [{"role": "user", "content": "Hello"}],
                max_tokens=100,
                temperature=0.1,
            )
        )
    client.post.assert_not_awaited()


def test_openrouter_function_calling_sends_tools_and_returns_tool_calls() -> None:
    message = {
        "role": "assistant",
        "content": None,
        "tool_calls": [{
            "id": "call-1",
            "type": "function",
            "function": {"name": "find_consultation_slots", "arguments": "{}"},
        }],
    }
    service, client = make_service(
        response_with_json(200, {"choices": [{"message": message}]})
    )
    tools = [{"type": "function", "function": {"name": "find_consultation_slots"}}]

    result = asyncio.run(
        service.create_chat_completion_with_tools(
            [{"role": "system", "content": "Prompt"}, {"role": "user", "content": "Book"}],
            tools,
            max_tokens=300,
            temperature=0.2,
        )
    )

    assert result["tool_calls"][0]["function"]["name"] == "find_consultation_slots"
    payload = client.post.await_args.kwargs["json"]
    assert payload["tools"] == tools
    assert payload["tool_choice"] == "auto"
    assert payload["parallel_tool_calls"] is False


def test_openrouter_function_calling_rejects_malformed_tool_call() -> None:
    service, _ = make_service(
        response_with_json(
            200,
            {"choices": [{"message": {"role": "assistant", "tool_calls": [{"id": "call"}]}}]},
        )
    )
    with pytest.raises(OpenRouterError, match="malformed tool call"):
        asyncio.run(
            service.create_chat_completion_with_tools(
                [{"role": "user", "content": "book"}],
                [{"type": "function", "function": {"name": "test"}}],
                max_tokens=100,
                temperature=0,
            )
        )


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
