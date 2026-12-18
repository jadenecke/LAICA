# Validation: Duplicates and Folder Separation (feature 015)

## Baseline (T001, 2026-12-18, branch at main fb48a82)

- `ruff`, `mypy` clean; `pytest` 1395 passed (last full run on main)

## Folder separation (US1)

- Off: no headings, groups across folders (Card2 + Card10 of one minute become one series), no
  folder labels; remembered per folder; on again: groups by folder, user groups split ✅

## Duplicates (US2)

- Synthetic: renamed byte copy, EXIF/orientation-stripped copy, re-dated copy found; a one-pixel
  difference and another scene not; a JPEG+RAW pair beats a JPEG-only copy; RAW backups match ✅
- `testdata/mixed` (224 real photos): 0 candidates, 0 duplicates. First version reported 19 false
  duplicates — Fujifilm brackets of one exposure share the RAW data but not the JPEG — fixed by
  requiring every shared file kind to match; it also read 181 photos in full — candidates now use
  the stored-orientation grid with `GRID_DIFF` 0.14 (different photos ≥ 0.15, RAW preview vs its
  JPEG ≤ 0.12) and JPEG sizes only (uncompressed RAW files all have one size)
- Copies of real camera files (scratchpad, from `testdata`): a renamed JPEG, a RAW-only backup and
  an EXIF-stripped JPEG of one pair found; the bracket pair not ✅
- Candidate search for 6,000 photos of one size: 0.19 s (SC-002 ✅)

## Checks

- `ruff`, `mypy` (110 files) clean; `pytest` 1406 passed, 2 skipped, 19 deselected
- UI tests switch the "Duplicate" reason off by default (synthetic photos share one image)
