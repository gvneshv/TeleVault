"""
web/js/lib/chat-picker.js, the picker of Settings -> Auto-read, run under Node (skipped when Node is absent).

What matters: what Save compares (a set, not an order), which chats and sections are drawn (never a private chat), the search narrowing without unticking,
the limit, and that a chat name can never become markup.
The pop-up itself (locking, Save, the date line) was checked once in a real browser (see TESTING.md).
"""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
globalThis.localStorage = { getItem: () => null, setItem() {} };
const makeElement = () => {
  let escaped = "";
  return {
    set textContent(value) { escaped = String(value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); },
    get innerHTML() { return escaped; },
  };
};
globalThis.document = { addEventListener() {}, dispatchEvent() {}, documentElement: {}, querySelectorAll: () => [], getElementById: () => null, createElement: makeElement };
const { chatKey, renderChatPicker, sameSelection, wireChatPicker } = await import("%(web)s/lib/chat-picker.js");
const chats = [
  { chat_id: -1002, name: "News", chat_type: "channel" },
  { chat_id: -1001, name: "Dev <b>chat</b>", chat_type: "supergroup" },
  { chat_id: -5, name: "Family", chat_type: "group" },
  { chat_id: -1003, name: null, chat_type: "channel" },
];
const out = {};
out.same = [
  sameSelection(new Set(["1", "2"]), new Set(["2", "1"])),
  sameSelection(new Set(["1"]), new Set(["1", "2"])),
  sameSelection(new Set(["1", "2"]), new Set(["1", "3"])),
  sameSelection(new Set(), new Set()),
];
out.key = [chatKey(-1001234567890), chatKey("-5")];
out.html = renderChatPicker(chats, new Set(["-5"]), "", "autoread");
out.filtered = renderChatPicker(chats, new Set(), "FAM", "autoread");

// wireChatPicker against a tiny fake DOM: three boxes, one filter input.
const listeners = new Map();
const makeBox = (value, checked = false) => ({ value, checked, disabled: false, addEventListener(type, fn) { listeners.set(value + ":" + type, fn); } });
const boxes = [makeBox("1"), makeBox("2"), makeBox("3")];
const rows = ["one", "two", "three"].map((n) => ({ hidden: false, dataset: { name: n } }));
const filter = { addEventListener(type, fn) { listeners.set("filter:" + type, fn); } };
const scope = {
  querySelectorAll: (sel) => (sel === ".autoread-chat" ? boxes : sel.includes("label[data-name]") ? rows : []),
  querySelector: (sel) => (sel === "#autoread-chat-filter" ? filter : null),
};
const selected = new Set();
let changes = 0, typed = null;
wireChatPicker(scope, selected, { idPrefix: "autoread", max: 2, onChange: () => changes++, onFilter: (t) => { typed = t; } });
const tick = (box, on) => { box.checked = on; listeners.get(box.value + ":change")(); };
tick(boxes[0], true); tick(boxes[1], true);
out.atLimit = { selected: [...selected], thirdDisabled: boxes[2].disabled, firstDisabled: boxes[0].disabled, changes };
tick(boxes[0], false);
out.afterUntick = { selected: [...selected], thirdDisabled: boxes[2].disabled };
listeners.get("filter:input")({ target: { value: " TW" } });
out.filter = { hidden: rows.map((r) => r.hidden), typed, selectedKept: [...selected] };
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def out():
    web = (REPO_ROOT / "web" / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_a_selection_is_compared_as_a_set(out):
    """Ticking a chat and unticking it again must leave Save disabled: nothing changed."""
    assert out["same"] == [True, False, False, True]


@needs_node
def test_chat_ids_are_normalised_to_one_string_form(out):
    assert out["key"] == ["-1001234567890", "-5"]


@needs_node
def test_channels_come_first_then_groups_and_supergroups_together(out):
    html = out["html"]
    assert html.index("Channels") < html.index("Groups")
    assert "Dev &lt;b&gt;chat&lt;/b&gt;" in html and "<b>chat</b>" not in html
    assert html.count('type="checkbox"') == 4
    assert 'value="-5" checked' in html and 'value="-1002" checked' not in html


@needs_node
def test_a_chat_without_a_name_is_shown_by_its_id(out):
    assert "<span>-1003</span>" in out["html"]


@needs_node
def test_a_search_text_narrows_the_redrawn_list_without_unticking(out):
    html = out["filtered"]
    assert 'data-name="family" >' in html  # the match stays visible
    assert html.count(" hidden>") == 3  # the other three rows are hidden, not removed (they keep their ticks)


@needs_node
def test_the_limit_disables_the_rest_and_lifts_again(out):
    assert out["atLimit"]["selected"] == ["1", "2"]
    assert out["atLimit"]["thirdDisabled"] is True
    assert out["atLimit"]["firstDisabled"] is False  # a ticked box must stay untickable
    assert out["afterUntick"]["thirdDisabled"] is False


@needs_node
def test_searching_hides_rows_but_never_unticks_them(out):
    assert out["filter"]["hidden"] == [True, False, True]
    assert out["filter"]["typed"] == " TW"
    assert out["filter"]["selectedKept"] == ["2"]
