# Tasks: Image Descriptions

**Input**: Design documents from `specs/010-image-descriptions/`

**Prerequisites**: plan.md, spec.md, research.md (R1–R10), data-model.md, contracts/
(search-and-names.md, keyboard-shortcuts.md, licenses.md), quickstart.md (D1–D8)

**Tests**: included — the project works test-first (constitution, Development Workflow); every
story has its tests before the implementation.

**Organization**: by user story (spec.md): US1 search by text (P1, MVP), US2 the description
line (P2), US3 content names (P2), US4 similar photos (P3).

## Format: `[ID] [P?] [Story] Description`

- **[P]**: can run in parallel (different files, no dependency on an unfinished task)
- **[Story]**: US1–US4

Rules for every task: only `testdata/` photos; never write into photo folders; models and
vocabularies are downloaded into a fresh directory in the scratch folder and checked before they
are copied into `src/laica/models/`; nothing private in commits.

---

## Phase 1: Setup (Shared Infrastructure)

- [X] T001 Confirm the baseline is green on branch `010-image-descriptions` (`.venv/bin/ruff check .`, `.venv/bin/mypy`, `.venv/bin/pytest`) and record it in specs/010-image-descriptions/checklists/validation.md
- [X] T002 Make `onnxruntime>=1.20` a dependency on all platforms in pyproject.toml (drop the `sys_platform == 'darwin'` marker; research R3), reinstall (`.venv/bin/pip install -e ".[dev]"`), and check `import onnxruntime` and `CPUExecutionProvider` in the venv
- [X] T003 Export the CLIP model (research R1): in a separate scratch venv (never the project venv) with `open_clip_torch` and `onnx`, export `laion/CLIP-ViT-B-32-DataComp.XL-s13B-b90K` as an image encoder (input 1×3×224×224 float32, output 1×512, L2-normalised) and a text encoder (input 1×77 int64, output 1×512, L2-normalised); quantise both to int8 (dynamic, `onnxruntime.quantization`); check against the PyTorch model on 5 synthetic images and 5 texts (cosine ≥ 0.99); copy as `src/laica/models/clip_vitb32_image.onnx`, `clip_vitb32_text.onnx` plus `clip_bpe_vocab.json` (merges + vocabulary as JSON, research R5); write the script to tests/tools/export_clip.py (not run by the tests)
- [X] T004 Fetch the Florence-2-base ONNX files (research R2) from `onnx-community/Florence-2-base` (vision encoder, embed tokens, encoder, decoder with past key / values; the quantised variants for the CPU) and its `vocab.json` / special tokens; check that one synthetic scene produces a caption with ONNX Runtime in the scratch venv; copy as `src/laica/models/florence2_base_{vision,embed,encoder,decoder}.onnx` and `florence2_vocab.json`; record the precomputed `<CAPTION>` prompt token ids in the same JSON; write the fetch-and-check steps to tests/tools/fetch_florence2.py
- [X] T005 Record sizes and SHA-256 of all new model and vocabulary files in specs/010-image-descriptions/contracts/licenses.md and in the checksum table used by the model loaders (as for the face and subject models); make sure `pyproject.toml` package data includes `*.json` in `laica.models`
- [X] T006 [P] Add the licence material (contracts/licenses.md): `src/laica/licenses/OpenCLIP-MIT.txt`, `CLIP-MIT.txt`, `Florence2-MIT.txt`, README.txt rows with copyright lines and the OpenCLIP model-card note; tests/unit/test_licenses.py must still find a README row for every `.onnx`
- [X] T007 [P] Create tests/helpers/descriptions.py: builders for synthetic description vectors (unit vectors with controlled cosine to a query vector), captions, a fake text encoder (`dict[str, vector]`), and a helper that stores descriptions in the catalog before a folder is opened (as `tests/helpers/subject_infos.py` does for 007)

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: the pure modules, storage, model wrappers and the background step that every story
needs.

### Tests first

- [X] T008 [P] Write tests in tests/unit/test_clip_tokens.py: reference token ids for 12 texts (plain words, punctuation, digits, upper case, apostrophes "don't", accents "café", emoji, 100 words → cut at 77 with the end token), generated once with the reference tokeniser in the scratch venv and committed as numbers (research R5)
- [X] T009 [P] Write tests in tests/unit/test_caption_tokens.py: byte-level decoding of known id sequences (spaces `Ġ`, multi-byte UTF-8, special tokens dropped, stops at `</s>`)
- [X] T010 [P] Write tests in tests/unit/test_descriptions_store.py: schema v5 → v6 migration keeps all v5 data; `item_description` rows round-trip `vector` as 512 × float16 and `caption` (data-model.md `Description.vector`, `Description.caption`); a changed `signature` or `model` (data-model.md `Description.signature`, `Description.model`) means "not described"; rows survive a moved folder through fingerprint matching like `item_subjects`

### Implementation

- [X] T011 [P] Implement src/laica/core/clip_tokens.py: vocabulary loading from `clip_bpe_vocab.json`, clean-up, the `re` split pattern, byte-level BPE with a cache, `encode(text) -> list[int]` padded / cut to 77 (research R5)
- [X] T012 [P] Implement src/laica/core/caption_tokens.py: `decode(ids) -> str` from `florence2_vocab.json` (research R5)
- [X] T013 Implement schema v6 in src/laica/core/session_store.py: `item_description` per data-model.md `Description` (all fields), `_migrate_v5`, `save_descriptions(folder, rows)`, `load_descriptions(folder) -> dict[key, (signature, model, vector, caption)]`, deletion with the folder's other analysis rows
- [X] T014 Implement src/laica/core/descriptions.py: `Description` dataclass, `pack` / `unpack` (float16 blob ↔ float32 vector), `MODEL_ID`, `DescriptionIndex` (keys, n × 512 matrix, captions; `from_rows`, `add`, `vector_of`, `caption_of`) per data-model.md
- [X] T015 [P] Implement src/laica/imaging/clip_model.py: lazy ONNX Runtime sessions for the image and text encoders (checksums verified, `accelerator.session` for the GPU with the CPU fallback), `image_vector(rgb_224) -> ndarray`, `text_vector(text) -> ndarray`, preprocessing (resize short side 224, centre crop, CLIP mean / std)
- [X] T016 [P] Implement src/laica/imaging/caption_model.py: Florence-2 `<CAPTION>` with greedy decoding and past key / values, at most 24 new tokens, input 768 px (research R2), returns the decoded sentence stripped; checksums verified; GPU via `accelerator.session` with the CPU fallback
- [X] T017 [P] Write tests in tests/models/test_description_models.py (marked `models`, skipped without the files): vector shapes and norms; a text vector of "a red circle" is closer to a synthetic red disc than to a blue square; a caption of a synthetic scene is a non-empty English sentence; GPU and CPU vectors agree (cosine ≥ 0.98) when a GPU provider is present
- [X] T018 Add `description_batch_task(keys, previews)` to src/laica/imaging/decode_pool.py in the analysis lane (research R4): per photo the image vector and the caption from the preview already used for quality; a closed stack's cover only; errors → no description for that photo
- [X] T019 Implement src/laica/ui/descriptions.py `DescriptionsController`: load cached descriptions on open, queue missing ones after quality (lane order faces → subjects → quality → descriptions), put the selected photo first (`Priority.VIEWER`), save results through `_persist_queue`, keep the `DescriptionIndex`, report progress to the background-work box (`TaskTracker`), switch off for the session with one note when a model file is missing or damaged (research R9)
- [X] T020 Add the preferences `descriptions.enabled` and `descriptions.group_names` (data-model.md Preferences) to src/laica/core/models.py; wire the controller into src/laica/ui/main_window.py and src/laica/ui/window/analysis.py; UI test fixtures set `descriptions.enabled = false` unless a test stores results (tests/ui/conftest.py); regenerate src/laica/ui/window/base.py
- [X] T021 Write tests in tests/ui/test_descriptions_controller.py: with stored descriptions nothing is analysed again; a missing description is queued after quality; selecting a photo moves it first; switched off → nothing queued; a missing model file → one note and off

**Checkpoint**: descriptions are computed, cached and loaded; nothing is shown yet.

---

## Phase 3: User Story 1 - Find photos by describing them (Priority: P1) 🎯 MVP

**Goal**: free text in the find field shows the matching photos, best first, as a gallery filter.

**Independent Test**: store synthetic descriptions, search for a known word, check the matches
and their order, clear with Escape (spec US1, quickstart D3–D4).

### Tests first

- [X] T022 [P] [US1] Write tests in tests/unit/test_text_search.py (contracts/search-and-names.md "Text search"): the neutral-prompt subtraction, `T_MATCH` / `T_RAW`, short-query wrapping, the caption bonus, order by score then gallery order, at most 500 results, "photo" → no match, data-model.md `Search.matches` and `Search.pending`
- [X] T023 [P] [US1] Write tests in tests/ui/test_text_search.py: Enter on free text in the find field filters the gallery to the matches, best first, group bands hidden, chip text with count and "not described yet"; Escape clears and keeps the selection; it combines with a mark filter and a person filter; keep / reject / rate work while it is active (FR-012); new results re-run it (data-model.md Search state); switched off → "Describing photos is off (Settings)"

### Implementation

- [X] T024 [US1] Implement src/laica/core/text_search.py: `text_matches(index, text_vec, neutral_vec, query, captions)` and constants `T_MATCH`, `T_RAW`, `B_CAPTION`, `MAX_RESULTS` (contracts/search-and-names.md)
- [X] T025 [US1] Add a text-match filter to the gallery proxy in src/laica/ui/gallery_model.py: `set_text_matches(keys_in_order | None)`; filters and orders by match rank while set; counted in `filtered`; group bands hidden while active
- [X] T026 [US1] Extend src/laica/ui/person_find.py: placeholder "Person, object, or describe the photo (English)"; Enter on free text emits a text search; persons and objects behave as before
- [X] T027 [US1] Run searches in `DescriptionsController`: text vector on a worker thread (lazy text session, cached neutral vector), results through `GuiBridge`, `filter.clear` clears it, re-run debounced (500 ms) on new descriptions; status-bar chip per contracts/search-and-names.md
- [X] T028 [US1] Relabel `people.find` to "Find person, object or description…" in src/laica/ui/main_window.py; update tests/ui/test_shortcut_contract.py per contracts/keyboard-shortcuts.md

**Checkpoint**: US1 works on its own (MVP).

---

## Phase 4: User Story 2 - A short description of each photo (Priority: P2)

**Goal**: the sidebar shows the photo's sentence as a suggestion; words are clickable.

**Independent Test**: store captions, select photos, check the line, click a word, Alt+D (spec
US2, quickstart D2, D5).

- [X] T029 [P] [US2] Write tests in tests/ui/test_descriptions_sidebar.py: the caption appears in the "Suggested" style under Type; "Describing…" while missing, then the caption when the result arrives; a word click runs a search for that word; Alt+D searches for the whole caption; switched off → no line
- [X] T030 [US2] Add the description line to src/laica/ui/sidebar.py (dim italic, words as links, `word_clicked` signal; data-model.md `Description.caption`)
- [X] T031 [US2] Register `describe.search_caption` (Alt+D, contexts G and L, View menu) in src/laica/ui/main_window.py and wire word clicks and Alt+D to the text search; contract rows in tests/ui/test_shortcut_contract.py

**Checkpoint**: US1 and US2 work.

---

## Phase 5: User Story 3 - Group names that say what the group shows (Priority: P2)

**Goal**: groups without a user name show a content name once all their photos are described.

**Independent Test**: store captions for two groups of distinct content, check the names, rename
one, switch content names off (spec US3, quickstart D7).

- [X] T032 [P] [US3] Write tests in tests/unit/test_descriptions.py for `name_from` (contracts/search-and-names.md "Content names": 15 caption → name pairs, including empty results) and for `content_names(grouping, index)`: source photo closest to the group mean (data-model.md `Content name.source_key`), time appended for equal neighbours (`Content name.name`), no name until every photo is described
- [X] T033 [US3] Implement `name_from` and `content_names` in src/laica/core/descriptions.py
- [X] T034 [US3] Use content names in `display_name` in src/laica/core/grouping.py (only without a user name, only when `descriptions.group_names` is on; date/time otherwise); refresh the gallery, group gallery and Finish export folder names when descriptions arrive (FR-017)
- [X] T035 [P] [US3] Write tests in tests/ui/test_content_names.py: band titles and group-gallery headers show content names; a user rename stays; preference off → date/time names; the Finish overview's folder names follow the shown names

**Checkpoint**: US1–US3 work.

---

## Phase 6: User Story 4 - Find similar photos (Priority: P3)

**Goal**: Alt+S shows the photos most similar to the selected one.

**Independent Test**: store vectors with a known cluster, Alt+S, check order and the chip
(spec US4, quickstart D6).

- [X] T036 [P] [US4] Write tests: `similar_matches` in tests/unit/test_text_search.py (`T_SIMILAR`, the photo itself first); tests/ui/test_text_search.py: Alt+S shows the same view with the chip "Similar to …"; a photo without a description → "This photo is not described yet"; Escape clears
- [X] T037 [US4] Implement `similar_matches` in src/laica/core/text_search.py and the action `describe.similar` (Alt+S, contexts G and L, View menu) in src/laica/ui/main_window.py through `DescriptionsController`; contract rows in tests/ui/test_shortcut_contract.py

**Checkpoint**: all stories work.

---

## Phase 7: Polish & Cross-Cutting Concerns

- [X] T038 Settings ▸ AI and people: "Describe photos (search by text)" and "Name groups by their content" in src/laica/ui/settings_dialog.py, applied at once through `MainWindow.apply_setting`; tests in tests/ui/test_settings.py
- [X] T039 [P] Calibration tool tests/tools/description_report.py (testdata only): captions per photo, the top 10 for a list of search terms, the content names per group; run it on `testdata/mixed` and adjust `T_MATCH`, `T_RAW`, `T_SIMILAR` and the name rule with the user (SC-001, SC-003a, SC-004); record the values in specs/010-image-descriptions/checklists/validation.md
- [X] T040 Perf budget P15 in tests/perf/test_budgets.py: description per photo in one process (target ≈ 1 s, ≤ 1.8 s → 1,000 photos ≤ 30 min, SC-003), search and similar over 1,000 photos ≤ 1 s (SC-002), the selected photo first within 3 s; record results in specs/010-image-descriptions/checklists/validation.md; if the description is too slow apply research R2's fallback (512 px input or two jobs)
- [X] T041 [P] Docs: Quick Start section in src/laica/ui/help_content.py (search by text, description line, similar photos, content names), README.md (feature list, keys, models and sizes), CLAUDE.md (feature 010 architecture: modules, schema v6, lane order, test switches)
- [X] T042 Full checks: `ruff check .`, `mypy`, `pytest` three times in a row, `pytest -m models`, `pytest -m perf`; record in specs/010-image-descriptions/checklists/validation.md
- [X] T044 Offer to download missing description models at start-up (user request after T042): src/laica/imaging/model_download.py (sources, SHA-256 check before writing, user models folder), src/laica/ui/model_download.py (dialog, thread, progress), View menu action `describe.download`, Settings button, preference `descriptions.download_ask`, dependency truststore (MIT); tests/unit/test_model_download.py, tests/ui/test_model_download.py; quickstart D9
- [X] T045 Detailed description per photo and unique group names (user request after T044): `CaptionModel.describe` (short caption + `<DETAILED_CAPTION>` on one vision pass), schema v7 `item_description.detail`, model id `:2`, sidebar shows the detail, search bonus over caption + detail with whole-word matching, `content_names` unique in the folder (distinguishing word → start time → number); tests in tests/unit/test_descriptions.py, test_descriptions_store.py, test_text_search.py, tests/ui/test_text_search.py
- [X] T046 More cores while the user is idle (user request after T045): `DescriptionsController` sends one background job at a time; 1 photo while active, 80 % of the cores (`idle_workers`, one photo per core, `description_batch_task(..., workers)`) after 3 s without key, click or scroll (`ActionRegistry.on_input`); model sessions run concurrently (locks only for loading); tests in tests/ui/test_text_search.py
- [X] T047 Memory cap for T046 (user request): at most half of the available memory (`platform/memory.available_bytes`: macOS `kern.memorystatus_level` × `hw.memsize`, Linux `MemAvailable`, Windows `GlobalMemoryStatusEx`) at `PHOTO_BYTES` = 200 MB per photo, measured when each job is sent; unknown memory = no cap; tests in tests/ui/test_text_search.py, tests/unit/test_memory.py
- [ ] T043 Walk through quickstart.md D1–D8 with the user (on a copy of testdata only); record the outcome and tick the tasks

---

## Dependencies & Execution Order

- Phase 1 → Phase 2 → stories. T003 / T004 (models) block T015–T017; T013 / T014 block T018–T021.
- US1 (Phase 3) needs Phase 2 only. US2 needs US1's search for word clicks (T027). US3 needs Phase 2
  only (it can run in parallel with US1). US4 needs US1's view (T025, T027).
- Polish after the stories; T039 / T040 need the real models (T003, T004).

## Parallel Examples

- Phase 1: T006 and T007 together, after T002.
- Phase 2 tests: T008, T009, T010 together; then T011, T012 and T015, T016 together.
- US1: T022 and T023 together before T024–T028.
- US3 can run beside US1: T032 → T033 → T034, T035.

## Implementation Strategy

1. **MVP**: Phases 1–3 — descriptions computed in the background and text search (US1).
   Validate with quickstart D1, D3, D4.
2. Add US2 (sidebar line) and US3 (content names); validate D2, D5, D7.
3. Add US4 (similar photos); validate D6.
4. Polish: settings, calibration with the user, perf, docs, walkthrough D1–D8.
