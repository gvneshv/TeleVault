"""
web/js/lib/scroll-hold.js: the view stays put while photos finish loading, and gives way the moment the owner scrolls.

Runs the real module under Node (skipped when Node is absent) against a small fake scroller: listeners are recorded and fired by hand,
and ResizeObserver is replaced by one the test triggers.
What it cannot show is a real layout - that is checked once in a real browser.
"""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
import { holdScroll, HOLD_MAX_MS } from "./scroll-hold.js";

function fake() {
  const listeners = {};
  return {
    children: [{}],
    listeners,
    addEventListener(name, fn) { (listeners[name] ||= new Set()).add(fn); },
    removeEventListener(name, fn) { listeners[name]?.delete(fn); },
    fire(name) { for (const fn of [...(listeners[name] || [])]) fn({}); },
    count() { return Object.values(listeners).reduce((n, set) => n + set.size, 0); },
  };
}
let resize = null;
globalThis.ResizeObserver = class { constructor(fn) { resize = fn; this.live = true; } observe() {} disconnect() { this.live = false; resize = null; } };

const timers = [];
globalThis.setTimeout = (fn, ms) => { timers.push({ fn, ms }); return timers.length; };
globalThis.clearTimeout = () => {};

const out = {};

{ // the content grows: the view is put back each time
  const el = fake(); let n = 0;
  holdScroll(el, () => n++);
  resize(); el.fire("load"); resize();
  out.reapplied = n;
}
{ // the owner takes over with any of the inputs: nothing is put back, and everything is unhooked
  out.takeOver = {};
  for (const name of ["wheel", "touchstart", "keydown", "pointerdown"]) {
    const el = fake(); let n = 0;
    holdScroll(el, () => n++);
    el.fire(name);
    resize?.(); el.fire("load");
    out.takeOver[name] = { applied: n, listenersLeft: el.count() };
  }
}
{ // release() by hand, twice; and the time limit
  const el = fake(); let n = 0;
  const release = holdScroll(el, () => n++);
  release(); release(); el.fire("load");
  out.manual = { applied: n, listenersLeft: el.count() };
  const el2 = fake(); let m = 0;
  holdScroll(el2, () => m++);
  const timer = timers[timers.length - 1];
  timer.fn(); el2.fire("load");
  out.limit = { ms: timer.ms, expected: HOLD_MAX_MS, applied: m, listenersLeft: el2.count() };
}
{ // no ResizeObserver (very old browser): images are still caught through their load event
  const saved = globalThis.ResizeObserver; delete globalThis.ResizeObserver;
  const el = fake(); let n = 0;
  holdScroll(el, () => n++); el.fire("load");
  out.noObserver = n;
  globalThis.ResizeObserver = saved;
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    base = tmp_path_factory.mktemp("scrollhold")
    (base / "scroll-hold.js").write_text((REPO_ROOT / "web" / "js" / "lib" / "scroll-hold.js").read_text(encoding="utf-8"), encoding="utf-8")
    (base / "package.json").write_text('{"type":"module"}', encoding="utf-8")
    (base / "run.mjs").write_text(SCRIPT, encoding="utf-8")
    done = subprocess.run(["node", "run.mjs"], cwd=base, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_view_is_put_back_every_time_the_content_changes_size(result):
    assert result["reapplied"] == 3


@pytest.mark.parametrize("name", ["wheel", "touchstart", "keydown", "pointerdown"])
def test_the_owner_scrolling_ends_the_hold_and_unhooks_everything(result, name):
    assert result["takeOver"][name] == {"applied": 0, "listenersLeft": 0}


def test_releasing_by_hand_is_safe_and_final(result):
    assert result["manual"] == {"applied": 0, "listenersLeft": 0}


def test_the_hold_expires_so_a_stalled_download_cannot_fight_the_reader(result):
    assert result["limit"] == {"ms": 15000, "expected": 15000, "applied": 0, "listenersLeft": 0}


def test_without_a_resize_observer_image_loads_still_hold_the_view(result):
    assert result["noObserver"] == 1