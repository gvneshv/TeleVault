"""
The web side of "Telegram ended the session": the API's reason code is shown as a translated text, which exists in both languages.

Runs the real modules under Node (skipped when Node is absent).
What it cannot show is the layout - checked once in a real browser.
"""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.document = { addEventListener() {}, dispatchEvent() {}, documentElement: {}, querySelectorAll: () => [], getElementById: () => null };
const { en } = await import("%(web)s/i18n/en.js");
const { uk } = await import("%(web)s/i18n/uk.js");
const { describeError } = await import("%(web)s/lib/errors.js");
process.stdout.write(JSON.stringify({
  shown: describeError({ reason: "telegram_session_ended", message: "raw server text" }),
  en: en["error.telegramSessionEnded"],
  uk: uk["error.telegramSessionEnded"],
}));
"""


def test_the_reason_is_translated():
    web = (REPO_ROOT / "web" / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["en"] and out["uk"] and out["shown"] in (out["en"], out["uk"])