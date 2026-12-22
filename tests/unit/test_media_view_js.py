"""
web/js/lib/media-view.js: which box the chat view draws for a message's file, and in which language.

Runs the real module under Node (skipped when Node is absent) with the two modules that need a browser stubbed out:
i18n.js (a translator over the real en.js / uk.js tables) and auth.js (never called by these pure rendering paths).
What it cannot cover is the DOM part - blob fetching, players, lazy loading - which needs a real browser and is checked by hand.
"""

import json
import shutil
import subprocess

import pytest

from tests.conftest import REPO_ROOT

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")

SCRIPT = """
import { renderMediaBlock, formatBytes } from "./lib/media-view.js";
import { setLang } from "./i18n.js";
const cases = JSON.parse(process.argv[2]);
const out = {};
for (const lang of ["en", "uk"]) {
  setLang(lang);
  out[lang] = { boxes: cases.map((m) => renderMediaBlock(m)), sizes: [0, 999, 1500, 12000, 2500000, 3.2e9, -1, null].map(formatBytes), more: [10737418240, 1e10, 999960, 12345678, 104857600].map(formatBytes) };
}
process.stdout.write(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def js_dir(tmp_path_factory):
    """A throw-away copy of the module with browser-only neighbours replaced, so Node can import it."""
    base = tmp_path_factory.mktemp("mediaview")
    lib = base / "lib"
    lib.mkdir()
    web = REPO_ROOT / "web" / "js"
    (lib / "media-view.js").write_text((web / "lib" / "media-view.js").read_text(encoding="utf-8"), encoding="utf-8")
    (lib / "dom.js").write_text(
        'export const escapeHtml = (v) => String(v).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");\n',
        encoding="utf-8",
    )
    (lib / "auth.js").write_text("export async function apiFetch() { throw new Error('not used'); }\n", encoding="utf-8")
    (base / "en.mjs").write_text((web / "i18n" / "en.js").read_text(encoding="utf-8"), encoding="utf-8")
    (base / "uk.mjs").write_text((web / "i18n" / "uk.js").read_text(encoding="utf-8"), encoding="utf-8")
    (base / "i18n.js").write_text(
        'import { en } from "./en.mjs"; import { uk } from "./uk.mjs";\n'
        'let dict = en; export const setLang = (l) => { dict = l === "uk" ? uk : en; };\n'
        "export const t = (k) => dict[k] ?? `MISSING:${k}`;\n",
        encoding="utf-8",
    )
    (base / "package.json").write_text('{"type": "module"}', encoding="utf-8")
    (base / "run.mjs").write_text(SCRIPT, encoding="utf-8")
    return base


def run(js_dir, messages):
    done = subprocess.run(["node", str(js_dir / "run.mjs"), json.dumps(messages)], capture_output=True, text=True, encoding="utf-8", check=True, timeout=60)
    return json.loads(done.stdout)


def msg(kind="photo", status="stored", size=2_500_000, mid: int | str = 12, name=None):
    return {"id": mid, "media_kind": kind, "media_status": status, "media_size": size, "media_name": name}


def test_a_stored_file_gets_a_button_that_names_the_action_and_the_size(js_dir):
    out = run(js_dir, [msg("photo"), msg("video"), msg("voice"), msg("audio"), msg("document")])
    en = out["en"]["boxes"]
    assert 'data-media-id="12"' in en[0] and "Show photo" in en[0] and "2.5 MB" in en[0] and 'data-kind="photo"' in en[0]
    assert "Play video" in en[1] and "Play voice message" in en[2] and "Play audio" in en[3]
    assert "cv-media__open" not in en[4] and "cv-media__save" in en[4]  # a document has its own buttons, see the tests below
    assert "Показати фото" in out["uk"]["boxes"][0] and "2.5 МБ" in out["uk"]["boxes"][0]


def test_a_document_shows_its_name_and_size_with_save_and_a_reason_when_it_cannot_be_opened(js_dir):
    out = run(js_dir, [msg("document", size=48_000, name="Звіт 2026.xlsx")])
    for lang, save, why in (("en", "Save", "Which files can be opened here?"), ("uk", "Зберегти", "Які файли можна відкрити тут?")):
        box = out[lang]["boxes"][0]
        assert "Звіт 2026.xlsx" in box and "48 " in box
        assert f">{save}</button>" in box and "cv-media__view" not in box  # xlsx is never opened inside the app
        assert f'title="{why}"' in box and "cv-media__hint" in box and "MISSING" not in box
        assert 'data-name="Звіт 2026.xlsx"' in box and 'data-kind="document"' in box


@pytest.mark.parametrize("name", ["report.pdf", "NOTES.TXT", "readme.md", "data.csv", "run.log"])
def test_pdf_and_plain_text_can_also_be_opened(js_dir, name):
    box = run(js_dir, [msg("document", name=name)])["en"]["boxes"][0]
    assert "cv-media__view" in box and ">Open</button>" in box
    assert "cv-media__why" in box  # the "?" is on every document: it says which kinds open and why the rest do not


@pytest.mark.parametrize("name", [None, "", "noextension", "page.html", "archive.zip", ".pdf"])
def test_everything_else_can_only_be_saved(js_dir, name):
    box = run(js_dir, [msg("document", name=name)])["en"]["boxes"][0]
    assert "cv-media__view" not in box and "cv-media__save" in box and "cv-media__why" in box


def test_a_document_without_a_name_is_called_file(js_dir):
    out = run(js_dir, [msg("document")])
    assert 'cv-media__filename">File<' in out["en"]["boxes"][0] and 'cv-media__filename">Файл<' in out["uk"]["boxes"][0]


def test_a_hostile_file_name_cannot_inject_markup(js_dir):
    box = run(js_dir, [msg("document", name='"><img src=x onerror=alert(1)>.txt')])["en"]["boxes"][0]
    assert "<img" not in box
    assert 'data-name="&quot;&gt;&lt;img' in box


@pytest.mark.parametrize("status", ["pending", "replaced", "skipped", "too_large", "disk_full", "unavailable", "failed", "removed"])
def test_a_file_that_is_not_stored_says_why_in_both_languages(js_dir, status):
    out = run(js_dir, [msg("video", status, 90_000_000)])
    for lang in ("en", "uk"):
        box = out[lang]["boxes"][0]
        assert "MISSING" not in box
        assert "cv-media--note" in box and "cv-media__open" not in box  # nothing to click: there is no file


def test_an_earlier_versions_file_is_addressed_by_its_history_key(js_dir):
    """Edit history shows files of earlier versions; their ids live in another table, so the box carries "h<id>" (the app then fetches /api/media/history/<id>/file)."""
    out = run(js_dir, [msg("photo", mid="h42"), msg("document", mid="h7", name="a.pdf"), msg("photo", mid=42)])["en"]["boxes"]
    assert 'data-media-id="h42"' in out[0] and 'data-media-id="h7"' in out[1] and 'data-media-id="42"' in out[2]


@pytest.mark.parametrize("hostile", ['h1"><script>', "h", "hx1", "42abc", "-3", "../1"])
def test_a_key_that_is_not_a_plain_id_cannot_reach_the_markup_or_another_route(js_dir, hostile):
    box = run(js_dir, [msg("photo", mid=hostile)])["en"]["boxes"][0]
    assert "<script" not in box and "../" not in box
    assert 'data-media-id="0"' in box


def test_a_replaced_file_reads_as_such_in_both_languages(js_dir):
    out = run(js_dir, [msg("photo", "replaced")])
    assert "replaced before it was saved" in out["en"]["boxes"][0]
    assert "замінено, не встигнувши зберегти" in out["uk"]["boxes"][0]


def test_an_unavailable_file_does_not_show_a_size_and_a_refused_one_does(js_dir):
    out = run(js_dir, [msg("video", "unavailable", 90_000_000), msg("video", "too_large", 90_000_000)])["en"]["boxes"]
    assert "90 MB" not in out[0]
    assert "90 MB" in out[1]


@pytest.mark.parametrize(
    "message",
    [
        {"id": 1, "media_kind": None, "media_status": None, "media_size": None},
        {"id": 1, "media_kind": "photo", "media_status": None, "media_size": None},  # an archive that does not report the state
        {"id": 1, "media_kind": "sticker", "media_status": "stored", "media_size": 5},
        {"id": 1, "media_kind": "photo", "media_status": "banana", "media_size": 5},
    ],
)
def test_no_box_when_nothing_is_known(js_dir, message):
    assert run(js_dir, [message])["en"]["boxes"] == [""]


def test_sizes_are_decimal_and_translated(js_dir):
    out = run(js_dir, [])
    assert out["en"]["sizes"] == ["0 B", "999 B", "1.5 KB", "12 KB", "2.5 MB", "3.2 GB", "", ""]
    assert out["uk"]["sizes"][2] == "1.5 КБ"


def test_sizes_keep_one_decimal_so_a_10_gib_limit_reads_10_7_not_11(js_dir):
    """10 GiB is 10.74 GB.
    Rounding to a whole number from 10 up printed "11 GB" for a limit the owner had typed as 10; now the real figure shows."""
    out = run(js_dir, [])
    assert out["en"]["more"] == ["10.7 GB", "10 GB", "1 MB", "12.3 MB", "104.9 MB"]
    assert out["uk"]["more"][0] == "10.7 ГБ"

NAME_SCRIPT = """
import { generatedBaseName, renderMediaBlock } from "./lib/media-view.js";
const [cases, chat] = JSON.parse(process.argv[2]);
process.stdout.write(JSON.stringify({
  names: cases.map((m) => generatedBaseName(m, chat)),
  box: renderMediaBlock(cases[0], chat),
}));
"""


def run_names(js_dir, messages, chat):
    """generatedBaseName reads the browser's time zone, so it is pinned to UTC here."""
    import os

    (js_dir / "names.mjs").write_text(NAME_SCRIPT, encoding="utf-8")
    done = subprocess.run(
        ["node", str(js_dir / "names.mjs"), json.dumps([messages, chat])],
        capture_output=True, text=True, encoding="utf-8", check=True, timeout=60, env={**os.environ, "TZ": "UTC"},
    )
    return json.loads(done.stdout)


def test_a_file_without_a_name_is_named_after_chat_type_and_time(js_dir):
    voice = {**msg("voice"), "date": "2026-12-01T23:44:12+00:00"}
    out = run_names(js_dir, [voice, {**voice, "media_kind": "audio"}, {**voice, "media_kind": "photo"}, {**voice, "media_kind": "video"}], "Bogdan")
    assert out["names"] == [
        "televault-bogdan-audio_message-011226_234412",
        "televault-bogdan-audio-011226_234412",
        "televault-bogdan-photo-011226_234412",
        "televault-bogdan-video-011226_234412",
    ]
    assert 'data-base="televault-bogdan-audio_message-011226_234412"' in out["box"]


def test_the_chat_part_of_a_generated_name_is_safe_and_never_empty(js_dir):
    base = {**msg("photo"), "date": "2026-01-02T03:04:05+00:00"}
    for chat, expected in (
        ("Богдан Ш.", "televault-богдан_ш-photo-020126_030405"),
        ('../../a/b:"c"*?', "televault-a_b_c-photo-020126_030405"),
        ("😀 !!!", "televault-chat-photo-020126_030405"),
        ("", "televault-chat-photo-020126_030405"),
        ("x" * 80, "televault-" + "x" * 30 + "-photo-020126_030405"),
    ):
        assert run_names(js_dir, [base], chat)["names"] == [expected], chat


def test_a_message_without_a_usable_date_falls_back_to_its_id(js_dir):
    out = run_names(js_dir, [{**msg("photo", mid=77), "date": None}], "Anna")
    assert out["names"] == ["televault-anna-photo-77"]