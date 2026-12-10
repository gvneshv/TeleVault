"""
GET/PUT /api/auto-read (api/routes/auto_read.py): the chats TeleVault marks as read automatically, and the owner's recorded acceptance.

The chat list comes from the file the account's archiver publishes (dialog_catalog.py), written directly here: no Telegram is involved.
What matters: private chats never, a chat can only be ADDED from the owner's own list, no chat without an acceptance, the acceptance time is set once by the server,
and one account never sees or changes another's choice.
"""

import pytest
import sqlalchemy as sa
from sqlalchemy.pool import NullPool

import db
import dialog_catalog
from tests.helpers import auth, make_admin, make_user
from utils.validation import AUTO_READ_MAX_CHATS
from utils.worker_paths import dialogs_path

URL = "/api/auto-read"

CATALOG = [
    {"chat_id": 7, "name": "Alice Smith", "chat_type": "private"},
    {"chat_id": -5, "name": "Family", "chat_type": "group"},
    {"chat_id": -1001, "name": "dev chat", "chat_type": "supergroup"},
    {"chat_id": -1002, "name": "News", "chat_type": "channel"},
    {"chat_id": -1003, "name": None, "chat_type": "channel"},
]


def provision(client, token) -> str:
    resp = client.post("/api/archive/provision", headers=auth(token))
    assert resp.status_code in (200, 201), resp.text
    return resp.json()["archive_db_ref"]


def archive_rows(name: str, sql: str):
    eng = sa.create_engine(db.server_database_url(name), poolclass=NullPool)
    try:
        with eng.begin() as conn:
            return conn.execute(sa.text(sql)).all()
    finally:
        eng.dispose()


@pytest.fixture
def world(client):
    admin = make_admin(client)
    users = {}
    for name in ("alice", "bob"):
        token, user_id = make_user(client, admin, name)
        users[name] = {"token": token, "id": user_id, "archive": provision(client, token)}
    yield users
    for who in users.values():
        dialogs_path(who["id"]).unlink(missing_ok=True)


def publish(user, chats=CATALOG):
    dialog_catalog.write_catalog(user["id"], chats)


def get(client, user):
    resp = client.get(URL, headers=auth(user["token"]))
    assert resp.status_code == 200, resp.text
    return resp.json()


def put(client, user, chat_ids, accept=False):
    return client.put(URL, json={"chat_ids": chat_ids, "accept_terms": accept}, headers=auth(user["token"]))


def ids(state, selected=None):
    return [c["chat_id"] for c in state["chats"] if selected is None or c["selected"] is selected]


class TestListing:
    def test_private_chats_are_never_offered(self, client, world):
        publish(world["alice"])
        state = get(client, world["alice"])
        assert 7 not in ids(state)
        assert sorted(ids(state)) == [-1003, -1002, -1001, -5]

    def test_sorted_by_name_ignoring_case_with_unnamed_last(self, client, world):
        publish(world["alice"])
        assert ids(get(client, world["alice"])) == [-1001, -5, -1002, -1003]  # dev chat, Family, News, (no name)

    def test_before_the_archiver_has_published_a_list_nothing_is_offered(self, client, world):
        state = get(client, world["alice"])
        assert state["catalog_available"] is False
        assert state["chats"] == []
        assert state["terms_accepted_at"] is None
        assert state["max_count"] == AUTO_READ_MAX_CHATS

    def test_nothing_is_selected_at_first(self, client, world):
        publish(world["alice"])
        assert ids(get(client, world["alice"]), selected=True) == []


class TestSaving:
    def test_the_first_save_needs_the_acceptance(self, client, world):
        publish(world["alice"])
        resp = put(client, world["alice"], [-1002])
        assert resp.status_code == 409
        assert resp.json()["detail"]["reason"] == "terms_required"
        assert get(client, world["alice"])["terms_accepted_at"] is None
        assert ids(get(client, world["alice"]), selected=True) == []

    def test_accepting_and_choosing_in_one_request_records_both(self, client, world):
        publish(world["alice"])
        resp = put(client, world["alice"], [-1002, -5], accept=True)
        assert resp.status_code == 200, resp.text
        state = resp.json()
        assert state["terms_accepted_at"] is not None
        assert sorted(ids(state, selected=True)) == [-1002, -5]
        assert state == get(client, world["alice"])  # the answer is exactly what the next GET shows

    def test_the_acceptance_time_is_set_once_and_never_moved(self, client, world):
        publish(world["alice"])
        first = put(client, world["alice"], [-1002], accept=True).json()["terms_accepted_at"]
        again = put(client, world["alice"], [-1002, -5], accept=True).json()["terms_accepted_at"]
        later = put(client, world["alice"], [-5]).json()["terms_accepted_at"]
        assert first == again == later

    def test_once_accepted_later_saves_need_no_flag(self, client, world):
        publish(world["alice"])
        put(client, world["alice"], [-1002], accept=True)
        resp = put(client, world["alice"], [-1002, -1001])
        assert resp.status_code == 200
        assert sorted(ids(resp.json(), selected=True)) == [-1002, -1001]

    def test_an_empty_list_turns_it_off_and_keeps_the_acceptance(self, client, world):
        publish(world["alice"])
        accepted = put(client, world["alice"], [-1002], accept=True).json()["terms_accepted_at"]
        state = put(client, world["alice"], []).json()
        assert ids(state, selected=True) == []
        assert state["terms_accepted_at"] == accepted

    def test_accepting_without_choosing_anything_is_allowed(self, client, world):
        resp = put(client, world["alice"], [], accept=True)
        assert resp.status_code == 200
        assert resp.json()["terms_accepted_at"] is not None

    def test_a_private_chat_is_refused_even_when_asked_for_by_hand(self, client, world):
        publish(world["alice"])
        resp = put(client, world["alice"], [7], accept=True)
        assert resp.status_code == 409
        assert resp.json()["detail"]["reason"] == "chat_not_allowed"
        assert archive_rows(world["alice"]["archive"], "SELECT 1 FROM auto_read_chats") == []

    def test_a_chat_that_is_not_in_the_owners_list_is_refused(self, client, world):
        publish(world["alice"])
        resp = put(client, world["alice"], [-999999], accept=True)
        assert resp.status_code == 409
        assert resp.json()["detail"]["reason"] == "chat_not_allowed"

    def test_a_refused_request_changes_nothing_at_all(self, client, world):
        """A bad id in the list must not leave the acceptance recorded or half the chats saved."""
        publish(world["alice"])
        put(client, world["alice"], [-1002], accept=True)
        resp = put(client, world["alice"], [-5, 7])
        assert resp.status_code == 409
        assert ids(get(client, world["alice"]), selected=True) == [-1002]

    def test_a_new_chat_cannot_be_added_before_the_list_is_published(self, client, world):
        resp = put(client, world["alice"], [-1002], accept=True)
        assert resp.status_code == 409
        assert resp.json()["detail"]["reason"] == "chat_list_unavailable"
        assert get(client, world["alice"])["terms_accepted_at"] is None

    def test_a_chosen_chat_that_left_the_list_stays_and_can_be_removed(self, client, world):
        publish(world["alice"])
        put(client, world["alice"], [-1002], accept=True)
        publish(world["alice"], [c for c in CATALOG if c["chat_id"] != -1002])  # the owner left the channel
        state = get(client, world["alice"])
        assert -1002 in ids(state, selected=True)
        assert [c["name"] for c in state["chats"] if c["chat_id"] == -1002] == ["News"]  # the name saved with it
        assert put(client, world["alice"], [-1002]).status_code == 200  # still allowed to stay
        assert ids(put(client, world["alice"], []).json(), selected=True) == []

    def test_the_name_is_refreshed_from_the_list_when_saved_again(self, client, world):
        publish(world["alice"])
        put(client, world["alice"], [-1002], accept=True)
        publish(world["alice"], [{**c, "name": "News 2"} if c["chat_id"] == -1002 else c for c in CATALOG])
        state = put(client, world["alice"], [-1002]).json()
        assert [c["name"] for c in state["chats"] if c["chat_id"] == -1002] == ["News 2"]

    def test_duplicates_in_the_list_collapse(self, client, world):
        publish(world["alice"])
        state = put(client, world["alice"], [-1002, -1002], accept=True).json()
        assert ids(state, selected=True) == [-1002]


class TestLimitsAndShape:
    def test_more_chats_than_the_limit_is_a_422(self, client, world):
        resp = put(client, world["alice"], list(range(-1, -(AUTO_READ_MAX_CHATS + 2), -1)), accept=True)
        assert resp.status_code == 422

    @pytest.mark.parametrize("bad", [2**70, -(2**70)])
    def test_an_absurd_id_is_a_422_not_a_database_error(self, client, world, bad):
        assert put(client, world["alice"], [bad], accept=True).status_code == 422

    def test_a_non_numeric_id_is_a_422(self, client, world):
        resp = client.put(URL, json={"chat_ids": ["x"]}, headers=auth(world["alice"]["token"]))
        assert resp.status_code == 422

    def test_a_missing_list_is_a_422(self, client, world):
        assert client.put(URL, json={}, headers=auth(world["alice"]["token"])).status_code == 422


class TestIsolationAndAuth:
    def test_one_account_never_sees_or_changes_anothers_choice(self, client, world):
        publish(world["alice"])
        publish(world["bob"])
        put(client, world["alice"], [-1002], accept=True)
        bob = get(client, world["bob"])
        assert ids(bob, selected=True) == []
        assert bob["terms_accepted_at"] is None
        assert archive_rows(world["bob"]["archive"], "SELECT 1 FROM auto_read_chats") == []

    def test_a_login_is_required(self, client):
        assert client.get(URL).status_code in (401, 403)
        assert client.put(URL, json={"chat_ids": []}).status_code in (401, 403)

    def test_an_archive_without_the_tables_answers_409_archive_outdated(self, client, world):
        archive = world["alice"]["archive"]
        eng = sa.create_engine(db.server_database_url(archive), poolclass=NullPool)
        with eng.begin() as conn:
            conn.execute(sa.text("DROP TABLE auto_read_chats"))
            conn.execute(sa.text("DROP TABLE auto_read_settings"))
        eng.dispose()
        resp = client.get(URL, headers=auth(world["alice"]["token"]))
        assert resp.status_code == 409
        assert resp.json()["detail"]["reason"] == "archive_outdated"
        assert put(client, world["alice"], []).status_code == 409
