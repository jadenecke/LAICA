"""No-clobber, verified file moves (feature 003 export, research G11).

Only ``laica.core.export`` may import this module (ruff ``banned-api``,
``tests/unit/test_removal_isolation.py``): together with finalize and the trash backend these are
the only places that move or remove the user's files (constitution Principle III).

* Same volume: on POSIX ``os.link`` then ``os.unlink`` (``link`` never replaces an existing file);
  on Windows ``os.rename`` (refuses an existing target). File systems without hard links
  (FAT/exFAT, some network shares) raise ``LinkUnsupportedError`` and the caller copies instead.
* Other volume (or no hard links): copy to a hidden ``.<name>.laica-part`` file while hashing
  (SHA-256), flush to disk, re-read and compare, give it its final name without replacing
  anything, and only then may the caller remove the source.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
from collections.abc import Callable
from pathlib import Path

PART_SUFFIX = ".laica-part"
CHUNK = 1024 * 1024
_NO_LINK = {errno.EPERM, errno.EXDEV, errno.EMLINK, errno.ENOTSUP, getattr(errno, "EOPNOTSUPP", errno.ENOTSUP),
            errno.ENOSYS, errno.EACCES}


class LinkUnsupportedError(OSError):
    """The file system cannot hard-link here: copy and verify instead."""


class VerifyError(OSError):
    """The copy differs from the source (size or SHA-256)."""


def part_path(dst: Path) -> Path:
    return dst.parent / f".{dst.name}{PART_SUFFIX}"


def _existing_dir(path: Path) -> Path:
    p = path
    while not p.exists() and p != p.parent:
        p = p.parent
    return p


def same_volume(a: Path, b: Path) -> bool:
    """True if ``a`` and the (nearest existing) folder ``b`` are on the same volume."""
    try:
        return os.stat(a).st_dev == os.stat(_existing_dir(b)).st_dev
    except OSError:
        return False


def move_no_clobber(src: Path, dst: Path) -> None:
    """Move within one volume; never replaces ``dst`` (``FileExistsError``)."""
    if os.name == "nt":
        os.rename(src, dst)  # Windows: fails if dst exists
        return
    try:
        os.link(src, dst)  # fails if dst exists
    except FileExistsError:
        raise
    except OSError as exc:
        if exc.errno in _NO_LINK:
            raise LinkUnsupportedError(exc.errno, f"cannot hard-link {src} → {dst}") from exc
        raise
    try:
        os.unlink(src)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(dst)  # undo the link: the file stays only at its source
        raise


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def _rename_no_clobber(part: Path, dst: Path) -> None:
    if os.name == "nt":
        os.rename(part, dst)
        return
    try:
        os.link(part, dst)
    except FileExistsError:
        raise
    except OSError as exc:
        if exc.errno not in _NO_LINK:
            raise
        # No hard links (FAT/exFAT): check, then rename; the window between them is tiny and
        # only this process writes LAICA's part files.
        if dst.exists():
            raise FileExistsError(errno.EEXIST, "target exists", str(dst)) from exc
        os.rename(part, dst)
        return
    os.unlink(part)


def copy_verify(src: Path, dst: Path) -> None:
    """Copy ``src`` to ``dst`` via a hidden part file and verify it; ``src`` is left in place."""
    if dst.exists():
        raise FileExistsError(errno.EEXIST, "target exists", str(dst))
    part = part_path(dst)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(part)  # a leftover of an interrupted export
    try:
        h = hashlib.sha256()
        size = 0
        with open(src, "rb") as fi, open(part, "xb") as fo:
            while chunk := fi.read(CHUNK):
                h.update(chunk)
                fo.write(chunk)
                size += len(chunk)
            fo.flush()
            os.fsync(fo.fileno())
        if os.stat(part).st_size != size or os.stat(src).st_size != size or _hash_file(part) != h.hexdigest():
            raise VerifyError(errno.EIO, f"the copy of {src.name} does not match the original")
        _rename_no_clobber(part, dst)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(part)


def write_new(dst: Path, produce: Callable[[Path], None]) -> None:
    """Feature 017: create ``dst`` from ``produce(part)`` (which writes a hidden part file), never
    over an existing file; a failed or partial file is removed (it is LAICA's own)."""
    if os.path.lexists(dst):
        raise FileExistsError(errno.EEXIST, "target exists", str(dst))
    part = part_path(dst)
    with contextlib.suppress(FileNotFoundError):
        os.unlink(part)  # a leftover of an interrupted export
    try:
        produce(part)
        if not part.is_file() or part.stat().st_size == 0:
            raise OSError(errno.EIO, f"{dst.name} could not be written")
        _rename_no_clobber(part, dst)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(part)


def remove_source(src: Path) -> None:
    """Remove the source after a verified copy."""
    os.unlink(src)


def move(src: Path, dst: Path) -> None:
    """Move one file safely: same volume by link/rename, otherwise copy, verify, remove."""
    if same_volume(src, dst.parent):
        try:
            move_no_clobber(src, dst)
            return
        except LinkUnsupportedError:
            pass
    copy_verify(src, dst)
    try:
        remove_source(src)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(dst)  # keep the photo in one place only: the source
        raise


def cleanup_parts(folder: Path) -> int:
    """Remove ``.laica-part`` leftovers of an interrupted export below ``folder``."""
    count = 0
    if not folder.is_dir():
        return 0
    for p in folder.rglob(f".*{PART_SUFFIX}"):
        with contextlib.suppress(OSError):
            os.unlink(p)
            count += 1
    return count
