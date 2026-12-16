"""CLI helper to register or inspect a Telegram Bot API webhook."""

import argparse
import asyncio
import sys

from telegram import Bot

from app.config import get_settings


async def _run(action: str, webhook_url: str | None, secret_token: str | None) -> int:
    settings = get_settings()
    if not settings.is_telegram_configured or settings.telegram_bot_token is None:
        print("Error: TELEGRAM_BOT_TOKEN is not configured.", file=sys.stderr)
        return 1

    bot = Bot(token=settings.telegram_bot_token.get_secret_value())
    async with bot:
        if action == "info":
            info = await bot.get_webhook_info()
            print(f"URL: {info.url or '<unset>'}")
            print(f"Pending updates: {info.pending_update_count}")
            print(f"Last error: {info.last_error_message or 'none'}")
            return 0

        if action == "delete":
            await bot.delete_webhook(drop_pending_updates=False)
            print("Telegram webhook deleted.")
            return 0

        target_url = webhook_url or settings.telegram_webhook_url
        if not target_url:
            print(
                "Error: webhook URL is required (--url or TELEGRAM_WEBHOOK_URL).", file=sys.stderr
            )
            return 1
        secret = secret_token or (
            settings.telegram_webhook_secret.get_secret_value()
            if settings.telegram_webhook_secret is not None
            else None
        )
        ok = await bot.set_webhook(url=target_url, secret_token=secret)
        print(f"Webhook registration {'succeeded' if ok else 'failed'} for {target_url}")
        return 0 if ok else 1


def main() -> int:
    """Parse arguments and configure Telegram webhook."""
    parser = argparse.ArgumentParser(description="Manage DukaanLedger Telegram webhook.")
    parser.add_argument("action", choices=["set", "info", "delete"])
    parser.add_argument("--url", dest="url", default=None)
    parser.add_argument("--secret", dest="secret", default=None)
    args = parser.parse_args()
    return asyncio.run(_run(args.action, args.url, args.secret))


if __name__ == "__main__":
    raise SystemExit(main())
