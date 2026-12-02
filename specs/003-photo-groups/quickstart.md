# Quickstart: Validating Photo Groups, Comparison and Export

**Feature**: [spec.md](spec.md) · **Contracts**: [contracts/](contracts/)

## Prerequisites

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m tests.tools.make_sample_folder /tmp/laica-groups --groups   # bursts, singles, two days
```

The `--groups` option (added by this feature) writes synthetic JPG and JPG+RAW photos with
capture times and image content laid out as: three bursts (12, 6 and 4 frames), a scene change
within one second, the same scene again after 3 minutes, a slow pan (32 frames, split where the
view has drifted), eight singles, and a second day. A `groups.json` next to it lists the expected groups.

## Automated checks

```bash
.venv/bin/ruff check .
.venv/bin/mypy src/laica/core
.venv/bin/pytest tests/unit/test_similarity.py tests/unit/test_grouping.py tests/unit/test_export.py
.venv/bin/pytest tests/ui/test_groups.py tests/ui/test_compare.py tests/ui/test_export_dialog.py
.venv/bin/pytest tests/ui/test_shortcut_contract.py
.venv/bin/pytest                                   # everything (no network)
.venv/bin/pytest tests/perf -m perf                # adds P7–P9 below
```

## Manual scenarios

Run `.venv/bin/python -m laica /tmp/laica-groups`.

| # | Scenario | Expected |
|---|----------|----------|
| Q1 | Open the folder | Thumbnails first; bursts appear as tinted bands soon after; after refinement the groups match `groups.json`; the selection never jumps |
| Q2 | Alt+Down / Alt+Up | Selection jumps group by group; the sidebar shows group name and "n of m" |
| Q3 | M, Shift+M, S, Alt+Right on a photo | Merge, merge back, split, move; each step visible at once; Mod+Z undoes them in order |
| Q4 | Drag two photos onto another group, then onto a group boundary | Join that group; then a new group appears there |
| Q5 | F2, type "Heron take-off", Enter; reopen the folder | Name shown in the pill and sidebar; kept after reopening |
| Q6 | Mod+Shift+G, confirm | Manual changes and names gone; undo brings them back |
| Q7 | Rate 6 photos of the 12-burst with 3★; select one of them; C | 2×2 grid, "1–4 of 6"; PageDown shows 5–6 |
| Q8 | In the comparison: X twice, Mod+Z once, then Enter | Grid refills after each X (photos rejected); undo restores one at its place; Enter marks the remaining photos kept (Esc would leave without marking) |
| Q9 | Comparison: pinch / Mod+wheel on one tile; swipe | All tiles zoom to the same spot; swipe pans while zoomed, slides at fit |
| Q10 | Mod+4, then Shift+3, then Mod+3 + Esc | Unrated only; switching to ≥3★ clears unrated; unmarked filter; Esc clears; sidebar chips highlight |
| Q11 | Mark some photos kept, leave some unmarked; Mod+E | Overview: folders per group + Singles, counts, sizes, unmarked warning; Move disabled until the checkbox is ticked |
| Q12 | Confirm the export to a folder on the same disk, then one on a USB stick | Kept photos (with RAW and XMP) in the right sub-folders, byte-identical; rejected/unmarked still in the source; gallery shows the rest; summary opens the target |
| Q13 | Export again into the same target with a renamed photo clash | Existing group folders and `Singles` reused ("adds to existing folder"); nothing overwritten; ` (2)` file names shown in the overview and used |
| Q14 | Turn the bands off (Shift+G) | Plain gallery as before; on again restores the bands |
| Q15 | G; zoom with pinch / − / +; resize the window | Every group on its own row(s) under a header; columns follow size and width |
| Q16 | In the group gallery: P on the best frame, Shift+X; then Mod+Shift+X on another group; header buttons | Unmarked frames rejected and the next group selected; the whole group rejected; buttons do the same; Mod+Z undoes each in one step |
| Q17 | Watch the bottom-left panel in gallery, group gallery, large view, comparison; press H | Keys for each mode; H hides / shows it |

## Performance budgets (tests/perf)

| Id | Budget | Measure |
|----|--------|---------|
| P7 | Time-only grouping of 1,000 photos visible ≤ 3 s after the metadata pass | From `metadata_settled` to groups shown |
| P8 | Descriptors + refined grouping of 1,000 photos ≤ 120 s, CPU only; GUI stall ≤ 50 ms meanwhile | Pool throughput, longest GUI stall |
| P9 | Merge / split / move / comparison slide / remove reflected ≤ 100 ms | Key press to repaint |
| P1–P6 | Unchanged from features 001/002 | Must not regress with grouping on |

## Platform notes to check

- Windows: export into a folder containing a file named like a clash; reserved names (`CON`) as
  a group name; move to another drive letter.
- Linux: export to a FAT-formatted USB stick (no hard links → copy-verify-remove path).
- macOS: same-volume move uses link/unlink; check Finder shows the result immediately.
