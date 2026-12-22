"""
Response models for message-related endpoints.
 
Model hierarchy:
    SenderOut           - sender identity, embedded in messages
    EditOut             - one entry in a message's edit history
    DeletionOut         - deletion record with inference metadata
    MessageOut          - one row in a paginated message list
    MessageDetail       - full message with edit history + deletion record, returned by GET /api/messages/{id}
    ChatWindowOut       - one window of a conversation (oldest first) with has_older/has_newer, returned by GET /api/chats/{id}/window
"""

from typing import Literal
from datetime import datetime
from pydantic import BaseModel, Field, computed_field

from .chat import ChatSummary


class SenderOut(BaseModel):
    """
    Sender identity embedded inside message responses.
 
    `display_name` is the user-defined label override (Phase 3 feature).
    When present it takes precedence over first_name/last_name in the UI.
    The field is included now so the API contract is stable before the feature is built - the backend simply returns None until then.

    `resolved_name` is a computed field (see @computed_field below) - it IS included in the serialized JSON response, unlike a plain @property,
    which Pydantic never serializes.
    Previously this logic only existed as a Python-side convenience with no API presence,
    so consumers (the web UI's messages.js and deleted.js) each duplicated the same priority chain in JavaScript.
    Now there's exactly one implementation;
    the frontend just reads sender.resolved_name.
    """

    sender_id: int
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    display_name: str | None = Field(None, description="User-defined label override for this sender. Phase 3 feature.")

    @computed_field
    @property
    def resolved_name(self) -> str:
        """
        Best human-readable name available, in priority order:
        display_name -> first+last -> first -> @username -> str(sender_id)
        """
        if self.display_name:
            return self.display_name
        parts = filter(None, [self.first_name, self.last_name])
        full = " ".join(parts)
        if full:
            return full
        if self.username:
            return f"@{self.username}"
        return str(self.sender_id)
    
    model_config = {"from_attributes": True}


class EditFileOut(BaseModel):
    """
    The file a message carried in one version (before or after an edit).
    `history_id` is set for a kept EARLIER file (fetched from GET /api/media/history/{history_id}/file)
    and None for the message's current one (GET /api/media/file/{message id}).
    """

    kind: Literal["photo", "video", "voice", "audio", "document"]
    status: Literal["pending", "stored", "too_large", "disk_full", "unavailable", "failed", "skipped", "removed"]
    size_bytes: int | None = None
    name: str | None = None
    history_id: int | None = None


class EditOut(BaseModel):
    """
    One record from the message_edits table.
    Returned as a list inside MessageDetail.
    """

    id: int
    old_text: str | None = None
    new_text: str | None = None
    edited_at: datetime | None = Field(None, description="ISO 8601 datetime of the edit")
    # The words of the version before / after were not saved because the Text switch was off at that time (old_text / new_text are then None).
    old_text_withheld: bool = False
    new_text_withheld: bool = False
    # This edit replaced, added or removed the file; old_file / new_file say what the message carried before and after (None = no file).
    # Both None on an archive without file tracking: the page then falls back to the message's current file kind.
    file_changed: bool = False
    old_file: EditFileOut | None = None
    new_file: EditFileOut | None = None

    model_config = {"from_attributes": True}


# Inference values for who deleted a message.
# Implemented for two cases where it's a structural fact rather than a guess (see db/queries.py's flag_deleted()):
#   - 'channel_admin': broadcast channels restrict deletion to admins
#   - 'self': Saved Messages (chat_id == the archiving account's own Telegram user ID) - only the account owner has access to it at all
# Deliberately NOT implemented for ordinary private/group/supergroup chats - Telegram allows any party to delete a message for everyone with no time
# limit and no record of who did it, so a sender_id/timing guess there would be closer to a coin flip than a signal.
# Those always get 'unknown', which is also the column's own DEFAULT.
DeletionActorInference = Literal["channel_admin", "self", "unknown"]


class DeletionOut(BaseModel):
    """
    Deletion record for a message, embedded in MessageDetail.

    `deleted_by_inference` is:
      - 'channel_admin' for messages from a broadcast channel (only admins can delete channel posts)
      - 'self' for messages from Saved Messages (only the account owner has access to it - no ambiguity, unlike an ordinary private chat)
      - 'unknown' for every other chat type, where TeleVault deliberately does not attempt a guess
    This is not a partial implementation waiting to be finished for the 'unknown' cases - it's the intended final state;
    a private/group guess was considered and rejected as unreliable.

    `inference_confidence` gives a short, fixed, human-readable note explaining the 'channel_admin'/'self' inference's basis,
    in English only - useful for anyone consuming the API directly (e.g. via /api/docs).
    The web UI does NOT display this field: it renders its own translated (EN/UK) note derived from deleted_by_inference instead,
    since this fixed string can't respond to the UI's language setting.
    Always null for 'unknown' rows, since there's nothing to explain about not guessing.
    """

    id: int
    text_snapshot: str | None = Field(None, description="Copy of the message text at time of deletion")
    deleted_at: datetime | None = Field(None, description="ISO 8601 datetime when the deletion was detected")
    deleted_by_inference: DeletionActorInference = "unknown"
    inference_confidence: str | None = Field(
        None,
        description="Fixed English explanatory note, for direct API consumers. The web UI renders its own translated note instead - see this class's docstring. Null for 'unknown' rows."
    )

    model_config = {"from_attributes": True}


class MessageOut(BaseModel):
    """
    One row in a paginated message list.
 
    Embeds sender and chat inline to avoid N+1 lookups from the frontend.
    `chat` is None when returned from a per-chat endpoint (redundant there).
    """

    id: int = Field(..., description="Internal app's message ID.")
    tg_message_id: int = Field(..., description="Telegram's own message ID.")
    chat: ChatSummary | None = Field(None, description="Omitted on per-chat endpoints where it would be redundant")
    sender: SenderOut | None = None
    text: str | None = None
    # The message had words that were not saved because the Text switch (Settings -> Files) was off; False for a message that never had any.
    text_withheld: bool = False
    date: datetime | None = Field(..., description="ISO 8601 send timestamp.")
    archived_at: datetime | None = Field(..., description="ISO 8601 timestamp when the app first stored this message")
    is_edited: bool = False
    edited_at: datetime | None = None
    edit_count: int = Field(
        0,
        description="How many times the message was edited while archived (rows in its edit history). "
        "Lists use it for an 'Edited N times' label; the history itself is GET /api/messages/{id}.",
    )
    is_deleted: bool = False
    deleted_at: datetime | None = None
    media_kind: Literal["photo", "video", "voice", "audio", "document"] | None = Field(
        None,
        description="Kind of file the message carries, None for plain text. A media-only message has `text` None and this set.",
    )
    media_status: Literal["pending", "stored", "too_large", "disk_full", "unavailable", "failed", "skipped", "removed"] | None = Field(
        None,
        description="Download state of that file. Only 'stored' can be fetched (GET /api/media/file/{id}); the others explain why not.",
    )
    media_size: int | None = Field(None, description="Size of the file in bytes (Telegram's declared size until it is stored), None when unknown.")
    media_name: str | None = Field(
        None, description="The name the sender gave the file (a document), cleaned; None for photos, voice messages and files saved before names were kept."
    )

    model_config = {"from_attributes": True}


class MessageDetail(MessageOut):
    """
    Full message record including edit history and deletion details. 
    Returned by GET /api/messages/{id}.
 
    Extends MessageOut so the frontend can reuse the same type for both list rows and the detail view with a simple field check.
    """

    edits: list[EditOut] = Field(
        default_factory=list,
        description="Full edit history, ordered oldest -> newest.",
    )
    deletion: DeletionOut | None = Field(None, description="Deletion record. None if the message has not been deleted")


class ChatWindowOut(BaseModel):
    """
    One window of a single chat's conversation, returned by GET /api/chats/{chat_id}/window.

    `items` are ordered OLDEST FIRST - the order a conversation is drawn in - whichever direction the client was scrolling.
    `has_older` / `has_newer` say whether more messages exist beyond the first / last row,
    so the client knows when to stop asking (`before=<id of items[0]>` for older, `after=<id of items[-1]>` for newer).
    `anchor_id` is the message the window was built around (for `around` / `around_date`), so the view can scroll to and highlight it; null otherwise.
    """

    items: list[MessageOut]
    has_older: bool
    has_newer: bool
    anchor_id: int | None = Field(None, description="Internal id of the message the window is centred on, if it was requested around one.")