"""PUT /api/chats/{chat_id}/pin: pinned chats come first in the chat list and their deletions first in the Deleted list.

The pin is TeleVault's own (nothing about Telegram changes), lives in the caller's own archive, has an upper bound,
and an archive that has not been migrated keeps working with its old order."""

from datetime import datetime, timedelta, timezone

import pytest

from tests.api.test_alerts_api import _flag_deleted_at
from tests.api.test_chat_view_api import CHATS, archive_scalar, world  # noqa: F401  (the fixture)
from tests.helpers import auth

T = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


def pin(client, token, chat_id=200, pinned=True):
    return client.put(f"{CHATS}/{chat_id}/pin", headers=auth(token), json={"pinned": pinned})


def listed(client, token, **params):
    return [c["chat_id"] for c in client.get(CHATS, headers=auth(token), params=params).json()["items"]]


def deleted_chats(client, token):
    return [m["chat"]["chat_id"] for m in client.get("/api/deleted", headers=auth(token)).json()["items"]]


@pytest.fixture
def ready(client, world):  # noqa: F811
    """Alice's chat 200 is older than 201: the list is [201, 200] until something is pinned."""
    a = world["archives"]["alice"]
    archive_scalar(a, "UPDATE chats SET last_message_at = :t WHERE chat_id = 200", t=T)
    archive_scalar(a, "UPDATE chats SET last_message_at = :t WHERE chat_id = 201", t=T + timedelta(days=1))
    return world


class TestChatList:
    def test_nothing_is_pinned_by_default(self, client, ready):
        assert listed(client, ready["alice"]) == [201, 200]
        assert [c["pinned"] for c in client.get(CHATS, headers=auth(ready["alice"])).json()["items"]] == [False, False]

    def test_a_pinned_chat_comes_first_although_older(self, client, ready):
        resp = pin(client, ready["alice"], 200)
        assert resp.status_code == 200 and resp.json()["chat_id"] == 200 and resp.json()["pinned"] is True
        assert listed(client, ready["alice"]) == [200, 201]
        assert client.get(f"{CHATS}/200", headers=auth(ready["alice"])).json()["pinned"] is True
        assert client.get(f"{CHATS}/201", headers=auth(ready["alice"])).json()["pinned"] is False

    def test_pinned_chats_stay_first_in_the_ascending_order_too(self, client, ready):
        pin(client, ready["alice"], 201)
        assert listed(client, ready["alice"], order="asc") == [201, 200]

    def test_unpinning_restores_the_order(self, client, ready):
        pin(client, ready["alice"], 200)
        resp = pin(client, ready["alice"], 200, pinned=False)
        assert resp.status_code == 200 and resp.json()["pinned"] is False
        assert listed(client, ready["alice"]) == [201, 200]

    def test_pinning_twice_and_unpinning_an_unpinned_chat_are_harmless(self, client, ready):
        assert pin(client, ready["alice"], 200).status_code == 200
        first = archive_scalar(ready["archives"]["alice"], "SELECT pinned_at FROM chats WHERE chat_id = 200")
        assert pin(client, ready["alice"], 200).status_code == 200
        assert archive_scalar(ready["archives"]["alice"], "SELECT pinned_at FROM chats WHERE chat_id = 200") == first
        assert pin(client, ready["alice"], 201, pinned=False).status_code == 200

    def test_the_pin_is_stored_only_in_the_archive_and_nothing_else_changes(self, client, ready):
        before = archive_scalar(ready["archives"]["alice"], "SELECT message_count FROM chats WHERE chat_id = 200")
        pin(client, ready["alice"], 200)
        assert archive_scalar(ready["archives"]["alice"], "SELECT message_count FROM chats WHERE chat_id = 200") == before


class TestDeletedList:
    def _delete_one_in_each(self, ready):
        a = ready["archives"]["alice"]
        # The Deleted list is ordered by the MESSAGE's date (not by when it was deleted): make chat 201's message the newer one.
        archive_scalar(a, "UPDATE messages SET date = :t WHERE chat_id = 200 AND tg_message_id = 1", t=T)
        archive_scalar(a, "UPDATE messages SET date = :t WHERE chat_id = 201 AND tg_message_id = 1", t=T + timedelta(days=1))
        _flag_deleted_at(a, 1, T + timedelta(hours=1), chat_id=200)
        _flag_deleted_at(a, 1, T + timedelta(hours=2), chat_id=201)

    def test_newest_message_first_until_something_is_pinned(self, client, ready):
        self._delete_one_in_each(ready)
        assert deleted_chats(client, ready["alice"]) == [201, 200]

    def test_deletions_of_a_pinned_chat_come_first(self, client, ready):
        self._delete_one_in_each(ready)
        pin(client, ready["alice"], 200)
        assert deleted_chats(client, ready["alice"]) == [200, 201]

    def test_a_pinned_chat_without_deletions_adds_nothing_to_the_list(self, client, ready):
        _flag_deleted_at(ready["archives"]["alice"], 1, T + timedelta(hours=1), chat_id=201)
        pin(client, ready["alice"], 200)
        assert deleted_chats(client, ready["alice"]) == [201]

    def test_the_plain_message_list_is_still_by_date_only(self, client, ready):
        pin(client, ready["alice"], 200)
        items = client.get("/api/messages", headers=auth(ready["alice"]), params={"per_page": 50}).json()["items"]
        dates = [m["date"] for m in items]
        assert dates == sorted(dates, reverse=True)


class TestLimitsAndErrors:
    def test_the_number_of_pins_is_bounded(self, client, ready, monkeypatch):
        import api.routes.chats as routes

        monkeypatch.setattr(routes, "MAX_PINNED_CHATS", 1)
        assert pin(client, ready["alice"], 200).status_code == 200
        resp = pin(client, ready["alice"], 201)
        assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "too_many_pins"
        assert listed(client, ready["alice"]) == [200, 201], "nothing was written by the refused request"
        assert pin(client, ready["alice"], 200).status_code == 200, "a chat that is already pinned is never refused"
        pin(client, ready["alice"], 200, pinned=False)
        assert pin(client, ready["alice"], 201).status_code == 200

    def test_the_real_limit_is_ten(self):
        from utils.validation import MAX_PINNED_CHATS

        assert MAX_PINNED_CHATS == 10

    def test_an_unknown_chat_is_not_found(self, client, ready):
        resp = pin(client, ready["alice"], 424242)
        assert resp.status_code == 404 and resp.json()["detail"]["reason"] == "chat_not_found"

    def test_another_accounts_chat_cannot_be_pinned(self, client, ready):
        assert pin(client, ready["alice"], 300).status_code == 404
        assert archive_scalar(ready["archives"]["bob"], "SELECT pinned_at FROM chats WHERE chat_id = 300") is None

    @pytest.mark.parametrize("body", [{}, {"pinned": "maybe"}, {"pinned": None}, [1]])
    def test_a_bad_body_is_refused(self, client, ready, body):
        assert client.put(f"{CHATS}/200/pin", headers=auth(ready["alice"]), json=body).status_code == 422

    def test_a_chat_id_out_of_range_is_refused(self, client, ready):
        assert pin(client, ready["alice"], 10**30).status_code == 422

    def test_it_needs_a_login(self, client, ready):
        assert client.put(f"{CHATS}/200/pin", json={"pinned": True}).status_code == 401

    def test_an_archive_that_has_not_been_migrated_says_so(self, client, ready, monkeypatch):
        import api.routes.chats as routes

        monkeypatch.setattr(routes, "chats_have_pinning", lambda conn: False)
        resp = pin(client, ready["alice"], 200)
        assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "archive_outdated"
