"""
GET /api/chats/{id}: `media_count` and `media_unsaved_count`, the numbers behind the chat header's "N media · M unsaved media" line.

"Unsaved" is exactly 'pending' (the archiver would save it); a refused, failed, skipped or removed file is not. The chat LIST never carries them.
"""

import shutil

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

import db
from tests.api.test_admin_wipe_files_api import _account, _pending, _store, _wipe
from tests.helpers import auth, make_admin
from utils.worker_paths import user_dir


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


def _chat(client, token, chat_id):
    resp = client.get(f"/api/chats/{chat_id}", headers=auth(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


def _set_status(archive, status, tg_message_id):
    """Put one message's file row into `status` (a path exists only for 'stored', see ck_message_media_path)."""
    eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
    try:
        with eng.begin() as conn:
            conn.execute(
                sa.text(
                    "UPDATE message_media SET status = :s, file_path = NULL WHERE message_id = (SELECT id FROM messages WHERE tg_message_id = :t)"
                ),
                {"s": status, "t": tg_message_id},
            )
    finally:
        eng.dispose()


def test_counts_every_file_and_those_still_waiting(client, admin, control_engine):
    token, uid, archive = _account(client, admin, control_engine, "alice")
    _store(archive, uid, 1, 1)
    _store(archive, uid, 1, 2)
    _pending(archive, 1, 3)
    chat = _chat(client, token, 1)
    assert (chat["media_count"], chat["media_unsaved_count"]) == (3, 1)


def test_each_chat_has_its_own_numbers(client, admin, control_engine):
    token, uid, archive = _account(client, admin, control_engine, "alice")
    _store(archive, uid, 1, 1)
    _pending(archive, 2, 1)
    _pending(archive, 2, 2)
    assert (_chat(client, token, 1)["media_count"], _chat(client, token, 1)["media_unsaved_count"]) == (1, 0)
    assert (_chat(client, token, 2)["media_count"], _chat(client, token, 2)["media_unsaved_count"]) == (2, 2)


@pytest.mark.parametrize("status", ["too_large", "disk_full", "failed", "unavailable", "skipped"])
def test_a_file_the_archiver_would_not_save_is_not_unsaved(client, admin, control_engine, status):
    token, uid, archive = _account(client, admin, control_engine, "alice")
    _pending(archive, 1, 1)
    _set_status(archive, status, 1)
    chat = _chat(client, token, 1)
    assert (chat["media_count"], chat["media_unsaved_count"]) == (1, 0)


def test_a_removed_file_still_counts_as_media_but_not_as_unsaved(client, admin, control_engine):
    token, uid, archive = _account(client, admin, control_engine, "alice")
    _store(archive, uid, 1, 1)
    _wipe(client, admin, uid, "alice")
    chat = _chat(client, token, 1)
    assert (chat["media_count"], chat["media_unsaved_count"]) == (1, 0)


def test_the_count_follows_the_archiver_saving_a_file(client, admin, control_engine):
    token, uid, archive = _account(client, admin, control_engine, "alice")
    _pending(archive, 1, 1)
    assert _chat(client, token, 1)["media_unsaved_count"] == 1
    _set_status(archive, "failed", 1)
    assert _chat(client, token, 1)["media_unsaved_count"] == 0


def test_the_chat_list_does_not_carry_them(client, admin, control_engine):
    """The list is a constant-cost read; only the open chat's header needs the numbers."""
    token, uid, archive = _account(client, admin, control_engine, "alice")
    _pending(archive, 1, 1)
    items = client.get("/api/chats", headers=auth(token)).json()["items"]
    assert items and items[0]["media_count"] is None and items[0]["media_unsaved_count"] is None


def test_the_storage_card_says_which_accounts_have_an_archive(client, admin, control_engine):
    _account(client, admin, control_engine, "alice")
    from tests.helpers import make_user

    make_user(client, admin, "bob")  # no archive provisioned
    rows = {u["username"]: u for u in client.get("/api/admin/storage", headers=auth(admin)).json()["users"]}
    assert rows["alice"]["has_archive"] is True and rows["bob"]["has_archive"] is False
    assert rows["alice"]["is_admin"] is False and rows["admin"]["is_admin"] is True
