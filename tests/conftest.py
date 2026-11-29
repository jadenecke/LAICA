"""Shared fixtures. pytest runs with --disable-socket (constitution Principle I)."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

# Keep every test away from the real per-user directories.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True)
def _isolated_app_dirs(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path_factory.mktemp("appdirs")
    monkeypatch.setenv("LAICA_DATA_DIR", str(base / "data"))
    monkeypatch.setenv("LAICA_CACHE_DIR", str(base / "cache"))


@pytest.fixture
def photo_dir(tmp_path: Path) -> Path:
    d = tmp_path / "shoot"
    d.mkdir()
    return d


@pytest.fixture
def store(tmp_path: Path) -> Iterator[object]:
    from laica.core.session_store import SessionStore

    s = SessionStore(tmp_path / "sessions.sqlite3")
    yield s
    s.close()
