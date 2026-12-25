"""Source-level guards for small pieces of UI wiring that no pure-function test reaches.

Each one pins down a behaviour the owner actually hit, so a refactor cannot silently drop it again:
  - admin.js really handles the Storage "Remove files" button and refreshes Storage after a user action
  - "Mark all read" closes the notes pop-up;
  - a reload on the Admin tab comes back to it (the tab is added late, so it needs its own restore step).

They read the JavaScript as text; the behaviour itself was checked in a real browser (see CHANGELOG).
"""

import re

from tests.conftest import REPO_ROOT

WEB = REPO_ROOT / "web" / "js"


def _src(*parts: str) -> str:
    return (WEB.joinpath(*parts)).read_text(encoding="utf-8")


def _function_body(source: str, signature: str) -> str:
    """Text from `signature` to the next top-level `function`/end: enough for 'does this function call X'."""
    start = source.index(signature)
    nxt = re.search(r"\n(?:async )?function ", source[start + len(signature):])
    return source[start : start + len(signature) + (nxt.start() if nxt else len(source))]


class TestAdminStorageWiring:
    def test_the_remove_files_button_is_handled_and_refreshes_both_cards(self):
        admin = _src("views", "admin.js")
        assert "[data-wipe-files]" in admin, "the Storage card's button has no click handler"
        body = _function_body(admin, "async function handleWipeFiles(")
        assert "loadStorage(" in body and "loadUsers(" in body

    def test_a_lock_unlock_or_delete_refreshes_the_storage_card_too(self):
        body = _function_body(_src("views", "admin.js"), "async function handleUserAction(")
        assert "loadStorage(" in body, "the Storage badge would stay stale until a reload"


class TestNotesPopup:
    def test_mark_all_read_closes_the_panel(self):
        alerts = _src("lib", "alerts.js")
        branch = alerts[alerts.index('closest(\'[data-notes-action="mark-all"]\')') :]
        branch = branch[: branch.index("return;")]
        assert "markAllRead()" in branch and "closePanel()" in branch


class TestReloadKeepsTheTab:
    def test_the_start_up_default_does_not_overwrite_the_remembered_tab(self):
        """The first version stored "chats" (the automatic default) before reading the tab that was open: every reload landed on Chats."""
        app = _src("app.js")
        assert 'showView("chats", { remember: false })' in app
        assert "if (remember) rememberView(viewName)" in app


    def test_a_reload_on_the_admin_tab_comes_back_to_it(self):
        app = _src("app.js")
        assert "adminWasOpen()" in app and "adminRestorePending" in app
        assert re.search(r"if \(adminRestorePending\) showView\(\"admin\"\)", app)

class TestPushAddressStaysOutOfUrls:
    def test_the_browser_sends_the_device_address_in_the_body(self):
        body = _function_body(_src("lib", "push.js"), "export async function disablePush(")
        assert "encodeURIComponent" not in body and "/api/push/unsubscribe" in body
