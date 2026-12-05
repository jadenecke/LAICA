# Validation: Cleanup and Polish (feature 008)

## Baseline (T001, 2026-12-05, branch `008-cleanup-polish` at e82a203)

- `ruff check .`: all checks passed
- `mypy src/laica/core`: no issues (24 files); `mypy src/laica`: **100 errors in 22 files** (50 in
  ui/main_window.py, 11 sidebar.py, 11 export_dialog.py, 9 people_board.py, 7 gallery_delegate.py, rest ≤ 3 each)
- `pytest`: 1115 passed, 2 skipped (opt-in), 14 deselected (perf / samples)
- `ui/main_window.py`: 4,538 lines
- Branches merged into main: 005-face-recognition, 005-people-window, 006-reject-suggestions, 007-object-recognition

## Flaky test (T002 / T003)

- `tests/ui` 5×: 537 passed each time; `test_shortcut_reference.py` 20×: 7 passed each time — the
  failure is rare (seen once in a full run on 2026-12-05).
- Cause: `MainWindow.active_contexts` took the app-wide `QApplication.activeModalWidget()`, so a
  modal dialog belonging to another window (an earlier test's) could set this window's context.
- Fix: only a modal dialog owned by this window counts (`MainWindow._owns`); test
  `test_a_dialog_of_another_window_does_not_set_the_context`. `tests/ui`: 538 passed.
