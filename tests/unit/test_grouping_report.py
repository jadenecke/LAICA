"""Grouping quality report (SC-001 tool): metrics and details from a real catalog."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from laica.core.metadata import read_metadata
from laica.core.models import Group, GroupOrigin
from laica.core.scanner import scan_folder
from laica.core.session_store import SessionStore
from laica.core.similarity import Descriptor
from laica.imaging.decode_pool import descriptor_batch_task
from tests.tools.grouping_report import main, read_catalog, report
from tests.tools.make_sample_folder import make_groups_folder


def _catalog(tmp_path: Path) -> tuple[Path, Path, list[list[str]]]:
    folder = make_groups_folder(tmp_path / "shoot", size=(480, 320))
    expected = json.loads((folder / "groups.json").read_text())["groups"]
    db = tmp_path / "s.sqlite3"
    store = SessionStore(db)
    session = store.open(folder, scan_folder(folder))
    store.save_metadata_many(folder, [(it.base_key, read_metadata(it, folder), None, None) for it in session.items])
    rows = descriptor_batch_task(session.items, folder, str(tmp_path / "cache"))
    store.save_descriptors(folder, [(k, sig, Descriptor.from_bytes(b)) for k, sig, b in rows if b])
    # "Your" series: the pan is one series (LAICA splits it), the heron burst is two (LAICA joins).
    pan = [k for g in expected if g[0].startswith("pan") for k in g]
    heron = expected[0]
    truth = [heron[:6], heron[6:], *[g for g in expected[1:] if not g[0].startswith("pan")], pan]
    fkey = SessionStore.key(folder)
    store.save_groups(folder, [Group(f"t{i}", fkey, None, GroupOrigin.USER, tuple(g), date(2026, 6, 14))
                               for i, g in enumerate(truth)], replace_all=True)
    store.close()
    return folder, db, expected


def test_report_finds_the_wrong_join_and_the_repairable_split(tmp_path: Path) -> None:
    folder, db, expected = _catalog(tmp_path)
    before = db.read_bytes()
    lines: list[str] = []
    metrics = report(read_catalog(db, folder), lines)
    text = "\n".join(lines)
    assert metrics["groups"] == len(expected)
    assert metrics["wrong_pct"] == 100 / len(expected)  # the heron group crosses your boundary
    assert "heron_0005" in text and "heron_0006" in text
    pan_pieces = sum(1 for g in expected if g[0].startswith("pan"))
    assert f"SPLITS INSIDE YOUR SERIES ({pan_pieces - 1})" in text  # the pan, split by the anchor
    assert f"splits by rule: anchor {pan_pieces - 1}" in text
    assert "split but repairable by merges 1" in text
    assert db.read_bytes() == before  # read-only


def test_cli(tmp_path: Path, capsys) -> None:  # noqa: ANN001
    folder, db, _expected = _catalog(tmp_path)
    assert main([str(folder), "--db", str(db)]) == 0
    assert "wrongly joined" in capsys.readouterr().out
    assert main([str(tmp_path / "nope"), "--db", str(tmp_path / "missing.sqlite3")]) == 2


def test_sweep_scores_thresholds(tmp_path: Path, capsys) -> None:  # noqa: ANN001
    from laica.core.grouping import DEFAULT_THRESHOLDS, Thresholds
    from tests.tools.grouping_report import score

    folder, db, expected = _catalog(tmp_path)
    cat = read_catalog(db, folder)
    current = score(cat, DEFAULT_THRESHOLDS)
    pan_pieces = sum(1 for g in expected if g[0].startswith("pan"))
    assert current.wrong == 1 and current.splits_needed == 1
    assert current.merges_needed == pan_pieces - 1  # joining the pan pieces (the heron needs a split)
    loose = score(cat, Thresholds(s_anchor=0.3))  # no anchor check to speak of: the pan stays together
    assert loose.merges_needed < current.merges_needed
    assert main([str(folder), "--db", str(db), "--sweep"]) == 0
    out = capsys.readouterr().out
    assert "THRESHOLD SWEEP" in out and "← current" in out and "NEIGHBOURING PHOTOS" in out


def test_runs_as_a_command(tmp_path: Path) -> None:
    """As the user runs it: ``python -m tests.tools.grouping_report … --sweep``."""
    import subprocess
    import sys

    folder, db, _expected = _catalog(tmp_path)
    root = Path(__file__).resolve().parents[2]
    proc = subprocess.run([sys.executable, "-m", "tests.tools.grouping_report", str(folder), "--db", str(db),
                           "--sweep"], capture_output=True, text=True, cwd=root)
    assert proc.returncode == 0, proc.stderr
    assert "THRESHOLD SWEEP" in proc.stdout


def test_finds_the_folder_despite_unicode_form_and_explains_misses(tmp_path: Path) -> None:
    import sqlite3
    import unicodedata

    import pytest

    from tests.tools.grouping_report import find_session_key, read_catalog

    folder = tmp_path / "Vögel am See"
    nfd = unicodedata.normalize("NFD", SessionStore.key(folder))
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE folder_session (folder_path TEXT, updated_at TEXT)")
    conn.execute("INSERT INTO folder_session VALUES (?, '2026-12-01')", (nfd,))
    conn.execute("INSERT INTO folder_session VALUES ('/elsewhere/Other', '2026-11-01')")
    nfc_folder = Path(unicodedata.normalize("NFC", str(folder)))
    assert find_session_key(conn, nfc_folder) == nfd
    conn.close()

    shoot, db, _expected = _catalog(tmp_path)
    with pytest.raises(SystemExit) as exc:
        read_catalog(db, tmp_path / "shoot-typo")
    message = str(exc.value)
    assert str(db) in message and SessionStore.key(shoot) in message  # where it looked, what it knows
