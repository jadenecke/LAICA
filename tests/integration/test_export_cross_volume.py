"""Export to another volume (feature 003, T044): copy, verify, remove — opt-in.

Runs only when ``LAICA_SECOND_VOLUME`` names a writable folder on a different volume than the
temporary directory (e.g. a USB stick); skipped otherwise.
"""

from __future__ import annotations

import os
import shutil
from datetime import date
from pathlib import Path

import pytest

from laica.core.export import ExportConfirmation, execute, plan_export
from laica.core.grouping import Grouping
from laica.core.models import Group, GroupOrigin, Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import hash_tree, touch_files

SECOND = os.environ.get("LAICA_SECOND_VOLUME")


@pytest.mark.skipif(not SECOND, reason="set LAICA_SECOND_VOLUME to a folder on another volume")
def test_cross_volume_export(tmp_path: Path) -> None:
    other = Path(SECOND or "")
    assert other.is_dir()
    assert os.stat(other).st_dev != os.stat(tmp_path).st_dev, "LAICA_SECOND_VOLUME is on the same volume"
    folder = tmp_path / "shoot"
    touch_files(folder, ["a.JPG", "a.CR3", "a.xmp", "b.JPG"], size=4 * 1024 * 1024)
    store = SessionStore(tmp_path / "s.sqlite3")
    session = store.open(folder, scan_folder(folder))
    for it in session.items:
        it.mark = Mark.KEEP
    grouping = Grouping([Group("g", "/f", "Cross volume", GroupOrigin.USER, ("a", "b"), date(2026, 6, 1))],
                        session.items)
    before = hash_tree(folder)
    target = other / f"laica-export-test-{os.getpid()}"
    try:
        plan = plan_export(session, grouping, target)
        result = execute(plan, ExportConfirmation.from_user(plan))
        assert sorted(result.moved_keys) == ["a", "b"]
        after = hash_tree(target / "Cross volume")
        assert after == before
        assert not any(folder.iterdir())
        assert not list(target.rglob("*.laica-part"))
    finally:
        shutil.rmtree(target, ignore_errors=True)
        store.close()
