"""api/push_dispatcher.send_web_push(): the real encryption and signing, with the network replaced by a recorder.

A genuine browser key pair is generated here, so the test can DECRYPT what the server would post -
proving the message is readable by the device and by nobody else, and that the VAPID signature names the right audience and contact.
"""

import base64
import json
import os

import http_ece
import jwt
import pytest
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

from api import push_dispatcher as pd
from config import settings


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def FakeResponse(status):
    """A real requests.Response (what the push service's answer is) with just a status set."""
    response = requests.Response()
    response.status_code = status
    response._content = b""
    return response


@pytest.fixture
def device():
    private = ec.generate_private_key(ec.SECP256R1())
    public = private.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    auth_secret = os.urandom(16)
    sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/device-one", "p256dh": _b64(public), "auth": _b64(auth_secret)}
    return private, auth_secret, sub


@pytest.fixture
def posted(monkeypatch):
    seen = {}

    def fake_post(url, data=None, headers=None, timeout=None, **kw):
        seen.update(url=url, body=data, headers=headers, timeout=timeout)
        return FakeResponse(seen.get("status", 201))

    monkeypatch.setattr(requests, "post", fake_post)
    return seen


def test_the_device_can_read_what_was_sent_and_the_signature_names_us(device, posted):
    private, auth_secret, sub = device
    payload = pd.build_payload("deleted", 2, "en")
    assert pd.send_web_push(sub, payload) == "ok"
    assert posted["url"] == sub["endpoint"]
    clear = http_ece.decrypt(posted["body"], private_key=private, auth_secret=auth_secret, version="aes128gcm")
    assert json.loads(clear) == payload
    scheme, _, rest = posted["headers"]["Authorization"].partition(" ")
    assert scheme.lower() == "vapid"
    token = dict(part.split("=", 1) for part in rest.split(","))["t"]
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["sub"] == settings.vapid_contact and claims["aud"] == "https://fcm.googleapis.com"
    assert int(posted["headers"]["TTL"]) == pd.PUSH_TTL_SECONDS


@pytest.mark.parametrize("status, expected", [(404, "gone"), (410, "gone"), (400, "error"), (401, "error"), (413, "error"), (429, "error"), (500, "error")])
def test_the_services_answers_are_mapped(device, monkeypatch, status, expected):
    _, _, sub = device
    monkeypatch.setattr(requests, "post", lambda *a, **kw: FakeResponse(status))
    assert pd.send_web_push(sub, {"x": 1}) == expected


def test_a_network_failure_is_an_error_not_an_exception(device, monkeypatch):
    _, _, sub = device

    def down(*a, **kw):
        raise requests.ConnectionError("no route")

    monkeypatch.setattr(requests, "post", down)
    assert pd.send_web_push(sub, {"x": 1}) == "error"


def test_garbage_keys_are_an_error_not_an_exception():
    assert pd.send_web_push({"endpoint": "https://fcm.googleapis.com/x", "p256dh": "!!", "auth": "!!"}, {"x": 1}) == "error"
