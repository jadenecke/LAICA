"""The typing base of the main window's mixins is generated from the code and must be current
(feature 008): ``python -m tests.tools.window_base`` regenerates it."""

from __future__ import annotations

from tests.tools import window_base


def test_window_base_is_up_to_date() -> None:
    target = window_base.UI / "window" / "base.py"
    assert target.read_text() == window_base.generate(), "run: python -m tests.tools.window_base"
