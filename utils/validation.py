"""
Input limits and format rules shared by the API schemas and the admin CLI.

Why this module exists
----------------------
Every value a client can send must have an upper bound.
An unbounded field is a cheap denial-of-service lever
(a 5000-character password is hashed by argon2 at full cost; a multi-megabyte "username" is stored, indexed and logged),
and before this module the password field was the clearest example: passlib refuses anything over 4096 characters by raising,
which surfaced as an unhandled HTTP 500 instead of a client error.

Keeping the numbers in one place means the API (api/schemas/*), the CLI (scripts/manage_admin.py), the HTML `maxlength` attributes in web/ and the tests all agree.
The HTML attributes cannot import Python, so web/ repeats the numbers - if you change one here, grep the web/ folder for the old value.

Registration vs login
---------------------
*Format* rules (the username pattern, the minimum password length) apply only where an account is CREATED.
Login only caps the length: tightening a format rule later must never lock out someone who registered under the old, looser one.

Changing a rule
---------------
Adding a new pattern rule is a one-line change to USERNAME_PATTERN (or a new constant here).
Remember that existing accounts are not re-validated, which is intended.
"""

import re

# --- Accounts ---------------------------------------------------------------------------------------------------------

USERNAME_MIN_LENGTH = 3
USERNAME_MAX_LENGTH = 32
# ASCII letters, digits, dot, underscore, hyphen.
# Deliberately ASCII-only: Unicode usernames invite look-alike (homoglyph) impersonation and normalisation headaches, and nothing in TeleVault needs them yet.
USERNAME_PATTERN = r"^[A-Za-z0-9._-]+$"
_USERNAME_RE = re.compile(USERNAME_PATTERN)

PASSWORD_MIN_LENGTH = 8
# 128 is generous (a 20-word passphrase fits) while keeping argon2's work per request bounded.
# Counted in characters, as Pydantic counts them; the byte length can be up to 4x that for non-ASCII text, still far below passlib's 4096 limit.
PASSWORD_MAX_LENGTH = 128

INVITE_TOKEN_MAX_LENGTH = 128  # tokens we generate are far shorter; this only bounds what an attacker can make us look up

# --- Telegram linking (values come from my.telegram.org / Telegram itself; Telegram stays the real validator) ---------

TELEGRAM_API_ID_MAX_LENGTH = 20  # a numeric string; real ids are ~7-10 digits
TELEGRAM_API_HASH_MAX_LENGTH = 64  # real hashes are 32 hex characters
TELEGRAM_PHONE_MAX_LENGTH = 32  # E.164 allows at most 15 digits plus "+", spaces and dashes
TELEGRAM_CODE_MAX_LENGTH = 16  # login codes are 5-6 digits
TELEGRAM_2FA_PASSWORD_MAX_LENGTH = 256  # Telegram's own cloud-password limit is not documented to us; this is a sanity bound
TELEGRAM_DEVICE_HASH_MAX_LENGTH = 21  # Telegram's session id is an int64 (up to 19 digits plus a sign); web/js/views/settings.js sends it back verbatim
TELEGRAM_DEVICE_HASH_PATTERN = r"^-?[0-9]{1,20}$"  # digits only: it is converted with int() and sent to Telegram, so nothing else may reach that far

# --- Ingest blocklist (api/routes/ingest.py) ---------------------------------------------------------------------------

# Telegram chat ids are 64-bit integers (marked ids such as -1001234567890 are well inside that); the archive stores them as BIGINT.
# Anything outside this range is not a chat id and would only make Postgres raise a numeric-overflow error, which must be a 422, not a 500.
TELEGRAM_CHAT_ID_MIN = -(2**63)
TELEGRAM_CHAT_ID_MAX = 2**63 - 1
# How many chats one account may block.
# A rule can only be created for a chat the archive already knows, so this is far above any real use
# (a very large account is in a few thousand chats at most); it exists so that "no upper bound" is never true of a write endpoint.
INGEST_BLOCKLIST_MAX_COUNT = 2000

# --- Ingest ignore rules: message text patterns (api/routes/ingest.py) -------------------------------------------------

# Counted in characters, as Pydantic counts them, AFTER surrounding whitespace is trimmed.
# A real rule is a phrase from an announcement ("ОГОЛОШЕНА ПОВІТРЯНА ТРИВОГА"); this only bounds what a client can make us store and compare against every message.
# web/ takes the number from the API response (GET /api/ingest/ignore-rules -> max_length) rather than repeating it in markup.
IGNORE_RULE_MAX_LENGTH = 200
# How many rules one account may have.
# EVERY text message of the account is compared with every rule that applies to its chat, so this bounds the per-message cost as well as the size of the Settings list.
IGNORE_RULE_MAX_COUNT = 200
# How many chats one rule may be restricted to ("apply to all chats" is a separate flag, not a list of every chat).
IGNORE_RULE_MAX_CHATS = 200

# --- Chat list: unread badges (db/read_queries.py) ---------------------------------------------------------------------
# The unread badge of a chat counts messages after the owner's Telegram read position, but never past this many:
# a chat that was never opened could otherwise make every refresh of the list (every 10 s) count tens of thousands of rows per chat.
# The API reports min(real count, UNREAD_COUNT_CAP); web/ shows the cap as "999+" (UNREAD_BADGE_MAX in views/chat-view.js repeats the number).
UNREAD_COUNT_CAP = 1000

# --- Senders: display names and name history (api/routes/senders.py) --------------------------------------------------

# A sender id is a Telegram user id, or a negative channel id for anonymous admin posts (see db/queries.py's upsert_sender()): the same 64-bit range as chat ids.
TELEGRAM_SENDER_ID_MIN = TELEGRAM_CHAT_ID_MIN
TELEGRAM_SENDER_ID_MAX = TELEGRAM_CHAT_ID_MAX
# Counted in characters, as Pydantic counts them.
# Telegram's own first-name and last-name limits are 64 each; a label is shown in a chat bubble header
# and in the chat-list preview, so a short one is the point.
# web/ repeats this number in the dialog's `maxlength`.
DISPLAY_NAME_MAX_LENGTH = 64
# How many chats may be marked "read automatically" (Settings -> Auto-read).
# A person follows a handful of news channels this way, not hundreds, and every chosen chat is one more place where TeleVault acts on the Telegram account
# (see handlers/on_auto_read.py for the pacing), so the ceiling is deliberately modest.
# web/ shows this number from the API's `max_count`, it does not repeat it.
AUTO_READ_MAX_CHATS = 50
# How many senders may carry a label.
# Like INGEST_BLOCKLIST_MAX_COUNT: far above real use, there so a write endpoint never has "no upper bound".
# The whole list is sent to the browser in one response (GET /api/senders/display-names), which is the other reason to keep it bounded.
DISPLAY_NAME_MAX_COUNT = 2000
# How many name-history entries one sender detail response carries (newest first).
# A person who renames a hundred times is already far out of the ordinary.
SENDER_HISTORY_MAX_ENTRIES = 100

# --- Downloaded files (media_downloader.py, api/routes/media.py) ---------------------------------------------------------

# The original name of a stored file, in characters, after utils.media_files.clean_file_name().
# Telegram allows far longer names; this is what is kept and offered back as the download name (the table also has a loose 255 CHECK as a last guard).
MEDIA_FILE_NAME_MAX_LENGTH = 200

# "Show dismissed" in Settings -> Files: how many files the list returns at most, and how many one "Skip for good" request may name.
DISMISSED_LIST_LIMIT = 500
GIVE_UP_MAX_IDS = 500

# One account's own file-storage limit, set by the admin (PUT /api/admin/users/{id}/media-limit), in GB counted like MEDIA_ACCOUNT_LIMIT_GB (1024 cubed).
# Whole numbers only, like the setting it overrides; the ceiling stops a typo from producing a value past BIGINT once multiplied into bytes.
MEDIA_LIMIT_MIN_GB = 1
MEDIA_LIMIT_MAX_GB = 100_000

# --- Chat view (api/routes/chats.py) ----------------------------------------------------------------------------------

# How many messages one window of a conversation may hold (GET /api/chats/{chat_id}/window).
# Same ceiling as the page size of the older list endpoints: a window is rendered into the DOM in one go, so it must stay small enough for a phone.
CHAT_WINDOW_DEFAULT = 50
CHAT_WINDOW_MAX = 200
# Internal message ids (messages.id, a BIGINT identity column starting at 1) used as cursors and anchors.
# Bounded for the same reason as the chat ids above: a value outside the column's range would make Postgres raise an overflow error, and that must be a 422.
MESSAGE_ID_MIN = 1
MESSAGE_ID_MAX = 2**63 - 1
# Telegram's own message ids (messages.tg_message_id), as a client may send them (POST /api/chats/{chat_id}/unread/dismiss).
# The bound is the column's range, not Telegram's: real ids are far smaller, and db.queries.dismiss_unread clamps the value to the newest archived id anyway.
TELEGRAM_MESSAGE_ID_MIN = 1
TELEGRAM_MESSAGE_ID_MAX = 2**63 - 1

# --- Retention (automatic cleanup) -------------------------------------------------------------------------------------
# The policy deletes archived messages older than N calendar months.
# It is destructive and cannot be undone, so every number here is a safeguard.
# See utils/retention_rules.py for how the confirmation and the per-run limit use them.
RETENTION_MIN_MONTHS = 1  # nothing shorter: a typo must not be able to wipe the recent past
RETENTION_MAX_MONTHS = 120  # ten years; anything longer is "never", i.e. leave the policy off
RETENTION_BATCH_SIZE = 1000  # messages deleted per transaction: short row locks, and the per-row counter trigger stays cheap
RETENTION_CONFIRM_TOLERANCE_MIN = 1000  # how many MORE messages than the owner confirmed a run may delete (messages keep ageing between preview and run)
RETENTION_CONFIRM_TOLERANCE_FRACTION = 0.10  # ...or this share of the confirmed count, whichever is larger
RETENTION_STEADY_RUN_MIN = 10_000  # after the confirmed first run: the most one run may delete without a new confirmation...
RETENTION_STEADY_RUN_FRACTION = 0.10  # ...or this share of the whole archive, whichever is larger (a clock jump or a long pause must not wipe years)
RETENTION_RUN_INTERVAL_HOURS = 24  # how often the archiver applies the policy
RETENTION_CHECK_INTERVAL_SECONDS = 60  # how often it looks whether a run is due (one single-row read)
RETENTION_COUNT_MAX = 2**63 - 1  # a client-sent message count (the confirmation): the column's range

# --- Search ------------------------------------------------------------------------------------------------------------

MAX_PINNED_CHATS = 10  # a pin list longer than this stops being a shortcut; also the upper bound on what the pin button can write
SEARCH_QUERY_MAX_LENGTH = 200  # message-text substring search; the pg_trgm scan cost grows with the pattern
CHAT_IDS_MAX_COUNT = 500  # how many chats one request may filter on
DATE_PARAM_MAX_LENGTH = 64  # an ISO 8601 timestamp with offset is ~32 characters

# --- Backfill ----------------------------------------------------------------------------------------------------------

# A chat given to backfill.py: a numeric id (at most 20 characters with its sign), an @username (32 + "@") or an invite-style link.
# web/js/views/backfill.js only ever sends numeric ids from its picker.
BACKFILL_CHAT_SELECTOR_MAX_LENGTH = 128
# How many chats one backfill may name.
# Each one becomes a `--chat` argument of the subprocess, so the bound also keeps the command line far below the OS limit (about 32 000 characters on Windows).
BACKFILL_CHATS_MAX_COUNT = CHAT_IDS_MAX_COUNT


def username_problem(username: str) -> str | None:
    """
    Return a human-readable reason `username` cannot be used for a new account, or None if it is fine.

    Used by the CLI, which has no Pydantic layer; the API gets the same rules declaratively through Field(...) in api/schemas/auth.py.
    """
    if not (USERNAME_MIN_LENGTH <= len(username) <= USERNAME_MAX_LENGTH):
        return f"Username must be {USERNAME_MIN_LENGTH}-{USERNAME_MAX_LENGTH} characters long."
    if not _USERNAME_RE.fullmatch(username):
        return "Username may only contain letters, digits, '.', '_' and '-'."
    return None

# The chat picker of the backfill dialog (dialog_catalog.py): how many chats of the account's Telegram chat list are kept and offered, and how long a name may be.
# A very large account is in a few thousand chats at most; the cap keeps the snapshot file, the API answer and the <select> bounded whatever Telegram returns.
# Telegram's own limit for a chat title is far below the name length (128 characters).
DIALOG_CATALOG_MAX_COUNT = 5000
DIALOG_CATALOG_NAME_MAX_LENGTH = 256