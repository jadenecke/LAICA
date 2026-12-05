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

## US1 (T004–T011)

- Finish culling: dialog tests (3) and window flow tests (2) pass; no file touched, no catalog write.
- Histogram: quarter lines drawn over the colour areas (pixel test).
- Large view, "when prefetched" (the next photo delivered to the window): P2 / P6 3× with the
  analysis off — all pass; P6 (next at 100 %) p95 80 / 58 / 71 ms (before: 294–563 ms).
  Causes fixed: the grouping analysis now waits for the large view's photos (≤ 3 s), and the
  sidebar histogram samples a 24 MP preview before converting it (40 → 15 ms on the GUI thread).

## Window split (T020–T022)

- `ui/main_window.py` 4,538 → 1,154 lines; `ui/window/`: groups 1,044, folder 617, people 479,
  viewer 433, decisions 350, analysis 283, stacks 255, sidebar 232, common 79 (SC-004 met).
- Mixin methods carry `self: MainWindow` annotations instead of a `WindowBase` attribute list
  (research R1 simplified): the type checker sees the window's attributes directly.
- `tests/ui` 555 passed, unit + integration 578 passed. One test changed only where it patches
  `suggest` (now called from `ui/window/groups.py`); no expectation changed (SC-006).

## Whole-program type checks (T023)

- `mypy` over `laica` (strict): **0 findings in 90 files** (from 100, plus the split's cycle).
- The mixins inherit `WindowBase` (`ui/window/base.py`), generated from the code by
  `python -m tests.tools.window_base` (attributes with their types, method signatures; `object`
  at runtime); `tests/unit/test_window_base.py` fails when it is out of date.
- Real fixes along the way: the finalize / export dialogs no longer shadow `QDialog.result()`
  (`removal_result`, `export_result`) and the export dialog no longer shadows `QWidget.move()`
  (`move_photos`); jobs use a typed `prefetch.tagged(gen, fn, *args)` instead of default-argument
  lambdas; `onnxruntime` added to the untyped-import list.
