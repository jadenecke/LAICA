"""Only finalize and export may remove or move files (T054, feature 003 T043, constitution III).

Finalize (rejected files to the trash) and the export (confirmed moves of kept photos, through
``laica.platform.fs_move``) are the only two file-moving paths (feature 003 research G11).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "laica"
ALLOWED = {
    SRC / "core" / "finalize.py",
    SRC / "platform" / "trash.py",
    SRC / "core" / "export.py",
    SRC / "platform" / "fs_move.py",
    SRC / "imaging" / "thumbnail_cache.py",  # its own cache directory only
    SRC / "core" / "anonymous.py",  # feature 013: identified anonymous dataset files only
    SRC / "platform" / "app_files.py",  # reset: what LAICA created in its own folders, after "confirm"
}


def _ruff() -> list[str]:
    exe = shutil.which("ruff", path=str(Path(sys.executable).parent))
    if exe is None:
        pytest.skip("ruff is not installed")
    return [exe]


def test_ruff_banned_api_has_no_violations() -> None:
    proc = subprocess.run([*_ruff(), "check", "--select", "TID251", str(SRC)], capture_output=True,
                          text=True, cwd=ROOT)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_ruff_rule_is_active(tmp_path: Path) -> None:
    probe = SRC / "ui" / "_removal_probe.py"
    probe.write_text("import os\n\n\ndef f(p):\n    os.remove(p)\n")
    try:
        proc = subprocess.run([*_ruff(), "check", "--select", "TID251", str(probe)],
                              capture_output=True, text=True, cwd=ROOT)
    finally:
        probe.unlink()
    assert proc.returncode != 0
    assert "TID251" in proc.stdout


_PATTERNS = re.compile(
    r"\.unlink\(|\.rmdir\(|rmtree|send2trash|os\.remove|os\.unlink|os\.rename|os\.replace|shutil\.move"
)


def test_no_removal_calls_outside_allowed_modules() -> None:
    """Textual backstop for method calls that ruff cannot resolve (e.g. ``path.unlink()``)."""
    offenders = []
    for py in SRC.rglob("*.py"):
        if py in ALLOWED:
            continue
        for n, line in enumerate(py.read_text().splitlines(), 1):
            code = line.split("#", 1)[0]
            if _PATTERNS.search(code):
                offenders.append(f"{py.relative_to(ROOT)}:{n}: {line.strip()}")
    assert not offenders, "\n".join(offenders)


def test_only_export_may_import_fs_move() -> None:
    probe = SRC / "ui" / "_fs_move_probe.py"
    probe.write_text("from laica.platform import fs_move\n\n\ndef f(a, b):\n    fs_move.move(a, b)\n")
    try:
        proc = subprocess.run([*_ruff(), "check", "--select", "TID251", str(probe)],
                              capture_output=True, text=True, cwd=ROOT)
    finally:
        probe.unlink()
    assert proc.returncode != 0 and "TID251" in proc.stdout
    importers = [p for p in SRC.rglob("*.py") if "fs_move" in p.read_text() and p.name != "fs_move.py"]
    assert importers == [SRC / "core" / "export.py"]


def test_finish_module_only_delegates() -> None:
    """Feature 009: ``core/finish.py`` runs export and finalize; it moves or removes nothing itself."""
    finish = SRC / "core" / "finish.py"
    assert finish not in ALLOWED
    text = finish.read_text()
    for word in ("fs_move", "laica.platform.trash", "import os", "import shutil"):
        assert word not in text, word
