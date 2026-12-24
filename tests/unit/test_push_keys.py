"""utils/push_keys.py: the server's VAPID key is created once, kept, and published in the form the browser wants."""

import base64
import os

import pytest

from utils.push_keys import load_or_create_vapid, public_key_b64


def test_the_key_is_created_once_and_reloaded_unchanged(tmp_path):
    path = tmp_path / "data" / "vapid_private.pem"
    first = public_key_b64(load_or_create_vapid(path))
    assert path.exists()
    assert public_key_b64(load_or_create_vapid(path)) == first


def test_a_new_install_gets_a_different_key(tmp_path):
    assert public_key_b64(load_or_create_vapid(tmp_path / "a.pem")) != public_key_b64(load_or_create_vapid(tmp_path / "b.pem"))


def test_the_public_key_is_an_unpadded_urlsafe_uncompressed_point(tmp_path):
    text = public_key_b64(load_or_create_vapid(tmp_path / "k.pem"))
    assert "=" not in text and "+" not in text and "/" not in text
    raw = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    assert len(raw) == 65 and raw[0] == 4  # 0x04 marks the uncompressed form browsers require


@pytest.mark.skipif(os.name == "nt", reason="POSIX permission bits do not apply on Windows")
def test_the_private_key_file_is_owner_only(tmp_path):
    path = tmp_path / "k.pem"
    load_or_create_vapid(path)
    assert (path.stat().st_mode & 0o077) == 0
    assert not list(tmp_path.glob("*.tmp")), "the temporary file is renamed away"
