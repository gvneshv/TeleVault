"""
The Settings hub: the status strip that replaced the Health tab, and the wiring that keeps the rest of the app consistent with its removal.

The strip's markup is built by the real web/js/lib/health-strip.js under Node (skipped when Node is absent), in both languages.
What these tests cannot show is the layout, the pop-up and the Back button - those were checked once in a real browser (see TESTING.md).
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
const { renderHealthStrip } = await import("%(web)s/lib/health-strip.js");
const { en } = await import("%(web)s/i18n/en.js");
const base = { status: "ok", db_readable: true, session_exists: true, session_ended: false, archive_status: "ok", db_message_count: 12345 };
const cases = {
  ok: base,
  ended: { ...base, status: "degraded", session_ended: true },
  unattached: { ...base, status: "degraded", db_readable: false, session_exists: false, archive_status: "unattached", db_message_count: null },
  unavailable: { ...base, status: "degraded", db_readable: false, archive_status: "unavailable", db_message_count: null },
  misconfigured: { ...base, status: "degraded", db_readable: false, archive_status: "misconfigured", db_message_count: null },
};
const html = Object.fromEntries(Object.entries(cases).map(([k, data]) => [k, renderHealthStrip({ type: "data", data })]));
html.loading = renderHealthStrip({ type: "loading" });
html.error = renderHealthStrip({ type: "error", message: "<b>boom</b>" });
process.stdout.write(JSON.stringify({ html, en }));
"""


@pytest.fixture(scope="module")
def out():
    web = (REPO_ROOT / "web" / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_node
def test_a_healthy_account_shows_the_count_and_no_warning(out):
    html = out["html"]["ok"]
    assert out["en"]["health.statusOk"] in html
    assert "12,345" in html or "12 345" in html or "12345" in html
    assert 'class="health-check__no"' not in html
    assert 'id="health-refresh"' in html


@needs_node
def test_an_ended_session_is_not_reported_as_found_and_offers_the_relink(out):
    html = out["html"]["ended"]
    assert out["en"]["health.sessionEnded"] in html
    assert out["en"]["health.sessionExists"] not in html
    assert 'href="/telegram-setup.html"' in html


@needs_node
def test_a_missing_archive_is_neutral_and_links_to_the_fix(out):
    html = out["html"]["unattached"]
    assert out["en"]["health.dbNotSetUp"] in html
    # A database that was never created has not FAILED a check, so the row carries the neutral dot, not the red "No" of a real failure.
    assert "health-check--info" in html
    assert "settings-fix-link" in html


@needs_node
def test_a_misconfigured_archive_is_the_urgent_message(out):
    html = out["html"]["misconfigured"]
    assert "health-archive-message--urgent" in html
    assert out["en"]["health.misconfigured"] in html


@needs_node
def test_loading_and_error_states_render_and_escape(out):
    assert out["en"]["common.loading"] in out["html"]["loading"]
    assert "&lt;b&gt;boom&lt;/b&gt;" in out["html"]["error"]
    assert "<b>boom</b>" not in out["html"]["error"]
    # An error still offers a retry; a loading strip does not (nothing to retry yet).
    assert 'id="health-refresh"' in out["html"]["error"]
    assert 'id="health-refresh"' not in out["html"]["loading"]


def test_the_health_tab_is_gone_from_the_shell():
    index = (WEB / "index.html").read_text(encoding="utf-8")
    assert 'data-view="health"' not in index
    assert not (WEB / "js" / "views" / "health.js").exists()
    app = (WEB / "js" / "app.js").read_text(encoding="utf-8")
    assert "views/health.js" not in app
    sw = (WEB / "sw.js").read_text(encoding="utf-8")
    shell = sw.split("SHELL_FILES = [", 1)[1].split("];", 1)[0]
    assert '"/js/views/health.js"' not in shell
    assert '"/js/lib/health-strip.js"' in shell


def test_every_precached_file_exists():
    """A precached path that no longer exists is a silent 404 in the service worker's install (see the comment on SHELL_FILES)."""
    sw = (WEB / "sw.js").read_text(encoding="utf-8")
    shell = sw.split("SHELL_FILES = [", 1)[1].split("];", 1)[0]
    missing = [p for p in re.findall(r'"(/[^"]*)"', shell) if p != "/" and not (WEB / p.lstrip("/")).exists()]
    assert missing == []


def test_every_hub_string_exists_in_both_languages():
    """Each tile title, group title and summary the hub asks for must be translated, or a tile shows its raw key."""
    source = (WEB / "js" / "views" / "settings.js").read_text(encoding="utf-8")
    used = set(re.findall(r'"(settings\.(?:group|tile|sheet|autoRead)[A-Za-z]*)"', source))
    used |= set(re.findall(r'title: "(settings\.[A-Za-z]+)"', source))
    assert used, "the hub no longer uses any hub string - this test lost its target"
    for lang in ("en", "uk"):
        text = (WEB / "js" / "i18n" / f"{lang}.js").read_text(encoding="utf-8")
        missing = sorted(key for key in used if f'"{key}"' not in text)
        assert missing == [], f"{lang}.js lacks {missing}"


def test_every_auto_read_error_reason_is_translated():
    """The API answers with these reasons (api/routes/auto_read.py); one that is not mapped would show the English backend text in a Ukrainian UI."""
    errors = (WEB / "js" / "lib" / "errors.js").read_text(encoding="utf-8")
    route = (REPO_ROOT / "api" / "routes" / "auto_read.py").read_text(encoding="utf-8")
    reasons = set(re.findall(r'"reason": "([a-z_]+)"', route)) - {"archive_outdated"}
    assert reasons == {"terms_required", "chat_list_unavailable", "chat_not_allowed"}
    for reason in reasons:
        match = re.search(rf'{reason}: "(error\.[A-Za-z]+)"', errors)
        assert match, f"{reason} is not mapped in lib/errors.js"
        for lang in ("en", "uk"):
            assert f'"{match.group(1)}"' in (WEB / "js" / "i18n" / f"{lang}.js").read_text(encoding="utf-8")
