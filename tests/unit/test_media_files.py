"""utils/media_files.py: deleting downloaded files safely - only this account's `users/<id>/media/<number>`, only what nothing refers to."""

import pytest

from utils.media_files import clean_file_name, content_disposition, remove_media_files, resolve_media_file, sniff_media_type, sweep_orphans
from utils.validation import MEDIA_FILE_NAME_MAX_LENGTH
from utils.worker_paths import media_dir, media_relative_path


def put(user_id: int, name: str, data: bytes = b"x"):
    folder = media_dir(user_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data)
    return folder / name


class TestRemoveMediaFiles:
    def test_removes_the_named_files_and_counts_them(self):
        a, b, keep = put(1, "10"), put(1, "11"), put(1, "12")
        assert remove_media_files(1, [media_relative_path(1, 10), media_relative_path(1, 11)]) == 2
        assert not a.exists() and not b.exists() and keep.exists()

    def test_a_file_that_is_already_gone_is_not_an_error_or_counted(self):
        assert remove_media_files(1, [media_relative_path(1, 999)]) == 0

    @pytest.mark.parametrize(
        "hostile",
        ["../../etc/passwd", "users/1/media/../../x", "users/1/media/12.partial", "users/1/media/abc", "/users/1/media/12", "", "users/1/other/12"],
    )
    def test_anything_but_the_exact_shape_is_ignored(self, hostile):
        victim = put(1, "12")
        assert remove_media_files(1, [hostile]) == 0
        assert victim.exists()

    def test_another_accounts_path_is_never_touched(self):
        theirs, mine = put(2, "5"), put(1, "5")
        assert remove_media_files(1, [media_relative_path(2, 5)]) == 0
        assert theirs.exists()
        assert mine.exists()  # a path that names another account must not be "re-aimed" at this account's folder either

    def test_an_empty_list_does_nothing(self):
        assert remove_media_files(1, []) == 0


class TestSweepOrphans:
    def test_removes_unreferenced_files_and_leftover_partials_only(self):
        kept, orphan, partial, foreign = put(3, "1"), put(3, "2"), put(3, "3.partial"), put(3, "notes.txt")
        assert sweep_orphans(3, {1}) == 2
        assert kept.exists() and foreign.exists()
        assert not orphan.exists() and not partial.exists()

    def test_no_media_folder_is_fine(self):
        assert sweep_orphans(987654, set()) == 0

    def test_another_accounts_folder_is_not_swept(self):
        theirs = put(4, "1")
        sweep_orphans(3, set())
        assert theirs.exists()


class TestResolveMediaFile:
    def test_returns_the_file_of_this_account(self):
        target = put(5, "20")
        assert resolve_media_file(5, media_relative_path(5, 20)) == target

    @pytest.mark.parametrize("bad", [None, "", "../x", "users/5/media/../../x", "users/5/media/20.partial", "users/5/media/abc"])
    def test_wrong_shapes_resolve_to_nothing(self, bad):
        put(5, "20")
        assert resolve_media_file(5, bad) is None

    def test_another_accounts_path_resolves_to_nothing(self):
        put(6, "20")
        assert resolve_media_file(5, media_relative_path(6, 20)) is None

    def test_a_vanished_file_resolves_to_nothing(self):
        assert resolve_media_file(5, media_relative_path(5, 777)) is None


class TestSniffMediaType:
    @pytest.mark.parametrize(
        ("head", "expected", "ext"),
        [
            (b"\xff\xd8\xff\xe0" + b"0" * 12, "image/jpeg", "jpg"),
            (b"\x89PNG\r\n\x1a\n" + b"0" * 8, "image/png", "png"),
            (b"GIF89a" + b"0" * 10, "image/gif", "gif"),
            (b"RIFF\x00\x00\x00\x00WEBP", "image/webp", "webp"),
            (b"RIFF\x00\x00\x00\x00WAVE", "audio/wav", "wav"),
            (b"\x00\x00\x00\x18ftypmp42", "video/mp4", "mp4"),
            (b"\x00\x00\x00\x18ftypM4A ", "audio/mp4", "m4a"),
            (b"\x1a\x45\xdf\xa3" + b"0" * 12, "video/webm", "webm"),
            (b"OggS" + b"0" * 12, "audio/ogg", "ogg"),
            (b"ID3\x03" + b"0" * 12, "audio/mpeg", "mp3"),
            (b"%PDF-1.7" + b"0" * 8, "application/pdf", "pdf"),
        ],
    )
    def test_known_formats_are_inline(self, head, expected, ext):
        path = put(7, "1", head)
        assert sniff_media_type(path, "document") == (expected, ext, True)

    @pytest.mark.parametrize("body", [b"<html><script>alert(1)</script>", b"<svg onload=alert(1)>", b"MZ\x90\x00", b""])
    def test_anything_else_is_a_download(self, body):
        path = put(7, "2", body)
        assert sniff_media_type(path, "photo") == ("application/octet-stream", "bin", False)

    def test_a_missing_file_is_a_download(self):
        assert sniff_media_type(media_dir(7) / "nope", None) == ("application/octet-stream", "bin", False)


class TestSniffingText:
    """Plain text may be shown as text, but only as `text/plain` and only when the bytes really are text."""

    @pytest.mark.parametrize("name, ext", [("notes.txt", "txt"), ("README.MD", "md"), ("table.csv", "csv"), ("run.log", "log")])
    def test_text_with_a_text_name_is_shown_inline_as_plain_text(self, name, ext):
        path = put(7, "10", "Привіт, world\n".encode())
        assert sniff_media_type(path, "document", file_name=name) == ("text/plain; charset=utf-8", ext, True)

    def test_a_text_mime_type_alone_is_enough_and_gives_its_own_extension(self):
        path = put(7, "11", b"# title\n")
        assert sniff_media_type(path, "document", mime_type="text/markdown") == ("text/plain; charset=utf-8", "md", True)
        assert sniff_media_type(path, "document", mime_type="text/csv")[1] == "csv"
        assert sniff_media_type(path, "document", mime_type="text/plain")[1] == "txt"

    @pytest.mark.parametrize("body", [b"<html><script>alert(1)</script></html>", b"<svg onload=alert(1)>"])
    def test_html_is_never_shown_even_when_it_claims_to_be_text(self, body):
        """The claim is the sender's; served as text/plain a browser cannot run it, but a real .html name or text/html type must not even try."""
        path = put(7, "12", body)
        assert sniff_media_type(path, "document", file_name="page.html", mime_type="text/html")[2] is False

    def test_a_binary_file_with_a_text_name_stays_a_download(self):
        path = put(7, "13", b"PK\x03\x04\x00\x00binary")
        assert sniff_media_type(path, "document", file_name="fake.txt", mime_type="text/plain")[2] is False

    def test_invalid_utf8_stays_a_download(self):
        path = put(7, "14", b"caf\xc3( not utf-8")
        assert sniff_media_type(path, "document", file_name="a.txt")[2] is False

    def test_a_multibyte_character_cut_by_the_sample_end_is_still_text(self):
        # One ASCII byte, then two-byte characters: the 8192-byte sample ends in the middle of one of them.
        path = put(7, "15", b"a" + ("я" * 4200).encode())
        assert sniff_media_type(path, "document", file_name="long.txt")[2] is True

    def test_an_unknown_file_without_a_name_gets_the_extension_of_its_mime_type(self):
        path = put(7, "16", b"PK\x03\x04")
        assert sniff_media_type(path, "document", mime_type="application/zip") == ("application/octet-stream", "zip", False)
        assert sniff_media_type(path, "document", mime_type="application/x-weird-\u202e")[1] == "bin"
        assert sniff_media_type(path, "document")[1] == "bin"


class TestCleanFileName:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("report.xlsx", "report.xlsx"),
            ("Звіт за 2026.docx", "Звіт за 2026.docx"),
            ("../../etc/passwd", "passwd"),
            ("C:\\Users\\me\\secret.txt", "secret.txt"),
            ("a\nb\r\x00c.txt", "abc.txt"),
            ("report\u202efdp.exe", "reportfdp.exe"),
            ('we:ird*na?me<>|".txt', "we_ird_na_me____.txt"),
            ("  spaced.txt. . ", "spaced.txt"),
            (".bashrc", ".bashrc"),
        ],
    )
    def test_names_are_made_safe_and_readable(self, raw, expected):
        assert clean_file_name(raw) == expected

    @pytest.mark.parametrize("raw", ["", "   ", "..", "...", "/", "\\", "\u202e", None, 5, b"x.txt"])
    def test_nothing_usable_is_none(self, raw):
        assert clean_file_name(raw) is None

    def test_a_long_name_is_cut_but_keeps_its_extension(self):
        cleaned = clean_file_name("x" * 500 + ".xlsx")
        assert cleaned is not None and len(cleaned) == MEDIA_FILE_NAME_MAX_LENGTH and cleaned.endswith("xxx.xlsx")

    def test_a_long_name_with_an_absurd_extension_is_still_bounded(self):
        cleaned = clean_file_name("a." + "b" * 500)
        assert cleaned is not None and len(cleaned) <= MEDIA_FILE_NAME_MAX_LENGTH

    def test_cleaning_twice_changes_nothing(self):
        once = clean_file_name("x" * 500 + ".xlsx")
        assert clean_file_name(once) == once


class TestContentDisposition:
    def test_a_non_latin_name_travels_percent_encoded_with_an_ascii_fallback(self):
        header = content_disposition("attachment", "Звіт 2026.xlsx")
        assert header == "attachment; filename=\"____ 2026.xlsx\"; filename*=UTF-8\'\'%D0%97%D0%B2%D1%96%D1%82%202026.xlsx"

    def test_the_header_has_no_quote_or_line_break_to_break_out_of(self):
        header = content_disposition("inline", clean_file_name('a"b\r\nSet-Cookie: x=1.txt') or "")
        assert "\n" not in header and "\r" not in header and header.count('"') == 2