# Validation: Subjects and Objects (feature 007)

## Baseline (T001, 2026-12-04, branch `007-object-recognition` at 72741d8)

- `ruff check .`: all checks passed
- `mypy src/laica/core`: no issues (23 files)
- `pytest`: 1036 passed, 2 skipped (cross-volume export, real trash — opt-in), 13 deselected (perf / samples)
