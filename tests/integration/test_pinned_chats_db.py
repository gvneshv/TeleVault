"""Pinned chats at the database level: the column and its migration, the ordering, the limit, and an archive that has not been migrated yet."""

import os

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

import db
import db.queries as q
import db.read_queries as rq
from tests.conftest import REPO_ROOT
from tests.helpers import seed_chat

REVISION = "l9a4d6f2b571"
PREVIOUS_REVISION = "k8f2b6d0e359"


def scalar(conn, sql, **params):
    return conn.execute(sa.text(sql), params).scalar()


@pytest.fixture
def chats(archive):
    """Three chats; "b" is the most recently active."""
    for chat_id, name in ((1, "a"), (2, "b"), (3, "c")):
        seed_chat(archive.conn, chat_id=chat_id, name=name, messages=[(1, 50, "x")])
    for chat_id, day in ((1, 1), (2, 3), (3, 2)):
        archive.conn.execute(sa.text("UPDATE chats SET last_message_at = :t WHERE chat_id = :c"), {"t": f"2026-12-0{day}T12:00:00+00:00", "c": chat_id})
    archive.conn.commit()
    return archive.conn


def order(conn):
    return [c["chat_id"] for c in rq.get_chats(conn)["items"]]


class TestMigration:
    def test_this_revision_follows_the_previous_one_in_a_single_chain(self):
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
        script = ScriptDirectory.from_config(cfg)
        assert len(script.get_heads()) == 1
        assert script.get_revision(REVISION).down_revision == PREVIOUS_REVISION

    def test_a_provisioned_archive_has_the_column_and_it_starts_empty(self, chats):
        assert q.chats_have_pinning(chats) is True
        assert scalar(chats, "SELECT COUNT(*) FROM chats WHERE pinned_at IS NOT NULL") == 0

    def test_the_declared_model_has_the_column(self):
        from db.schema import chats as chats_table

        assert "pinned_at" in chats_table.c
        assert getattr(chats_table.c.pinned_at.type, "timezone", None) is True

    def test_downgrade_and_upgrade_round_trip(self, server_ready):
        """On its own throwaway archive (the shared one must stay at head)."""
        from db.provisioning import provision_archive_database

        name = provision_archive_database(900_106).db_name
        cfg = Config(str(REPO_ROOT / "alembic.ini"))
        cfg.attributes["configure_logger"] = False
        os.environ["TELEVAULT_ALEMBIC_URL_OVERRIDE"] = db.server_database_url(name).render_as_string(hide_password=False)
        eng = sa.create_engine(db.server_database_url(name), poolclass=sa.pool.NullPool)

        def has_column(conn):
            return bool(
                scalar(conn, "SELECT EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('public.chats') AND attname = 'pinned_at' AND NOT attisdropped)")
            )

        try:
            command.downgrade(cfg, PREVIOUS_REVISION)
            with eng.connect() as conn:
                assert not has_column(conn)
            command.upgrade(cfg, "head")
            with eng.connect() as conn:
                assert has_column(conn)
        finally:
            eng.dispose()
            os.environ.pop("TELEVAULT_ALEMBIC_URL_OVERRIDE", None)


class TestSetChatPinned:
    def test_pinned_chats_lead_the_list_by_recency_among_themselves(self, chats):
        assert order(chats) == [2, 3, 1]
        assert q.set_chat_pinned(chats, 1, True, 10) == "ok"
        assert order(chats) == [1, 2, 3]
        assert q.set_chat_pinned(chats, 3, True, 10) == "ok"
        assert order(chats) == [3, 1, 2], "two pins: the more recently active one first, then the unpinned"

    def test_unpinning_puts_it_back_by_recency(self, chats):
        q.set_chat_pinned(chats, 1, True, 10)
        assert q.set_chat_pinned(chats, 1, False, 10) == "ok"
        assert order(chats) == [2, 3, 1]

    def test_an_unknown_chat_is_reported_and_nothing_is_written(self, chats):
        assert q.set_chat_pinned(chats, 99, True, 10) == "not_found"
        assert scalar(chats, "SELECT COUNT(*) FROM chats WHERE pinned_at IS NOT NULL") == 0

    def test_the_limit_counts_other_pins_and_never_refuses_a_chat_that_is_already_pinned(self, chats):
        assert q.set_chat_pinned(chats, 1, True, 2) == "ok"
        assert q.set_chat_pinned(chats, 2, True, 2) == "ok"
        assert q.set_chat_pinned(chats, 3, True, 2) == "too_many"
        assert q.set_chat_pinned(chats, 1, True, 2) == "ok"
        assert scalar(chats, "SELECT COUNT(*) FROM chats WHERE pinned_at IS NOT NULL") == 2

    def test_pinning_again_keeps_the_first_time(self, chats):
        q.set_chat_pinned(chats, 1, True, 10)
        first = scalar(chats, "SELECT pinned_at FROM chats WHERE chat_id = 1")
        q.set_chat_pinned(chats, 1, True, 10)
        assert scalar(chats, "SELECT pinned_at FROM chats WHERE chat_id = 1") == first

    def test_the_list_and_a_single_chat_agree(self, chats):
        q.set_chat_pinned(chats, 1, True, 10)
        listed = {c["chat_id"]: c["pinned"] for c in rq.get_chats(chats)["items"]}
        assert listed == {1: True, 2: False, 3: False}
        one, two = rq.get_chat(chats, 1), rq.get_chat(chats, 2)
        assert one is not None and two is not None
        assert one["pinned"] is True and two["pinned"] is False


@pytest.fixture
def without_pinning(server_ready):
    """A real archive that lacks the column (every archive before this change)."""
    from db.provisioning import provision_archive_database

    name = provision_archive_database(900_107).db_name
    eng = sa.create_engine(db.server_database_url(name), poolclass=sa.pool.NullPool)
    with eng.begin() as conn:
        conn.execute(sa.text("ALTER TABLE chats DROP COLUMN pinned_at"))
    with eng.connect() as conn:
        yield conn
    eng.dispose()


def test_an_archive_without_the_column_keeps_its_order_and_shows_nothing_pinned(without_pinning):
    conn = without_pinning
    for chat_id, name in ((1, "a"), (2, "b")):
        seed_chat(conn, chat_id=chat_id, name=name, messages=[(1, 50, "x")])
    conn.execute(sa.text("UPDATE chats SET last_message_at = '2026-12-01T12:00:00+00:00' WHERE chat_id = 1"))
    conn.execute(sa.text("UPDATE chats SET last_message_at = '2026-12-02T12:00:00+00:00' WHERE chat_id = 2"))
    conn.commit()
    assert q.chats_have_pinning(conn) is False
    items = rq.get_chats(conn)["items"]
    assert [c["chat_id"] for c in items] == [2, 1] and [c["pinned"] for c in items] == [False, False]
    chat = rq.get_chat(conn, 1)
    assert chat is not None and chat["pinned"] is False
    assert rq.get_messages(conn, only_deleted=True)["items"] == [], "the Deleted list also works without the column"
