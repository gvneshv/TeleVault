"""
Request/response models for api/routes/admin.py.

AdminUserOut is deliberately a DIFFERENT shape from auth.py's UserOut, not a superset built by adding fields to it:
UserOut is "your own profile, as you'd see it" (GET /auth/me);
AdminUserOut is "one row in an admin's user list" and needs a few things a self-view never would (is_locked, whether Telegram/an archive are set up at all)
while still never including password_hash or a live Telegram credential value - same exclusion,
different reason (an admin managing accounts has no more business reading someone's Telegram session string than that person's own profile view does).
"""

from datetime import datetime

from pydantic import BaseModel, Field

from utils.validation import MEDIA_LIMIT_MAX_GB, MEDIA_LIMIT_MIN_GB, USERNAME_MAX_LENGTH


class AdminUserOut(BaseModel):
    """One row of GET /admin/users.
    has_telegram_session / has_archive are booleans, never the underlying values - see this module's own docstring for why.

    `telegram_session_ended` refines `has_telegram_session`: a session string is still saved, but Telegram has rejected it (the person ended it under Settings -> Devices),
    so the account is NOT really linked any more and has to link again.
    Without it the list kept saying "linked" for a dead session."""

    id: int
    username: str
    is_admin: bool
    is_locked: bool
    created_at: datetime
    last_login_at: datetime | None
    has_telegram_session: bool
    telegram_session_ended: bool = False
    has_archive: bool


class AdminUserListOut(BaseModel):
    users: list[AdminUserOut]


class AdminActionOut(BaseModel):
    """Returned by POST /admin/users/{id}/lock and /unlock - deliberately minimal (the action either happened or the route already raised),
    same shape as api/schemas/telegram.py's TelegramUnlinkOut for the same reason."""

    ok: bool = True


class AdminUserDeleteOut(BaseModel):
    """Returned by DELETE /admin/users/{id}.
    Echoes back which username was deleted
    (the id alone doesn't confirm THIS was the account the caller meant, and there's no row left afterward to look it up from again)."""

    deleted: bool = True
    username: str


class AdminInviteCreateIn(BaseModel):
    """Body for POST /admin/invites. expires_hours mirrors scripts/manage_admin.py's own --expires-hours default (24)."""

    expires_hours: int = Field(default=24, ge=1, le=24 * 30, description="Invite lifetime in hours (1 to 720, i.e. up to 30 days).")


class AdminInviteOut(BaseModel):
    """Returned by POST /admin/invites.
    `token` is the whole invite - shown exactly once, at creation,
    same as scripts/manage_admin.py's create-invite subcommand prints it exactly once to the terminal and never again;
    there is no GET endpoint that can recover a token already handed out (see GET /admin/invites' own docstring for what it returns instead)."""

    token: str
    expires_at: datetime


class AdminInviteListItemOut(BaseModel):
    """One row of GET /admin/invites. Deliberately omits `token` itself -
    see AdminInviteOut's own docstring for why a past invite's token can never be re-displayed, only its metadata."""

    id: int
    expires_at: datetime
    used_at: datetime | None
    used_by_username: str | None


class AdminInviteListOut(BaseModel):
    invites: list[AdminInviteListItemOut]

class AdminStorageUserOut(BaseModel):
    """One account's row in GET /admin/storage: byte counts only, never a name of a chat, a file or a message.

    `has_archive`: whether the account has an archive at all; the Storage card offers "Remove files" only for those (`database_bytes` can also be None when an archive just cannot be measured).
    `is_admin`: an admin account (the caller's own, or another admin's) is never offered "Remove files":
    the server refuses it with 400 (owners clear their own files in Settings -> Files), so a button there could only fail.
    `files_bytes`: what the account's downloaded files take on disk.
    `database_bytes`: the size of its archive database (messages, edit history ...); None when the account has no archive or it cannot be measured right now.
    `limit_bytes` is the same for every account today (MEDIA_ACCOUNT_LIMIT_GB);
    it is repeated per row so the page needs no second lookup and a future per-account limit changes only this value.
    `files_percent` is files_bytes against that limit, rounded down, and may exceed 100 (files stored before a lowered limit stay)."""

    id: int
    username: str
    is_locked: bool
    is_admin: bool
    has_archive: bool
    files_bytes: int
    database_bytes: int | None
    limit_bytes: int
    limit_is_custom: bool
    files_percent: int


class AdminStorageServerOut(BaseModel):
    """The disk the data directory lives on, plus how much of it is TeleVault's own account files."""

    total_bytes: int
    used_bytes: int
    free_bytes: int
    accounts_files_bytes: int
    # Every archive database plus the control database, from the PostgreSQL server's catalogue.
    databases_bytes: int
    # STORAGE_BUDGET_GB in bytes, or None when the admin has not set one.
    # With it, "TeleVault's share" is measured against it, not against the whole disk.
    budget_bytes: int | None


class AdminStorageOut(BaseModel):
    server: AdminStorageServerOut
    default_limit_bytes: int
    users: list[AdminStorageUserOut]


class AdminMediaLimitIn(BaseModel):
    """PUT /admin/users/{id}/media-limit.
    `limit_gb` in GB counted like MEDIA_ACCOUNT_LIMIT_GB (1024 cubed); null puts the account back on the default."""

    limit_gb: int | None = Field(default=None, ge=MEDIA_LIMIT_MIN_GB, le=MEDIA_LIMIT_MAX_GB)


class AdminWipeFilesIn(BaseModel):
    """POST /admin/users/{id}/wipe-files.
    `confirm_username` must equal the target's username exactly: the UI makes the admin type it, and the server checks it again,
    so a script or a stale page cannot wipe an account's files by a bare POST.
    Bounded like every client-supplied string."""

    confirm_username: str = Field(max_length=USERNAME_MAX_LENGTH)


class AdminWipeFilesOut(BaseModel):
    """What a wipe did: `files_removed` stored files marked as removed (and deleted from the disk),
    `bytes_freed` measured on the disk before and after (not the sizes Telegram declared)."""

    files_removed: int
    bytes_freed: int
