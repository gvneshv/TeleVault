"""Response model of GET /api/alerts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class AlertsOut(BaseModel):
    """
    What the app should tell the person right now, in one small answer polled about once a minute.

    `server_time`: the server's clock at the moment of the answer.
    The client keeps it as "everything up to here has been seen" instead of its own clock, so a phone with a wrong clock cannot hide or invent alerts.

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
    deleted_count: int | None
    deleted_latest_at: datetime | None
    archiver: Literal["running", "stopped", "session_ended", "not_ready"]