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
const { decideBanners, titleWithCount, badgeCount, POLL_MS } = await import("%(web)s/lib/alerts.js");
const a = (archiver, deleted) => ({ archiver, deleted_count: deleted });
const out = {
  none: decideBanners(null),
  running0: decideBanners(a("running", 0)),
  runningN: decideBanners(a("running", 4)),
  stopped: decideBanners(a("stopped", null)),
  stoppedHidden: decideBanners(a("stopped", 2), { hideStopped: true }),
  ended: decideBanners(a("session_ended", 1)),
  endedIgnoresHide: decideBanners(a("session_ended", 0), { hideStopped: true }),
  notReady: decideBanners(a("not_ready", null)),
  title0: titleWithCount("TeleVault", 0),
  title3: titleWithCount("TeleVault", 3),
  titleStack: titleWithCount("(3) TeleVault", 5),
  titleClear: titleWithCount("(3) TeleVault", 0),
  badgeNull: badgeCount(null),
  badgeUnknown: badgeCount({ deleted_count: null }),
  badge7: badgeCount({ deleted_count: 7 }),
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

    def test_a_healthy_archiver_with_nothing_new_shows_nothing(self, out):
        assert out["running0"] == []
        assert out["notReady"] == []

    def test_new_deleted_messages_get_a_banner(self, out):
        assert out["runningN"] == ["deleted"]

    def test_stopped_archiver_gets_a_banner_unless_hidden(self, out):
        assert out["stopped"] == ["stopped"]
        assert out["stoppedHidden"] == ["deleted"]

    def test_ended_session_is_never_hideable_and_comes_first(self, out):
        assert out["ended"] == ["session_ended", "deleted"]
        assert out["endedIgnoresHide"] == ["session_ended"]

    def test_title_prefix_is_replaced_not_stacked(self, out):
        assert (out["title0"], out["title3"]) == ("TeleVault", "(3) TeleVault")
        assert out["titleStack"] == "(5) TeleVault"
        assert out["titleClear"] == "TeleVault"

    def test_badge_counts_only_known_numbers(self, out):
        assert (out["badgeNull"], out["badgeUnknown"], out["badge7"]) == (0, 0, 7)

    def test_polling_is_about_once_a_minute(self, out):
        assert out["poll"] == 60000


class TestSource:
    def test_texts_exist_in_both_languages(self):
        keys = set(re.findall(r't\("(alerts\.[A-Za-z]+)"\)', ALERTS_JS))
        assert keys, "alerts.js should use alerts.* keys"
        for lang in ("en", "uk"):
            text = (WEB / "js" / "i18n" / f"{lang}.js").read_text(encoding="utf-8")
            for key in keys:
                assert f'"{key}":' in text, f"{key} missing in {lang}.js"

    def test_the_shell_caches_it_and_is_bumped(self):
        sw = (WEB / "sw.js").read_text(encoding="utf-8")
        assert '"/js/lib/alerts.js"' in sw
        assert "televault-shell-v89" in sw

    def test_seen_moment_is_the_servers_time_never_the_device_clock(self):
        assert "new Date" not in ALERTS_JS and "Date.now" not in ALERTS_JS

    def test_texts_are_escaped_before_going_into_markup(self):
        for needle in ('escapeHtml(fill(t("alerts.deleted")', 'escapeHtml(t("alerts.stopped"))', 'escapeHtml(t("alerts.sessionEnded"))'):
            assert needle in ALERTS_JS