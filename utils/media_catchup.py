"""
The "your waiting files got saved" marker.

Why it exists
-------------
Files are downloaded only while the archiver runs, so a person who forgets to start it ends up with a backlog of 'pending' files.
When the archiver finally works that backlog off, the bell should say so - and say whether everything made it or some files were refused
(too big, no disk room, gone from Telegram), because the second case needs a look at Settings -> Files.

How it works
------------
The downloader (media_downloader.media_loop) runs inside the archiver process; the bell is answered by the API process.
They already coordinate through small files per account (utils/worker_paths.py), so this is one more of them:
when the backlog that existed at start-up is settled, the downloader writes `media_catchup.json`
({"finished_at", "saved", "not_saved"}) and the API turns it into a note.
No table, no migration.
The file holds only the LAST run: a person who missed two runs sees the newest one, which is the honest summary.

Scope (deliberately narrow)
---------------------------
Only the backlog present when the archiver started is tracked.
Files recorded afterwards (live messages, a backfill) are not, otherwise every incoming photo would ring the bell.
Counts only - never a chat name, a file name or a message text (a future Web Push payload leaves the server, so the note must be safe to send).
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# What counts as "saved" in the summary; every other outcome of the downloader is "not saved".
SAVED_STATUS = "stored"


class CatchUp:
    """Tallies the outcomes of one backlog.
    Pure bookkeeping: the downloader decides when the backlog is settled."""

    def __init__(self, watermark: int) -> None:
        self.watermark = watermark  # the highest message_media.id that was waiting at start-up
        self.saved = 0
        self.not_saved = 0

    def record(self, status: str, recorded: bool = True) -> None:
        """Count one settled file. An outcome nobody recorded (the message was deleted meanwhile, "Stop saving" was pressed) is not counted:
        the person asked for that, it is neither a success nor a miss."""
        if not recorded:
            return
        if status == SAVED_STATUS:
            self.saved += 1
        else:
            self.not_saved += 1

    @property
    def worth_a_note(self) -> bool:
        """False when nothing was settled by this run (the backlog vanished: all deleted or switched off) - a note would be an empty claim."""
        return (self.saved + self.not_saved) > 0


def write_marker(path: Path, tally: CatchUp, now: datetime | None = None) -> None:
    """Write the marker atomically (temporary file + rename), so the API never reads half a file.
    Never raises: a missing note must not stop downloads."""
    finished = (now or datetime.now(timezone.utc)).isoformat()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"finished_at": finished, "saved": tally.saved, "not_saved": tally.not_saved}), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.error("Could not write the media catch-up marker (%s).", type(exc).__name__)


def read_marker(path: Path) -> dict[str, Any] | None:
    """The marker as {"finished_at": datetime, "saved": int, "not_saved": int}, or None when there is none or it is unreadable/malformed."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        finished = datetime.fromisoformat(raw["finished_at"])
        saved, not_saved = int(raw["saved"]), int(raw["not_saved"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if finished.tzinfo is None:
        finished = finished.replace(tzinfo=timezone.utc)
    if saved < 0 or not_saved < 0:
        return None
    return {"finished_at": finished, "saved": saved, "not_saved": not_saved}
