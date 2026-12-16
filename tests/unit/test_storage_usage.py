"""utils/storage_usage.py - the byte counting behind the admin's storage page."""

import os
from pathlib import Path

import pytest

from utils.storage_usage import directory_bytes, server_disk


def test_a_missing_folder_is_zero(tmp_path):
    assert directory_bytes(tmp_path / "nope") == 0


def test_files_in_nested_folders_are_added_up(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b").mkdir()
    (tmp_path / "one").write_bytes(b"1" * 10)
    (tmp_path / "a" / "two").write_bytes(b"2" * 20)
    (tmp_path / "a" / "b" / "three.partial").write_bytes(b"3" * 30)
    assert directory_bytes(tmp_path) == 60


@pytest.mark.skipif(os.name == "nt", reason="creating symlinks needs a privilege on Windows")
def test_symlinks_are_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "big").write_bytes(b"x" * 1000)
    inside = tmp_path / "inside"
    inside.mkdir()
    (inside / "real").write_bytes(b"x" * 5)
    (inside / "link-to-folder").symlink_to(outside, target_is_directory=True)
    (inside / "link-to-file").symlink_to(outside / "big")
    assert directory_bytes(inside) == 5


def test_server_disk_asks_the_nearest_existing_parent(tmp_path):
    result = server_disk(tmp_path / "not" / "created" / "yet")
    assert set(result) == {"total_bytes", "used_bytes", "free_bytes"}
    assert result["total_bytes"] > 0
    assert result == server_disk(Path(tmp_path)) or result["total_bytes"] == server_disk(Path(tmp_path))["total_bytes"]
