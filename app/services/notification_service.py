import html
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx
from pydantic import SecretStr

from app.models import Application


logger = logging.getLogger(__name__)


class TelegramNotificationService:
    def __init__(
        self,
        bot_token: SecretStr,
        admin_chat_id: str,
        *,
        admin_bot_token: SecretStr | None = None,
        timeout_seconds: float = 5.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._bot_token = bot_token
        self._admin_bot_token = admin_bot_token or bot_token
        self._admin_chat_id = admin_chat_id
        self._timeout_seconds = timeout_seconds
        self._client = client

    async def send_message(
        self,
        chat_id: str | int,
        text: str,
        *,
        reply_markup: dict | None = None,
    ) -> bool:
        if not self._bot_token.get_secret_value():
            logger.warning("Telegram bot token is not configured")
            return False
        payload = {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return await self._send_with_token(self._bot_token, "sendMessage", payload)

    async def answer_callback_query(self, callback_query_id: str, text: str) -> bool:
        return await self._send(
            "answerCallbackQuery",
            {"callback_query_id": callback_query_id, "text": text, "show_alert": True},
        )

    async def register_webhook(self, public_base_url: str, webhook_secret: str) -> bool:
        if not public_base_url.startswith("https://") or not webhook_secret:
            logger.warning("Telegram webhook configuration is incomplete")
            return False
        if len(webhook_secret) < 1 or len(webhook_secret) > 256 or not all(
            char.isalnum() or char in "_-" for char in webhook_secret
        ):
            logger.warning("Telegram webhook secret has invalid format")
            return False
        return await self._send(
            "setWebhook",
            {
                "url": public_base_url.rstrip("/") + "/api/telegram/rado/webhook",
                "secret_token": webhook_secret,
                "allowed_updates": ["message", "callback_query"],
            },
        )

    async def _send(self, method: str, payload: dict) -> bool:
        return await self._send_with_token(self._bot_token, method, payload)

    async def _send_with_token(self, bot_token: SecretStr, method: str, payload: dict) -> bool:
        token = bot_token.get_secret_value()
        url = f"https://api.telegram.org/bot{token}/{method}"
        client = self._client or httpx.AsyncClient(timeout=self._timeout_seconds)
        should_close = self._client is None
        try:
            response = await client.post(url, json=payload, timeout=self._timeout_seconds)
            response.raise_for_status()
            result = response.json()
            return isinstance(result, dict) and result.get("ok") is True
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Telegram %s failed: %s", method, type(exc).__name__)
            return False
        finally:
            if should_close:
                await client.aclose()

    @property
    def is_configured(self) -> bool:
        return bool(self._bot_token.get_secret_value() and self._admin_chat_id)

    async def notify_application(self, application: Application) -> bool:
        if not self.is_configured:
            logger.warning("Telegram notifications are not configured")
            return False

        token = self._bot_token.get_secret_value()
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        payload = {
            "chat_id": self._admin_chat_id,
            "text": self._format_application(application),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        client = self._client or httpx.AsyncClient(timeout=self._timeout_seconds)
        should_close = self._client is None
        try:
            response = await client.post(url, json=payload, timeout=self._timeout_seconds)
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict) or result.get("ok") is not True:
                logger.warning("Telegram rejected application notification")
                return False
            return True
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Telegram application notification failed: %s", type(exc).__name__)
            return False
        finally:
            if should_close:
                await client.aclose()

    async def notify_consultation(self, application: Application) -> bool:
        if not self._admin_bot_token.get_secret_value() or not self._admin_chat_id:
            logger.warning("Telegram notifications are not configured")
            return False
        return await self._send_with_token(
            self._admin_bot_token,
            "sendMessage",
            {
                "chat_id": self._admin_chat_id,
                "text": self._format_application(application),
                "disable_web_page_preview": True,
            },
        )

    async def notify_confirmed_consultation(self, application: Application) -> bool:
        if not self._admin_chat_id:
            logger.warning("Telegram admin chat is not configured")
            return False
        return await self._send_with_token(
            self._admin_bot_token,
            "sendMessage",
            {
                "chat_id": self._admin_chat_id,
                "text": self._format_application(application),
                "disable_web_page_preview": True,
            },
        )

    async def send_consultations_list(self, applications: list[Application]) -> bool:
        if not self.is_configured:
            logger.warning("Telegram notifications are not configured")
            return False
        if not applications:
            return await self.send_message(self._admin_chat_id, "Нет предстоящих подтверждённых консультаций.")
        lines = ["<b>Предстоящие консультации</b>"]
        for item in applications:
            slot = item.consultation_at
            if item.consultation_status != "confirmed" or slot is None or slot <= datetime.now(timezone.utc):
                continue
            local_slot = slot.astimezone(ZoneInfo("Europe/Moscow"))
            lines.append(
                f"\n<b>{local_slot.strftime('%d.%m.%Y %H:%M')} UTC+03:00</b>"
                f"\n{html.escape(item.name)} | {html.escape(item.telegram_contact or 'Telegram не указан')}"
                f"\nСфера: {html.escape(item.industry)}"
                f"\nЗадача: {html.escape(item.problem)}"
            )
        if len(lines) == 1:
            return await self.send_message(self._admin_chat_id, "Нет предстоящих подтверждённых консультаций.")
        return await self._send(
            "sendMessage",
            {
                "chat_id": self._admin_chat_id,
                "text": "\n".join(lines),
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
        )

    async def set_bot_commands(self) -> bool:
        if not self.is_configured:
            logger.warning("Telegram notifications are not configured")
            return False
        return await self._send(
            "setMyCommands",
            {
                "commands": [{"command": "consultations", "description": "Предстоящие консультации"}],
                "scope": {"type": "chat", "chat_id": self._admin_chat_id},
            },
        )

    async def send_admin_help(self, chat_id: str | int) -> bool:
        return await self.send_message(
            chat_id,
            "Доступная команда:\n/consultations — будущие подтверждённые консультации",
        )

    @staticmethod
    def _format_application(application: Application) -> str:
        def safe(value: str | None) -> str:
            return html.escape(value or "Не указано")

        message = (
            f"<b>Новая заявка #{application.id}</b>\n"
            f"<b>Имя:</b> {safe(application.name)}\n"
            f"<b>Сфера:</b> {safe(application.industry)}\n"
            f"<b>Задача:</b> {safe(application.problem)}\n"
            f"<b>Telegram:</b> {safe(application.telegram_contact)}\n"
            f"<b>Консультация:</b> {application.consultation_at.isoformat()}\n"
            f"<b>Статус:</b> {application.consultation_status}"
        )
        return message
