"""In-app alerts (web/js/lib/alerts.js): the pure decisions, run under Node (skipped when Node is absent), plus source-level guards.

The DOM part (banners, nav badge, title) is covered by a real-browser check, not here."""

import json
import re
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

WEB = REPO_ROOT / "web"
ALERTS_JS = (WEB / "js" / "lib" / "alerts.js").read_text(encoding="utf-8")

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
globalThis.localStorage = { store: {}, getItem(k) { return this.store[k] ?? null; }, setItem(k, v) { this.store[k] = String(v); } };
globalThis.document = { addEventListener() {}, dispatchEvent() {}, documentElement: { setAttribute() {} }, querySelectorAll: () => [], getElementById: () => null, createElement: () => ({}) };
const { decideBanners, unreadNotes, titleWithCount, noteText, noteTarget, noteHasTime, POLL_MS } = await import("%(web)s/lib/alerts.js");
const a = (archiver) => ({ archiver });
const n = (kind, extra = {}) => ({ id: kind + "1", kind, at: "2026-12-01T12:00:00Z", ...extra });
const out = {
  none: decideBanners(null),
  running: decideBanners(a("running")),
  stopped: decideBanners(a("stopped")),
  stoppedHidden: decideBanners(a("stopped"), { hideStopped: true }),
  ended: decideBanners(a("session_ended")),
  endedIgnoresHide: decideBanners(a("session_ended"), { hideStopped: true }),
  notReady: decideBanners(a("not_ready")),
  unread: unreadNotes({ notes: [{ id: "a" }, { id: "b" }, { id: "c" }] }, ["b"]).map((x) => x.id),
  unreadNoAnswer: unreadNotes(null, []),
  title0: titleWithCount("TeleVault", 0),
  title3: titleWithCount("TeleVault", 3),
  titleStack: titleWithCount("(3) TeleVault", 5),
  titleClear: titleWithCount("(3) TeleVault", 0),
  text: Object.fromEntries([
    ["deleted", noteText(n("deleted", { chat_name: "Family" }))],
    ["deletedUnnamed", noteText(n("deleted", { chat_name: null }))],
    ["edited", noteText(n("edited", { chat_name: "Work" }))],
    ["done", noteText(n("backfill_done", { count: 42 }))],
    ["failed", noteText(n("backfill_failed"))],
    ["almost", noteText(n("disk_almost_full"))],
    ["full", noteText(n("disk_full"))],
    ["admAlmost", noteText(n("admin_disk_almost_full", { username: "alice" }))],
    ["admFull", noteText(n("admin_disk_full", { username: "alice" }))],
    ["admThrottle", noteText(n("admin_login_throttled", { username: "alice", count: 3 }))],
    ["wiped", noteText(n("files_wiped"))],
    ["savedAll", noteText(n("media_saved_all", { count: 12, not_saved_count: 0 }))],
    ["savedPartial", noteText(n("media_saved_partial", { count: 9, not_saved_count: 3 }))],
  ]),
  target: Object.fromEntries(
    ["deleted", "edited", "backfill_done", "backfill_failed", "disk_almost_full", "disk_full", "admin_disk_almost_full", "admin_disk_full", "admin_login_throttled", "files_wiped", "media_saved_all", "media_saved_partial"].map((k) => [
      k,
      noteTarget(n(k, { chat_id: -1001, message_id: 77 })),
    ]),
  ),
  withTime: ["deleted", "backfill_done", "admin_login_throttled", "files_wiped"].map((k) => noteHasTime(n(k))),
  withoutTime: ["disk_full", "disk_almost_full", "admin_disk_full", "admin_disk_almost_full"].map((k) => noteHasTime(n(k))),
  poll: POLL_MS,
};
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def out():
    web = (WEB / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
class TestDecisions:
    def test_nothing_before_the_first_answer(self, out):
        assert out["none"] == []

    def test_a_healthy_or_unfinished_account_shows_no_banner(self, out):
        assert out["running"] == [] and out["notReady"] == []

    def test_stopped_archiver_gets_a_banner_unless_hidden(self, out):
        assert out["stopped"] == ["stopped"]
        assert out["stoppedHidden"] == []

    def test_ended_session_is_never_hideable(self, out):
        assert out["ended"] == ["session_ended"]
        assert out["endedIgnoresHide"] == ["session_ended"]

    def test_unread_keeps_the_servers_order_and_drops_opened_ids(self, out):
        assert out["unread"] == ["a", "c"]
        assert out["unreadNoAnswer"] == []

    def test_title_prefix_is_replaced_not_stacked(self, out):
        assert (out["title0"], out["title3"]) == ("TeleVault", "(3) TeleVault")
        assert out["titleStack"] == "(5) TeleVault"
        assert out["titleClear"] == "TeleVault"

    def test_a_note_says_what_and_where_and_nothing_else(self, out):
        text = out["text"]
        assert text["deleted"] == "A message was deleted in Family"
        assert text["edited"] == "A message was edited in Work"
        assert text["deletedUnnamed"] == "A message was deleted in an unnamed chat"
        assert text["done"] == "Backfill finished: 42 messages saved"
        assert "almost full" in text["almost"] and "is full" in text["full"] or "full" in text["full"]
        assert text["admAlmost"] == "alice's storage is almost full"
        assert text["admFull"] == "alice's storage is full"
        assert "alice" in text["admThrottle"] and "3" in text["admThrottle"]
        assert text["wiped"] == "The administrator removed your saved files to free disk space. Your messages are kept."

    def test_the_saved_files_notes_give_counts_only(self, out):
        assert out["text"]["savedAll"] == "The waiting files are saved: 12 in total"
        assert out["text"]["savedPartial"] == "The waiting files were processed: 9 saved, 3 could not be saved. Open Files to see why."

    def test_all_saved_leads_to_the_chats_and_partial_to_settings_files(self, out):
        assert out["target"]["media_saved_all"] == {"to": "chat", "hash": "#/chats"}
        assert out["target"]["media_saved_partial"] == {"to": "settings-files"}

    def test_deletions_and_edits_lead_to_the_exact_message(self, out):
        for kind in ("deleted", "edited"):
            assert out["target"][kind] == {"to": "chat", "hash": "#/chats/-1001/m/77"}

    def test_backfill_leads_to_the_backfill_tab(self, out):
        for kind in ("backfill_done", "backfill_failed"):
            assert out["target"][kind] == {"to": "backfill"}

    def test_own_storage_and_a_files_wipe_lead_to_settings_files(self, out):
        for kind in ("disk_almost_full", "disk_full", "files_wiped"):
            assert out["target"][kind] == {"to": "settings-files"}

    def test_other_accounts_storage_and_throttles_lead_to_admin(self, out):
        for kind in ("admin_disk_almost_full", "admin_disk_full", "admin_login_throttled"):
            assert out["target"][kind] == {"to": "admin"}

    def test_events_show_a_time_and_states_do_not(self, out):
        assert out["withTime"] == [True, True, True, True]  # a wipe is an event, not a state
        assert out["withoutTime"] == [False, False, False, False]

    def test_polling_is_about_once_a_minute(self, out):
        assert out["poll"] == 60000


class TestSource:
    def test_texts_exist_in_both_languages(self):
        keys = set(re.findall(r't\("((?:alerts|notes)\.[A-Za-z]+)"\)', ALERTS_JS))
        assert keys, "alerts.js should use alerts.* keys"
        for lang in ("en", "uk"):
            text = (WEB / "js" / "i18n" / f"{lang}.js").read_text(encoding="utf-8")
            for key in keys:
                assert f'"{key}":' in text, f"{key} missing in {lang}.js"

    def test_the_shell_caches_it_and_is_bumped(self):
        sw = (WEB / "sw.js").read_text(encoding="utf-8")
        assert '"/js/lib/alerts.js"' in sw
        match = re.search(r'CACHE_NAME = "televault-shell-v(\d+)"', sw)
        assert match and int(match.group(1)) >= 90

    def test_the_floor_is_the_servers_time_never_the_device_clock(self):
        # Formatting a note's own time (`new Date(iso)`) is fine; reading "now" from the device is what would make the floor depend on its clock.
        assert "new Date()" not in ALERTS_JS and "Date.now" not in ALERTS_JS

    def test_texts_are_escaped_before_going_into_markup(self):
        for needle in ('escapeHtml(t("alerts.stopped"))', 'escapeHtml(t("alerts.sessionEnded"))', "escapeHtml(noteText(note))", 'data-note-id="${escapeHtml(note.id)}"'):
            assert needle in ALERTS_JS


def test_a_hidden_tab_still_polls():
    """The tab-icon dot and the "(N)" in the title are for the person looking at ANOTHER tab.
    The first version returned from poll() while document.hidden, so they appeared only once the tab was clicked - when the bell is in plain sight anyway."""
    source = (REPO_ROOT / "web" / "js" / "lib" / "alerts.js").read_text(encoding="utf-8")
    body = source.split("async function poll() {")[1].split("\n}\n")[0]
    code = "\n".join(line for line in body.splitlines() if not line.strip().startswith("//"))
    assert "document.hidden" not in code
    assert "/api/alerts" in code  # the slice is the real poll(), not an empty match
