"""
Auto-read at the database level (db/auto_read.py, migration j7e1a5c9d248): the tables, the consent rule the worker relies on, and the save semantics.
"""

import os

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy.exc import IntegrityError
from sqlalchemy.pool import NullPool

import db
import db.auto_read as ar
from tests.conftest import REPO_ROOT

REVISION = "j7e1a5c9d248"
PREVIOUS_REVISION = "i6d0f4b8c137"

NEWS = {"chat_id": -1002, "name": "News", "chat_type": "channel"}
FAMILY = {"chat_id": -5, "name": "Family", "chat_type": "group"}


def scalar(conn, sql, **params):
    return conn.execute(sa.text(sql), params).scalar()


class TestSchema:
    def test_the_migration_follows_the_previous_head_and_the_chain_has_one_head(self):
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
        script = ScriptDirectory.from_config(cfg)
        assert len(script.get_heads()) == 1
        assert script.get_revision(REVISION).down_revision == PREVIOUS_REVISION

    def test_the_models_and_the_migration_agree(self, archive):
        from alembic.autogenerate import compare_metadata
        from alembic.migration import MigrationContext

        from db.schema import metadata

        ctx = MigrationContext.configure(archive.conn)
        assert [d for d in compare_metadata(ctx, metadata) if "auto_read" in repr(d)] == []

    def test_a_private_chat_cannot_be_stored_even_by_a_buggy_caller(self, archive):
        with pytest.raises(IntegrityError):
            ar.save_auto_read(archive.conn, [{"chat_id": 5, "name": "Alice", "chat_type": "private"}], accept_terms=True)
        archive.conn.rollback()

    def test_the_settings_table_holds_one_row_at_most(self, archive):
        archive.conn.execute(sa.text("INSERT INTO auto_read_settings (id, terms_accepted_at) VALUES (1, now())"))
        with pytest.raises(IntegrityError):
            archive.conn.execute(sa.text("INSERT INTO auto_read_settings (id, terms_accepted_at) VALUES (2, now())"))
        archive.conn.rollback()

    def test_the_choice_has_no_foreign_key_to_chats(self, archive):
        """A blocked, never-archived channel is the main use, and 'Delete stored data' must not drop a choice."""
        n = scalar(
            archive.conn,
            "SELECT COUNT(*) FROM information_schema.table_constraints WHERE table_name = 'auto_read_chats' AND constraint_type = 'FOREIGN KEY'",
        )
        assert n == 0

    def test_downgrade_and_upgrade_round_trip(self, server_ready):
        from db.provisioning import provision_archive_database

        name = provision_archive_database(900_091).db_name
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.attributes["configure_logger"] = False
        os.environ["TELEVAULT_ALEMBIC_URL_OVERRIDE"] = db.server_database_url(name).render_as_string(hide_password=False)
        eng = sa.create_engine(db.server_database_url(name), poolclass=NullPool)
        try:
            command.downgrade(cfg, PREVIOUS_REVISION)
            with eng.connect() as conn:
                assert scalar(conn, "SELECT to_regclass('public.auto_read_chats')") is None
                assert scalar(conn, "SELECT to_regclass('public.auto_read_settings')") is None
            command.upgrade(cfg, "head")
            with eng.connect() as conn:
                assert scalar(conn, "SELECT to_regclass('public.auto_read_chats')") is not None
                assert scalar(conn, "SELECT to_regclass('public.auto_read_settings')") is not None
        finally:
            eng.dispose()
            del os.environ["TELEVAULT_ALEMBIC_URL_OVERRIDE"]


class TestConsentRule:
    def test_chats_without_a_recorded_acceptance_are_not_acted_on(self, archive):
        """The worker's gate: rows in auto_read_chats alone (say, written by hand or left by a bug) never qualify."""
        archive.conn.execute(sa.text("INSERT INTO auto_read_chats (chat_id, name, chat_type) VALUES (-1002, 'News', 'channel')"))
        archive.conn.commit()
        assert ar.is_auto_read_chat(archive.conn, -1002) is False

    def test_a_chosen_chat_with_an_acceptance_qualifies_and_others_do_not(self, archive):
        ar.save_auto_read(archive.conn, [NEWS], accept_terms=True)
        assert ar.is_auto_read_chat(archive.conn, -1002) is True
        assert ar.is_auto_read_chat(archive.conn, -5) is False

    def test_the_sweep_lists_chosen_chats_only_after_the_acceptance(self, archive):
        """get_active_chat_ids() (the periodic sweep's list) follows the same consent rule as is_auto_read_chat()."""
        archive.conn.execute(sa.text("INSERT INTO auto_read_chats (chat_id, name, chat_type) VALUES (-1002, 'News', 'channel')"))
        archive.conn.commit()
        assert ar.get_active_chat_ids(archive.conn) == []
        ar.save_auto_read(archive.conn, [NEWS, FAMILY], accept_terms=True)
        assert sorted(ar.get_active_chat_ids(archive.conn)) == [-1002, -5]

    def test_an_archive_without_the_tables_acts_on_nothing_and_does_not_raise(self, archive):
        archive.conn.execute(sa.text("DROP TABLE auto_read_chats"))
        archive.conn.execute(sa.text("DROP TABLE auto_read_settings"))
        archive.conn.commit()
        ar._archives_with_tables.discard(archive.name)
        assert ar.is_auto_read_chat(archive.conn, -1002) is False
        assert ar.auto_read_tables_ready(archive.conn) is False
        assert ar.get_active_chat_ids(archive.conn) == []
        # Put them back for the tests that follow (the archive is shared and only truncated between tests).
        archive.conn.execute(sa.text("CREATE TABLE auto_read_chats (chat_id bigint primary key, name text, chat_type text not null check (chat_type in ('group','supergroup','channel')), created_at timestamptz not null default now())"))
        archive.conn.execute(sa.text("CREATE TABLE auto_read_settings (id smallint primary key check (id = 1), terms_accepted_at timestamptz not null)"))
        archive.conn.commit()


class TestSave:
    def test_save_makes_the_set_exactly_what_was_given(self, archive):
        ar.save_auto_read(archive.conn, [NEWS, FAMILY], accept_terms=True)
        assert {c["chat_id"] for c in ar.get_auto_read_chats(archive.conn)} == {-1002, -5}
        ar.save_auto_read(archive.conn, [FAMILY], accept_terms=False)
        assert [c["chat_id"] for c in ar.get_auto_read_chats(archive.conn)] == [-5]
        ar.save_auto_read(archive.conn, [], accept_terms=False)
        assert ar.get_auto_read_chats(archive.conn) == []

    def test_a_chat_that_stays_keeps_its_original_choice_time(self, archive):
        ar.save_auto_read(archive.conn, [NEWS], accept_terms=True)
        archive.conn.execute(sa.text("UPDATE auto_read_chats SET created_at = created_at - interval '3 days'"))
        archive.conn.commit()
        before = ar.get_auto_read_chats(archive.conn)[0]["created_at"]
        ar.save_auto_read(archive.conn, [NEWS, FAMILY], accept_terms=False)
        after = {c["chat_id"]: c["created_at"] for c in ar.get_auto_read_chats(archive.conn)}
        assert after[-1002] == before

    def test_the_acceptance_is_written_once_and_never_moved(self, archive):
        first = ar.save_auto_read(archive.conn, [NEWS], accept_terms=True)
        archive.conn.execute(sa.text("UPDATE auto_read_settings SET terms_accepted_at = terms_accepted_at - interval '5 days'"))
        archive.conn.commit()
        stored = ar.get_terms_accepted_at(archive.conn)
        assert stored is not None and first is not None and stored < first
        assert ar.save_auto_read(archive.conn, [NEWS], accept_terms=True) == stored

    def test_saving_without_accepting_records_nothing(self, archive):
        assert ar.save_auto_read(archive.conn, [], accept_terms=False) is None
        assert ar.get_terms_accepted_at(archive.conn) is None

    def test_the_choice_survives_deleting_all_stored_data(self, archive):
        import db.queries as q

        ar.save_auto_read(archive.conn, [NEWS], accept_terms=True)
        q.clear_all_data(archive.conn)
        assert [c["chat_id"] for c in ar.get_auto_read_chats(archive.conn)] == [-1002]
        assert ar.get_terms_accepted_at(archive.conn) is not None
