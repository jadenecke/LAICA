"""Performance fixtures (T079): 1,000 synthetic 24 MP JPEG + DNG pairs and a 50,000-item store.

To keep disk use small, every pair is a hard link to one generated 24 MP JPEG and one DNG.
Caches are keyed by path, so every item is still decoded on its own (cold-cache behaviour).
"""

from __future__ import annotations

import os
import platform
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from laica.core.session_store import SessionStore
from tests.helpers.raw_fixtures import ExifInfo, make_dng, write_jpeg

PAIRS = 1000
SIZE_24MP = (6000, 4000)


def _link_or_copy(src: Path, dst: Path) -> None:
    try:
        os.link(src, dst)
    except OSError:
        dst.write_bytes(src.read_bytes())


@pytest.fixture(scope="session")
def big_folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("perf")
    src = base / "src"
    src.mkdir()
    jpg = write_jpeg(src / "master.JPG", *SIZE_24MP, exif=ExifInfo(orientation=1))
    dng = make_dng(src / "master.DNG", *SIZE_24MP, exif=ExifInfo(orientation=1))
    folder = base / "shoot"
    folder.mkdir()
    for i in range(PAIRS):
        _link_or_copy(jpg, folder / f"IMG_{i:04d}.JPG")
        _link_or_copy(dng, folder / f"IMG_{i:04d}.DNG")
    return folder


@pytest.fixture(scope="session")
def big_tree(big_folder: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Feature 012 (SC-001): the same 1,000 pairs spread over 10 subfolders of 100 pairs."""
    folder = tmp_path_factory.mktemp("perftree") / "shoot"
    for i in range(PAIRS):
        sub = folder / f"Card{i // 100 + 1}"
        sub.mkdir(parents=True, exist_ok=True)
        for ext in ("JPG", "DNG"):
            _link_or_copy(big_folder / f"IMG_{i:04d}.{ext}", sub / f"IMG_{i:04d}.{ext}")
    return folder


@pytest.fixture(scope="session")
def seeded_store_path(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A store with 50 earlier sessions × 1,000 items (50,000 rows) with fingerprints."""
    path = tmp_path_factory.mktemp("perfstore") / "sessions.sqlite3"
    SessionStore(path).close()
    conn = sqlite3.connect(path)
    now = datetime.now(UTC).isoformat()
    for s in range(50):
        folder = f"/archive/session-{s:02d}"
        conn.execute("INSERT INTO folder_session(folder_path, opened_at, updated_at) VALUES (?,?,?)",
                     (folder, now, now))
        conn.executemany(
            "INSERT INTO item(folder_path, base_key, mark, fingerprint) VALUES (?,?,?,?)",
            [(folder, f"img_{i:04d}", "KEEP" if i % 3 == 0 else "NONE", f"{s:02d}{i:062d}")
             for i in range(1000)],
        )
    conn.commit()
    conn.close()
    return path


def pytest_report_header(config: pytest.Config) -> str:
    return (f"perf machine: {platform.platform()} · {platform.processor() or platform.machine()} · "
            f"{os.cpu_count()} CPUs · Python {platform.python_version()}")
