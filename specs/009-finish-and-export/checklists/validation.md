# Validation: Finish and Export

## Baseline (T001, 2026-12-09, branch `009-finish-and-export` at the start)

- `ruff check .`: all checks passed.
- `mypy` (strict, whole `laica` package): no issues in 90 source files.
- `pytest`: 1138 passed, 2 skipped, 14 deselected.
- Finalize / export tests that the Finish overview must keep covering:
  `tests/ui/test_finalize_dialog.py`, `tests/ui/test_finalize.py`, `tests/ui/test_export_dialog.py`,
  `tests/unit/test_export*.py`, `tests/unit/test_finalize_*.py`.
