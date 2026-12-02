"""
Deleting downloaded files from the disk, for the rules that remove archived messages (cleanup, "delete this chat", "delete all data").

The database part of a removal (db/queries.py) hands back the stored `file_path` values of the rows it deleted;
the caller passes them here AFTER the database transaction committed.
That order matters: if the process dies between the two steps, the worst case is an unreferenced file (the archiver's start-up sweep removes it, see sweep_orphans) -
never a database row that points at a file that is gone.

Safety: a file_path comes from the database, but nothing outside `users/<this account>/media/<number>` is ever touched -
the exact shape utils.worker_paths.media_relative_path() writes.
Anything else (a corrupted row, a path with "..") is ignored and counted as not removed.
No name, path or content is ever logged, only counts.
"""

import codecs
import logging
import mimetypes
import re
from pathlib import Path
from typing import Iterable
from urllib.parse import quote

from utils.validation import MEDIA_FILE_NAME_MAX_LENGTH
from utils.worker_paths import media_dir

logger = logging.getLogger(__name__)

_RELATIVE_PATH = re.compile(r"^users/(\d+)/media/(\d+)$")
_FINAL_NAME = re.compile(r"^\d+$")
_PARTIAL_NAME = re.compile(r"^\d+\.partial$")


def remove_media_files(user_id: int, relative_paths: Iterable[str]) -> int:
    """
    Delete the given stored files of this account and return how many were actually removed (a file that is already gone is not an error and not counted).
    Never raises: a file that cannot be removed (permissions, in use) is logged by count and left for the start-up sweep.
    """
    removed = 0
    failed = 0
    folder = media_dir(user_id)
    for relative in relative_paths:
        match = _RELATIVE_PATH.match(relative or "")
        if match is None or int(match.group(1)) != int(user_id):
            failed += 1
            continue
        target = folder / match.group(2)
        try:
            target.unlink()
            removed += 1
        except FileNotFoundError:
            pass
        except OSError:
            failed += 1
    if failed:
        logger.warning("%d media file(s) could not be removed now; the archiver's next start will retry.", failed)
    return removed


def sweep_orphans(user_id: int, keep_media_ids: set[int]) -> int:
    """
    Delete files in this account's media folder that no stored row refers to, and leftover `.partial` downloads; return how many.
    `keep_media_ids` = the ids (message_media.id) of the rows with a stored file.

    Only for a moment when no download is running: the downloader calls it once before its first one.
    A file with any other name is left alone (it is not ours).
    Causes of orphans: a crash between commit and delete, a duplicate message dropped while merging a migrated chat, a download cut short.
    """
    folder = media_dir(user_id)
    if not folder.is_dir():
        return 0
    removed = 0
    for entry in folder.iterdir():
        if not entry.is_file():
            continue
        if _FINAL_NAME.match(entry.name):
            orphan = int(entry.name) not in keep_media_ids
        else:
            orphan = bool(_PARTIAL_NAME.match(entry.name))
        if not orphan:
            continue
        try:
            entry.unlink()
            removed += 1
        except OSError:
            pass
    return removed


def resolve_media_file(user_id: int, relative_path: str | None) -> Path | None:
    """
    The file on disk for a stored `file_path`, or None when the value has the wrong shape, names another account, or the file is gone.
    The same strict pattern as remove_media_files(): nothing outside `users/<this account>/media/<number>` is ever returned for serving.
    """
    match = _RELATIVE_PATH.match(relative_path or "")
    if match is None or int(match.group(1)) != int(user_id):
        return None
    target = media_dir(user_id) / match.group(2)
    return target if target.is_file() else None


# What the browser may DISPLAY inline.
# Everything else (documents, unknown formats, anything that could carry script such as HTML or SVG) is served as a plain download,
# so a hostile file archived from a chat can never run in the app's origin.
_INLINE_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "video/mp4": "mp4",
    "video/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/wav": "wav",
    "application/pdf": "pdf",
}


# Plain-text files the browser may show as TEXT (never as a page): by the extension of the original name or by the MIME type Telegram reported.
# Both are only a claim by whoever sent the file, so they are never enough alone: the bytes must also decode as UTF-8 with no NUL byte (_looks_like_text),
# and the response is always `text/plain` + `nosniff`, which a browser cannot run even if the file is really HTML.
# web/js/lib/media-view.js repeats the extensions (to decide whether to offer "Open" before the file is fetched).
TEXT_EXTENSIONS = frozenset({"txt", "md", "csv", "log"})
_TEXT_MIME_TYPES = frozenset({"text/plain", "text/markdown", "text/x-markdown", "text/csv"})

# Characters that must not survive in a name offered for download: control characters (a newline would split a header),
# and the invisible bidirectional overrides that make "report\u202efdp.exe" display as "reportexe.pdf".
# The Windows-forbidden ones are replaced instead, to keep the name readable.
_NAME_REMOVE = re.compile("[\x00-\x1f\x7f\u200e\u200f\u202a-\u202e\u2066-\u2069]")
_NAME_REPLACE = re.compile(r'[<>:"|?*]')
_SAFE_EXTENSION = re.compile(r"^\.[a-z0-9]{1,5}$")


def clean_file_name(name: object) -> str | None:
    """
    A file name from Telegram, made safe to store and to offer as a download name, or None when nothing usable is left.

    Telegram lets the sender choose any text, so this is untrusted: path parts are dropped ("../../x.txt" -> "x.txt"),
    control and bidirectional-override characters are removed, characters Windows forbids become "_", trailing dots and spaces go (Windows drops them silently),
    and the length is capped at MEDIA_FILE_NAME_MAX_LENGTH while keeping the extension.
    Idempotent: cleaning a cleaned name changes nothing, so the API can clean again before serving.
    """
    if not isinstance(name, str):
        return None
    cleaned = name.replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = _NAME_REPLACE.sub("_", _NAME_REMOVE.sub("", cleaned)).strip().rstrip(". ")
    if not cleaned:
        return None
    if len(cleaned) > MEDIA_FILE_NAME_MAX_LENGTH:
        stem, dot, extension = cleaned.rpartition(".")
        extension = (dot + extension)[:20] if dot and len(extension) < 20 else ""
        cleaned = cleaned[: MEDIA_FILE_NAME_MAX_LENGTH - len(extension)].rstrip(". ") + extension
    return cleaned or None


def content_disposition(disposition: str, name: str) -> str:
    """
    A Content-Disposition value that carries `name` intact, whatever alphabet it is in.
    `filename*` (RFC 5987, percent-encoded UTF-8) is what browsers use; the plain `filename` is an ASCII fallback for clients that ignore it.
    `name` must already be clean_file_name()d.
    """
    fallback = re.sub(r"[^A-Za-z0-9._ -]", "_", name)
    return f"{disposition}; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"


def _looks_like_text(path: Path) -> bool:
    """True when the start of the file is UTF-8 text: no NUL byte, and it decodes (a character cut by the end of the sample does not count against it)."""
    try:
        with path.open("rb") as handle:
            sample = handle.read(8192)
    except OSError:
        return False
    if b"\x00" in sample:
        return False
    try:
        codecs.getincrementaldecoder("utf-8")().decode(sample, final=False)
    except UnicodeDecodeError:
        return False
    return True


def _extension_from_mime(mime_type: str | None) -> str | None:
    """The usual extension for a MIME type ("application/vnd.ms-excel" -> "xls"), or None when unknown or odd-looking."""
    guessed = mimetypes.guess_extension(mime_type.split(";")[0].strip()) if mime_type else None
    return guessed[1:] if guessed and _SAFE_EXTENSION.match(guessed) else None


def sniff_media_type(
    path: Path, kind: str | None, *, mime_type: str | None = None, file_name: str | None = None
) -> tuple[str, str, bool]:
    """
    Decide how to serve a stored file: (content_type, filename extension, inline).

    The type of an image, video, audio file or PDF comes from the file's own first bytes, never from a name and never from what the message claimed.
    `inline` is True only for that allow-list and for plain text (see TEXT_EXTENSIONS);
    everything else is served as application/octet-stream to be downloaded, so a hostile file archived from a chat can never run in the app's origin.
    `mime_type` and `file_name` (what Telegram said; both untrusted) only decide whether UTF-8 text may be shown as text,
    and which extension an unrecognised file gets when it has no name of its own: the extension of its MIME type, else `kind`'s fallback ("document" -> "bin").
    """
    try:
        with path.open("rb") as handle:
            head = handle.read(16)
    except OSError:
        head = b""
    detected: str | None = None
    if head.startswith(b"\xff\xd8\xff"):
        detected = "image/jpeg"
    elif head.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = "image/png"
    elif head[:6] in (b"GIF87a", b"GIF89a"):
        detected = "image/gif"
    elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        detected = "image/webp"
    elif head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        detected = "audio/wav"
    elif head[4:8] == b"ftyp":
        # MP4 family: audio-only brands (M4A) are audio, the rest is video (QuickTime "qt  " plays as mp4 in browsers).
        detected = "audio/mp4" if head[8:12] in (b"M4A ", b"M4B ") else "video/mp4"
    elif head.startswith(b"\x1a\x45\xdf\xa3"):
        detected = "video/webm"
    elif head.startswith(b"OggS"):
        detected = "audio/ogg"
    elif head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0):
        detected = "audio/mpeg"
    elif head.startswith(b"%PDF"):
        detected = "application/pdf"
    if detected in _INLINE_TYPES:
        return detected, _INLINE_TYPES[detected], True
    name_extension = (file_name or "").rpartition(".")[2].lower() if "." in (file_name or "") else ""
    claims_text = name_extension in TEXT_EXTENSIONS or (mime_type or "").split(";")[0].strip().lower() in _TEXT_MIME_TYPES
    if claims_text and _looks_like_text(path):
        # The extension of the name when it has a text one; else the MIME type's ("text/markdown" -> "md", so a nameless markdown file is not saved as .txt); else "txt".
        mime_extension = _extension_from_mime(mime_type)
        chosen = name_extension if name_extension in TEXT_EXTENSIONS else (mime_extension if mime_extension in TEXT_EXTENSIONS else "txt")
        return "text/plain; charset=utf-8", chosen, True
    return "application/octet-stream", _extension_from_mime(mime_type) or "bin", False