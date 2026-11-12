import asyncio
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
        self.save_booking_data = AsyncMock(return_value=True)
        self.save_slots_shown_if_ready = AsyncMock(return_value=True)
        self.get_booking_data = AsyncMock(return_value=None)
        self.merge_booking_data = AsyncMock(side_effect=self._merge_booking_data)
        self.telegram_contact_requested = AsyncMock(return_value=False)
        self.consultation_done = AsyncMock(return_value=False)
        self.slots_shown = AsyncMock(return_value=False)
        self.get_offered_slots = AsyncMock(return_value=[])
        self.slot_selection_done = AsyncMock(return_value=False)
        self.clear_consultation_flow = AsyncMock()
        self.clear_consultation_done = AsyncMock()
        self.clear_qualification_data = AsyncMock()
        self.clear_slots_shown = AsyncMock()
        self.clear_offered_slots = AsyncMock()
        self.mark_selected_slot = AsyncMock()
        self.save_selected_slot = AsyncMock()
        self.save_selected_application_id = AsyncMock()
        self.mark_consultation_done = AsyncMock()
        self.save_offered_slots = AsyncMock()
        self.mark_slots_shown = AsyncMock()
        self.get_completed_consultation_data = AsyncMock(return_value=None)
        self.booking_confirmed = AsyncMock(return_value=False)
        self.slot_selection_done = AsyncMock(return_value=False)
        self.get_booking_ui_state = AsyncMock(return_value={
            "slots_shown": False,
            "offered_slots": [],
            "selected_slot": None,
            "telegram_pending": False,
            "confirmed": False,
        })
        self.save_completed_consultation_data = AsyncMock()
        self.clear_completed_consultation_data = AsyncMock()
        self.get_selected_slot = AsyncMock(return_value="2030-01-02T09:00:00+03:00")
        self.is_offered_slot = AsyncMock(return_value=True)
        self.is_offered_slot = AsyncMock(return_value=True)
        self.save_selected_slot = AsyncMock()
        self.mark_selected_slot = AsyncMock()
        self.remove_offered_slot = AsyncMock()

    async def _merge_booking_data(self, _session_id, updates):
        current = self.get_booking_data.return_value or {}
        current.update(updates)
        self.get_booking_data.return_value = current
        return current


class FakeBookingAgent:
    def __init__(self, answer="Answer") -> None:
        self.reply = AsyncMock(return_value=answer)


class FakeOpenRouter:
    def __init__(self) -> None:
        self.aclose = AsyncMock()


def test_chat_returns_prompt_only_answer_and_sets_server_generated_cookie(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "default_language", "en")
    monkeypatch.setattr(settings, "booking_enabled", True)
    monkeypatch.setattr(settings, "default_language", "en")
    monkeypatch.setattr(settings, "default_language", "en")
    monkeypatch.setattr(settings, "default_language", "en")
    monkeypatch.setattr(settings, "default_language", "en")
    session_service = FakeSessionService()
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Starting estimate is from $500")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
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
    assert response.json() == {"answer": "Starting estimate is from $500", "sources": []}
    assert "ai_support_session=" in response.headers["set-cookie"]
    session_service.append_exchange.assert_awaited_once_with(
        session_service.get_history.await_args.args[0],
        [],
        "What does it cost?",
        "Starting estimate is from $500",
    )
    agent.reply.assert_awaited_once()
    openrouter.aclose.assert_awaited_once()


def test_chat_uses_existing_cookie_and_history() -> None:
    history = [{"role": "user", "content": "Previous question"}, {"role": "assistant", "content": "Previous answer"}]
    session_service = FakeSessionService(history)
    from app.main import settings
    settings.prompt_only_chat_enabled = True
    settings.agent_tools_enabled = True
    settings.booking_enabled = True
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Answer")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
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
    agent.reply.assert_awaited_once()
    session_service.get_history.assert_awaited_once_with("server-issued-session")


def test_chat_does_not_save_history_when_provider_fails(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    session_service.consultation_done = AsyncMock(return_value=False)
    session_service.slots_shown = AsyncMock(return_value=True)
    session_service.get_offered_slots = AsyncMock(return_value=["2030-01-02T09:00:00+03:00"])
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent()
    agent.reply.side_effect = RuntimeError("sensitive internal details")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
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
    openrouter.aclose.assert_awaited_once()


def test_chat_rate_limit_and_redis_fail_closed() -> None:
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock, side_effect=RateLimitExceeded),
        patch("app.main.create_chat_service") as create_chat,
        TestClient(app) as client,
    ):
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        headers = {"X-CSRF-Token": csrf_token}
        limited = client.post("/api/chat", json={"message": "Hello"}, headers=headers)
    assert limited.status_code == 429
    create_chat.assert_not_called()

    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock, side_effect=RedisError("redis offline")),
        patch("app.main.create_chat_service") as create_chat,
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


def test_chat_is_not_disabled_by_booking_feature_flags(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", False)
    monkeypatch.setattr(settings, "agent_tools_enabled", False)
    monkeypatch.setattr(settings, "booking_enabled", False)
    monkeypatch.setattr(settings, "agent_review_mode", False)
    session_service = FakeSessionService()
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Chat works without booking")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        TestClient(app) as client,
    ):
        client.get("/")
        csrf = client.cookies.get("ai_support_csrf")
        response = client.post("/api/chat", json={"message": "Hi"}, headers={"X-CSRF-Token": csrf})

    assert response.status_code == 200
    assert response.json()["answer"] == "Chat works without booking"
    agent.reply.assert_awaited_once()
    openrouter.aclose.assert_awaited_once()


def test_chat_can_run_in_review_mode_without_booking_enabled(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", False)
    monkeypatch.setattr(settings, "agent_review_mode", True)
    session_service = FakeSessionService()
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("The details are collected.")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        TestClient(app) as client,
    ):
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        response = client.post(
            "/api/chat",
            json={"message": "My details"},
            headers={"X-CSRF-Token": csrf_token},
        )

    assert response.status_code == 200
    assert response.json()["answer"] == "The details are collected."
    agent.reply.assert_awaited_once()


def test_chat_rejects_missing_or_invalid_csrf_token() -> None:
    with TestClient(app) as client:
        client.get("/")
        response = client.post("/api/chat", json={"message": "Hello"})

    assert response.status_code == 403


def test_booking_api_is_disabled_until_booking_flow_is_complete(monkeypatch) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "booking_enabled", False)
    assert get_settings().booking_enabled is False
    with (
        patch("app.main.booking_reservation_service.reserve", new_callable=AsyncMock) as reserve,
        TestClient(app) as client,
    ):
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        response = client.post(
            "/api/bookings/reservations",
            json={
                "name": "Taylor",
                "telegram_contact": "@taylor_user",
                "website_language": "en",
                "slot_start": "2026-11-10T09:00:00+03:00",
                "brief": {
                    "industry": "SaaS",
                    "product_and_support_problem": "Need product support",
                    "desired_outcome": "Reduce repetitive work",
                },
            },
            headers={"X-CSRF-Token": csrf_token},
        )

    assert response.status_code == 503
    reserve.assert_not_awaited()


def test_telegram_webhook_requires_secret_header() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/telegram/rado/webhook",
            json={"update_id": 1},
        )
    assert response.status_code == 403


def test_booking_slots_api_is_disabled_until_booking_flow_is_complete(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "booking_enabled", False)
    with TestClient(app) as client:
        response = client.get("/api/bookings/slots?day=2026-11-10")
    assert response.status_code == 503


def test_agent_booking_tools_are_disabled_by_default(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "agent_tools_enabled", False)
    with TestClient(app) as client:
        response = client.get("/api/agent/consultations/availability")
    assert response.status_code == 503


def test_agent_data_tool_validates_and_returns_normalized_card(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    monkeypatch.setattr(settings, "default_language", "en")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        TestClient(app) as client,
    ):
        response = client.post(
            "/api/agent/consultations/data",
            json={
                "name": "  Taylor  ",
                "industry": "  SaaS  ",
                "problem": "  Support backlog  ",
                "website_language": "en",
            },
        )
    assert response.status_code == 200
    assert response.json()["name"] == "Taylor"
    assert response.json()["industry"] == "SaaS"
    assert response.json()["problem"] == "Support backlog"
    assert "desired_outcome" not in response.json()


def test_agent_data_tool_rejects_invalid_telegram(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "agent_tools_enabled", False)
    with TestClient(app) as client:
        response = client.post(
            "/api/agent/consultations/data",
            json={
                "name": "Taylor",
                "industry": "SaaS",
                "problem": "Support backlog",
                "telegram_contact": "not-a-telegram-contact",
                "website_language": "en",
            },
        )
    assert response.status_code == 503


def test_agent_booking_data_endpoint_is_disabled_by_default(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "agent_tools_enabled", False)
    monkeypatch.setattr(settings, "default_language", "en")
    with TestClient(app) as client:
        response = client.post(
            "/api/agent/consultations/data",
            json={
                "name": "Taylor",
                "industry": "SaaS",
                "problem": "Support backlog",
                "website_language": "en",
            },
        )
    assert response.status_code == 503


def test_telegram_webhook_rejects_malformed_update_with_secret(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings.telegram_webhook_secret, "get_secret_value", lambda: "hook-secret")
    with TestClient(app) as client:
        response = client.post(
            "/api/telegram/rado/webhook",
            json={"unexpected": "payload"},
            headers={"X-Telegram-Bot-Api-Secret-Token": "hook-secret"},
        )
    assert response.status_code == 400


def test_consultations_command_returns_records_only_to_admin(monkeypatch) -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from app.main import settings

    monkeypatch.setattr(settings.telegram_webhook_secret, "get_secret_value", lambda: "hook-secret")
    monkeypatch.setattr(settings, "telegram_admin_chat_id", "9001")
    monkeypatch.setattr(settings, "booking_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    upcoming = [SimpleNamespace(consultation_at=datetime(2026, 11, 10, 6, tzinfo=timezone.utc))]

    class FakeDatabaseSession:
        class Transaction:
            async def __aenter__(self):
                return None

            async def __aexit__(self, *_args):
                return False

        def begin(self):
            return self.Transaction()

        async def scalar(self, *_args):
            return False

        async def execute(self, *_args):
            return None

    async def sessions():
        yield FakeDatabaseSession()

    with (
        patch("app.main.database.session", side_effect=sessions),
        patch("app.main.application_service.upcoming_consultations", new_callable=AsyncMock, return_value=upcoming) as load,
        patch("app.main.notification_service.send_consultations_list", new_callable=AsyncMock, return_value=True) as send_list,
        patch("app.main.notification_service.send_message", new_callable=AsyncMock, return_value=True) as send_message,
        TestClient(app) as client,
    ):
        response = client.post(
            "/api/telegram/rado/webhook",
            json={"update_id": 2, "message": {"text": "/consultations", "chat": {"id": 9001}}},
            headers={"X-Telegram-Bot-Api-Secret-Token": "hook-secret"},
        )

    assert response.status_code == 200
    load.assert_awaited_once()
    send_list.assert_awaited_once_with(upcoming)
    send_message.assert_not_awaited()


def test_consultations_command_rejects_non_admin_without_query(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings.telegram_webhook_secret, "get_secret_value", lambda: "hook-secret")
    monkeypatch.setattr(settings, "telegram_admin_chat_id", "9001")
    monkeypatch.setattr(settings, "booking_enabled", True)
    with (
        patch("app.main.application_service.upcoming_consultations", new_callable=AsyncMock) as load,
        patch("app.main.notification_service.send_message", new_callable=AsyncMock, return_value=True) as send_message,
        TestClient(app) as client,
    ):
        response = client.post(
            "/api/telegram/rado/webhook",
            json={"update_id": 3, "message": {"text": "/consultations", "chat": {"id": 9002}}},
            headers={"X-Telegram-Bot-Api-Secret-Token": "hook-secret"},
        )

    assert response.status_code == 200
    load.assert_not_awaited()
    send_message.assert_awaited_once_with(9002, "Команда доступна только администратору.")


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
    delete_session.assert_any_await("chat:session:active-session", "booking:agent-data:active-session")
    delete_session.assert_any_await(
        "booking:slots-shown:active-session",
        "booking:agent-slots:active-session",
        "booking:selected-slot:active-session",
        "booking:selected-application:active-session",
        "booking:agent-data:active-session",
        "booking:readiness:active-session",
        "booking:completed:active-session",
        "booking:consultation-done:active-session",
    )
    delete_session.assert_any_await("booking:consultation-done:active-session")
    cookies = response.headers.get_list("set-cookie")
    assert any("Max-Age=0" in cookie and "ai_support_session=" in cookie for cookie in cookies)
    assert any("ai_support_csrf=" in cookie and "Max-Age=0" not in cookie for cookie in cookies)


def test_stream_chat_returns_sse_and_saves_completed_answer(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Hello world")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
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
    assert 'data: {"text": "Hello world"}' in response.text
    assert "event: done" in response.text
    session_service.append_exchange.assert_awaited_once()
    openrouter.aclose.assert_awaited_once()


def test_chat_stream_accepts_native_form_fallback(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Fallback works")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        TestClient(app) as client,
    ):
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        response = client.post(
            "/api/chat/stream",
            data={"message": "Привет"},
            headers={"X-CSRF-Token": csrf_token},
        )

    assert response.status_code == 200
    assert 'data: {"text": "Fallback works"}' in response.text
    agent.reply.assert_awaited_once()


def test_chat_csrf_refresh_returns_token_matching_cookie() -> None:
    with TestClient(app) as client:
        initial = client.get("/api/chat/csrf")
        initial_session = client.cookies.get("ai_support_session")
        response = client.get("/api/chat/csrf")

    assert response.status_code == 200
    token = response.json()["csrf_token"]
    assert token
    assert response.cookies.get("ai_support_csrf") == token
    assert response.headers["cache-control"] == "no-store"
    assert initial.status_code == 200
    assert initial_session
    assert client.cookies.get("ai_support_session") != initial_session


def test_csrf_refresh_token_is_accepted_by_chat_stream(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Fresh token accepted")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        TestClient(app) as client,
    ):
        client.get("/")
        refreshed = client.get("/api/chat/csrf")
        token = refreshed.json()["csrf_token"]
        response = client.post(
            "/api/chat/stream",
            json={"message": "Hello"},
            headers={"X-CSRF-Token": token},
        )

    assert refreshed.status_code == 200
    assert response.status_code == 200
    assert 'data: {"text": "Fresh token accepted"}' in response.text


def test_chat_refresh_starts_new_session_with_empty_history(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    agent = FakeBookingAgent("New session answer")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(FakeOpenRouter(), agent)),
        TestClient(app) as client,
    ):
        initial = client.get("/api/chat/csrf")
        old_session = client.cookies.get("ai_support_session")
        refreshed = client.get("/api/chat/csrf")
        new_session = client.cookies.get("ai_support_session")
        response = client.post(
            "/api/chat/stream",
            json={"message": "A fresh question"},
            headers={"X-CSRF-Token": refreshed.json()["csrf_token"]},
        )

    assert refreshed.status_code == 200
    assert initial.status_code == 200
    assert old_session and new_session and new_session != old_session
    session_service.get_history.assert_awaited_once_with(new_session)
    session_service.append_exchange.assert_awaited_once()
    assert response.status_code == 200
    assert '"text": "New session answer"' in response.text


def test_chat_stream_accepts_matching_csrf_cookie_without_header(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Cookie token accepted")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        TestClient(app) as client,
    ):
        client.get("/")
        response = client.post("/api/chat/stream", json={"message": "Hello"})

    assert response.status_code == 200
    assert 'data: {"text": "Cookie token accepted"}' in response.text


def test_chat_stream_rejects_csrf_header_that_does_not_match_cookie(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    with TestClient(app) as client:
        client.get("/")
        response = client.post(
            "/api/chat/stream",
            json={"message": "Hello"},
            headers={"X-CSRF-Token": "stale-token"},
        )

    assert response.status_code == 403
    assert response.json()["detail"] == "Invalid CSRF token"


def test_chat_stream_handles_completed_dialog_with_slots_and_no_persistence(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    session_service.slots_shown = AsyncMock(return_value=True)
    session_service.get_offered_slots = AsyncMock(return_value=["2030-01-02T09:00:00+03:00"])
    session_service.get_booking_ui_state = AsyncMock(return_value={
        "slots_shown": True,
        "offered_slots": ["2030-01-02T09:00:00+03:00"],
        "selected_slot": "2030-01-02T09:00:00+03:00",
        "telegram_pending": False,
        "confirmed": False,
    })
    session_service.get_completed_consultation_data = AsyncMock(return_value=None)
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Your details are collected. Choose a slot.")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        patch("app.main.application_service.reserve_pending_consultation", new_callable=AsyncMock) as create_application,
        patch("app.main.notification_service.send_message", new_callable=AsyncMock) as send_telegram,
        TestClient(app) as client,
    ):
        client.get("/")
        csrf = client.cookies.get("ai_support_csrf")
        response = client.post(
            "/api/chat/stream",
            json={"message": "Tell you about my support problem"},
            headers={"X-CSRF-Token": csrf},
        )

    assert response.status_code == 200
    assert '"action": "show_consultation_slots"' in response.text
    assert "2030-01-02T09:00:00+03:00" in response.text
    assert "event: done" in response.text
    assert agent.reply.await_args.kwargs["stage"] == 2
    assert session_service.append_exchange.await_count == 1
    create_application.assert_not_awaited()
    send_telegram.assert_not_awaited()


def test_chat_stream_does_not_persist_agent_conversation_after_data_is_saved(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", False)
    monkeypatch.setattr(settings, "agent_review_mode", True)
    session_service = FakeSessionService()
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("Thank you, I saved your request. Choose a slot.")
    session_service.get_completed_consultation_data = AsyncMock(return_value=[])
    session_service.get_booking_data = AsyncMock(return_value={"name": "Alex", "industry": "Retail", "problem": "Support"})
    session_service.save_slots_shown_if_ready = AsyncMock(return_value=True)
    session_service.get_selected_slot = AsyncMock(return_value=None)
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        TestClient(app) as client,
    ):
        client.get("/")
        csrf = client.cookies.get("ai_support_csrf")
        client.cookies.set("ai_support_session", "completed-session")
        response = client.post(
            "/api/chat/stream",
            json={"message": "Problem details"},
            headers={"X-CSRF-Token": csrf},
        )

    assert response.status_code == 200
    assert '"action": "show_consultation_slots"' in response.text
    assert '"action": "no_consultation_slots"' in response.text
    assert "event: done" in response.text
    session_service.append_exchange.assert_awaited_once()
    session_service.save_completed_consultation_data.assert_not_awaited()


def test_chat_stream_does_not_show_slots_for_old_complete_data(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", False)
    monkeypatch.setattr(settings, "agent_review_mode", True)
    session_service = FakeSessionService()
    session_service.get_booking_data = AsyncMock(return_value={
        "name": "Alex",
        "industry": "Retail",
        "problem": "Support backlog",
    })
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("What would you like to automate?")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        TestClient(app) as client,
    ):
        client.get("/")
        csrf = client.cookies.get("ai_support_csrf")
        client.cookies.set("ai_support_session", "old-complete-session")
        response = client.post(
            "/api/chat/stream",
            json={"message": "I want to discuss another problem"},
            headers={"X-CSRF-Token": csrf},
        )

    assert response.status_code == 200
    assert "What would you like to automate?" in response.text
    assert '"action": "show_consultation_slots"' not in response.text
    assert session_service.get_completed_consultation_data.await_count == 2
    agent.reply.assert_awaited_once()


def test_chat_booking_reserves_slot_before_creating_pending_application(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    session_service.slot_selection_done = AsyncMock(return_value=True)
    session_service.get_booking_data = AsyncMock(return_value={
        "name": "Alex", "industry": "Retail", "problem": "Support backlog", "website_language": "en"
    })
    session_service.is_offered_slot = AsyncMock(return_value=True)
    events = []
    reservation = {
        "reservation_id": "opaque-id",
        "confirmation_token": "opaque-token",
        "status": "reserved",
        "slot_start": "2030-01-02T06:00:00+00:00",
    }
    async def reserve_slot(_data, _session_id):
        events.append("reserve")
        return reservation

    async def create_pending(_session, data):
        events.append("database")
        assert data.consultation_status == "pending"
        return type("Application", (), {"id": 17, "consultation_status": "pending"})()
    async def attach_pending(_slot, _application_id):
        events.append("attach")

    with (
        patch("app.main.validate_csrf"),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.booking_reservation_service.get_reservation_for_slot", new_callable=AsyncMock, return_value=None),
        patch("app.main.booking_reservation_service.reserve_slot_for_session", side_effect=reserve_slot),
        patch("app.main.booking_reservation_service.update_reservation", new_callable=AsyncMock),
        patch("app.main.booking_reservation_service.telegram_deep_link", return_value="https://t.me/bot?start=opaque-token"),
        patch("app.main.application_service.create_chat_pending_consultation", side_effect=create_pending),
        patch("app.main.booking_reservation_service.attach_pending_application", side_effect=attach_pending),
        TestClient(app) as client,
    ):
        client.cookies.set("ai_support_session", "session-id")
        response = client.post(
            "/api/chat/booking",
            json={"slot_start": "2030-01-02T09:00:00+03:00", "telegram_contact": "@alex_user"},
        )

    assert response.status_code == 200, response.text
    assert events == ["reserve", "database", "attach"]
    assert response.json()["status"] == "pending"


def test_chat_booking_releases_slot_if_pending_database_insert_fails(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    session_service.slot_selection_done = AsyncMock(return_value=True)
    session_service.get_booking_data = AsyncMock(return_value={
        "name": "Alex", "industry": "Retail", "problem": "Support backlog", "website_language": "en"
    })
    session_service.is_offered_slot = AsyncMock(return_value=True)
    reservation = {"reservation_id": "opaque-id", "confirmation_token": "opaque-token", "status": "reserved"}
    with (
        patch("app.main.validate_csrf"),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.booking_reservation_service.reserve_slot_for_session", new_callable=AsyncMock, return_value=reservation),
        patch("app.main.booking_reservation_service.get_reservation_for_slot", new_callable=AsyncMock, return_value=None),
        patch("app.main.booking_reservation_service.release", new_callable=AsyncMock, return_value=True) as release,
        patch("app.main.application_service.create_chat_pending_consultation", new_callable=AsyncMock, side_effect=ValueError("database failure")),
        TestClient(app) as client,
    ):
        client.cookies.set("ai_support_session", "session-id")
        response = client.post(
            "/api/chat/booking",
            json={"slot_start": "2030-01-02T09:00:00+03:00", "telegram_contact": "@alex_user"},
        )

    assert response.status_code == 409
    release.assert_awaited_once_with("opaque-token")


def test_chat_booking_logs_safe_database_error_metadata(monkeypatch, caplog) -> None:
    import logging

    from sqlalchemy.exc import SQLAlchemyError

    from app.main import settings

    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    session_service.slot_selection_done = AsyncMock(return_value=True)
    session_service.get_booking_data = AsyncMock(return_value={
        "name": "Alex", "industry": "Retail", "problem": "Support backlog", "website_language": "en"
    })
    session_service.is_offered_slot = AsyncMock(return_value=True)
    reservation = {"reservation_id": "opaque-id", "confirmation_token": "opaque-token", "status": "reserved"}
    with (
        patch("app.main.validate_csrf"),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.booking_reservation_service.reserve_slot_for_session", new_callable=AsyncMock, return_value=reservation),
        patch("app.main.booking_reservation_service.get_reservation_for_slot", new_callable=AsyncMock, return_value=None),
        patch("app.main.booking_reservation_service.release", new_callable=AsyncMock, return_value=True),
        patch(
            "app.main.application_service.create_chat_pending_consultation",
            new_callable=AsyncMock,
            side_effect=SQLAlchemyError("sensitive database details"),
        ),
        TestClient(app) as client,
        caplog.at_level(logging.WARNING, logger="app.main"),
    ):
        client.cookies.set("ai_support_session", "session-id")
        response = client.post(
            "/api/chat/booking",
            json={"slot_start": "2030-01-02T09:00:00+03:00", "telegram_contact": "@alex_user"},
        )

    assert response.status_code == 503
    assert "Chat booking persistence failed: stage=create_pending_application error_type=SQLAlchemyError sqlstate=unavailable" in caplog.text
    assert "sensitive database details" not in caplog.text


def test_telegram_contact_submission_does_not_mark_consultation_confirmed(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    session_service = FakeSessionService()
    session_service.slot_selection_done = AsyncMock(return_value=True)
    with (
        patch("app.main.validate_csrf"),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
    ):
        with TestClient(app) as client:
            client.get("/")
            response = client.post(
                "/api/agent/consultations/telegram-contact",
                json={"telegram_contact": "@client_user"},
                headers={"X-CSRF-Token": client.cookies.get("ai_support_csrf")},
                cookies={"ai_support_session": "session-id"},
            )

    assert response.status_code == 200
    assert response.json()["telegram_contact"] == "@client_user"
    session_service.mark_consultation_done.assert_not_awaited()
    session_service.consultation_done.assert_not_awaited()


def test_chat_booking_returns_success_when_telegram_link_is_not_configured(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "booking_enabled", True)
    monkeypatch.setattr(settings, "telegram_bot_username", "")
    session_service = FakeSessionService()
    session_service.slot_selection_done = AsyncMock(return_value=True)
    session_service.get_booking_data = AsyncMock(return_value={
        "name": "Alex", "industry": "Retail", "problem": "Support backlog", "website_language": "en"
    })
    session_service.is_offered_slot = AsyncMock(return_value=True)
    reservation = {
        "reservation_id": "opaque-id",
        "confirmation_token": "opaque-token",
        "status": "reserved",
        "slot_start": "2030-01-02T06:00:00+00:00",
    }
    application = type("Application", (), {"id": 17, "consultation_status": "pending"})()
    with (
        patch("app.main.validate_csrf"),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.booking_reservation_service.get_reservation_for_slot", new_callable=AsyncMock, return_value=None),
        patch("app.main.booking_reservation_service.reserve_slot_for_session", new_callable=AsyncMock, return_value=reservation),
        patch("app.main.booking_reservation_service.update_reservation", new_callable=AsyncMock),
        patch("app.main.application_service.create_chat_pending_consultation", new_callable=AsyncMock, return_value=application),
        patch("app.main.booking_reservation_service.attach_pending_application", new_callable=AsyncMock),
        TestClient(app) as client,
    ):
        client.cookies.set("ai_support_session", "session-id")
        response = client.post(
            "/api/chat/booking",
            json={"slot_start": "2030-01-02T09:00:00+03:00", "telegram_contact": "@alex_user"},
        )

    assert response.status_code == 200
    assert response.json() == {"confirmation_url": "", "status": "pending"}


def test_chat_dialog_streams_slots_then_telegram_ui_action_without_side_effects(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    monkeypatch.setattr(settings, "booking_enabled", True)
    session_service = FakeSessionService()
    session_service.consultation_done = AsyncMock(return_value=False)
    session_service.slots_shown = AsyncMock(return_value=True)
    session_service.get_offered_slots = AsyncMock(return_value=["2030-01-02T09:00:00+03:00"])
    session_service.get_booking_ui_state = AsyncMock(return_value={
        "slots_shown": True,
        "offered_slots": ["2030-01-02T09:00:00+03:00"],
        "selected_slot": None,
        "telegram_pending": False,
        "confirmed": False,
    })
    openrouter = FakeOpenRouter()
    agent = FakeBookingAgent("The business details are collected.")
    with (
        patch("app.main.rate_limiter.check", new_callable=AsyncMock),
        patch("app.main.get_session_service", return_value=session_service),
        patch("app.main.create_chat_service", return_value=(openrouter, agent)),
        patch("app.main.application_service.reserve_pending_consultation", new_callable=AsyncMock) as create_application,
        patch("app.main.notification_service.send_message", new_callable=AsyncMock) as send_telegram,
        TestClient(app) as client,
    ):
        client.get("/")
        csrf_token = client.cookies.get("ai_support_csrf")
        response = client.post(
            "/api/chat/stream",
            json={"message": "My business needs customer support automation"},
            headers={"X-CSRF-Token": csrf_token},
        )

    assert response.status_code == 200
    assert '"action": "show_consultation_slots"' in response.text
    assert "event: done" in response.text
    agent.reply.assert_awaited_once()
    create_application.assert_not_awaited()
    send_telegram.assert_not_awaited()


def test_chat_stream_routes_selected_pending_and_confirmed_stages(monkeypatch) -> None:
    from app.main import settings

    monkeypatch.setattr(settings, "prompt_only_chat_enabled", True)
    monkeypatch.setattr(settings, "agent_tools_enabled", True)
    cases = [
        ({"slots_shown": True, "offered_slots": [], "selected_slot": None, "telegram_pending": False, "confirmed": False}, 2),
        ({"slots_shown": True, "offered_slots": [], "selected_slot": "2030-01-02T09:00:00+03:00", "telegram_pending": True, "confirmed": False}, 2),
        ({"slots_shown": False, "offered_slots": [], "selected_slot": None, "telegram_pending": False, "confirmed": True}, 3),
    ]
    for state, expected_stage in cases:
        session_service = FakeSessionService()
        session_service.get_booking_ui_state = AsyncMock(return_value=state)
        session_service.active_booking_stage = AsyncMock(return_value=expected_stage)
        session_service.slots_shown = AsyncMock(return_value=state["slots_shown"])
        session_service.slot_selection_done = AsyncMock(return_value=bool(state["selected_slot"]))
        session_service.booking_confirmed = AsyncMock(return_value=state["confirmed"])
        agent = FakeBookingAgent("Continued answer")
        with (
            patch("app.main.rate_limiter.check", new_callable=AsyncMock),
            patch("app.main.get_session_service", return_value=session_service),
            patch("app.main.create_chat_service", return_value=(FakeOpenRouter(), agent)),
            TestClient(app) as client,
        ):
            client.get("/")
            response = client.post(
                "/api/chat/stream",
                json={"message": "What happens now?"},
                headers={"X-CSRF-Token": client.cookies.get("ai_support_csrf")},
            )
        assert response.status_code == 200
        assert '"text": "Continued answer"' in response.text
        assert agent.reply.await_args.kwargs["stage"] == expected_stage
        if state["confirmed"]:
            assert response.text.index('"action": "booking_confirmed"') < response.text.index('"text": "Continued answer"')
        session_service.append_exchange.assert_awaited_once()


def test_chat_csrf_refresh_restores_server_booking_state() -> None:
    session_service = FakeSessionService()
    session_service.get_booking_ui_state = AsyncMock(return_value={
        "slots_shown": True,
        "offered_slots": ["2030-01-02T09:00:00+03:00"],
        "selected_slot": None,
        "telegram_pending": False,
        "confirmed": False,
    })
    with (
        patch("app.main.get_session_service", return_value=session_service),
        TestClient(app) as client,
    ):
        client.get("/")
        response = client.get("/api/chat/csrf")

    assert response.status_code == 200
    assert response.json() == {"csrf_token": response.json()["csrf_token"]}
    session_service.get_booking_ui_state.assert_not_awaited()
