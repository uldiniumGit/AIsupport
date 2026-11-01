import asyncio
from unittest.mock import AsyncMock

import httpx
from pydantic import SecretStr

from app.models import Application
from app.services.notification_service import TelegramNotificationService


def make_application() -> Application:
    return Application(
        id=7,
        name="<script>Alex</script>",
        company="A&B",
        contact="alex@example.test",
        description="Need <support> & bot",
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
    assert "Telegram или email" in payload["text"]
    assert "Описание задачи" in payload["text"]
    assert "Компания" not in payload["text"]


def test_telegram_message_shows_only_fields_currently_requested_by_form() -> None:
    application = Application(
        id=8,
        name="Sam",
        company="legacy company value",
        contact="@sam_support",
        description=None,
    )
    text = TelegramNotificationService._format_application(application)

    assert "Sam" in text
    assert "@sam_support" in text
    assert "legacy company value" not in text
    assert "Не указано" in text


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
