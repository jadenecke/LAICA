# Validation: Subfolders (feature 012)

Test trees are synthetic (tests/helpers/trees.py) or copies of `testdata/` photos in a temporary
folder; no private folder is opened.

## Baseline (T001, 2026-12-17, branch `012-subfolders` at main 9e6adb0)

- `ruff check .`: all checks passed · `mypy`: no issues (103 files)
- `pytest`: 1317 passed, 2 skipped (opt-in), 17 deselected (perf / samples / models)

## Implementation checks

- SC-001 (P1 with a tree, T039; machine under load, load average ≈ 7): first thumbnails flat
  0.39 s, tree of 10 subfolders 0.40 s (≤ 3 s, within 10 % ✅); longest stall flat 50 ms, tree
  51 ms — the P4 budget (50 ms) is borderline for both on this machine (open item since 011).
- `ruff check .`: all checks passed · `mypy`: no issues (104 files)
- `pytest`: 1357 passed, 2 skipped (opt-in), 18 deselected; `pytest -m samples`: 8 passed
- Regression `testdata/mixed` (flat, SC-003): content grouping gives 9 groups, as before the feature
- Walkthrough F1–F6 (quickstart.md): open — to do with the user.
