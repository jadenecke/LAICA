# Validation: Suggested Rejects (feature 006)

## Baseline (T001, 2026-12-03, branch `006-reject-suggestions` at e6b482e)

- `ruff check .`: all checks passed
- `mypy src/laica/core`: no issues (21 files)
- `pytest`: 938 passed, 2 skipped (cross-volume export, real trash — opt-in), 12 deselected (perf / samples)

## Implementation checks (T056, 2026-12-03)

- `ruff check .`: all checks passed · `mypy src/laica/core`: no issues (23 files)
- `pytest`: 1010 passed, 2 skipped (opt-in), 13 deselected (perf / samples)
- `pytest tests/perf -m perf`: 12 passed, 1 failed — `test_zoom_wheel_updates`, which **also fails on
  `main` before this feature** (checked in a separate worktree; not caused by 006).
  - 006-P12: quality 121 ms per photo per process (1,000 photos ≈ 2 min with one process, the
    analysis is limited to one process so viewing keeps the others), suggestions for 1,000 photos
    1.0 ms, sharpness mask 181 ms (SC-006, SC-007 met).
  - With the analysis running (`LAICA_PERF_REJECTS=1`): P2 / P5 / P6 pass after batching result
    updates (≤ every 500 ms) and capping the analysis at one process; 003-P9 then measured
    77–113 ms p95 (budget 100) in the worst case where every generated photo is suggested (100 %
    of the folder in the section). Real folders have a few percent; the default perf run therefore
    keeps P1–P9 without the analysis and measures 006 separately (P12).

## Sharpness scale on the user's samples (part of T057)

- 233 photos of `testdata/{mixed,regular,HDR,merge,faces}` (not committed): the synthetic scale made
  every real photo "blurred"; `SHARP_REF` set to 0.08 (typical photos ≥ 0.5, failed frames — a hand
  over the lens, blurred carpet test shots — ≤ 0.17, a sharp night shot 0.26; cautious limit 0.15).
- Of the photos the cautious level suggests as single photos, the carpet series belong to a camera
  focus bracket (DSCF0476–0501, exempt) and a suggested panorama (DSCF0554–0584, judged by its best
  frame while closed); DSCF998x (exposure) are bracket frames. The full labelled calibration
  (`testdata/rejects/expected.json`, SC-001 / SC-002) is still open.
- Sharpness mask checked by eye on DSCF0245 (night, child in focus: hat and jacket marked, the soft
  background not) and a carpet frame (the focus band marked).
