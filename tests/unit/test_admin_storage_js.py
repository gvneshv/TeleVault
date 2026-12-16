"""The admin's Storage card (web/js/lib/admin-storage.js), run under Node in both languages (skipped when Node is absent).

What it cannot show is the layout - checked once in a real browser."""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
globalThis.localStorage = { store: {}, getItem(k) { return this.store[k] ?? null; }, setItem(k, v) { this.store[k] = String(v); } };
const makeElement = () => {
  let escaped = "";
  return {
    set textContent(value) { escaped = String(value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); },
    get innerHTML() { return escaped; },
  };
};
globalThis.document = { addEventListener() {}, dispatchEvent() {}, documentElement: { setAttribute() {} }, querySelectorAll: () => [], getElementById: () => null, createElement: makeElement };
const { renderStorageBody, usageLevel, percentOf } = await import("%(web)s/lib/admin-storage.js");
const data = {
  server: { total_bytes: 100e9, used_bytes: 91e9, free_bytes: 9e9, accounts_files_bytes: 12e9 },
  users: [
    { id: 2, username: "over<b>", is_locked: false, files_bytes: 11e9, database_bytes: 50e6, limit_bytes: 10e9, files_percent: 110 },
    { id: 3, username: "near", is_locked: true, files_bytes: 8.5e9, database_bytes: null, limit_bytes: 10e9, files_percent: 85 },
    { id: 4, username: "fine", is_locked: false, files_bytes: 1e9, database_bytes: 1e6, limit_bytes: 10e9, files_percent: 10 },
  ],
};
localStorage.setItem("televault:lang", "en");
const english = renderStorageBody(data);
localStorage.setItem("televault:lang", "uk");
const ukrainian = renderStorageBody(data);
const levels = [0, 79, 80, 99, 100, 250].map(usageLevel);
const percents = [percentOf(1, 3), percentOf(999, 1000), percentOf(5, 0)];
process.stdout.write(JSON.stringify({ english, ukrainian, levels, percents }));
"""


@pytest.fixture(scope="module")
def out():
    web = (REPO_ROOT / "web" / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_levels_change_at_80_and_100_percent(out):
    assert out["levels"] == ["ok", "ok", "near", "near", "over", "over"]


def test_a_percentage_is_never_rounded_up_to_100(out):
    assert out["percents"] == [33, 99, 0]


def test_a_row_near_or_over_the_limit_says_so_in_words(out):
    accounts = out["english"].split("Accounts, biggest first")[1]
    assert accounts.count("Over the limit") == 1 and accounts.count("Near the limit") == 1  # the 10% account says nothing


def test_the_server_disk_line_has_used_total_and_free(out):
    assert "91 GB used of 100 GB (91%), 9 GB free." in out["english"]
    assert "Disk almost full" in out["english"].split("Accounts, biggest first")[0]  # a 91% full disk is flagged too, in disk words


def test_a_username_is_escaped(out):
    assert "over<b>" not in out["english"] and "over&lt;b&gt;" in out["english"]


def test_an_account_without_an_archive_says_so_and_a_locked_one_is_marked(out):
    assert "No archive" in out["english"] and "Locked" in out["english"]


def test_the_same_card_renders_in_ukrainian(out):
    html = out["ukrainian"]
    assert "Понад ліміт" in html and "Близько до ліміту" in html and "Немає архіву" in html
    assert "{" not in html  # no unfilled placeholder


def test_the_bar_values_stay_inside_0_to_100(out):
    assert 'aria-valuenow="100"' in out["english"] and "width:110%" not in out["english"]


def test_the_new_lib_is_not_precached_but_the_cache_was_bumped():
    sw = (REPO_ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    assert "admin-storage.js" not in sw.split("SHELL_FILES")[-1]
    assert 'CACHE_NAME = "televault-shell-v87"' in sw
