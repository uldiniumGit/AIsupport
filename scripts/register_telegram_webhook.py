import asyncio
import os
import sys
from urllib.parse import urlparse

import httpx


WEBHOOK_PATH = "/api/telegram/rado/webhook"


def required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise SystemExit(f"Missing required environment variable: {name}")
    return value


async def main() -> int:
    token = required_env("TELEGRAM_CLIENT_BOT_TOKEN")
    secret = required_env("TELEGRAM_WEBHOOK_SECRET")
    base_url = required_env("PUBLIC_BASE_URL").rstrip("/")
    parsed_url = urlparse(base_url)
    if parsed_url.scheme != "https" or not parsed_url.netloc or parsed_url.path:
        raise SystemExit("PUBLIC_BASE_URL must be an HTTPS origin without a path")
    if not secret.isascii() or len(secret) > 256 or not all(
        char.isalnum() or char in "_-" for char in secret
    ):
        raise SystemExit("TELEGRAM_WEBHOOK_SECRET must use 1-256 ASCII letters, digits, '_' or '-'")

    expected_url = base_url + WEBHOOK_PATH
    api_base = f"https://api.telegram.org/bot{token}"
    timeout = httpx.Timeout(15.0, connect=10.0)

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            response = await client.post(
                f"{api_base}/setWebhook",
                json={
                    "url": expected_url,
                    "secret_token": secret,
                    "allowed_updates": ["message", "callback_query"],
                },
            )
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, dict) or result.get("ok") is not True:
                description = result.get("description", "Telegram rejected setWebhook") if isinstance(result, dict) else "Invalid Telegram response"
                print(f"Webhook registration failed: {description}", file=sys.stderr)
                return 1
        except (httpx.HTTPError, ValueError) as exc:
            print(f"Webhook registration request failed: {type(exc).__name__}", file=sys.stderr)
            return 1

        try:
            response = await client.get(f"{api_base}/getWebhookInfo")
            response.raise_for_status()
            result = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            print(f"Webhook registration succeeded, but verification failed: {type(exc).__name__}", file=sys.stderr)
            return 1

    info = result.get("result") if isinstance(result, dict) else None
    if not isinstance(result, dict) or result.get("ok") is not True or not isinstance(info, dict):
        print("Webhook registration succeeded, but Telegram returned invalid webhook info", file=sys.stderr)
        return 1

    actual_url = info.get("url", "")
    print(f"Webhook URL: {actual_url or '(not set)'}")
    print(f"Pending updates: {info.get('pending_update_count', 'unknown')}")
    print(f"Last delivery error: {info.get('last_error_message') or 'none'}")
    if actual_url != expected_url:
        print("Webhook URL does not match the requested URL", file=sys.stderr)
        return 1
    print("Webhook registered and URL verified. A real Telegram update is still needed to test delivery.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
