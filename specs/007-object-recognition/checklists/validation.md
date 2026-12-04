# Validation: Subjects and Objects (feature 007)

## Baseline (T001, 2026-12-04, branch `007-object-recognition` at 72741d8)

- `ruff check .`: all checks passed
- `mypy src/laica/core`: no issues (23 files)
- `pytest`: 1036 passed, 2 skipped (cross-volume export, real trash — opt-in), 13 deselected (perf / samples)

## Implementation checks (T048, 2026-12-04)

- `ruff check .`: all checks passed · `mypy src/laica/core`: no issues (24 files)
- `pytest`: 1104 passed, 2 skipped (opt-in), 14 deselected (perf / samples)
- 007-P13: subjects ≈ 210 ms per photo per job → 1,000 photos ≈ 3.5 min with one job (SC-004 met);
  subject focus ≈ 300 ms; signs + object filter for 1,000 photos ≈ 8 ms (SC-005 met).

### Browsing budgets while subjects are analysed (`LAICA_PERF_SUBJECTS=1`) — OPEN

| Budget | subjects off | on, 2 jobs | on, 1 job + histogram cache |
|--------|-------------|-----------|------------------------------|
| P2 next item (fit) p95 (≤ 100) | 78 | 127 | 273 |
| P3 key → mark p95 (≤ 50) | 40 | 43 | 91 |
| P6 next at 100 % p95 | 294 (fails without 007 too) | 462 | 468 |
| 003-P9 edits p95 (≤ 100) | 29–98 | 211–383 | 92–432 |
| 004-P10 stack open / close / decide p95 (≤ 100) | 101 / 72 / 79 | 524 / 289 / 443 | 158 / 110 / 135 |

Fixes so far: one "subjects" and one "subject_focus" job at a time; new results reuse the
suggestions' debounce; the sidebar histogram is drawn once per photo into a pixmap (it cost
30–115 ms per repaint and dominated P10's profile). Still over budget while the analysis runs —
next: profile P2 / P9 with the analysis on (CPU contention of the model threads with preview
decoding vs. work on the GUI thread), consider pausing the analysis while the user navigates.
`test_zoom_wheel_updates` fails on main before 007.
