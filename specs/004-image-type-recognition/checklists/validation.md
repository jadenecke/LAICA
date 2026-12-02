# Validation: Image Type Recognition

## Baseline (T001, 2026-12-03, branch 004-image-types before any change)

- `ruff check .`: all checks passed; `mypy src/laica/core`: no issues (15 files).
- `pytest`: 600 passed, 2 skipped (opt-in cross-volume export and real trash), 9 deselected (perf).
- `pytest tests/perf -m perf`: 8 passed, 1 failed — `test_zoom_wheel_updates` drift 3.4 px
  (budget 2 px). Known from feature 002/003 and present on main; not caused by this feature.
