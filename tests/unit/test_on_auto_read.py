"""
handlers/on_auto_read.py - the one handler that ACTS on the real Telegram account.

The database layer is replaced by recorders and the pacing constants are shrunk, so the real asyncio timing logic runs in milliseconds:
what is under test is WHEN a read is sent (coalescing, the minimum gap, the newest id), for WHICH chats (chosen only, never private, never outgoing),
and that nothing ever gets in the way of archiving.
"""

import asyncio
import logging
from types import SimpleNamespace

import pytest
from sqlalchemy.exc import OperationalError
from telethon import events, types

from handlers import ingest_filter, on_auto_read

FIRST = 0.03
GAP = 0.12


class FakeClient:
    """Captures the builder and the handler, and records every read acknowledgement exactly as Telethon would receive it."""

    def __init__(self):
        self.builder = None
        self.handler = None
        self.acks: list[tuple[int, dict]] = []
        self.fail_next = 0
        self.dialogs: list = []  # what messages.getPeerDialogs answers with
        self.requests: list = []
        self.unresolvable: set[int] = set()

    def on(self, builder):
        def decorator(fn):
            self.builder, self.handler = builder, fn
            return fn

        return decorator

    async def get_input_entity(self, chat_id):
        if chat_id in self.unresolvable:
            raise ValueError("unknown chat")
        return SimpleNamespace(chat_id=chat_id)

    async def __call__(self, request):
        self.requests.append(request)
        return SimpleNamespace(dialogs=self.dialogs)

    async def send_read_acknowledge(self, chat_id, **kwargs):
        if self.fail_next:
            self.fail_next -= 1
            raise RuntimeError("boom")
        self.acks.append((chat_id, kwargs))


def message(chat_id, message_id, private=False):
    return SimpleNamespace(chat_id=chat_id, is_private=private, message=SimpleNamespace(id=message_id))


@pytest.fixture(autouse=True)
def fast_and_clean(monkeypatch):
    monkeypatch.setattr(on_auto_read, "FIRST_READ_DELAY_SECONDS", FIRST)
    monkeypatch.setattr(on_auto_read, "MIN_SECONDS_BETWEEN_READS", GAP)
    monkeypatch.setattr(on_auto_read, "MIN_SECONDS_BETWEEN_ANY_READS", 0.0)
    on_auto_read._reset_state()
    yield
    on_auto_read._reset_state()


@pytest.fixture
def chosen(monkeypatch):
    ids: set[int] = {-1002}
    monkeypatch.setattr(on_auto_read, "_is_chosen", lambda chat_id: chat_id in ids)
    return ids


@pytest.fixture
def stored(monkeypatch):
    calls: list[tuple[int, int]] = []
    monkeypatch.setattr(on_auto_read, "_persist_position", lambda chat_id, max_id: calls.append((chat_id, max_id)))
    return calls


@pytest.fixture(autouse=True)
def not_blocked(monkeypatch):
    blocked: set[int] = set()
    monkeypatch.setattr(ingest_filter, "_lookup", lambda chat_id: chat_id in blocked)
    return blocked


@pytest.fixture
def client():
    c = FakeClient()
    on_auto_read.register(c)
    return c


def run(coro):
    return asyncio.run(coro)


async def settle(seconds):
    await asyncio.sleep(seconds)


class TestRegistration:
    def test_only_incoming_messages_are_listened_to(self, client):
        """A message the owner sent is not unread for them."""
        assert isinstance(client.builder, events.NewMessage)
        assert client.builder.incoming is True


class TestWhichChats:
    def test_a_chosen_chat_is_read_up_to_the_new_message(self, client, chosen, stored):
        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)

        run(scenario())
        assert client.acks == [(-1002, {"max_id": 10})]

    def test_the_read_never_clears_mentions_or_reactions(self, client, chosen, stored):
        """A message that mentions the owner keeps its badge: Telethon's defaults are False, and we must not pass True."""

        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)

        run(scenario())
        assert set(client.acks[0][1]) == {"max_id"}

    def test_a_chat_that_was_not_chosen_is_left_alone(self, client, chosen, stored):
        async def scenario():
            await client.handler(message(-5, 10))
            await settle(FIRST + 0.05)

        run(scenario())
        assert client.acks == []

    def test_a_private_chat_is_never_read_whatever_the_stored_choice_says(self, client, chosen, stored):
        chosen.add(7)

        async def scenario():
            await client.handler(message(7, 10, private=True))
            await settle(FIRST + 0.05)

        run(scenario())
        assert client.acks == []

    @pytest.mark.parametrize("chat_id, message_id", [(None, 5), (-1002, None), (-1002, True), (-1002, "5"), (-1002, 1.5)])
    def test_unusable_events_are_dropped(self, client, chosen, stored, chat_id, message_id):
        async def scenario():
            await client.handler(SimpleNamespace(chat_id=chat_id, is_private=False, message=SimpleNamespace(id=message_id)))
            await settle(FIRST + 0.05)

        run(scenario())
        assert client.acks == []

    def test_a_chat_removed_while_the_read_waits_is_not_read(self, client, chosen, stored):
        """The owner unticked it in Settings during the delay: the check is made again right before acting."""

        async def scenario():
            await client.handler(message(-1002, 10))
            chosen.discard(-1002)
            await settle(FIRST + 0.05)

        run(scenario())
        assert client.acks == []


class TestPacing:
    def test_a_burst_becomes_one_read_up_to_the_newest_message(self, client, chosen, stored):
        async def scenario():
            for message_id in (10, 11, 12, 13):
                await client.handler(message(-1002, message_id))
            await settle(FIRST + 0.05)

        run(scenario())
        assert client.acks == [(-1002, {"max_id": 13})]

    def test_an_older_message_arriving_late_never_moves_the_target_back(self, client, chosen, stored):
        async def scenario():
            await client.handler(message(-1002, 20))
            await client.handler(message(-1002, 15))
            await settle(FIRST + 0.05)

        run(scenario())
        assert client.acks == [(-1002, {"max_id": 20})]

    def test_a_second_read_waits_for_the_minimum_gap(self, client, chosen, stored):

        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)
            await client.handler(message(-1002, 11))
            await settle(GAP / 2)
            assert len(client.acks) == 1  # too soon: still waiting
            await settle(GAP)

        run(scenario())
        assert client.acks == [(-1002, {"max_id": 10}), (-1002, {"max_id": 11})]

    def test_messages_arriving_during_the_wait_are_read_in_one_follow_up(self, client, chosen, stored):
        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)
            for message_id in (11, 12, 13):
                await client.handler(message(-1002, message_id))
            await settle(GAP + FIRST + 0.1)

        run(scenario())
        assert client.acks == [(-1002, {"max_id": 10}), (-1002, {"max_id": 13})]

    def test_chats_are_paced_independently(self, client, chosen, stored):
        chosen.add(-1003)

        async def scenario():
            await client.handler(message(-1002, 10))
            await client.handler(message(-1003, 99))
            await settle(FIRST + 0.05)

        run(scenario())
        assert sorted(client.acks, key=lambda a: a[0]) == [(-1003, {"max_id": 99}), (-1002, {"max_id": 10})]

    def test_nothing_new_since_the_last_read_sends_nothing(self, client, chosen, stored):
        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)
            await client.handler(message(-1002, 10))  # the same message again (an edit event, a redelivery)
            await settle(GAP + FIRST + 0.1)

        run(scenario())
        assert client.acks == [(-1002, {"max_id": 10})]


class TestUnreadBarAndFailures:
    def test_the_new_position_is_recorded_for_the_web_unread_bar(self, client, chosen, stored):
        """Telegram does not report a read to the session that did it, so on_read.py would never hear of this one."""

        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)

        run(scenario())
        assert stored == [(-1002, 10)]

    def test_a_blocked_chat_is_read_but_its_position_is_not_recorded(self, client, chosen, stored, not_blocked):
        """The main use: a blocked news channel the owner wants read and not stored."""
        not_blocked.add(-1002)

        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)

        run(scenario())
        assert client.acks == [(-1002, {"max_id": 10})]
        assert stored == []

    def test_a_failed_read_is_logged_without_names_and_retried_by_the_next_message(self, client, chosen, stored, caplog):
        client.fail_next = 1

        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)
            assert client.acks == []
            await client.handler(message(-1002, 11))
            await settle(FIRST + 0.05)

        with caplog.at_level(logging.ERROR, logger="handlers.on_auto_read"):
            run(scenario())
        assert client.acks == [(-1002, {"max_id": 11})]
        assert any("-1002" in r.getMessage() for r in caplog.records)

    def test_a_database_outage_at_the_gate_does_not_raise_into_the_event_loop(self, client, monkeypatch, caplog):
        def boom(chat_id):
            raise OperationalError("x", {}, Exception("down"))

        monkeypatch.setattr(on_auto_read, "_is_chosen", boom)
        with caplog.at_level(logging.ERROR, logger="handlers.on_auto_read"):
            run(client.handler(message(-1002, 10)))
        assert client.acks == []
        assert any("database unreachable" in r.getMessage() for r in caplog.records)

    def test_a_database_outage_while_waiting_ends_the_read_quietly(self, client, chosen, stored, monkeypatch, caplog):
        calls = {"n": 0}

        def flaky(chat_id):
            calls["n"] += 1
            if calls["n"] > 1:
                raise OperationalError("x", {}, Exception("down"))
            return True

        monkeypatch.setattr(on_auto_read, "_is_chosen", flaky)

        async def scenario():
            await client.handler(message(-1002, 10))
            await settle(FIRST + 0.05)

        with caplog.at_level(logging.ERROR, logger="handlers.on_auto_read"):
            run(scenario())
        assert client.acks == []
        assert on_auto_read._tasks == {}


# A real-looking channel id: -100 followed by the channel's own id, which is what telethon.utils.get_peer_id() turns a PeerChannel into.
CHANNEL = -1001000000002


def dialog(channel_id, top, read, unread):
    return SimpleNamespace(peer=types.PeerChannel(channel_id), top_message=top, read_inbox_max_id=read, unread_count=unread)


class TestSweep:
    """The periodic sweep: a chosen chat that is ALREADY unread is read without waiting for a new message (the reason it exists)."""

    @pytest.fixture
    def active(self, monkeypatch):
        ids = [CHANNEL]
        monkeypatch.setattr(on_auto_read, "_active_chat_ids", lambda: ids)
        monkeypatch.setattr(on_auto_read, "_is_chosen", lambda chat_id: chat_id in ids)
        return ids

    def test_an_already_unread_chat_is_read_with_no_new_message(self, client, active, stored):
        client.dialogs = [dialog(1000000002, top=50, read=40, unread=10)]

        async def scenario():
            n = await on_auto_read.sweep_once(client)
            await settle(FIRST + 0.05)
            return n

        assert run(scenario()) == 1
        assert client.acks == [(CHANNEL, {"max_id": 50})]
        assert len(client.requests) == 1  # one request for all chosen chats, not one per chat

    def test_a_chat_that_is_fully_read_is_left_alone(self, client, active, stored):
        client.dialogs = [dialog(1000000002, top=50, read=50, unread=0)]

        async def scenario():
            n = await on_auto_read.sweep_once(client)
            await settle(FIRST + 0.05)
            return n

        assert run(scenario()) == 0
        assert client.acks == []

    def test_a_chat_that_is_not_chosen_is_left_alone_even_if_telegram_returns_it(self, client, active, stored):
        client.dialogs = [dialog(1000000009, top=50, read=1, unread=49)]

        async def scenario():
            n = await on_auto_read.sweep_once(client)
            await settle(FIRST + 0.05)
            return n

        assert run(scenario()) == 0
        assert client.acks == []

    def test_nothing_is_asked_of_telegram_when_no_chat_is_active(self, client, monkeypatch):
        """No consent or no chosen chats: not even the passive request is made."""
        monkeypatch.setattr(on_auto_read, "_active_chat_ids", lambda: [])

        assert run(on_auto_read.sweep_once(client)) == 0
        assert client.requests == []

    def test_an_unresolvable_chat_is_skipped_and_the_others_still_swept(self, client, active, stored):
        active.append(-1001000000003)
        client.unresolvable.add(-1001000000003)
        client.dialogs = [dialog(1000000002, top=7, read=1, unread=6)]

        async def scenario():
            n = await on_auto_read.sweep_once(client)
            await settle(FIRST + 0.05)
            return n

        assert run(scenario()) == 1
        assert [a[0] for a in client.acks] == [CHANNEL]

    def test_the_sweep_respects_the_gap_after_a_read(self, client, active, stored):
        """A sweep that finds the chat unread again right after a read waits for the same minimum gap as a live message."""
        client.dialogs = [dialog(1000000002, top=50, read=40, unread=10)]

        async def scenario():
            await on_auto_read.sweep_once(client)
            await settle(FIRST + 0.05)
            client.dialogs = [dialog(1000000002, top=60, read=50, unread=10)]
            await on_auto_read.sweep_once(client)
            await settle(0.02)
            early = list(client.acks)
            await settle(GAP + FIRST)
            return early

        early = run(scenario())
        assert early == [(CHANNEL, {"max_id": 50})]
        assert client.acks == [(CHANNEL, {"max_id": 50}), (CHANNEL, {"max_id": 60})]

    def test_many_chats_found_at_once_are_not_read_in_one_burst(self, client, active, stored, monkeypatch):
        monkeypatch.setattr(on_auto_read, "MIN_SECONDS_BETWEEN_ANY_READS", 0.1)
        active.extend([-1001000000003, -1001000000004])
        client.dialogs = [dialog(1000000002, 5, 1, 4), dialog(1000000003, 5, 1, 4), dialog(1000000004, 5, 1, 4)]
        stamps: list[float] = []
        original = client.send_read_acknowledge

        async def timed(chat_id, **kw):
            stamps.append(asyncio.get_running_loop().time())
            await original(chat_id, **kw)

        client.send_read_acknowledge = timed

        async def scenario():
            await on_auto_read.sweep_once(client)
            await settle(FIRST + 0.5)

        run(scenario())
        assert len(stamps) == 3
        assert min(b - a for a, b in zip(stamps, stamps[1:])) >= 0.09

    def test_a_failing_sweep_is_logged_and_the_loop_survives(self, client, monkeypatch, caplog):
        calls = []

        async def broken(c):
            calls.append(1)
            raise RuntimeError("boom")

        monkeypatch.setattr(on_auto_read, "sweep_once", broken)
        monkeypatch.setattr(on_auto_read, "SWEEP_FIRST_DELAY_SECONDS", 0.0)
        monkeypatch.setattr(on_auto_read, "SWEEP_INTERVAL_SECONDS", 0.02)

        async def scenario():
            task = asyncio.create_task(on_auto_read.sweep_loop(client))
            await settle(0.12)
            task.cancel()

        with caplog.at_level(logging.ERROR):
            run(scenario())
        assert len(calls) >= 3
