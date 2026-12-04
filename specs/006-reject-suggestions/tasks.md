---

description: "Task list for feature 006: suggested rejects"
---

# Tasks: Suggested Rejects

**Input**: Design documents from `/specs/006-reject-suggestions/`

**Prerequisites**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md),
[data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Tests**: Included (the project works test-first; Principle II "never decide" and the
"back into its group" promise must be proven by tests). Rules are tested with **synthetic
images** generated in tests; calibration on the user's photos comes **at the end** (as in
feature 005).

**Organization**: by user story — US1 → US2 (P1), US3 → US6 (P2), US4 → US5 (P3); the optional,
licence-gated "Eyes closed" reason comes after the stories.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: User story from spec.md (US1–US6)
- Paths are relative to the repository root (single project, `src/laica`, `tests`)

---

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Confirm the baseline is green on branch `006-reject-suggestions` (`.venv/bin/ruff check .`, `.venv/bin/mypy src/laica/core`, `.venv/bin/pytest`) and record it in specs/006-reject-suggestions/checklists/validation.md
- [X] T002 [P] Create the synthetic image helper tests/helpers/quality_images.py: `black()`, `white()`, `night_sky()` (black with star points), `sharp_texture()`, `blurred(img, sigma)`, `motion_blurred(img, length)`, `low_key_portrait()`, `soft_area(img, box, sigma)` (a sharp photo with one region blurred), `pocket_shot()` (low contrast, no edges), `bracket_frames()` (−2 / 0 / +2 EV versions), all as Pillow images at 1600 px and as greyscale NumPy arrays

---

## Phase 2: Foundational (Blocking Prerequisites)

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T003 [P] Write tests for the measurements in tests/unit/test_quality.py: exposure statistics of black / white / mid-grey images; the 12 × 8 sharpness map (sharp texture high everywhere, blurred low everywhere, `soft_area` low only in its box); contrast normalisation (a dark but sharp image is not "blurred"); `sharp_peak` ignores a single hot tile (2nd-highest tile); pack / unpack round-trip within float16 precision (data-model.md QualityMeasure.data); deterministic output
- [X] T004 Implement src/laica/core/quality.py (pure, mypy strict, NumPy only): `QUALITY_VERSION`, `GRID`, `measure(grey: NDArray) -> QualityMeasure` with exposure stats and the sharpness map per research R2, `sharp_peak` / `sharp_median` / `detail`, `pack` / `unpack` (data-model.md QualityMeasure.data); constants from contracts/suggestion-rules.md
- [X] T005 [P] Write tests for the catalog schema v4 in tests/unit/test_session_store.py: migration v3 → v4 keeps all existing data; `item_quality` round-trip keyed by (folder, item) with data-model.md QualityMeasure.signature and QualityMeasure.version (a different signature or older version reads as missing); `suggestion_state` round-trip (data-model.md SuggestionState.state, SuggestionState.reasons, SuggestionState.signature); `photo_group.dup_check` default 0 (data-model.md Group duplicate switch)
- [X] T006 Implement schema v4 in src/laica/core/session_store.py: `SCHEMA_VERSION = 4`, tables `item_quality` and `suggestion_state`, column `photo_group.dup_check`, additive migration, read / write methods (`qualities(folder)`, `save_qualities`, `suggestion_states(folder)`, `save_suggestion_states`, `set_dup_check(group_id, on)`)
- [X] T007 Add `SuggestionState` (data-model.md SuggestionState) and `SuggestionChange` (data-model.md SuggestionChange) to src/laica/core/models.py, and the preference defaults `rejects.level`, `rejects.off`, `rejects.duplicates`, `rejects.section_open`, `view.sharpness_mask`, `view.sharpness_mask_colour` to `SETTING_DEFAULTS` (data-model.md Preferences)
- [X] T008 [P] Write tests for the history in tests/unit/test_history_suggestions.py: a `SuggestionChange` sets marks and states together, one undo restores both exactly (also from CONFIRMED back to open, and DISMISSED back to CONFIRMED), redo re-applies; written to the catalog through the history hooks
- [X] T009 Implement `apply_suggestions` / undo / redo of `SuggestionChange` in src/laica/core/history.py (marks through the existing decision writes, states through `save_suggestion_states`; `drop_items` also drops changes touching removed items)
- [X] T010 Add `quality_batch_task(items, folder)` to src/laica/imaging/decode_pool.py: per item the upright preview at `QUALITY_EDGE` (load_preview), greyscale array, `quality.measure`, packed bytes with the item signature; `None` for unreadable photos; never raises for one item (research R1)
- [X] T011 Create src/laica/ui/rejects.py with `RejectsController` (like `PeopleController`): loads cached measurements and states in the folder-open worker, schedules `quality_batch_task` after the descriptors at `Priority.ANALYSIS` in batches of 8 for items without a current measurement (data-model.md QualityMeasure.signature, QualityMeasure.version), stores results through the window's `_persist_queue`, skips everything when `rejects.level` is `off`, and calls `on_changed` when new measurements arrive
- [X] T012 Wire the controller in src/laica/ui/main_window.py: create it next to `PeopleController`, start it where the face analysis starts (after `metadata_settled` and the descriptors), result routing through `GuiBridge`, history hooks for `SuggestionChange`

**Checkpoint**: opening a folder stores measurements in the catalog; nothing visible yet

---

## Phase 3: User Story 1 - Clear out the obvious failures in one step (Priority: P1) 🎯 MVP

**Goal**: failed photos appear in "Suggested to remove" after the last group, with reasons; one action rejects them all; nothing is decided automatically.

**Independent Test**: spec.md US1 — black, white and blurred frames among sharp ones are listed with reasons, nothing is rejected until "Reject all suggested", one undo restores.

### Tests for User Story 1

- [X] T013 [P] [US1] Write rule tests in tests/unit/test_rejects.py (contracts/suggestion-rules.md rules 1–8, 11–13): black / white / blurred / badly exposed / accidental from `quality_images`; a night sky, a low-key portrait and a panning shot (sharp area on a blurred background) are not suggested; bracket frames never get exposure reasons and panorama frames never "accidental" (rule 3); a closed stack is judged by its best frame (rule 2); photos marked keep or reject by the user are never suggested (rule 1); a rated photo is suggested (spec clarification); several reasons → one suggestion listing all; the section order (data-model.md Reason order, then capture time, then key); level `off` → none
- [X] T014 [P] [US1] Write UI tests in tests/ui/test_rejects.py (store measurements before opening a folder, like the face tests): the section appears after the last group in the gallery and the group gallery with reason headings and counts; nothing is marked rejected; `Mod+Shift+B` rejects all open suggestions (respecting an active filter) in one undoable step and they stay in the section shown as rejected (FR-011); `X` on one suggestion confirms only it; photos the user rejects by hand inside a group stay in the group (FR-011a); the finalize overview lists only rejected photos and says how many suggestions are open (FR-017)

### Implementation for User Story 1

- [X] T015 [US1] Implement src/laica/core/rejects.py (pure, mypy strict): `Reason` in data-model.md Reason order with labels, `ReasonHit`, `Suggestion`, `Level`, `Context` (stack role, best frame, faces, decision, state), `suggest(measure, context, level, off) -> Suggestion | None` for BLACK, BLURRED, WHITE, EXPOSURE, ACCIDENTAL per contracts/suggestion-rules.md, `strength` and the detail text (rule 11), `section_order(suggestions, times)` (rule 13); SUBJECT_SOFT, EYES_CLOSED, DUPLICATE come in later stories
- [X] T016 [US1] Derive suggestions in src/laica/ui/rejects.py: per culling unit (pairs once, closed stacks by their best frame — Principle VI) from measurements, stacks (`model.stack_of`), decisions and `suggestion_state` (data-model.md SuggestionState.state: CONFIRMED stays in the section while the mark is reject); re-derive in ≤ 50 ms for 1,000 photos on any change of decisions, stacks, level or switches
- [X] T017 [US1] Order the section in src/laica/ui/gallery_model.py: `GalleryFilterProxy` keeps group order and moves section members (open + CONFIRMED) after the last group, ordered by `section_order`; a `SuggestionRole` (reasons, open / confirmed) for the delegate; group membership in `Grouping` is never changed (FR-010)
- [X] T018 [US1] Paint the section in src/laica/ui/gallery_view.py and src/laica/ui/gallery_delegate.py: a "Suggested to remove · N" band after the last group in the normal gallery and a last, non-editable pseudo-group in the group gallery (cannot be renamed, merged, split or exported); small reason sub-headings; open suggestions with a dashed "suggested" frame and reason text, confirmed ones with the normal reject look (FR-009); collapsible (`rejects.section_open`)
- [X] T019 [US1] Add the actions in src/laica/ui/main_window.py per contracts/keyboard-shortcuts.md: `rejects.jump` (Shift+R), `rejects.next` / `rejects.prev` (B / Shift+B), `rejects.reject_all` (Mod+Shift+B → one `SuggestionChange`: mark REJECTED + CONFIRMED, message with the number); `X` on a suggested photo also records CONFIRMED in the same change; a "Suggestions" part of the Cull menu
- [X] T020 [US1] Show open suggestions in src/laica/ui/finalize_dialog.py (FR-017, research R10): open suggestions are not in the removal list; a line "N suggestions not decided yet — Review (R)"; `finalize.review_suggestions` (R, context F) closes the overview and jumps to the section
- [X] T021 [P] [US1] Add the sidebar count and the filter chip "Suggested to remove" (`filter.suggested`, Alt+B) in src/laica/ui/sidebar.py and the proxy filter in src/laica/ui/gallery_model.py (FR-015)
- [X] T022 [US1] Add the contract rows of contracts/keyboard-shortcuts.md for US1 to tests/ui/test_shortcut_contract.py

**Checkpoint**: MVP — failed frames collected and rejected in one step

---

## Phase 4: User Story 2 - Put a good photo back where it belongs (Priority: P1)

**Goal**: a photo taken back reappears in the group that contains it now (or as a single), with the chosen mark, and is not suggested again.

**Independent Test**: spec.md US2 — take back a grouped and a single photo; both return to their places; not suggested again after re-opening; undo puts them back into the section.

### Tests for User Story 2

- [X] T023 [P] [US2] Extend tests/ui/test_rejects.py: `P` on a suggestion → keep, back in its group at its time position; `D` → unmarked, back; `U` on a CONFIRMED suggestion → unmarked, back (CONFIRMED → DISMISSED); a single stays a single; after merging / splitting / renaming groups while the photo is in the section it returns into the group containing it now (V5); re-open the folder → not suggested again (data-model.md SuggestionState.reasons); a changed file signature voids the dismissal (data-model.md SuggestionState.signature); a new reason not dismissed makes it an open suggestion again showing only that reason; undo returns it to the section
- [X] T024 [P] [US2] Extend tests/unit/test_rejects.py for rule 12 (dismissed reasons suppressed for the same signature)

### Implementation for User Story 2

- [X] T025 [US2] Implement dismissal in src/laica/core/rejects.py (rule 12) and the `rejects.dismiss` action (D, G / L) in src/laica/ui/main_window.py: one `SuggestionChange` with state DISMISSED (data-model.md SuggestionState.reasons = the reasons shown), mark unchanged; `P` / `U` on a section photo set the mark and DISMISSED in the same change
- [X] T026 [US2] Keep the selection sensible in src/laica/ui/main_window.py / src/laica/ui/gallery_view.py: after a photo leaves the section the selection moves to the next section photo (keyboard flow), and the gallery does not jump; the photo's place in its group is the proxy's normal order (no extra bookkeeping, research R8)

**Checkpoint**: US1 + US2 = the user's main request (P1) complete

---

## Phase 5: User Story 3 - Check why a photo is suggested (Priority: P2)

**Goal**: reasons and the checked areas are visible; "Subject out of focus" judged by faces.

**Independent Test**: spec.md US3 — a soft-face photo is suggested as "Subject out of focus"; in the large view the reason and `Shift+D` details are shown; a sharp face further back keeps a photo out.

### Tests for User Story 3

- [X] T027 [P] [US3] Extend tests/unit/test_rejects.py for rule 6 (SUBJECT_SOFT): all usable faces soft and the background sharp → suggested; a soft large face in front and a sharp smaller face behind → **not** suggested; a face sharp only at its eyes counts as sharp (maximum tile); faces narrower than `FACE_MIN_WIDTH` ignored; no usable face → not judged; BLURRED wins over SUBJECT_SOFT
- [X] T028 [P] [US3] Extend tests/ui/test_rejects.py: the large view shows the reasons as text distinct from the decision; `Shift+D` marks the checked faces and the sharpest area and shows the detail text; `B` steps through suggestions in the large view

### Implementation for User Story 3

- [X] T029 [US3] Add SUBJECT_SOFT to src/laica/core/rejects.py per contracts/suggestion-rules.md rule 6 (faces as boxes in image fractions; tiles covered by each box; the sharpest usable face vs `sharp_peak`; no focus point — research R4)
- [X] T030 [US3] Pass the folder's face boxes from `PeopleController` (only when face recognition is on and the photo is analysed) into the context in src/laica/ui/rejects.py; re-derive when faces change
- [X] T031 [US3] Show reasons in src/laica/ui/loupe_view.py: a reason line for suggested photos (distinct from the keep / reject marker, FR-009) and the `rejects.details` overlay (Shift+D, context L): outlines of the checked faces, the sharpest tile, the detail text

---

## Phase 6: User Story 6 - See which areas are sharp (Priority: P2)

**Goal**: a sharpness mask overlay in the large view and the comparison view for any photo.

**Independent Test**: spec.md US6 — `Shift+S` on a sharp-subject / blurred-background photo covers the subject, not the background; stays aligned when zooming / panning; follows to the next photo; each comparison cell shows its own mask.

### Tests for User Story 6

- [X] T032 [P] [US6] Write tests in tests/unit/test_quality.py for `sharpness_mask(grey)`: the sharp region of `soft_area` images is marked, the blurred region is not; a black or fully blurred image gives an (almost) empty mask; dark-but-sharp detail is marked (contrast normalisation shared with R2); output size equals the input size, one byte per pixel
- [X] T033 [P] [US6] Write UI tests in tests/ui/test_sharpness_mask.py: `Shift+S` toggles the mask in the large view and remembers it (data-model.md Preferences `view.sharpness_mask`); the mask layer uses the image transform (aligned at fit and at 100 %); moving to the next photo requests its mask; the comparison view shows one mask per cell; a photo with no sharp areas shows the note "No sharp areas found"; no files are written into the photo folder

### Implementation for User Story 6

- [X] T034 [US6] Implement `sharpness_mask(grey) -> NDArray[uint8]` in src/laica/core/quality.py (research R12: per-pixel contrast-normalised Laplacian energy, small smoothing window, threshold from the same `SHARP_REF`-relative limit as "sharp")
- [X] T035 [US6] Add `sharpness_mask_task(item, folder, edge)` to src/laica/imaging/decode_pool.py (preview at the loupe's display size ≤ 2560 px, returns the compressed mask and its size)
- [X] T036 [US6] Paint the mask in src/laica/ui/loupe_view.py: tinted layer (accent or contrast colour, data-model.md Preferences `view.sharpness_mask_colour`, ~45 % opacity) under the face frames, drawn with the image transform; in-memory cache of current ± 2 photos (data-model.md SharpnessMask), prefetch of neighbours while on, requests at `Priority` above analysis
- [X] T037 [US6] Show the mask per cell in src/laica/ui/compare_view.py
- [X] T038 [US6] Register `view.sharpness_mask` (Shift+S, contexts L and C) in src/laica/ui/main_window.py, add it to the View menu, the contract rows to tests/ui/test_shortcut_contract.py

---

## Phase 7: User Story 4 - Choose how cautious LAICA is (Priority: P3)

**Goal**: level and per-reason switches in the settings, effective at once.

**Independent Test**: spec.md US4 — switching to "normal" adds borderline photos at once; switching a reason off removes only its suggestions; "off" hides the section and stops the analysis.

- [X] T039 [P] [US4] Write tests in tests/ui/test_rejects.py: level change re-derives at once without new decode-pool tasks; a reason switched off (data-model.md Preferences `rejects.off`) removes photos suggested only for it; `off` (data-model.md Preferences `rejects.level`) hides the section and schedules no `quality_batch_task`
- [X] T040 [US4] Add a "Suggestions" part to src/laica/ui/settings_dialog.py: level (cautious / normal / off), one switch per reason, "weaker near-duplicates for all groups" (`rejects.duplicates`), mask colour; stored as preferences; reset with the other settings

---

## Phase 8: User Story 5 - Thin out a burst inside its group (Priority: P3)

**Goal**: opt-in per group; weaker near-duplicates get a tab and stay in the group.

**Independent Test**: spec.md US5 — switch on for one group; softer near-identical frames get a tab, stay in place; one action rejects them; other groups untouched.

### Tests for User Story 5

- [X] T041 [P] [US5] Extend tests/unit/test_rejects.py for rule 10 / research R7: duplicate sets by descriptor score ≥ `DUP_SIM` and capture gap ≤ `DUP_GAP`; the sharpest (sharpest face if any, else `sharp_peak`) is never marked; keep-marked photos never marked; frames ≤ `DUP_RATIO` × reference marked; only groups with the switch on (data-model.md Group duplicate switch)
- [X] T042 [P] [US5] Extend tests/ui/test_rejects.py: right-click on a group → "Suggest weaker duplicates in this group" and `Mod+Shift+D` toggle it; marked frames show the tab and stay in the group (never in the section, FR-015b); `Alt+Shift+X` rejects the group's marked frames in one undoable step and they stay in the group; `D` on a marked frame removes the tab permanently; switching off hides open tabs; rename keeps the switch, merge takes it on if either was on, split gives both parts the switch

### Implementation for User Story 5

- [X] T043 [US5] Add DUPLICATE to src/laica/core/rejects.py (`duplicate_sets(members, descriptors, times)`, marking per research R7)
- [X] T044 [US5] Carry `dup_check` through group edits in src/laica/core/grouping.py (rename keeps, merge = either, split = both, new = off — data-model.md Group duplicate switch) and store it via src/laica/core/session_store.py
- [X] T045 [US5] Show the tab ("Weaker than IMG_1234") in src/laica/ui/gallery_delegate.py; actions `rejects.group_duplicates` (Mod+Shift+D) and `rejects.group_reject_marked` (Alt+Shift+X) plus the group right-click entries in src/laica/ui/main_window.py; contract rows in tests/ui/test_shortcut_contract.py

---

## Phase 9: "Eyes closed" reason (US1 extension, licence-gated, optional)

- [X] T046 [US1] Verify the licence of the eye-state model candidate (Open Model Zoo `open-closed-eye-0001`) and of its training data (research R6); record the result in specs/006-reject-suggestions/research.md. **If not clearly permissive, stop here**: mark T047–T050 as dropped, remove EYES_CLOSED from the settings and the contract, and note it in the spec's clarifications
- [X] T047 ~~[US1] Bundle the model in src/laica/models/ (SHA-256 checked like YuNet / SFace), add it to feature 005's licence list (specs/005-face-recognition/contracts/licenses.md, src/laica/licenses/, About dialog) and tests/unit/test_licenses.py passes~~ — **dropped** (T046: no clearly licensed eye-state model)
- [X] T048 ~~[US1] Measure eye states in src/laica/imaging/face_models.py inside the face analysis (eye regions from the YuNet landmarks); store `face.eyes_closed` in src/laica/core/people_store.py (data-model.md Face eye state; schema bump of people.sqlite3, removed with the face data)~~ — **dropped** (T046: no clearly licensed eye-state model)
- [X] T049 [P] [US1] Write tests: tests/unit/test_rejects.py for rule 9 (every usable face closed → suggested; one open face → not; unmeasured faces → not); tests/unit/test_people_store.py for the new column and its deletion — rule 9 tests written (the rule stays inactive); the people-store part dropped with T048
- [X] T050 ~~[US1] Add EYES_CLOSED to src/laica/core/rejects.py and pass eye states into the context in src/laica/ui/rejects.py~~ — **dropped** (T046: no clearly licensed eye-state model)

---

## Phase 10: Polish, Calibration (at the end)

- [X] T051 [P] Add the feature to the Quick Start in src/laica/ui/help_content.py (keys as `{key:<action id>}`; that suggestions never delete anything; the sharpness mask)
- [X] T052 [P] Add the key hints for a selected suggestion (X reject, D not a reject, P keep, B next) in src/laica/ui/key_hints.py
- [X] T053 [P] Add perf budget P12 to tests/perf/test_budgets.py: measurements of 1,000 generated photos ≤ 5 min (SC-006), no GUI stall > 50 ms meanwhile, re-deriving suggestions ≤ 50 ms, mask visible ≤ 0.5 s after `Shift+S` (SC-007)
- [X] T054 [P] Add the calibration tool tests/tools/reject_report.py: measures one or more folders headless, compares with `testdata/rejects/expected.json` (photo → reasons or "keep"), prints found / missed / wrongly suggested per reason and a sweep of the limits of contracts/suggestion-rules.md for both levels
- [X] T055 [P] Update CLAUDE.md (feature 006 modules, schema v4, the section as a view, sharpness mask) and README.md
- [X] T056 Run `.venv/bin/ruff check .`, `.venv/bin/mypy src/laica/core`, `.venv/bin/pytest`, `.venv/bin/pytest tests/perf -m perf`; record results in specs/006-reject-suggestions/checklists/validation.md
- [ ] T057 **Calibration on the user's photos**: the user labels a few failed and borderline photos in `testdata/rejects/expected.json`; run tests/tools/reject_report.py, set `SHARP_REF` and adjust the limits in contracts/suggestion-rules.md (SC-001 ≥ 90 % found, SC-002 ≤ 3 % of kept photos suggested); add the opt-in test tests/integration/test_rejects_samples.py (`@pytest.mark.samples`); record the outcome in validation.md. Nothing of the data is committed
  - Partial 2026-12-03: `SHARP_REF` set on 233 of the user's samples (validation.md); the labelled list is still to come.
- [ ] T058 Walk through quickstart.md V1–V10 by hand and record the outcome in specs/006-reject-suggestions/checklists/validation.md

---

## Later (user decision 2026-12-04)

- [X] T059 Revisit "Subject out of focus" once LAICA recognises subjects other than persons (animals,
  objects, the main subject of a photo): today the subject is only a found face, so photos without
  faces are judged only as "Blurred". Until then the reason stays as it is (cautious, confirmed on
  the faces themselves).
  **Done by feature 007** (rule 6b, specs/007-object-recognition/contracts/subject-rules.md §3):
  without a face the main subject is judged, confirmed on the subject itself at 2,400 px; a sharp
  subject keeps a photo out of "Blurred". Its limits are calibrated with feature 007's T045.

## Dependencies & Execution Order

- **Setup (Phase 1)** → **Foundational (Phase 2)** → stories
- **US1 (Phase 3)**: after Foundational — the MVP
- **US2 (Phase 4)**: after US1 (taking back needs the section)
- **US3 (Phase 5)**: after US1; uses feature 005's faces
- **US6 (Phase 6)**: after Foundational only (shares `core/quality.py`); can run in parallel with US1–US3
- **US4 (Phase 7)**: after US1 (and US3 / US5 for their switches, added as they land)
- **US5 (Phase 8)**: after US1
- **Eyes closed (Phase 9)**: after US3; gated by T046
- **Polish (Phase 10)**: last; T057 needs T054 and the user's labelled photos

Within a story: tests first (failing), then core (quality.py, rejects.py) → imaging → UI → wiring.
Same-file tasks run in order (rejects.py: T015 → T025 → T029 → T043 → T050; main_window.py: T012 →
T019 → T025 → T026 → T038 → T045; gallery_model.py: T017 → T021).

## Parallel Opportunities

- Setup: T002; Foundational tests: T003, T005, T008
- US1 tests: T013, T014; US2: T023, T024; US3: T027, T028; US6: T032, T033; US5: T041, T042
- US6 as a whole can be built next to US1–US3 (different files except main_window.py)
- Polish: T051–T055

## Parallel Example: User Story 6

```text
Tests together:  T032 (test_quality.py) ‖ T033 (test_sharpness_mask.py)
Then:            T034 (quality.py) → T035 (decode_pool.py) → T036 (loupe_view.py) ‖ T037 (compare_view.py) → T038
```

## Implementation Strategy

1. Phases 1–2, then **US1 + US2 = MVP**: failed frames collected, rejected in one step, good ones
   back into their groups
2. US3 (faces, "why") and US6 (sharpness mask)
3. US4 (levels and switches), US5 (weaker duplicates per group)
4. Eyes closed only if the model's licence is clear (T046)
5. Polish; **calibration on the user's photos last** (T057), then the hands-on walkthrough (T058)
6. Commit after each story; never commit `testdata/`
