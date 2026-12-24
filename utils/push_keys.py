"""
The server's Web Push identity (a VAPID key pair).

Web Push in one paragraph (new concept)
---------------------------------------
A browser that wants notifications while its tab is closed hands the server a "subscription": an address at its vendor's push service
(Google for Chrome, Mozilla for Firefox, Apple for Safari) plus two keys.
The server posts a message to that address; the vendor's service wakes the browser, which shows it.
To stop strangers from posting to those addresses, the subscription is bound to the server's public key
(VAPID = "Voluntary Application Server Identification"), and every post is signed with the matching private key.

What lives where
----------------
- The PRIVATE key is a PEM file in the data directory (`vapid_private.pem`), created on first use with owner-only permissions where the OS supports it.
  Back it up with the rest of `data/`: if it is lost a new one is generated and every device must switch notifications on again
  (their subscriptions were bound to the old public key, so the push services refuse them).
- The PUBLIC key is served to the browser by `GET /api/push/key` as URL-safe base64 of the uncompressed point, the form `pushManager.subscribe()` wants.
"""

import base64
import logging
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02

from config import settings

logger = logging.getLogger(__name__)

KEY_FILENAME = "vapid_private.pem"


def key_path() -> Path:
    return Path(settings.data_dir) / KEY_FILENAME


def load_or_create_vapid(path: Path | None = None) -> Vapid02:
    """The server's VAPID key, generated and saved on first use.
    Raises OSError if the file cannot be written (the caller decides how loudly to fail)."""
    path = path or key_path()
    if path.exists():
        return Vapid02.from_file(str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    vapid = Vapid02()
    vapid.generate_keys()
    # Write to a temporary name with restrictive permissions first, then rename: the key is never visible half-written or world-readable.
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(vapid.private_pem())
    os.replace(tmp, path)
    logger.info("Created a new Web Push (VAPID) key.")
    return vapid


def public_key_b64(vapid: Vapid02) -> str:
    """The public key the way the browser's subscribe() call wants it: URL-safe base64 without padding, uncompressed EC point."""
    public_key = vapid.public_key
    if public_key is None:  # only an object that was never given a key (Vapid02() before generate_keys()); never what load_or_create_vapid returns
        raise ValueError("The VAPID object holds no key.")
    raw = public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
