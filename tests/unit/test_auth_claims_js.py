"""web/js/lib/auth.js: who the page thinks is signed in, read from a REAL access token.

The token is made by the server's own create_access_token, because a hand-written test token once carried a claim (`user_id`) that real tokens do not have,
so getCurrentUserId() answered null in production while every browser test passed."""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT
from utils.security import create_access_token

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
const token = %(token)s;
globalThis.document = { documentElement: { setAttribute() {} }, dispatchEvent() {}, addEventListener() {} };
globalThis.CustomEvent = class { constructor(type, init) { this.type = type; this.detail = init?.detail; } };
const before = await import("%(web)s/lib/auth.js");
const idBefore = before.getCurrentUserId();
globalThis.fetch = async () => ({ ok: true, json: async () => ({ access_token: token }) });
await before.hasActiveSession();
process.stdout.write(JSON.stringify({ idBefore, id: before.getCurrentUserId(), admin: before.isAdmin() }));
"""


def run(token: str) -> dict:
    script = SCRIPT % {"token": json.dumps(token), "web": (REPO_ROOT / "web" / "js").as_uri()}
    done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
class TestCurrentUser:
    def test_a_real_access_token_gives_its_user_id_and_admin_flag(self):
        out = run(create_access_token(7, True))
        assert out == {"idBefore": None, "id": 7, "admin": True}

    def test_an_ordinary_account_is_not_admin(self):
        out = run(create_access_token(12, False))
        assert out["id"] == 12 and out["admin"] is False