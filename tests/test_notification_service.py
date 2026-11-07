import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import httpx
from pydantic import SecretStr

from app.models import Application
from app.services.notification_service import TelegramNotificationService


def make_application() -> Application:
    return Application(
        id=7,
        name="<script>Alex</script>",
        industry="A&B",
        problem="Need <support> & bot",
        consultation_at=datetime.now(timezone.utc),
        telegram_contact="@alex_test",
        consultation_status="pending",
    )


def test_telegram_notification_sends_escaped_message() -> None:
    response = httpx.Response(
        200,
        json={"ok": True, "result": {}},
        request=httpx.Request("POST", "https://api.telegram.org/test"),
    )
    client = AsyncMock()
    client.post = AsyncMock(return_value=response)
    service = TelegramNotificationService(SecretStr("bot-secret"), "123", client=client)

    result = asyncio.run(service.notify_application(make_application()))

    assert result is True
    call = client.post.await_args
    assert call.args[0] == "https://api.telegram.org/botbot-secret/sendMessage"
    payload = call.kwargs["json"]
    assert payload["chat_id"] == "123"
    assert "&lt;script&gt;Alex&lt;/script&gt;" in payload["text"]
    assert "&lt;support&gt; &amp; bot" in payload["text"]
    assert "Сфера" in payload["text"]
    assert "Задача" in payload["text"]
    assert "Компания" not in payload["text"]


def test_telegram_message_shows_only_fields_currently_requested_by_form() -> None:
    application = Application(
        id=8,
        name="Sam",
        industry="SaaS",
        problem="Support backlog",
        consultation_at=datetime.now(timezone.utc),
        consultation_status="pending",
    )
    text = TelegramNotificationService._format_application(application)

    assert "Sam" in text
    assert "SaaS" in text
    assert "Support backlog" in text


def test_telegram_notification_failure_is_returned_not_raised() -> None:
    client = AsyncMock()
    client.post = AsyncMock(side_effect=httpx.TimeoutException("timeout"))
    service = TelegramNotificationService(SecretStr("bot-secret"), "123", client=client)

    result = asyncio.run(service.notify_application(make_application()))

    assert result is False


def test_telegram_notification_skips_when_unconfigured() -> None:
    client = AsyncMock()
    service = TelegramNotificationService(SecretStr(""), "", client=client)

    result = asyncio.run(service.notify_application(make_application()))

    assert result is False
    client.post.assert_not_awaited()


def test_consultation_notification_uses_separate_admin_bot_token() -> None:
    response = httpx.Response(
        200,
        json={"ok": True, "result": {}},
        request=httpx.Request("POST", "https://api.telegram.org/test"),
    )
    client = AsyncMock()
    client.post = AsyncMock(return_value=response)
    service = TelegramNotificationService(
        SecretStr("client-bot-token"),
        "123",
        admin_bot_token=SecretStr("admin-bot-token"),
        client=client,
    )

    assert asyncio.run(service.notify_confirmed_consultation(make_application())) is True
    assert client.post.await_args.args[0] == "https://api.telegram.org/botadmin-bot-token/sendMessage"


def test_send_message_includes_inline_keyboard_and_callback_query_method() -> None:
    response = httpx.Response(
        200,
        json={"ok": True, "result": {}},
        request=httpx.Request("POST", "https://api.telegram.org/test"),
    )
    client = AsyncMock()
    client.post = AsyncMock(return_value=response)
    service = TelegramNotificationService(SecretStr("bot-secret"), "123", client=client)

    assert asyncio.run(service.send_message(777, "Confirm", reply_markup={"inline_keyboard": []})) is True
    assert client.post.await_args.kwargs["json"]["chat_id"] == 777
    assert "reply_markup" in client.post.await_args.kwargs["json"]

    assert asyncio.run(service.answer_callback_query("callback-1", "Done")) is True
    assert client.post.await_args.args[0].endswith("/answerCallbackQuery")


def test_register_webhook_requires_https_and_uses_secret_token() -> None:
    response = httpx.Response(
        200,
        json={"ok": True, "result": True},
        request=httpx.Request("POST", "https://api.telegram.org/test"),
    )
    client = AsyncMock()
    client.post = AsyncMock(return_value=response)
    service = TelegramNotificationService(SecretStr("bot-secret"), "123", client=client)

    assert asyncio.run(service.register_webhook("http://example.test", "secret")) is False
    client.post.assert_not_awaited()
    assert asyncio.run(service.register_webhook("https://rado.example.test", "secret")) is True
    assert client.post.await_args.kwargs["json"]["secret_token"] == "secret"


def test_register_webhook_rejects_invalid_secret_format() -> None:
    client = AsyncMock()
    service = TelegramNotificationService(SecretStr("bot-secret"), "123", client=client)

    assert asyncio.run(service.register_webhook("https://rado.example.test", "has spaces")) is False
    client.post.assert_not_awaited()


def test_consultations_list_includes_only_future_confirmed_records() -> None:
    from datetime import datetime, timedelta, timezone
    from types import SimpleNamespace

    future = SimpleNamespace(
        id=1,
        name="Client",
        industry="SaaS",
        problem="Support automation",
        telegram_contact="@client_user",
        consultation_at=datetime.now(timezone.utc) + timedelta(days=2),
        consultation_status="confirmed",
    )
    past = SimpleNamespace(
        id=2,
        name="Past",
        industry="SaaS",
        problem="Support automation",
        telegram_contact="@past_user",
        consultation_at=datetime.now(timezone.utc) - timedelta(days=1),
        consultation_status="confirmed",
    )
    unconfirmed = SimpleNamespace(
        id=3,
        name="Unconfirmed",
        industry="SaaS",
        problem="Support automation",
        telegram_contact="@pending_user",
        consultation_at=datetime.now(timezone.utc) + timedelta(days=1),
        consultation_status="pending",
    )
    client = AsyncMock()
    client.post = AsyncMock(
        return_value=httpx.Response(
            200,
            json={"ok": True, "result": {}},
            request=httpx.Request("POST", "https://api.telegram.org/test"),
        )
    )
    service = TelegramNotificationService(SecretStr("bot-secret"), "123", client=client)

    assert asyncio.run(service.send_consultations_list([future, past, unconfirmed])) is True
    assert "Client" in client.post.await_args.kwargs["json"]["text"]
    assert "Past" not in client.post.await_args.kwargs["json"]["text"]
    assert "Unconfirmed" not in client.post.await_args.kwargs["json"]["text"]
