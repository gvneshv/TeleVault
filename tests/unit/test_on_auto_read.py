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
from telethon import events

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

    def on(self, builder):
        def decorator(fn):
            self.builder, self.handler = builder, fn
            return fn

        return decorator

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
