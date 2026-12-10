# Validation: Finish and Export

## Baseline (T001, 2026-12-09, branch `009-finish-and-export` at the start)

- `ruff check .`: all checks passed.
- `mypy` (strict, whole `laica` package): no issues in 90 source files.
- `pytest`: 1138 passed, 2 skipped, 14 deselected.
- Finalize / export tests that the Finish overview must keep covering:
  `tests/ui/test_finalize_dialog.py`, `tests/ui/test_finalize.py`, `tests/ui/test_export_dialog.py`,
  `tests/unit/test_export*.py`, `tests/unit/test_finalize_*.py`.

## Performance (T033, 2026-12-09, analysis off)

`pytest tests/perf -m perf`: 15 passed. New budgets:

- 009 Finish overview for 1,000 photos (half kept, a quarter rejected): 83 ms (budget ≤ 1 s).
  Built on the GUI thread; well inside the budget, so the off-thread build in plan.md is not
  needed.
- 009 comparison zoom of one photo, p95: 8 ms (budget ≤ 100 ms), measured after one warm-up step.
  The first zoom step requests the full-size previews and takes about 300 ms. The shared zoom
  before 009 cost the same (about 390 ms in the same probe), so this is not a regression.

Existing budgets unchanged in kind: P2 53 ms, P3 41 ms, P5 32 ms, P6 87 ms, wheel zoom 19 ms
(drift 0), 003-P9 ≤ 72 ms, 004-P10 stack open 98 ms (close to its 100 ms budget, as in earlier
runs on this machine).

## Full checks (T034, 2026-12-09)

- `ruff check .`: all checks passed.
- `mypy` (strict, whole `laica` package): no issues in 92 source files.
- `pytest`, three runs in a row: 1183 passed, 2 skipped, 15 deselected each time (baseline 1138;
  the old finalize / export overview tests were ported into `tests/ui/test_finish_dialog.py`).

## Walkthrough W1–W6 (T035)

Done by the user (2026-12-10). Changes from the feedback:

- A double-click on a group's name renames it, in the group gallery too.
- The comparison zoom is linked by default (all photos together); `L` switches to per photo.
- "Suggest weaker duplicates in this group" compares the whole group with its sharpest photo.
- Settings in pages with every switch and default, applied at once.

After these: ruff and mypy clean, `pytest` 1191 passed, 2 skipped.
