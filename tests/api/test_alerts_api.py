"""GET /api/alerts: the one small answer the app polls to decide what to tell the person (deleted messages, the archiver's state)."""

import json
import shutil
import time
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

import control_db.queries as cq
from tests.helpers import auth, make_admin, make_user, seed_archive_by_name
from utils.crypto import encrypt_secret
from utils.worker_paths import heartbeat_path, user_dir

URL = "/api/alerts"
T = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _clean_user_dirs():
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)
    yield
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)


@pytest.fixture
def admin(client):
    return make_admin(client)


def _get(client, token, **params):
    return client.get(URL, headers=auth(token), params=params)


def _link_telegram(control_engine, user_id):
    with control_engine.connect() as conn:
        cq.set_telegram_session(conn, user_id, encrypt_secret("session") or "")


def _provision(client, token):
    resp = client.post("/api/archive/provision", headers=auth(token))
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["archive_db_ref"]


def _flag_deleted_at(archive: str, tg_id: int, when: datetime, chat_id: int = 200):
    import db
    import db.queries as q
    from sqlalchemy.pool import NullPool

    eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
    try:
        with eng.connect() as conn:
            q.flag_deleted(conn, tg_message_id=tg_id, chat_id=chat_id, deleted_at=when)
    finally:
        eng.dispose()


def _beat(user_id: int, age_seconds: float = 0):
    heartbeat_path(user_id).parent.mkdir(parents=True, exist_ok=True)
    heartbeat_path(user_id).write_text(json.dumps({"updated_at": time.time() - age_seconds}))


class TestAccess:
    def test_no_token_is_refused(self, client):
        assert client.get(URL).status_code == 401

    def test_a_bad_timestamp_is_422(self, client, admin):
        assert _get(client, admin, deleted_since="yesterday").status_code == 422

    def test_an_over_long_timestamp_is_422(self, client, admin):
        assert _get(client, admin, deleted_since="2" * 200).status_code == 422


class TestArchiverState:
    def test_an_account_without_telegram_or_archive_is_not_ready(self, client, admin):
        token, _ = make_user(client, admin, "alice")
        assert _get(client, token).json()["archiver"] == "not_ready"

    def test_telegram_linked_but_no_archive_is_still_not_ready(self, client, admin, control_engine):
        token, uid = make_user(client, admin, "alice")
        _link_telegram(control_engine, uid)
        assert _get(client, token).json()["archiver"] == "not_ready"

    def test_ready_and_not_archiving_is_stopped(self, client, admin, control_engine):
        token, uid = make_user(client, admin, "alice")
        _provision(client, token)
        _link_telegram(control_engine, uid)
        assert _get(client, token).json()["archiver"] == "stopped"

    def test_a_fresh_heartbeat_is_running_and_a_stale_one_is_stopped(self, client, admin, control_engine):
        token, uid = make_user(client, admin, "alice")
        _provision(client, token)
        _link_telegram(control_engine, uid)
        _beat(uid)
        assert _get(client, token).json()["archiver"] == "running"
        _beat(uid, age_seconds=600)
        assert _get(client, token).json()["archiver"] == "stopped"

    def test_an_ended_session_wins_over_everything(self, client, admin, control_engine):
        token, uid = make_user(client, admin, "alice")
        _provision(client, token)
        _link_telegram(control_engine, uid)
        with control_engine.connect() as conn:
            stored = conn.execute(sa.text("SELECT telegram_session_string FROM users WHERE id = :i"), {"i": uid}).scalar_one()
            cq.mark_telegram_session_ended(conn, uid, stored)
        assert _get(client, token).json()["archiver"] == "session_ended"


class TestDeletedCount:
    @pytest.fixture
    def alice(self, client, admin):
        token, uid = make_user(client, admin, "alice")
        archive = _provision(client, token)
        seed_archive_by_name(archive, chat_id=200, name="chat", messages=[(i, 11, f"m{i}") for i in range(1, 6)])
        return token, uid, archive

    def test_without_a_since_the_count_is_unknown_but_the_server_time_is_given(self, client, alice):
        token, _, _ = alice
        body = _get(client, token).json()
        assert body["deleted_count"] is None and body["deleted_latest_at"] is None
        assert datetime.fromisoformat(body["server_time"]).tzinfo is not None

    def test_only_deletions_after_the_moment_are_counted(self, client, alice):
        token, _, archive = alice
        _flag_deleted_at(archive, 1, T)
        _flag_deleted_at(archive, 2, T + timedelta(hours=1))
        _flag_deleted_at(archive, 3, T + timedelta(hours=2))
        body = _get(client, token, deleted_since=(T + timedelta(minutes=30)).isoformat()).json()
        assert body["deleted_count"] == 2
        assert datetime.fromisoformat(body["deleted_latest_at"]) == T + timedelta(hours=2)

    def test_nothing_new_is_zero_not_unknown(self, client, alice):
        token, _, archive = alice
        _flag_deleted_at(archive, 1, T)
        body = _get(client, token, deleted_since=(T + timedelta(days=1)).isoformat()).json()
        assert body["deleted_count"] == 0 and body["deleted_latest_at"] is None

    def test_a_timestamp_with_z_or_without_a_zone_is_accepted(self, client, alice):
        token, _, archive = alice
        _flag_deleted_at(archive, 1, T)
        assert _get(client, token, deleted_since="2026-12-01T11:00:00Z").json()["deleted_count"] == 1
        assert _get(client, token, deleted_since="2026-12-01T11:00:00").json()["deleted_count"] == 1

    def test_an_account_without_an_archive_gets_unknown_not_an_error(self, client, admin):
        token, _ = make_user(client, admin, "bob")
        resp = _get(client, token, deleted_since=T.isoformat())
        assert resp.status_code == 200 and resp.json()["deleted_count"] is None

    def test_another_accounts_deletions_are_never_counted(self, client, admin, alice):
        _, _, alice_archive = alice
        _flag_deleted_at(alice_archive, 1, T)
        bob, _ = make_user(client, admin, "bob")
        bob_archive = _provision(client, bob)
        seed_archive_by_name(bob_archive, chat_id=300, name="b", messages=[(1, 21, "b1")])
        assert _get(client, bob, deleted_since=(T - timedelta(days=1)).isoformat()).json()["deleted_count"] == 0

    def test_the_answer_holds_no_message_text_or_names(self, client, alice):
        token, _, archive = alice
        _flag_deleted_at(archive, 1, T)
        text = client.get(URL, headers=auth(token), params={"deleted_since": (T - timedelta(days=1)).isoformat()}).text
        assert "m1" not in text and "chat" not in text.lower().replace("deleted", "")