"""GuiBridge: worker results reach the GUI thread even when a wake-up is lost or a handler fails
(feature 008, T029: the rare "folder stays 'Opening …'" test failure)."""

from __future__ import annotations

import threading

from laica.ui.qt_util import GuiBridge, run_in_thread


def test_results_arrive_from_a_worker_thread(qtbot) -> None:  # noqa: ANN001
    bridge = GuiBridge()
    got: list[int] = []
    run_in_thread(bridge, lambda: 41 + 1, got.append)
    qtbot.waitUntil(lambda: got == [42], timeout=2000)


def test_a_lost_wake_up_is_caught_by_the_safety_poll(qtbot) -> None:  # noqa: ANN001
    bridge = GuiBridge()
    bridge._wake.disconnect()  # noqa: SLF001 - simulate a wake-up signal that never arrives
    got: list[str] = []
    t = threading.Thread(target=lambda: bridge.post(got.append, "late"))
    t.start()
    t.join()
    qtbot.waitUntil(lambda: got == ["late"], timeout=1000)


def test_a_failing_handler_does_not_stop_later_results(qtbot, caplog) -> None:  # noqa: ANN001
    bridge = GuiBridge()
    got: list[str] = []

    def boom(_arg: object) -> None:
        raise RuntimeError("handler failed")

    bridge.post(boom)
    bridge.post(got.append, "after")
    qtbot.waitUntil(lambda: got == ["after"], timeout=1000)
    assert "could not be applied" in caplog.text
    bridge.post(got.append, "again")
    qtbot.waitUntil(lambda: got == ["after", "again"], timeout=1000)
