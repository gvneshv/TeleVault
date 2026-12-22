"""
POST /api/admin/users/{id}/wipe-files: the administrator frees disk by deleting an account's saved FILES, never its messages.

Covers what a wipe must do (files leave the disk, records become 'removed', messages and edit history stay, the owner gets a note and the audit log an event)
and every refusal (typed name, own account, admin target, running archiver, missing or outdated archive), and that nothing reaches into another account.
"""

import json
import shutil
import time
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

import db
import db.queries as q
from tests.helpers import T0, auth, make_admin, make_user
from utils.worker_paths import heartbeat_path, media_dir, media_relative_path, user_dir


@pytest.fixture
def admin(client):
    return make_admin(client)


@pytest.fixture(autouse=True)
def _clean_user_dirs():
    """The shared test DATA_DIR keeps files between tests and user ids repeat."""
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)
    yield
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)


def _wipe(client, token, user_id, username):
    return client.post(f"/api/admin/users/{user_id}/wipe-files", json={"confirm_username": username}, headers=auth(token))


def _account(client, admin, control_engine, name):
    """A user with a provisioned archive: (token, user id, archive database name)."""
    token, uid = make_user(client, admin, name)
    assert client.post("/api/archive/provision", headers=auth(token)).status_code in (200, 201)
    with control_engine.connect() as conn:
        ref = conn.execute(sa.text("SELECT archive_db_ref FROM users WHERE id = :u"), {"u": uid}).scalar_one()
    return token, uid, ref


def _message_with_photo(conn, chat_id, tg_id, size):
    """A message with a photo row (still 'pending') and the row's media id."""
    q.upsert_chat(conn, chat_id=chat_id, name=f"c{chat_id}", chat_type="private")
    q.insert_message(conn, tg_message_id=tg_id, chat_id=chat_id, sender_id=None, text=f"words {tg_id}", date=T0, media_kind="photo", media_size=size)
    return int(
        conn.execute(
            sa.text("SELECT mm.id FROM message_media mm JOIN messages m ON m.id = mm.message_id WHERE m.chat_id = :c AND m.tg_message_id = :t"),
            {"c": chat_id, "t": tg_id},
        ).scalar_one()
    )


def _store(archive, user_id, chat_id, tg_id, *, size=3):
    """A message with a STORED photo: the row says so and the file exists on disk. Returns (media id, the file)."""
    eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
    try:
        with eng.connect() as conn:
            media_id = _message_with_photo(conn, chat_id, tg_id, size)
            conn.execute(
                sa.text("UPDATE message_media SET status = 'stored', file_path = :p WHERE id = :i"),
                {"p": media_relative_path(user_id, media_id), "i": media_id},
            )
            conn.commit()
    finally:
        eng.dispose()
    file = media_dir(user_id) / str(media_id)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"x" * size)
    return media_id, file


def _pending(archive, chat_id, tg_id):
    """A message whose photo is still waiting for its download (no file)."""
    eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
    try:
        with eng.connect() as conn:
            _message_with_photo(conn, chat_id, tg_id, 3)
            conn.commit()
    finally:
        eng.dispose()


def _scalar(archive, sql, **params):
    eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
    try:
        with eng.connect() as conn:
            return conn.execute(sa.text(sql), params).scalar()
    finally:
        eng.dispose()


def _beat(user_id):
    heartbeat_path(user_id).parent.mkdir(parents=True, exist_ok=True)
    heartbeat_path(user_id).write_text(json.dumps({"updated_at": time.time()}))


class TestWipe:
    def test_files_leave_the_disk_and_the_records_become_removed(self, client, admin, control_engine):
        _, uid, archive = _account(client, admin, control_engine, "alice")
        _, one = _store(archive, uid, 1, 1, size=10)
        _, two = _store(archive, uid, 1, 2, size=5)
        resp = _wipe(client, admin, uid, "alice")
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"files_removed": 2, "bytes_freed": 15}
        assert not one.exists() and not two.exists()
        assert _scalar(archive, "SELECT COUNT(*) FROM message_media WHERE status = 'removed' AND file_path IS NULL") == 2
        assert _scalar(archive, "SELECT COUNT(*) FROM message_media WHERE status = 'stored'") == 0

    def test_the_messages_and_their_words_stay(self, client, admin, control_engine):
        _, uid, archive = _account(client, admin, control_engine, "alice")
        _store(archive, uid, 1, 1)
        _wipe(client, admin, uid, "alice")
        assert _scalar(archive, "SELECT COUNT(*) FROM messages") == 1
        assert _scalar(archive, "SELECT text FROM messages") == "words 1"

    def test_only_stored_files_change_and_a_pending_one_still_downloads_later(self, client, admin, control_engine):
        _, uid, archive = _account(client, admin, control_engine, "alice")
        _store(archive, uid, 1, 1)
        _pending(archive, 1, 2)
        _wipe(client, admin, uid, "alice")
        assert _scalar(archive, "SELECT COUNT(*) FROM message_media WHERE status = 'pending'") == 1

    def test_the_kept_files_of_earlier_versions_go_too(self, client, admin, control_engine):
        _, uid, archive = _account(client, admin, control_engine, "alice")
        media_id, _ = _store(archive, uid, 1, 1)
        history = media_dir(uid) / "9999"
        history.write_bytes(b"old")
        eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
        try:
            with eng.connect() as conn:
                message_id = conn.execute(sa.text("SELECT id FROM messages")).scalar_one()
                edit_id = conn.execute(
                    sa.text("INSERT INTO message_edits (message_id, old_text, new_text) VALUES (:m, 'a', 'b') RETURNING id"), {"m": message_id}
                ).scalar_one()
                conn.execute(
                    sa.text(
                        "INSERT INTO message_media_history (id, message_id, edit_id, kind, status, size_bytes, file_path) "
                        "VALUES (9999, :m, :e, 'photo', 'stored', 3, :p)"
                    ),
                    {"m": message_id, "e": edit_id, "p": media_relative_path(uid, 9999)},
                )
                conn.commit()
        finally:
            eng.dispose()
        resp = _wipe(client, admin, uid, "alice")
        assert resp.json()["files_removed"] == 2
        assert not history.exists()
        assert _scalar(archive, "SELECT status FROM message_media_history WHERE id = 9999") == "removed"
        assert media_id  # the current file was handled in the same call

    def test_another_accounts_files_are_untouched(self, client, admin, control_engine):
        _, alice, alice_archive = _account(client, admin, control_engine, "alice")
        _, bob, bob_archive = _account(client, admin, control_engine, "bob")
        _store(alice_archive, alice, 1, 1)
        bobs = _store(bob_archive, bob, 1, 1)[1]
        _wipe(client, admin, alice, "alice")
        assert bobs.exists()
        assert _scalar(bob_archive, "SELECT status FROM message_media") == "stored"

    def test_the_owner_sees_the_new_status_in_their_files_numbers(self, client, admin, control_engine):
        token, uid, archive = _account(client, admin, control_engine, "alice")
        _store(archive, uid, 1, 1)
        _wipe(client, admin, uid, "alice")
        usage = client.get("/api/media/usage", headers=auth(token)).json()
        assert usage["counts"]["removed"] == 1 and usage["counts"]["stored"] == 0 and usage["stored_files"] == 0

    def test_the_files_numbers_list_removed_as_zero_before_any_wipe(self, client, admin, control_engine):
        """GET /api/media/usage promises every status, zero when none: the page reads `counts.removed` without checking it exists."""
        token, uid, archive = _account(client, admin, control_engine, "alice")
        _store(archive, uid, 1, 1)
        assert client.get("/api/media/usage", headers=auth(token)).json()["counts"]["removed"] == 0

    def test_the_chat_view_reports_the_removed_status(self, client, admin, control_engine):
        token, uid, archive = _account(client, admin, control_engine, "alice")
        _store(archive, uid, 1, 1)
        _wipe(client, admin, uid, "alice")
        listing = client.get("/api/messages", headers=auth(token), params={"chat_id": 1}).json()
        message = (listing["items"] if isinstance(listing, dict) and "items" in listing else listing)[0]
        assert message["media_status"] == "removed"

    def test_a_second_wipe_finds_nothing_and_still_succeeds(self, client, admin, control_engine):
        _, uid, archive = _account(client, admin, control_engine, "alice")
        _store(archive, uid, 1, 1)
        _wipe(client, admin, uid, "alice")
        assert _wipe(client, admin, uid, "alice").json() == {"files_removed": 0, "bytes_freed": 0}


class TestAuditAndNote:
    def test_the_audit_log_records_who_and_to_whom(self, client, admin, control_engine):
        _, uid, archive = _account(client, admin, control_engine, "alice")
        _store(archive, uid, 1, 1)
        _wipe(client, admin, uid, "alice")
        with control_engine.connect() as conn:
            row = conn.execute(
                sa.text("SELECT user_id, actor_id FROM auth_audit_log WHERE event_type = 'media_files_wiped_by_admin'")
            ).one()
        assert row[0] == uid and row[1] == client.get("/api/auth/me", headers=auth(admin)).json()["id"]

    def test_the_owner_gets_a_note_with_no_names_in_it(self, client, admin, control_engine):
        token, uid, archive = _account(client, admin, control_engine, "alice")
        _store(archive, uid, 1, 1)
        since = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        _wipe(client, admin, uid, "alice")
        notes = client.get("/api/alerts", headers=auth(token), params={"notes_since": since}).json()["notes"]
        wiped = [n for n in notes if n["kind"] == "files_wiped"]
        assert len(wiped) == 1 and wiped[0]["id"].startswith("wipe:")
        assert wiped[0]["chat_name"] is None and wiped[0]["username"] is None and wiped[0]["user_id"] is None

    def test_another_account_gets_no_note(self, client, admin, control_engine):
        _, alice, alice_archive = _account(client, admin, control_engine, "alice")
        bob_token, _, _ = _account(client, admin, control_engine, "bob")
        since = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        _wipe(client, admin, alice, "alice")
        notes = client.get("/api/alerts", headers=auth(bob_token), params={"notes_since": since}).json()["notes"]
        assert not [n for n in notes if n["kind"] == "files_wiped"]

    def test_a_note_is_only_listed_when_the_client_asks_for_events(self, client, admin, control_engine):
        token, uid, _ = _account(client, admin, control_engine, "alice")
        _wipe(client, admin, uid, "alice")
        assert not [n for n in client.get("/api/alerts", headers=auth(token)).json()["notes"] if n["kind"] == "files_wiped"]

    def test_a_refused_wipe_leaves_no_event(self, client, admin, control_engine):
        _, uid, _ = _account(client, admin, control_engine, "alice")
        assert _wipe(client, admin, uid, "not-alice").status_code == 400
        with control_engine.connect() as conn:
            assert conn.execute(sa.text("SELECT COUNT(*) FROM auth_audit_log WHERE event_type = 'media_files_wiped_by_admin'")).scalar_one() == 0


class TestRefusals:
    def test_the_typed_name_must_match_and_nothing_is_touched(self, client, admin, control_engine):
        _, uid, archive = _account(client, admin, control_engine, "alice")
        file = _store(archive, uid, 1, 1)[1]
        resp = _wipe(client, admin, uid, "Alice")
        assert resp.status_code == 400 and resp.json()["detail"]["reason"] == "confirmation_mismatch"
        assert file.exists() and _scalar(archive, "SELECT status FROM message_media") == "stored"

    def test_a_missing_confirmation_is_422(self, client, admin, control_engine):
        _, uid, _ = _account(client, admin, control_engine, "alice")
        assert client.post(f"/api/admin/users/{uid}/wipe-files", json={}, headers=auth(admin)).status_code == 422

    def test_an_over_long_confirmation_is_422(self, client, admin, control_engine):
        _, uid, _ = _account(client, admin, control_engine, "alice")
        assert _wipe(client, admin, uid, "a" * 500).status_code == 422

    def test_an_unknown_user_is_404(self, client, admin):
        assert _wipe(client, admin, 999_999, "ghost").status_code == 404

    def test_the_admin_cannot_wipe_their_own_files_here(self, client, admin):
        admin_id = client.get("/api/auth/me", headers=auth(admin)).json()["id"]
        assert _wipe(client, admin, admin_id, "admin").status_code == 400

    def test_an_account_without_an_archive_is_409(self, client, admin):
        _, uid = make_user(client, admin, "alice")
        resp = _wipe(client, admin, uid, "alice")
        assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "archive_unattached"

    def test_a_running_archiver_blocks_it_and_nothing_is_touched(self, client, admin, control_engine):
        _, uid, archive = _account(client, admin, control_engine, "alice")
        file = _store(archive, uid, 1, 1)[1]
        _beat(uid)
        try:
            resp = _wipe(client, admin, uid, "alice")
        finally:
            heartbeat_path(uid).unlink(missing_ok=True)
        assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "already_running"
        assert file.exists() and _scalar(archive, "SELECT status FROM message_media") == "stored"

    def test_another_accounts_running_archiver_does_not_block_it(self, client, admin, control_engine):
        _, alice, _ = _account(client, admin, control_engine, "alice")
        _, bob, _ = _account(client, admin, control_engine, "bob")
        _beat(bob)
        try:
            assert _wipe(client, admin, alice, "alice").status_code == 200
        finally:
            heartbeat_path(bob).unlink(missing_ok=True)

    def test_an_archive_that_was_not_migrated_is_409_archive_outdated(self, client, admin, control_engine):
        """An archive from before the 'removed' status still has the old CHECK constraint: the wipe must refuse instead of failing on it."""
        _, uid, archive = _account(client, admin, control_engine, "alice")
        file = _store(archive, uid, 1, 1)[1]
        old = "status IN ('pending', 'stored', 'too_large', 'disk_full', 'unavailable', 'failed', 'skipped')"
        eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
        try:
            with eng.begin() as conn:
                conn.execute(sa.text("ALTER TABLE message_media DROP CONSTRAINT ck_message_media_status"))
                conn.execute(sa.text(f"ALTER TABLE message_media ADD CONSTRAINT ck_message_media_status CHECK ({old})"))
            db.dispose_tenant_engine(archive)
            q._archives_with_removed_status.discard(archive)
            resp = _wipe(client, admin, uid, "alice")
        finally:
            eng.dispose()
        assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "archive_outdated"
        assert file.exists()


class TestAccess:
    def test_a_non_admin_cannot_use_it(self, client, admin, control_engine):
        token, uid, _ = _account(client, admin, control_engine, "alice")
        resp = _wipe(client, token, uid, "alice")
        assert resp.status_code == 403 and resp.json()["detail"]["reason"] == "not_admin"
