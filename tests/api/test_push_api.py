"""/api/push: registering a browser for Web Push (key, subscribe, unsubscribe, test), per account and with the server-side request forgery guard."""

import pytest
import sqlalchemy as sa

import control_db.queries as cq
from api.routes import push as push_route
from tests.helpers import auth, make_admin, make_user

GOOD = "https://fcm.googleapis.com/fcm/send/device-one"
KEYS = {"p256dh": "BPk-pretend-p256dh-key", "auth": "pretend-auth"}


@pytest.fixture(autouse=True)
def _no_test_cooldown():
    push_route._last_test.clear()
    yield
    push_route._last_test.clear()


@pytest.fixture
def alice(client):
    admin = make_admin(client)
    token, uid = make_user(client, admin, "alice")
    return token, uid, admin


def _sub(client, token, endpoint=GOOD, lang="en", keys=KEYS):
    return client.post("/api/push/subscriptions", headers=auth(token), json={"endpoint": endpoint, "keys": keys, "lang": lang})


def _rows(control_engine):
    with control_engine.connect() as conn:
        return conn.execute(sa.text("SELECT * FROM push_subscriptions ORDER BY id")).mappings().all()


class TestKey:
    def test_the_public_key_is_served_and_stable(self, client, alice):
        token, _, _ = alice
        first = client.get("/api/push/key", headers=auth(token))
        assert first.status_code == 200
        assert len(first.json()["public_key"]) == 87  # 65 bytes, base64url without padding
        assert client.get("/api/push/key", headers=auth(token)).json() == first.json()


class TestSubscribe:
    def test_a_device_is_saved_with_its_keys_encrypted(self, client, alice, control_engine):
        token, uid, _ = alice
        resp = _sub(client, token, lang="uk")
        assert resp.status_code == 201 and resp.json() == {"subscribed": True}
        (row,) = _rows(control_engine)
        assert row["user_id"] == uid and row["endpoint"] == GOOD and row["lang"] == "uk"
        assert KEYS["p256dh"] not in row["p256dh"] and KEYS["auth"] not in row["auth"], "stored encrypted, not in the clear"
        with control_engine.connect() as conn:
            (sub,) = cq.list_push_subscriptions(conn)
        assert sub["p256dh"] == KEYS["p256dh"] and sub["auth"] == KEYS["auth"]

    @pytest.mark.parametrize(
        "endpoint",
        ["http://fcm.googleapis.com/x", "https://127.0.0.1/x", "https://169.254.169.254/latest", "https://evil.example.com/x", "https://googleapis.com.evil.example/x"],
    )
    def test_an_address_outside_the_push_services_is_refused(self, client, alice, control_engine, endpoint):
        token, _, _ = alice
        resp = _sub(client, token, endpoint=endpoint)
        assert resp.status_code == 422 and resp.json()["detail"]["reason"] == "push_endpoint_not_allowed"
        assert _rows(control_engine) == []

    def test_oversized_or_unknown_fields_are_refused(self, client, alice):
        token, _, _ = alice
        assert _sub(client, token, endpoint="https://fcm.googleapis.com/" + "a" * 3000).status_code == 422
        assert _sub(client, token, keys={"p256dh": "x" * 300, "auth": "a"}).status_code == 422
        assert _sub(client, token, lang="de").status_code == 422
        resp = client.post("/api/push/subscriptions", headers=auth(token), json={"endpoint": GOOD, "keys": KEYS, "extra": 1})
        assert resp.status_code == 422

    def test_sending_it_again_refreshes_but_keeps_the_cursor(self, client, alice, control_engine):
        token, _, _ = alice
        _sub(client, token)
        (before,) = _rows(control_engine)
        resp = _sub(client, token, lang="uk", keys={"p256dh": "BPk-new", "auth": "new-auth"})
        assert resp.status_code == 201
        (after,) = _rows(control_engine)
        assert after["id"] == before["id"] and after["cursor_at"] == before["cursor_at"], "a refresh must not skip or replay deletions"
        assert after["lang"] == "uk"

    def test_the_same_browser_under_another_account_changes_hands_and_restarts_its_cursor(self, client, alice, control_engine):
        token, uid, admin = alice
        bob_token, bob = make_user(client, admin, "bob")
        _sub(client, token)
        (first,) = _rows(control_engine)
        assert _sub(client, bob_token).status_code == 201
        (second,) = _rows(control_engine)
        assert second["id"] == first["id"] and second["user_id"] == bob
        assert second["cursor_at"] > first["cursor_at"], "the new owner must not inherit the old cursor"

    def test_there_is_a_limit_per_account_but_a_known_device_is_still_refreshable(self, client, alice, control_engine):
        token, _, _ = alice
        for i in range(cq.MAX_PUSH_DEVICES_PER_USER):
            assert _sub(client, token, endpoint=f"https://fcm.googleapis.com/fcm/send/d{i}").status_code == 201
        over = _sub(client, token, endpoint="https://fcm.googleapis.com/fcm/send/one-too-many")
        assert over.status_code == 409 and over.json()["detail"]["reason"] == "too_many_push_devices"
        assert _sub(client, token, endpoint="https://fcm.googleapis.com/fcm/send/d0").status_code == 201
        assert len(_rows(control_engine)) == cq.MAX_PUSH_DEVICES_PER_USER

    def test_an_unmigrated_control_database_says_so(self, client, alice, monkeypatch):
        token, _, _ = alice
        monkeypatch.setattr(cq, "push_table_ready", lambda conn: False)
        resp = _sub(client, token)
        assert resp.status_code == 503 and resp.json()["detail"]["reason"] == "control_database_not_migrated"


UNSUB = "/api/push/unsubscribe"


class TestUnsubscribe:
    def test_the_address_is_never_part_of_a_url(self, client, alice):
        """A URL lands in access logs and proxies; the device address belongs in the body.
        The old DELETE-with-query route is gone."""
        token, _, _ = alice
        _sub(client, token)
        resp = client.delete("/api/push/subscriptions", headers=auth(token), params={"endpoint": GOOD})
        assert resp.status_code in (404, 405)
        assert client.post(UNSUB, headers=auth(token), params={"endpoint": GOOD}).status_code == 422, "the query string is not read"

    def test_a_device_can_be_removed(self, client, alice, control_engine):
        token, _, _ = alice
        _sub(client, token)
        resp = client.post(UNSUB, headers=auth(token), json={"endpoint": GOOD})
        assert resp.status_code == 200 and resp.json() == {"subscribed": False}
        assert _rows(control_engine) == []

    def test_removing_an_unknown_device_is_not_an_error(self, client, alice):
        token, _, _ = alice
        assert client.post(UNSUB, headers=auth(token), json={"endpoint": GOOD}).status_code == 200

    def test_nobody_can_remove_another_accounts_device(self, client, alice, control_engine):
        token, _, admin = alice
        bob_token, _ = make_user(client, admin, "bob")
        _sub(client, token)
        client.post(UNSUB, headers=auth(bob_token), json={"endpoint": GOOD})
        assert len(_rows(control_engine)) == 1

    def test_deleting_the_account_removes_its_devices(self, client, alice, control_engine):
        token, uid, _ = alice
        _sub(client, token)
        with control_engine.begin() as conn:
            conn.execute(sa.text("DELETE FROM users WHERE id = :i"), {"i": uid})
        assert _rows(control_engine) == []


class TestTestPush:
    def test_a_test_notification_goes_to_the_callers_own_device(self, client, alice, monkeypatch):
        token, _, _ = alice
        sent = []
        monkeypatch.setattr(push_route, "send_web_push", lambda sub, payload: sent.append((sub["endpoint"], payload)) or "ok")
        _sub(client, token, lang="uk")
        resp = client.post("/api/push/test", headers=auth(token), json={"endpoint": GOOD})
        assert resp.status_code == 200 and resp.json() == {"sent": True}
        assert sent[0][0] == GOOD and sent[0][1]["body"] == "Сповіщення працюють на цьому пристрої"

    def test_a_device_the_push_service_dropped_is_forgotten(self, client, alice, control_engine, monkeypatch):
        token, _, _ = alice
        monkeypatch.setattr(push_route, "send_web_push", lambda sub, payload: "gone")
        _sub(client, token)
        assert client.post("/api/push/test", headers=auth(token), json={"endpoint": GOOD}).json() == {"sent": False}
        assert _rows(control_engine) == []

    def test_someone_elses_or_unknown_device_is_404(self, client, alice, monkeypatch):
        token, _, admin = alice
        bob_token, _ = make_user(client, admin, "bob")
        monkeypatch.setattr(push_route, "send_web_push", lambda sub, payload: "ok")
        _sub(client, token)
        assert client.post("/api/push/test", headers=auth(bob_token), json={"endpoint": GOOD}).status_code == 404

    def test_pressing_it_twice_quickly_is_slowed_down(self, client, alice, monkeypatch):
        token, _, _ = alice
        monkeypatch.setattr(push_route, "send_web_push", lambda sub, payload: "ok")
        _sub(client, token)
        assert client.post("/api/push/test", headers=auth(token), json={"endpoint": GOOD}).status_code == 200
        assert client.post("/api/push/test", headers=auth(token), json={"endpoint": GOOD}).status_code == 429
