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
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        response = client.post(
            "/api/chat",
            json={"message": "What does it cost?"},
            headers={"X-CSRF-Token": csrf_token},
        )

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
        client.get("/")
        client.cookies.set("ai_support_session", "server-issued-session")
        csrf_token = client.cookies.get("ai_support_csrf")
        response = client.post(
            "/api/chat",
            json={"message": "Continue"},
            headers={"X-CSRF-Token": csrf_token},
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
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        client.cookies.set("ai_support_session", "session-id")
        response = client.post(
            "/api/chat",
            json={"message": "Question"},
            headers={"X-CSRF-Token": csrf_token},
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
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        headers = {"X-CSRF-Token": csrf_token}
        limited = client.post("/api/chat", json={"message": "Hello"}, headers=headers)
    assert limited.status_code == 429
    create_rag.assert_not_called()

    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock, side_effect=RedisError("redis offline")),
        patch("app.main.create_rag_service") as create_rag,
        TestClient(app) as client,
    ):
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        unavailable = client.post(
            "/api/chat",
            json={"message": "Hello"},
            headers={"X-CSRF-Token": csrf_token},
        )
    assert unavailable.status_code == 503
    create_rag.assert_not_called()


def test_chat_rejects_missing_or_invalid_csrf_token() -> None:
    with TestClient(app) as client:
        client.get("/")
        response = client.post("/api/chat", json={"message": "Hello"})

    assert response.status_code == 403


def test_reset_chat_deletes_redis_history_and_rotates_csrf_cookie() -> None:
    with (
        patch("app.main.redis_client.delete", new_callable=AsyncMock, return_value=1) as delete_session,
        TestClient(app) as client,
    ):
        client.get("/")
        old_csrf = client.cookies.get("ai_support_csrf")
        client.cookies.set("ai_support_session", "active-session")
        response = client.post(
            "/api/chat/reset",
            headers={"X-CSRF-Token": old_csrf},
        )

    assert response.status_code == 200
    assert response.json() == {"status": "reset"}
    delete_session.assert_awaited_once_with("chat:session:active-session")
    cookies = response.headers.get_list("set-cookie")
    assert any("Max-Age=0" in cookie and "ai_support_session=" in cookie for cookie in cookies)
    assert any("ai_support_csrf=" in cookie and "Max-Age=0" not in cookie for cookie in cookies)


def test_stream_chat_returns_sse_and_saves_completed_answer() -> None:
    session_service = FakeSessionService()
    rag = FakeRagService()
    rag.prepare_messages_with_sources = AsyncMock(
        return_value=([{"role": "system", "content": "rules"}], ["faq.md"])
    )

    async def token_stream(*_args, **_kwargs):
        yield "Hello"
        yield " world"

    rag.stream_answer = token_stream
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_rag_service", return_value=rag),
        TestClient(app) as client,
    ):
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        response = client.post(
            "/api/chat/stream",
            json={"message": "Question"},
            headers={"X-CSRF-Token": csrf_token},
        )

    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    assert 'data: {"text": "Hello"}' in response.text
    assert 'data: {"text": " world"}' in response.text
    assert "event: done" in response.text
    session_service.append_exchange.assert_awaited_once()
    rag.aclose.assert_awaited_once()
