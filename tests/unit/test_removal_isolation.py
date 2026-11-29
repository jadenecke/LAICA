"""Only laica/core/finalize.py may remove files (T054, constitution Principle III, research R9)."""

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
    SRC / "imaging" / "thumbnail_cache.py",  # its own cache directory only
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
