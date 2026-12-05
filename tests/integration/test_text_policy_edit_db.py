"""
The Text switch (Settings -> Files) and version tracking of files (migration i6d0f4b8c137).

Two rules are tested here against a real PostgreSQL:
  * with Text off a new message is recorded WITHOUT its words (messages.text_withheld), call labels excepted;
  * an edit is a version step when the words OR the file changed; the replaced file is kept in message_media_history,
    and every edit is judged by the switches in force when it happens.
"""

from datetime import timedelta

import sqlalchemy as sa

import db.queries as q
import db.read_queries as rq
from tests.helpers import T0

ALL_KINDS = ["photo", "video", "audio", "voice", "document"]


def ensure_chat(conn):
    q.upsert_chat(conn, chat_id=11, name="c", chat_type="private")


def post(conn, tg_id=1, text: str | None = "hello", **kw):
    ensure_chat(conn)
    message_id = q.insert_message(conn, tg_message_id=tg_id, chat_id=11, sender_id=5, text=text, date=T0, **kw)
    assert message_id is not None
    return message_id


def row(conn, mid):
    return conn.execute(sa.text("SELECT text, text_withheld, is_edited FROM messages WHERE id = :m"), {"m": mid}).mappings().one()


def edits(conn, mid):
    return conn.execute(
        sa.text("SELECT * FROM message_edits WHERE message_id = :m ORDER BY id"), {"m": mid}
    ).mappings().all()


def live_media(conn, mid):
    return conn.execute(sa.text("SELECT * FROM message_media WHERE message_id = :m"), {"m": mid}).mappings().first()


def detail_edits(conn, mid):
    detail = rq.get_message_detail(conn, mid)
    assert detail is not None
    return detail["edits"]


def history(conn, mid):
    return conn.execute(sa.text("SELECT * FROM message_media_history WHERE message_id = :m ORDER BY edit_id"), {"m": mid}).mappings().all()


def edit(conn, text, kind=None, tg_id=None, size=100, at=None):
    return q.record_edit(
        conn, 1, 11, text, at, track_media=True, media_kind=kind, media_size=size if kind else None, media_tg_id=tg_id
    )


class TestTextSwitch:
    def test_text_is_stored_by_default(self, archive):
        mid = post(archive.conn)
        assert row(archive.conn, mid)["text"] == "hello"
        assert row(archive.conn, mid)["text_withheld"] is False

    def test_text_off_records_the_message_without_its_words(self, archive):
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text="secret")
        stored = row(archive.conn, mid)
        assert stored["text"] is None
        assert stored["text_withheld"] is True

    def test_an_empty_message_is_not_marked_withheld(self, archive):
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text=None, media_kind="photo", media_size=5)
        assert row(archive.conn, mid)["text_withheld"] is False

    def test_a_call_label_is_data_about_the_message_and_is_kept(self, archive):
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text="[Missed call]", service=True)
        assert row(archive.conn, mid)["text"] == "[Missed call]"

    def test_policy_reports_text_and_switching_back_on_keeps_old_gaps(self, archive):
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        assert q.get_media_policy(archive.conn)["text"] is False
        mid = post(archive.conn, text="gone")
        q.save_media_policy(archive.conn, ALL_KINDS, text=True)
        assert q.get_media_policy(archive.conn)["text"] is True
        # The words that were not saved cannot come back.
        assert row(archive.conn, mid)["text"] is None

    def test_text_off_does_not_touch_files(self, archive):
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text="x", media_kind="photo", media_size=5)
        assert live_media(archive.conn, mid)["status"] == "pending"


class TestFileEdits:
    def test_replacing_the_file_is_an_edit_even_if_the_words_are_the_same(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=10, media_tg_id=1)
        assert edit(archive.conn, "hello", "photo", tg_id=2)
        recorded = edits(archive.conn, mid)
        assert len(recorded) == 1 and recorded[0]["file_changed"] is True
        assert recorded[0]["old_text"] == "hello" and recorded[0]["new_text"] == "hello"
        assert row(archive.conn, mid)["is_edited"] is True

    def test_the_old_file_is_kept_under_its_old_id(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=10, media_tg_id=1)
        old_id = live_media(archive.conn, mid)["id"]
        edit(archive.conn, "hello", "video", tg_id=2)
        kept = history(archive.conn, mid)
        assert [h["id"] for h in kept] == [old_id]
        assert kept[0]["kind"] == "photo"
        assert live_media(archive.conn, mid)["kind"] == "video"
        assert live_media(archive.conn, mid)["id"] != old_id

    def test_the_same_file_id_is_no_edit(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=10, media_tg_id=1)
        edit(archive.conn, "hello", "photo", tg_id=1)
        assert edits(archive.conn, mid) == []
        assert row(archive.conn, mid)["is_edited"] is False

    def test_a_file_without_a_fingerprint_is_learned_not_called_replaced(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=10)
        edit(archive.conn, "hello", "photo", tg_id=7)
        assert edits(archive.conn, mid) == []
        assert live_media(archive.conn, mid)["tg_media_id"] == 7
        # ... and now a different id IS a replacement.
        edit(archive.conn, "hello", "photo", tg_id=8)
        assert len(edits(archive.conn, mid)) == 1

    def test_adding_and_removing_a_file(self, archive):
        mid = post(archive.conn)
        edit(archive.conn, "hello", "photo", tg_id=1)
        assert live_media(archive.conn, mid)["kind"] == "photo"
        edit(archive.conn, "hello", None)
        assert live_media(archive.conn, mid) is None
        steps = edits(archive.conn, mid)
        assert [s["file_changed"] for s in steps] == [True, True]
        assert len(history(archive.conn, mid)) == 1  # nothing to keep for "added"

    def test_a_switched_off_type_is_recorded_as_not_saved(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=10, media_tg_id=1)
        q.save_media_policy(archive.conn, ["photo", "video", "voice", "document"])  # audio off
        edit(archive.conn, "hello", "audio", tg_id=2)
        assert live_media(archive.conn, mid)["status"] == "skipped"

    def test_every_edit_counts_and_uses_the_settings_of_its_moment(self, archive):
        """text -> text+audio (audio off) -> text+video -> words changed: three of three edits are recorded."""
        mid = post(archive.conn, text="one")
        q.save_media_policy(archive.conn, ["photo", "video", "voice", "document"])
        edit(archive.conn, "one", "audio", tg_id=1)
        assert live_media(archive.conn, mid)["status"] == "skipped"
        edit(archive.conn, "one", "video", tg_id=2)
        assert live_media(archive.conn, mid)["status"] == "pending"
        edit(archive.conn, "two", "video", tg_id=2)
        assert len(edits(archive.conn, mid)) == 3
        assert row(archive.conn, mid)["text"] == "two"

    def test_without_track_media_only_words_count(self, archive):
        """Backfill-style callers do not describe the file; they must never replace it."""
        mid = post(archive.conn, media_kind="photo", media_size=10, media_tg_id=1)
        q.record_edit(archive.conn, 1, 11, "hello")
        assert edits(archive.conn, mid) == []
        assert live_media(archive.conn, mid)["kind"] == "photo"


class TestTextEdits:
    def test_unchanged_text_is_kept_whatever_the_switch_says_now(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=1, media_tg_id=1)
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        edit(archive.conn, "hello", "photo", tg_id=2)
        assert row(archive.conn, mid)["text"] == "hello"
        assert row(archive.conn, mid)["text_withheld"] is False

    def test_text_off_withholds_the_new_words_of_an_edit(self, archive):
        mid = post(archive.conn, text="before")
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        edit(archive.conn, "after")
        step = edits(archive.conn, mid)[0]
        assert step["old_text"] == "before" and step["new_text"] is None
        assert step["new_text_withheld"] is True and step["old_text_withheld"] is False
        assert row(archive.conn, mid)["text"] is None and row(archive.conn, mid)["text_withheld"] is True

    def test_an_edit_of_a_withheld_message_is_counted_by_telegrams_edit_date(self, archive):
        """The words are gone, but "this message was edited, and when" is still worth keeping."""
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text="secret")
        edit(archive.conn, "secret, edited", at=T0 + timedelta(minutes=1))
        step = edits(archive.conn, mid)[0]
        assert step["old_text"] is None and step["new_text"] is None
        assert step["old_text_withheld"] is True and step["new_text_withheld"] is True
        assert step["file_changed"] is False
        assert row(archive.conn, mid)["is_edited"] is True and row(archive.conn, mid)["text"] is None

    def test_every_later_edit_date_is_another_edit_and_a_repeat_is_not(self, archive):
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text="secret")
        first = T0 + timedelta(minutes=1)
        edit(archive.conn, "a", at=first)
        edit(archive.conn, "a", at=first)  # the same event delivered twice
        assert len(edits(archive.conn, mid)) == 1
        edit(archive.conn, "b", at=T0 + timedelta(minutes=2))
        assert len(edits(archive.conn, mid)) == 2

    def test_an_event_without_an_edit_date_is_not_counted_for_a_withheld_message(self, archive):
        """Without a date there is nothing to tell a real edit from a background update."""
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text="secret")
        edit(archive.conn, "secret, edited")
        assert edits(archive.conn, mid) == []

    def test_a_message_with_saved_words_is_still_judged_by_its_words(self, archive):
        """The edit-date rule is only for withheld words: an unchanged text with a new edit date is a link preview, not an edit."""
        mid = post(archive.conn, text="same")
        edit(archive.conn, "same", at=T0 + timedelta(minutes=1))
        assert edits(archive.conn, mid) == []

    def test_removing_the_words_of_a_withheld_message_is_counted(self, archive):
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text="secret")
        edit(archive.conn, None)
        step = edits(archive.conn, mid)[0]
        assert step["old_text_withheld"] is True and step["new_text_withheld"] is False

    def test_a_file_change_to_a_withheld_message_is_counted(self, archive):
        q.save_media_policy(archive.conn, ALL_KINDS, text=False)
        mid = post(archive.conn, text="secret", media_kind="photo", media_size=1, media_tg_id=1)
        edit(archive.conn, "secret", "video", tg_id=2)
        assert edits(archive.conn, mid)[0]["file_changed"] is True


class TestReading:
    def test_each_edit_knows_the_file_before_and_after(self, archive):
        mid = post(archive.conn, text="a", media_kind="photo", media_size=1, media_tg_id=1)
        edit(archive.conn, "a", "video", tg_id=2)
        edit(archive.conn, "b", "video", tg_id=2)  # words only
        edit(archive.conn, "b", None)  # file removed
        steps = detail_edits(archive.conn, mid)
        kinds = [(s["old_file"] and s["old_file"]["kind"], s["new_file"] and s["new_file"]["kind"]) for s in steps]
        assert kinds == [("photo", "video"), ("video", "video"), ("video", None)]
        assert steps[0]["old_file"]["history_id"] is not None
        assert steps[1]["new_file"]["history_id"] is not None  # the video was replaced later, so it is a kept file
        assert steps[2]["new_file"] is None

    def test_an_unedited_message_has_no_edits(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=1, media_tg_id=1)
        assert detail_edits(archive.conn, mid) == []

    def test_the_kept_file_can_be_looked_up(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=1, media_tg_id=1)
        old_id = live_media(archive.conn, mid)["id"]
        edit(archive.conn, "hello", "video", tg_id=2)
        kept = rq.get_media_history_record(archive.conn, old_id)
        assert kept is not None and kept["kind"] == "photo"
        assert rq.get_media_history_record(archive.conn, 987654) is None

    def test_kept_files_count_in_disk_usage(self, archive):
        mid = post(archive.conn, media_kind="photo", media_size=1, media_tg_id=1)
        archive.conn.execute(sa.text("UPDATE message_media SET status='stored', file_path='users/1/media/x', size_bytes=300 WHERE message_id=:m"), {"m": mid})
        archive.conn.commit()
        before = rq.get_media_usage(archive.conn)
        edit(archive.conn, "hello", "video", tg_id=2)
        after = rq.get_media_usage(archive.conn)
        assert (before["stored_files"], before["stored_bytes"]) == (1, 300)
        assert (after["stored_files"], after["stored_bytes"]) == (1, 300)  # kept, not lost
        assert q.stored_media_bytes(archive.conn) == 300

    def test_purging_a_chat_takes_the_kept_files_with_it(self, archive):
        """The paths of earlier versions must be collected (so the files leave the disk) and their rows must go with the chat."""
        mid = post(archive.conn, media_kind="photo", media_size=1, media_tg_id=1)
        archive.conn.execute(sa.text("UPDATE message_media SET status='stored', file_path='users/1/media/old', size_bytes=3 WHERE message_id=:m"), {"m": mid})
        archive.conn.commit()
        edit(archive.conn, "hello", "video", tg_id=2)
        assert q._stored_media_paths(archive.conn, "m.chat_id = :c", {"c": 11}) == ["users/1/media/old"]
        archive.conn.rollback()
        q.purge_chat(archive.conn, 11)
        for table in ("message_media_history", "message_edits", "message_media", "messages"):
            assert archive.conn.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar() == 0, table