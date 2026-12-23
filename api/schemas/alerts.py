"""Response model of GET /api/alerts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


NoteKind = Literal[
    "deleted",
    "edited",
    "backfill_done",
    "backfill_failed",
    "disk_almost_full",
    "disk_full",
    "admin_disk_almost_full",
    "admin_disk_full",
    "admin_login_throttled",
    "files_wiped",
    "media_saved_all",
    "media_saved_partial",
]


class NoteOut(BaseModel):
    """
    One thing that happened, as a pointer: enough to say it in a sentence and to open the right place, never the content.

    `id` is stable for the same event (the client remembers which ids were read).
    Event notes are tied to the event ("del:<message id>", "edit:<edit id>", "bf:<run id>", an hour bucket for throttling);
    a state note is tied to the level ("disk:almost", "disk:full", "adm-disk:<user id>:full"), so it comes back only when the level changes.

    `chat_id` + `message_id` (the archive's own id) are what `#/chats/<chat_id>/m/<message_id>` needs.
    `chat_name` is the person's own chat name, shown only to them: it is deliberately NOT meant for a push payload
    (a push service is a third party; see the Web Push step).
    "files_wiped" is the person's own note that the administrator removed their saved files (it names no one and no chat).
    "media_saved_all" / "media_saved_partial": the archiver worked off the files that were waiting; `count` = saved, `not_saved_count` = refused or failed
    (partial means at least one was not saved).
    Counts only.
    `user_id` / `username` are set on admin notes, `count` is the number of messages a backfill saved or of blocked login attempts.
    """

    id: str
    kind: NoteKind
    at: datetime
    chat_id: int | None = None
    chat_name: str | None = None
    message_id: int | None = None
    user_id: int | None = None
    username: str | None = None
    count: int | None = None
    not_saved_count: int | None = None


class AlertsOut(BaseModel):
    """
    What the app should tell the person right now, in one small answer polled about once a minute.

    `server_time`: the server's clock at the moment of the answer.
    The client keeps it as "everything up to here has been seen" instead of its own clock, so a phone with a wrong clock cannot hide or invent alerts.

    `notes` / `notes_omitted`: the individual events and states behind the bell, newest first (see NoteOut).
    Events are listed only when the client sent `notes_since`; state notes (storage almost full or full, and for an admin the other accounts') are always evaluated.
    `notes_omitted` counts events after `notes_since` that did not fit the list, so the page can say "and N more".

    `deleted_count` / `deleted_latest_at`: messages flagged as deleted after the `deleted_since` the client sent.
    `deleted_count` is None when no `deleted_since` was sent (the first run on a device: nothing is "new" yet, the client just takes `server_time`)
    or when the archive cannot be read right now; never 0 for "unknown".

    `archiver`:
        "running"        the archiver's heartbeat is fresh
        "stopped"        the account is ready (Telegram linked, archive created) but nothing is archiving: messages are NOT being saved
        "session_ended"  Telegram rejected the saved session: it must be linked again, starting the archiver cannot help
        "not_ready"      Telegram is not linked or there is no archive yet: setup is still in progress, there is nothing to alert about
    """

    server_time: datetime
    notes: list[NoteOut] = []
    notes_omitted: int = 0
    deleted_count: int | None
    deleted_latest_at: datetime | None
    archiver: Literal["running", "stopped", "session_ended", "not_ready"]