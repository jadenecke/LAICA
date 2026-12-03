# Validation: Image Type Recognition

## Baseline (T001, 2026-12-03, branch 004-image-types before any change)

- `ruff check .`: all checks passed; `mypy src/laica/core`: no issues (15 files).
- `pytest`: 600 passed, 2 skipped (opt-in cross-volume export and real trash), 9 deselected (perf).
- `pytest tests/perf -m perf`: 8 passed, 1 failed — `test_zoom_wheel_updates` drift 3.4 px
  (budget 2 px). Known from feature 002/003 and present on main; not caused by this feature.

## Calibration on testdata/mixed (T052, 2026-12-03)

`python -m tests.tools.stack_report testdata/mixed --expect mixed`: **21 of 21 stacks as expected,
0 differences** (20 camera stacks with the right kind and cover, the hand-held panorama
DSCF0554–0584 as one suggested stack of 31 frames, 39 single photos).

Panorama candidate runs (phase correlation of 256 px greyscale previews):

| Run | Frames | Span along / across | Weakest peak |
|-----|--------|---------------------|--------------|
| DSCF0554–0584 (hand-held panorama, CL burst) | 31 | −3.95 / +0.19 | 0.027 |
| DSCF0363–0399 (singles, CL and CH bursts) | 34 | −0.02 / +0.04 | 0.028 |

One step of the panorama (0578→0579, dark frames) has a peak of 0.027 and a spurious sideways
shift of 0.16; with the first provisional rule it broke the whole run. Changed: steps with a peak
below `PANO_PEAK` = 0.08 are *uncertain* (they keep the run together but neither count nor fail;
at most `PANO_UNCERTAIN` = 25 % of the steps). Unmarked brackets need steps of at least 2/3 EV
(`PATTERN_MIN_STEP_EV`) so auto-exposure wobble of 1/3 EV never qualifies. Other constants
unchanged; `STACKS_VERSION` 1.

## Multi-row panoramas (2026-12-03, user request)

Serpentine hand-held panoramas (left → right, tilt, right → left; any number of rows) are joined
into one suggested stack (contract stack-rules.md rule 7). Tested with given steps (two and three
rows, reverse order, an uncertain step inside a row, back-and-forth without tilt, non-overlapping
rows, two panoramas a minute apart) and with real phase-correlation measurements of a generated
scene: rows overlapping by half are joined; rows overlapping by 10 px cannot be measured at the
tilt and stay separate. `testdata/mixed` unchanged: 21 of 21. **No real two-row sample yet**
(tasks.md T065).

## Final checks (T062, 2026-12-03)

- `ruff check .`: all checks passed; `mypy src/laica/core`: no issues (19 files).
- `pytest`: 821 passed, 2 skipped (opt-in cross-volume export and real trash), 11 deselected.
- `pytest -m samples tests/integration/test_user_samples.py`: 8 passed (HDR, merge, regular,
  mixed incl. the full reference list).
- `pytest tests/perf -m perf`: 10 passed, 1 failed — the known wheel-zoom drift (3.4 px, budget
  2 px; on main since feature 002). New 004-P10: maker notes 0.02 ms per file, stacks for 1,000
  photos 3 ms, 1,000 panorama shifts 0.7 s, stack open / close / decide p95 64 / 45 / 24 ms.
- Real window on `testdata/mixed` (offscreen): metadata settled 2.4 s with the 20 camera stacks
  shown; after the analysis 21 of 21 stacks as expected, 60 tiles (39 singles + 21 stacks),
  8 groups, no stack split across groups.
