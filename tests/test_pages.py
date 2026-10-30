from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_home_page_renders_service_landing_page() -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert "Индивидуальная разработка AI-ботов" in response.text
    assert 'href="#contact"' in response.text
    assert 'href="#demo"' in response.text


def test_health_endpoint_reports_process_status() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_endpoint_reports_uninitialized_database() -> None:
    response = client.get("/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_create_session_sets_restricted_cookie_without_returning_id() -> None:
    response = client.get("/api/chat/session")

    assert response.status_code == 200
    assert response.json() == {"status": "created"}
    cookie = response.headers["set-cookie"]
    assert "ai_support_session=" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert "Path=/api/chat" in cookie
    assert "Secure" not in cookie


def test_chat_history_creates_cookie_when_session_is_missing() -> None:
    with (
        patch("app.main.redis_client.get", new_callable=AsyncMock, return_value=None),
        patch("app.main.redis_client.expire", new_callable=AsyncMock),
    ):
        with TestClient(app) as test_client:
            response = test_client.get("/api/chat/history")

    assert response.status_code == 200
    assert response.json() == {"history": []}
    assert "ai_support_session=" in response.headers["set-cookie"]


def test_chat_request_rejects_extra_session_or_history_fields() -> None:
    with TestClient(app) as test_client:
        response = test_client.post(
            "/api/chat",
            json={"message": "Hello", "session_id": "attacker-chosen", "history": []},
        )

    assert response.status_code == 422


def test_chat_request_rejects_empty_or_oversized_messages() -> None:
    with TestClient(app) as test_client:
        empty = test_client.post("/api/chat", json={"message": "  "})
        oversized = test_client.post("/api/chat", json={"message": "x" * 2001})

    assert empty.status_code == 422
    assert oversized.status_code == 422
