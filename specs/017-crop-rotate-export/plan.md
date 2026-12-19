# Implementation Plan: Rotate, crop, flat export, larger comparison, duplicates first

**Branch**: `017-crop-rotate-export` | **Date**: 2026-12-19 | **Spec**: [spec.md](spec.md)

## Summary

A **photo edit** (quarter turns + optional crop in fractions of the displayed picture) is stored in
an additive catalog table `item_edit` and kept on `Item.edit`. A pure module `core/edits.py` maps
between full-image, displayed and cropped coordinates; every view (gallery delegate and its layout,
loupe, comparison) draws through one `ui/edit_view.py` helper, so overlays follow. Rotation and crop
changes are `EditChange`s in the shared undo history. The crop tool is a mode of the large view
(context K). The export gains **extras**: `plan_export` names a `_crop.jpg` (photos with a JPEG) and a `.xmp` (photos with a RAW) per kept
cropped photo; `execute` calls an injected renderer (UI: a worker process,
`imaging/crop_render.crop_jpeg_task`: Pillow, from the JPEG; RAW files are not developed)
and writes the sidecar (`core/xmp_sidecar.py`, pure). `plan_export(flat=True)` puts everything into
the target itself. The comparison's fixed `PAGE = 4` becomes a per-session grid size (1–16,
preference `compare.grid`). The analysis chain becomes **metadata → size-candidate hashes →
descriptors → grid-candidate hashes → (faces, subjects, quality, descriptions, panoramas)**, with an
`analysis_excluded()` set (unanswered / confirmed duplicates) that every analysis controller
filters by and that restarts them when it shrinks ([research](research.md)).

The decision latency (US7) was fixed before this feature (`267f83b`); this plan adds its perf test.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: PySide6, Pillow, rawpy (LibRaw), numpy —
all already used; no new dependency

**Storage**: catalog additive table `item_edit` (SCHEMA_VERSION stays 7, like 015/016); preferences
`finish.flat`, `compare.grid`

**Testing**: pytest (unit: `core/edits` geometry, `core/xmp_sidecar`, `plan_export` extras and flat,
analysis exclusion order; UI: rotate / crop / undo / persistence, compare grid sizes, export writes
JPEG + XMP, duplicates-first job order); perf test for decision latency (`tests/perf`, marked `perf`)

**Target Platform**: macOS, Windows, Linux (constitution VIII)

**Project Type**: desktop app

**Performance Goals**: rotate ≤ 100 ms to repaint (SC-001); comparison at 16 per page as fast per
photo as at 4 (SC-005); decision ≤ 100 ms at 1,000 suggestions (US7)

**Constraints**: never write into photo folders (only the confirmed export target); analyses on the
unrotated whole image (FR-005); core stays Qt-free and imaging-free (renderer injected); every new
writer to LAICA's folders goes through `self.store` (013 trace guarantees) — the new table is in
the catalog / dataset, nothing else is written

**Scale/Scope**: 7 user stories; ~6 new modules, ~15 touched

## Constitution Check

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | No network; renders locally | ✅ |
| II. Suggest, Never Decide | Duplicates are only skipped for analysis, still a suggestion the user answers; edits are the user's | ✅ |
| III. No Silent Deletion | Originals moved exactly as before; extras are new files in the confirmed target, never overwriting; nothing removed | ✅ |
| IV. Fast and Responsive | Edits are paint-time transforms; renders in a worker process during the export; decisions off the GUI thread; perf test | ✅ |
| V. CPU-First | Pillow / LibRaw / OpenCV on the CPU | ✅ |
| VI. Stack-Aware | JPEG+RAW is one photo: one edit, one cropped JPEG (from the JPEG), one sidecar (for the RAW); closed stack: edit on the shown frame | ✅ |
| VII. Keyboard-First | Rotate, crop tool (all its actions), flat toggle, grid size: shortcuts (contracts/keyboard-shortcuts.md) | ✅ |
| VIII. Portability | Pure-Python geometry; libraries already cross-platform | ✅ |
| IX. Minimal Design | Crop tool reuses the large view; grid size like the gallery slider | ✅ |

Post-design re-check: unchanged (no violations; Complexity Tracking empty).

## Design

### Edits (US1, US2)

- `core/models.py`: `PhotoEdit(turns: int = 0, crop: CropRect | None = None)` frozen;
  `CropRect(x, y, w, h)` fractions of the displayed picture (EXIF orientation and user turns
  applied); `Item.edit: PhotoEdit` (default none); `EditChange(edits: {key: (old, new)})` in the
  undo history (`DecisionHistory.apply_edits`, `write_edits` queued like groups).
- `core/edits.py` (pure): `rotate(edit, quarter)` turns the crop with the picture;
  `display_size(w, h, orientation, edit)`; `crop_pixels(edit, full_w, full_h)`;
  `to_display(point, …)` / `from_display(…)` for overlays; `stored_crop(edit, orientation)` — the
  crop in the stored image's frame plus the combined orientation, for the sidecar; aspect presets
  and `constrain(rect, ratio, min_px)`.
- `session_store`: additive `item_edit(folder_path, base_key, turns, cx, cy, cw, ch)`;
  `load_edits`, `save_edits`; loaded in the open worker, kept in anonymous datasets (same store).
- Display: `ui/edit_view.py` — `edited_image(img, edit)` (QImage rotate + copy of the crop rect,
  cached per key+edit in the thumbnail LRU) and `overlay_transform(edit, …) → QTransform` for
  frames / mask; used by `gallery_delegate`, `loupe_view`, `compare_view`; `gallery_view.flow_slots`
  takes the displayed aspect (`edits.display_size`) so rotated / cropped tiles get their width.
- Crop tool: `ui/crop_tool.py`, an overlay mode of the loupe (context **K**): whole picture, dimmed
  outside the frame, handles, rule-of-thirds lines; keys for move / resize, aspect cycle, portrait
  / landscape, apply (Enter), cancel (Escape), reset.
- Analyses unchanged (they read files, not edits).

### Export extras and flat export (US3, US4)

- `ExportEntry.extras: tuple[ExportExtra, ...]`, `ExportExtra(kind: "jpg" | "xmp", name: str,
  estimated_bytes: int)`; planned in `make_folder` with the same `taken` set (JPG: clash suffix;
  XMP: skipped + `ExportEntry.notes` when taken); the overview lists counts and bytes; the target
  check counts them.
- `execute(plan, confirmation, …, render=None)`: after a photo's files are moved, extras are written
  into the same folder: the cropped JPEG via `render(source_paths_in_target, edit, dest_tmp)` then atomic rename
  (`.part` + `os.replace`, never over an existing name — `os.link`/`O_EXCL` check); XMP text via
  `xmp_sidecar.write` (O_EXCL). A failing extra marks `PhotoResult.extra_errors`, never undoes the
  move. Writes happen only inside the target (export.py remains the only writer outside LAICA's
  folders; no file is removed except its own `.part`).
- `imaging/crop_render.crop_jpeg_task`: the photo's JPEG → Pillow, upright, turns, crop, JPEG
  (quality 95, ICC + EXIF kept, orientation 1). RAW-only photos: no picture, the sidecar only.
- `core/xmp_sidecar.py` (pure): Adobe XMP packet with `crs:HasCrop`, `crs:CropLeft/Top/Right/
  Bottom` (stored frame), `crs:CropAngle 0`, `tiff:Orientation` (EXIF ⊕ turns), `xmp:Rating`.
- Flat: `plan_export(..., flat=True)` → one `ExportFolder(name="")`, no stack sub-folders,
  gallery order; `execute` treats `""` as the target itself. Finish dialog switch "All into one
  folder" (preference `finish.flat`, Alt+F).

### Comparison grid (US5)

- `ComparisonSession.per_page` (default from `compare.grid`, 4); `GRID_SIZES = (1, 2, 4, 6, 9, 12,
  16)`; `layout(n, w, h) → (cols, rows)` picks the most even cells for the photos' aspect; paging
  by `per_page`; top-bar stepper (− n +); keys Alt+Minus / Alt+Plus; previews requested at the
  cell size (smaller cells use the gallery thumbnails first).

### Duplicates first (US6)

- `DuplicatesController.update(stage)`: after `metadata_settled` it hashes the **size candidates**
  (no descriptors needed); after the descriptors the **grid candidates**. `done` is true when both
  stages have nothing pending.
- `AnalysisMixin.analysis_excluded() → set[str]`: keys in `duplicates.copy_of` whose suggestion
  state is not DISMISSED for COPY, empty when duplicate detection is off (`rejects.duplicates` /
  COPY in `rejects.off`).
- Descriptors-done hook: calls `duplicates.update()`; the other starts (`queue_pano_pairs`,
  `people.start`, `subjects.start`, `rejects.start`, `descriptions.start`) move to
  `start_analyses()`, called when `duplicates.done` turns true (and directly when duplicate
  detection is off). Each controller's `todo` skips `analysis_excluded()`; pano pairs skip pairs
  with an excluded frame.
- When the excluded set shrinks (suggestion taken back, detection switched off, a copy no longer
  a copy), `start_analyses()` runs again (the controllers skip what is done).

### Decision latency (US7)

- Done in `267f83b`. Add `tests/perf/test_decision_latency.py` (8,000 synthetic photos, all
  suggested; 1,000 suggested), marked `perf`.

## Project Structure

```text
src/laica/
├── core/
│   ├── edits.py            # new: edit geometry (pure)
│   ├── xmp_sidecar.py      # new: Camera Raw XMP packet (pure)
│   ├── models.py           # PhotoEdit, CropRect, Item.edit, EditChange
│   ├── history.py          # apply_edits / undo / redo, write_edits
│   ├── session_store.py    # item_edit table, load_edits / save_edits
│   └── export.py           # extras, flat, render callback
├── imaging/crop_render.py  # crop_jpeg_task
└── ui/
    ├── edit_view.py        # new: edited images and overlay transforms
    ├── crop_tool.py        # new: crop overlay (context K)
    ├── gallery_delegate.py, gallery_view.py, loupe_view.py, compare_view.py
    ├── finish_dialog.py, export_panel.py   # flat switch, extras in the overview
    ├── duplicates.py       # two stages, done
    └── window/ analysis.py (analysis_excluded, start_analyses), groups.py, viewer.py (rotate, crop)
tests/unit/test_edits.py, test_xmp_sidecar.py, test_export_extras.py, test_analysis_order.py
tests/ui/test_rotate_crop.py, test_compare_grid.py, test_export_crop.py, test_duplicates_first.py
tests/perf/test_decision_latency.py
```

**Structure Decision**: geometry and the sidecar are pure core modules; rendering is imaging,
injected into the export so `core` keeps its layering.

## Complexity Tracking

None.
