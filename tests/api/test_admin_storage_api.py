"""GET /api/admin/storage - the admin's view of the disk: byte counts per account and for the server, never anyone's content."""

import dataclasses
import shutil

import pytest

from api.routes import admin as admin_routes
from tests.helpers import auth, make_admin, make_user
from utils.worker_paths import media_dir, user_dir


@pytest.fixture
def admin(client):
    return make_admin(client)


def _write_file(user_id: int, name: str, size: int) -> None:
    folder = media_dir(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(b"x" * size)


@pytest.fixture(autouse=True)
def _clean_user_dirs():
    """The test data directory is shared and user ids repeat from test to test: no file may leak in or out."""
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)
    yield
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)


def _storage(client, token):
    resp = client.get("/api/admin/storage", headers=auth(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestAccess:
    def test_an_ordinary_account_is_refused(self, client, admin):
        token, _ = make_user(client, admin, "alice")
        resp = client.get("/api/admin/storage", headers=auth(token))
        assert resp.status_code == 403 and resp.json()["detail"]["reason"] == "not_admin"

    def test_no_token_is_refused(self, client):
        assert client.get("/api/admin/storage").status_code == 401


class TestNumbers:
    def test_every_account_is_listed_with_what_its_files_take(self, client, admin):
        _, alice = make_user(client, admin, "alice")
        _write_file(alice, "1", 1000)
        _write_file(alice, "2", 500)
        body = _storage(client, admin)
        rows = {u["username"]: u for u in body["users"]}
        assert set(rows) == {"admin", "alice"}
        assert rows["alice"]["files_bytes"] == 1500
        assert rows["admin"]["files_bytes"] == 0

    def test_biggest_consumer_comes_first(self, client, admin):
        _, alice = make_user(client, admin, "alice")
        _, bob = make_user(client, admin, "bob")
        _write_file(alice, "1", 100)
        _write_file(bob, "1", 900)
        assert [u["username"] for u in _storage(client, admin)["users"]][:2] == ["bob", "alice"]

    def test_percent_is_measured_against_the_account_limit(self, client, admin, monkeypatch):
        monkeypatch.setattr(admin_routes, "settings", dataclasses.replace(admin_routes.settings, media_account_limit_bytes=1000))
        _, alice = make_user(client, admin, "alice")
        _write_file(alice, "1", 850)
        row = next(u for u in _storage(client, admin)["users"] if u["username"] == "alice")
        assert (row["limit_bytes"], row["files_percent"]) == (1000, 85)

    def test_files_over_a_lowered_limit_show_more_than_100_percent(self, client, admin, monkeypatch):
        monkeypatch.setattr(admin_routes, "settings", dataclasses.replace(admin_routes.settings, media_account_limit_bytes=1000))
        _, alice = make_user(client, admin, "alice")
        _write_file(alice, "1", 2500)
        row = next(u for u in _storage(client, admin)["users"] if u["username"] == "alice")
        assert row["files_percent"] == 250

    def test_the_server_block_adds_up(self, client, admin):
        _, alice = make_user(client, admin, "alice")
        _write_file(alice, "1", 1234)
        server = _storage(client, admin)["server"]
        assert server["accounts_files_bytes"] == 1234
        assert server["total_bytes"] > 0
        assert server["used_bytes"] + server["free_bytes"] <= server["total_bytes"]

    def test_database_size_is_there_only_for_an_account_with_an_archive(self, client, admin):
        token, _ = make_user(client, admin, "alice")
        make_user(client, admin, "bob")
        assert client.post("/api/archive/provision", headers=auth(token)).status_code in (200, 201)
        rows = {u["username"]: u for u in _storage(client, admin)["users"]}
        assert rows["alice"]["database_bytes"] and rows["alice"]["database_bytes"] > 0
        assert rows["bob"]["database_bytes"] is None
        assert rows["admin"]["database_bytes"] is None


class TestNothingPrivateLeaves:
    def test_only_numbers_and_the_username_are_returned(self, client, admin):
        _, alice = make_user(client, admin, "alice")
        _write_file(alice, "secret-file-name", 10)
        text = client.get("/api/admin/storage", headers=auth(admin)).text
        assert "secret-file-name" not in text
        assert "password" not in text and "telegram" not in text.lower()
