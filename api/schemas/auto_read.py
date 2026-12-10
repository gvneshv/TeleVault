"""Request and response models for api/routes/auto_read.py (the chats TeleVault marks as read automatically, and the owner's acceptance of what that means)."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from utils.validation import AUTO_READ_MAX_CHATS, TELEGRAM_CHAT_ID_MAX, TELEGRAM_CHAT_ID_MIN


class AutoReadChatOut(BaseModel):
    """One chat the owner may choose: a channel, group or supergroup from their Telegram chat list (never a private chat)."""

    chat_id: int
    name: str | None = Field(None, description="Telegram's name for the chat, or the name saved when it was chosen if it has left the chat list since.")
    chat_type: Literal["group", "supergroup", "channel"]
    selected: bool = Field(description="True when the chat is currently marked for automatic reading.")


class AutoReadOut(BaseModel):
    """GET and PUT /auto-read: the whole state the Settings pop-up draws."""

    terms_accepted_at: datetime | None = Field(
        None,
        description="When the owner accepted that the feature acts on their Telegram account. Set once, by the server, and never moved. None until they accept.",
    )
    max_count: int = Field(description="The most chats that may be chosen (utils/validation.py's AUTO_READ_MAX_CHATS).")
    catalog_available: bool = Field(
        description="False while the archiver has not published the account's chat list yet; then only already chosen chats are listed and nothing new can be added."
    )
    catalog_updated_at: str | None = Field(None, description="When that chat list was last refreshed.")
    chats: list[AutoReadChatOut] = Field(description="Every chat the owner may choose, plus any chosen chat that has left the chat list, sorted by name.")


class AutoReadIn(BaseModel):
    """
    PUT /auto-read: the complete set of chats to read automatically (an empty list turns the feature off), and whether the owner just accepted the terms.

    `accept_terms` is only ever honoured to RECORD a first acceptance; it can never withdraw one.
    """

    chat_ids: list[int] = Field(max_length=AUTO_READ_MAX_CHATS, description="Every chat to read automatically. Replaces the saved set.")
    accept_terms: bool = False

    @field_validator("chat_ids")
    @classmethod
    def _check_ids(cls, ids: list[int]) -> list[int]:
        """Bounded so an absurd id is a 422 here and not a numeric-overflow error from Postgres; duplicates collapse (the list is a set)."""
        for chat_id in ids:
            if not TELEGRAM_CHAT_ID_MIN <= chat_id <= TELEGRAM_CHAT_ID_MAX:
                raise ValueError("chat id out of range")
        return list(dict.fromkeys(ids))
