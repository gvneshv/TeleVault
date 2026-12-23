"""utils/media_catchup.py: the tally of one backlog and the marker file the API turns into a note."""

import json
from datetime import datetime, timezone

import pytest

from utils.media_catchup import CatchUp, read_marker, write_marker

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


def test_only_stored_counts_as_saved_every_other_outcome_is_a_miss():
    tally = CatchUp(10)
    for status in ("stored", "stored", "too_large", "disk_full", "failed", "unavailable"):
        tally.record(status)
    assert (tally.saved, tally.not_saved) == (2, 4)


def test_an_outcome_nobody_recorded_is_neither_saved_nor_missed():
    """The message was deleted (or "Stop saving" pressed) mid-download: the person asked for that."""
    tally = CatchUp(10)
    tally.record("stored", recorded=False)
    assert (tally.saved, tally.not_saved) == (0, 0)
    assert not tally.worth_a_note


def test_a_marker_round_trips(tmp_path):
    tally = CatchUp(10)
    tally.record("stored")
    tally.record("too_large")
    write_marker(tmp_path / "users" / "1" / "m.json", tally, NOW)
    assert read_marker(tmp_path / "users" / "1" / "m.json") == {"finished_at": NOW, "saved": 1, "not_saved": 1}
    assert not list((tmp_path / "users" / "1").glob("*.tmp")), "the temporary file is renamed away"


def test_a_missing_marker_is_none(tmp_path):
    assert read_marker(tmp_path / "nope.json") is None


@pytest.mark.parametrize(
    "content",
    ["not json", "[]", "{}", json.dumps({"finished_at": "yesterday", "saved": 1, "not_saved": 0}), json.dumps({"finished_at": NOW.isoformat(), "saved": -1, "not_saved": 0}),
     json.dumps({"finished_at": NOW.isoformat(), "saved": "x", "not_saved": 0})],
)
def test_a_damaged_marker_is_none_not_an_error(tmp_path, content):
    path = tmp_path / "m.json"
    path.write_text(content, encoding="utf-8")
    assert read_marker(path) is None


def test_a_marker_without_a_zone_is_taken_as_utc(tmp_path):
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"finished_at": "2026-12-22T12:00:00", "saved": 1, "not_saved": 0}), encoding="utf-8")
    marker = read_marker(path)
    assert marker is not None and marker["finished_at"] == NOW


def test_an_unwritable_place_does_not_raise(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    write_marker(blocker / "sub" / "m.json", CatchUp(1), NOW)  # the parent "directory" is a file
