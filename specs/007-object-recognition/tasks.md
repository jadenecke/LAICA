---

description: "Task list for feature 007: subjects and objects"
---

# Tasks: Subjects and Objects

**Input**: Design documents from `/specs/007-object-recognition/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included, as in features 005 and 006: the project works test-first. The rules are pure
and tested with **synthetic** `SubjectInfo` values and saliency maps. The model wrappers are tested
on synthetic images. Calibration on the user's labelled samples comes **at the end**, and it is
blocked until `testdata/subjects/` exists (research R11).

**Organization**: by user story. US1 and US2 are P1; US3 and US4 are P2. US2 does not depend on
US1.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story from spec.md (US1–US4)
- Paths are relative to the repository root (single project, `src/laica`, `tests`)

---

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Confirm the baseline is green on branch `007-object-recognition` (`.venv/bin/ruff check .`, `.venv/bin/mypy src/laica/core`, `.venv/bin/pytest`) and record it in specs/007-object-recognition/checklists/validation.md
- [X] T002 Add the two model files to src/laica/models/: download into a fresh directory in the scratch folder, verify size and SHA-256 against specs/007-object-recognition/contracts/licenses.md, then copy them as `object_detection_yolox_tiny.onnx` and `salient_u2netp.onnx`; make sure `pyproject.toml` package data includes them (as for the face models)
- [X] T003 [P] Add the licence material: `src/laica/licenses/rembg-MIT.txt`, README.txt rows for YOLOX-tiny and U²-Net-p with copyright lines (contracts/licenses.md); extend tests/unit/test_licenses.py so every `.onnx` in src/laica/models/ needs a README row
- [X] T004 [P] Create tests/helpers/subject_infos.py: builders for `ObjectBox` / `SubjectInfo` (named subject, unnamed subject, no subject, busy scene), synthetic saliency maps (a disc, two blobs, a border-filling region, flat noise), and a synthetic photo helper (a textured disc on a smooth background; disc sharp / background soft and the reverse) at 1600 px

---

## Phase 2: Foundational (Blocking Prerequisites)

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T005 [P] Write tests in tests/unit/test_subjects.py:
  - `OBJECT_NAMES` has 80 entries;
  - `ObjectBox` keeps only boxes at or above `SHOW_CONFIDENCE` and `MIN_OBJECT_WIDTH` (data-model.md ObjectBox.confidence, ObjectBox.box), keeping at most `MAX_OBJECTS` by confidence (data-model.md SubjectInfo.objects);
  - `pack` / `unpack` round-trip within float16 precision, and the mask is 128 bytes (data-model.md SubjectInfo.mask);
  - another `SUBJECTS_VERSION` reads as stale (data-model.md SubjectInfo.version);
  - `choose_subject` per contracts/subject-rules.md §2: a disc gives a clear subject with its box and `area`; two blobs of similar size are kept together; tiny, too large, low-contrast or border-filling regions give "no clear subject" (data-model.md SubjectInfo.clear, SubjectInfo.area, SubjectInfo.contrast); naming by overlap (data-model.md SubjectInfo.name); the largest-object fallback (data-model.md SubjectInfo.from_object);
  - `tokens()` gives `obj:<name>` per kind.
- [X] T006 Implement src/laica/core/subjects.py (pure, mypy strict, NumPy only). It needs:
  - `SUBJECTS_VERSION`, `OBJECT_NAMES` (COCO order, readable English) and the constants of contracts/subject-rules.md §1–§2;
  - `ObjectBox`, `SubjectInfo`, `filter_objects(raw)`, `choose_subject(saliency, objects)`;
  - `pack` / `unpack` (research R7 layout);
  - `mask_array(info, shape)` to upscale the 32 × 32 mask;
  - `tokens()`.
- [X] T007 [P] Write tests in tests/unit/test_subject_models.py (marker `models`, skipped when a file is missing):
  - SHA-256 of both files;
  - `detect(rgb)` returns raw boxes in photo fractions for a 1600 × 1067 synthetic image (correct letterbox un-mapping, at most `MAX_OBJECTS`);
  - `saliency(rgb)` returns a float map in 0–1 of `SALIENCY_SIZE`²;
  - both run within 1 s on one thread.
- [X] T008 Implement src/laica/imaging/subject_models.py, modelled on face_models.py:
  - `MODEL_SHA256`, `model_ok`, lazy per-process `_Models` with `cv2.dnn.readNet`;
  - `detect(rgb)`: YOLOX letterbox at `DETECT_SIZE`, grid decode, `NMSBoxesBatched`;
  - `saliency(rgb)`: U²-Net-p at `SALIENCY_SIZE`, normalised;
  - `analyse(rgb) -> SubjectInfo` via `core.subjects.filter_objects` / `choose_subject`;
  - `cv2.setNumThreads(DNN_THREADS)` set and restored around the calls (research R1–R3).
- [X] T009 [P] Write tests in tests/unit/test_store_migration_v5.py: a v4 catalog migrates to v5 keeping all data; `item_subjects` and `subject_focus` round-trip; a different signature reads as missing (data-model.md SubjectFocus.signature); "forget folder" removes the rows.
- [X] T010 Implement schema v5 in src/laica/core/session_store.py:
  - `SCHEMA_VERSION = 5` and the two tables of data-model.md "Catalog schema v5", with an additive migration;
  - `load_subjects` / `save_subjects` / `load_subject_focus` / `save_subject_focus`;
  - removal of the new rows in the folder-forget path.
- [X] T011 Add `subject_batch_task(items, folder)` to src/laica/imaging/decode_pool.py. Per item: the upright 1,600 px preview (as `quality_batch_task`), `subject_models.analyse`, packed bytes with the item signature; `None` for unreadable photos; never raises for one item.
- [X] T012 Add the preference `subjects.enabled` (default true) to `SETTING_DEFAULTS` in src/laica/core/models.py (data-model.md Preferences).
- [X] T013 Create src/laica/ui/subjects.py with `SubjectsController`, like `RejectsController`:
  - it loads cached rows in the folder-open worker and exposes `info(key)`;
  - it schedules `subject_batch_task` after the descriptors and quality, at `Priority.ANALYSIS`, in batches of 4, with scheduler kind `"subjects"` limited to 2 (research R3), for units without a current result (data-model.md SubjectInfo.version);
  - for a closed stack it schedules each frame;
  - it stores results through `_persist_queue` and debounces `on_changed` (500 ms);
  - when `subjects.enabled` is off it does nothing and `info()` returns None (research R10).
- [X] T014 Wire `SubjectsController` in src/laica/ui/main_window.py: create it, start it after the quality pass, route results through `GuiBridge` ("subjects"), and add a "Subjects" task to the `TaskTracker` in src/laica/ui/status_items.py (FR-013).

**Checkpoint**: opening a folder stores subjects and objects in the catalog, and the status bar shows the progress; nothing else is visible yet.

---

## Phase 3: User Story 1 - Subject out of focus for any subject (Priority: P1) 🎯 MVP

**Goal**: without a face, a soft main subject with something else sharp is suggested as "Subject out of focus"; a sharp subject keeps a photo out of "Blurred".

**Independent Test**: spec.md US1. In synthetic photos, a soft disc on a sharp background is suggested, the reverse is not, and "Show why" outlines the disc.

- [X] T015 [P] [US1] Write tests in tests/unit/test_quality.py for `subject_focus(grey, box, mask)`: a sharp textured disc scores high and a blurred disc low, even when the background is the opposite; only mask pixels count; too few edges give NaN (data-model.md SubjectFocus.focus).
- [X] T016 [US1] Implement `subject_focus` in src/laica/core/quality.py, sharing the crop and acuity code with `face_focus` (research R5).
- [X] T017 [P] [US1] Write tests in tests/unit/test_rejects.py for rule 6b (contracts/subject-rules.md §3):
  - faces at least `FACE_SEEN` wide take priority (a subject is ignored when one exists);
  - `subject_candidate` is true for a soft subject with sharp tiles outside it, false for "no clear subject" or a subject narrower than `subject_min_width`;
  - confirmed only with focus ≤ `subject_soft` (cautious and normal);
  - `subject_sharp` vetoes "Blurred" and "Subject out of focus" (FR-005);
  - while the focus is `None`, neither "Blurred" nor 6b is reported for a photo with a clear subject;
  - focus brackets are exempt;
  - the detail text names the subject.
- [X] T018 [US1] Implement rule 6b in src/laica/core/rejects.py:
  - add `SubjectBox` (data-model.md SubjectBox), and the `Limits` fields `subject_min_width`, `subject_soft`, `subject_sharp` for both levels;
  - `judge(..., subject=)` and `subject_candidate(..., subject=)`;
  - the waiting rule for "Blurred";
  - detail text per contracts/subject-rules.md §3.
- [X] T019 [US1] Add `subject_focus_task(key, folder, box, mask)` to src/laica/imaging/decode_pool.py: decode at `FACE_EDGE`, then `quality.subject_focus`.
- [X] T020 [US1] Extend src/laica/ui/rejects.py:
  - pass each unit's `SubjectBox` from `SubjectsController` into `judge`;
  - request subject focus for 6b candidates **and** for "Blurred" photos with a clear subject (cached in `subject_focus`, persisted via `_persist_queue`);
  - recompute when subjects or focus arrive (existing debounce);
  - ignore subjects when `subjects.enabled` is off.
- [X] T021 [US1] Extend the "Show why" overlay in src/laica/ui/loupe_view.py: for a 6b hit, draw the judged subject's outline (the contour of `mask_array`) and its focus label. Add the colour token `SUBJECT` to src/laica/ui/theme.py.
- [X] T022 [P] [US1] Write a UI test in tests/ui/test_subjects.py (stored synthetic `SubjectInfo` and focus, `rejects.level` cautious): the photo appears under "Subject out of focus" with the subject text; with a sharp focus it does not appear; dismissed photos stay dismissed after new subjects arrive (spec US1 scenario 5).

**Checkpoint**: US1 works on its own; "Subject out of focus" covers non-person subjects.

---

## Phase 4: User Story 2 - Groups that follow the subject (Priority: P1)

**Goal**: group suggestions use a subject signal per clarification Q1 = C; user groups are never touched.

**Independent Test**: spec.md US2. Synthetic runs with known times, look similarities and subject signs give the expected boundaries; with subjects off, the result is identical to today.

- [X] T023 [P] [US2] Write tests in tests/unit/test_subjects.py for `subject_sign` and `subject_similarity` (contracts/subject-rules.md §4):
  - weights are √area summed per kind, plus 1.0 for the subject name;
  - faces count as persons when given;
  - the weighted Jaccard;
  - the mask IoU for two unnamed subjects;
  - `None` when either unit has nothing known.
- [X] T024 [US2] Implement `subject_sign(info, persons)` and `subject_similarity(a, b)` in src/laica/core/subjects.py.
- [X] T025 [P] [US2] Write tests in tests/unit/test_grouping.py for rule 4b:
  - within `burst_gap`, a clear change with look similarity < `s_change_look` splits, and with ≥ it joins (a burst where the subject leaves);
  - above `burst_gap`, a clear change always splits, and the same subject joins at `s_same`;
  - the anchor rule, the hard gap and stacks are unchanged;
  - user groups are unchanged;
  - a day with a unit without subject results uses today's rules;
  - `subjects=None` gives exactly today's groups.
- [X] T026 [US2] Implement rule 4b in src/laica/core/grouping.py:
  - add the `Thresholds` fields `change_max`, `same_min`, `s_change_look`, `s_same`;
  - add the `subjects` parameter to `suggest` / `_segment` / `regroup_all`, using each stack's cover sign;
  - bump `GROUPING_VERSION = 4` (data-model.md "Grouping additions").
- [X] T027 [US2] Feed subject signs into grouping in src/laica/ui/main_window.py:
  - build signs from `SubjectsController` plus person counts from `PeopleController`;
  - pass them wherever `suggest` / `regroup_all` is called;
  - re-suggest when a day's subjects become complete;
  - keep the current photo and selection (FR-008), reusing the existing regroup path.
- [X] T028 [P] [US2] Extend tests/tools/grouping_report.py with `--subjects`: it reads cached subjects (or analyses with `subject_batch_task`) and prints merges, splits and wrong joins with and without rule 4b, plus a `--sweep` over `change_max`, `s_change_look`, `s_same`. Only `testdata/` folders are allowed.
- [X] T029 [P] [US2] Write a UI test in tests/ui/test_subjects.py: storing subject results for a folder with two series re-suggests the groups; a user-merged group stays.

**Checkpoint**: US2 works on its own; grouping uses subjects and can be compared with and without them.

---

## Phase 5: User Story 3 - See subjects and objects (Priority: P2)

**Goal**: the frames key shows the subject outline and labelled object frames; the sidebar lists what is in the photo.

**Independent Test**: spec.md US3. With stored synthetic results, the frames appear aligned at fit and at 100 %; the sidebar line matches; an empty result shows "Nothing recognised".

- [X] T030 [P] [US3] Write a UI test in tests/ui/test_subjects.py:
  - Shift+F draws faces, the subject outline and object frames with labels; the positions map correctly at fit and at 100 % zoom, and after a pan;
  - "Nothing recognised" shows for an empty result;
  - the sidebar line reads "Subject: dog · Objects: dog, 2 × person, bicycle", and "Subject: (outlined)" for an unnamed subject.
- [X] T031 [US3] Extend the frames layer in src/laica/ui/loupe_view.py, next to `faces_for`:
  - a `subjects_for(key)` callback;
  - object frames as thin rectangles with small labels;
  - the subject as a dashed contour of the upscaled mask (cached per key and size);
  - the "Nothing recognised" note;
  - all in image coordinates, so zoom and pan keep them aligned (FR-010).
- [X] T032 [US3] Rename the action `people.frames` to "Frames on / off (faces, subjects, objects)" in src/laica/ui/main_window.py, and connect `subjects_for` (contracts/keyboard-shortcuts.md).
- [X] T033 [US3] Add the subject / objects line with counts to the sidebar in src/laica/ui/sidebar.py (FR-011, research R9). It updates on selection changes and on `SubjectsController.on_changed`. *Done in the Type section; the People section keeps its name because it lists the whole folder.*
- [X] T034 [P] [US3] In src/laica/ui/help_content.py, add the list of the 80 object kinds and explain the frames and the subject outline in the Quick Start and help.

**Checkpoint**: US3 works on its own.

---

## Phase 6: User Story 4 - Find and filter by object (Priority: P2)

**Goal**: objects can be found in the find field and combined with persons in the existing filter.

**Independent Test**: spec.md US4. In a folder with stored results, "dog" filters exactly the right photos; "dog" together with a person narrows; "either" widens; a closed stack shows once.

- [X] T035 [P] [US4] Write tests in tests/unit/test_faces.py: `PersonFilter` with mixed person ids and `obj:` tokens in ALL and ANY modes.
- [X] T036 [US4] Make the gallery presence the union of person ids and `SubjectInfo.tokens()` in src/laica/ui/gallery_model.py (contracts/subject-rules.md §5). For a closed stack, use the union over its frames.
- [X] T037 [US4] Extend src/laica/ui/person_find.py: objects present in the folder are listed after the matching persons as "dog — 12 photos". Enter, Shift+Enter and Alt+Enter work as for persons, and the label becomes "Find person or object…".
- [X] T038 [US4] Rename the actions `people.find` and `people.filter_toggle` in src/laica/ui/main_window.py (contracts/keyboard-shortcuts.md), and make the filter chip text name objects ("dog + Anna").
- [X] T039 [P] [US4] Write a UI test in tests/ui/test_subjects.py:
  - typing "do" offers "dog — n photos";
  - Enter filters exactly those photos;
  - Shift+Enter with a person narrows, and Alt+Enter widens;
  - Mod+9 toggles;
  - a closed stack with the object in one frame is shown once;
  - the filter takes ≤ 1 s for 1,000 synthetic units (SC-005).

**Checkpoint**: all four stories work.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T040 Add the switch "Recognise subjects and objects" to src/laica/ui/settings_dialog.py, and register the new action `view.subjects_enabled` (no default key, View menu) in src/laica/ui/main_window.py. Switching it off stops scheduling, ignores the cache, and rejects and grouping fall back. Switching it on reloads at once (FR-014, research R10).
- [X] T041 [P] Add the contract rows of contracts/keyboard-shortcuts.md (three relabels and `view.subjects_enabled`) to tests/ui/test_shortcut_contract.py.
- [X] T042 [P] Write a UI test in tests/ui/test_subjects.py for the switch: with it off, no `subject_batch_task` is scheduled, and groups and suggestions match the subjects-free result (quickstart V8).
- [X] T043 [P] Add perf budget P13 to tests/perf/test_budgets.py: 1,000 synthetic photos are analysed within 5 min (SC-004), and the browsing budgets P1–P4 hold while the analysis runs.
- [X] T044 [P] Create tests/tools/subject_report.py, modelled on reject_report.py. It analyses `testdata/subjects/` headless and compares with `expected.json` (`"soft"` / `"sharp"` / `"none"`, optional `"objects"`). It prints SC-001 and SC-003 and sweeps `subject_soft`, `SALIENCY_SIZE` and `SHOW_CONFIDENCE`. It writes nothing and refuses folders outside `testdata/`.
- [ ] T045 Calibration. This is **blocked until the user adds `testdata/subjects/` and a mixed-subject event series**. Run subject_report.py and `grouping_report.py --subjects`, then set the limits in contracts/subject-rules.md, src/laica/core/subjects.py, src/laica/core/rejects.py and src/laica/core/grouping.py. Apply the FR-009 guard: if any reference shoot gets more wrong joins, ship the neutral values. Record the results in specs/007-object-recognition/checklists/validation.md.
- [X] T046 Mark T059 of specs/006-reject-suggestions/tasks.md as done by feature 007 rule 6b, and update the memory follow-up note.
- [X] T047 [P] Update CLAUDE.md: a feature 007 line in Project, plus an Architecture entry covering `core/subjects.py`, `imaging/subject_models.py`, the tasks, `ui/subjects.py`, schema v5, rule 4b and rule 6b.
- [X] T048 Final checks: `ruff check .`, `mypy src/laica/core`, `pytest`. Then do the quickstart V1–V8 walkthrough with the user, on `testdata/` only.

---

## Dependencies & Execution Order

- **Setup (T001–T004)** comes first. T003 and T004 can run in parallel after T002.
- **Foundational (T005–T014)** blocks all stories:
  - T005 → T006 → T008 → T011;
  - T009 → T010;
  - T012 → T013 → T014.
- **US1 (T015–T022)** needs the foundation. It also uses the 006 rejects code, but not US2–US4.
- **US2 (T023–T029)** needs the foundation only. It is independent of US1.
- **US3 (T030–T034)** needs the foundation. T021's theme token is shared, so either the US1 or the
  US3 task adds it.
- **US4 (T035–T039)** needs the foundation only.
- **Polish (T040–T048)** comes after the stories. T045 waits for the user's samples.

Story order: US1 → US2 (both P1, and they can run in parallel) → US3 → US4.

## Parallel Examples

- **Foundational**: T005, T007 and T009 (tests in three files) at once; then T006, T010 and T012.
- **US1**: T015, T017 and T022 (tests) at once; then T016 and T018 (quality.py, rejects.py).
- **US2**: T023 and T025 at once; T028 (report tool) beside T026.
- **US3**: T034 (help text) beside T031–T033.
- **US4**: T035 and T039 at once; T037 (person_find.py) beside T036 (gallery_model.py).

## Implementation Strategy

1. **MVP = Setup + Foundational + US1.** "Subject out of focus" works for any subject, which closes
   006's T059 and the user's first purpose.
2. **Add US2.** Grouping follows the subject (the user's second purpose). It ships with neutral
   values until calibration (T045) proves it helps.
3. **Add US3**, then **US4**: seeing and finding.
4. **Polish.** Calibrate when the samples are there, then do the walkthrough.

Commit after each phase on branch `007-object-recognition`. Merging to main only happens when
the user asks.

## Status at close (2026-12-05)

- Done: T001–T044, T046–T048 (automated checks green; the hand walkthrough V1–V8 is left to the
  user's own use — feedback to come).
- Open: **T045 calibration**, waiting for labelled samples in `testdata/subjects/` and a
  mixed-subject event series; until then the limits are the start values of
  contracts/subject-rules.md.
- Changes after the plan: one low-priority analysis process; subject models on the GPU via ONNX
  Runtime (research R3 update); subjects are analysed **before** the sharpness / exposure pass and
  "Blurred" / "Subject out of focus" wait for a photo's subject (no suggestion that appears and
  disappears again); background work yields to the large view.
