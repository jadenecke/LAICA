"""System trash backend (research R9). Used only by ``laica.core.finalize``."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Protocol

from send2trash import send2trash
from send2trash.exceptions import TrashPermissionError


class TrashUnavailableError(OSError):
    """The file's volume has no usable trash (e.g. some removable or network drives)."""


class TrashBackend(Protocol):
    def trash(self, path: Path) -> None: ...

    def delete_permanently(self, path: Path) -> None: ...


class SystemTrash:
    """Moves files to the platform trash (macOS Finder, Windows Recycle Bin, freedesktop)."""

    def trash(self, path: Path) -> None:
        try:
            send2trash(str(path))
        except TrashPermissionError as exc:
            raise TrashUnavailableError(str(exc)) from exc
        except OSError as exc:
            if isinstance(exc, (PermissionError, FileNotFoundError)):
                raise
            if "trash" in str(exc).lower() or "mount point" in str(exc).lower():
                raise TrashUnavailableError(str(exc)) from exc
            raise

    def delete_permanently(self, path: Path) -> None:
        os.remove(path)
