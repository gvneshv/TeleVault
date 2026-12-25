"""api/push_dispatcher.py: one round = one notification per device with new deletions, privacy-safe, at-most-once, self-cleaning."""

import json
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
import sqlalchemy as sa

import control_db.queries as cq
from api import push_dispatcher as pd
from tests.api.test_alerts_api import _flag_deleted_at, _provision
from tests.helpers import auth, make_admin, make_user, seed_archive_by_name

T = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
ENDPOINT = "https://fcm.googleapis.com/fcm/send/device-one"


class Recorder:
    """A fake push service: remembers what it was asked to send and answers with a chosen result."""

    def __init__(self, result: pd.SendResult = "ok"):
        self.result: pd.SendResult = result
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, sub, payload) -> pd.SendResult:
        self.calls.append((sub["endpoint"], payload))
        return self.result


@pytest.fixture
def account(client, control_engine):
    admin = make_admin(client)
    token, uid = make_user(client, admin, "alice")
    archive = _provision(client, token)
    seed_archive_by_name(archive, chat_id=200, name="Secret Chat Name", messages=[(i, 11, f"private words {i}") for i in range(1, 8)])
    return token, uid, archive, admin


def _subscribe(control_engine, uid, cursor, endpoint=ENDPOINT, lang="en"):
    with control_engine.connect() as conn:
        assert cq.save_push_subscription(conn, uid, endpoint, "p256dh-key", "auth-key", lang, cursor) == "ok"


def _cursor(control_engine, endpoint=ENDPOINT):
    with control_engine.connect() as conn:
        return conn.execute(sa.text("SELECT cursor_at FROM push_subscriptions WHERE endpoint = :e"), {"e": endpoint}).scalar()


class TestBuildPayload:
    def test_one_and_many_in_both_languages(self):
        assert pd.build_payload("deleted", 1, "en")["body"] == "A message was deleted"
        assert pd.build_payload("deleted", 3, "en")["body"] == "3 messages were deleted"
        assert pd.build_payload("deleted", 1, "uk")["body"] == "Повідомлення видалено"
        assert pd.build_payload("deleted", 3, "uk")["body"] == "Видалено повідомлень: 3"
        assert pd.build_payload("deleted", 3, "xx")["body"] == "3 messages were deleted", "an unknown language falls back to English"

    def test_the_payload_is_fixed_text_a_count_and_a_link_only(self):
        payload = pd.build_payload("deleted", 5, "en")
        assert set(payload) == {"title", "body", "tag", "url"}
        assert payload["url"] == "/#/chats"

    def test_the_link_is_the_exact_message_the_chat_or_the_list(self):
        assert pd.build_payload("deleted", 1, "en", 200, 41)["url"] == "/#/chats/200/m/41"
        assert pd.build_payload("deleted", 4, "en", 200, None)["url"] == "/#/chats/200"
        assert pd.build_payload("deleted", 4, "en", None, None)["url"] == "/#/chats"
        assert pd.build_payload("test", 0, "en", 200, 41)["url"] == "/#/chats", "the test notification never links anywhere private"


class TestDeepLink:
    """The ids travel inside the encrypted payload only; the link must match what the bell opens."""

    def _bell_target(self, client, token):
        notes = client.get("/api/alerts", headers=auth(token), params={"notes_since": (T - timedelta(days=1)).isoformat()}).json()["notes"]
        note = next(n for n in notes if n["kind"] == "deleted")
        return f"/#/chats/{note['chat_id']}/m/{note['message_id']}"

    def test_one_deletion_opens_that_exact_message(self, account, client, control_engine):
        token, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        _flag_deleted_at(archive, 2, T + timedelta(minutes=1))
        sender = Recorder()
        pd.dispatch_once(sender)
        assert sender.calls[0][1]["url"] == self._bell_target(client, token)
        assert sender.calls[0][1]["url"].startswith("/#/chats/200/m/")

    def test_several_deletions_in_one_chat_open_that_chat(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        for i in (1, 2):
            _flag_deleted_at(archive, i, T + timedelta(minutes=i))
        sender = Recorder()
        pd.dispatch_once(sender)
        assert sender.calls[0][1]["url"] == "/#/chats/200"

    def test_deletions_in_several_chats_open_the_list(self, account, control_engine):
        _, uid, archive, _ = account
        seed_archive_by_name(archive, chat_id=300, name="Other", messages=[(1, 11, "x")])
        _subscribe(control_engine, uid, T)
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1), chat_id=200)
        _flag_deleted_at(archive, 1, T + timedelta(minutes=2), chat_id=300)
        sender = Recorder()
        pd.dispatch_once(sender)
        assert sender.calls[0][1]["url"] == "/#/chats"


class TestDispatchOnce:
    def test_new_deletions_become_one_notification(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        for i in (1, 2, 3):
            _flag_deleted_at(archive, i, T + timedelta(minutes=i))
        sender = Recorder()
        assert pd.dispatch_once(sender) == 1
        assert [(e, p["body"]) for e, p in sender.calls] == [(ENDPOINT, "3 messages were deleted")]

    def test_nothing_private_is_in_the_payload(self, account, control_engine):
        """The payload leaves the server (through Google, Mozilla or Apple): no chat name, no message text, no username."""
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))
        sender = Recorder()
        pd.dispatch_once(sender)
        text = json.dumps(sender.calls[0][1])
        for secret in ("Secret Chat Name", "private words", "alice"):
            assert secret not in text

    def test_deletions_before_the_device_subscribed_are_not_replayed(self, account, control_engine):
        _, uid, archive, _ = account
        _flag_deleted_at(archive, 1, T)
        _subscribe(control_engine, uid, T + timedelta(hours=1))
        sender = Recorder()
        assert pd.dispatch_once(sender) == 0 and sender.calls == []

    def test_a_second_round_does_not_repeat_the_notification(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))
        sender = Recorder()
        pd.dispatch_once(sender)
        pd.dispatch_once(sender)
        assert len(sender.calls) == 1
        _flag_deleted_at(archive, 2, T + timedelta(minutes=2))
        pd.dispatch_once(sender)
        assert [p["body"] for _, p in sender.calls] == ["A message was deleted", "A message was deleted"]

    def test_the_cursor_moves_to_the_newest_deletion_before_sending(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        _flag_deleted_at(archive, 1, T + timedelta(minutes=5))
        seen = []
        def sender(sub, payload) -> pd.SendResult:
            seen.append(_cursor(control_engine))
            return "ok"

        pd.dispatch_once(sender)
        assert seen == [T + timedelta(minutes=5)], "at-most-once: already moved when the push is attempted"

    def test_a_failing_push_service_is_not_retried_and_keeps_the_device(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))
        sender = Recorder("error")
        assert pd.dispatch_once(sender) == 0
        pd.dispatch_once(sender)
        assert len(sender.calls) == 1
        assert _cursor(control_engine) is not None

    def test_a_device_the_service_reports_gone_is_removed(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))
        pd.dispatch_once(Recorder("gone"))
        assert _cursor(control_engine) is None

    def test_each_device_has_its_own_cursor_and_language(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T, ENDPOINT, "en")
        _subscribe(control_engine, uid, T + timedelta(minutes=10), "https://fcm.googleapis.com/fcm/send/device-two", "uk")
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))
        sender = Recorder()
        pd.dispatch_once(sender)
        assert [(e, p["body"]) for e, p in sender.calls] == [(ENDPOINT, "A message was deleted")]

    def test_a_locked_account_gets_nothing(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))
        with control_engine.begin() as conn:
            conn.execute(sa.text("UPDATE users SET is_locked = true WHERE id = :i"), {"i": uid})
        sender = Recorder()
        assert pd.dispatch_once(sender) == 0 and sender.calls == []

    def test_one_accounts_deletions_never_reach_anothers_device(self, account, client, control_engine):
        _, uid, archive, admin = account
        bob_token, bob = make_user(client, admin, "bob")
        bob_archive = _provision(client, bob_token)
        seed_archive_by_name(bob_archive, chat_id=200, name="b", messages=[(1, 11, "x")])
        _subscribe(control_engine, bob, T, "https://fcm.googleapis.com/fcm/send/bob")
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))  # alice's archive only
        sender = Recorder()
        assert pd.dispatch_once(sender) == 0 and sender.calls == []

    def test_a_sender_that_raises_does_not_stop_the_other_devices(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T, ENDPOINT)
        _subscribe(control_engine, uid, T, "https://fcm.googleapis.com/fcm/send/device-two")
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))
        calls = []

        def flaky(sub, payload) -> pd.SendResult:
            calls.append(sub["endpoint"])
            if len(calls) == 1:
                raise RuntimeError("boom")
            return "ok"

        assert pd.dispatch_once(flaky) == 1 and len(calls) == 2

    def test_without_subscriptions_a_round_is_a_no_op(self, account):
        assert pd.dispatch_once(Recorder()) == 0

    def test_two_rounds_racing_for_the_same_range_send_once(self, account, control_engine):
        """The compare-and-set: whoever moves the cursor first owns the push."""
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T)
        with control_engine.connect() as conn:
            (sub,) = cq.list_push_subscriptions(conn)
            assert cq.claim_push_cursor(conn, sub["id"], sub["cursor_at"], T + timedelta(minutes=1)) is True
            assert cq.claim_push_cursor(conn, sub["id"], sub["cursor_at"], T + timedelta(minutes=1)) is False


class TestShutdown:
    """The 2026-12-24 hang: a push round stuck at shutdown kept the whole process alive for minutes."""

    def test_the_loop_runs_rounds_and_stops(self):
        rounds = []
        loop = pd.PushLoop(0, round_fn=lambda should_stop: rounds.append(1))
        loop.start()
        deadline = time.monotonic() + 5
        while len(rounds) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        loop.stop()
        assert len(rounds) >= 3
        settled = len(rounds)
        time.sleep(0.1)
        assert len(rounds) <= settled + 1, "no new rounds after stop()"

    def test_stop_does_not_wait_for_a_round_that_is_stuck(self):
        release = threading.Event()
        entered = threading.Event()

        def stuck(should_stop):
            entered.set()
            release.wait(30)

        loop = pd.PushLoop(0, round_fn=stuck)
        loop.start()
        assert entered.wait(5)
        started = time.monotonic()
        loop.stop(timeout=0.2)
        assert time.monotonic() - started < 2
        thread = loop._thread
        assert thread is not None and thread.daemon, "a daemon thread can never keep the process alive"
        release.set()
        thread.join(5)

    def test_a_failing_round_does_not_end_the_loop(self):
        calls = []

        def flaky(should_stop):
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("boom")

        loop = pd.PushLoop(0, round_fn=flaky)
        loop.start()
        deadline = time.monotonic() + 5
        while len(calls) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        loop.stop()
        assert len(calls) >= 3

    def test_a_round_that_is_told_to_stop_skips_the_remaining_devices(self, account, control_engine):
        _, uid, archive, _ = account
        _subscribe(control_engine, uid, T, ENDPOINT)
        _subscribe(control_engine, uid, T, "https://fcm.googleapis.com/fcm/send/device-two")
        _flag_deleted_at(archive, 1, T + timedelta(minutes=1))
        sender = Recorder()
        assert pd.dispatch_once(sender, should_stop=lambda: True) == 0 and sender.calls == []


class TestLifespanLoop:
    def test_the_loop_is_off_under_test(self):
        from config import settings

        assert settings.push_poll_seconds == 0