"""Request/response models for /api/push (Web Push device registration)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from utils.push_endpoints import MAX_ENDPOINT_LENGTH


class PushKeysIn(BaseModel):
    """The browser's two message-encryption keys, as `PushSubscription.toJSON().keys` gives them (URL-safe base64).
    Lengths are generous caps, not formats."""

    model_config = ConfigDict(extra="forbid")
    p256dh: str = Field(min_length=1, max_length=256)
    auth: str = Field(min_length=1, max_length=64)


class PushSubscriptionIn(BaseModel):
    """`PushSubscription.toJSON()` plus the app language (the pushed text is written server-side, see control_db/schema.py `push_subscriptions.lang`)."""

    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=1, max_length=MAX_ENDPOINT_LENGTH)
    keys: PushKeysIn
    lang: Literal["en", "uk"] = "en"


class PushEndpointIn(BaseModel):
    """Names one device by its endpoint (used by the test-push request)."""

    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=1, max_length=MAX_ENDPOINT_LENGTH)


class PushKeyOut(BaseModel):
    """The server's public VAPID key (URL-safe base64) for `pushManager.subscribe({applicationServerKey})`."""

    public_key: str


class PushSavedOut(BaseModel):
    subscribed: bool


class PushTestOut(BaseModel):
    """`sent`: the push service accepted the message.
    (Whether the device then shows it is up to the device.)"""

    sent: bool
