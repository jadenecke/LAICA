"""``laica --self-check`` and ``--version`` (feature 014, contracts/build-and-selfcheck.md)."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica import __version__, selfcheck
from laica.app import main


def test_version_prints_and_opens_no_window(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["laica", "--version"]) == 0
    assert capsys.readouterr().out.strip() == f"LAICA {__version__}"


def test_self_check_passes_in_the_source_tree(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LAICA_NO_PROCESS_POOL", "1")  # no worker processes under pytest's sockets rule
    lines: list[str] = []
    checks = tuple(c for c in selfcheck.CHECKS if c[0] != "worker")
    monkeypatch.setattr(selfcheck, "CHECKS", checks)
    assert selfcheck.run(lines.append) == 0
    assert lines[-1] == "self-check passed"


def test_self_check_fails_without_a_bundled_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from laica.imaging import face_models

    monkeypatch.setattr(face_models, "model_path", lambda name: tmp_path / name)  # not there
    lines: list[str] = []
    monkeypatch.setattr(selfcheck, "CHECKS", (("faces", selfcheck._faces),))
    assert selfcheck.run(lines.append) == 1
    assert lines[0].startswith("FAIL  faces") and lines[-1] == "self-check failed (1)"
