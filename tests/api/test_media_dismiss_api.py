"""
POST /api/media/dismiss ("Dismiss" in Settings -> Files), GET /api/media/dismissed ("Show dismissed") and POST /api/media/give-up ("Skip for good").
Dismissing hides files that could not be saved from the problem note; "Try again" still queues them unless they were skipped for good.
Nothing is deleted.
"""

import sqlalchemy as sa

import db.queries as q
from tests.api.test_backfill_cooldown_api import on_archive, world  # noqa: F401  (shared fixture and helper)
from tests.helpers import T0, auth

DISMISS = "/api/media/dismiss"
RETRY = "/api/media/retry"
LIST = "/api/media/dismissed"
GIVE_UP = "/api/media/give-up"
USAGE = "/api/media/usage"
STATUSES = ["too_large", "disk_full", "failed", "unavailable", "pending", "skipped"]


def seed(name: str) -> None:
    """One video per status above, in that order (tg ids 1..6)."""

    def go(conn):
        q.upsert_chat(conn, chat_id=11, name="c", chat_type="private")
        q.upsert_sender(conn, 77, "ann", "Ann", "Lee")
        for i, _ in enumerate(STATUSES, start=1):
            # Message 1 has no sender (like a channel post); the others are from Ann.
            q.insert_message(conn, tg_message_id=i, chat_id=11, sender_id=None if i == 1 else 77, text=None, date=T0, media_kind="video", media_size=100 * i)
        for i, status in enumerate(STATUSES, start=1):
            conn.execute(
                sa.text("UPDATE message_media SET status = :s WHERE message_id = (SELECT id FROM messages WHERE tg_message_id = :t)"),
                {"s": status, "t": i},
            )
        conn.commit()

    on_archive(name, go)


def statuses(name: str) -> list[str]:
    out: list[str] = []
    on_archive(name, lambda c: out.extend(r[0] for r in c.execute(sa.text("SELECT mm.status FROM message_media mm JOIN messages m ON m.id = mm.message_id ORDER BY m.tg_message_id"))))
    return out


def test_refused_and_failed_files_are_dismissed_and_nothing_else(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    resp = client.post(DISMISS, headers=auth(world["alice"]["token"]))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"dismissed": 3}
    assert statuses(world["alice"]["archive"]) == STATUSES  # the status stays: the chat view still says why there is no file
    assert client.post(DISMISS, headers=auth(world["alice"]["token"])).json() == {"dismissed": 0}  # nothing is dismissed twice


def test_dismissed_files_leave_the_counts_and_are_counted_on_their_own(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    before = client.get(USAGE, headers=auth(world["alice"]["token"])).json()
    assert (before["counts"]["too_large"], before["counts"]["disk_full"], before["counts"]["failed"], before["dismissed"]) == (1, 1, 1, 0)
    client.post(DISMISS, headers=auth(world["alice"]["token"]))
    after = client.get(USAGE, headers=auth(world["alice"]["token"])).json()
    assert (after["counts"]["too_large"], after["counts"]["disk_full"], after["counts"]["failed"], after["dismissed"]) == (0, 0, 0, 3)
    assert after["counts"]["unavailable"] == 1 and after["counts"]["pending"] == 1  # untouched kinds still report


def test_try_again_queues_dismissed_files_again_and_clears_the_mark(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    client.post(DISMISS, headers=auth(world["alice"]["token"]))
    assert client.post(RETRY, json={}, headers=auth(world["alice"]["token"])).json() == {"requeued": 3}
    assert statuses(world["alice"]["archive"]) == ["pending", "pending", "pending", "unavailable", "pending", "skipped"]
    usage = client.get(USAGE, headers=auth(world["alice"]["token"])).json()
    assert usage["dismissed"] == 0  # they are in the queue now; a failure after this is reported afresh


def test_try_again_never_queues_a_file_skipped_for_good(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    client.post(DISMISS, headers=auth(world["alice"]["token"]))
    ids = [i["message_id"] for i in client.get(LIST, headers=auth(world["alice"]["token"])).json()["items"] if i["status"] == "too_large"]
    assert client.post(GIVE_UP, json={"message_ids": ids}, headers=auth(world["alice"]["token"])).json() == {"dismissed": 1}
    assert client.post(RETRY, json={}, headers=auth(world["alice"]["token"])).json() == {"requeued": 2}
    assert statuses(world["alice"]["archive"]) == ["too_large", "pending", "pending", "unavailable", "pending", "skipped"]


def test_the_list_shows_chat_type_size_and_puts_skipped_files_last(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    assert client.get(LIST, headers=auth(world["alice"]["token"])).json() == {"items": [], "total": 0}  # nothing is dismissed yet
    client.post(DISMISS, headers=auth(world["alice"]["token"]))
    items = client.get(LIST, headers=auth(world["alice"]["token"])).json()
    assert items["total"] == 3
    assert [(i["chat_name"], i["kind"], i["status"], i["size_bytes"], i["given_up"]) for i in items["items"]] == [
        ("c", "video", "failed", 300, False),
        ("c", "video", "disk_full", 200, False),
        ("c", "video", "too_large", 100, False),
    ]
    first = items["items"][2]["message_id"]
    client.post(GIVE_UP, json={"message_ids": [first]}, headers=auth(world["alice"]["token"]))
    after = client.get(LIST, headers=auth(world["alice"]["token"])).json()["items"]
    assert [i["given_up"] for i in after] == [False, False, True] and after[-1]["message_id"] == first
    usage = client.get(USAGE, headers=auth(world["alice"]["token"])).json()
    assert (usage["dismissed"], usage["given_up"]) == (2, 1)


def test_the_list_says_who_sent_each_file_and_when_and_how_to_open_the_message(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    client.post(DISMISS, headers=auth(world["alice"]["token"]))
    items = client.get(LIST, headers=auth(world["alice"]["token"])).json()["items"]
    by_status = {i["status"]: i for i in items}
    assert by_status["too_large"]["sender"] is None  # message 1 has no sender
    ann = by_status["failed"]["sender"]
    assert (ann["sender_id"], ann["resolved_name"]) == (77, "Ann Lee")
    assert by_status["failed"]["chat_type"] == "private" and by_status["failed"]["chat_id"] == 11
    assert by_status["failed"]["date"].startswith("20")  # an ISO date the page formats itself
    # message_id is messages.id - the id the chat route "#/chats/<chat>/m/<id>" opens around.
    on_archive(
        world["alice"]["archive"],
        lambda c: assert_ids(c, {i["message_id"]: i for i in items}),
    )


def assert_ids(conn, items) -> None:
    rows = conn.execute(sa.text("SELECT id, chat_id FROM messages")).all()
    assert {i["message_id"] for i in items.values()} <= {r[0] for r in rows}


def test_skipping_for_good_only_touches_dismissed_refused_files(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    everyone = []
    on_archive(world["alice"]["archive"], lambda c: everyone.extend(r[0] for r in c.execute(sa.text("SELECT id FROM messages ORDER BY tg_message_id"))))
    # Nothing is dismissed yet, so nothing can be skipped, whatever ids a stale page sends.
    assert client.post(GIVE_UP, json={"message_ids": everyone}, headers=auth(world["alice"]["token"])).json() == {"dismissed": 0}
    client.post(DISMISS, headers=auth(world["alice"]["token"]))
    # The unavailable, pending and skipped files were never dismissed: only the three refused ones count.
    assert client.post(GIVE_UP, json={"message_ids": everyone}, headers=auth(world["alice"]["token"])).json() == {"dismissed": 3}
    assert client.post(GIVE_UP, json={"message_ids": everyone}, headers=auth(world["alice"]["token"])).json() == {"dismissed": 0}


def test_give_up_input_is_bounded_and_validated(client, world):  # noqa: F811
    for bad in ({}, {"message_ids": ["x"]}, {"message_ids": list(range(501))}):
        assert client.post(GIVE_UP, json=bad, headers=auth(world["alice"]["token"])).status_code == 422
    assert client.post(GIVE_UP, json={"message_ids": []}, headers=auth(world["alice"]["token"])).json() == {"dismissed": 0}


def test_one_account_cannot_dismiss_or_see_anothers_files(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    assert client.post(DISMISS, headers=auth(world["bob"]["token"])).json() == {"dismissed": 0}
    assert client.get(USAGE, headers=auth(world["alice"]["token"])).json()["dismissed"] == 0
    client.post(DISMISS, headers=auth(world["alice"]["token"]))
    assert client.get(LIST, headers=auth(world["bob"]["token"])).json() == {"items": [], "total": 0}


def test_signed_out_callers_are_refused(client):
    assert client.post(DISMISS).status_code == 401
    assert client.get(LIST).status_code == 401
    assert client.post(GIVE_UP, json={"message_ids": []}).status_code == 401


def test_an_archive_that_was_not_migrated_gets_an_explained_409_and_the_rest_still_works(client, world, monkeypatch):  # noqa: F811
    """Neither new column exists: dismissing and skipping say so; usage, the list and "Try again" carry on."""
    on_archive(world["alice"]["archive"], lambda c: c.execute(sa.text("ALTER TABLE message_media DROP COLUMN dismissed_at, DROP COLUMN given_up_at")))
    monkeypatch.setattr(q, "_archives_with_media_dismissed", set())
    monkeypatch.setattr(q, "_archives_with_media_given_up", set())
    try:
        head = auth(world["alice"]["token"])
        for resp in (client.post(DISMISS, headers=head), client.post(GIVE_UP, json={"message_ids": [1]}, headers=head)):
            assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "archive_outdated"
        usage = client.get(USAGE, headers=head)
        assert usage.status_code == 200 and (usage.json()["dismissed"], usage.json()["given_up"]) == (0, 0)
        assert client.get(LIST, headers=head).json() == {"items": [], "total": 0}
        assert client.post(RETRY, json={}, headers=head).status_code == 200
    finally:
        on_archive(world["alice"]["archive"], lambda c: c.execute(sa.text("ALTER TABLE message_media ADD COLUMN dismissed_at TIMESTAMPTZ, ADD COLUMN given_up_at TIMESTAMPTZ")))


def test_only_dismissed_column_present_works_too(client, world, monkeypatch):  # noqa: F811
    """Migrated to g4b8d2f6a915 but not h5c9e3a7b026 (the state of the owner's archives right now)."""
    seed(world["alice"]["archive"])
    on_archive(world["alice"]["archive"], lambda c: c.execute(sa.text("ALTER TABLE message_media DROP COLUMN given_up_at")))
    monkeypatch.setattr(q, "_archives_with_media_given_up", set())
    try:
        head = auth(world["alice"]["token"])
        assert client.post(DISMISS, headers=head).json() == {"dismissed": 3}
        assert len(client.get(LIST, headers=head).json()["items"]) == 3
        assert client.post(GIVE_UP, json={"message_ids": [1]}, headers=head).status_code == 409
        assert client.get(USAGE, headers=head).json()["dismissed"] == 3
        assert client.post(RETRY, json={}, headers=head).json() == {"requeued": 3}
    finally:
        on_archive(world["alice"]["archive"], lambda c: c.execute(sa.text("ALTER TABLE message_media ADD COLUMN given_up_at TIMESTAMPTZ")))