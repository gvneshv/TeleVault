"""The chat header's counts line and its "unsaved media" reminder (web/js/views/chat-view.js: countsLine, unsavedHtml), run under Node in both languages.

What it cannot show is the layout on a phone - checked once in a real browser."""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
globalThis.localStorage = { store: {}, getItem(k) { return this.store[k] ?? null; }, setItem(k, v) { this.store[k] = String(v); } };
globalThis.window = { addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }) };
const makeElement = () => {
  let escaped = "";
  return {
    set textContent(value) { escaped = String(value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); },
    get innerHTML() { return escaped; },
  };
};
globalThis.document = { addEventListener() {}, dispatchEvent() {}, documentElement: { setAttribute() {} }, querySelectorAll: () => [], getElementById: () => null, querySelector: () => null, createElement: makeElement };
globalThis.location = { hash: "", href: "http://x/", origin: "http://x" };
const { countsLine, unsavedHtml } = await import("%(web)s/views/chat-view.js");
const base = { message_count: 588, edited_count: 0, deleted_count: 0 };
const result = {};
for (const lang of ["en", "uk"]) {
  localStorage.setItem("televault:lang", lang);
  result[lang] = {
    noMedia: countsLine({ ...base, media_count: 0 }),
    unknownMedia: countsLine({ ...base, media_count: null }),
    withMedia: countsLine({ ...base, media_count: 120 }),
    none: unsavedHtml({ ...base, media_count: 120, media_unsaved_count: 0 }, "stopped"),
    nullCount: unsavedHtml({ ...base, media_count: null, media_unsaved_count: null }, "stopped"),
    stopped: unsavedHtml({ ...base, media_count: 120, media_unsaved_count: 7 }, "stopped"),
    running: unsavedHtml({ ...base, media_count: 120, media_unsaved_count: 7 }, "running"),
    unknown: unsavedHtml({ ...base, media_count: 120, media_unsaved_count: 7 }, "unknown"),
  };
}
process.stdout.write(JSON.stringify(result));
"""


@pytest.fixture(scope="module")
def out():
    web = (REPO_ROOT / "web" / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_counts_line_adds_the_media_count_only_for_a_chat_with_files(out):
    assert out["en"]["withMedia"] == "588 messages · 0 edited · 0 deleted · 120 media"
    assert out["en"]["noMedia"] == "588 messages · 0 edited · 0 deleted"
    assert out["en"]["unknownMedia"] == "588 messages · 0 edited · 0 deleted"  # an archive without the media table, or the chat list's record


def test_nothing_is_said_when_nothing_is_waiting(out):
    assert out["en"]["none"] == "" and out["en"]["nullCount"] == ""


def test_with_the_archiver_stopped_the_header_reminds_to_run_it(out):
    html = out["en"]["stopped"]
    assert "7 unsaved media. Run the archiver to save them." in html
    assert "data-curve-loader" not in html


def test_with_the_archiver_running_the_sentence_is_replaced_by_the_loader(out):
    html = out["en"]["running"]
    assert "7 unsaved media" in html and "Run the archiver" not in html
    assert html.count("data-curve-loader") == 1 and 'aria-label="Saving files"' in html


def test_before_the_archiver_state_is_known_only_the_count_is_shown(out):
    html = out["en"]["unknown"]
    assert "7 unsaved media" in html and "Run the archiver" not in html and "data-curve-loader" not in html


def test_the_tooltip_explains_the_single_queue_and_its_order(out):
    for state in ("stopped", "running", "unknown"):
        html = out["en"][state]
        assert 'title="Files are saved in one queue for all your chats, in the order TeleVault first recorded their messages' in html


def test_ukrainian_has_every_part(out):
    uk = out["uk"]
    assert "медіа: 120" in uk["withMedia"]
    assert "Запустіть архіватор" in uk["stopped"] and "Запустіть архіватор" not in uk["running"]
    assert "data-curve-loader" in uk["running"] and "в одній черзі" in uk["stopped"]
