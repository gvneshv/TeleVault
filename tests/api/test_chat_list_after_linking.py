"""
The chat list before the first message: stored when Telegram is linked, offered in Settings' pickers, and usable for "do not archive" / "ignore" rules.

Until now a chat showed up in those pickers only after the archiver had run and received a message from it, so nothing could be blocked from the very first message.
Three pieces are under test: the list is taken right after sign-in (api/routes/telegram.py), GET /api/chats/options?include_not_archived=true merges it in,
and PUT /api/ingest/blocklist/{id} / POST /api/ingest/ignore-rules accept a chat from the CALLER'S OWN list (and still refuse any other id).
"""

import asyncio
import time

import pytest

import api.routes.telegram as route
import dialog_catalog
from tests.api.test_ingest_blocklist import BLOCKLIST, block, listing, provision
from tests.api.test_telegram_qr import SESSION_STRING, FakeClient, poll, start, wait_for
from tests.helpers import auth, make_admin, make_user, seed_archive_by_name
from utils.worker_paths import dialogs_path

OPTIONS = "/api/chats/options"
RULES = "/api/ingest/ignore-rules"

# What Telegram's chat list holds: one chat the archive has, two it has never seen.
# seed_chat() defaults to a private chat; the options list reports the type the archive stores.
ARCHIVED_TYPE = "private"

CATALOG = [
    {"chat_id": 200, "name": "Telegram's name for 200", "chat_type": "group"},
    {"chat_id": -1001000000005, "name": "Zeta News", "chat_type": "channel"},
    {"chat_id": -1001000000006, "name": "alpha group", "chat_type": "supergroup"},
]


@pytest.fixture(autouse=True)
def no_leftover_lists():
    """Account ids repeat from test to test while the data directory is shared for the whole session, so a snapshot written by one test must not reach the next."""
    for user_id in range(1, 12):
        dialogs_path(user_id).unlink(missing_ok=True)
    yield
    for user_id in range(1, 12):
        dialogs_path(user_id).unlink(missing_ok=True)


@pytest.fixture
def world(client):
    admin = make_admin(client)
    alice, alice_id = make_user(client, admin, "alice")
    bob, bob_id = make_user(client, admin, "bob")
    archive = provision(client, alice)
    seed_archive_by_name(archive, chat_id=200, name="Archived name", messages=[(1, 1, "hi")])
    provision(client, bob)
    return {"alice": alice, "alice_id": alice_id, "bob": bob, "bob_id": bob_id}


def options(client, token, flag=True):
    resp = client.get(OPTIONS, params={"include_not_archived": "true"} if flag else None, headers=auth(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestOptions:
    def test_without_the_flag_only_archived_chats_are_listed(self, client, world):
        dialog_catalog.write_catalog(world["alice_id"], CATALOG)
        assert options(client, world["alice"], flag=False) == [{"chat_id": 200, "name": "Archived name", "chat_type": ARCHIVED_TYPE}]

    def test_with_the_flag_never_archived_chats_are_added_sorted_by_name(self, client, world):
        dialog_catalog.write_catalog(world["alice_id"], CATALOG)
        got = options(client, world["alice"])
        assert [o["name"] for o in got] == ["alpha group", "Archived name", "Zeta News"]

    def test_every_option_carries_its_chat_type(self, client, world):
        dialog_catalog.write_catalog(world["alice_id"], CATALOG)
        types = {o["chat_id"]: o["chat_type"] for o in options(client, world["alice"])}
        assert types == {200: "private", -1001000000005: "channel", -1001000000006: "supergroup"}

    def test_an_archived_chat_keeps_the_archive_s_name_and_appears_once(self, client, world):
        dialog_catalog.write_catalog(world["alice_id"], CATALOG)
        assert [o for o in options(client, world["alice"]) if o["chat_id"] == 200] == [{"chat_id": 200, "name": "Archived name", "chat_type": ARCHIVED_TYPE}]

    def test_with_no_published_list_the_answer_is_just_the_archive(self, client, world):
        assert options(client, world["alice"]) == [{"chat_id": 200, "name": "Archived name", "chat_type": ARCHIVED_TYPE}]

    def test_another_account_s_list_is_never_offered(self, client, world):
        dialog_catalog.write_catalog(world["bob_id"], CATALOG)
        assert options(client, world["alice"]) == [{"chat_id": 200, "name": "Archived name", "chat_type": ARCHIVED_TYPE}]


class TestRulesForChatsTheArchiveHasNotSeen:
    def test_a_chat_from_the_own_list_can_be_blocked_before_its_first_message(self, client, world):
        dialog_catalog.write_catalog(world["alice_id"], CATALOG)
        resp = block(client, world["alice"], -1001000000005)
        assert resp.status_code == 200, resp.text
        assert resp.json()["name"] == "Zeta News"  # the name comes from our own list, never from the client
        assert [i["chat_id"] for i in listing(client, world["alice"])["items"]] == [-1001000000005]

    def test_an_id_outside_the_own_list_is_still_refused(self, client, world):
        dialog_catalog.write_catalog(world["alice_id"], CATALOG)
        resp = block(client, world["alice"], 999)
        assert resp.status_code == 404 and resp.json()["detail"]["reason"] == "chat_not_found"

    def test_another_account_s_list_does_not_make_a_chat_known(self, client, world):
        dialog_catalog.write_catalog(world["bob_id"], CATALOG)
        resp = block(client, world["alice"], -1001000000005)
        assert resp.status_code == 404 and resp.json()["detail"]["reason"] == "chat_not_found"
        assert listing(client, world["alice"])["total"] == 0

    def test_a_chat_from_the_own_list_can_be_listed_in_an_ignore_rule(self, client, world):
        dialog_catalog.write_catalog(world["alice_id"], CATALOG)
        resp = client.post(RULES, headers=auth(world["alice"]), json={"pattern": "promo", "chat_ids": [-1001000000006]})
        assert resp.status_code == 201, resp.text
        assert [(c["chat_id"], c["name"]) for c in resp.json()["chats"]] == [(-1001000000006, "alpha group")]

    def test_an_ignore_rule_for_an_unknown_chat_is_refused_and_stores_nothing(self, client, world):
        dialog_catalog.write_catalog(world["alice_id"], CATALOG)
        resp = client.post(RULES, headers=auth(world["alice"]), json={"pattern": "promo", "chat_ids": [-1001000000006, 999]})
        assert resp.status_code == 404 and resp.json()["detail"]["reason"] == "chat_not_found"
        assert client.get(RULES, headers=auth(world["alice"])).json()["total"] == 0


class FakeDialog:
    def __init__(self, chat_id, name):
        self.id, self.name, self.entity = chat_id, name, None


class ChatListClient(FakeClient):
    """The QR test's fake client, plus Telegram's chat list."""

    dialogs: list = []
    delay = 0.0
    fail = False

    async def iter_dialogs(self):
        if self.fail:
            raise RuntimeError("boom")
        await asyncio.sleep(self.delay)
        for d in self.dialogs:
            yield d


@pytest.fixture
def linking(client, monkeypatch):
    ChatListClient.instances.clear()
    ChatListClient.dialogs = [FakeDialog(-1001000000005, "Zeta News"), FakeDialog(7, "Alice")]
    ChatListClient.delay, ChatListClient.fail = 0.0, False
    monkeypatch.setattr(route, "TelegramClient", ChatListClient)
    admin = make_admin(client)
    token, user_id = make_user(client, admin, "carol")
    assert client.post("/api/telegram/credentials", headers=auth(token), json={"api_id": "12345", "api_hash": "a" * 32}).status_code == 200
    yield token, user_id
    route._pending_links.clear()


class TestPublishedAtLinking:
    def test_the_chat_list_is_stored_as_soon_as_the_scan_succeeds(self, client, linking):
        token, user_id = linking
        assert dialog_catalog.read_catalog(user_id) is None
        start(client, token)
        ChatListClient.instances[-1].qr.outcome = "scan"
        assert wait_for(client, token, "linked")["state"] == "linked"
        catalog = dialog_catalog.read_catalog(user_id)
        assert catalog is not None
        assert sorted(c["chat_id"] for c in catalog["chats"]) == [-1001000000005, 7]

    def test_a_failing_chat_list_does_not_break_linking(self, client, linking):
        token, user_id = linking
        ChatListClient.fail = True
        start(client, token)
        ChatListClient.instances[-1].qr.outcome = "scan"
        assert wait_for(client, token, "linked")["state"] == "linked"
        assert client.get("/api/telegram/status", headers=auth(token)).json()["has_session"] is True
        assert dialog_catalog.read_catalog(user_id) is None
        assert ChatListClient.instances[-1].disconnected

    def test_a_slow_chat_list_is_abandoned_and_linking_still_finishes(self, client, linking, monkeypatch):
        token, user_id = linking
        monkeypatch.setattr(route, "CHAT_LIST_TIMEOUT_SECONDS", 0.05)
        ChatListClient.delay = 2.0
        start(client, token)
        ChatListClient.instances[-1].qr.outcome = "scan"
        began = time.monotonic()
        assert wait_for(client, token, "linked")["state"] == "linked"
        assert time.monotonic() - began < 1.5
        assert client.get("/api/telegram/status", headers=auth(token)).json()["has_session"] is True
        assert dialog_catalog.read_catalog(user_id) is None