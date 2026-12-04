"""
The Text switch in GET/PUT /api/media/policy, the version fields of GET /api/messages/{id}, and GET /api/media/history/{id}/file.

The history route serves a file nobody can reach through a message any more, so as for the current file the tests are about what must NOT happen:
another account's file, a file that is not stored, a nonsense id, a hostile file being shown inline.
"""

import sqlalchemy as sa

import db
import db.queries as q
from tests.api.test_chat_view_api import archive_scalar, message_id, world  # noqa: F401  (shared fixture and helpers)
from tests.api.test_media_removal_api import clean_folders  # noqa: F401
from tests.helpers import T0, auth
from utils.worker_paths import media_dir, media_relative_path

POLICY = "/api/media/policy"
HISTORY = "/api/media/history"
MESSAGES = "/api/messages"
ALL_ON = {"photo": True, "video": True, "voice": True, "audio": True, "document": True, "text": True}
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 20


def on_archive(name, work):
    eng = sa.create_engine(db.server_database_url(name), poolclass=sa.pool.NullPool)
    try:
        with eng.connect() as conn:
            result = work(conn)
            conn.commit()
            return result
    finally:
        eng.dispose()


def replace_photo_by_video(world, who, user_id, content: bytes = JPEG):
    """Give alice's message m1 a STORED photo, then edit the message so the photo is replaced.
    Returns (message id, history id)."""
    name = world["archives"][who]

    def go(conn):
        conn.execute(sa.text("DELETE FROM message_media"))
        mid = conn.execute(sa.text("SELECT id FROM messages WHERE chat_id = 200 AND tg_message_id = 1")).scalar_one()
        media_id = conn.execute(
            sa.text("INSERT INTO message_media (message_id, kind, status, file_path, size_bytes, tg_media_id) VALUES (:m, 'photo', 'stored', :p, 5, 1) RETURNING id"),
            {"m": mid, "p": "x"},
        ).scalar_one()
        conn.execute(sa.text("UPDATE message_media SET file_path = :p WHERE id = :i"), {"p": media_relative_path(user_id, media_id), "i": media_id})
        conn.commit()
        q.record_edit(conn, 1, 200, "m1", T0, track_media=True, media_kind="video", media_size=9, media_tg_id=2)
        return mid, media_id

    mid, media_id = on_archive(name, go)
    file = media_dir(user_id) / str(media_id)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    return mid, media_id


class TestPolicyText:
    def test_text_is_on_until_switched_off(self, client, world):  # noqa: F811
        assert client.get(POLICY, headers=auth(world["alice"])).json()["text"] is True

    def test_text_off_is_saved_and_read_back_without_touching_the_file_switches(self, client, world):  # noqa: F811
        resp = client.put(POLICY, json={**ALL_ON, "text": False}, headers=auth(world["alice"]))
        assert resp.status_code == 200, resp.text
        assert resp.json()["text"] is False and resp.json()["photo"] is True
        assert client.get(POLICY, headers=auth(world["alice"])).json()["text"] is False

    def test_it_is_per_account(self, client, world):  # noqa: F811
        client.put(POLICY, json={**ALL_ON, "text": False}, headers=auth(world["alice"]))
        assert client.get(POLICY, headers=auth(world["bob"])).json()["text"] is True

    def test_a_missing_text_field_means_on(self, client, world):  # noqa: F811
        """An older page that does not know the switch must not turn it off."""
        body = {k: v for k, v in ALL_ON.items() if k != "text"}
        assert client.put(POLICY, json=body, headers=auth(world["alice"])).json()["text"] is True

    def test_text_off_on_an_archive_without_the_migration_is_an_explained_409(self, client, world):  # noqa: F811
        def drop(conn):
            conn.execute(sa.text("DROP TABLE message_media_history"))
            conn.execute(sa.text("ALTER TABLE message_edits DROP COLUMN old_text_withheld, DROP COLUMN new_text_withheld, DROP COLUMN file_changed"))
            conn.execute(sa.text("ALTER TABLE messages DROP COLUMN text_withheld"))
            conn.execute(sa.text("ALTER TABLE message_media DROP COLUMN tg_media_id"))

        on_archive(world["archives"]["alice"], drop)
        # The "is this archive migrated" probe is remembered once it says yes (archives never lose tables in real life); forget it as a fresh process would.
        q._archives_with_edit_tracking.discard(world["archives"]["alice"])
        resp = client.put(POLICY, json={**ALL_ON, "text": False}, headers=auth(world["alice"]))
        assert resp.status_code == 409
        assert resp.json()["detail"]["reason"] == "archive_outdated"


class TestMessageFields:
    def test_a_message_reports_whether_its_words_were_withheld(self, client, world):  # noqa: F811
        mid = message_id(world, "alice", 200, "m2")
        body = client.get(f"{MESSAGES}/{mid}", headers=auth(world["alice"])).json()
        assert body["text_withheld"] is False

        archive = world["archives"]["alice"]
        archive_scalar(archive, "UPDATE messages SET text = NULL, text_withheld = true WHERE id = :i", i=mid)
        body = client.get(f"{MESSAGES}/{mid}", headers=auth(world["alice"])).json()
        assert body["text_withheld"] is True and body["text"] is None

    def test_edits_carry_the_file_before_and_after(self, client, world):  # noqa: F811
        mid, media_id = replace_photo_by_video(world, "alice", world["alice_id"])
        edits = client.get(f"{MESSAGES}/{mid}", headers=auth(world["alice"])).json()["edits"]
        assert len(edits) == 1
        step = edits[0]
        assert step["file_changed"] is True
        assert step["old_file"]["kind"] == "photo" and step["old_file"]["history_id"] == media_id
        assert step["new_file"]["kind"] == "video" and step["new_file"]["history_id"] is None
        assert step["old_text_withheld"] is False and step["new_text_withheld"] is False


class TestHistoryFile:
    def test_an_earlier_version_file_is_served_like_a_current_one(self, client, world):  # noqa: F811
        _, media_id = replace_photo_by_video(world, "alice", world["alice_id"])
        resp = client.get(f"{HISTORY}/{media_id}/file", headers=auth(world["alice"]))
        assert resp.status_code == 200, resp.text
        assert resp.content == JPEG
        assert resp.headers["content-type"] == "image/jpeg"
        assert resp.headers["content-disposition"].startswith("inline;")
        assert resp.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in resp.headers["content-security-policy"]

    def test_a_hostile_file_is_never_shown_inline(self, client, world):  # noqa: F811
        _, media_id = replace_photo_by_video(world, "alice", world["alice_id"], b"<html><script>alert(1)</script></html>")
        resp = client.get(f"{HISTORY}/{media_id}/file", headers=auth(world["alice"]))
        assert resp.status_code == 200
        assert resp.headers["content-disposition"].startswith("attachment;")

    def test_another_account_cannot_reach_it(self, client, world):  # noqa: F811
        _, media_id = replace_photo_by_video(world, "alice", world["alice_id"])
        assert client.get(f"{HISTORY}/{media_id}/file", headers=auth(world["bob"])).status_code == 404

    def test_an_unknown_id_is_a_404_and_an_absurd_one_is_refused_at_the_edge(self, client, world):  # noqa: F811
        assert client.get(f"{HISTORY}/987654/file", headers=auth(world["alice"])).status_code == 404
        for bad in ("0", "-5", str(2**63)):
            resp = client.get(f"{HISTORY}/{bad}/file", headers=auth(world["alice"]))
            assert resp.status_code == 422, bad
            assert resp.json()["detail"]["reason"] == "invalid_id"

    def test_a_row_that_is_not_stored_has_no_file(self, client, world):  # noqa: F811
        _, media_id = replace_photo_by_video(world, "alice", world["alice_id"])
        on_archive(world["archives"]["alice"], lambda c: c.execute(sa.text("UPDATE message_media_history SET status='failed', file_path=NULL WHERE id=:i"), {"i": media_id}))
        assert client.get(f"{HISTORY}/{media_id}/file", headers=auth(world["alice"])).status_code == 404

    def test_a_tampered_path_is_refused(self, client, world):  # noqa: F811
        _, media_id = replace_photo_by_video(world, "alice", world["alice_id"])
        on_archive(world["archives"]["alice"], lambda c: c.execute(sa.text("UPDATE message_media_history SET file_path='../../etc/passwd' WHERE id=:i"), {"i": media_id}))
        assert client.get(f"{HISTORY}/{media_id}/file", headers=auth(world["alice"])).status_code == 404

    def test_signed_out_callers_are_refused(self, client):
        assert client.get(f"{HISTORY}/1/file").status_code == 401
