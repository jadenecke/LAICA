# Implementation Plan: Face Recognition and Person Search

**Branch**: `005-face-recognition` | **Date**: 2026-12-03 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/005-face-recognition/spec.md`; user input for
planning: "this project will be published as open source project. there is no commercial
interest. All used licenses should be highlighted."

## Summary

LAICA finds faces in each opened folder (YuNet detector, MIT), describes them with 128 numbers
(SFace, Apache-2.0), both bundled and run by OpenCV (Apache-2.0) on the CPU with optional OpenCL
acceleration — entirely offline. Unnamed faces are grouped into clusters shown in a new People
section of the sidebar, where the user names, merges and ignores them; named persons go into one
person library shared by all folders, which keeps up to 20 example faces per person as numbers
only (no pictures). In other folders, known persons are suggested (marked) and confirmed or
rejected. The gallery filters by persons (together / either). All face data lives in a separate
`people.sqlite3`, so deleting a person, a folder's faces or everything is simple, final and
verifiable. A licence overview lists every component LAICA uses, and the About dialog and a
licences folder carry the notices.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**: PySide6, Pillow, NumPy, rawpy, exifread, send2trash, platformdirs; **new:
`opencv-python-headless` ≥ 4.10** (Apache-2.0, bundles FFmpeg LGPL-2.1). Bundled models:
YuNet 2023mar (MIT), SFace 2021dec (Apache-2.0). Licences: [contracts/licenses.md](contracts/licenses.md).

**Storage**: new SQLite file `people.sqlite3` (per-user data dir; tables person, example_face,
face, rejection, folder_analysis, people_setting; `secure_delete`); culling catalog unchanged
(schema stays v3).

**Testing**: pytest, pytest-qt (offscreen), pytest-socket; synthetic face vectors for clustering /
matching; raw-file scans for deletion; licence completeness test; opt-in `testdata/people/` for
accuracy and calibration; perf P11.

**Target Platform**: Windows 10+, macOS 13+ (arm64 and x86_64), Linux — OpenCV wheels exist for
all (the reason ONNX Runtime was not chosen, research F2).

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**: no measurable slowdown of folder opening (P1–P4); faces of 1,000 photos in
≤ 10 min on the CPU, expected 1–2 min (SC-004); person filter ≤ 1 s for 1,000 photos (SC-003);
naming / merging / confirming reflected ≤ 100 ms.

**Constraints**: offline; nothing analysed before the one-time consent; never write into photo
folders; analysis only after `metadata_settled` and the descriptors, in the decode pool; deletion
final and complete ([contracts/privacy-and-deletion.md](contracts/privacy-and-deletion.md)).

**Scale/Scope**: ~20 new actions, 2 new shortcut contexts (P, B), 1 new sidebar section, 1 new
dialog (person library), 1 consent dialog, 3 new core modules, 1 new database, model files
~40 MB.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | Models bundled; inference on the user's machine; face data only in `people.sqlite3` in the user data dir; no network; nothing in photo folders | ✅ |
| II. Suggest, Never Decide | Recognised names are suggestions, visibly marked ("?"), confirmed or rejected by the user; faces never change marks, ratings, groups or files; filters are user actions | ✅ |
| III. No Silent Deletion | Photos are never touched; deleting *people data* is an explicit, confirmed action that states it cannot be undone | ✅ |
| IV. Fast and Responsive | Faces found in the decode pool after load at analysis priority, cancellable, cached; filter via the proxy | ✅ |
| V. CPU-First, GPU-Accelerated | OpenCV DNN on the CPU by default; OpenCL target used when available | ✅ |
| VI. Stack-Aware | A pair analysed once; stacks count a person once and match when any frame does | ✅ |
| VII. Keyboard-First | Every action has a key or a menu entry with an assignable key ([contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md)); naming fully keyboard-driven in the People section | ✅ |
| VIII. Portability | OpenCV wheels for Windows, macOS arm64 / x86_64, Linux; per-user paths via platformdirs | ✅ |
| IX. Minimal Design | A compact sidebar section; face frames only on request; small "?" for suggestions | ✅ |
| Licences (user request, open source) | Every component and model permissive or LGPL used as separate libraries; all listed in [contracts/licenses.md](contracts/licenses.md), the About dialog and `src/laica/licenses/`; InsightFace rejected (research-only) | ✅ |

**Post-design re-check (after Phase 1)**: unchanged — all gates pass. No Complexity Tracking
entries.

**Open item outside this feature (owner decision before publishing)**: LAICA's own licence is
still `LicenseRef-Proprietary` in `pyproject.toml`; all dependencies allow any common open-source
licence.

## Project Structure

### Documentation (this feature)

```text
specs/005-face-recognition/
├── plan.md
├── research.md          # Phase 0: decisions F1–F12 (models, runtime, licences, storage …)
├── data-model.md        # Phase 1
├── quickstart.md        # Phase 1: validation guide
├── contracts/
│   ├── licenses.md              # every licence LAICA uses (user request)
│   ├── recognition-rules.md
│   ├── privacy-and-deletion.md
│   └── keyboard-shortcuts.md
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/laica/
├── models/                       # NEW: face_detection_yunet_2023mar.onnx, face_recognition_sface_2021dec.onnx
├── licenses/                     # NEW: licence texts (Apache-2.0, MIT, BSD-3, LGPL-2.1/3.0, PSF, MIT-CMU, OpenCV third-party)
├── core/
│   ├── faces.py                  # NEW: clusters, matching, example selection, PersonFilter, PeopleChange (pure)
│   ├── people_store.py           # NEW: people.sqlite3 (secure_delete, clear-all by file), consent setting
│   ├── models.py                 # + Face, Person, PeopleChange types
│   └── history.py                # + PeopleChange
├── imaging/
│   ├── face_models.py            # NEW: OpenCV FaceDetectorYN / FaceRecognizerSF wrapper (per process)
│   └── decode_pool.py            # + face_batch_task
├── platform/paths.py             # + people database path
└── ui/
    ├── people_section.py         # NEW: sidebar People section (context P)
    ├── person_library.py         # NEW: library dialog (context B)
    ├── face_consent.py           # NEW: one-time explanation dialog
    ├── person_find.py            # NEW: Mod+F name search field
    ├── gallery_model.py          # PeopleRole, person filter in GalleryFilterProxy
    ├── gallery_delegate.py       # small person badge / "?"
    ├── loupe_view.py             # face frames
    ├── sidebar.py, key_hints.py, shortcuts.py, help_content.py (licences list), settings_dialog.py
    └── main_window.py            # wiring, People menu, background analysis

tests/
├── helpers/face_vectors.py       # NEW: synthetic SFace-like vectors (persons with variation)
├── unit/test_faces.py, test_people_store.py, test_people_deletion.py, test_face_models.py,
│        test_licenses.py, test_history_people.py
├── ui/test_people_section.py, test_person_filter.py, test_person_library.py, test_face_consent.py,
│      test_shortcut_contract.py (+ rows)
├── integration/test_people_samples.py   # opt-in, testdata/people/
└── perf/test_budgets.py          # + P11
```

**Structure Decision**: Single project as before; model inference in `imaging/` (OpenCV is an
imaging dependency, kept out of `core`), all rules pure in `core/faces.py` (mypy strict), the
separate people database in `core/people_store.py`.

## Complexity Tracking

None.
