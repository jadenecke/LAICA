# Validation: Content-Aware Grouping (feature 011)

Calibration data is private: the shoot is named only "private shoot C" here; no path, name, file
names or subject. Reports and caches were written to a temporary folder outside the repository.

## Baseline (T001, 2026-12-16, branch `011-content-grouping` at main a8b5cc5)

- `ruff check .`: all checks passed · `mypy`: no issues (103 files)
- `pytest`: 1296 passed, 2 skipped (opt-in), 16 deselected (perf / samples / models)

## Version 4 on private shoot C (T002)

1,027 photos on 9 days, 55 series grouped by hand; catalog read read-only for that folder only.

| | wrong joins | kept / repairable | merges | splits | corrections | groups |
|---|---|---|---|---|---|---|
| without subjects | 4 (3.1 %) | 74.5 % | 76 | 4 | 80 | 127 |
| with subjects (rule 4b) | 1 (0.8 %) | 80.0 % | 72 | 1 | 73 | 126 |

Two photos had no stored look descriptor, so the report treated their day (273 photos) as not
analysed; with those two computed (as the window does) version 4 needs 75 corrections (below).

## Calibration (T017)

See [research C7](../research.md) for the sweep and the remaining errors.

| | wrong joins | kept / repairable | corrections | groups |
|---|---|---|---|---|
| version 4 (subjects on) | 1 (0.8 %) | 80.0 % | 75 | 128 |
| **version 5** (`C_SAME` 0.80, `C_ANCHOR` 0.70, `S_CONTENT_LOOK` 0.55, `C_CHANGE` 0.50) | 2 (1.9 %) | 78.2 % | **57 (−24 %)** | 108 |

- SC-001 (≥ 25 % fewer corrections): 24 % — narrowly missed on this shoot.
- SC-002: wrong joins 1.9 % ≤ 2 % ✅; kept/repairable 78.2 % (target 87 % came from feature 003's
  shoots; version 4 reaches 80.0 % here) — not met.
- SC-004 (descriptions off = version 4): unit tests ✅.
- Regression `testdata/mixed` (unlabelled, no subjects): version 4 11 groups → version 5 8 groups;
  the three joins are rug photos from other angles within 66 s with content ≥ 0.94 (research C2).

## Recalibration on private shoots C, D and E

See [research C8](../research.md). Chosen: `C_SAME` 0.90, `C_ANCHOR` 0.85, `S_CONTENT_LOOK` 0.50,
`C_CHANGE` 0.50, `C_KEEP` off.

| | photos / series | version 4: corrections (wrong joins) | version 5: corrections (wrong joins) |
|---|---|---|---|
| private shoot C | 1,027 / 55 | 75 (1) | 59 (3) |
| private shoot D | 276 / 33 | 66 (0) | 46 (0) |
| private shoot E | 64 / 13 | 13 (1) | 9 (1) |
| **all** | 1,367 / 101 | 154 (2, 0.8 %) | **114 (4, 1.9 %), −26 %** |

- SC-001 ✅ over the three shoots (−26 %); SC-002 wrong joins 1.9 % ✅; kept/repairable 83.2 %
  (version 4 85.1 %; the 87 % target is from feature 003's shoots) — not met.
- Regression `testdata/mixed`: version 4 11 groups → version 5 9 groups (was 8 with the C7 values).

## Implementation checks (T020)

- 011-P16 (SC-003): suggest with content for 1,000 photos 6 ms (≤ 0.5 s) ✅
- `ruff check .`: all checks passed · `mypy`: no issues (103 files)
- `pytest`: 1311 passed, 2 skipped (opt-in), 17 deselected; `pytest -m samples`: 8 passed
- Walkthrough G1–G4 (quickstart.md): open — to do with the user.
