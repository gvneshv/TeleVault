"""The admin's Storage card (web/js/lib/admin-storage.js), run under Node in both languages (skipped when Node is absent).

What it cannot show is the layout - checked once in a real browser."""

import json
import re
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
const GIB = 1024 ** 3;
const users = [
  { id: 2, username: "over<b>", is_locked: false, is_admin: false, has_archive: true, files_bytes: 11e9, database_bytes: 50e6, limit_bytes: 10 * GIB, limit_is_custom: false, files_percent: 110 },
  { id: 3, username: "near", is_locked: true, is_admin: false, has_archive: false, files_bytes: 8.5e9, database_bytes: null, limit_bytes: 10 * GIB, limit_is_custom: true, files_percent: 85 },
  { id: 5, username: "boss", is_locked: false, is_admin: true, has_archive: true, files_bytes: 2e9, database_bytes: 2e6, limit_bytes: 10 * GIB, limit_is_custom: false, files_percent: 20 },
  { id: 4, username: "fine", is_locked: false, is_admin: false, has_archive: true, files_bytes: 1e9, database_bytes: 1e6, limit_bytes: 10 * GIB, limit_is_custom: false, files_percent: 10 },
];
const server = { total_bytes: 100e9, used_bytes: 91e9, free_bytes: 9e9, accounts_files_bytes: 12e9, databases_bytes: 1e9, budget_bytes: null };
const data = { server, default_limit_bytes: 10 * GIB, users };
const budgeted = { ...data, server: { ...server, budget_bytes: 20e9 } };
localStorage.setItem("televault:lang", "en");
const english = renderStorageBody(data);
const withBudget = renderStorageBody(budgeted);
const editingCustom = renderStorageBody(data, { editingId: 3 });
const editingDefault = renderStorageBody(data, { editingId: 2, busyId: 2 });
const wiping = renderStorageBody(data, { wipeBusyId: 4 });
localStorage.setItem("televault:lang", "uk");
const ukrainian = renderStorageBody(data, { editingId: 3 });
const levels = [0, 79, 80, 99, 100, 250].map(usageLevel);
const percents = [percentOf(1, 3), percentOf(999, 1000), percentOf(5, 0)];
process.stdout.write(JSON.stringify({ english, withBudget, editingCustom, editingDefault, wiping, ukrainian, levels, percents }));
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


def test_without_a_budget_the_share_is_measured_against_the_whole_disk(out):
    html = out["english"]
    assert "13 GB used of the whole 100 GB disk (13%)." in html  # files 12 GB + databases 1 GB, not the disk's own 91 GB
    assert "Downloaded files 12 GB · archive databases and control database 1 GB." in html


def test_with_a_budget_the_share_is_measured_against_it(out):
    assert "13 GB used of the 20 GB budget (65%)." in out["withBudget"]
    assert "whole 100 GB disk" not in out["withBudget"]


def test_the_whole_disk_has_its_own_line_and_warning(out):
    html = out["english"]
    assert "91 GB used of 100 GB (91%), 9 GB free." in html
    assert "Disk almost full" in html and "counts everything on it" in html


def test_a_username_is_escaped(out):
    assert "over<b>" not in out["english"] and "over&lt;b&gt;" in out["english"]


def test_an_account_without_an_archive_says_so_and_a_locked_one_is_marked(out):
    assert "No archive" in out["english"] and "Locked" in out["english"]


def test_every_row_offers_to_change_the_limit_and_a_custom_one_is_badged(out):
    accounts = out["english"].split("Accounts, biggest first")[1]
    assert accounts.count("data-limit-edit=") == 4
    assert accounts.count("Custom limit") == 1


def test_the_editor_opens_for_one_account_with_its_limit_in_whole_gb(out):
    html = out["editingCustom"]
    assert html.count("data-limit-form=") == 1 and 'data-limit-form="3"' in html
    assert 'value="10"' in html  # 10 GiB = what MEDIA_ACCOUNT_LIMIT_GB=10 means; the editor uses that unit, the page shows decimal GB
    assert "data-limit-reset=" in html  # a custom limit can be put back on the default
    assert 'data-limit-edit="3"' not in html  # its own button is replaced by the editor


def test_the_editor_of_an_account_on_the_default_has_no_reset_and_disables_while_saving(out):
    html = out["editingDefault"]
    assert "data-limit-reset=" not in html
    assert html.count(" disabled") >= 3


def test_the_same_card_renders_in_ukrainian(out):
    html = out["ukrainian"]
    assert "Понад ліміт" in html and "Близько до ліміту" in html and "Немає архіву" in html
    assert "{" not in html  # no unfilled placeholder


def test_the_bar_values_stay_inside_0_to_100(out):
    assert 'aria-valuenow="100"' in out["english"] and "width:110%" not in out["english"]


def test_the_new_lib_is_not_precached_but_the_cache_was_bumped():
    sw = (REPO_ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    assert "admin-storage.js" not in sw.split("SHELL_FILES")[-1]
    # "at least v88": later shell changes bump it again, and this test must not pin the current number.
    match = re.search(r'CACHE_NAME = "televault-shell-v(\d+)"', sw)
    assert match and int(match.group(1)) >= 88


def test_the_admin_lists_are_small_pages_in_two_columns():
    source = (REPO_ROOT / "web" / "js" / "views" / "admin.js").read_text(encoding="utf-8")
    assert "USERS_PAGE_SIZE = 4" in source and "INVITES_PAGE_SIZE = 4" in source
    assert source.count('class="admin-col"') == 2
    css = (REPO_ROOT / "web" / "css" / "base.css").read_text(encoding="utf-8")
    assert ".admin-col {\n  display: contents;" in css


def test_the_editor_bounds_match_the_servers():
    from utils.validation import MEDIA_LIMIT_MAX_GB, MEDIA_LIMIT_MIN_GB

    source = (REPO_ROOT / "web" / "js" / "lib" / "admin-storage.js").read_text(encoding="utf-8")
    assert f"LIMIT_MIN_GB = {MEDIA_LIMIT_MIN_GB};" in source and f"LIMIT_MAX_GB = {MEDIA_LIMIT_MAX_GB};" in source


def test_only_accounts_with_an_archive_offer_removing_files(out):
    accounts = out["english"].split("Accounts, biggest first")[1]
    assert accounts.count("data-wipe-files=") == 2  # "near" has no archive and "boss" is an admin: neither is offered the button
    assert 'data-wipe-files="3"' not in accounts and 'data-wipe-files="2"' in accounts and 'data-wipe-files="4"' in accounts


def test_an_admin_account_never_gets_the_wipe_button(out):
    """The server refuses it (400) for the caller's own account and for other admins, so a button there did nothing useful."""
    rows = out["english"].split('<li class="admin-storage-row ')
    boss = next(chunk for chunk in rows if ">boss<" in chunk)
    assert "data-wipe-files" not in boss and "data-limit-edit" in boss, "the limit can still be changed"


def test_the_wipe_button_carries_the_escaped_username_for_the_typed_confirmation(out):
    assert 'data-username="over&lt;b&gt;"' in out["english"]


def test_the_wipe_button_is_disabled_only_for_the_account_being_wiped(out):
    html = out["wiping"].split("Accounts, biggest first")[1]
    row4 = html.split('data-wipe-files="4"')[1].split("</button>")[0]
    row2 = html.split('data-wipe-files="2"')[1].split("</button>")[0]
    assert "disabled" in row4 and "disabled" not in row2


def test_the_wipe_button_is_translated(out):
    assert "Remove files" in out["english"] and "Видалити файли" in out["ukrainian"]
