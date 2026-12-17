"""
main.py and backfill.py when Telegram has rejected the account's session: it is recorded, and only then.

The real run() / main() with Telegram faked.
The important half is the negative one: Telethon's is_user_authorized() answers False for any Telegram error, and a server fault must never tell a person to link again.
"""

import asyncio
import json
from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from telethon.errors import AuthKeyUnregisteredError, RPCError

import backfill
import control_db.queries as cq
import main
from tests.integration.test_backfill_blocklist import FakeTelegram, telegram  # noqa: F401 - `telegram` is a fixture
from utils.account import AccountContext

DEAD = AuthKeyUnregisteredError(request=None)
SERVER_FAULT = RPCError(request=None, message="INTERNAL", code=500)
STORED = "stored-ciphertext"


@pytest.fixture
def user_id(control_engine):
    with control_engine.begin() as conn:
        return conn.execute(
            sa.text("INSERT INTO users (username, password_hash, telegram_session_string) VALUES ('w', 'x', :s) RETURNING id"), {"s": STORED}
        ).scalar_one()


def is_marked(engine, user_id) -> bool:
    with engine.connect() as conn:
        user = cq.get_user_by_id(conn, user_id)
    assert user is not None
    return cq.telegram_session_ended(user)


def account_for(user_id: int, archive_name: str) -> AccountContext:
    return AccountContext(
        user_id=user_id, username="w", api_id=1, api_hash="x", session_string="s", archive_db_name=archive_name, session_encrypted=STORED
    )


class Refused(FakeTelegram):
    """Not authorized; asking Telegram again raises `error`."""

    def __init__(self, error: Exception):
        super().__init__({})
        self.error = error

    async def is_user_authorized(self) -> bool:  # pyright: ignore[reportIncompatibleMethodOverride] - the base fake always says True
        return False

    async def __call__(self, request):
        raise self.error


def history_rows(conn):
    conn.rollback()
    return conn.execute(sa.text("SELECT status, error_message FROM backfill_runs ORDER BY id")).all()


class TestBackfill:
    @pytest.fixture
    def run(self, archive, telegram, monkeypatch, user_id):  # noqa: F811
        """A backfill for a real control-database account, with the given fake client."""
        monkeypatch.setattr(backfill, "load_account_context", lambda _: account_for(user_id, archive.name))

        def go(client):
            monkeypatch.setattr(backfill, "TelegramClient", lambda *a, **k: client)
            asyncio.run(backfill.run(user_id, None, None))

        return go

    def test_a_rejected_session_at_startup_is_recorded_and_explained(self, run, archive, control_engine, user_id):
        with pytest.raises(SystemExit):
            run(Refused(DEAD))
        assert is_marked(control_engine, user_id)
        assert history_rows(archive.conn) == [("error", "telegram_session_ended")]
        assert backfill._status_file is not None
        assert json.loads(backfill._status_file.read_text())["reason"] == "telegram_session_ended"

    @pytest.mark.parametrize("error", [SERVER_FAULT, ConnectionError("down")], ids=["server fault", "network"])
    def test_any_other_refusal_marks_nothing(self, run, archive, control_engine, user_id, error):
        with pytest.raises(SystemExit):
            run(Refused(error))
        assert not is_marked(control_engine, user_id)
        assert history_rows(archive.conn) == [("error", None)]

    def test_a_session_ending_mid_run_stops_the_run(self, run, archive, control_engine, user_id):
        client = FakeTelegram({11: ["a"], 12: ["b"], 13: ["c"]})

        def die(chat_id, message_id):
            if chat_id == 12:
                raise DEAD

        client.before_message = die  # type: ignore[assignment]
        run(client)
        assert client.fetched == [11, 12]  # chat 13 was never asked for
        assert is_marked(control_engine, user_id)
        assert history_rows(archive.conn) == [("error", "telegram_session_ended")]  # although chat 11 was stored

    def test_a_session_ending_while_the_chats_are_listed(self, run, archive, control_engine, user_id):
        client = FakeTelegram({11: ["a"]})

        async def dead_dialogs():
            raise DEAD
            yield  # pragma: no cover - makes this an async generator

        client.iter_dialogs = dead_dialogs  # type: ignore[method-assign]
        run(client)
        assert is_marked(control_engine, user_id)
        assert history_rows(archive.conn) == [("error", "telegram_session_ended")]


class TestArchiver:
    @pytest.fixture
    def start(self, monkeypatch, user_id):
        """Run main.main() with everything around Telegram stubbed out."""
        monkeypatch.setattr(main, "setup_logging", lambda **k: None)
        monkeypatch.setattr(main, "_refuse_if_already_running", lambda _: None)
        monkeypatch.setattr(main, "load_account_context", lambda _: account_for(user_id, "unused"))
        monkeypatch.setattr(main, "StringSession", lambda s: s)
        for name in ("init_server", "init_db", "check_connection", "close_db"):
            monkeypatch.setattr(main.db, name, lambda *a, **k: None)
        monkeypatch.setattr(main.db, "server_database_url", lambda *a, **k: sa.make_url("postgresql+psycopg://u:p@localhost/x"))

        def go(client):
            monkeypatch.setattr(main, "TelegramClient", lambda *a, **k: client)
            asyncio.run(main.main(user_id))

        return go

    def test_a_rejected_session_at_startup_is_recorded(self, start, control_engine, user_id):
        with pytest.raises(SystemExit):
            start(Refused(DEAD))
        assert is_marked(control_engine, user_id)

    def test_a_server_fault_at_startup_marks_nothing(self, start, control_engine, user_id):
        with pytest.raises(SystemExit):
            start(Refused(SERVER_FAULT))
        assert not is_marked(control_engine, user_id)

    @pytest.fixture
    def running(self, monkeypatch):
        """Get main() past its startup, then end run_until_disconnected() with the given error."""

        async def me(client):
            return SimpleNamespace(id=1, first_name="Me")

        async def idle(*args, **kwargs):
            await asyncio.sleep(3600)

        monkeypatch.setattr(main, "get_authenticated_user", me)
        monkeypatch.setattr(main, "register_handlers", lambda *a, **k: None)
        monkeypatch.setattr(main, "_record_owner", lambda _: None)
        monkeypatch.setattr(main.on_read, "sync_read_state", idle)
        monkeypatch.setattr(main.retention, "retention_loop", idle)
        monkeypatch.setattr(main.dialog_catalog, "dialog_catalog_loop", idle)
        monkeypatch.setattr(main.media_downloader, "media_loop", idle)

        def ends_with(error):
            async def run_until_disconnected(client):
                raise error

            monkeypatch.setattr(main, "run_until_disconnected", run_until_disconnected)

        return ends_with

    def test_a_session_ending_while_running_is_recorded_and_shuts_down_cleanly(self, start, running, control_engine, user_id):
        running(DEAD)
        start(FakeTelegram({}))  # returns normally: no traceback
        assert is_marked(control_engine, user_id)
        assert not main.heartbeat_path(user_id).exists()

    def test_another_failure_while_running_still_propagates(self, start, running, control_engine, user_id):
        running(RuntimeError("boom"))
        with pytest.raises(RuntimeError):
            start(FakeTelegram({}))
        assert not is_marked(control_engine, user_id)
        main.heartbeat_path(user_id).unlink(missing_ok=True)
