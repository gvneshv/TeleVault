"""
web/js/lib/curve-loader.js: the maths and the markup of the animated mark in Settings -> Files.

Runs the real module under Node (skipped when Node is absent).
The module only touches the DOM inside functions the page calls, so importing it needs no browser;
what cannot be covered here - that it actually animates, and stops when its element goes away - is checked by hand.
"""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
import { curvePoint, detailAt, curveLoaderMarkup } from "./curve-loader.js";
const grid = Array.from({ length: 200 }, (_, i) => i * 37);
const details = grid.map(detailAt);
const points = Array.from({ length: 101 }, (_, i) => curvePoint(i / 100, 1));
process.stdout.write(JSON.stringify({
  start: curvePoint(0, 1),
  closed: [curvePoint(0, 0.7), curvePoint(1, 0.7)],
  minDetail: Math.min(...details),
  maxDetail: Math.max(...details),
  xs: [Math.min(...points.map((p) => p.x)), Math.max(...points.map((p) => p.x))],
  ys: [Math.min(...points.map((p) => p.y)), Math.max(...points.map((p) => p.y))],
  markup: curveLoaderMarkup('Saving "files" <now> & more'),
}));
"""


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    base = tmp_path_factory.mktemp("curveloader")
    src = REPO_ROOT / "web" / "js" / "lib" / "curve-loader.js"
    (base / "curve-loader.js").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    (base / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    (base / "run.mjs").write_text(SCRIPT, encoding="utf-8")
    done = subprocess.run(["node", str(base / "run.mjs")], capture_output=True, text=True, encoding="utf-8", check=True, timeout=60)
    return json.loads(done.stdout)


def test_the_curve_starts_where_the_original_does(result):
    # x = 7 cos 0 - 3 cos 0 = 4 (full detail), scaled by 3.9 around the centre of the 100x100 box.
    assert result["start"] == pytest.approx({"x": 50 + 4 * 3.9, "y": 50.0})


def test_the_curve_is_a_closed_loop(result):
    first, last = result["closed"]
    assert first["x"] == pytest.approx(last["x"]) and first["y"] == pytest.approx(last["y"])


def test_the_breathing_stays_in_its_range(result):
    assert 0.52 - 1e-9 <= result["minDetail"] and result["maxDetail"] <= 1.0 + 1e-9
    assert result["maxDetail"] - result["minDetail"] > 0.4  # it does move


def test_the_curve_stays_inside_the_box_so_nothing_is_cut_off(result):
    # Reach is at most (7 + 3) * 3.9 = 39 from the centre.
    assert result["xs"][0] >= 11 - 1e-9 and result["xs"][1] <= 89 + 1e-9
    assert result["ys"][0] >= 11 - 1e-9 and result["ys"][1] <= 89 + 1e-9


def test_the_label_cannot_break_out_of_the_attribute(result):
    markup = result["markup"]
    assert 'aria-label="Saving &quot;files&quot; &lt;now&gt; &amp; more"' in markup
    assert 'role="img"' in markup and "data-curve-loader" in markup
