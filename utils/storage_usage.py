"""
Disk numbers for the admin's storage overview (GET /api/admin/storage).

Two questions, answered WITHOUT opening anyone's archive:
  - how much do one account's downloaded files take?   -> directory_bytes(media_dir(user_id)): sizes of files on disk, nothing is read from them.
  - how full is the disk the data directory lives on?  -> server_disk(settings.data_dir).

Privacy: only byte counts leave this module.
No file name, chat or message is ever looked at, which is why the admin can be shown this without being able to read anyone's archive.

Why the disk and not the database: the per-account limit is enforced against the sums in the archive (db/queries.py stored_media_bytes()),
which would mean logging in to every account's database from the admin route.
The files themselves are the same bytes (minus the odd half-finished download, which does take disk) and need no such door.
"""

import os
import shutil
from pathlib import Path


# From this share of an account's limit on, the person is told the storage is almost full; at 100 % it is full (files are refused from then on).
ALMOST_FULL_PERCENT = 90


def storage_level(used_bytes: int, limit_bytes: int) -> str | None:
    """'full' at or above the limit, 'almost' from ALMOST_FULL_PERCENT of it, else None.
    A limit of 0 or less means "no limit known": None."""
    if limit_bytes <= 0:
        return None
    if used_bytes >= limit_bytes:
        return "full"
    if used_bytes * 100 >= limit_bytes * ALMOST_FULL_PERCENT:
        return "almost"
    return None


def directory_bytes(path: Path) -> int:
    """
    Total size of every regular file under `path`, in bytes. 0 when the folder does not exist (an account that never downloaded a file).

    Symlinks are neither followed nor counted: a link inside the data directory must not make an admin page add up a file elsewhere (or loop forever).
    A file that vanishes mid-walk (the downloader or a cleanup is running) is skipped rather than failing the whole page.
    """
    total = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def server_disk(path: Path | str) -> dict[str, int]:
    """
    {"total_bytes", "used_bytes", "free_bytes"} of the disk (file system) that holds `path`.

    `path` is the data directory, which may not exist yet on a fresh install: the nearest existing parent lives on the same disk, so ask that one.
    "free" is what an ordinary process may still use (shutil's `free`), which on Linux is slightly less than the raw empty space (blocks reserved for root),
    and that is the number that matters for "will the next download fit".
    The PostgreSQL data directory can sit on another disk (a Docker volume, say); that disk is not measured here.
    """
    probe = Path(path)
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    usage = shutil.disk_usage(probe)
    return {"total_bytes": usage.total, "used_bytes": usage.used, "free_bytes": usage.free}