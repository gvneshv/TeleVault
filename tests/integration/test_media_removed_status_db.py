"""
The 'removed' media status (migration k8f2b6d0e359): the schema, the probe an unmigrated archive answers, the wipe query itself, and the downgrade.

The API side (route, audit, note, refusals) is tests/api/test_admin_wipe_files_api.py.
"""

import os

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

import db
import db.queries as q
from tests.conftest import REPO_ROOT
from tests.helpers import T0

REVISION = "k8f2b6d0e359"
PREVIOUS_REVISION = "j7e1a5c9d248"


def scalar(conn, sql, **params):
    return conn.execute(sa.text(sql), params).scalar()


def stored_photo(conn, chat_id, tg_id, path):
    """A message with a photo row marked stored at `path` (no file needed: the query only touches rows).
    Returns the media id."""
    q.upsert_chat(conn, chat_id=chat_id, name=f"c{chat_id}", chat_type="private")
    q.insert_message(conn, tg_message_id=tg_id, chat_id=chat_id, sender_id=None, text=None, date=T0, media_kind="photo", media_size=3)
    media_id = scalar(conn, "SELECT mm.id FROM message_media mm JOIN messages m ON m.id = mm.message_id WHERE m.chat_id = :c AND m.tg_message_id = :t", c=chat_id, t=tg_id)
    conn.execute(sa.text("UPDATE message_media SET status = 'stored', file_path = :p WHERE id = :i"), {"p": path, "i": media_id})
    conn.commit()
    return media_id


class TestSchema:
    def test_the_migration_follows_the_previous_head_and_the_chain_has_one_head(self):
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
        script = ScriptDirectory.from_config(cfg)
        assert len(script.get_heads()) == 1
        assert script.get_revision(REVISION).down_revision == PREVIOUS_REVISION

    def test_both_status_constraints_accept_removed_without_a_path(self, archive):
        media_id = stored_photo(archive.conn, 1, 1, "users/1/media/1")
        archive.conn.execute(sa.text("UPDATE message_media SET status = 'removed', file_path = NULL WHERE id = :i"), {"i": media_id})
        archive.conn.commit()
        assert scalar(archive.conn, "SELECT status FROM message_media WHERE id = :i", i=media_id) == "removed"

    def test_a_removed_row_with_a_path_is_still_refused(self, archive):
        """ck_message_media_path: only a stored row has a path, so a half-done wipe cannot leave one behind."""
        media_id = stored_photo(archive.conn, 1, 1, "users/1/media/1")
        with pytest.raises(IntegrityError):
            archive.conn.execute(sa.text("UPDATE message_media SET status = 'removed' WHERE id = :i"), {"i": media_id})
        archive.conn.rollback()

    def test_the_declared_status_words_equal_the_migrated_ones(self, archive):
        """db/schema.py and the migration chain must list the same statuses for both tables.
        Alembic's autogenerate does NOT compare CHECK constraints, so its drift check cannot catch this: the words are compared directly."""
        import re

        from db.schema import message_media, message_media_history

        def words(text):
            return set(re.findall(r"'([a-z_]+)'", text))

        for table, name in ((message_media, "ck_message_media_status"), (message_media_history, "ck_message_media_history_status")):
            declared = next(c for c in table.constraints if isinstance(c, CheckConstraint) and c.name == name)
            migrated = scalar(archive.conn, "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = :n", n=name)
            assert "removed" in words(str(declared.sqltext))
            assert words(str(declared.sqltext)) == words(migrated), name

    def test_downgrade_turns_removed_into_unavailable_and_upgrade_restores_the_word(self, server_ready):
        from db.provisioning import provision_archive_database

        name = provision_archive_database(900_092).db_name
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.attributes["configure_logger"] = False
        os.environ["TELEVAULT_ALEMBIC_URL_OVERRIDE"] = db.server_database_url(name).render_as_string(hide_password=False)
        eng = sa.create_engine(db.server_database_url(name), poolclass=NullPool)
        try:
            with eng.connect() as conn:
                media_id = stored_photo(conn, 1, 1, "users/1/media/1")
                conn.execute(sa.text("UPDATE message_media SET status = 'removed', file_path = NULL WHERE id = :i"), {"i": media_id})
                conn.commit()
            command.downgrade(cfg, PREVIOUS_REVISION)
            with eng.connect() as conn:
                # Never 'pending': a downgrade must not make the downloader fetch wiped files again.
                assert scalar(conn, "SELECT status FROM message_media WHERE id = :i", i=media_id) == "unavailable"
                with pytest.raises(IntegrityError):
                    conn.execute(sa.text("UPDATE message_media SET status = 'removed' WHERE id = :i"), {"i": media_id})
                conn.rollback()
            command.upgrade(cfg, "head")
            with eng.connect() as conn:
                conn.execute(sa.text("UPDATE message_media SET status = 'removed' WHERE id = :i"), {"i": media_id})
                conn.commit()
        finally:
            eng.dispose()
            del os.environ["TELEVAULT_ALEMBIC_URL_OVERRIDE"]


class TestWipeQuery:
    def test_only_stored_rows_change_and_their_paths_come_back(self, archive):
        gone = stored_photo(archive.conn, 1, 1, "users/1/media/11")
        pending = stored_photo(archive.conn, 1, 2, "users/1/media/12")
        archive.conn.execute(sa.text("UPDATE message_media SET status = 'pending', file_path = NULL WHERE id = :i"), {"i": pending})
        archive.conn.commit()
        result = q.wipe_stored_media(archive.conn)
        assert result == {"files": 1, "media_paths": ["users/1/media/11"]}
        assert scalar(archive.conn, "SELECT status FROM message_media WHERE id = :i", i=gone) == "removed"
        assert scalar(archive.conn, "SELECT status FROM message_media WHERE id = :i", i=pending) == "pending"

    def test_an_empty_archive_wipes_nothing(self, archive):
        assert q.wipe_stored_media(archive.conn) == {"files": 0, "media_paths": []}

    def test_a_wiped_file_is_not_requeued_by_switching_its_type_on_but_a_skipped_one_is(self, archive):
        """The reason 'removed' is not 'skipped': save_media_policy() re-queues skipped files of a switched-on kind, which would re-download a wiped file."""
        wiped = stored_photo(archive.conn, 1, 1, "users/1/media/1")
        q.wipe_stored_media(archive.conn)
        withheld = stored_photo(archive.conn, 1, 2, "users/1/media/2")
        archive.conn.execute(sa.text("UPDATE message_media SET status = 'skipped', file_path = NULL WHERE id = :i"), {"i": withheld})
        archive.conn.commit()
        q.save_media_policy(archive.conn, ["photo", "video", "voice", "audio", "document"])
        assert scalar(archive.conn, "SELECT status FROM message_media WHERE id = :i", i=wiped) == "removed"
        assert scalar(archive.conn, "SELECT status FROM message_media WHERE id = :i", i=withheld) == "pending"  # the control: this one IS requeued

    def test_the_probe_sees_a_migrated_archive(self, archive):
        q._archives_with_removed_status.discard(archive.name)
        assert q.media_removed_status_ready(archive.conn) is True
