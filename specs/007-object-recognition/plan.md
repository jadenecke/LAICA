# Implementation Plan: Subjects and Objects

**Branch**: `007-object-recognition` | **Date**: 2026-12-04 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/007-object-recognition/spec.md`

## Summary

After the similarity descriptors, LAICA runs two small bundled models on every culling unit's
preview in the background (decode pool, OpenCV DNN, CPU):

- **YOLOX-tiny** (Apache-2.0) names everyday objects (the 80 COCO kinds) with frames and confidences.
- **U²-Net-p** (Apache-2.0) outlines the most salient region: the main subject, whatever it is.

A pure rule picks the main subject (salient region, named when an object matches it, or "no clear
subject"). The results are cached in the catalog (schema v5) by file signature.

The subject feeds two uses:

1. **"Subject out of focus"** (rule 6 of feature 006) falls back from faces to the main subject.
   The subject's focus is measured on the subject itself at 2400 px, exactly like face focus, and
   only for candidates. A sharp subject also keeps a photo out of "Blurred".
2. **Group suggestions** (feature 003) get a subject signal. Within a few seconds, a clear change
   of subject splits a series only if the photos also look somewhat different. Above that gap, it
   splits on its own. The same subject lowers the look bar. User groups are never touched.

On top of these, the large view's frames key (Shift+F) shows the subject outline and labelled
object frames next to the face frames, and the sidebar lists them. The find field (Mod+F) offers
objects next to persons, and the existing person filter combines both.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**:
- Existing: PySide6, Pillow, NumPy, OpenCV headless (feature 005).
- No new library.
- **Two new bundled models** (research R1, R2):
  - `object_detection_yolox_tiny.onnx` (20.2 MB);
  - `salient_u2netp.onnx` (4.6 MB);
  - both SHA-256 checked, as for the face models.

**Storage**:
- Culling catalog schema v4 → **v5**: `item_subjects` and `subject_focus`.
- Preference `subjects.enabled` (default on).
- Grouping rules version 3 → 4.

**Testing**:
- pytest and pytest-qt (offscreen).
- Pure rules are tested with synthetic `SubjectInfo` values. Model wrappers run on synthetic
  images, marked `models` and skipped when a model file is missing.
- Opt-in `samples` calibration on `testdata/subjects/` (labelled by the user) and the existing
  grouping reference shoots.
- Perf budget P13.

**Target Platform**: Windows, macOS (arm64 / x86_64), Linux (unchanged).

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**:
- Measured on this machine, single thread: detector 81 ms and subject 300 ms (256 px) per photo
  (research R3).
- 1,000 photos in ≤ 5 min CPU-only with two analysis jobs (SC-004), with no slowdown of browsing
  (P1–P4).
- Re-deriving suggestions and groups from cached results: ≤ 50 ms per 1,000 photos.
- Object filter: ≤ 1 s (SC-005), in practice in memory.

**Constraints**:
- Offline; never write into photo folders.
- Analysis only after `metadata_settled` and the descriptors, in the decode pool.
- Nothing is decided automatically (Principle II).
- Stacks are judged by their cover / best frame (Principle VI).
- Model licences must be permissive. No AGPL / GPL detectors (Ultralytics YOLOv5/v8/v11,
  YOLOv6/7/9).

**Scale/Scope**:
- 2 bundled models, 2 new core modules, 1 imaging module, 2 decode-pool tasks, 1 UI controller.
- Grouping rule extension and rule 6 extension.
- Loupe frames layer, sidebar section, find dialog extension, settings switch.
- 1 new action and 3 relabelled ones.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | The models are bundled in the app (no download at runtime) and run on the user's machine; results go only into the local catalog | ✅ |
| II. Suggest, Never Decide | Subjects only feed suggestions (focus reason, suggested groups) and views; user groups and decisions are never changed (FR-008) | ✅ |
| III. No Silent Deletion | No file operation; finalize is unchanged | ✅ |
| IV. Fast and Responsive | Decode-pool task at analysis priority after the descriptors, batched, at most two jobs; cached by signature; subject focus only for candidates; regrouping keeps the user's place | ✅ |
| V. CPU-First | Small models (24.8 MB together) through OpenCV DNN on the CPU; the OpenCV backend can use a GPU later without a change of model | ✅ |
| VI. Stack-Aware | One analysis per culling unit (pair once); a closed stack uses its cover for groups and its best frame for focus; filter presence is the union of its frames | ✅ |
| VII. Keyboard-First | Frames, find and filter keep their keys; the new switch is registered and can be bound ([contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md)) | ✅ |
| VIII. Portability | ONNX through OpenCV on all three platforms; no platform code | ✅ |
| IX. Minimal Design | Frames only on request (existing key); one sidebar line; objects in the existing find field | ✅ |
| Licences (open source) | YOLOX (Apache-2.0, Megvii), U²-Net (Apache-2.0, Qin et al.), ONNX export of U²-Net-p by rembg (MIT); added to the licence overview ([contracts/licenses.md](contracts/licenses.md)) | ✅ |
| Privacy (feature 005) | "person" objects identify no one; no consent needed; face consent unchanged (FR-003) | ✅ |

**Post-design re-check (after Phase 1)**: unchanged; all gates pass. No Complexity Tracking
entries.

## Project Structure

### Documentation (this feature)

```text
specs/007-object-recognition/
├── plan.md
├── research.md          # R1–R11
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── subject-rules.md        # detection limits, main subject, focus (rule 6b), grouping rule 4b
│   ├── keyboard-shortcuts.md
│   └── licenses.md             # additions to 005's licence contract
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/laica/
├── models/
│   ├── object_detection_yolox_tiny.onnx   # NEW (Apache-2.0)
│   └── salient_u2netp.onnx                # NEW (Apache-2.0; ONNX export MIT)
├── licenses/                    # + YOLOX notice, U²-Net notice, rembg-MIT.txt; README rows
├── core/
│   ├── subjects.py              # NEW: ObjectBox, SubjectInfo, OBJECT_NAMES, limits, main-subject choice,
│   │                            #      pack / unpack, subject_sign / subject_similarity, presence tokens (pure)
│   ├── grouping.py              # rule 4b: subject signal (Thresholds + subjects=), GROUPING_VERSION 4
│   ├── rejects.py               # rule 6b: SubjectBox; subject_candidate for subjects; sharp subject vetoes BLURRED
│   ├── quality.py               # subject_focus(grey, box, mask) (face_focus on a masked crop)
│   ├── faces.py                 # PersonFilter accepts "obj:<name>" tokens (unchanged logic)
│   └── session_store.py         # schema v5: item_subjects, subject_focus
├── imaging/
│   ├── subject_models.py        # NEW: YOLOX-tiny + U²-Net-p via cv2.dnn, lazy per process, SHA-256
│   └── decode_pool.py           # + subject_batch_task, subject_focus_task
└── ui/
    ├── subjects.py              # NEW: SubjectsController (schedule, cache, presence, feeds rejects + grouping)
    ├── rejects.py               # subject boxes / focus requests next to faces
    ├── loupe_view.py            # subject outline + object frames in the frames layer; "Show why" subject
    ├── sidebar.py               # "Subject" line in the People section → "In this photo"
    ├── person_find.py           # objects offered next to persons
    ├── gallery_model.py         # presence = persons ∪ obj tokens for the filter
    ├── settings_dialog.py       # "Recognise subjects and objects" switch
    ├── status_items.py          # "Subjects" task in the background-work item
    ├── help_content.py          # object list, what the frames show
    └── main_window.py           # wiring, action relabels, regroup trigger

tests/
├── helpers/subject_infos.py              # NEW: synthetic SubjectInfo builders
├── unit/test_subjects.py                 # NEW: choice, limits, pack, similarity, tokens
├── unit/test_grouping.py                 # + rule 4b cases
├── unit/test_rejects.py                  # + rule 6b cases
├── unit/test_store_migration_v5.py       # NEW
├── unit/test_subject_models.py           # NEW (marker models): shapes, timing sanity, SHA
├── unit/test_licenses.py                 # + new rows
├── ui/test_subjects.py                   # NEW: frames, sidebar, find / filter, switch off
├── tools/subject_report.py               # NEW: calibration (focus, objects, grouping with / without)
└── perf/test_budgets.py                  # + P13
```

**Structure Decision**:
- Single project as before.
- Model inference lives in `imaging/subject_models.py` (arrays in, raw boxes and mask out), like
  `face_models.py`. Every decision is pure in `core/subjects.py`, `core/rejects.py` and
  `core/grouping.py` (mypy strict).
- One UI controller like `PeopleController` and `RejectsController`.

## Complexity Tracking

None.
