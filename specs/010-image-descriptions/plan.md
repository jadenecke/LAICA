# Implementation Plan: Image Descriptions

**Branch**: `010-image-descriptions` | **Date**: 2026-12-10 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/010-image-descriptions/spec.md`

## Summary

Two bundled models run in the background analysis process, after faces, subjects and quality, on
each culling unit's preview:

- **OpenCLIP ViT-B/32 (DataComp-XL, MIT)** places photos and English text in one space: free-text
  search and "similar photos" (research R1, R6).
- **Florence-2-base (MIT)** writes one short English sentence per photo: the sidebar description,
  and through it the group content names (R2, R7).

Both run through ONNX Runtime, which becomes a dependency on all platforms (R3), on the GPU when
allowed and on the CPU otherwise. Results are cached in the catalog (schema v6) by file
signature. The find field (Mod+F) takes free text; matches are a gallery filter ordered by score
and cleared with Escape like the other filters. Nothing is decided automatically.

## Technical Context

**Language/Version**: Python 3.12

**Primary Dependencies**:
- Existing: PySide6, Pillow, NumPy, OpenCV headless, ONNX Runtime (macOS so far).
- **Change**: `onnxruntime` on all platforms (MIT; CPU wheels for Windows, macOS, Linux).
- No tokeniser library: pure-Python CLIP BPE and BART byte-level decoding (R5).
- **Bundled models** (int8 for the CPU; SHA-256 checked):
  - `clip_vitb32_image.onnx` (≈ 90 MB), `clip_vitb32_text.onnx` (≈ 65 MB), CLIP vocabulary;
  - `florence2_base_{vision,embed,encoder,decoder}.onnx` (≈ 250 MB together), BART vocabulary.

**Storage**:
- Culling catalog schema v5 → **v6**: `item_description` (R8).
- Preferences `descriptions.enabled` (default on), `descriptions.group_names` (default on).

**Testing**:
- pytest and pytest-qt (offscreen).
- Pure modules with synthetic vectors and texts; model wrappers marked `models` (skipped without
  the files); opt-in `samples` calibration on `testdata/` only.
- Perf budget P15.

**Target Platform**: Windows, macOS (arm64 / x86_64), Linux (unchanged).

**Project Type**: Desktop application (single project, `src/laica`).

**Performance Goals**:
- Description (vector + sentence) ≈ 1 s per photo on one CPU core (R2); 1,000 photos ≤ 30 min
  (SC-003); the selected photo's description within 3 s.
- Search and similar photos over 1,000 photos ≤ 1 s (SC-002), in practice < 50 ms after the
  text encoder's first load.
- Browsing budgets P1–P6 unchanged while the analysis runs.

**Constraints**:
- Offline; the models are bundled; nothing leaves the computer (FR-020).
- Never write into photo folders.
- Analysis in the analysis process only, last in its lane, yielding to the large view.
- Suggestions only (Principle II): no mark, rating, label or group change.
- English only (clarification Q3).

**Scale/Scope**:
- 2 bundled models (6 ONNX files + 2 vocabularies), 4 new core modules, 2 imaging modules,
  1 decode-pool task, 1 UI controller, find field, sidebar line, group names, settings switches.
- 3 new actions.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Check | Status |
|-----------|-------|--------|
| I. Strictly Local | Models bundled (no download); inference on the machine; vectors, captions and searches stay in the local catalog / memory | ✅ |
| II. Suggest, Never Decide | Descriptions, matches and content names are views and suggestions; user names win (FR-016, FR-019) | ✅ |
| III. No Silent Deletion | No file operation; Finish unchanged | ✅ |
| IV. Fast and Responsive | Analysis process, last in the lane, one job, yields to the large view; text encoder lazy on a worker thread; search is an in-memory product | ✅ |
| V. CPU-First | int8 models on the CPU within SC-003; GPU through the existing accelerator with fallback; cached by signature | ✅ |
| VI. Stack-Aware | One description per culling unit; a closed stack uses its cover; search finds the stack | ✅ |
| VII. Keyboard-First | Find (Mod+F), clear (Escape), similar (Alt+S), search for the description (Alt+D) — [contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md) | ✅ |
| VIII. Portability | ONNX Runtime CPU wheels on all three platforms; pure-Python tokenisers | ✅ |
| IX. Minimal Design | One sidebar line; free text in the existing find field; names in the existing places | ✅ |
| Licences | OpenCLIP weights (MIT), Florence-2 (MIT), ONNX Runtime (MIT, already listed); the CLIP model card's "deployment out of scope" note is recorded for the pending licence decision ([contracts/licenses.md](contracts/licenses.md)) | ✅ (note) |

**Post-design re-check (after Phase 1)**: unchanged; all gates pass. The app grows by ≈ 400 MB
(spec Assumptions, clarification Q2). No Complexity Tracking entries.

## Project Structure

### Documentation (this feature)

```text
specs/010-image-descriptions/
├── plan.md
├── research.md          # R1–R10
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── search-and-names.md     # scores, thresholds, name rule, find field behaviour
│   ├── keyboard-shortcuts.md
│   └── licenses.md
├── checklists/requirements.md
└── tasks.md             # Phase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/laica/
├── core/
│   ├── clip_tokens.py        # NEW: CLIP BPE encoder (pure)
│   ├── caption_tokens.py     # NEW: BART byte-level decoder (pure)
│   ├── descriptions.py       # NEW: Description, pack/unpack, name_from, group content names
│   ├── text_search.py        # NEW: scores, matches, similar photos (NumPy, pure)
│   ├── grouping.py           # display_name: content name when on and no user name
│   ├── session_store.py      # schema v6: item_description
│   └── models.py             # preference defaults
├── imaging/
│   ├── clip_model.py         # NEW: image / text encoders (ONNX Runtime)
│   ├── caption_model.py      # NEW: Florence-2 caption, greedy decoding with past key / values
│   ├── accelerator.py        # sessions for the new models
│   └── decode_pool.py        # description_batch_task in the analysis lane
├── models/                   # bundled ONNX files + vocabularies (package data)
├── licenses/                 # OpenCLIP, Florence-2 notices
└── ui/
    ├── descriptions.py       # NEW: DescriptionsController (queue, results, priority, search)
    ├── person_find.py        # find field: free text next to persons and objects
    ├── gallery_model.py      # proxy: text matches (filter + order by score)
    ├── sidebar.py            # description line (clickable words)
    ├── settings_dialog.py    # AI page: descriptions, content names
    ├── main_window.py        # actions, wiring
    └── window/analysis.py    # lane order, priority for the selected photo

tests/
├── unit/test_clip_tokens.py, test_caption_tokens.py, test_text_search.py, test_descriptions.py
├── unit/test_session_store_v6.py
├── models/test_description_models.py   # marked models
├── ui/test_text_search.py, test_descriptions_sidebar.py, test_content_names.py
└── perf/test_budgets.py      # P15
```

**Structure Decision**: single project as before; pure logic in `core/`, model wrappers in
`imaging/`, the controller in `ui/` (same split as features 005–007).

## Complexity Tracking

None.
