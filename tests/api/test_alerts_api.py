"""GET /api/alerts: the one small answer the app polls to decide what to tell the person (deleted messages, the archiver's state)."""

import json
import shutil
import time
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

import control_db.queries as cq
from tests.helpers import auth, make_admin, make_user, seed_archive_by_name
from api.routes import alerts as alerts_route
from utils.crypto import encrypt_secret
from utils.media_catchup import CatchUp, write_marker
from utils.worker_paths import heartbeat_path, media_catchup_path, user_dir

URL = "/api/alerts"
T = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _clean_user_dirs():
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)
    yield
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)


@pytest.fixture(autouse=True)
def _fresh_admin_disk_cache():
    """The admin's per-account storage numbers are cached process-wide: each test starts without them."""
    alerts_route._admin_disk_cache["at"] = None
    yield
    alerts_route._admin_disk_cache["at"] = None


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

    def test_the_answer_holds_no_message_text(self, client, alice):
        token, _, archive = alice
        _flag_deleted_at(archive, 1, T)
        text = client.get(URL, headers=auth(token), params={"deleted_since": (T - timedelta(days=1)).isoformat(), "notes_since": (T - timedelta(days=1)).isoformat()}).text
        assert '"m1"' not in text and "m1" not in text.replace("1", "")


def _notes(client, token, since=T - timedelta(days=1), **extra):
    params = {"notes_since": since.isoformat(), **extra}
    return client.get(URL, headers=auth(token), params=params).json()


def _in_archive(archive: str, work):
    import db
    from sqlalchemy.pool import NullPool

    eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
    try:
        with eng.connect() as conn:
            work(conn)
            conn.commit()
    finally:
        eng.dispose()


def _edit(archive: str, tg_id: int, when: datetime, new_text: str, chat_id: int = 200):
    import db.queries as q

    _in_archive(archive, lambda conn: q.record_edit(conn, tg_message_id=tg_id, chat_id=chat_id, new_text=new_text, edited_at=when))


def _backfill_run(archive: str, status: str, finished: datetime, stored: int = 7):
    _in_archive(
        archive,
        lambda conn: conn.execute(
            sa.text("INSERT INTO backfill_runs (status, finished_at, messages_stored) VALUES (:s, :f, :n)"), {"s": status, "f": finished, "n": stored}
        ),
    )


class TestNotes:
    """The individual events behind the bell: what each one carries, and what it must never carry."""

    @pytest.fixture
    def alice(self, client, admin):
        token, uid = make_user(client, admin, "alice")
        archive = _provision(client, token)
        seed_archive_by_name(archive, chat_id=200, name="Family", messages=[(i, 11, f"secret words {i}") for i in range(1, 6)])
        return token, uid, archive

    def test_no_since_lists_no_events_on_a_first_run(self, client, alice):
        token, _, archive = alice
        _flag_deleted_at(archive, 1, T)
        assert _get(client, token).json()["notes"] == []

    @staticmethod
    def _marker(uid, saved, missed, at):
        tally = CatchUp(1)
        tally.saved, tally.not_saved = saved, missed
        write_marker(media_catchup_path(uid), tally, at)

    def test_saved_waiting_files_are_a_note_with_counts_only(self, client, alice):
        token, uid, _ = alice
        self._marker(uid, 12, 0, T)
        notes = _get(client, token, notes_since=(T - timedelta(hours=1)).isoformat()).json()["notes"]
        assert [(n["kind"], n["count"], n["not_saved_count"]) for n in notes] == [("media_saved_all", 12, 0)]
        assert notes[0]["chat_name"] is None and notes[0]["chat_id"] is None and notes[0]["message_id"] is None

    def test_a_miss_makes_it_the_partial_kind(self, client, alice):
        token, uid, _ = alice
        self._marker(uid, 9, 3, T)
        notes = _get(client, token, notes_since=(T - timedelta(hours=1)).isoformat()).json()["notes"]
        assert [(n["kind"], n["count"], n["not_saved_count"]) for n in notes] == [("media_saved_partial", 9, 3)]

    def test_an_older_marker_or_no_since_is_not_a_note(self, client, alice):
        token, uid, _ = alice
        self._marker(uid, 5, 0, T)
        assert _get(client, token, notes_since=(T + timedelta(minutes=1)).isoformat()).json()["notes"] == []
        assert _get(client, token).json()["notes"] == []

    def test_another_accounts_marker_is_never_shown(self, client, admin, alice):
        token, uid, _ = alice
        bob_token, bob = make_user(client, admin, "bob")
        self._marker(bob, 4, 0, T)
        assert _get(client, token, notes_since=(T - timedelta(hours=1)).isoformat()).json()["notes"] == []

    def test_the_note_id_is_stable_and_new_for_each_run(self, client, alice):
        token, uid, _ = alice
        since = (T - timedelta(hours=1)).isoformat()
        self._marker(uid, 1, 0, T)
        first = _get(client, token, notes_since=since).json()["notes"][0]["id"]
        assert _get(client, token, notes_since=since).json()["notes"][0]["id"] == first
        self._marker(uid, 2, 0, T + timedelta(minutes=5))
        assert _get(client, token, notes_since=since).json()["notes"][0]["id"] != first

    def test_a_damaged_marker_is_ignored(self, client, alice):
        token, uid, _ = alice
        path = media_catchup_path(uid)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{broken", encoding="utf-8")
        assert _get(client, token, notes_since=(T - timedelta(hours=1)).isoformat()).json()["notes"] == []

    def test_a_deletion_points_at_the_chat_and_the_message_and_names_only_the_chat(self, client, alice):
        token, _, archive = alice
        _flag_deleted_at(archive, 2, T)
        (note,) = _notes(client, token)["notes"]
        assert note["kind"] == "deleted" and note["chat_id"] == 200 and note["chat_name"] == "Family"
        assert note["message_id"] is not None and note["id"] == f"del:{note['message_id']}"
        raw = client.get(URL, headers=auth(token), params={"notes_since": (T - timedelta(days=1)).isoformat()}).text
        assert "secret words" not in raw

    def test_an_edit_is_a_note_and_each_edit_is_its_own(self, client, alice):
        token, _, archive = alice
        _edit(archive, 3, T, "changed once")
        _edit(archive, 3, T + timedelta(hours=1), "changed twice")
        notes = [n for n in _notes(client, token)["notes"] if n["kind"] == "edited"]
        assert len(notes) == 2 and len({n["id"] for n in notes}) == 2
        assert all(n["chat_id"] == 200 and n["message_id"] is not None for n in notes)
        assert "changed" not in client.get(URL, headers=auth(token), params={"notes_since": (T - timedelta(days=1)).isoformat()}).text

    def test_only_events_after_the_moment_are_listed(self, client, alice):
        token, _, archive = alice
        _flag_deleted_at(archive, 1, T)
        _flag_deleted_at(archive, 2, T + timedelta(hours=2))
        notes = _notes(client, token, since=T + timedelta(hours=1))["notes"]
        assert len(notes) == 1

    def test_notes_come_newest_first_and_the_overflow_is_counted(self, client, alice, monkeypatch):
        token, _, archive = alice
        monkeypatch.setattr(alerts_route, "EVENTS_PER_KIND", 2)
        for i in range(1, 5):
            _flag_deleted_at(archive, i, T + timedelta(hours=i))
        body = _notes(client, token)
        times = [n["at"] for n in body["notes"]]
        assert len(times) == 2 and times == sorted(times, reverse=True)
        assert body["notes_omitted"] == 2

    def test_a_finished_backfill_is_a_note_and_a_cancelled_or_running_one_is_not(self, client, alice):
        token, _, archive = alice
        _backfill_run(archive, "completed", T, stored=42)
        _backfill_run(archive, "error", T + timedelta(minutes=1), stored=1)
        _backfill_run(archive, "cancelled", T + timedelta(minutes=2))
        notes = _notes(client, token)["notes"]
        assert sorted(n["kind"] for n in notes) == ["backfill_done", "backfill_failed"]
        done = next(n for n in notes if n["kind"] == "backfill_done")
        assert done["count"] == 42 and done["chat_id"] is None

    def test_another_accounts_events_never_appear(self, client, admin, alice):
        _, _, alice_archive = alice
        _flag_deleted_at(alice_archive, 1, T)
        bob, _ = make_user(client, admin, "bob")
        _provision(client, bob)
        assert _notes(client, bob)["notes"] == []


class TestStorageNotes:
    @pytest.fixture
    def alice(self, client, admin):
        token, uid = make_user(client, admin, "alice")
        _provision(client, token)
        return token, uid

    def _usage(self, monkeypatch, stored, full_files=0):
        monkeypatch.setattr(
            alerts_route,
            "get_media_usage",
            lambda conn: {"stored_bytes": stored, "counts": {"disk_full": full_files}, "stored_files": 1, "dismissed": 0, "given_up": 0},
        )

    def _limit(self, control_engine, uid, gb=1):
        with control_engine.connect() as conn:
            cq.set_media_limit(conn, uid, gb * 1024**3, actor_id=1)

    def test_under_ninety_percent_is_quiet(self, client, alice, control_engine, monkeypatch):
        token, uid = alice
        self._limit(control_engine, uid)
        self._usage(monkeypatch, 80 * 1024**3 // 100)
        assert _get(client, token).json()["notes"] == []

    def test_ninety_percent_is_almost_full_and_a_full_limit_is_full(self, client, alice, control_engine, monkeypatch):
        token, uid = alice
        self._limit(control_engine, uid)
        self._usage(monkeypatch, 95 * 1024**3 // 100)
        (almost,) = _get(client, token).json()["notes"]
        assert (almost["kind"], almost["id"]) == ("disk_almost_full", "disk:almost")
        self._usage(monkeypatch, 1024**3)
        (full,) = _get(client, token).json()["notes"]
        assert (full["kind"], full["id"]) == ("disk_full", "disk:full")

    def test_refused_files_make_it_full_even_below_the_limit(self, client, alice, control_engine, monkeypatch):
        token, uid = alice
        self._limit(control_engine, uid)
        self._usage(monkeypatch, 10, full_files=3)
        assert _get(client, token).json()["notes"][0]["kind"] == "disk_full"

    def test_storage_notes_need_no_since(self, client, alice, control_engine, monkeypatch):
        token, uid = alice
        self._limit(control_engine, uid)
        self._usage(monkeypatch, 1024**3)
        assert [n["kind"] for n in _get(client, token).json()["notes"]] == ["disk_full"]


class TestAdminNotes:
    @pytest.fixture
    def setup(self, client, admin, control_engine, monkeypatch):
        token, uid = make_user(client, admin, "alice")
        with control_engine.connect() as conn:
            cq.set_media_limit(conn, uid, 1024**3, actor_id=1)
        return token, uid

    def test_an_admin_hears_about_another_accounts_nearly_full_and_full_storage(self, client, admin, setup, monkeypatch):
        _, uid = setup
        monkeypatch.setattr(alerts_route, "directory_bytes", lambda path: 950 * 1024**2)
        body = _get(client, admin).json()
        mine = [n for n in body["notes"] if n["user_id"] == uid]
        assert [(n["kind"], n["username"], n["id"]) for n in mine] == [("admin_disk_almost_full", "alice", f"adm-disk:{uid}:almost")]
        alerts_route._admin_disk_cache["at"] = None
        monkeypatch.setattr(alerts_route, "directory_bytes", lambda path: 2 * 1024**3)
        assert [n["kind"] for n in _get(client, admin).json()["notes"] if n["user_id"] == uid] == ["admin_disk_full"]

    def test_an_ordinary_user_never_gets_admin_notes(self, client, setup, monkeypatch):
        token, _ = setup
        monkeypatch.setattr(alerts_route, "directory_bytes", lambda path: 2 * 1024**3)
        kinds = {n["kind"] for n in _get(client, token).json()["notes"]}
        assert not any(k.startswith("admin_") for k in kinds)

    def test_the_admins_own_storage_is_not_repeated_as_an_admin_note(self, client, admin, monkeypatch):
        monkeypatch.setattr(alerts_route, "directory_bytes", lambda path: 99 * 1024**3)
        assert not [n for n in _get(client, admin).json()["notes"] if n["kind"].startswith("admin_")]

    def test_a_throttled_login_is_one_note_per_account_per_hour(self, client, admin, setup, control_engine):
        _, uid = setup
        with control_engine.connect() as conn:
            for _ in range(3):
                cq.record_login_blocked(conn, "login_blocked_rate_limited_account", uid, "10.0.0.9", "agent")
            cq.record_login_blocked(conn, "login_blocked_rate_limited_unknown_username", None, "10.0.0.9", "agent")
            cq.record_login_blocked(conn, "login_blocked_locked", uid, "10.0.0.9", "agent")
        body = _notes(client, admin, since=datetime.now(timezone.utc) - timedelta(hours=1))
        throttled = [n for n in body["notes"] if n["kind"] == "admin_login_throttled"]
        assert len(throttled) == 1
        assert throttled[0]["username"] == "alice" and throttled[0]["count"] == 3
        assert "10.0.0.9" not in client.get(URL, headers=auth(admin), params={"notes_since": (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()}).text

    def test_a_second_bout_in_another_hour_is_a_new_note(self, client, admin, setup, control_engine):
        """The id carries the hour, so a person read once and blocked again later is announced again (a plain per-account id would stay 'read' forever)."""
        _, uid = setup
        with control_engine.connect() as conn:
            for _ in range(2):
                cq.record_login_blocked(conn, "login_blocked_rate_limited_account", uid, None, None)
            conn.execute(sa.text("UPDATE auth_audit_log SET created_at = created_at - interval '3 hours' WHERE id = (SELECT MIN(id) FROM auth_audit_log WHERE user_id = :u AND event_type = 'login_blocked_rate_limited_account')"), {"u": uid})
            conn.commit()
        body = _notes(client, admin, since=datetime.now(timezone.utc) - timedelta(hours=6))
        ids = [n["id"] for n in body["notes"] if n["kind"] == "admin_login_throttled"]
        assert len(ids) == 1  # grouped per account: the LATEST attempt names the bucket
        first = ids[0]
        with control_engine.connect() as conn:
            conn.execute(sa.text("UPDATE auth_audit_log SET created_at = created_at - interval '2 hours' WHERE user_id = :u"), {"u": uid})
            conn.commit()
        later = [n["id"] for n in _notes(client, admin, since=datetime.now(timezone.utc) - timedelta(hours=9))["notes"] if n["kind"] == "admin_login_throttled"]
        assert later and later != [first]

    def test_throttle_notes_need_a_since(self, client, admin, setup, control_engine):
        _, uid = setup
        with control_engine.connect() as conn:
            cq.record_login_blocked(conn, "login_blocked_rate_limited_account", uid, None, None)
        assert not [n for n in _get(client, admin).json()["notes"] if n["kind"] == "admin_login_throttled"]