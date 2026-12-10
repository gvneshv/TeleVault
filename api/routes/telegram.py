"""
Self-service Telegram linking:
GET /telegram/status, POST /telegram/credentials, POST /telegram/link/send-code, POST /telegram/link/confirm, and the alternative to the last two:
POST /telegram/qr/start, POST /telegram/qr/poll, DELETE /telegram/qr (log in by scanning a QR code).

This is how EVERY account gets its Telegram login - there is no shared .env credential or .session file.
Each user supplies their own api_id/api_hash (from my.telegram.org) and signs in; the result is stored encrypted on their own `users` row
(telegram_api_id, telegram_api_hash, telegram_session_string - see utils/crypto.py's module docstring for why those three columns specifically are encrypted).
Gated by Depends(get_current_user): every account links its OWN Telegram.

GET /telegram/status - read-only, answers "how far has this account gotten?" (has_credentials, has_session) without exposing the encrypted values themselves.
    Added so a UI can open directly to the right step instead of always starting an already-linked account back at square one -
    see TelegramStatusOut's own docstring (api/schemas/telegram.py).

The three-step shape:
    1. POST /telegram/credentials   - api_id + api_hash, encrypted and saved.
       Callable again later to redo/replace credentials (see set_telegram_credentials()'s own docstring for what that clears).
    2. POST /telegram/link/send-code - phone number, NOT persisted anywhere (see TelegramSendCodeIn's own docstring) -
       triggers Telegram's own send_code_request using the credentials saved in step 1.
       Requires step 1 to have already happened for this account.
    3. POST /telegram/link/confirm  - the code Telegram sent (and, only if the account has 2FA enabled, a second call with the account's password instead).
       On success, the resulting Telethon session string is encrypted and saved - the account is now linked.

The QR alternative (step 2 and 3 replaced):
    Telegram's documented login methods for third-party apps include QR codes, and they matter in practice:
    a login CODE is delivered by Telegram's own rules (an in-app service message, SMS, a call),
    and for some accounts/api_ids it simply never arrives - nothing in our code can fix that.
    A QR login needs no code at all: the page shows a QR image, the person scans it in Telegram on their phone (Settings -> Devices -> Link Desktop Device),
    and Telegram hands this server the session.
        POST /telegram/qr/start  - needs step 1; connects a fresh client, asks Telegram for a login token, returns the QR picture,
                                   and starts a background task that waits for the scan
                                   (Telethon's QRLogin.wait() only catches the scan WHILE it is running,
                                   so it must be running the whole time the QR is on screen - a request/response cycle cannot hold that, a task can).
        POST /telegram/qr/poll   - the page calls this every couple of seconds; reports waiting / needs_password / linked / expired / error / none,
                                   and returns the CURRENT picture because Telegram's token (and so the QR) rotates about every 30 seconds.
        DELETE /telegram/qr      - the person pressed Back; stop waiting and drop the client.
    If the account has two-step verification,
    the poll answers needs_password and the SAME POST /telegram/link/confirm {"password": ...} call as the code flow finishes the login - the pending entry is shared,
    so there is exactly one place that saves a session.
    The token inside the QR is as sensitive as a password: it is returned only to the signed-in account that asked for it,
    never logged, and sent with Cache-Control: no-store.

What this deliberately does NOT do (see project roadmap for what's separate, later work):
    - Does not provision an archive database itself - that's POST /archive/provision (api/routes/archive.py, db/provisioning.py), a deliberately separate call:
      linking Telegram and having somewhere to store the archived messages are separable concerns, and the frontend calling one right after the other is a UI choice,
      not something enforced at this layer.
    - Does not start a live userbot process for the newly-linked account.
      Starting one is a separate, explicit action (POST /api/telethon/start, api/routes/telethon.py): a per-account `main.py --user-id N` process
      reads the credentials this flow saved - see utils/account.py.

In-memory pending-link state (see _PENDING_LINKS below):
the phone_code_hash and the not-yet-signed-in TelegramClient/StringSession returned by send_code_request() have to survive between the send-code and confirm HTTP requests,
which are two separate requests with no other shared state.
Kept in a plain module-level dict keyed by user_id rather than persisted to control_db, on the assumption this process runs as a SINGLE uvicorn worker
(the deployment this whole project targets - see project brief: a handful of trusted family members, not a scaled-out multi-worker service).
Restarting the API process mid-handshake loses any in-progress link attempt - that's an acceptable failure mode (the user just calls send-code again)
for something that only matters for the few minutes a linking attempt takes,
and simpler than round-tripping partial Telethon session state through Postgres for a case this rare.
If this API ever runs with more than one worker process, this state needs to move somewhere shared (e.g. a short-lived control_db table) -
it will silently misbehave otherwise (a send-code handled by worker A and the matching confirm landing on worker B would find no pending link at all).
"""

import asyncio
import logging
import time
from typing import Any

from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.engine import Connection
from telethon import TelegramClient
from telethon.errors import (
    ApiIdInvalidError,
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberInvalidError,
    SessionPasswordNeededError,
)
from telethon.sessions import StringSession
from telethon.tl.custom.qrlogin import QRLogin

import control_db
import dialog_catalog
from api.dependencies import get_control_db, get_current_user
from api.process_utils import running_process_reason
from utils.worker_paths import backfill_status_path, heartbeat_path
from api.schemas import (
    TelegramConfirmIn,
    TelegramConfirmOut,
    TelegramCredentialsIn,
    TelegramCredentialsOut,
    TelegramQrPollOut,
    TelegramQrStartOut,
    TelegramSendCodeIn,
    TelegramSendCodeOut,
    TelegramStatusOut,
    TelegramUnlinkOut,
)
from utils import telegram_sessions
from utils.crypto import decrypt_secret, encrypt_secret
from utils.qr import qr_data_uri
from utils.telegram_client import client_options
from utils.security import DecodedAccessToken

logger = logging.getLogger(__name__)

# Telegram's SentCodeType* class names -> the coarse category the UI explains to the person (TelegramSendCodeOut.delivery).
# Matched by class NAME, not isinstance, so a Telethon release that adds or renames a type degrades to "other" instead of raising.
_DELIVERY_CATEGORIES = {
    "SentCodeTypeApp": "app",
    "SentCodeTypeSms": "sms",
    "SentCodeTypeSmsWord": "sms",
    "SentCodeTypeSmsPhrase": "sms",
    "SentCodeTypeFirebaseSms": "sms",
    "SentCodeTypeFragmentSms": "sms",
    "SentCodeTypeCall": "call",
    "SentCodeTypeFlashCall": "call",
    "SentCodeTypeMissedCall": "call",
    "SentCodeTypeEmailCode": "email",
    "SentCodeTypeSetUpEmailRequired": "email",
}


def _delivery_category(sent: object) -> str:
    """Map Telegram's reply to one of TelegramSendCodeOut's categories ("other" when it carries no delivery type, e.g. SentCodeSuccess)."""
    delivery = getattr(sent, "type", None)
    return _DELIVERY_CATEGORIES.get(type(delivery).__name__, "other") if delivery is not None else "other"

router = APIRouter(prefix="/telegram", tags=["telegram"])

# How long a send-code/confirm handshake can sit half-finished before it's treated as abandoned and discarded on next access.
# Matches roughly how long Telegram itself keeps a phone_code_hash valid - there's no point holding this open longer than Telegram would honor it anyway.
PENDING_LINK_TTL_SECONDS = 10 * 60

# A generous-but-real cap on wrong code/password guesses within one handshake, so a stolen access token can't be used to brute-force a 2FA password indefinitely.
# Deliberately NOT persisted anywhere (unlike auth.py's login throttle) - restarting via send-code resets it,
# but doing so re-triggers Telegram's OWN rate limiting on that phone number (FloodWaitError), which is the real backstop here;
# this counter only needs to stop casual retrying within a single still-open handshake.
MAX_CONFIRM_ATTEMPTS = 5

# How long one QR login attempt may stay open.
# Telegram's own QR token lives only ~30 seconds (the background task asks for a fresh one when it lapses);
# this is the cap on the whole attempt, so an abandoned browser tab cannot keep a Telegram connection and a task alive indefinitely.
QR_LOGIN_TTL_SECONDS = 5 * 60


class _PendingLink:
    """One in-progress send-code/confirm handshake for one user_id. See this module's own docstring for why this lives in memory rather than in control_db."""

    __slots__ = ("client", "phone", "phone_code_hash", "awaiting_password", "attempts", "created_at")

    def __init__(self, client: TelegramClient, phone: str, phone_code_hash: str) -> None:
        self.client = client
        self.phone = phone
        self.phone_code_hash = phone_code_hash
        self.awaiting_password = False
        self.attempts = 0
        self.created_at = time.monotonic()

    @property
    def expired(self) -> bool:
        return time.monotonic() - self.created_at > PENDING_LINK_TTL_SECONDS


class _PendingQrLink(_PendingLink):
    """
    One in-progress QR login for one user_id.
    Lives in the same `_pending_links` dict as a code handshake (a user has at most one pending login of either kind),
    so the existing password step (POST /telegram/link/confirm) and _discard_pending_link() work on it unchanged.

    qr_state is written by the background task (_qr_wait_loop) and read by POST /telegram/qr/poll:
    "waiting" -> "scanned" (signed in, not yet saved) | "needs_password" | "expired" | "error".
    """

    __slots__ = ("qr", "task", "image", "qr_state")

    def __init__(self, client: TelegramClient, qr: QRLogin) -> None:
        # phone / phone_code_hash are meaningless for a QR login; the empty strings are never sent anywhere
        # (confirm() refuses a QR entry until it is awaiting_password, so sign_in(phone, code=...) is unreachable for it).
        super().__init__(client, phone="", phone_code_hash="")
        self.qr = qr
        self.task: asyncio.Task | None = None
        self.image = qr_data_uri(qr.url)
        self.qr_state = "waiting"

    @property
    def expired(self) -> bool:
        return time.monotonic() - self.created_at > QR_LOGIN_TTL_SECONDS


async def _qr_wait_loop(pending: _PendingQrLink) -> None:
    """
    Hold Telethon's QRLogin.wait() open for as long as the QR code is on screen, and record how it ended on `pending`.

    wait() only notices a scan while it is running, so this must be one long-lived task rather than something each poll starts.
    One wait() lasts until the current token expires (~30 s); on timeout we ask Telegram for a new token and swap the picture,
    until the attempt as a whole passes QR_LOGIN_TTL_SECONDS.
    No database access happens here: saving the session is done by the poll request that sees "scanned",
    with that request's own connection (same as the code flow's confirm()).
    """
    try:
        while True:
            if pending.expired:
                pending.qr_state = "expired"
                return
            try:
                await pending.qr.wait()
            except asyncio.TimeoutError:
                await pending.qr.recreate()
                pending.image = qr_data_uri(pending.qr.url)
                continue
            except SessionPasswordNeededError:
                pending.awaiting_password = True
                pending.qr_state = "needs_password"
                return
            pending.qr_state = "scanned"
            return
    except asyncio.CancelledError:
        raise  # normal: the attempt was cancelled or replaced - _discard_pending_link() is already cleaning up
    except Exception as exc:
        # Never log the exception text for certain: it can echo request details. The type is enough to diagnose "network" vs "Telegram refused".
        logger.warning("QR login wait failed: %s", type(exc).__name__)
        pending.qr_state = "error"


# user_id -> _PendingLink.
# _lock guards inserting/discarding entries (not the Telethon calls themselves)
# so two requests for the same account can't race each other into holding two live clients for one user_id at once.
_pending_links: dict[int, _PendingLink] = {}
_lock = asyncio.Lock()


async def _discard_pending_link(user_id: int) -> None:
    """Disconnect and drop any pending link for user_id, if one exists. Safe to call unconditionally."""
    async with _lock:
        pending = _pending_links.pop(user_id, None)
    if pending is not None:
        task = getattr(pending, "task", None)  # only a _PendingQrLink has one
        if task is not None:
            task.cancel()
        try:
            await pending.client.disconnect()  # type: ignore[func-returns-value]  # Telethon's own stubs mistype disconnect() as returning None;
            # it's awaitable at runtime regardless (telethon/client/telegrambaseclient.py).
        except Exception:
            pass  # best-effort cleanup - a half-torn-down client isn't worth failing the request over


def _reason(status_code: int, message: str, reason: str) -> HTTPException:
    """Same {"message", "reason"} shape as api/dependencies.py's HTTPExceptions -
    see web/js/lib/errors.js's describeError() for how the frontend turns `reason` into a translated string instead of showing `message` (always English) directly."""
    return HTTPException(status_code=status_code, detail={"message": message, "reason": reason})


# The longest the linking request waits for Telegram's chat list (see _publish_chat_list).
CHAT_LIST_TIMEOUT_SECONDS = 15.0


async def _publish_chat_list(user_id: int, client: Any) -> None:
    """
    Right after sign-in, while this request still holds the one live client, store the account's Telegram chat list (dialog_catalog.py).

    Why here: the chat pickers in Settings (chats not to archive, ignore rules, backfill, auto-read)
    are fed by that list, and until now it appeared only once the archiver had run for a minute.
    Taking it at the moment of linking lets the owner choose what NOT to archive before pressing Start, so the first messages are already filtered.
    It is the same passive request the archiver makes at start-up (iter_dialogs); nothing is read, marked or sent.

    Best effort and bounded: publish_dialogs() logs and swallows its own errors,
    and a slow list is abandoned after CHAT_LIST_TIMEOUT_SECONDS (the archiver publishes it later anyway).
    Linking must never fail or hang because of this.
    """
    try:
        await asyncio.wait_for(dialog_catalog.publish_dialogs(client, user_id), timeout=CHAT_LIST_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        logger.warning("Telegram's chat list took longer than %.0f s after linking; the archiver will publish it once it runs.", CHAT_LIST_TIMEOUT_SECONDS)
    except Exception:
        logger.warning("Could not store the chat list after linking; the archiver will publish it once it runs.")


async def _save_session_and_discard(user_id: int, pending: _PendingLink, control_conn: Connection) -> None:
    """
    The one place a freshly signed-in client becomes a saved account session - shared by the code flow (confirm()) and the QR flow (qr_poll()).

    Extract the session string, encrypt it, save it, then tear down the in-memory client.
    The plaintext string exists only inside this function.
    """
    session_string = pending.client.session.save()  # type: ignore[union-attr]  # Telethon stub gap - see _discard_pending_link()'s own comment on this exact pattern.
    encrypted_session = encrypt_secret(session_string)
    # encrypt_secret()'s signature is (str | None) -> (str | None) - session.save() above always returns a str at runtime, so the result is always str too;
    # assert narrows that for the type checker (see set_credentials()'s own comment on this exact pattern, above).
    assert encrypted_session is not None
    control_db.queries.set_telegram_session(control_conn, user_id, encrypted_session)
    await _publish_chat_list(user_id, pending.client)
    await _discard_pending_link(user_id)


@router.get("/status", response_model=TelegramStatusOut, summary="Check how far this account has gotten through Telegram linking")
def get_status(
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> TelegramStatusOut:
    """
    Read-only.
    Reports whether credentials/a session are already saved, WITHOUT decrypting or returning them -
    see TelegramStatusOut's own docstring for why this exists and what it deliberately doesn't expose.

    A pending (not-yet-confirmed) send-code handshake doesn't show up here at all:
    it's in-memory only (see this module's own docstring) and, more importantly, isn't a durable fact about the account the way a saved credential or session is -
    it's either finished (has_session becomes True) or it expires and is as if it never happened, so there's nothing meaningful to report about it mid-flight.
    """
    user = control_db.queries.get_user_by_id(control_conn, current["user_id"])
    if user is None:
        # Can't happen in practice (the access token that got us past get_current_user names a real row), but a missing user is "nothing saved yet" either way,
        # not a 500 - same posture as every other read in this codebase that treats "row vanished" as an empty result, not a crash.
        return TelegramStatusOut(has_credentials=False, has_session=False)
    return TelegramStatusOut(
        has_credentials=user["telegram_api_id"] is not None and user["telegram_api_hash"] is not None,
        has_session=user["telegram_session_string"] is not None,
        session_ended=control_db.queries.telegram_session_ended(user),
    )


@router.post("/credentials", response_model=TelegramCredentialsOut, summary="Save your Telegram app credentials")
def set_credentials(
    body: TelegramCredentialsIn,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> TelegramCredentialsOut:
    """
    Save this account's own api_id/api_hash (from my.telegram.org), encrypted at rest.

    Doesn't validate the pair against Telegram itself - that only happens for real on the next step,
    send-code, since api_id/api_hash can only actually be checked by trying to use them.
    A non-numeric api_id is rejected here (400) since that's a client-side mistake this schema CAN catch cheaply;
    a numeric-but-wrong api_id is Telegram's problem to report, not this endpoint's to guess at.

    Callable again later to replace existing credentials - see set_telegram_credentials()'s own docstring (control_db/queries.py) for what doing so clears.
    """
    try:
        api_id = int(body.api_id)
    except ValueError:
        raise _reason(400, "api_id must be numeric.", "invalid_api_credentials")

    encrypted_api_id = encrypt_secret(str(api_id))
    encrypted_api_hash = encrypt_secret(body.api_hash)
    # encrypt_secret()'s signature is (str | None) -> (str | None) - generic enough to also encrypt an absent value (e.g. clearing a credential) elsewhere.
    # Here the inputs are str(api_id) and body.api_id, a required Pydantic field - both always str, so the result is always str too;
    # assert narrows that for the type checker and doubles as a guard if that ever stops being true
    # (these columns are nullable, so a silent None here would otherwise store NULL instead of failing loudly).
    assert encrypted_api_id is not None and encrypted_api_hash is not None
    control_db.queries.set_telegram_credentials(control_conn, current["user_id"], encrypted_api_id, encrypted_api_hash)
    return TelegramCredentialsOut()


@router.post("/link/send-code", response_model=TelegramSendCodeOut, summary="Start Telegram verification for your own phone number")
async def send_code(
    body: TelegramSendCodeIn,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> TelegramSendCodeOut:
    """
    Send a login code to `phone` via Telegram, using the api_id/api_hash this account already saved through POST /telegram/credentials.

    Discards any earlier still-pending handshake for this account first -
    calling send-code again is how you restart after a mistake (wrong phone, expired code, whatever), not something that stacks.
    """
    user = control_db.queries.get_user_by_id(control_conn, current["user_id"])
    if user is None or user["telegram_api_id"] is None or user["telegram_api_hash"] is None:
        raise _reason(
            409,
            "Save your Telegram api_id/api_hash first (POST /telegram/credentials) before requesting a code.",
            "telegram_credentials_missing",
        )

    api_id_ciphertext = user["telegram_api_id"]
    api_hash_ciphertext = user["telegram_api_hash"]
    # decrypt_secret()'s signature is (str | None) -> (str | None) - generic enough to also decrypt an absent value elsewhere.
    # Both ciphertexts here are already guaranteed non-None by the is-None check just above, so the decrypted results are too;
    # assert narrows that for the type checker rather than silently letting a None slip into int()
    # (which would raise its own, less informative TypeError) or into api_hash below.
    raw_api_id = decrypt_secret(api_id_ciphertext)
    raw_api_hash = decrypt_secret(api_hash_ciphertext)
    assert raw_api_id is not None and raw_api_hash is not None
    api_id = int(raw_api_id)
    api_hash = raw_api_hash

    await _discard_pending_link(current["user_id"])

    client = TelegramClient(StringSession(), api_id, api_hash, **client_options())
    try:
        await client.connect()
        sent = await client.send_code_request(body.phone)
    except ApiIdInvalidError:
        await client.disconnect()  # type: ignore[func-returns-value]  # Telethon stub gap - see _discard_pending_link()'s own comment on this exact pattern.
        raise _reason(400, "The saved api_id/api_hash pair isn't valid.", "invalid_api_credentials")
    except PhoneNumberInvalidError:
        await client.disconnect()  # type: ignore[func-returns-value]  # Telethon stub gap - see _discard_pending_link()'s own comment on this exact pattern.
        raise _reason(400, "That phone number isn't valid.", "telegram_invalid_phone")
    except FloodWaitError:
        await client.disconnect()  # type: ignore[func-returns-value]  # Telethon stub gap - see _discard_pending_link()'s own comment on this exact pattern.
        raise _reason(429, "Telegram is asking us to slow down. Wait a few minutes before trying again.", "telegram_flood_wait")

    # Diagnostics for the most common support question - "the request succeeded but no code arrived":
    # Telegram decides HOW to deliver the code, and the HTTP 200 only means Telegram accepted the request.
    #   SentCodeTypeApp  -> a message from the official "Telegram" service chat inside an app where this account is already logged in (NOT an SMS);
    #   SentCodeTypeSms / Call / FlashCall / MissedCall -> the phone network;
    #   SentCodeTypeSetUpEmailRequired / EmailCode -> Telegram wants an e-mail step this flow cannot perform.
    # Only the class names and the timeout are logged - never the phone number or anything code-related.
    # getattr: `sent` can also be a SentCodeSuccess / SentCodePaymentRequired, which carry no delivery type.
    delivery = getattr(sent, "type", None)
    next_delivery = getattr(sent, "next_type", None)
    logger.info(
        "Telegram login code requested for account %s: delivery=%s, next_delivery=%s, timeout=%ss",
        current["user_id"],
        type(delivery).__name__ if delivery is not None else type(sent).__name__,
        type(next_delivery).__name__ if next_delivery is not None else None,
        getattr(sent, "timeout", None),
    )

    async with _lock:
        _pending_links[current["user_id"]] = _PendingLink(client, body.phone, sent.phone_code_hash)
    return TelegramSendCodeOut(delivery=_delivery_category(sent))  # type: ignore[arg-type]  # str from a closed mapping; pydantic validates it against the Literal


@router.post("/link/confirm", response_model=TelegramConfirmOut, summary="Confirm the Telegram code (and password, if asked for)")
async def confirm(
    body: TelegramConfirmIn,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> TelegramConfirmOut:
    """
    Second half of the handshake started by send-code.

    First call (right after send-code): body.code set, body.password omitted.
    If the account has no 2FA password, this alone finishes the link.
    If it does, Telegram raises SessionPasswordNeededError - the pending link is kept open (awaiting_password=True) rather than discarded,
    and the response comes back {"linked": false, "needs_password": true} instead of an error, since this is an expected fork in the flow, not a failure.

    Second call (only if the first said needs_password):
    body.password set, body.code omitted - Telegram doesn't need the code again, just the password, against the SAME still-connected client.

    Either call finishing successfully: the session string is extracted, encrypted, and saved - the pending link is discarded either way, success or final failure.
    """
    async with _lock:
        pending = _pending_links.get(current["user_id"])

    if pending is None or pending.expired:
        await _discard_pending_link(current["user_id"])
        raise _reason(409, "No verification is in progress. Start again with /telegram/link/send-code.", "telegram_no_pending_link")

    if pending.attempts >= MAX_CONFIRM_ATTEMPTS:
        await _discard_pending_link(current["user_id"])
        raise _reason(429, "Too many attempts. Start again with /telegram/link/send-code.", "telegram_too_many_attempts")

    # A QR login only ever reaches confirm() for its password step; before the scan there is no code to confirm.
    if isinstance(pending, _PendingQrLink) and not pending.awaiting_password:
        raise _reason(409, "Scan the QR code with Telegram first.", "telegram_qr_not_scanned")

    try:
        if pending.awaiting_password:
            if not body.password:
                raise _reason(400, "This account needs its Telegram password to finish linking.", "telegram_password_required")
            await pending.client.sign_in(password=body.password)
        else:
            if not body.code:
                raise _reason(400, "The Telegram code is required.", "telegram_code_required")
            try:
                await pending.client.sign_in(pending.phone, code=body.code, phone_code_hash=pending.phone_code_hash)
            except SessionPasswordNeededError:
                pending.awaiting_password = True
                return TelegramConfirmOut(linked=False, needs_password=True)
    except (PhoneCodeInvalidError, PasswordHashInvalidError):
        pending.attempts += 1
        reason = "telegram_invalid_password" if pending.awaiting_password else "telegram_invalid_code"
        raise _reason(400, "That wasn't correct.", reason)
    except PhoneCodeExpiredError:
        await _discard_pending_link(current["user_id"])
        raise _reason(400, "That code expired. Start again with /telegram/link/send-code.", "telegram_code_expired")
    except FloodWaitError:
        raise _reason(429, "Telegram is asking us to slow down. Wait a few minutes before trying again.", "telegram_flood_wait")

    await _save_session_and_discard(current["user_id"], pending, control_conn)
    return TelegramConfirmOut(linked=True)


def _load_credentials_or_409(control_conn: Connection, user_id: int) -> tuple[int, str]:
    """This account's decrypted (api_id, api_hash), or the same 409 send-code gives when they have not been saved yet."""
    user = control_db.queries.get_user_by_id(control_conn, user_id)
    if user is None or user["telegram_api_id"] is None or user["telegram_api_hash"] is None:
        raise _reason(
            409,
            "Save your Telegram api_id/api_hash first (POST /telegram/credentials) before requesting a QR code.",
            "telegram_credentials_missing",
        )
    raw_api_id = decrypt_secret(user["telegram_api_id"])
    raw_api_hash = decrypt_secret(user["telegram_api_hash"])
    assert raw_api_id is not None and raw_api_hash is not None  # both ciphertexts were just checked non-None
    return int(raw_api_id), raw_api_hash


@router.post("/qr/start", response_model=TelegramQrStartOut, summary="Start linking Telegram by scanning a QR code")
async def qr_start(
    response: Response,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> TelegramQrStartOut:
    """
    Alternative to send-code/confirm that needs no login code: connect, ask Telegram for a login token, return it as a QR picture,
    and keep waiting for the scan in the background (see this module's docstring, "The QR alternative").

    Discards any earlier pending login first (code or QR) - starting again is how you restart after any mistake.
    Requires the api_id/api_hash from POST /telegram/credentials, like send-code.
    """
    api_id, api_hash = _load_credentials_or_409(control_conn, current["user_id"])
    await _discard_pending_link(current["user_id"])

    client = TelegramClient(StringSession(), api_id, api_hash, **client_options())
    try:
        await client.connect()
        qr = await client.qr_login()
    except ApiIdInvalidError:
        await client.disconnect()  # type: ignore[func-returns-value]  # Telethon stub gap - see _discard_pending_link()'s own comment on this exact pattern.
        raise _reason(400, "The saved api_id/api_hash pair isn't valid.", "invalid_api_credentials")
    except FloodWaitError:
        await client.disconnect()  # type: ignore[func-returns-value]  # Telethon stub gap - see _discard_pending_link()'s own comment on this exact pattern.
        raise _reason(429, "Telegram is asking us to slow down. Wait a few minutes before trying again.", "telegram_flood_wait")

    pending = _PendingQrLink(client, qr)
    pending.task = asyncio.create_task(_qr_wait_loop(pending))
    async with _lock:
        _pending_links[current["user_id"]] = pending

    logger.info("Telegram QR login started for account %s.", current["user_id"])  # never the token or the image
    response.headers["Cache-Control"] = "no-store"
    return TelegramQrStartOut(image=pending.image)


@router.post("/qr/poll", response_model=TelegramQrPollOut, summary="Check whether the QR code has been scanned")
async def qr_poll(
    response: Response,
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> TelegramQrPollOut:
    """
    Report how this account's QR login is going (states: see TelegramQrPollOut).
    Cheap and non-blocking - the waiting happens in the background task.

    "scanned" is never returned as such: the poll that notices it saves the session and answers "linked".
    The terminal states (linked, expired, error) also clear the pending entry, so the next call answers "none".
    """
    response.headers["Cache-Control"] = "no-store"
    user_id = current["user_id"]
    async with _lock:
        pending = _pending_links.get(user_id)

    if not isinstance(pending, _PendingQrLink):
        return TelegramQrPollOut(state="none")

    if pending.expired or pending.qr_state == "expired":
        await _discard_pending_link(user_id)
        return TelegramQrPollOut(state="expired")
    if pending.qr_state == "error":
        await _discard_pending_link(user_id)
        return TelegramQrPollOut(state="error")
    if pending.qr_state == "scanned":
        await _save_session_and_discard(user_id, pending, control_conn)
        return TelegramQrPollOut(state="linked")
    if pending.qr_state == "needs_password":
        return TelegramQrPollOut(state="needs_password")
    return TelegramQrPollOut(state="waiting", image=pending.image)


@router.delete("/qr", response_model=TelegramUnlinkOut, summary="Cancel a QR login in progress")
async def qr_cancel(current: DecodedAccessToken = Depends(get_current_user)) -> TelegramUnlinkOut:
    """
    Stop waiting for the scan and drop the Telegram connection (the person pressed Back).

    Only cancels a pending QR login - a pending login CODE belonging to the same account is left alone.
    Idempotent: 200 whether or not one existed.
    Reuses TelegramUnlinkOut, the empty "done" body DELETE /telegram/session also returns.
    """
    async with _lock:
        pending = _pending_links.get(current["user_id"])
    if isinstance(pending, _PendingQrLink):
        await _discard_pending_link(current["user_id"])
    return TelegramUnlinkOut()


async def _end_session_in_telegram(control_conn: Connection, user_id: int) -> bool:
    """
    End this account's stored session inside Telegram (auth.logOut).
    True when it is gone afterwards - or when there was nothing linked to end.

    Best effort in one specific way: values that cannot be decrypted (a rotated FERNET_KEY, say) or a Telegram that cannot be reached give False, never an error,
    because "Unlink Telegram" must always work from our side.
    Telegram/network failures are handled inside telegram_sessions.log_out();
    it deliberately does NOT swallow unexpected exceptions, so a programming error (or a test that forgot to fake Telegram) still fails loudly.
    """
    user = control_db.queries.get_user_by_id(control_conn, user_id)
    if user is None or not (user["telegram_api_id"] and user["telegram_api_hash"] and user["telegram_session_string"]):
        return True
    try:
        raw_api_id = decrypt_secret(user["telegram_api_id"])
        raw_api_hash = decrypt_secret(user["telegram_api_hash"])
        raw_session = decrypt_secret(user["telegram_session_string"])
    except InvalidToken:
        logger.warning("Could not decrypt the saved Telegram values during unlink for user %d; unlinking locally only", user_id)
        return False
    assert raw_api_id is not None and raw_api_hash is not None and raw_session is not None  # all three were just checked non-empty
    return await telegram_sessions.log_out(int(raw_api_id), raw_api_hash, raw_session)


@router.delete("/session", response_model=TelegramUnlinkOut, summary="Unlink your Telegram account")
async def unlink(
    current: DecodedAccessToken = Depends(get_current_user),
    control_conn: Connection = Depends(get_control_db),
) -> TelegramUnlinkOut:
    """
    Disconnect this account's Telegram session,
    keeping its saved api_id/api_hash so relinking can start straight from the phone step instead of asking for credentials again -
    see clear_telegram_session()'s own docstring (control_db/queries.py) for why credentials and session are cleared separately
    rather than together the way set_telegram_credentials() clears the session as a side effect of a NEW credentials pair.

    Does NOT touch archive_db_ref or delete anything already archived - unlinking Telegram and losing your archived history are unrelated actions,
    and this endpoint is deliberately scoped to only the former.

    Discards any in-progress send-code/confirm handshake first: if a relink attempt happened to be mid-flight
    (unusual - the linked step isn't normally reachable while one is pending - but not impossible if a second tab/device kicked one off),
    it would otherwise sit orphaned in memory until PENDING_LINK_TTL_SECONDS.

    Also ends TeleVault's session INSIDE Telegram (auth.logOut), so it disappears from the person's Settings -> Devices instead of lingering there forever
    (until this was added, unlinking only forgot the session locally).
    Best effort by design: if Telegram cannot be reached, or the saved values cannot be decrypted,
    the account is still unlinked here - a person must always be able to disconnect from our side -
    and the response says `ended_in_telegram: false` so the UI can tell them to remove the entry in Telegram themselves.
    A session Telegram already considers dead counts as ended.

    Idempotent - returns the same 200 whether or not a session actually existed to clear (see clear_telegram_session()'s own docstring).
    The only failure mode is the account itself no longer existing, which can't happen in practice
    (get_current_user already named a real row) but is handled the same "not a crash" way get_status() above does, rather than assuming it can't happen.

    Refuses (409) while THIS account's live archiver or a backfill is running - see api.process_utils.running_process_reason().
    Checked before _discard_pending_link()/clear_telegram_session() below, not after:
    there is nothing to undo if this refuses, so there is no reason to touch either first.
    """
    reason = running_process_reason(heartbeat_path(current["user_id"]), backfill_status_path(current["user_id"]))
    if reason is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Stop the userbot and any running backfill before unlinking Telegram - it's still using this session.",
                "reason": reason,
            },
        )

    await _discard_pending_link(current["user_id"])

    # Log out in Telegram BEFORE forgetting the session locally: afterwards we would no longer have the string to log out with.
    ended_in_telegram = await _end_session_in_telegram(control_conn, current["user_id"])

    control_db.queries.clear_telegram_session(control_conn, current["user_id"])
    return TelegramUnlinkOut(ended_in_telegram=ended_in_telegram)