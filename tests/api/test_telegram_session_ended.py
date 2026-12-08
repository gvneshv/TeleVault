"""
A Telegram session ended from Telegram: what is recorded in the control database, who records it from the API side, and what every screen is then told.

The workers' side (main.py, backfill.py) is in tests/integration/test_telegram_session_ended_workers.py.
"""

from types import SimpleNamespace

import pytest
import sqlalchemy as sa
from telethon.errors import AuthKeyUnregisteredError

import control_db.queries as cq
import utils.telegram_sessions as sessions_module
from tests.helpers import auth, make_admin, make_user
from utils.crypto import encrypt_secret


class DeadClient:
    """TelegramClient for utils/telegram_sessions.py: connects, then every request fails with `error`."""

    error: Exception

    def __init__(self, *args, **kwargs):
        pass

    async def connect(self):
        pass

    async def __call__(self, request):
        raise DeadClient.error

    async def disconnect(self):
        pass


@pytest.fixture
def telegram_answers(monkeypatch):
    monkeypatch.setattr(sessions_module, "TelegramClient", DeadClient)
    monkeypatch.setattr(sessions_module, "StringSession", lambda s: s)

    def set_error(error: Exception) -> None:
        DeadClient.error = error

    return set_error


def encrypted(value: str) -> str:
    """encrypt_secret() is typed str | None (None in, None out); for a real string it is a str."""
    token = encrypt_secret(value)
    assert token is not None
    return token


@pytest.fixture
def account(client, control_engine):
    admin = make_admin(client)
    token, user_id = make_user(client, admin, "alice")
    assert client.post("/api/telegram/credentials", headers=auth(token), json={"api_id": "12345", "api_hash": "a" * 32}).status_code == 200
    stored = encrypted("alice-session")
    with control_engine.connect() as conn:
        cq.set_telegram_session(conn, user_id, stored)
    return SimpleNamespace(token=token, user_id=user_id, stored=stored, admin=admin)


def ended_at(engine, user_id):
    with engine.connect() as conn:
        return conn.execute(sa.text("SELECT telegram_session_ended_at FROM users WHERE id = :i"), {"i": user_id}).scalar_one()


def mark(engine, account):
    with engine.connect() as conn:
        return cq.mark_telegram_session_ended(conn, account.user_id, account.stored)


def listed_for_admin(client, account):
    """The account's row in the admin's list (GET /api/admin/users)."""
    users = client.get("/api/admin/users", headers=auth(account.admin)).json()["users"]
    return next(u for u in users if u["id"] == account.user_id)


class TestRecording:
    def test_marks_the_stored_session_and_keeps_the_first_time(self, control_engine, account):
        assert mark(control_engine, account) is True
        first = ended_at(control_engine, account.user_id)
        assert first is not None
        assert mark(control_engine, account) is True
        assert ended_at(control_engine, account.user_id) == first

    def test_a_late_report_about_a_replaced_session_does_not_mark_the_new_one(self, control_engine, account):
        with control_engine.connect() as conn:
            cq.set_telegram_session(conn, account.user_id, encrypted("relinked"))
        assert mark(control_engine, account) is False  # `account.stored` is the old session
        assert ended_at(control_engine, account.user_id) is None

    @pytest.mark.parametrize(
        "forget",
        [
            lambda conn, uid: cq.set_telegram_session(conn, uid, encrypted("new")),
            lambda conn, uid: cq.clear_telegram_session(conn, uid),
            lambda conn, uid: cq.set_telegram_credentials(conn, uid, encrypted("1"), encrypted("h")),
        ],
        ids=["new link", "unlink", "new credentials"],
    )
    def test_the_mark_does_not_outlive_its_session(self, control_engine, account, forget):
        mark(control_engine, account)
        with control_engine.connect() as conn:
            assert forget(conn, account.user_id) is True
        assert ended_at(control_engine, account.user_id) is None


class TestControlDatabaseNotYetMigrated:
    """New code on a control database without the column: linking, unlinking and every status route keep working."""

    @pytest.fixture
    def old_schema(self, control_engine):
        with control_engine.begin() as conn:
            conn.execute(sa.text("ALTER TABLE users DROP COLUMN telegram_session_ended_at"))
        yield
        with control_engine.begin() as conn:
            conn.execute(sa.text("ALTER TABLE users ADD COLUMN telegram_session_ended_at TIMESTAMPTZ"))

    def test_writes_and_reads_still_work(self, client, control_engine, account, old_schema, caplog):
        assert mark(control_engine, account) is False
        assert "alembic -c alembic_control.ini upgrade head" in caplog.text
        status = client.get("/api/telegram/status", headers=auth(account.token)).json()
        assert status["has_session"] is True and status["session_ended"] is False
        assert client.get("/api/health", headers=auth(account.token)).json()["session_ended"] is False
        with control_engine.connect() as conn:
            assert cq.set_telegram_session(conn, account.user_id, encrypted("new")) is True
            assert cq.set_telegram_credentials(conn, account.user_id, encrypted("1"), encrypted("h")) is True
            assert cq.clear_telegram_session(conn, account.user_id) is True

    def test_the_admin_list_still_works(self, client, account, old_schema):
        row = listed_for_admin(client, account)
        assert (row["has_telegram_session"], row["telegram_session_ended"]) == (True, False)


class TestSurfaces:
    def test_before_anything_is_known_the_account_reads_as_linked(self, client, account):
        assert client.get("/api/health", headers=auth(account.token)).json()["session_ended"] is False
        assert client.get("/api/telegram/status", headers=auth(account.token)).json()["session_ended"] is False
        assert client.get("/api/telethon/status", headers=auth(account.token)).json() == {"running": False, "session_ended": False}

    def test_every_screen_is_told(self, client, control_engine, account):
        mark(control_engine, account)
        health = client.get("/api/health", headers=auth(account.token)).json()
        assert health["session_ended"] is True and health["session_exists"] is True and health["status"] == "degraded"
        status = client.get("/api/telegram/status", headers=auth(account.token)).json()
        assert status["has_session"] is True and status["session_ended"] is True
        assert client.get("/api/telethon/status", headers=auth(account.token)).json()["session_ended"] is True

    @pytest.mark.parametrize("path", ["/api/telethon/start", "/api/backfill/start"])
    def test_start_is_refused_with_its_own_reason(self, client, control_engine, account, path):
        mark(control_engine, account)
        resp = client.post(path, headers=auth(account.token), json={})
        assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "telegram_session_ended"


class TestDevicesList:
    def test_a_dead_session_answer_is_recorded(self, client, control_engine, account, telegram_answers):
        telegram_answers(AuthKeyUnregisteredError(request=None))
        resp = client.get("/api/telegram/sessions", headers=auth(account.token))
        assert resp.json()["detail"]["reason"] == "telegram_session_invalid"
        assert ended_at(control_engine, account.user_id) is not None

    @pytest.mark.parametrize("method,path", [("delete", "/api/telegram/sessions/111"), ("delete", "/api/telegram/sessions")])
    def test_ending_devices_records_it_too(self, client, control_engine, account, telegram_answers, method, path):
        telegram_answers(AuthKeyUnregisteredError(request=None))
        assert getattr(client, method)(path, headers=auth(account.token)).status_code == 409
        assert ended_at(control_engine, account.user_id) is not None

    def test_an_unreachable_telegram_marks_nothing(self, client, control_engine, account, telegram_answers):
        telegram_answers(ConnectionError("down"))
        resp = client.get("/api/telegram/sessions", headers=auth(account.token))
        assert resp.json()["detail"]["reason"] == "telegram_unreachable"
        assert ended_at(control_engine, account.user_id) is None


class TestAdminList:
    """The admin's list of accounts must not say "linked" for a session Telegram has already rejected."""

    def test_a_working_session_is_linked(self, client, account):
        row = listed_for_admin(client, account)
        assert (row["has_telegram_session"], row["telegram_session_ended"]) == (True, False)

    def test_an_ended_session_is_saved_but_marked_ended(self, client, control_engine, account):
        mark(control_engine, account)
        row = listed_for_admin(client, account)
        assert (row["has_telegram_session"], row["telegram_session_ended"]) == (True, True)

    def test_an_unlinked_account_is_not_ended(self, client, control_engine, account):
        mark(control_engine, account)
        with control_engine.connect() as conn:
            cq.clear_telegram_session(conn, account.user_id)
        row = listed_for_admin(client, account)
        assert (row["has_telegram_session"], row["telegram_session_ended"]) == (False, False)
