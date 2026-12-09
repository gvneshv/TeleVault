"""
web/js/lib/file-filter.js: the choice behind the chat view's "File type" dropdown, the request parameters it makes and the markup it draws.

Runs the real module under Node (skipped when Node is absent) with the real English and Ukrainian string tables.
What it cannot cover is the DOM part - opening and closing the menu, focus - which is checked by hand in a browser.
"""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
// escapeHtml() asks the page for an element and reads its escaped innerHTML; a tiny stand-in with the same contract is enough here.
const makeElement = () => {
  let escaped = "";
  return {
    set textContent(value) { escaped = String(value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); },
    get innerHTML() { return escaped; },
  };
};
globalThis.document = { createElement: makeElement };
const lib = await import("%(web)s/lib/file-filter.js");
const { en } = await import("%(web)s/i18n/en.js");
const { uk } = await import("%(web)s/i18n/uk.js");
const translator = (table) => (key) => table[key] ?? `MISSING:${key}`;
const params = (selected) => { const p = new URLSearchParams(); lib.addFileKindParams(p, selected); return p.toString(); };

const original = ["video"];
const toggled = lib.toggleFileKind(original, "photo");
const out = {
  kinds: lib.FILE_KINDS,
  addInOrder: lib.toggleFileKind(["document"], "photo"),
  addMiddle: lib.toggleFileKind(["photo", "audio"], "video"),
  remove: lib.toggleFileKind(["photo", "video"], "photo"),
  removeLast: lib.toggleFileKind(["photo"], "photo"),
  unknown: lib.toggleFileKind(["photo"], "gif"),
  untouched: [original, toggled],
  paramsNone: params([]),
  paramsTwo: params(["video", "photo"]),
  paramsUnknown: params(["photo", "gif"]),
  describe: { en: lib.describeFileKinds(["video", "photo"], translator(en)), uk: lib.describeFileKinds(["video", "photo"], translator(uk)) },
  renderNone: lib.renderFileFilter([], translator(en)),
  renderTwo: lib.renderFileFilter(["photo", "voice"], translator(en)),
  renderUk: lib.renderFileFilter([], translator(uk)),
  keys: {
    en: Object.fromEntries(["cv.files.label", ...lib.FILE_KINDS.map((k) => `cv.files.${k}`), "cv.filterFile", "cv.filterFileAlso"].map((k) => [k, en[k] ?? null])),
    uk: Object.fromEntries(["cv.files.label", ...lib.FILE_KINDS.map((k) => `cv.files.${k}`), "cv.filterFile", "cv.filterFileAlso"].map((k) => [k, uk[k] ?? null])),
  },
};
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def out():
    web = (REPO_ROOT / "web" / "js").as_uri()
    done = subprocess.run(["node", "--input-type=module", "-e", SCRIPT % {"web": web}], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_kinds_are_the_ones_the_archive_stores(out):
    from db.queries import MEDIA_KINDS

    assert out["kinds"] == list(MEDIA_KINDS)


class TestChoice:
    def test_ticking_keeps_the_menu_order(self, out):
        assert out["addInOrder"] == ["photo", "document"]
        assert out["addMiddle"] == ["photo", "video", "audio"]

    def test_unticking_removes_only_that_kind(self, out):
        assert out["remove"] == ["video"]
        assert out["removeLast"] == []

    def test_an_unknown_kind_changes_nothing(self, out):
        assert out["unknown"] == ["photo"]

    def test_the_old_choice_is_not_modified(self, out):
        assert out["untouched"] == [["video"], ["photo", "video"]]


class TestRequestParameters:
    def test_no_choice_adds_nothing(self, out):
        assert out["paramsNone"] == ""

    def test_one_parameter_per_kind_in_menu_order(self, out):
        assert out["paramsTwo"] == "media=photo&media=video"

    def test_a_kind_the_server_would_refuse_is_never_sent(self, out):
        assert out["paramsUnknown"] == "media=photo"


class TestWords:
    def test_the_banner_lists_the_kinds_in_each_language(self, out):
        assert out["describe"]["en"] == "Photos, Videos"
        assert out["describe"]["uk"] == "Фото, Відео"

    def test_every_text_exists_in_both_languages_and_the_banner_ones_take_the_kinds(self, out):
        for lang in ("en", "uk"):
            assert all(out["keys"][lang].values()), out["keys"][lang]
        for key in ("cv.filterFile", "cv.filterFileAlso"):
            assert "{types}" in out["keys"]["en"][key] and "{types}" in out["keys"]["uk"][key]


class TestMarkup:
    def test_nothing_ticked_shows_no_count_and_a_closed_menu(self, out):
        html = out["renderNone"]
        assert "checked" not in html and "cv-files__btn--on" not in html
        assert 'id="cv-files-count" hidden' in html
        assert 'aria-expanded="false"' in html and 'id="cv-files-menu"' in html and "hidden>" in html

    def test_ticked_kinds_are_checked_and_counted(self, out):
        html = out["renderTwo"]
        assert html.count(" checked") == 2
        assert 'value="photo" checked' in html and 'value="voice" checked' in html and 'value="video" checked' not in html
        assert 'class="cv-files__count" id="cv-files-count">2<' in html
        assert "cv-files__btn--on" in html

    def test_it_offers_every_kind_in_the_app_language(self, out):
        for kind in out["kinds"]:
            assert f'value="{kind}"' in out["renderNone"]
        assert "Voice messages" in out["renderNone"] and "Голосові повідомлення" in out["renderUk"]