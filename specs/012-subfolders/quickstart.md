# Quickstart: Subfolders (feature 012)

Validation scenarios. Automated checks run with the usual commands; the walkthrough (F1–F6) is done
with the user. Test trees are built in a temporary folder from copies of `testdata/` photos; no
private folder is opened.

## Prerequisites

- `.venv` installed (`.venv/bin/pip install -e ".[dev]"`).
- A test tree (script in the tasks, or by hand):
  ```text
  tree/
  ├── 3 photos
  ├── Card2/   5 photos (same minute as Card10)
  ├── Card10/  5 photos
  │   └── Detail/  2 photos
  ├── .hidden/ 2 photos
  └── @eaDir/  2 photos
  ```

## Automated

```bash
.venv/bin/ruff check . && .venv/bin/mypy
.venv/bin/pytest                         # unit + UI, incl. tests/ui/test_subfolders.py
.venv/bin/pytest tests/perf -m perf -k p1_p4   # SC-001 with the tree fixture (idle machine)
```

Expected: all pass; P1 for the tree within 10 % of the flat folder of the same size.

## Walkthrough

| # | Steps | Expected |
|---|---|---|
| F1 | Open `tree/` | 15 photos (not the 4 in `.hidden` / `@eaDir`); headings `tree`, `Card2`, `Card10`, `Card10 › Detail` in that order ([folder-order](contracts/folder-order.md)) |
| F2 | Wait for groups; open the group gallery (G) | No group mixes folders, though Card2 and Card10 were shot in the same minute; folder headings above the group headers |
| F3 | Drag a Card2 photo onto a Card10 group | Refused: "Groups stay within their folder"; nothing changes |
| F4 | `Mod+Alt+Down` three times, then `Mod+Alt+Up`; repeat in the large view | Selection moves to the first photo of each folder in turn ([keyboard-shortcuts](contracts/keyboard-shortcuts.md)) |
| F5 | Keep photos in groups of each folder and a few singles, reject one in `Card10/Detail`; Finish | Group names start with `Card2 · `, `Card10 · `, `Detail · `; the export folder holds only group folders and one `Singles` (no `Card2/` etc.); the overview names each rejected file's folder; after confirming, the rejected file is in the Trash |
| F6 | Settings ▸ General ▸ Include subfolders off, then on | Off: only the 3 own photos, nothing "missing"; on: all marks in subfolders are back (SC-004) |

Regression: open `testdata/mixed` (flat) — gallery, groups and names exactly as before (SC-003).
