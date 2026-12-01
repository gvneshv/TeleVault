"""
backfill.py's live counters: the status file moves WHILE a chat is walked, not only when a chat ends.

Regression: the web UI's bar counts finished chats and the status file was only written between chats,
so a long chat whose messages were all skipped (already archived, say) changed nothing the UI could see for minutes - a working run looked hung.
"""

import json

import backfill
from tests.integration.test_backfill_blocklist import telegram  # noqa: F401  (shared fixture)


def _read_status() -> dict:
    assert backfill._status_file is not None
    return json.loads(backfill._status_file.read_text())


def test_the_counters_move_inside_a_chat_whose_messages_are_all_skipped(telegram):  # noqa: F811
    seen: dict[int, tuple[int, int]] = {}

    def watch(chat_id, message_id):
        # Just before message 101 / 201 is handed out, the walk has finished a whole page: the file must already say so.
        if message_id in (101, 201):
            status = _read_status()
            seen[message_id] = (status["messages_checked"], status["messages_stored"])

    # "" with no file is a sticker-like message: nothing to archive, so every single message is skipped and nothing is ever stored.
    fake, status = telegram({11: [""] * 250}, setup=lambda f: setattr(f, "before_message", watch))

    assert seen == {101: (100, 0), 201: (200, 0)}
    assert (status["messages_checked"], status["messages_stored"]) == (250, 0)


def test_stored_messages_are_counted_apart_from_skipped_ones(telegram):  # noqa: F811
    _, status = telegram({11: ["a", "", "b", ""], 12: ["c", ""]})

    assert (status["messages_checked"], status["messages_stored"]) == (6, 3)