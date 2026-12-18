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
    window._update_tasks()  # noqa: SLF001
    assert not window.status.tasks_item.isHidden() and "Reading photo details 0/2" in window.status.tasks_item.text()
    window.status.show_tasks()
    assert window.status.popup is not None and window.status.popup.isVisible()
    window._pending_meta.discard("x")  # noqa: SLF001
    window._update_tasks()  # noqa: SLF001
    rows = window.status.popup.property("rows")
    assert rows[0][2].text() == "⟳  Reading photo details   1 of 2"  # updated in place
    window._pending_meta.clear()  # noqa: SLF001
    window._update_tasks()  # noqa: SLF001
    assert window.status.tasks_item.isHidden() and not window.status.popup.isVisible()  # all done: closes


def test_stages_list_done_running_and_waiting() -> None:
    pending = {"a": 2, "b": 0, "c": 0}
    waits = {"b": True, "c": False}
    t = TaskTracker({"Details": lambda: pending["a"], "Groups": lambda: pending["b"], "Faces": lambda: pending["c"]},
                    waiting={"Groups": lambda: waits["b"], "Faces": lambda: waits["c"]})
    t.update()
    assert [(s.name, s.state) for s in t.stages()] == [("Details", "running"), ("Groups", "waiting")]
    pending["a"], pending["b"], waits["b"] = 0, 3, False  # details done, grouping starts
    t.update()
    assert [(s.name, s.state, s.done, s.total) for s in t.stages()] == [
        ("Details", "done", 2, 2), ("Groups", "running", 0, 3)]
    t.reset()
    t.update()
    assert [s.name for s in t.stages()] == ["Groups"]


def test_box_lists_waiting_steps(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    from laica.ui.status_items import Stage, Task

    tasks = [Task("Finding faces", 10, 4)]
    stages = [Stage("Reading photo details", "done", 5, 5), Stage("Finding faces", "running", 6, 10),
              Stage("Recognising subjects and objects", "waiting")]
    window.status.set_tasks(tasks, stages)
    assert "+1" in window.status.tasks_item.text()
    window.status.show_tasks()
    texts = [label.text() for _n, _s, label, _b in window.status.popup.property("rows")]
    assert texts == ["✓  Reading photo details   5 done", "⟳  Finding faces   6 of 10",
                     "…  Recognising subjects and objects   waiting"]
    # Only waiting steps left: the item stays and says so.
    window.status.set_tasks([], [Stage("Recognising subjects and objects", "waiting")])
    assert not window.status.tasks_item.isHidden()
    assert window.status.tasks_item.text().startswith("⟳  Waiting: Recognising subjects")


def test_a_total_counts_earlier_progress() -> None:
    """A reopened folder: 275 of 6,000 photos were read before; the step shows 275 done."""
    from laica.ui.status_items import TaskTracker

    pending = {"a": 5725}
    t = TaskTracker({"Details": lambda: pending["a"]}, totals={"Details": lambda: 6000})
    (task,) = t.update()
    assert (task.done, task.total) == (275, 6000)
    pending["a"] = 5625
    (task,) = t.update()
    assert (task.done, task.total) == (375, 6000)
    pending["a"] = 0
    assert t.update() == []
    assert [(s.done, s.total) for s in t.stages()] == [(6000, 6000)]


def test_idle_user_gives_background_work_more_processes(window: MainWindow) -> None:
    import time

    from laica.ui.window.common import BACKGROUND_ACTIVE

    window.descriptions.last_input = time.monotonic() - 60  # nobody touched LAICA for a minute
    window.apply_idle_limits()
    assert window.jobs.background_limit == max(BACKGROUND_ACTIVE, window.decode_pool.processes - 1)
    window.note_input()  # a key press: back at once
    assert window.jobs.background_limit == BACKGROUND_ACTIVE


def test_idle_user_gets_parallel_analysis_as_memory_allows(window: MainWindow, monkeypatch) -> None:  # noqa: ANN001
    import time

    from laica.imaging import decode_pool
    from laica.platform import memory
    from laica.ui.window.common import ANALYSIS_JOBS

    monkeypatch.setattr(decode_pool, "analysis_processes", lambda cpus=None: 3)
    window.descriptions.last_input = time.monotonic() - 60
    monkeypatch.setattr(memory, "available_bytes", lambda: 20 * decode_pool.ANALYSIS_PROCESS_BYTES)
    window.apply_idle_limits()
    assert window.jobs.limit("analysis") == 3
    monkeypatch.setattr(memory, "available_bytes", lambda: 3 * decode_pool.ANALYSIS_PROCESS_BYTES)
    window.apply_idle_limits()
    assert window.jobs.limit("analysis") == 1  # half of 3 processes' worth: room for one only
    monkeypatch.setattr(memory, "available_bytes", lambda: None)  # unknown: no memory limit
    window.apply_idle_limits()
    assert window.jobs.limit("analysis") == 3
    window.note_input()
    assert window.jobs.limit("analysis") == ANALYSIS_JOBS


def test_subjects_on_the_gpu_run_alone_while_idle(window: MainWindow, monkeypatch) -> None:  # noqa: ANN001
    import time

    from laica.imaging import decode_pool
    from laica.platform import memory

    monkeypatch.setattr(decode_pool, "analysis_processes", lambda cpus=None: 3)
    monkeypatch.setattr(memory, "available_bytes", lambda: None)
    window.descriptions.last_input = time.monotonic() - 60
    window.subjects_on_gpu = lambda: True  # type: ignore[method-assign]
    window.apply_idle_limits()
    assert window.jobs.limit("subjects") == 1 and window.jobs.limit("face") == 3
    window.subjects_on_gpu = lambda: False  # type: ignore[method-assign]
    window.apply_idle_limits()
    assert window.jobs.limit("subjects") == 3  # on the CPU they share the parallel lane
    window.note_input()
    assert window.jobs.limit("subjects") == 1 and window.jobs.limit("face") == 1
