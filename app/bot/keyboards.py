"""Telegram inline keyboard builders bound to exact pending confirmation IDs."""

from uuid import UUID

from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def build_confirmation_keyboard(confirmation_id: UUID) -> InlineKeyboardMarkup:
    """Build Confirm / Cancel inline buttons tied to a specific confirmation UUID."""
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    text="✅ Confirm",
                    callback_data=f"confirm:{confirmation_id}",
                ),
                InlineKeyboardButton(
                    text="❌ Cancel",
                    callback_data=f"cancel:{confirmation_id}",
                ),
            ]
        ]
    )
