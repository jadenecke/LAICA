# Quickstart: Anonymous Mode (feature 013)

Validation scenarios. Automated checks run with the usual commands; the walkthrough (N1–N6) is done
with the user. Test photos are copies of `testdata/` in a temporary folder; the trace checks use
temporary data and cache folders (`LAICA_DATA_DIR`, `LAICA_CACHE_DIR`) so the user's real LAICA
data is never touched.

## Automated

```bash
.venv/bin/ruff check . && .venv/bin/mypy
.venv/bin/pytest                      # incl. tests/unit/test_anonymous_dataset.py, tests/ui/test_anonymous_mode.py
.venv/bin/pytest tests/perf -m perf -k anonymous   # SC-004 (idle machine)
```

## Walkthrough

| # | Steps | Expected |
|---|---|---|
| N1 | Mod+Alt+O, pick a test folder, save the dataset outside it | Title and status bar say "Anonymous"; the dataset file exists ([shortcuts](contracts/keyboard-shortcuts.md)) |
| N2 | Pick a location inside the photo folder | Refused |
| N3 | Mark, rate, group, let the analysis run, name a person; quit | LAICA's recent folders do not list the folder; next start does not reopen it; only the dataset file is in its directory ([dataset-file](contracts/dataset-file.md)) |
| N4 | Open the same folder normally | None of the anonymous marks or names appear |
| N5 | Mod+Alt+Shift+O, pick the dataset | Everything from N3 is back |
| N6 | Mod+Alt+Shift+Delete, confirm | Session closes; the file is gone ([trace-guarantees](contracts/trace-guarantees.md)) |
