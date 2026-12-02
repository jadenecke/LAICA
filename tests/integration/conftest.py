"""Opt-in sample-file harness (feature 004, T003).

The user's camera samples live in ``testdata/<name>`` (HDR, merge, regular, mixed). They are not
committed (large, private); tests that need them use ``sample_folder`` and are skipped without.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

TESTDATA = Path(__file__).resolve().parents[2] / "testdata"


@pytest.fixture
def sample_folder() -> Callable[[str], Path]:
    def get(name: str) -> Path:
        folder = TESTDATA / name
        if not folder.is_dir():
            pytest.skip(f"sample folder testdata/{name} not present")
        return folder

    return get
