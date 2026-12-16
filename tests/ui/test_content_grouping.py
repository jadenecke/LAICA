"""Content-aware grouping in the window (feature 011, T011): the window passes the stored content
vectors to the grouping and regroups once a day is fully described. Descriptions are stored
before the folder opens; the models never run here."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

from laica.core.models import Group, GroupOrigin
from laica.ui.main_window import MainWindow
from tests.helpers.descriptions import axis
from tests.helpers.makernotes import fuji, fuji_series
from tests.ui.test_text_search import _result, opened, seed

T0 = datetime(2026, 12, 1, 14, 0, 0)
SCENE = axis(30)


def two_days(tmp_path: Path) -> Path:
    """Photos 0 and 1 on one day, 2 and 3 on the next, 20 s apart within a day."""
    times = [T0, T0 + timedelta(seconds=20), T0 + timedelta(days=1), T0 + timedelta(days=1, seconds=20)]
    return fuji_series(tmp_path / "f", [(f"IMG{i:03d}", t, fuji(), None) for i, t in enumerate(times)])


def test_content_vectors_follow_the_stored_descriptions(qtbot, window: MainWindow, tmp_path: Path) -> None:  # noqa: ANN001
    folder = two_days(tmp_path)
    keys = seed(window, folder, {0: (SCENE, "A dog."), 1: (SCENE, "A dog.")})
    opened(qtbot, window, folder)
    content = window.content_vectors()
    assert content is not None and set(content) == set(keys[:2])
    assert float(np.dot(content[keys[0]], content[keys[1]])) == pytest.approx(1.0)  # type: ignore[arg-type]
    window.descriptions.unreadable.add(keys[2])
    assert window.content_vectors()[keys[2]] is None  # type: ignore[index]  # described, unreadable
    window.store.set_setting("descriptions.enabled", "false")
    window.descriptions.reload_settings()
    assert window.content_vectors() is None  # switched off: version 4 grouping


def test_regroup_once_a_day_is_fully_described(qtbot, window: MainWindow, tmp_path: Path,  # noqa: ANN001
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    folder = two_days(tmp_path)
    keys = seed(window, folder, {1: (SCENE, "A dog.")})
    opened(qtbot, window, folder)
    dc = window.descriptions
    asked: list[bool] = []
    monkeypatch.setattr(window, "request_regroup", lambda immediate=False: asked.append(immediate))
    dc._pending = {keys[0], keys[2], keys[3]}  # noqa: SLF001
    dc.on_result(("describe", keys[2]), _result(window, [keys[2]]))
    assert asked == []  # the second day still misses photo 3
    dc.on_result(("describe", keys[0]), _result(window, [keys[0]]))
    assert asked == [False]  # the first day is complete now
    dc.on_result(("describe", keys[3]), _result(window, [keys[3]]))
    assert len(asked) == 2  # nothing pending any more


def test_regrouping_passes_content_and_keeps_user_groups_and_selection(qtbot, window: MainWindow,  # noqa: ANN001
                                                                       tmp_path: Path,
                                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    import laica.ui.window.groups as mw

    folder = two_days(tmp_path)
    keys = seed(window, folder, {i: (SCENE, "A dog.") for i in range(4)})
    opened(qtbot, window, folder)
    qtbot.waitUntil(lambda: window.grouping_settled, timeout=15000)
    user = Group("u1", window.grouping.groups[0].folder, "Mine", GroupOrigin.USER, (keys[0],), None)
    others = [g for g in window.grouping.groups if keys[0] not in g.members]
    window.grouping = type(window.grouping)([user, *others], list(window.model.items))
    window.gallery.list.select_row(window.proxy.row_of(keys[2]))
    QApplication.processEvents()
    seen: list[object] = []
    real = mw.suggest

    def spy(*a, **kw):  # noqa: ANN002, ANN003, ANN202
        seen.append(kw.get("content"))
        return real(*a, **kw)

    monkeypatch.setattr(mw, "suggest", spy)
    window.request_regroup(immediate=True)
    qtbot.waitUntil(lambda: bool(seen) and window.grouping_settled, timeout=5000)
    QApplication.processEvents()
    assert seen[-1] is not None and set(seen[-1]) == set(keys)  # type: ignore[arg-type]
    mine = window.grouping.by_id("u1")
    assert mine is not None and mine.members == (keys[0],) and mine.name == "Mine"
    current = window.current_item()
    assert current is not None and current.base_key == keys[2]
