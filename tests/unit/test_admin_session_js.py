"""
The admin's account list says what is true about the Telegram link: "linked" only while Telegram accepts the session.

Runs the real row builder of web/js/views/admin.js under Node (skipped when Node is absent), in both languages.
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
// escapeHtml() asks the page for an element and reads its escaped innerHTML; a tiny stand-in with the same contract is enough here.
const makeElement = () => {
  let escaped = "";
  return {
    set textContent(value) { escaped = String(value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); },
    get innerHTML() { return escaped; },
  };
};
globalThis.document = { addEventListener() {}, dispatchEvent() {}, documentElement: {}, querySelectorAll: () => [], getElementById: () => null, createElement: makeElement };
const { renderUserRow } = await import("%(web)s/views/admin.js");
const { en } = await import("%(web)s/i18n/en.js");
const { uk } = await import("%(web)s/i18n/uk.js");
const base = { id: 7, username: "alice", is_admin: false, is_locked: false, created_at: "2026-12-01T10:00:00Z", last_login_at: null, has_archive: true };
const rows = {
  linked: { ...base, has_telegram_session: true, telegram_session_ended: false },
  ended: { ...base, has_telegram_session: true, telegram_session_ended: true },
  none: { ...base, has_telegram_session: false, telegram_session_ended: false },
  oldServer: { ...base, has_telegram_session: true },
};
const html = Object.fromEntries(Object.entries(rows).map(([name, user]) => [name, renderUserRow(user, 1)]));
process.stdout.write(JSON.stringify({ html, en: { linked: en["admin.tgLinked"], none: en["admin.tgNotLinked"], ended: en["admin.tgSessionEnded"] }, uk: { ended: uk["admin.tgSessionEnded"] } }));
"""


@pytest.fixture(scope="module")
def out():
    web = (REPO_ROOT / "web" / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_a_working_session_says_linked(out):
    assert out["en"]["linked"] in out["html"]["linked"]
    assert out["en"]["ended"] not in out["html"]["linked"]


def test_an_ended_session_does_not_say_linked(out):
    assert out["en"]["ended"] in out["html"]["ended"]
    assert out["en"]["linked"] not in out["html"]["ended"]


def test_no_session_says_not_linked(out):
    assert out["en"]["none"] in out["html"]["none"]


def test_an_answer_without_the_new_field_still_reads_as_linked(out):
    """A page that is newer than the server it talks to (the field is missing) keeps the old, working wording."""
    assert out["en"]["linked"] in out["html"]["oldServer"]


def test_the_ended_text_exists_in_both_languages(out):
    assert out["en"]["ended"] and out["uk"]["ended"] and out["en"]["ended"] != out["uk"]["ended"]
