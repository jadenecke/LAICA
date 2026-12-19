# Tasks: Rotate, crop, flat export, larger comparison, duplicates first

**Input**: Design documents from `specs/017-crop-rotate-export/`
**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: included (project rule: contracts are mirrored by tests; UI tests offscreen with
temporary LAICA folders).

## Format: `[ID] [P?] [Story] Description`

---

## Phase 1: Setup

- [X] T001 Add preference defaults `finish.flat` = "false" and `compare.grid` = "4" (data-model.md Preferences) to `SETTING_DEFAULTS` in src/laica/core/models.py
- [X] T002 [P] Add the new context K (crop tool) to the context list and its label in src/laica/ui/shortcuts.py

---

## Phase 2: Foundational (blocks US1, US2, US3)

- [X] T003 Add `CropRect` (data-model.md CropRect.x, CropRect.y, CropRect.w, CropRect.h), `PhotoEdit` (data-model.md PhotoEdit.turns, PhotoEdit.crop; validation in `__post_init__`), `Item.edit` (data-model.md Item.edit) and `EditChange` (data-model.md EditChange.edits) in src/laica/core/models.py
- [X] T004 [P] Write unit tests for the geometry in contracts/edits-display.md (rotate ×4 = identity, crop turns with the picture, display_size, crop_pixels rounding, full_to_view for every EXIF orientation 1–8 × turns 0–3, stored_crop, constrain with ratio and minimum) in tests/unit/test_edits.py
- [X] T005 Implement src/laica/core/edits.py (`rotate`, `display_size`, `crop_pixels`, `full_to_view`, `stored_crop`, `constrain`, `ASPECTS`) to pass T004
- [X] T006 Add the additive table `item_edit` (data-model.md "Catalog table item_edit") with `load_edits(folder)` and `save_edits(folder, {key: PhotoEdit})` (no-edit rows deleted) in src/laica/core/session_store.py; make sure `anonymous.set_folder` re-keys it in src/laica/core/anonymous.py
- [X] T007 [P] Store tests: round trip, no-edit deletes the row, older schema opens, anonymous dataset keeps edits and re-keys on move, in tests/unit/test_session_store_edits.py
- [X] T008 Add `DecisionHistory.apply_edits(change)`, undo / redo for `EditChange`, `write_edits` (queued by the window like `write_groups`) and `on_edit_change` in src/laica/core/history.py; unit tests in tests/unit/test_history_edits.py
- [X] T009 Load edits in the folder-open worker and set `Item.edit`; wire `history.write_edits` to `_persist_queue` and `on_edit_change` to refresh tiles / loupe / comparison in src/laica/ui/window/folder.py
- [X] T010 Implement src/laica/ui/edit_view.py: `edited_image(img, orientation_applied, edit)` (quarter turns + crop, LRU keyed by key + edit), `overlay_transform(edit, orientation, full_w, full_h, view_rect) -> QTransform`
- [X] T011 Re-run `python -m tests.tools.window_base` after the window changes (src/laica/ui/window/base.py)

**Checkpoint**: edits are stored, undoable and can be drawn.

---

## Phase 3: User Story 1 - Rotate a photo (P1) 🎯 MVP

**Goal**: quarter turns everywhere LAICA shows the photo. **Independent test**: quickstart Q1.

- [X] T012 [P] [US1] UI tests: rotate one / several photos (one undo step), tile width becomes portrait, persists after reopening, files unchanged, anonymous mode keeps it only in the dataset, in tests/ui/test_rotate_crop.py
- [X] T013 [US1] Add `rotate_selection(quarter)` (selected tiles in G, shown photo in L, closed stack → shown frame) in src/laica/ui/window/viewer.py
- [X] T014 [US1] Register `edit.rotate_right` / `edit.rotate_left` (contracts/keyboard-shortcuts.md) with menu entries in src/laica/ui/main_window.py
- [X] T015 [US1] Draw tiles through `edit_view.edited_image` in src/laica/ui/gallery_delegate.py and use `edits.display_size` for cell widths in `flow_slots` in src/laica/ui/gallery_view.py
- [X] T016 [US1] Show the edited preview in the large view; fit / 100 % / zoom on the edited size; face / object / subject frames and the sharpness mask through `overlay_transform` in src/laica/ui/loupe_view.py
- [X] T017 [US1] Same for each comparison tile (zoom, link zoom, mask) in src/laica/ui/compare_view.py
- [X] T018 [US1] Overlay test: a face box on a rotated (and EXIF-rotated) photo lands on the face, in tests/ui/test_rotate_crop.py

---

## Phase 4: User Story 2 - Crop a photo (P1)

**Goal**: crop tool in the large view. **Independent test**: quickstart Q2, Q3.

- [X] T019 [P] [US2] UI tests: open with R (from G opens L), aspect cycle, orientation, keyboard move / resize, apply, cancel, reset, minimum size refused, crop turns with rotation, undo, in tests/ui/test_rotate_crop.py
- [X] T020 [US2] Implement the crop overlay (whole displayed picture with turns, dim outside, handles, thirds lines, mouse drag / resize, ratio via `edits.constrain`) in src/laica/ui/crop_tool.py
- [X] T021 [US2] Crop mode in the large view (enter / leave, context K active while open, apply → `EditChange`) in src/laica/ui/window/viewer.py
- [X] T022 [US2] Register `edit.crop` and all `crop.*` actions (contracts/keyboard-shortcuts.md) in src/laica/ui/main_window.py
- [X] T023 [US2] Cropped display in tile / loupe / comparison (crop part of `edited_image`, zoom on the cropped size) — verify T015–T017 cover crops; fix gaps in src/laica/ui/loupe_view.py and src/laica/ui/compare_view.py

---

## Phase 5: User Story 3 - Export the cropped picture too (P1)

**Goal**: `_crop.jpg` (from the JPEG) + XMP sidecar. **Independent test**: quickstart Q4, Q5.

- [X] T024 [P] [US3] Unit tests for src/laica/core/xmp_sidecar.py (packet per contracts/export-extras.md, values from `edits.stored_crop` for orientations 1, 6, 8 and turns, rating, exclusive create) in tests/unit/test_xmp_sidecar.py
- [X] T025 [P] [US3] Unit tests for planned extras (data-model.md ExportExtra.kind, ExportExtra.name, ExportExtra.estimated_bytes; ExportEntry.extras, ExportEntry.notes; PhotoResult.extra_errors): names with prefix and clash suffix, XMP skipped when taken, none for rotate-only, target check counts bytes, render failure keeps the move and leaves no `.part`, in tests/unit/test_export_extras.py
- [X] T026 [US3] Implement src/laica/core/xmp_sidecar.py (`packet(edit, orientation, rating) -> str`, `write(path, text)` with O_EXCL)
- [X] T027 [US3] Add `ExportExtra`, `ExportEntry.extras/edit/notes`, `PhotoResult.extra_errors`; plan extras in `make_folder`; `execute(..., render=None)` writes extras after a successful move (`.part` + no-clobber rename, O_EXCL sidecar) in src/laica/core/export.py; pass extras through `plan_finish` / `execute` in src/laica/core/finish.py
- [X] T028 [US3] Implement `crop_jpeg_task` (JPEG → Pillow, upright, turns, crop, JPEG with ICC + EXIF, orientation 1; RAW-only → no picture) in src/laica/imaging/crop_render.py; tests in tests/unit/test_crop_jpeg.py
- [X] T029 [US3] Inject the renderer (decode pool, one photo at a time) from the Finish worker and show "N cropped images (≈ X), M sidecars" plus per-photo notes / extra errors in src/laica/ui/finish_dialog.py and src/laica/ui/export_panel.py
- [X] T030 [US3] UI test: crop a JPEG+RAW and a RAW-only photo, Finish to an empty target; originals byte-identical; cropped JPEG size = crop pixels ±1; RAW-only: sidecar only; two sidecars, in tests/ui/test_export_crop.py
- [X] T031 [US3] Update the removal-isolation allowance (only the export's own `.part` inside the target) in tests/unit/test_removal_isolation.py and the rule text in CLAUDE.md

---

## Phase 6: User Story 4 - Flat export (P2)

**Goal**: all into one folder. **Independent test**: quickstart Q6.

- [X] T032 [P] [US4] Unit tests: `plan_export(flat=True)` (data-model.md ExportPlan.flat) gives one folder "", no stack sub-folders, gallery order, unique names, continuous prefix numbers, extras included, in tests/unit/test_export.py
- [X] T033 [US4] Implement `flat` in `plan_export` / `execute` (folder "" = target) in src/laica/core/export.py and pass it in src/laica/core/finish.py
- [X] T034 [US4] Finish dialog switch "All into one folder" (preference `finish.flat`, action `finish.flat_toggle` Alt+F) and an overview without folder rows in src/laica/ui/finish_dialog.py, src/laica/ui/export_panel.py, src/laica/ui/main_window.py
- [X] T035 [US4] UI test: flat export of a folder with groups and a stack, in tests/ui/test_finish_dialog.py

---

## Phase 7: User Story 5 - More photos in the comparison (P2)

**Goal**: 1–16 per page. **Independent test**: quickstart Q7.

- [X] T036 [P] [US5] Unit tests for `GRID_SIZES`, `layout(n, w, h, aspect)` and paging by size (focus stays on the page) per contracts/compare-grid.md, in tests/unit/test_compare_grid.py
- [X] T037 [US5] Replace `PAGE = 4` with `ComparisonSession.per_page`, implement `layout`, paging and painting of n cells, thumbnails first for small cells, in src/laica/ui/compare_view.py
- [X] T038 [US5] Top-bar stepper "− n +" and actions `compare.grid_larger` / `compare.grid_smaller` (Alt+Plus / Alt+Minus), preference `compare.grid`, in src/laica/ui/compare_view.py, src/laica/ui/window/groups.py, src/laica/ui/main_window.py
- [X] T039 [US5] UI test: group of 12 at 12 per page; keep / remove / rating / zoom on the focused photo; size remembered, in tests/ui/test_compare_grid.py

---

## Phase 8: User Story 6 - Duplicates first, not analysed (P2)

**Goal**: contracts/analysis-order.md. **Independent test**: quickstart Q8.

- [X] T040 [P] [US6] UI tests: job order (dups before faces / quality / subjects / descriptions / pano), a copy gets no analysis jobs, taking the suggestion back (D) starts them, detection off analyses everything, in tests/ui/test_duplicates_first.py
- [X] T041 [US6] Two stages in `DuplicatesController` (size candidates after `metadata_settled`, grid candidates after the descriptors) and a `done` property; `duplicates.candidates` split into `size_candidates` / `grid_candidates`, in src/laica/ui/duplicates.py and src/laica/core/duplicates.py
- [X] T042 [US6] Add `analysis_excluded()` and `start_analyses()`; move the starts out of the descriptors-done hook; call `start_analyses()` when duplicates are done, when detection is off, and when the excluded set shrinks (suggestion change, settings change, `copy_of` change), in src/laica/ui/window/analysis.py and src/laica/ui/window/groups.py
- [X] T043 [US6] Skip excluded keys in each controller's `todo`: src/laica/ui/people.py, src/laica/ui/subjects.py, src/laica/ui/rejects.py, src/laica/ui/descriptions.py, and pano pairs in src/laica/ui/window/stacks.py
- [X] T044 [US6] Status task order: "Checking for duplicates" first in src/laica/ui/main_window.py

---

## Phase 9: User Story 7 - Decisions stay instant (P3)

**Goal**: keep the `267f83b` fix. **Independent test**: quickstart Q9.

- [X] T045 [US7] Perf test (marked `perf`): 8,000 synthetic photos, 1,000 suggested → decision ≤ 100 ms; all suggested → ≤ 400 ms; store write not on the GUI thread, in tests/perf/test_decision_latency.py

---

## Phase 10: Polish & cross-cutting

- [X] T046 [P] Shortcut contract rows for every new action in tests/ui/test_shortcut_contract.py
- [X] T047 [P] Quick Start / help text (rotate, crop, export extras, flat, comparison size, duplicates first) in src/laica/ui/help_content.py
- [X] T048 [P] README.md and CLAUDE.md notes for feature 017 (edits table, edit_view, export extras, analysis order)
- [X] T049 Anonymous trace test still passes with edits (tests/ui/test_anonymous_mode.py); app_files lists nothing new (no new file)
- [X] T050 ruff, mypy, full suite offscreen; packaging check that the new code works in the frozen app (`packaging/build_macos.sh` self-check, if run)
- [X] T051 Write specs/017-crop-rotate-export/validation.md with the quickstart Q1–Q10 results (manual ones marked for the user)

---

## Dependencies & order

- Setup → Foundational → US1 → US2 → US3 (US3 needs edits; US2's crop for its tests).
- US4, US5, US6, US7 are independent of US1–US3 and of each other (US4 touches export.py after US3:
  do US3 first or merge carefully).
- Polish last.

## Parallel examples

- Foundational: T004 and T007 alongside T003.
- US3: T024, T025 together; T026 and T028 in parallel after them.
- After Foundational: US5 (compare_view.py) and US6 (duplicates / analysis) can run alongside US1.

## Implementation strategy

1. MVP: Setup + Foundational + US1 (rotation everywhere).
2. US2 + US3 (crop and its export) — the user's main request.
3. US4, US5, US6, US7 in any order; Polish; full validation.
