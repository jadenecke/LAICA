# Validation: Anonymous Mode (feature 013)

All tests use temporary LAICA data and cache folders; the user's real LAICA data is never opened.

## Baseline (T001, 2026-12-18, branch `013-anonymous-mode` at main a719a5e)

- `ruff check .`: all checks passed · `mypy`: no issues (104 files)
- `pytest`: 1356 passed, 2 skipped, 18 deselected; 1 failure caused by this feature's first file
  appearing during the run (`test_removal_isolation` flagged `core/anonymous.py`, since allowed by
  the user's decision of 2026-12-18 for identified dataset files only)

## Implementation checks

- Trace test (SC-001): a full anonymous session (marks, grouping with descriptors, status box,
  shutdown) leaves the temporary LAICA data and cache folders byte-identical (SQLite `-wal`/`-shm`
  housekeeping files aside); the folder name and photo names appear in neither ✅
- Deleting the dataset (SC-002): the vault folder is empty afterwards, data and cache folders
  unchanged, no folder or photo name in them ✅
- No inflow (SC-003): general decisions and a named person do not appear in the anonymous
  session; the dataset contains neither; anonymous marks do not appear in normal mode ✅
- Reopen (SC-005): decisions and groups restored; a moved folder is located and re-keyed ✅
- SC-004 (P1 anonymous, machine under load, load average ≈ 10): first thumbnails 0.35 s (normal
  first opening 0.40 s) ✅; the P4 stall budget failed at 103 ms in the same run for the normal
  opening (open item since feature 011, not related to this feature)
- Qt's own file dialog: a probe with Qt's settings redirected to a temporary folder showed no write
- `ruff check .`: all checks passed · `mypy`: no issues (105 files)
- `pytest`: 1379 passed, 2 skipped, 19 deselected; `pytest -m samples`: 8 passed
- Walkthrough N1–N6 (quickstart.md): open — to do with the user.

## User Story 5: Settings ▸ Storage and "Delete all LAICA data" (2026-12-18)

- Inventory lists LAICA's own files (databases with their temporary files as one entry); other
  files in LAICA's folders are marked and kept; a wrong word deletes nothing; "confirm" deletes the
  rest and LAICA closes (photos untouched) ✅
- `ruff`, `mypy` clean · `pytest`: 1385 passed, 2 skipped, 19 deselected
