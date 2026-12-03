---

description: "Task list for feature 004: image type recognition and stacks"
---

# Tasks: Image Type Recognition

**Input**: Design documents from `/specs/004-image-type-recognition/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included. The project works test-first, and the constitution requires stack detection
to be tested with representative files: generated maker-note files (research T12) for every row
of [contracts/type-markings.md](contracts/type-markings.md), and the user's samples in
`testdata/` (HDR, merge, regular, **mixed**), opt-in because they are not committed. Write each
story's tests first and see them fail.

**Organization**: Tasks are grouped by user story (US1 → US2 → US3 → US4, the spec's priorities).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story from spec.md (US1–US4)
- Paths are relative to the repository root (single project, `src/laica`, `tests`)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Baseline, test helpers and the sample-file harness

- [X] T001 Confirm the baseline is green on branch `004-image-types` (`.venv/bin/ruff check .`, `.venv/bin/mypy src/laica/core`, `.venv/bin/pytest`) and note the current perf numbers from `.venv/bin/pytest tests/perf -m perf` in specs/004-image-type-recognition/checklists/validation.md
- [X] T002 [P] Create the EXIF/maker-note file generator in tests/helpers/makernotes.py: build a small JPEG whose APP1 EXIF (TIFF header, IFD0, EXIF IFD, MakerNote 0x927C) is written byte by byte with known absolute offsets; API `make_jpeg(path, *, make, model, serial, capture_time, exif: dict, maker: str | None, maker_tags: dict, image=None)` with maker-note layouts for Fujifilm ("FUJIFILM" + IFD offset, offsets relative to the note), Canon (plain IFD), Nikon type 3 ("Nikon\0" + embedded TIFF), Sony ("SONY DSC \0\0\0"), OM System / Olympus ("OM SYSTEM\0" / "OLYMPUS\0II" with sub-IFDs 0x2020 / 0x2040), Panasonic ("Panasonic\0\0\0"), plus `make_raf(path, jpeg_bytes)` that wraps a generated JPEG the way tests/helpers/raw_fixtures.py builds RAFs (research T1, T12)
- [X] T003 [P] Add an opt-in sample-file harness in tests/integration/conftest.py: fixture `sample_folder(name)` that returns `testdata/<name>` or skips the test when it is missing (testdata/ is gitignored), and a `pytest.mark.samples` marker registered in pyproject.toml
- [X] T004 [P] Add a stack-report tool in tests/tools/stack_report.py (pattern of tests/tools/grouping_report.py): opens a folder headless, runs type and stack recognition, prints each item's type and evidence and each stack (kind, origin, members, cover) and, with `--expect <file>`, the differences to an expected list; guard `if __name__ == "__main__"` at the end

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Data types, the maker-note walker, the metadata pass and the catalog — needed by all
stories

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T005 [P] Write tests for the new model types in tests/unit/test_models_shot.py: `ShotInfo` round-trip to a dict and back, enum values, `Stack` invariants (≥ 2 members, cover is a member, no duplicate members) and `StackChange` labels
- [X] T006 [P] Write tests for the maker-note walker in tests/unit/test_makernotes.py (walker part): finds the MakerNote in a generated JPEG and in the JPEG embedded in a generated RAF; reads EXIF CompositeImage 0xA460 / 0xA461; little- and big-endian TIFF; truncated / garbage maker notes and unknown makers return an empty result without raising; reading never opens a file more than once
- [X] T007 [P] Write the schema migration test in tests/unit/test_store_migration_v3.py: a v2 catalog (with groups and decisions) upgrades in place to v3 with empty `item_shot`, `stack`, `stack_member`, `stack_dismissed`, `pano_pair`; a v4 catalog opens read-only as before; `ShotInfo` and stacks round-trip through the store and are invalidated when a file's signature or `reader_version` changes
- [X] T008 Add `ShotInfo` and its enums (`Drive`, `BracketKind`, `CompositeKind`) to src/laica/core/models.py exactly as data-model.md ShotInfo (fields `make`, `model`, `serial`, `exposure_time`, `f_number`, `iso`, `exposure_bias`, `focal_length`, `focus_distance`, `drive`, `sequence`, `bracket_kind`, `bracket_value`, `composite`, `composite_frames`, `composite_mode`, `film_mode`, `wb_bracket`, `dynamic_range`, `evidence`, `signature`, `reader_version`), frozen dataclass, mypy strict
- [X] T009 Add `StackKind`, `StackOrigin`, `Stack` and `StackChange` to src/laica/core/models.py per data-model.md Stack (`Stack.id`, `Stack.folder`, `Stack.kind`, `Stack.members`, `Stack.cover`, `Stack.origin`; `Stack.open` stays UI state, not in the dataclass) and data-model.md StackChange (`before`, `after`, `label`)
- [X] T010 Implement the TIFF / maker-note walker in src/laica/core/makernotes.py: `read_shot(data: bytes, *, kind) -> RawTags` that locates APP1 EXIF in JPEG bytes, the embedded JPEG of a RAF (header offset at bytes 84–92), IFD0 / EXIF IFD of TIFF-based RAWs (NEF, ARW, ORF, RW2, DNG) and the CR3 CMT boxes (reuse `metadata._iter_boxes`), finds 0x927C with its absolute offset, identifies the maker by header and returns the raw tag tables (`exif`, `maker`, `maker_name`); `READER_VERSION = 1`; never raises on bad data (research T1)
- [X] T011 Extend the metadata pass: `read_metadata` in src/laica/core/metadata.py also returns a `ShotInfo` built from the EXIF basics (exposure time, f-number, ISO, bias, focal length, make / model / serial) plus `makernotes.read_shot` of the item's richest file (JPG first, then the RAF-embedded JPEG, then the RAW), reading each file once; `metadata_task` / `metadata_batch_task` in src/laica/imaging/decode_pool.py carry it to the GUI unchanged in cost (research T2; perf P4)
- [X] T012 Implement schema v3 in src/laica/core/session_store.py: `SCHEMA_VERSION = 3`, migration from v2 (new tables only), `save_shots` / `load_shots` keyed by item and file signature with `reader_version`, `save_stacks` / `load_stacks` (with members and positions), `dismiss_stack` / `dismissed_sets`, `save_pano_pairs` / `load_pano_pairs` (data-model.md PanoPair `a`, `b`, `signature_a`, `signature_b`, `dx`, `dy`, `peak`); all writes go through the existing persist queue
- [X] T013 Keep `ShotInfo` in the folder session: store it on load in src/laica/ui/main_window.py when metadata arrives (cached shots skip re-reading for unchanged files) and expose it via `FolderSession.shot(key)` in src/laica/core/models.py

**Checkpoint**: T005–T007 pass; opening a folder records a ShotInfo per item with no measurable slowdown (P1–P4 unchanged)

---

## Phase 3: User Story 1 - See which photos are special (Priority: P1) 🎯 MVP

**Goal**: Every photo shows what it is — plain, in-camera composite (HDR, multiple exposure,
pixel shift, focus / low-light stack, panorama) or a frame of a bracket — with a small badge and
an explanation in the sidebar.

**Independent Test**: Open `testdata/HDR`, `testdata/merge`, `testdata/regular`, `testdata/mixed`
and generated files of other makers; every photo shows the expected type and evidence
(quickstart Q1–Q3, reference list types).

### Tests for User Story 1 ⚠️

- [X] T014 [P] [US1] Write Fujifilm reader tests in tests/unit/test_makernotes.py using generated files for every Fujifilm row of contracts/type-markings.md (HDR 128, multi-exposure 1024 + mode, panorama 32 + direction / angle, Pro Focus / Pro Low-light, PictureMode fallback, pixel shift, CL / CH with AutoBracketing 1 and 2, bracket frame with sequence, WB bracketing, film mode, DR 0x140B)
- [X] T015 [P] [US1] Write other-maker reader tests in tests/unit/test_makernotes_makers.py: one generated file per row of contracts/type-markings.md for Canon, Nikon, Sony, OM System, Panasonic and EXIF CompositeImage, each asserting the resulting ShotInfo fields (SC-002)
- [X] T016 [P] [US1] Write classification tests in tests/unit/test_imagetypes.py: the rule order of contracts/type-markings.md (composite first, then bracket, then burst → plain, then EXIF composite, then plain), labels and descriptions ("In-camera HDR · 3 frames", "Multiple exposure (light) · 4 frames", "Panorama · 20 frames"), a JPG+RAW pair gets one type from the richer file (FR-003), unknown maker → plain without error
- [X] T017 [P] [US1] Write the opt-in sample type test in tests/integration/test_user_samples.py (`@pytest.mark.samples`): HDR → 2 × HDR · 3 frames; merge → DSCF9988 multiple exposure (light) · 4 frames, four RAFs plain sources; regular → 2 plain; mixed → the types of the quickstart reference list (singles plain, 0367–0369 HDR, CL / CH bursts plain, bracket frames with the right bracket kind, 0585 / 0586 panorama · 20 / 38 frames)
- [X] T018 [P] [US1] Write UI tests in tests/ui/test_type_badges.py: badge drawn for non-plain items only (data role check plus a delegate paint smoke test), the sidebar Type section shows description and evidence for the current item, the View menu toggle `view.type_badges` hides badges and is remembered

### Implementation for User Story 1

- [X] T019 [US1] Implement the Fujifilm reader in src/laica/core/makernotes.py → ShotInfo fields: composite from 0x1150 / 0x1031 with frames 0x1151, mode 0x1037, panorama direction / angle 0x1154 / 0x1153; drive from 0x1103 low byte (0 single, 1 CL, 2 CH); bracket flag 0x1100 (1, 2; 6 = pixel shift with 0x1105), sequence 0x1101, `wb_bracket` 0x1102, `film_mode` 0x1401, `dynamic_range` 0x140B; evidence strings (contracts/type-markings.md Fujifilm)
- [X] T020 [US1] Implement the Canon, Nikon, Sony, OM System and Panasonic readers in src/laica/core/makernotes.py per contracts/type-markings.md (array tags CameraSettings / ShotInfo / FileInfo, ShootingMode bits, ReleaseMode / SequenceNumber, StackedImage, BurstMode / BracketSettings / MergedImages / VideoBurstMode …), each a table-driven function; unknown values become evidence only
- [X] T021 [US1] Implement src/laica/core/imagetypes.py: `ImageType` per data-model.md ImageType (`kind`, `subtype`, `label`, `description`, `from_camera`) and `classify(shot: ShotInfo) -> ImageType` following the rule order of contracts/type-markings.md; bracket frames get `SEQUENCE_FRAME` with the kind refined later by stacks (US2); a burst (drive CONTINUOUS, nothing stepping) is plain (FR-004)
- [X] T022 [US1] Add `TypeRole` to src/laica/ui/gallery_model.py (ImageType of the item, from the session's ShotInfo) and emit `dataChanged` for it when shots arrive
- [X] T023 [US1] Draw the type badge in src/laica/ui/gallery_delegate.py: small pill with the label ("HDR", "MULTI", "PANO", "±EV", "ISO", "FILM", "WB", "DR", "FOCUS", "PIXEL", "STACK") at the tile's top-left, theme colours from src/laica/ui/theme.py, hidden when the preference is off (Principle IX)
- [X] T024 [US1] Add a Type section to src/laica/ui/sidebar.py: description, "from the camera" / "suggested", and the evidence lines of the current item (FR-005)
- [X] T025 [US1] Add the preference `view.type_badges` (data-model.md Preferences) and the action `view.type_badges` (View menu, no default key, contracts/keyboard-shortcuts.md) in src/laica/ui/shortcuts.py and src/laica/ui/main_window.py

**Checkpoint**: US1 is usable on its own: types and badges for all samples, no stacks yet

---

## Phase 4: User Story 2 - Keep the frames of a sequence together as a stack (Priority: P1)

**Goal**: Camera-marked brackets and composites with separate sources become stacks, shown
collapsed as one tile with a cover and counts; decisions on a closed stack apply to all frames;
stacks can be opened, edited, are one comparison candidate and never split across groups.

**Independent Test**: Open `testdata/merge` and `testdata/mixed`: the multi-exposure stack, the
AE, ISO, film, WB, DR and five focus brackets appear as stacks with the expected covers
(reference list, except the hand-held panorama which is US3); quickstart Q4–Q7, Q11, Q14.

### Tests for User Story 2 ⚠️

- [X] T026 [P] [US2] Write camera-stack tests in tests/unit/test_stacks.py with synthetic ShotInfo sequences: rule 2 (sequence 1, 2, … within `BRACKET_GAP` / `FOCUS_GAP`; restart at 1 starts a new stack — four back-to-back ISO brackets), rule 3 (CL / CH bursts never stacked, also with AutoBracketing 1 or 2), rule 4 (separate composite takes its *n* predecessors; fewer present → unbroken run or none), rule 5 (one-file HDR / in-camera panorama: no stack), bracket kind by elimination (exposure / ISO / film / WB / DR steps, nothing changing → focus), two bodies interleaved, determinism and stable ids (contracts/stack-rules.md)
- [X] T027 [P] [US2] Write cover tests in tests/unit/test_stacks.py: composite → result; exposure / ISO bracket → median-exposure frame, earliest on a tie (mixed 0400; ISO 2500 of 2500 / 5000 / 1250); others → middle frame; user cover kept (contracts/stack-rules.md rule 9)
- [X] T028 [P] [US2] Write stack edit and undo tests in tests/unit/test_history_stacks.py: confirm, create, merge, remove (stack with < 2 members dissolves), dissolve (records the member set as dismissed), set cover; each is one undoable `StackChange` in the shared history with decisions and grouping edits; a decision on a closed stack is one `DecisionChange` for all frames (data-model.md transitions)
- [X] T029 [P] [US2] Write grouping-with-stacks tests in tests/unit/test_grouping_stacks.py: no group boundary inside a stack; moving a member moves the whole stack; merge / split keep stacks whole (FR-012)
- [X] T030 [P] [US2] Write gallery UI tests in tests/ui/test_stacks_gallery.py: a closed stack is one tile with cover, frame count and kept / rejected / unmarked counts; E / Enter open it in place, E / Escape close it; P / X / U / 1–5 / 0 on a closed tile apply to all frames, undo in one step; inside an open stack keys apply to the selected frames; Shift+E sets the cover; T stacks the selection; Shift+O takes frames out; Shift+U dissolves; Shift+K confirms (keys sent with tests/ui/conftest.py `press`)
- [X] T031 [P] [US2] Write comparison tests in tests/ui/test_stack_compare.py: a closed stack is one candidate shown by its cover, X on it rejects all frames (one undo step), Enter keeps all frames of the remaining stacks; C inside an open stack compares its frames (FR-012a)
- [X] T032 [P] [US2] Extend the opt-in sample test in tests/integration/test_user_samples.py: merge → one stack of 5, cover DSCF9988; mixed → every CAMERA stack of the quickstart reference list with kind, members and cover

### Implementation for User Story 2

- [X] T033 [US2] Implement camera stacks in src/laica/core/stacks.py: `STACKS_VERSION = 1`, the constants of contracts/stack-rules.md, `recognise(items, shots, stored, dismissed) -> list[Stack]` for rules 1–5, 8, 11 (CONFIRMED / USER kept, CAMERA beats SUGGESTED, dismissed never re-suggested), stack kind from the bracket kind or by elimination (data-model.md Stack.kind), pure and mypy strict
- [X] T034 [US2] Implement covers and edits in src/laica/core/stacks.py: `default_cover(stack, shots)` (rule 9), `confirm`, `create`, `merge`, `remove`, `dissolve`, `set_cover` returning `StackChange`s with origin changes per data-model.md transitions; derived `counts` (kept / rejected / unmarked) and `expected_frames`
- [X] T035 [US2] Add `StackChange` to the history union in src/laica/core/history.py (apply / undo / redo, written through to the store), and expand decisions on a closed stack into one `DecisionChange` for all members
- [X] T036 [US2] Make grouping stack-aware in src/laica/core/grouping.py: `suggest` treats a stack as one unit (cover as representative), no boundary inside a stack, `move` / `merge_many` / `split` move whole stacks (research T8); bump `GROUPING_VERSION` to 3
- [X] T037 [US2] Run stack recognition in src/laica/ui/main_window.py after `metadata_settled` (camera rules only, cheap, on the GUI side after shots arrive; results persisted via the persist queue) and before grouping, so grouping sees the stacks; re-run when shots change
- [X] T038 [US2] Add stack roles and collapsing to src/laica/ui/gallery_model.py: `StackRole` (stack id, is-cover, open state, counts) and `GalleryFilterProxy.filterAcceptsRow` hides non-cover members of closed stacks (research T7); `open_stack` / `close_stack` invalidate only the affected rows
- [X] T039 [US2] Draw stack tiles in src/laica/ui/gallery_delegate.py: layered-card look for a closed stack, frame count badge, kept / rejected / unmarked mini counts, "suggested" marker for SUGGESTED stacks, a thin outline joining the frames of an open stack
- [X] T040 [US2] Implement stack interaction in src/laica/ui/gallery_view.py and src/laica/ui/main_window.py: E toggles, Enter on a closed tile opens, double-click opens, Escape closes when no filter is active; decision keys on a closed tile target all members; Shift+E, T, Shift+O, Shift+U, Shift+K call the stack edits
- [X] T041 [US2] Register the actions `stack.toggle`, `stack.cover`, `stack.make`, `stack.take_out`, `stack.confirm`, `stack.dissolve` with their default keys and contexts in src/laica/ui/shortcuts.py, add the rows to tests/ui/test_shortcut_contract.py (contracts/keyboard-shortcuts.md), and the stack entries to the right-click menu and a Stack menu in src/laica/ui/main_window.py
- [X] T042 [US2] Make the comparison stack-aware in src/laica/ui/compare_view.py: `ComparisonSession` candidates are closed stacks (by cover) and single items; removing a stack candidate rejects all its frames; C inside an open stack starts a comparison of its frames (FR-012a)
- [X] T043 [US2] Show stack hints in src/laica/ui/key_hints.py (gallery: E open stack; inside a stack: Shift+E cover, Shift+O take out, E close) and the stack's description in the sidebar Type section in src/laica/ui/sidebar.py
- [X] T044 [US2] Finalize lists every frame of a rejected stack in src/laica/ui/finalize_dialog.py (grouped by stack, all files of each frame), no change to src/laica/core/finalize.py's removal path

**Checkpoint**: US1 + US2 work: all camera-marked stacks of the samples, collapsed, editable, undoable, persistent

---

## Phase 5: User Story 3 - Recognise sequences the camera does not mark (Priority: P2)

**Goal**: Hand-held panoramas (also when shot as a burst) and unmarked exposure / ISO / focus
brackets are suggested as stacks; suggestions can be confirmed or dissolved and are not suggested
again once dissolved.

**Independent Test**: Open `testdata/mixed`: DSCF0554–0584 becomes one SUGGESTED panorama in
shooting order; no burst, focus bracket or single photo becomes a panorama; generated unmarked
±1 EV and ISO sequences are suggested as brackets, bursts of a moving subject are not (quickstart
Q8; SC-003).

### Tests for User Story 3 ⚠️

- [X] T045 [P] [US3] Write phase-correlation tests in tests/unit/test_panorama.py with synthetic images from tests/helpers/scenes.py: shifted crops of a wide scene give the expected dx / dy within 1 % and a clear peak; identical frames give 0; exposure differences do not change the shift; portrait and vertical pans
- [X] T046 [P] [US3] Write pattern tests in tests/unit/test_stacks_patterns.py: panorama rule (contracts/stack-rules.md `PANO_*`: many small steps adding up to ≥ `PANO_SPAN` → panorama, also in continuous drive; a burst or focus bracket of a static scene → none; mixed directions → none; members already in a CAMERA bracket excluded); unmarked exposure / ISO brackets (regular steps ≥ `MIN_STEP_EV`, 3–9 frames, same framing) → SUGGESTED; bursts with identical settings and a moving subject → none; dismissed member sets never re-suggested (FR-017, FR-018)
- [X] T047 [P] [US3] Extend the opt-in sample test in tests/integration/test_user_samples.py: mixed → exactly one SUGGESTED panorama (DSCF0554–0584, 31 frames, shooting order) and the full quickstart reference list (21 stacks, 185 frames, 39 single photos)

### Implementation for User Story 3

- [X] T048 [US3] Implement src/laica/core/panorama.py: `measure_shift(a, b) -> Shift(dx, dy, peak)` by phase correlation of two greyscale arrays (Hann window, NumPy FFT, normalised cross-power spectrum, sub-pixel not needed), pure and mypy strict (research T6)
- [X] T049 [US3] Add `panorama_pair_task(pairs, cache_dir)` to src/laica/imaging/decode_pool.py: loads the two cached thumbnails as 256 px greyscale (respecting orientation) and returns `PanoPair`s; batched, `Priority.ANALYSIS`, only after `metadata_settled` and the descriptors, cancellable
- [X] T050 [US3] Implement pattern rules in src/laica/core/stacks.py: candidate runs (same body and focal length, exposure within ±1/3 EV, gaps ≤ `PANO_GAP`, 3+ frames, not in a CAMERA bracket; continuous drive allowed) → panorama when the cached pair shifts satisfy `PANO_STEP_MAX`, `PANO_CROSS`, `PANO_SPAN`, `PANO_DIRECTION`, `PANO_PEAK`; unmarked exposure / ISO / focus brackets per research T5 (single drive only, never bursts); results SUGGESTED (contracts/stack-rules.md rules 6–8)
- [X] T051 [US3] Schedule the panorama analysis in src/laica/ui/main_window.py: after descriptors, request missing pairs for candidate runs only, cache results via `save_pano_pairs`, then re-run `stacks.recognise` and update the gallery and grouping; a dissolved suggestion is stored with `dismiss_stack`
- [X] T052 [US3] Calibrate the pattern constants on `testdata/mixed` with tests/tools/stack_report.py (`--expect` the quickstart reference list): adjust `PANO_*`, `BRACKET_GAP`, `FOCUS_GAP` only if needed, bump `STACKS_VERSION` on any change, and record the measured spans and peaks in specs/004-image-type-recognition/checklists/validation.md

**Checkpoint**: US1–US3 work: the mixed reference list is matched exactly

---

## Phase 6: User Story 4 - Filter and find by type (Priority: P3)

**Goal**: Type filters, next / previous stack, and an export with one sub-folder per stack.

**Independent Test**: Mod+5…Mod+8 show only composites / brackets / panoramas / plain photos,
Escape clears; Alt+Shift+Down / Up jump between stacks; exporting a kept bracket puts its frames
in `<group>/<Kind> <HH-MM-SS>/` (quickstart Q10, Q12).

### Tests for User Story 4 ⚠️

- [X] T053 [P] [US4] Write filter and navigation tests in tests/ui/test_type_filters.py: each of Mod+5 / 6 / 7 / 8 and the sidebar chips shows only matching items (a closed stack counts by its kind; a hidden frame keeps the "more frames" count), Escape clears, Alt+Shift+Down / Up select the next / previous stack in G and L
- [X] T054 [P] [US4] Write export tests in tests/unit/test_export_stacks.py: a stack with ≥ 2 kept frames gets `<Kind> <HH-MM-SS>` inside its group folder (or `Singles` when the group is the stack alone), sanitised and unique; a stack with one kept frame is loose; all files of each frame move together; the plan lists stack sub-folders (contracts/export-layout.md)

### Implementation for User Story 4

- [X] T055 [US4] Add type filters to `GalleryFilterProxy` in src/laica/ui/gallery_model.py and filter chips to src/laica/ui/sidebar.py; register `filter.composites`, `filter.brackets`, `filter.panoramas`, `filter.plain` (Mod+5–Mod+8) in src/laica/ui/shortcuts.py with contract rows in tests/ui/test_shortcut_contract.py
- [X] T056 [US4] Implement `stack.next` / `stack.prev` (Alt+Shift+Down / Up, contexts G and L) in src/laica/ui/shortcuts.py and src/laica/ui/main_window.py, with contract rows (FR-020)
- [X] T057 [US4] Add `ExportEntry.stack_folder` (data-model.md Export) and the sub-folder rules to `plan_export` in src/laica/core/export.py (names per contracts/export-layout.md, sanitised and made unique like group folders); execution unchanged through src/laica/platform/fs_move.py
- [X] T058 [US4] Show stack sub-folders under their group with photo counts and sizes in the overview of src/laica/ui/export_dialog.py

**Checkpoint**: All four stories work independently and together

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T059 [P] Add types and stacks to the Quick Start and the shortcut reference in src/laica/ui/help_content.py (keys as `{key:<action id>}`) and check src/laica/ui/shortcut_reference.py lists every new action
- [X] T060 [P] Add perf budget P10 to tests/perf/test_budgets.py: maker-note parsing adds ≤ 1 ms per file to the metadata pass, camera stack recognition ≤ 1 s and panorama analysis ≤ 30 s for 1,000 generated photos; opening / closing a stack and a decision on a closed stack ≤ 100 ms (SC-004)
- [X] T061 [P] Update CLAUDE.md: feature 004 implemented; new modules `core/makernotes.py`, `core/imagetypes.py`, `core/stacks.py`, `core/panorama.py`, schema v3, stack collapsing via `GalleryFilterProxy`, `testdata/mixed` as the Fujifilm reference set
- [X] T062 Run `.venv/bin/ruff check .`, `.venv/bin/mypy src/laica/core`, `.venv/bin/pytest`, `.venv/bin/pytest -m samples tests/integration/test_user_samples.py` and `.venv/bin/pytest tests/perf -m perf`; record the results in specs/004-image-type-recognition/checklists/validation.md
- [X] T064 Multi-row hand-held panoramas (user request: left → right, tilt, right → left): rows split at tilts / turns and joined when the tilt is measured and the rows overlap, in src/laica/core/stacks.py; tests in tests/unit/test_stacks_patterns.py; contract rule 7 in contracts/stack-rules.md
- [ ] T065 **Reminder for the user (finalization):** add a real two-row hand-held panorama (and, if available, other makers' brackets) to `testdata/`, then calibrate with `python -m tests.tools.stack_report testdata/<folder>` and extend tests/helpers/sample_reference.py
- [ ] T063 Walk through quickstart.md Q1–Q14 by hand on the samples and record the outcome in specs/004-image-type-recognition/checklists/validation.md

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: no dependencies
- **Foundational (Phase 2)**: after Setup — blocks all stories
- **US1 (Phase 3)**: after Foundational
- **US2 (Phase 4)**: after Foundational; uses `classify` from US1 (T021) for bracket frames
- **US3 (Phase 5)**: after US2 (pattern stacks extend `stacks.recognise` and the stack UI)
- **US4 (Phase 6)**: after US2 (filters, navigation and export work on stacks); independent of US3
- **Polish (Phase 7)**: after the stories that are delivered

### Within Each Story

- Tests first, failing; then core (models → rules) → imaging → UI → wiring
- Tasks on the same file run in order (makernotes.py T019 → T020; stacks.py T033 → T034 → T050;
  gallery_model.py T022 → T038 → T055; main_window.py T013 → T025 → T037 → T040 → T041 → T051 → T056)

### Parallel Opportunities

- Setup: T002, T003, T004
- Foundational tests: T005, T006, T007
- US1 tests: T014–T018; after T021, T023 and T024 in parallel
- US2 tests: T026–T032; T035 (history) and T036 (grouping) in parallel after T034; T042, T043, T044 in parallel after T041
- US3 tests: T045–T047; T048 and T049 in parallel
- US4 tests: T053, T054; T057 / T058 in parallel with T055 / T056
- Polish: T059, T060, T061

## Parallel Example: User Story 2

```text
Tests together: T026 + T027 (test_stacks.py, same file: one task after the other), T028, T029, T030, T031, T032
After T034:     T035 (core/history.py) ‖ T036 (core/grouping.py)
After T041:     T042 (compare_view.py) ‖ T043 (key_hints.py, sidebar.py) ‖ T044 (finalize_dialog.py)
```

## Implementation Strategy

### MVP First (User Story 1)

1. Phase 1 + Phase 2
2. Phase 3 (US1): every photo shows its type with evidence — already useful for spotting HDRs,
   multiple exposures, panoramas and bracket frames
3. Validate with the samples, then continue

### Incremental Delivery

1. US1 → types and badges
2. US2 → camera stacks collapsed, decisions per stack, comparison and grouping aware (the main
   culling gain)
3. US3 → suggested panoramas and unmarked brackets (calibrated on `testdata/mixed`)
4. US4 → filters, navigation and export sub-folders
5. Commit after each task or logical group; never commit `testdata/` or `.idea/`
