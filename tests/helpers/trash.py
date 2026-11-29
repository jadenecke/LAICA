"""A TrashBackend for tests: records calls and never removes anything."""

from __future__ import annotations

from pathlib import Path

from laica.platform.trash import TrashUnavailableError


class RecordingTrash:
    def __init__(self, unavailable: set[str] | None = None, fail: dict[str, OSError] | None = None) -> None:
        self.trashed: list[Path] = []
        self.deleted: list[Path] = []
        self.unavailable = unavailable or set()  # file names whose volume "has no trash"
        self.fail = fail or {}  # file name → error to raise

    def trash(self, path: Path) -> None:
        if path.name in self.fail:
            raise self.fail[path.name]
        if path.name in self.unavailable:
            raise TrashUnavailableError(f"no trash for {path}")
        self.trashed.append(path)

    def delete_permanently(self, path: Path) -> None:
        if path.name in self.fail:
            raise self.fail[path.name]
        self.deleted.append(path)
