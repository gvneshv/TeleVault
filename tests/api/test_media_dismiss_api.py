"""
POST /api/media/dismiss ("Dismiss" in Settings -> Files): files that could not be saved stop being reported and stop being retried, and nothing is deleted.
"""

import sqlalchemy as sa

import db.queries as q
from tests.api.test_backfill_cooldown_api import on_archive, world  # noqa: F401  (shared fixture and helper)
from tests.helpers import T0, auth

DISMISS = "/api/media/dismiss"
RETRY = "/api/media/retry"
USAGE = "/api/media/usage"
STATUSES = ["too_large", "disk_full", "failed", "unavailable", "pending", "skipped"]


def seed(name: str) -> None:
    """One video per status above, in that order (tg ids 1..6)."""

    def go(conn):
        q.upsert_chat(conn, chat_id=11, name="c", chat_type="private")
        for i, _ in enumerate(STATUSES, start=1):
            q.insert_message(conn, tg_message_id=i, chat_id=11, sender_id=None, text=None, date=T0, media_kind="video", media_size=100 * i)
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


def test_try_again_leaves_dismissed_files_alone(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    on_archive(world["alice"]["archive"], lambda c: c.execute(sa.text("UPDATE message_media SET dismissed_at = now() WHERE status = 'too_large'")))
    resp = client.post(RETRY, json={}, headers=auth(world["alice"]["token"]))
    assert resp.json() == {"requeued": 2}
    assert statuses(world["alice"]["archive"]) == ["too_large", "pending", "pending", "unavailable", "pending", "skipped"]


def test_one_account_cannot_dismiss_anothers_files(client, world):  # noqa: F811
    seed(world["alice"]["archive"])
    assert client.post(DISMISS, headers=auth(world["bob"]["token"])).json() == {"dismissed": 0}
    assert client.get(USAGE, headers=auth(world["alice"]["token"])).json()["dismissed"] == 0


def test_signed_out_callers_are_refused(client):
    assert client.post(DISMISS).status_code == 401


def test_an_archive_that_was_not_migrated_gets_an_explained_409_and_usage_still_works(client, world, monkeypatch):  # noqa: F811
    on_archive(world["alice"]["archive"], lambda c: c.execute(sa.text("ALTER TABLE message_media DROP COLUMN dismissed_at")))
    monkeypatch.setattr(q, "_archives_with_media_dismissed", set())
    try:
        resp = client.post(DISMISS, headers=auth(world["alice"]["token"]))
        assert resp.status_code == 409 and resp.json()["detail"]["reason"] == "archive_outdated"
        usage = client.get(USAGE, headers=auth(world["alice"]["token"]))
        assert usage.status_code == 200 and usage.json()["dismissed"] == 0
        assert client.post(RETRY, json={}, headers=auth(world["alice"]["token"])).status_code == 200
    finally:
        on_archive(world["alice"]["archive"], lambda c: c.execute(sa.text("ALTER TABLE message_media ADD COLUMN dismissed_at TIMESTAMPTZ")))