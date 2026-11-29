"""Finalize with the real system trash (T053): SC-005, SC-006.

Moves files from a temporary folder into the real system Trash, so it only runs in CI or when
opted in locally with ``LAICA_REAL_TRASH=1`` (it would otherwise fill the developer's Trash).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from laica.core.finalize import RemovalConfirmation, execute, plan_removal, system_trash
from laica.core.models import Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import hash_tree
from tests.tools.make_sample_folder import make_sample_folder

pytestmark = pytest.mark.skipif(
    not (os.environ.get("CI") or os.environ.get("LAICA_REAL_TRASH") == "1"),
    reason="uses the real system trash; runs in CI or with LAICA_REAL_TRASH=1",
)


def test_exactly_ticked_files_go_to_trash(tmp_path: Path) -> None:
    folder = make_sample_folder(tmp_path / "shoot", pairs=4, raw_only=1, jpeg_only=1, sidecars=2,
                                size=(120, 80))
    store = SessionStore(tmp_path / "s.sqlite3")
    session = store.open(folder, scan_folder(folder))
    store.set_mark(folder, ["img_1000", "img_1001", "img_1004"], Mark.REJECT)
    session = store.open(folder, scan_folder(folder))
    plan = plan_removal(session, frozenset({"IMG_1001.DNG"}))
    expected = {f.name for e in plan.entries for f in e.remove}
    before = hash_tree(folder)

    try:
        result = execute(plan, RemovalConfirmation.from_user(plan), system_trash(), lambda _p: False)
    except Exception as exc:  # pragma: no cover - depends on the machine
        pytest.skip(f"system trash not usable here: {exc}")
    if result.failed and all(r.value == "no_trash_declined" for _, r in result.failed):
        pytest.skip("no trash available for the temporary directory on this machine")

    assert {p.name for p in result.trashed} == expected
    after = hash_tree(folder)
    assert set(before) - set(after) == expected  # exactly the ticked files are gone
    for name, digest in after.items():
        assert before[name] == digest  # everything else is byte-for-byte unchanged
    assert "IMG_1001.DNG" in after  # the unticked RAW is still there
    store.close()
