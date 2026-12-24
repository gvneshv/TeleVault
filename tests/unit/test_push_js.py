"""The browser side of Web Push, run under Node: the support/status decisions and the key conversion (web/js/lib/push.js),
and the service worker's push and notification-click handlers (web/sw.js) loaded into a sandbox with a fake `self`.

What it cannot show: a real permission prompt, a real push service, or a notification on a real screen - those need a real browser and device."""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

LIB = """
globalThis.localStorage = { store: {}, getItem(k) { return this.store[k] ?? null; }, setItem(k, v) { this.store[k] = String(v); } };
globalThis.window = { addEventListener() {}, matchMedia: () => ({ matches: false, addEventListener() {} }) };
globalThis.document = { addEventListener() {}, dispatchEvent() {}, documentElement: { setAttribute() {} }, querySelectorAll: () => [], getElementById: () => null, querySelector: () => null };
globalThis.location = { hash: "", href: "http://x/", origin: "http://x" };
const { pushSupport, pushStatus, urlBase64ToBytes } = await import("%(web)s/lib/push.js");
const ok = { isSecureContext: true, hasServiceWorker: true, hasPushManager: true, hasNotification: true, isIOS: false, isStandalone: false };
const out = {
  support: {
    ok: pushSupport(ok),
    insecure: pushSupport({ ...ok, isSecureContext: false }),
    noWorker: pushSupport({ ...ok, hasServiceWorker: false }),
    noPush: pushSupport({ ...ok, hasPushManager: false }),
    noNotification: pushSupport({ ...ok, hasNotification: false }),
    iosTab: pushSupport({ ...ok, isIOS: true, hasPushManager: false }),
    iosInstalled: pushSupport({ ...ok, isIOS: true, isStandalone: true }),
    iosInstalledButNoPush: pushSupport({ ...ok, isIOS: true, isStandalone: true, hasPushManager: false }),
    insecureWinsOverMissingApis: pushSupport({ ...ok, isSecureContext: false, hasPushManager: false }),
  },
  status: {
    unsupported: pushStatus("unsupported", "granted", true),
    blocked: pushStatus("ok", "denied", false),
    blockedEvenIfSubscribed: pushStatus("ok", "denied", true),
    off: pushStatus("ok", "default", false),
    grantedButNotSubscribed: pushStatus("ok", "granted", false),
    subscribedButPermissionReset: pushStatus("ok", "default", true),
    on: pushStatus("ok", "granted", true),
  },
  bytes: Array.from(urlBase64ToBytes("AQID_-4")),
  twoPad: Array.from(urlBase64ToBytes("AAE")),
};
process.stdout.write(JSON.stringify(out));
"""

# The service worker is a classic script: run it in a vm context whose `self` records the listeners, then fire fake events at them.
WORKER = """
import vm from "node:vm";
import fs from "node:fs";
const source = fs.readFileSync(new URL("%(sw)s"), "utf8");
const listeners = {};
const shown = [];
const opened = [];
const navigated = [];
let focused = 0;
let clientList = [];
const self = {
  location: { origin: "https://tv.example" },
  addEventListener: (type, fn) => { listeners[type] = fn; },
  skipWaiting() {}, clients: {
    claim() {},
    matchAll: async () => clientList,
    openWindow: async (url) => { opened.push(url); },
  },
  registration: { showNotification: async (title, options) => { shown.push({ title, options }); } },
};
vm.runInNewContext(source, { self, caches: {}, fetch: async () => ({}), URL, console, Promise, location: self.location });

async function fire(type, event) {
  let pending = null;
  event.waitUntil = (p) => { pending = p; };
  listeners[type](event);
  if (pending) await pending;
}
const result = {};

await fire("push", { data: { json: () => ({ title: "TeleVault", body: "3 messages were deleted", tag: "televault-deleted", url: "/#/chats" }) } });
result.normal = shown.pop();
await fire("push", { data: null });
result.noData = shown.pop();
await fire("push", { data: { json: () => { throw new Error("not json"); } } });
result.badJson = shown.pop();
await fire("push", { data: { json: () => ({ title: 5, body: { x: 1 }, tag: 7, url: "https://evil.example/" }) } });
result.wrongTypes = shown.pop();
await fire("push", { data: { json: () => ({ title: "T", body: "b", url: "//evil.example/x" }) } });
result.protocolRelative = shown.pop();

const clicked = (url) => { let closed = false; const n = { data: url === undefined ? undefined : { url }, close() { closed = true; } }; return { notification: n, get closed() { return closed; } }; };

let ev = clicked("/#/chats");
await fire("notificationclick", ev);
result.clickNoWindow = { opened: opened.splice(0), closed: ev.closed };

clientList = [{ url: "https://other.example/", focus: async () => { focused++; }, navigate: async (u) => { navigated.push(u); } },
              { url: "https://tv.example/index.html", focus: async () => { focused++; }, navigate: async (u) => { navigated.push(u); } }];
ev = clicked("/#/chats");
await fire("notificationclick", ev);
result.clickWithWindow = { opened: opened.splice(0), focused, navigated: navigated.splice(0) };

ev = clicked("https://evil.example/");
clientList = [];
await fire("notificationclick", ev);
result.clickEvil = { opened: opened.splice(0) };
ev = clicked(undefined);
await fire("notificationclick", ev);
result.clickNoData = { opened: opened.splice(0) };
process.stdout.write(JSON.stringify(result));
"""


def _run(script: str, **fmt) -> dict:
    done = subprocess.run(["node", "--input-type=module", "-e", script % fmt], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def lib():
    return _run(LIB, web=(REPO_ROOT / "web" / "js").as_uri())


@pytest.fixture(scope="module")
def worker():
    return _run(WORKER, sw=(REPO_ROOT / "web" / "sw.js").as_uri())


class TestSupport:
    def test_a_capable_secure_browser_is_ok(self, lib):
        assert lib["support"]["ok"] == "ok"

    def test_an_insecure_page_is_named_first(self, lib):
        assert lib["support"]["insecure"] == "insecure"
        assert lib["support"]["insecureWinsOverMissingApis"] == "insecure"

    def test_missing_apis_are_unsupported(self, lib):
        assert {lib["support"][k] for k in ("noWorker", "noPush", "noNotification")} == {"unsupported"}

    def test_an_iphone_tab_is_told_to_install_the_app(self, lib):
        assert lib["support"]["iosTab"] == "ios_install"
        assert lib["support"]["iosInstalled"] == "ok"
        assert lib["support"]["iosInstalledButNoPush"] == "unsupported", "an installed iOS app without the Push API (before iOS 16.4) cannot be helped by installing again"


class TestStatus:
    def test_the_card_states(self, lib):
        s = lib["status"]
        assert s["unsupported"] == "unsupported"
        assert s["blocked"] == "blocked" and s["blockedEvenIfSubscribed"] == "blocked"
        assert s["off"] == "off" and s["grantedButNotSubscribed"] == "off"
        assert s["subscribedButPermissionReset"] == "off", "a subscription without permission cannot show anything: the card must offer to turn it on again"
        assert s["on"] == "on"


class TestKeyConversion:
    def test_urlsafe_base64_becomes_bytes_with_and_without_padding(self, lib):
        assert lib["bytes"] == [1, 2, 3, 255, 238]
        assert lib["twoPad"] == [0, 1]


class TestServiceWorker:
    def test_a_push_shows_the_servers_text_and_remembers_where_to_go(self, worker):
        n = worker["normal"]
        assert n["title"] == "TeleVault" and n["options"]["body"] == "3 messages were deleted"
        assert n["options"]["tag"] == "televault-deleted" and n["options"]["renotify"] is True
        assert n["options"]["data"] == {"url": "/#/chats"}
        assert n["options"]["icon"] == "/icons/icon-192.png"

    @pytest.mark.parametrize("key", ["noData", "badJson", "wrongTypes"])
    def test_an_unreadable_push_still_shows_a_notification(self, worker, key):
        """A push that ends without a visible notification is penalised by browsers, so there is always something to show."""
        n = worker[key]
        assert n["title"] == "TeleVault" and n["options"]["body"] == "" and n["options"]["tag"] == "televault"
        assert n["options"]["data"] == {"url": "/"}

    def test_a_link_to_another_site_is_never_followed(self, worker):
        assert worker["protocolRelative"]["options"]["data"] == {"url": "/"}
        assert worker["wrongTypes"]["options"]["data"] == {"url": "/"}

    def test_a_click_without_an_open_window_opens_one_and_closes_the_notification(self, worker):
        assert worker["clickNoWindow"] == {"opened": ["/#/chats"], "closed": True}

    def test_a_click_reuses_our_window_not_another_sites(self, worker):
        c = worker["clickWithWindow"]
        assert c["opened"] == [] and c["focused"] == 1 and c["navigated"] == ["/#/chats"]

    def test_a_click_never_opens_a_foreign_url(self, worker):
        assert worker["clickEvil"]["opened"] == ["/"]
        assert worker["clickNoData"]["opened"] == ["/"]
