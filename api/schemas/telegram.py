"""
Request/response models for api/routes/telegram.py.

Three steps, three request bodies (see that module's own docstring for the full flow):
  1. TelegramCredentialsIn  -> POST /telegram/credentials  (api_id/api_hash from my.telegram.org)
  2. TelegramSendCodeIn     -> POST /telegram/link/send-code  (the phone number to verify)
  3. TelegramConfirmIn      -> POST /telegram/link/confirm    (the code, and later the 2FA password if asked for)
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from utils.validation import (
    TELEGRAM_2FA_PASSWORD_MAX_LENGTH,
    TELEGRAM_API_HASH_MAX_LENGTH,
    TELEGRAM_API_ID_MAX_LENGTH,
    TELEGRAM_CODE_MAX_LENGTH,
    TELEGRAM_PHONE_MAX_LENGTH,
)


class TelegramCredentialsIn(BaseModel):
    """
    Body for POST /telegram/credentials.

    api_id is accepted as a string even though Telegram's API wants an int, because it arrives from an HTML form field same as everything else here -
    the route converts and validates it's actually numeric before doing anything with it.
    Neither field is validated further than "non-empty, and not absurdly long" here (limits in utils/validation.py);
    Telegram itself is the real validator (an invalid pair fails on the next step, send-code, as ApiIdInvalidError -
    see that route's own docstring for why this schema doesn't try to guess Telegram's own validation rules).
    """

    api_id: str = Field(..., min_length=1, max_length=TELEGRAM_API_ID_MAX_LENGTH, description="From my.telegram.org - a numeric string.")
    api_hash: str = Field(..., min_length=1, max_length=TELEGRAM_API_HASH_MAX_LENGTH, description="From my.telegram.org, alongside api_id.")


class TelegramCredentialsOut(BaseModel):
    """Returned by POST /telegram/credentials on success."""

    saved: bool = True


class TelegramSendCodeIn(BaseModel):
    """
    Body for POST /telegram/link/send-code.

    phone is intentionally not persisted anywhere (see Consolidated_Decisions_Log.txt: "the phone is not obligatory to store anywhere, just use for verification") -
    it lives only in the in-memory pending-link state this route keeps for the few minutes the handshake takes, then is discarded either way (success or expiry).
    See api/routes/telegram.py's module docstring for that lifetime.
    """

    phone: str = Field(..., min_length=1, max_length=TELEGRAM_PHONE_MAX_LENGTH, description="Including country code, e.g. +15551234567.")


class TelegramSendCodeOut(BaseModel):
    """
    Returned by POST /telegram/link/send-code on success.

    delivery says WHERE Telegram put the code, because "request accepted" alone leaves people staring at an SMS inbox for a message that went to the Telegram app:
      "app"   - a message in the official "Telegram" chat inside an app where this account is already logged in (not an SMS);
      "sms"   - a text message to the phone number;
      "call"  - a phone call (voice or missed-call);
      "email" - Telegram wants an e-mail verification step this flow cannot perform;
      "other" - anything else, or a Telegram reply that does not say.
    Only this coarse category is exposed - nothing about the code itself.
    """

    sent: bool = True
    delivery: Literal["app", "sms", "call", "email", "other"] = "other"


class TelegramQrStartOut(BaseModel):
    """
    Returned by POST /telegram/qr/start.

    image is a `data:image/svg+xml;base64,...` URI ready for an <img src>.
    It encodes a short-lived Telegram login token, so treat it like a password:
    it is shown only to the signed-in account that asked for it and is replaced automatically every ~30 seconds (see TelegramQrPollOut.image).
    """

    image: str


class TelegramQrPollOut(BaseModel):
    """
    Returned by POST /telegram/qr/poll (the page calls it every couple of seconds while the QR code is on screen).

    state:
      "waiting"        - not scanned yet; `image` is the QR code to display (it changes when Telegram's token rotates);
      "needs_password" - scanned, but the account has two-step verification: finish with POST /telegram/link/confirm {"password": ...};
      "linked"         - scanned and saved; the account is now linked (same end state as a confirmed login code);
      "expired"        - nobody scanned it in time; start again;
      "error"          - Telegram or the network failed mid-way; start again;
      "none"           - no QR login is in progress for this account (never started, cancelled, or the server restarted).
    """

    state: Literal["waiting", "needs_password", "linked", "expired", "error", "none"]
    image: str | None = None


class TelegramConfirmIn(BaseModel):
    """
    Body for POST /telegram/link/confirm - called up to twice per linking attempt.

    First call: code set, password omitted.
    If the account has no 2FA password, this alone finishes the link.
    If it does, the response comes back with needs_password=True and code is NOT reusable (Telegram already consumed it) - the second call sends password only, code omitted;
    the route tells the two calls apart by which fields are present,
    not by a separate "step" field, and by what state the pending link is already in server-side (see that route's own docstring).
    """

    code: str | None = Field(None, max_length=TELEGRAM_CODE_MAX_LENGTH, description="The login code Telegram sent, for the first call.")
    password: str | None = Field(None, max_length=TELEGRAM_2FA_PASSWORD_MAX_LENGTH, description="The account's 2FA password, only for the second call if needs_password came back True.")


class TelegramConfirmOut(BaseModel):
    """
    Returned by POST /telegram/link/confirm.

    linked=True means the session string is saved and this account is fully linked.
    needs_password=True (linked still False) means: resubmit with password set instead of code.
    """

    linked: bool
    needs_password: bool = False


class TelegramUnlinkOut(BaseModel):
    """
    Returned by DELETE /telegram/session on success (and, as the plain "done" body, by DELETE /telegram/qr).

    ended_in_telegram: whether TeleVault's session was also ended inside Telegram (it disappears from Telegram's Settings -> Devices).
    False means the account IS unlinked here but Telegram could not be reached (or refused),
    so the entry is still listed there and the person has to remove it themselves.
    None for DELETE /telegram/qr, where no such question applies.
    """

    unlinked: bool = True
    ended_in_telegram: bool | None = None


class TelegramDeviceOut(BaseModel):
    """
    One entry of the account's Telegram device list (GET /telegram/sessions).

    `id` is Telegram's session hash as a STRING: it is an int64, which a JavaScript number cannot hold exactly,
    so the browser only ever treats it as an opaque token and sends it back unchanged to DELETE /telegram/sessions/{id}.
    `current` marks TeleVault's own session.
    The location fields (ip/country/region) are the account owner's own data, shown to them only and never logged.
    """

    id: str
    current: bool
    device_model: str
    platform: str
    system_version: str
    app_name: str
    app_version: str
    official_app: bool
    created_at: datetime | None
    active_at: datetime | None
    ip: str
    country: str
    region: str


class TelegramDevicesOut(BaseModel):
    """Returned by GET /telegram/sessions."""

    devices: list[TelegramDeviceOut]


class TelegramDeviceEndedOut(BaseModel):
    """Returned by DELETE /telegram/sessions[/{id}] on success."""

    ended: bool = True


class TelegramStatusOut(BaseModel):
    """
    Returned by GET /telegram/status.

    Read-only summary of how far an account has gotten through the linking flow,
    WITHOUT exposing the encrypted values themselves
    (contrast with UserOut in api/schemas/auth.py, which excludes the telegram_* columns entirely on the same "don't hand out more than the caller needs" logic -
    this endpoint exists specifically so a caller CAN ask "has this been done already?" without that meaning "and also send me the credentials/session").

    Added so the Settings page can open directly to the right step of the wizard instead of always starting a returning,
    already-linked user back at "enter your API credentials" - see web/js/views/settings.js's module docstring for the UX gap this closes.
    """

    has_credentials: bool
    has_session: bool
    session_ended: bool = False  # a session is saved, but Telegram has rejected it: link again