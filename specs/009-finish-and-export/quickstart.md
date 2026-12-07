# Quickstart: Validating Finish and Export

## Prerequisites

- `.venv` set up (`.venv/bin/pip install -e ".[dev]"`).
- Only work on a **copy** of a test folder: `cp -R testdata/mixed "$TMPDIR/laica-009"`. Never point
  the app at private photo folders.

## Automated checks

```sh
.venv/bin/ruff check .
.venv/bin/mypy
.venv/bin/pytest
.venv/bin/pytest tests/unit/test_finish.py tests/unit/test_export_names.py tests/ui/test_finish_dialog.py \
  tests/ui/test_finish_group.py tests/ui/test_auto_advance.py tests/ui/test_compare_zoom.py
.venv/bin/pytest tests/perf -m perf   # comparison zoom and key → mark budgets unchanged
```

## Walkthrough (W1–W6)

Run `.venv/bin/python -m laica "$TMPDIR/laica-009"`.

**W1 — Finish the whole folder (US1)**
1. Keep some photos, reject some, leave some unmarked.
2. Press `Mod+Enter`. Expected:
   - one overview with an export part (folders, final names with a date + number prefix);
   - a Trash part listing every file of each rejected photo;
   - "N unmarked photos stay".
3. Tick the confirmation box, then press `Mod+Enter`. Expected:
   - the kept photos are in the export folder;
   - the rejected photos are in the system Trash;
   - the unmarked photos are still in the copy, with their names unchanged.

   See [finish-overview.md](contracts/finish-overview.md).

**W2 — One part only**
- With nothing rejected, Finish runs the export alone.
- With `Alt+E` switched off, only the Trash part runs. The overview never blocks.

**W3 — Finish one group (US2)**
1. Decide every photo of one group.
2. Press `Mod+Shift+Enter`. Expected: the overview shows only that group's photos.
3. Finish. Expected: the group leaves the gallery.
4. Try `Mod+Shift+Enter` on a group with an undecided photo. Expected: a message gives the
   count, and the first undecided photo is selected.

**W4 — Numbering across finishes (US3)**
- Finish a second group into the same export folder. Expected: its numbers continue after the
  first group's highest number, with no clash.
- Turn `Alt+N` off for one finish. Expected: original names.

  See [export-names.md](contracts/export-names.md).

**W5 — Auto-advance (US4)**
1. Turn auto-advance on (`A`).
2. Keep every second photo, then go back to the first undecided photo and press `P`. Expected:
   the selection jumps over the kept photos to the next undecided photo.
3. Do the same in the large view.
4. Decide the last undecided photo. Expected: "All photos are decided".

**W6 — Comparison zoom (US5)**
1. Open a comparison (`C`).
2. Mod+wheel over one photo. Expected: only that photo zooms; dragging pans it alone.
3. Press `L` (Link zoom). Expected: all photos take that zoom and move together.
4. Press `L` again. Expected: they move separately again.
5. Reopen the comparison. Expected: the Link setting is remembered.

  See [comparison-zoom.md](contracts/comparison-zoom.md).
