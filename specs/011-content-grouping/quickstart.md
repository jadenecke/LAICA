# Quickstart: Content-Aware Grouping (feature 011)

Validation guide. Rules: [contracts/grouping-rules.md](contracts/grouping-rules.md); data:
[data-model.md](data-model.md).

## Prerequisites

- Description models installed (feature 010; Settings ▸ AI and people ▸ Download models…).
- "Describe photos" switched on.
- Automated checks: `.venv/bin/ruff check .`, `.venv/bin/mypy`, `.venv/bin/pytest`.

## Automated

| # | Command | Expected |
|---|---------|----------|
| A1 | `pytest tests/unit/test_grouping.py` | Version 4 fixtures unchanged with `content=None`; rule 4c fixtures pass |
| A2 | `pytest tests/ui/test_content_grouping.py` | Regroup when a day is fully described; user groups unchanged; selection kept |
| A3 | `pytest tests/perf -m perf -k p16` | Suggest with content for 1,000 photos < 0.5 s (SC-003) |

## Manual (walkthrough)

| # | Step | Expected |
|---|------|----------|
| G1 | Copy `testdata/mixed` to a new folder, open it, let describing finish (Mod+Shift+J) | Groups appear at once; once the day is described they are refined; the selected photo stays selected |
| G2 | Compare with descriptions off (Settings) and reopen | Groups as before this feature (version 4) |
| G3 | Merge two groups, then let descriptions arrive (new copy) | The merged group stays as you made it |
| G4 | Group gallery (G) | Content names follow the new groups; renamed groups keep their names |

## Calibration (private shoot C; further shoots later)

1. The shoot's hand-made groups are in LAICA's catalog; close LAICA first.
2. Run `.venv/bin/python -m tests.tools.grouping_report <shoot> --content --describe-cache <tmp file>`
   and then with `--sweep`. Write the output and the cache to a temporary folder, never into the
   repository or the photo folder.
3. Record only "private shoot C", counts and metrics in `checklists/validation.md` (no path, name,
   file names or subject). The user can run the same commands on other labelled shoots.

Targets: corrections ≥ 25 % fewer than version 4 (SC-001); wrong joins ≤ 2 %, kept/repairable ≥
87 % (SC-002). Results go to `checklists/validation.md`.
