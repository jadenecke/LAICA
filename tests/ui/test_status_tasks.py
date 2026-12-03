"""Background work in the status bar (change request): appears while work runs, disappears when
everything is done; the detail box lists each task."""

from __future__ import annotations

from laica.ui.main_window import MainWindow
from laica.ui.status_items import TaskTracker


def test_tracker_counts_up_and_forgets_finished_work() -> None:
    pending = {"a": 4, "b": 0}
    t = TaskTracker({"Faces": lambda: pending["a"], "Quality": lambda: pending["b"]})
    (task,) = t.update()
    assert (task.name, task.done, task.total) == ("Faces", 0, 4)
    pending["a"] = 1
    pending["b"] = 2
    faces, quality = t.update()
    assert (faces.done, faces.total) == (3, 4) and (quality.done, quality.total) == (0, 2)
    pending["a"] = 3  # more work queued
    assert t.update()[0].total == 6
    pending["a"] = pending["b"] = 0
    assert t.update() == []


def test_status_bar_shows_and_hides_the_work(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    window._pending_meta.update({"x", "y"})  # noqa: SLF001
    window.status.set_tasks(window.tasks.update())
    assert not window.status.tasks_item.isHidden() and "Reading photo details 0/2" in window.status.tasks_item.text()
    window.status.show_tasks()
    assert window.status.popup is not None and window.status.popup.isVisible()
    window._pending_meta.discard("x")  # noqa: SLF001
    window.status.set_tasks(window.tasks.update())
    rows = window.status.popup.property("rows")
    assert rows[0][1].text() == "Reading photo details   1 of 2"  # updated in place
    window._pending_meta.clear()  # noqa: SLF001
    window.status.set_tasks(window.tasks.update())
    assert window.status.tasks_item.isHidden() and not window.status.popup.isVisible()  # all done: closes
