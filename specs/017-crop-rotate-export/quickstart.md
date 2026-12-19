# Quickstart / validation: feature 017

Always offscreen with temporary LAICA folders for automated runs:

```sh
export QT_QPA_PLATFORM=offscreen LAICA_DATA_DIR=$(mktemp -d) LAICA_CACHE_DIR=$(mktemp -d)
.venv/bin/ruff check . && .venv/bin/mypy && .venv/bin/pytest -q
.venv/bin/pytest -q -m perf tests/perf/test_decision_latency.py
```

Manual checks use a copy of `testdata/mixed` (never the original folder; the export moves files).

| # | Scenario | Steps | Expected |
|---|----------|-------|----------|
| Q1 | Rotate (US1) | select 3 photos, Mod+Alt+Right; reopen the folder; Mod+Z | tiles turn at once; still turned after reopening; undo turns all 3 back; files unchanged (`shasum` before / after) |
| Q2 | Crop (US2) | large view, R, A to 3:2, drag, Enter; R again; Backspace, Enter | tile and view cropped; tool shows the whole picture with the frame; reset removes the crop |
| Q3 | Overlays | crop + rotate a photo with a face; Shift+F; Shift+S | frames and mask sit on the face / sharp areas |
| Q4 | Export extras (US3) | crop a JPEG+RAW and a RAW-only photo, keep, Finish to an empty folder | originals byte-identical; one `_crop.jpg` (JPEG+RAW photo) with the crop's pixel size (±1 px); two `.xmp` (the RAW-only photo: sidecar only) |
| Q5 | Sidecar in other programs | open the exported RAW in darktable (Lightroom import) or Lightroom | opens cropped and turned as in LAICA; Affinity shows rating only (known) |
| Q6 | Flat export (US4) | Finish, Alt+F, export a folder with groups and a stack | target has no sub-folders; names unique; numbering continuous with the prefix |
| Q7 | Comparison grid (US5) | C on a group of 12, Alt+Plus to 12 | 12 shown; P / X / ratings / Z act on the focused photo; size remembered |
| Q8 | Duplicates first (US6) | folder with a copied photo; watch the task list | "Checking for duplicates" finishes before faces / quality start; the copy gets no faces / quality / description; D (take back) → it is analysed |
| Q9 | Decisions (US7) | perf test; a real 8,000-photo folder on a USB drive | ≤ 100 ms at 1,000 suggestions; keys respond at once |
| Q10 | Anonymous mode | Q1, Q2 in an anonymous session | edits only in the dataset (trace test passes) |
