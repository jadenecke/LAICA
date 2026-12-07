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

## Speed budgets (T027 / T028, 2026-12-06)

Analysis off, 3 runs after the fixes (`551c68f`): all budgets pass in runs 1 and 3; run 2 failed only
P6 (next at 100 %, 113 ms). Typical values: P2 41–48 ms, P3 38–41 ms, P6 43–54 ms (outliers
82–203 ms), wheel zoom 12–40 ms / 0 px, 003-P9 split 48–71 ms, remove 25–28 ms, 004-P10 stack open
55–75 ms.

- Fixed on the way: the "a large-view job is waiting" check scanned all queued jobs (now a set);
  a repeated large-view job could hold background work for good (counted per job now, with a test).
- **Accepted exception — P6 outliers right after opening a folder.** The slow steps are the first
  1–5 after the folder opens, while the folder's last set-up work runs on the GUI thread (stack
  recognition with the similarity patterns, ~0.3 s for 1,000 photos; regrouping). After that, every
  step is 40–55 ms. Moving stack recognition to a worker thread was tried and made it worse (the
  pure-Python work then competes with browsing for the GIL); a real fix needs stack recognition in
  the decode processes — left for a later feature.

With subject analysis on (`LAICA_PERF_SUBJECTS=1`, before the last two fixes): P2 61, P3 68,
P6 138, 003-P9 45–95, 004-P10 37–62 ms. **Accepted exceptions**: P3 and P6 while the subject
analysis runs (one low-priority process; a GPU makes it cheaper).

## Ten runs in a row (T029, 2026-12-07)

- Full suite 10× at `ecfdf67`: **1138 passed every time** (SC-001 met). `ruff check .` clean;
  `mypy` 0 findings in 90 files (SC-003).
- Getting there found three real defects, all fixed with tests:
  - `GuiBridge` relied on one wake-up signal from a worker thread; when it was lost, no further
    result reached the window (a folder stayed "Opening …" — the rare `test_active_context_first`
    failure; the earlier "foreign dialog" fix was not the cause). A 50 ms safety poll and an
    exception guard now make delivery reliable.
  - Keys / pinch changed the thumbnail size without updating the status bar's view item.
  - The comparison test opened the comparison before the groups existed (test race).
- The typing base must be regenerated after window changes (`python -m tests.tools.window_base`);
  its test caught the one time it was forgotten.

## User feedback during the walkthrough (2026-12-07) → feature 009

Out of scope for 008 (user's choice: a new feature 009):
1. **Comparison: zoom each photo on its own**, like in the large view (today the zoom is shared).
2. **Auto-advance skips decided photos**: after a decision, go to the next photo that is neither
   kept nor rejected (regardless of stars).
3. **Export and Finalize as one step**, also for a single group: kept photos are exported,
   rejected ones go to the Trash, unmarked photos stay in the shoot folder; one overview, one
   confirmation (constitution III unchanged).
4. **Exported files get a prefix of date + number** in capture order, e.g.
   `2026-06-01_0001_DSCF1234.RAF`; originals in the shoot folder are never renamed.

## Walkthrough W1–W6 (2026-12-08)

The user skipped the W1–W6 walkthrough and asked to merge anyway. The automated checks (ten clean
full-suite runs, mypy, ruff) stand in for it; anything found later goes into feature 009.
