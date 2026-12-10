# Research: Image Descriptions (feature 010)

Decisions for [plan.md](plan.md). The model and threshold values marked *calibrate* are confirmed
or adjusted on `testdata/` only (T-tasks "calibrate"), never on private folders.

## R1 — Image-and-text model (search, similar photos)

- **Decision**: **OpenCLIP ViT-B/32, DataComp-XL (`laion/CLIP-ViT-B-32-DataComp.XL-s13B-b90K`)**,
  exported to ONNX as two files (image encoder, text encoder), weights quantised to int8 for the
  CPU (fp16 for Core ML). 512-dimensional vectors, 224 px input.
- **Rationale**:
  - Licence **MIT** (repository); 72.7 % ImageNet zero-shot — clearly better than OpenAI's
    ViT-B/32 (63 %) at the same size and speed.
  - ViT-B/32 is the cheapest CLIP image tower (≈ 4.4 GFLOPs): ≈ 30–60 ms per photo on one CPU
    core, far below the captioning cost (R2).
  - The CLIP BPE tokeniser is small (vocabulary + merges ≈ 1.6 MB) and can be implemented in pure
    Python (R5): no new tokeniser library.
  - int8: image ≈ 90 MB, text ≈ 65 MB.
- **Open point for the user (not blocking)**: the model card, like OpenAI's CLIP card, calls any
  deployed use "out of scope" for research reasons while the licence is MIT. This is a usage
  recommendation, not a licence term; it is recorded in the licence overview and goes with the
  pending licence decision before packaging.
- **Alternatives considered**:
  - *OpenAI CLIP ViT-B/32* (MIT): weaker (63 %), same caveat in its card.
  - *SigLIP base-patch16-224* (Apache-2.0, no such caveat): better zero-shot, but ≈ 3× the image
    cost (patch 16) and a SentencePiece tokeniser (new native dependency). Kept as the fallback if
    the licence decision rules out the LAION/OpenAI weights.
  - *MobileCLIP* (Apple): fast, but the weights are under Apple's research-only terms — not
    distributable.
  - *Multilingual CLIP (XLM-R text tower)*: not needed (English only, clarification Q3), larger.

## R2 — Captioning model (descriptions, group names)

- **Decision**: **Florence-2-base** (Microsoft, 0.23 B parameters, **MIT**), ONNX export of the
  `onnx-community/Florence-2-base` layout: vision encoder, token embeddings, text encoder,
  decoder (with past key / values). Task prompt `<CAPTION>` (one short sentence); greedy decoding,
  at most 24 new tokens. int8 weights on the CPU (≈ 250 MB together), fp16 on Core ML.
- **Rationale**:
  - MIT licence, no usage caveat; strong short captions for its size.
  - The task prompt is fixed: its token ids are precomputed, so only **decoding** needs the
    tokeniser (byte-level BPE vocabulary → text, pure Python, R5).
  - Estimated cost on one CPU core: vision encoder (768 px) ≈ 0.4–0.8 s, ≈ 15–25 decoder steps at
    ≈ 15–30 ms → **≈ 1 s per photo**, 1,000 photos ≈ 15–20 min (SC-003: ≤ 30 min). *Measure*
    (T-task "perf budget P15"); if slower, the input drops to 512 px or the caption runs on two
    analysis jobs when the machine has ≥ 8 cores.
- **Alternatives considered**:
  - *BLIP-base captioning* (BSD-3-Clause, 0.25 B): similar size and quality, older; fallback if the
    Florence-2 export misbehaves on a platform.
  - *GIT-base* (MIT): smaller, noticeably weaker captions.
  - *SmolVLM-256M / Moondream* (Apache-2.0): chat models; many image tokens make decoding several
    times slower on the CPU.
  - *ViT-GPT2 captioners*: weak, often wrong main content (SC-003a).

## R3 — Runtime: ONNX Runtime on all platforms

- **Decision**: make **`onnxruntime`** (MIT, CPU wheels for Windows, macOS, Linux x86_64 / arm64)
  a dependency on every platform (today macOS only). Both new models run only through ONNX Runtime;
  the GPU providers of `imaging/accelerator.py` apply unchanged (Core ML / DirectML / CUDA, fallback
  to the CPU). The face and subject models keep OpenCV DNN.
- **Rationale**: an encoder–decoder with past key / values and dynamic shapes cannot run in OpenCV
  DNN; ONNX Runtime is already used and licensed (MIT, third-party notices present).
- **Alternatives considered**: PyTorch / transformers (hundreds of MB, not CPU-lean, slow start);
  OpenVINO (Intel-centric, extra licence review).

## R4 — Where the work runs

- **Decision**: one new analysis step per culling unit in the existing **analysis process**
  (`decode_pool.analysis_pool`, lane `"analysis"`), after quality: order faces → subjects →
  quality → **descriptions** (spec Assumptions). Task `description_batch_task(keys, previews)`
  returns, per photo, the image vector and the caption. The photo selected in the gallery or the
  large view whose description is missing is queued at the front of the lane (`Priority.VIEWER`),
  spec US2 scenario 3 / SC-003 (≤ 3 s).
- The text encoder for searches runs in the **GUI process** on a worker thread — one short text,
  ≈ 10 ms — with the session created lazily on the first search (no start-up cost).
- Input image: the gallery preview already decoded for quality (no extra decode); a closed stack
  uses its cover frame (Principle VI).
- **Rationale**: the analysis lane already yields to the large view and runs one job at a time
  (constitution IV); the descriptions are the slowest step and must come last so existing
  suggestions are not delayed.

## R5 — Tokenisers without a new library

- **Decision**: `core/clip_tokens.py`: CLIP's byte-level BPE (lower-case, basic clean-up, the CLIP
  split pattern written for Python's `re` — letters `[^\W\d_]+`, digits one at a time,
  punctuation runs), 77 tokens, start / end tokens. `core/caption_tokens.py`: Florence-2 / BART
  byte-level **decoding** only (id → token → bytes → UTF-8), special tokens dropped. Vocabulary
  files ship next to the models (`src/laica/models/*.json`, SHA-256 checked).
- **Rationale**: no `tokenizers` / `regex` / `ftfy` dependency; behaviour pinned by unit tests
  against reference token ids (generated once, committed as numbers, no model needed).

## R6 — Search score and "no good match"

- **Decision**: cosine similarity between the query's text vector and each photo's image vector,
  minus the photo's similarity to a **neutral prompt** ("a photo"). A photo matches when
  `score ≥ T_MATCH` (*calibrate*, start 0.03) and `raw similarity ≥ T_RAW` (start 0.20). The
  query is wrapped as "a photo of {query}" when it is short (≤ 3 words). Words of the query found
  in the photo's caption add `B_CAPTION` (start 0.02). Results: best first, at most 500.
- Generic queries ("photo", "image", "picture") give scores near zero against the neutral prompt
  and therefore "No photos match" (spec edge case).
- **Similar photos**: cosine between image vectors, matches ≥ `T_SIMILAR` (start 0.80), the photo
  itself first.
- **Rationale**: raw CLIP similarities vary per photo (busy photos score higher with everything);
  subtracting the neutral prompt removes that bias. Scoring 1,000 × 512 is one matrix product
  (< 5 ms); SC-002 is met with margin.

## R7 — Content names for groups

- **Decision**: per group, the caption of the photo whose image vector is closest to the group's
  mean vector is the source; `core/descriptions.name_from(caption)` turns it into a name of at most
  four content words: drop leading articles and "there is / are", cut at the first verb phrase
  marker ("is", "are", "with" after 3 words, ","), drop trailing prepositions, first letter
  capital ("A woman standing on a beach at sunset" → "Woman on a beach"; "Two dogs playing in the
  snow" → "Two dogs in the snow"). When two neighbouring groups get the same name, the time is
  appended as today ("Beach at sunset 18-40").
- A group's content name is shown only when all its photos have descriptions; the date/time name
  stays until then. User names are never replaced (FR-016). Export folder names follow the shown
  name (FR-017) through the existing `display_name`.
- Preference `descriptions.group_names` (default on).
- *Calibrate* on the reference set with the user (SC-004).

## R8 — Storage

- **Decision**: catalog schema v5 → **v6**: `item_description(folder_path, item_key, signature,
  model, vector BLOB (512 × float16), caption TEXT)`, primary key (folder_path, item_key). `model`
  names both model versions, so an update re-analyses. Group content names are derived, not stored.
- Vectors are loaded per folder into one NumPy matrix (1,000 photos ≈ 1 MB).
- **Rationale**: like `item_subjects` (007): per signature, reused when a folder moves (fingerprint
  matching unchanged).

## R9 — Switching off and missing models

- **Decision**: preference `descriptions.enabled` (default on). Off: no analysis, no sidebar line,
  date/time group names, the find field searches persons and objects only. Missing or damaged model
  files: switched off for the session with one note; everything else works. UI tests run with
  `descriptions.enabled = false` unless a test stores results (as for 006 / 007).

## R10 — Testing without the models

- Pure parts (tokenisers, scoring, name rule, store) are tested with synthetic vectors and texts.
- Model wrappers are marked `models` and skipped when the files are missing; they check output
  shapes and one known caption word on a synthetic scene.
- UI tests store synthetic vectors and captions before opening a folder.
- Perf budget **P15**: description per photo (one process), search over 1,000 photos, similar
  photos over 1,000 photos.
