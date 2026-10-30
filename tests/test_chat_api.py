from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from redis.exceptions import RedisError

from app.main import app
from app.services.rate_limit_service import RateLimitExceeded


class FakeSessionService:
    def __init__(self, history=None) -> None:
        self.history = history or []
        self.get_history = AsyncMock(return_value=self.history)
        self.append_exchange = AsyncMock(return_value=self.history)


class FakeRagService:
    def __init__(self, answer="Answer", sources=None) -> None:
        self.answer = AsyncMock(return_value=(answer, sources or []))
        self.aclose = AsyncMock()


def test_chat_returns_answer_sources_and_sets_server_generated_cookie() -> None:
    session_service = FakeSessionService()
    rag = FakeRagService("Starting estimate is from $500", ["products.md"])
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_rag_service", return_value=rag),
        TestClient(app) as client,
    ):
        response = client.post("/api/chat", json={"message": "What does it cost?"})

    assert response.status_code == 200
    assert response.json() == {
        "answer": "Starting estimate is from $500",
        "sources": ["products.md"],
    }
    assert "ai_support_session=" in response.headers["set-cookie"]
    session_service.append_exchange.assert_awaited_once_with(
        session_service.get_history.await_args.args[0],
        [],
        "What does it cost?",
        "Starting estimate is from $500",
    )
    rag.aclose.assert_awaited_once()


def test_chat_uses_existing_cookie_and_history() -> None:
    history = [{"role": "user", "content": "Previous question"}, {"role": "assistant", "content": "Previous answer"}]
    session_service = FakeSessionService(history)
    rag = FakeRagService("Answer", [])
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_rag_service", return_value=rag),
        TestClient(app) as client,
    ):
        client.cookies.set("ai_support_session", "server-issued-session")
        response = client.post(
            "/api/chat",
            json={"message": "Continue"},
        )

    assert response.status_code == 200
    assert "set-cookie" not in response.headers
    rag.answer.assert_awaited_once_with(
        "Continue",
        history,
        max_tokens=700,
        temperature=0.2,
    )
    session_service.get_history.assert_awaited_once_with("server-issued-session")


def test_chat_does_not_save_history_when_provider_fails() -> None:
    session_service = FakeSessionService()
    rag = FakeRagService()
    rag.answer.side_effect = RuntimeError("sensitive internal details")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_rag_service", return_value=rag),
        TestClient(app) as client,
    ):
        client.cookies.set("ai_support_session", "session-id")
        response = client.post(
            "/api/chat",
            json={"message": "Question"},
        )

    assert response.status_code == 503
    assert "sensitive internal details" not in response.text
    session_service.append_exchange.assert_not_awaited()
    rag.aclose.assert_awaited_once()


def test_chat_rate_limit_and_redis_fail_closed() -> None:
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock, side_effect=RateLimitExceeded),
        patch("app.main.create_rag_service") as create_rag,
        TestClient(app) as client,
    ):
        limited = client.post("/api/chat", json={"message": "Hello"})
    assert limited.status_code == 429
    create_rag.assert_not_called()

    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock, side_effect=RedisError("redis offline")),
        patch("app.main.create_rag_service") as create_rag,
        TestClient(app) as client,
    ):
        unavailable = client.post("/api/chat", json={"message": "Hello"})
    assert unavailable.status_code == 503
    create_rag.assert_not_called()
