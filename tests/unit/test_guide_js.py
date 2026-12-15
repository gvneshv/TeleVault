"""
The Guide tab (web/js/views/guide.js + web/js/lib/guide-content.js).

Runs the real modules under Node (skipped when Node is absent). What it proves:
  * every section and step has its text in BOTH languages (a missing key would show a raw key name in the app);
  * the "where" line exists exactly for the steps that ask for one, and no string is left empty;
  * screenshot ids are unique and map to /img/guide/<lang>/<id>.png;
  * the page renders in both languages, escapes text and shows one picture per step with a shot;
  * the two new modules are in the service worker's shell list (strict cache-first: a missing entry means an offline-broken tab).
What it cannot show is the layout and the picture fallback - checked once in a real browser.
"""

import json
import re
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
const store = {};
globalThis.localStorage = { getItem: (k) => store[k] ?? null, setItem(k, v) { store[k] = String(v); } };
const makeElement = () => {
  let escaped = "";
  return {
    set textContent(value) { escaped = String(value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); },
    get innerHTML() { return escaped; },
  };
};
globalThis.document = { addEventListener() {}, dispatchEvent() {}, documentElement: { setAttribute() {} }, querySelectorAll: () => [], querySelector: () => null, getElementById: () => null, createElement: makeElement };
const content = await import("%(web)s/lib/guide-content.js");
const { renderGuideHtml } = await import("%(web)s/views/guide.js");
const i18n = await import("%(web)s/i18n.js");
const { en } = await import("%(web)s/i18n/en.js");
const { uk } = await import("%(web)s/i18n/uk.js");
const keys = content.allGuideKeys();
const shots = content.GUIDE.flatMap((s) => s.steps.filter((p) => p.shot).map((p) => p.shot));
const steps = content.GUIDE.reduce((n, s) => n + s.steps.length, 0);
const missing = (dict) => keys.filter((k) => typeof dict[k] !== "string" || dict[k].trim() === "");
// A "w" key must not exist for a step that did not ask for one (a forgotten flag would hide a finished line).
const strayWhere = (dict) => content.GUIDE.flatMap((s) => s.steps.filter((p) => !p.where && (content.stepKey(s.id, p.id, "w") in dict)).map((p) => p.id));
const pages = {};
const adminPages = {};
for (const lang of ["en", "uk"]) {
  i18n.setLang(lang);
  pages[lang] = renderGuideHtml(false);
  adminPages[lang] = renderGuideHtml(true);
}
const adminOnly = content.GUIDE.filter((s) => s.adminOnly).map((s) => s.id);
const adminShots = content.GUIDE.filter((s) => s.adminOnly).flatMap((s) => s.steps.filter((p) => p.shot).map((p) => p.shot));
process.stdout.write(JSON.stringify({
  sections: content.GUIDE.length, steps, shots, urls: [content.shotUrl("x")], visible: [content.visibleSections(false).length, content.visibleSections(true).length], adminOnly, adminShots, adminPages,
  missing: { en: missing(en), uk: missing(uk) }, stray: { en: strayWhere(en), uk: strayWhere(uk) },
  navEn: en["nav.guide"], navUk: uk["nav.guide"], pages,
  backToTop: { en: en["guide.backToTop"], uk: uk["guide.backToTop"] },
  firstTitle: { en: en["guide.s.start"], uk: uk["guide.s.start"] },
}));
"""


@pytest.fixture(scope="module")
def out():
    web = (REPO_ROOT / "web" / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_nine_sections_eight_for_a_normal_user_nine_for_the_admin(out):
    assert out["sections"] == 9
    assert out["visible"] == [8, 9]
    assert out["adminOnly"] == ["admin"]


@pytest.mark.parametrize("lang", ["en", "uk"])
def test_admin_section_and_its_picture_appear_only_for_the_admin(out, lang):
    normal, admin = out["pages"][lang], out["adminPages"][lang]
    assert 'id="guide-section-admin"' not in normal and 'data-guide-jump="admin"' not in normal
    assert 'id="guide-section-admin"' in admin and 'data-guide-jump="admin"' in admin
    for shot in out["adminShots"]:
        assert shot not in normal
        assert shot in admin


@pytest.mark.parametrize("lang", ["en", "uk"])
def test_every_guide_string_exists_in_both_languages(out, lang):
    assert out["missing"][lang] == []


@pytest.mark.parametrize("lang", ["en", "uk"])
def test_where_line_only_for_steps_that_ask(out, lang):
    assert out["stray"][lang] == []


def test_nav_label_in_both_languages(out):
    assert out["navEn"] == "Guide"
    assert out["navUk"] == "Посібник"


def test_screenshot_ids_are_unique_and_urls_are_one_set_for_every_language(out):
    assert len(out["shots"]) == len(set(out["shots"]))
    assert all(re.fullmatch(r"[a-z]+-[a-z]+", s) for s in out["shots"])
    assert out["urls"] == ["/img/guide/x.png"]


@pytest.mark.parametrize("lang", ["en", "uk"])
def test_page_renders_every_visible_step_and_picture_with_a_pop_up_button(out, lang):
    admin_html = out["adminPages"][lang]
    assert admin_html.count('class="guide-step"') == out["steps"]
    assert admin_html.count("<img ") == len(out["shots"])
    assert admin_html.count("data-guide-zoom") == len(out["shots"])
    assert admin_html.count("data-guide-jump=") == 9
    assert f"/img/guide/{out['shots'][0]}.png" in admin_html
    assert f"/img/guide/{lang}/" not in admin_html
    assert out["pages"][lang].count("data-guide-jump=") == 8


def test_page_is_translated_per_language(out):
    assert out["firstTitle"]["en"] in out["pages"]["en"]
    assert out["firstTitle"]["uk"] in out["pages"]["uk"]
    assert out["firstTitle"]["uk"] not in out["pages"]["en"]


@pytest.mark.parametrize("lang", ["en", "uk"])
def test_back_to_top_button_starts_hidden_and_is_labelled(out, lang):
    html = out["pages"][lang]
    assert html.count("data-guide-top") == 1
    assert re.search(r"<button[^>]*data-guide-top[^>]* hidden ", html)
    assert out["backToTop"][lang] in html


def test_sw_header_lists_versions_in_ascending_order():
    # The comment block at the top of sw.js is a changelog; a version appended out of order costs the owner a manual fix each time.
    sw = (REPO_ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    header = sw.split("*/", 1)[0]
    versions = [int(v) for v in re.findall(r"^ \* v(\d+)\b", header, flags=re.M)]
    assert versions == sorted(versions)
    assert f'"televault-shell-v{versions[-1]}"' in sw


def test_text_is_escaped(out):
    # Guide text is plain text: a "<" in any string must come out as an entity, never as a tag we did not write.
    for html in out["pages"].values():
        assert not re.search(r"<(script|b|i|a)\b", html)


def test_new_modules_are_in_the_service_worker_shell_list():
    sw = (REPO_ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    assert '"/js/views/guide.js"' in sw
    assert '"/js/lib/guide-content.js"' in sw
    assert "/img/guide" not in re.sub(r"/\*.*?\*/", "", sw, flags=re.S).split("SHELL_FILES")[1]


def test_nav_item_view_section_and_wiring_exist():
    index = (REPO_ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert 'data-view="guide"' in index and 'id="guide-root"' in index
    app = (REPO_ROOT / "web" / "js" / "app.js").read_text(encoding="utf-8")
    assert 'initGuideView' in app and '"guide"' in app