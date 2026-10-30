import html
import logging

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
        timeout_seconds: float = 5.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._bot_token = bot_token
        self._admin_chat_id = admin_chat_id
        self._timeout_seconds = timeout_seconds
        self._client = client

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

    @staticmethod
    def _format_application(application: Application) -> str:
        def safe(value: str | None) -> str:
            return html.escape(value or "—")

        return (
            f"<b>Новая заявка #{application.id}</b>\n"
            f"<b>Имя:</b> {safe(application.name)}\n"
            f"<b>Компания:</b> {safe(application.company)}\n"
            f"<b>Контакт:</b> {safe(application.contact)}\n"
            f"<b>Задача:</b> {safe(application.description)}"
        )
