"""Marks survive a hard crash and never change files (T037): SC-007, FR-016, FR-018."""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

from laica.core.history import DecisionHistory, mark_change, rating_change
from laica.core.models import Mark
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from tests.helpers.files import hash_tree
from tests.tools.make_sample_folder import make_sample_folder


def test_marks_survive_forced_exit(tmp_path: Path) -> None:
    folder = make_sample_folder(tmp_path / "shoot", pairs=4, raw_only=1, jpeg_only=1, sidecars=2,
                                size=(200, 133))
    db = tmp_path / "sessions.sqlite3"
    script = textwrap.dedent(f"""
        import os
        from pathlib import Path
        from laica.core.history import DecisionHistory, mark_change, rating_change
        from laica.core.models import Mark
        from laica.core.scanner import scan_folder
        from laica.core.session_store import SessionStore
        folder = Path({str(folder)!r})
        store = SessionStore(Path({str(db)!r}))
        session = store.open(folder, scan_folder(folder))
        h = DecisionHistory(store, session)
        h.apply(mark_change(session, ["img_1000", "img_1001"], Mark.KEEP))
        h.apply(mark_change(session, ["img_1002"], Mark.REJECT))
        h.apply(rating_change(session, ["img_1000"], 4))
        os._exit(1)  # no close, no flush: simulates a crash / forced quit
    """)
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True)
    assert proc.returncode == 1, proc.stderr
    store = SessionStore(db)
    marks = store.stored_marks(folder)
    assert marks["img_1000"] == (Mark.KEEP, 4)
    assert marks["img_1001"] == (Mark.KEEP, 0)
    assert marks["img_1002"] == (Mark.REJECT, 0)
    store.close()


def test_marking_never_touches_photo_files(tmp_path: Path) -> None:
    folder = make_sample_folder(tmp_path / "shoot", pairs=3, raw_only=1, jpeg_only=1, sidecars=2,
                                size=(200, 133))
    before = hash_tree(folder)
    store = SessionStore(tmp_path / "s.sqlite3")
    session = store.open(folder, scan_folder(folder))
    h = DecisionHistory(store, session)
    keys = [it.base_key for it in session.items]
    h.apply(mark_change(session, keys, Mark.REJECT))
    h.apply(rating_change(session, keys[:2], 5))
    h.undo()
    h.apply(mark_change(session, keys[:1], Mark.KEEP))
    store.close()
    assert hash_tree(folder) == before
