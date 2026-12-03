"""
message_media.file_name (migration f3a9c1e7d482) at the database level: the chain, the column and its guard, the drift check against db/schema.py,
and that the migration reverses cleanly.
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
from tests.conftest import REPO_ROOT
from tests.helpers import T0

REVISION = "f3a9c1e7d482"
PREVIOUS_REVISION = "e2b7c4d9a613"


def test_the_migration_follows_the_previous_head_and_the_chain_has_one_head():
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(REPO_ROOT / "alembic"))
    script = ScriptDirectory.from_config(cfg)
    assert len(script.get_heads()) == 1  # later migrations extend the chain; each pins its own place in its own test file
    assert script.get_revision(REVISION).down_revision == PREVIOUS_REVISION


def test_a_provisioned_archive_has_a_nullable_text_column(archive):
    row = archive.conn.execute(
        sa.text("SELECT data_type, is_nullable FROM information_schema.columns WHERE table_name = 'message_media' AND column_name = 'file_name'")
    ).one()
    assert tuple(row) == ("text", "YES")


def test_the_models_and_the_migration_agree(archive):
    """Alembic's own drift check, narrowed to message_media: the migration must produce exactly what db/schema.py declares."""
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext

    from db.schema import metadata

    ctx = MigrationContext.configure(archive.conn)
    assert [d for d in compare_metadata(ctx, metadata) if "message_media" in repr(d)] == []


@pytest.mark.parametrize("bad", ["", "x" * 256])
def test_the_database_refuses_an_empty_or_absurdly_long_name(archive, bad):
    import db.queries as q

    q.upsert_chat(archive.conn, chat_id=11, name="Alice", chat_type="private")
    q.insert_message(archive.conn, tg_message_id=5, chat_id=11, sender_id=None, text=None, date=T0, media_kind="document", media_size=1)
    with pytest.raises(IntegrityError):
        archive.conn.execute(sa.text("UPDATE message_media SET file_name = :n"), {"n": bad})
    archive.conn.rollback()


def test_downgrade_and_upgrade_round_trip(server_ready):
    """Reverses cleanly on a throwaway archive (the shared one must stay at head)."""
    from db.provisioning import provision_archive_database

    name = provision_archive_database(900_081).db_name
    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    cfg.attributes["configure_logger"] = False
    os.environ["TELEVAULT_ALEMBIC_URL_OVERRIDE"] = db.server_database_url(name).render_as_string(hide_password=False)
    eng = sa.create_engine(db.server_database_url(name), poolclass=NullPool)
    has_column = "SELECT count(*) FROM information_schema.columns WHERE table_name = 'message_media' AND column_name = 'file_name'"
    try:
        command.downgrade(cfg, PREVIOUS_REVISION)
        with eng.connect() as conn:
            assert conn.execute(sa.text(has_column)).scalar() == 0
        command.upgrade(cfg, "head")
        with eng.connect() as conn:
            assert conn.execute(sa.text(has_column)).scalar() == 1
    finally:
        del os.environ["TELEVAULT_ALEMBIC_URL_OVERRIDE"]
        eng.dispose()