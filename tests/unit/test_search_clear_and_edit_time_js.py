"""
Three small web pieces, run under Node (skipped without it):

  * lib/search-clear.js - the "x" in every search box: markup, and that pressing it empties the field and fires a real `input` event;
  * lib/edit-time.js    - which time an edited message shows and what its hover says;
  * lib/chat-picker.js  - the picker lists private chats only when asked (Settings -> Chats not archived), never for Auto-read.

Plus a source scan that keeps the promise "every search box has the x": a new `type="search"` field without the button fails here.
What this cannot show is how it looks: checked once in a real browser.
"""

import json
import re
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

WEB = REPO_ROOT / "web"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
const store = {};
globalThis.localStorage = { getItem: (k) => store[k] ?? null, setItem(k, v) { store[k] = String(v); } };
const listeners = {};
globalThis.document = {
  addEventListener(name, fn) { (listeners[name] ??= []).push(fn); },
  dispatchEvent() {}, documentElement: { setAttribute() {} }, querySelectorAll: () => [], querySelector: () => null, getElementById: () => null,
  createElement: () => { let e = ""; return { set textContent(v) { e = String(v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }, get innerHTML() { return e; } }; },
};
globalThis.Event = class { constructor(type, init) { this.type = type; this.bubbles = !!(init && init.bubbles); } };
const sc = await import("%(js)s/lib/search-clear.js");
const et = await import("%(js)s/lib/edit-time.js");
const cp = await import("%(js)s/lib/chat-picker.js");
const i18n = await import("%(js)s/i18n.js");
i18n.setLang("en");

// --- search-clear: simulate a click on the x ---
sc.installSearchClear();
sc.installSearchClear(); // a second call must not add a second handler
const log = [];
const input = { value: "abc", dispatchEvent: (e) => log.push(["event", e.type, e.bubbles, input.value]), focus: () => log.push(["focus"]) };
const button = { closest: (sel) => (sel === ".search-clear" ? button : null), parentElement: { querySelector: (sel) => (sel.includes("search") ? input : null) } };
listeners.click.forEach((fn) => fn({ target: button }));
const otherClick = []; listeners.click.forEach((fn) => fn({ target: { closest: () => null } }));

// --- edit-time ---
const fmt = {
  formatTime: (iso) => "T:" + iso, formatDateTime: (iso) => "DT:" + iso,
  dayKey: (iso) => String(iso).slice(0, 10), titleFor: (o, e) => `orig ${o} | edit ${e}`,
};
const plain = et.messageTimeInfo({ date: "2026-12-01T10:00", edited_at: null }, false, fmt);
const sameDay = et.messageTimeInfo({ date: "2026-12-01T10:00", edited_at: "2026-12-01T10:05" }, true, fmt);
const otherDay = et.messageTimeInfo({ date: "2026-12-01T10:00", edited_at: "2026-12-03T09:00" }, true, fmt);
const flagNoDate = et.messageTimeInfo({ date: "2026-12-01T10:00", edited_at: null }, true, fmt);
const notEditedButStamp = et.messageTimeInfo({ date: "2026-12-01T10:00", edited_at: "2026-12-01T10:05" }, false, fmt);

// --- picker ---
const chats = [
  { chat_id: 1, name: "Ann", chat_type: "private" },
  { chat_id: -1001, name: "News", chat_type: "channel" },
];
const without = cp.renderChatPicker ? cp.renderChatPicker(chats, new Set(), "", "autoread") : null;
const withPrivate = cp.renderChatPicker ? cp.renderChatPicker(chats, new Set(), "", "blocklist", { includePrivate: true }) : null;

process.stdout.write(JSON.stringify({
  button: sc.clearButtonHtml(), log, plain, sameDay, otherDay, flagNoDate, notEditedButStamp,
  without, withPrivate, exported: Object.keys(cp),
}));
"""


@pytest.fixture(scope="module")
def out():
    done = subprocess.run(
        ["node", "--input-type=module", "-e", SCRIPT % {"js": (WEB / "js").as_uri()}],
        capture_output=True, text=True, encoding="utf-8", timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_clear_button_markup_is_a_labelled_button_not_a_submit(out):
    assert 'type="button"' in out["button"]
    assert 'class="search-clear"' in out["button"]
    assert 'aria-label="Clear search"' in out["button"]


@needs_node
def test_pressing_the_x_empties_the_field_fires_input_and_refocuses_once(out):
    # one handler only (installSearchClear is idempotent): exactly one event, one focus
    assert out["log"] == [["event", "input", True, ""], ["focus"]]


@needs_node
def test_an_unedited_message_shows_its_sending_time_and_no_hover(out):
    assert out["plain"] == {"iso": "2026-12-01T10:00", "text": "T:2026-12-01T10:00", "title": None, "edited": False}


@needs_node
def test_a_message_edited_once_shows_the_edit_time_with_both_dates_on_hover(out):
    info = out["sameDay"]
    assert info["edited"] and info["iso"] == "2026-12-01T10:05"
    assert info["text"] == "T:2026-12-01T10:05"  # same day: the time alone
    assert info["title"] == "orig DT:2026-12-01T10:00 | edit DT:2026-12-01T10:05"


@needs_node
def test_an_edit_on_another_day_shows_date_and_time(out):
    assert out["otherDay"]["text"] == "DT:2026-12-03T09:00"


@needs_node
def test_edited_flag_without_a_stored_edit_time_falls_back_to_the_sending_time(out):
    assert out["flagNoDate"]["edited"] is False
    assert out["flagNoDate"]["text"] == "T:2026-12-01T10:00"


@needs_node
def test_a_stray_edit_stamp_on_an_unedited_message_is_ignored(out):
    assert out["notEditedButStamp"]["edited"] is False


@needs_node
def test_picker_lists_private_chats_only_when_asked(out):
    assert out["without"] is not None, f"renderChatPicker is not exported: {out['exported']}"
    assert "Ann" not in out["without"] and "News" in out["without"]
    assert "Ann" in out["withPrivate"] and "News" in out["withPrivate"]
    assert out["withPrivate"].count("search-clear") == 1


def _search_inputs():
    """(file, line) of every search input in the shipped UI."""
    found = []
    for path in [*(WEB / "js").rglob("*.js"), *WEB.glob("*.html")]:
        if "i18n" in path.parts or path.name == "search-clear.js":  # its own docs quote the markup
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r'<input[^>]*type="search"[^>]*>', text, flags=re.S):
            tail = text[match.end(): match.end() + 400]
            found.append((path.relative_to(REPO_ROOT).as_posix(), tail))
    return found


def test_every_search_box_in_the_app_has_the_clear_button():
    inputs = _search_inputs()
    assert len(inputs) >= 7, "the scan found too few search boxes - did the pattern break?"
    missing = [name for name, tail in inputs if "search-clear" not in tail and "clearButtonHtml()" not in tail]
    assert missing == []


def test_every_search_box_has_a_placeholder_so_the_css_rule_can_show_the_x_only_when_typing():
    for path in [*(WEB / "js").rglob("*.js"), *WEB.glob("*.html")]:
        if "i18n" in path.parts or path.name == "search-clear.js":  # its own docs quote the markup
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r'<input[^>]*type="search"[^>]*>', text, flags=re.S):
            tag = match.group(0)
            # chat-view's panel search gets its placeholder from i18n at runtime (data-i18n-placeholder), the others spell it out
            assert "placeholder" in tag, f"{path.name}: search input without placeholder: {tag[:80]}"


def test_new_modules_are_in_the_service_worker_shell_list():
    sw = (WEB / "sw.js").read_text(encoding="utf-8")
    assert '"/js/lib/search-clear.js"' in sw and '"/js/lib/edit-time.js"' in sw
