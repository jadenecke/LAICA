# Research: Face Recognition and Person Search

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

Decisions F1–F12. LAICA will be published as an **open-source, non-commercial project**; every
component must therefore be redistributable by anyone, for any use, and every licence must be
listed ([contracts/licenses.md](contracts/licenses.md)). Licence facts were read on 2026-12-03
from the components' own pages (URLs below).

## F1 — Face models: YuNet (detection) + SFace (recognition) from the OpenCV model zoo

- **Decision**: Detect faces with **YuNet** (`face_detection_yunet_2023mar.onnx`, 5 landmarks per
  face) and describe them with **SFace** (`face_recognition_sface_2021dec.onnx`, a MobileFaceNet
  trained with the SFace loss; 128 numbers per face after 5-point alignment to 112×112). Both
  files are shipped inside LAICA (package data), never downloaded at run time (Principle I).
- **Licences** (verified):
  - YuNet: **MIT** — "All files in this directory are licensed under MIT License", © 2020 Shiqi Yu
    (github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet, its LICENSE file).
  - SFace: **Apache-2.0** — "All files in this directory are licensed under Apache 2.0 License"
    (github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface, its LICENSE file).
    Apache-2.0 §4 requires shipping the licence text and keeping notices: done by the licences
    folder and the About dialog (contracts/licenses.md).
- **Rationale**: both permissive (no non-commercial or research-only clause), small, CPU-fast,
  accurate enough (SFace LFW 99.40 %, YuNet WIDER Face AP 0.88 / 0.87 / 0.75 easy / medium /
  hard per the zoo READMEs), and supported directly by OpenCV (F2).
- **Alternatives rejected**:
  - **InsightFace** (SCRFD, ArcFace, buffalo_l): "ALL models are available for **non-commercial
    research purposes only**" (github.com/deepinsight/insightface/tree/master/model_zoo). Even
    for a non-commercial project this cannot be redistributed under an open-source licence that
    lets anyone use LAICA for any purpose; also 160–400 MB.
  - dlib / face_recognition: needs a C++ build on Windows; larger models; training-data terms
    unclear.
  - Cloud APIs: violate Principle I.
- **Open point (transparency, not a blocker)**: the training data of the zoo models is not stated
  on their pages; the model licences grant use and redistribution. Recorded in licenses.md.
- **Variant**: the fp32 SFace file is preferred for accuracy; the int8 variant is the fallback if
  the repository size matters (checked in implementation, sizes and SHA-256 recorded).

## F2 — Runtime: OpenCV (`opencv-python-headless`), not ONNX Runtime

- **Decision**: Run both models with OpenCV's built-in `FaceDetectorYN` and `FaceRecognizerSF`
  (alignment `alignCrop`, `feature`) from **`opencv-python-headless`** (new dependency).
- **Licences** (verified on pypi.org/project/opencv-python-headless, version 5.1.0.95,
  2026-11-17): OpenCV **Apache-2.0**; "All wheels ship with FFmpeg licensed under the
  **LGPLv2.1**" (dynamically linked, unused by LAICA but present); the headless wheels contain no
  Qt. The full list is in the wheel's LICENSE-3RD-PARTY.txt (to be copied into the licences
  folder at implementation).
- **Rationale**: wheels for Windows, macOS (arm64 **and x86_64**) and Linux (Principle VIII); the
  two models need only a few lines; GPU acceleration through OpenCL (`DNN_TARGET_OPENCL`,
  Principle V) with the CPU as default. **Implementation note (2026-12-03)**: OpenCV 5.1's new DNN
  graph engine does not support targets yet ("Targets are not supported by the new graph engine
  for now"), so faces run on the CPU for now (well within the budget); the wrapper requests
  OpenCL only where OpenCV reports support.
- **Alternative**: **ONNX Runtime** (MIT, verified on pypi.org/project/onnxruntime, 1.32.0): no
  macOS x86_64 wheel in the current release, and own pre-/post-processing would be needed.
  Rejected for portability; can be revisited.

## F3 — Where faces are found

- **Decision**: In the decode pool (`face_batch_task`, `Priority.ANALYSIS`, after the feature 003
  descriptors), on a 1,280 px preview of each item's preview source (embedded RAW preview or
  JPEG, upright). Faces smaller than 24 px in that preview, or with a detection score below 0.85,
  are dropped; at most 40 faces per photo (largest first). For each face: box (fractions of the
  photo), 5 landmarks, score, 128-number description, and a 96 px face crop (JPEG) for the
  sidebar. A JPG+RAW pair is analysed once; stack frames each.
- **Rationale**: the same pattern as descriptors (perf P4); 1,280 px finds faces down to ~1.5 %
  of the image width. Budget: ~40–80 ms per photo on the CPU (preview decode + detection +
  descriptions) → ~1,000 photos in 1–2 minutes, well within SC-004.

## F4 — Clusters within a folder

- **Decision**: Faces not linked to a person are grouped by **connected components** on cosine
  similarity ≥ `CLUSTER_SIM` (0.45) between descriptions, then split where a component's members
  are on average less similar than `CLUSTER_MEAN` (0.40) (prevents chaining). Clusters of one
  face are listed as "Other faces". Deterministic (ordered by first appearance).
- **Rationale**: no number of people needs to be known; fast (1,000 faces: < 1 s with NumPy);
  thresholds start from OpenCV's documented SFace cosine threshold (0.363) and are calibrated on
  the user's samples (as features 003 / 004).

## F5 — Recognising known persons (suggestions)

- **Decision**: A face is suggested as person P when its best cosine similarity to P's example
  faces is ≥ `MATCH_SIM` (0.50) **and** at least `MATCH_MARGIN` (0.08) above the best other
  person; otherwise it stays unnamed (FR-009, US3 scenario 3). Rejected (face, person) pairs are
  never suggested again. Suggestions count for the person filter, marked (clarification Q1).
- **Rationale**: a stricter threshold than clustering keeps wrong names rare (SC-002: ≤ 2 %);
  the margin avoids guessing between look-alikes.

## F6 — Example faces (person library, clarification)

- **Decision**: Each person keeps up to `EXAMPLES_MAX` (20) example faces: chosen from the
  user-named and confirmed faces by farthest-point selection (most varied), stored **only as the
  128-number description** plus the photo's capture year (for variety) — **no image** of the face
  (clarification: "comparison data, not pictures" — the method allows it). New confirmations
  replace the least useful example. The library's sample face is cut on the fly from a photo
  still available, else a placeholder (FR-014).

## F7 — Storage: a separate people database

- **Decision**: All face data lives in **one separate SQLite file**, `people.sqlite3`, in LAICA's
  per-user data directory (next to the catalog, never in photo folders): persons, example faces,
  the faces found per folder (with crops), rejections, ignored faces, the consent answer. Folders
  and items are referenced by the catalog's folder key and item key.
  - **Clear all people data**: close the connection, delete `people.sqlite3` and its `-wal` /
    `-shm` files, create an empty one → nothing is left (FR-016, SC-005).
  - **Delete a person / clear a folder**: delete the rows with `PRAGMA secure_delete = ON` (freed
    pages are overwritten) and checkpoint the WAL with `TRUNCATE` → no remnants (FR-015, FR-019).
- **Rationale**: deletion of biometric data is simple to do and to verify; the culling catalog is
  untouched; a person's data never mixes with culling data. Undo for deletion is deliberately not
  offered (clarification).

## F8 — Consent and the setting

- **Decision**: Preference `faces.enabled` (default on, clarification) and `faces.consent`
  (unknown / given / declined) stored in the people database. Before the first face analysis an
  explanation dialog (what is stored, where, how to delete) asks once; declining sets
  `faces.enabled` off. Switching on later shows the explanation again.

## F9 — Person filter

- **Decision**: `GalleryFilterProxy` gains a person filter: a set of person ids (and unnamed
  cluster ids) with mode **all** (together) or **any** (either). An item matches when its faces
  (named, confirmed or suggested; never ignored / rejected) contain the persons; a closed stack
  or a group matches when any frame matches (FR-007). Rows matching only through suggestions get
  a small "?" on the person badge.

## F10 — Undo

- **Decision**: Naming, merging, moving, ignoring, confirming and rejecting are `PeopleChange`s
  in the shared undo history (feature 003 pattern); deleting a person / clearing data are not
  undoable (clarification) and drop history entries that touch the removed data.

## F11 — Moved folders, finalize, export

- **Decision**: Faces are keyed by folder key + item key + file signature (like descriptors). A
  moved folder that is restored (feature 001) gets its faces re-keyed; removed or exported items
  drop their faces; example faces of persons are unaffected (clarification).

## F12 — Licence overview (user request)

- **Decision**: A licences document lists every runtime component, bundled model and development
  tool with its licence and source ([contracts/licenses.md](contracts/licenses.md)); the About
  dialog (feature 002) lists the runtime components including OpenCV, FFmpeg, YuNet and SFace; the
  licence texts ship in `src/laica/licenses/`. The project's own licence in `pyproject.toml` is
  still `LicenseRef-Proprietary` and must be chosen by the owner before publishing (plan, open
  item).
