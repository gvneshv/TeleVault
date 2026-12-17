"""PUT /api/admin/users/{id}/media-limit and what it changes: the admin's Storage numbers, the account's own Files bar, the audit log."""

import dataclasses
import shutil

import pytest
import sqlalchemy as sa

from api.routes import admin as admin_routes
from control_db import queries as cq
from tests.helpers import auth, make_admin, make_user
from utils.worker_paths import user_dir

GIB = 1024**3


@pytest.fixture
def admin(client):
    return make_admin(client)


@pytest.fixture(autouse=True)
def _clean_user_dirs():
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)
    yield
    for uid in range(1, 20):
        shutil.rmtree(user_dir(uid), ignore_errors=True)


def _put(client, token, user_id, limit_gb):
    return client.put(f"/api/admin/users/{user_id}/media-limit", json={"limit_gb": limit_gb}, headers=auth(token))


def _row(client, token, username):
    body = client.get("/api/admin/storage", headers=auth(token)).json()
    return next(u for u in body["users"] if u["username"] == username), body


class TestSetting:
    def test_a_new_limit_shows_in_the_storage_numbers_as_custom(self, client, admin):
        _, alice = make_user(client, admin, "alice")
        assert _put(client, admin, alice, 3).status_code == 200
        row, body = _row(client, admin, "alice")
        assert (row["limit_bytes"], row["limit_is_custom"]) == (3 * GIB, True)
        assert body["default_limit_bytes"] != 3 * GIB
        other, _ = _row(client, admin, "admin")
        assert other["limit_is_custom"] is False and other["limit_bytes"] == body["default_limit_bytes"]

    def test_null_puts_the_account_back_on_the_default(self, client, admin):
        _, alice = make_user(client, admin, "alice")
        _put(client, admin, alice, 3)
        assert _put(client, admin, alice, None).status_code == 200
        row, body = _row(client, admin, "alice")
        assert (row["limit_is_custom"], row["limit_bytes"]) == (False, body["default_limit_bytes"])

    def test_percent_follows_the_accounts_own_limit(self, client, admin, monkeypatch):
        from utils.worker_paths import media_dir

        _, alice = make_user(client, admin, "alice")
        _put(client, admin, alice, 1)
        media_dir(alice).mkdir(parents=True, exist_ok=True)
        (media_dir(alice) / "1").write_bytes(b"x" * 1000)
        monkeypatch.setattr(admin_routes, "directory_bytes", lambda path: GIB // 2)
        row, _ = _row(client, admin, "alice")
        assert row["files_percent"] == 50

    def test_the_accounts_own_files_bar_uses_it(self, client, admin):
        token, alice = make_user(client, admin, "alice")
        assert client.post("/api/archive/provision", headers=auth(token)).status_code in (200, 201)
        _put(client, admin, alice, 7)
        usage = client.get("/api/media/usage", headers=auth(token)).json()
        assert usage["limit_bytes"] == 7 * GIB

    def test_the_change_is_in_the_audit_log_with_the_value(self, client, admin, control_engine):
        _, alice = make_user(client, admin, "alice")
        _put(client, admin, alice, 5)
        _put(client, admin, alice, None)
        with control_engine.connect() as conn:
            events = [r[0] for r in conn.execute(sa.text("SELECT event_type FROM auth_audit_log WHERE user_id = :u ORDER BY id"), {"u": alice})]
        assert f"media_limit_set_by_admin ({5 * GIB} bytes)" in events
        assert "media_limit_reset_by_admin" in events


class TestRefusals:
    @pytest.mark.parametrize("bad", [0, -1, 100_001, "ten", 1.5])
    def test_a_value_outside_the_bounds_is_422(self, client, admin, bad):
        _, alice = make_user(client, admin, "alice")
        assert _put(client, admin, alice, bad).status_code == 422

    def test_an_unknown_account_is_404(self, client, admin):
        assert _put(client, admin, 999_999, 5).status_code == 404

    def test_an_ordinary_account_is_refused(self, client, admin):
        token, alice = make_user(client, admin, "alice")
        assert _put(client, token, alice, 50).status_code == 403

    def test_before_the_migration_ran_it_says_so_and_changes_nothing(self, client, admin, monkeypatch):
        _, alice = make_user(client, admin, "alice")
        monkeypatch.setattr(cq, "_has_media_limit_column", lambda conn: False)
        resp = _put(client, admin, alice, 5)
        assert resp.status_code == 503 and resp.json()["detail"]["reason"] == "control_database_not_migrated"
        monkeypatch.undo()
        assert _row(client, admin, "alice")[0]["limit_is_custom"] is False


class TestStorageBudget:
    def test_the_server_block_carries_the_databases_and_the_budget(self, client, admin, monkeypatch):
        monkeypatch.setattr(admin_routes, "settings", dataclasses.replace(admin_routes.settings, storage_budget_bytes=50 * GIB))
        server = client.get("/api/admin/storage", headers=auth(admin)).json()["server"]
        assert server["budget_bytes"] == 50 * GIB
        assert server["databases_bytes"] > 0  # at least the control database

    def test_no_budget_set_is_null(self, client, admin, monkeypatch):
        monkeypatch.setattr(admin_routes, "settings", dataclasses.replace(admin_routes.settings, storage_budget_bytes=0))
        assert client.get("/api/admin/storage", headers=auth(admin)).json()["server"]["budget_bytes"] is None

    def test_an_archive_database_adds_to_the_total(self, client, admin):
        token, _ = make_user(client, admin, "alice")
        before = client.get("/api/admin/storage", headers=auth(admin)).json()["server"]["databases_bytes"]
        assert client.post("/api/archive/provision", headers=auth(token)).status_code in (200, 201)
        after = client.get("/api/admin/storage", headers=auth(admin)).json()["server"]["databases_bytes"]
        assert after > before
