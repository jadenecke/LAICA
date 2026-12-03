# Research: Suggested Rejects (feature 006)

Decisions for [plan.md](plan.md). Constants are in
[contracts/suggestion-rules.md](contracts/suggestion-rules.md); they are provisional until the
calibration on the user's photos (last task, as in feature 005).

## R1 — Where the analysis runs

- **Decision**: A new decode-pool task `quality_batch_task(items, folder)` (batches of 8, priority
  `ANALYSIS`), scheduled after the similarity descriptors (feature 003), independent of the face
  analysis. It decodes the best preview at `QUALITY_EDGE` = 1600 px (embedded JPEG / paired JPEG,
  Pillow draft mode, upright) and returns the compact measurements of R2. Results are cached in the
  culling catalog by item signature and `QUALITY_VERSION`.
- **Rationale**: Same proven path as descriptors and faces (CLAUDE.md: per-item Python work in
  `decode_pool`, never on threads; GUI only drains results). The 512 px gallery thumbnails are too
  small to tell "slightly soft" from "missed focus" on 24–40 MP photos; 1600 px keeps fine detail
  while decoding in ~30–60 ms per photo. 1,000 photos ≈ 1–2 min on 4 cores (SC-006: ≤ 5 min).
- **Alternatives**: Reuse the 512 px thumbnails (too small for focus); full RAW decode (seconds per
  photo, against Principle IV); compute inside the face task (couples the feature to face consent).

## R2 — What is measured (one pass, stored, reasons derived later)

- **Decision**: per photo, from the 1600 px greyscale image (and its 8-bit luminance):
  - exposure: mean, standard deviation, 1st / 99th percentile, fraction of near-black pixels
    (≤ 6/255) and near-white pixels (≥ 250/255);
  - sharpness map: the image divided into a 12 × 8 grid of tiles; per tile the noise-robust
    gradient energy (variance of the Laplacian on a lightly smoothed image, normalised by the
    tile's contrast so dark scenes are not judged blurry just for being dark); stored as 96
    floats (float16);
  - summary values derived from the map: `sharp_peak` (2nd-highest tile — one hot pixel or a
    single highlight cannot make a blurred photo "sharp"), `sharp_median`, `detail` (fraction of
    tiles with edges).
  Stored as one small blob (~250 bytes) per photo. Reasons, levels and switches are applied to the
  stored measurements on the GUI side in microseconds (FR-018: changes take effect at once,
  without analysing again).
- **Rationale**: Laplacian variance / gradient energy is the standard, fast, CPU-only focus measure
  ("variance of Laplacian", Pech-Pacheco 2000); the per-tile map separates "nothing is sharp"
  (blurred) from "the subject is soft but something else is sharp" (missed focus) and serves near-
  duplicate comparison without decoding again.
- **Alternatives**: A learned blur/quality model (e.g. NIMA, BRISQUE) — larger, slower, harder to
  explain (FR-003) and to license; FFT high-frequency ratio — similar quality, slower.

## R2b — Edge acuity instead of edge strength (version 2, user feedback 2026-12-03)

- **Decision**: replace the contrast-normalised Laplacian energy by an edge-acuity ratio (slope at
  a fine scale ÷ slope after more blurring, at clear edges only); ignore edges at bright lights on
  dark backgrounds and at blown highlights; set the edge threshold from the photo's grain and take
  the grain out of the fine slope. Details and limits: contracts/suggestion-rules.md "Version 2".
- **Rationale**: the user saw bokeh discs counted as sharp (strong edges, out of focus) and high-ISO
  photos measured as softer. Edge strength depends on contrast and brightness; the acuity ratio
  does not, and it rises only for steep (focused) transitions. On the user's 233 samples: focused
  photos 1.0–1.3, night shots with a sharp subject 1.08–1.24, out-of-focus frames 0.19–0.40; a
  camera focus bracket rises steadily as focus moves (0.22 → 0.62). Synthetic grain (σ up to 0.04)
  changes the score of a sharp photo by < 3 %. ~120 ms per photo (was ~60 ms), within P12.
- **Alternatives**: frequency-domain ratios (also fooled by bokeh edges, slower); a learned blur
  model (licence, explainability).

## R3 — Deciding a reason (cautious by design)

- **Decision**: pure rules in `core/rejects.py` over the measurements plus context (stack role,
  faces, level). Each reason has a *strength* in 0–1; a reason is suggested when its
  strength reaches the level's limit (`cautious` default, `normal`). Exact limits and their
  meaning are in the contract. Highlights:
  - **Black / White frame**: 99th percentile ≤ limit and ≥ 98 % near-black (or the mirror for
    white). A night sky with stars or a low-key portrait has a 99th percentile far above it.
  - **Blurred**: `sharp_peak` below the blur limit **and** no face is sharp. A panning shot with a
    sharp subject keeps a sharp tile → not suggested.
  - **Subject out of focus**: **every** usable face is soft — a face's sharpness is its *sharpest*
    tile (eyes in focus are enough) — at ≤ 25 % of `sharp_peak`, **and** `sharp_peak` is clearly
    sharp (something else is in focus). One sharp face anywhere (also a smaller one further back)
    keeps the photo out. Faces smaller than 4 % of the image width are not used (too few pixels).
  - **Badly exposed**: ≥ 70 % near-black or ≥ 50 % near-white (cautious), not a frame of a bracket
    / HDR stack (FR-005); a whole closed stack is judged by its best frame.
  - **Accidental shot**: luminance standard deviation and detail both very low **and** blurred;
    never for panorama frames.
  - **Eyes closed**: every found face (≥ 1, each wide enough) has both eyes closed (R6).
  - **Weaker near-duplicate**: R7.
  A photo with several reasons is listed once (spec clarification).
- **Rationale**: The user asked to err on the side of keeping photos; every rule requires a
  strong, explainable signal, and each reason states what was measured (FR-003) — e.g. "Nothing is
  sharp (sharpest area 12 % of a typical sharp photo)", "Face soft, background sharp".

## R4 — The subject: faces only (user clarification)

- **Decision**: the subject is the set of faces found by feature 005 (face recognition on, photo
  analysed; boxes from the people database), each ≥ 4 % of the image width. Each face is checked;
  the photo is suggested only if none of them is sharp. Without a usable face, "Subject out of
  focus" is not judged (FR-006).
- **Rationale**: The user often has a soft face in front and the intended, sharp face further back
  (largest face ≠ subject), and focuses and recomposes (focus locked in the centre, camera shifted):
  the recorded focus point then points at the wrong place and would make a well-focused photo look
  "out of focus". Faces are located where they really are in the frame.
- **Alternatives**: the largest face as subject (rejected: wrong for foreground faces); the camera's
  focus point, Fujifilm `FocusPixel` (rejected: wrong after focus-and-recompose); a saliency model
  (another model, weaker explanation).

## R5 — Storage

- **Decision**: culling catalog schema **v4** (migration adds tables, nothing removed):
  `item_quality` (measurements per item + signature + version), `suggestion_state` (per item:
  `DISMISSED` with the reasons it was dismissed for, or `CONFIRMED`, + signature), and a column
  `dup_check` on `photo_group` (per-group "weaker near-duplicate" switch). Level and per-reason
  switches are preferences (`rejects.level`, `rejects.off`). Eye states (R6) are face data and live
  in `people.sqlite3` (column `eyes_closed` on `face`, cleared with the face data).
- **Rationale**: Suggestions are culling state of a folder (Principle III: sidecar / catalog, never
  the photos); face-derived values stay with the face data so "clear all people data" removes them.

## R6 — Closed eyes

- **Decision**: a small open/closed eye classifier run on the two eye regions given by the YuNet
  landmarks (feature 005), inside `face_batch_task`, only when face recognition is on. Candidate:
  Open Model Zoo `open-closed-eye-0001` (0.011 M parameters, ONNX, ~95.8 % reported accuracy).
  **Its licence and the training data's licence MUST be verified before bundling** (feature 005
  licence rules, contracts/licenses.md of 005); if they are not clearly permissive, "Eyes closed"
  is left out of this feature (it is P3 and optional per spec) rather than shipping an unclear
  licence. The OpenCV build in use (5.x wheel) ships no Haar eye cascades, so no cascade fallback.
- **Rationale**: Landmarks give the eye centres only, not the lids; a tiny classifier is cheap
  (< 1 ms per eye) and runs through the OpenCV DNN already used.
- **Alternatives**: hand-made heuristics on the eye patch (unreliable on small faces); larger
  face-attribute models (licences mostly non-commercial / research-only, as InsightFace).

- **Result (T046, 2026-12-03)**: the model's `model.yml` names only a link to the
  openvino_training_extensions LICENSE as its licence, and it was trained on the MRL Eye Dataset,
  whose licence is not stated. Not clearly permissive → **"Eyes closed" is left out of this
  feature** (T047–T050 dropped). The rule stays in `core/rejects.py` (it never fires: no eye states
  are measured) so a licensed model can be added later without new rules.

## R7 — Weaker near-duplicates (opt-in per group)

- **Decision**: inside one group with `dup_check` on (or all groups when switched on in the
  settings): photos form a *duplicate set* when their similarity descriptor score (feature 003) is
  ≥ `DUP_SIM` (very close) and their capture times are ≤ `DUP_GAP` = 2 s apart (single linkage
  within the group). In each set the sharpest photo (the sharpest face if the frames have faces, else
  `sharp_peak`) is the reference; others are marked when their sharpness ≤ `DUP_RATIO` × the
  reference's. The reference and photos marked keep are never marked (FR-015d). Marks stay in the
  group with a tab naming the reference photo.
- **Rationale**: Reuses descriptors and sharpness maps; no new analysis.

## R8 — Showing the section and taking photos back

- **Decision**: the section is a *view*, not a group: `GalleryFilterProxy` orders items as before
  and moves open + confirmed suggestions after the last group, under a section header with reason
  sub-headings (normal gallery: bands like group bands; group gallery: a last pseudo-group that
  cannot be renamed, merged, exported or split). Group membership in `Grouping` is never changed
  (FR-010); taking a photo back simply removes it from the section, so it is shown again where its
  group is now (or as a single). Near-duplicate marks are a delegate badge in place.
- **Rationale**: The user's main requirement ("goes back into the group it belongs") holds by
  construction, including after merges / splits / renames, because membership never moves.

## R9 — Undo

- **Decision**: one new change type `SuggestionChange` (item keys, marks before / after, suggestion
  states before / after) in the shared `DecisionHistory`: "Reject all suggested" = mark REJECTED +
  state CONFIRMED; "Not a reject" = state DISMISSED (mark unchanged); keep / unmark on a suggested
  photo = mark + DISMISSED; a single undo restores both. The per-group switch is a preference-like
  catalog value (not undoable, like view settings).

## R10 — Finalize and export

- **Decision**: open suggestions are not rejected (FR-017). The finalize overview shows a line
  "N suggestions not decided yet — Review" that closes the overview and jumps to the section.
  Confirmed suggestions are ordinary rejects for finalize and export.

## R12 — Sharpness mask (change request)

- **Decision**: a decode-pool task `sharpness_mask_task(item, folder, edge)` computes, from the
  preview at `QUALITY_EDGE` (1600 px long edge; enough to tell eyes from ears at screen size,
  ~180 ms per photo — 2560 px would miss SC-007), the same contrast-normalised Laplacian energy as R2 but per pixel: smoothed over a small
  window (≈ 0.3 % of the edge), thresholded with the same `SHARP_REF`-relative limit that R3 calls
  "sharp", and returned as an 8-bit alpha mask (one byte per pixel, compressed). The loupe paints it
  as a tinted layer (accent colour, ~45 % opacity; alternative colour for bright photos) under the
  face frames, transformed with the same matrix as the image, so zoom / pan stay aligned. Masks are
  kept in a small in-memory cache (current ± 2 photos) and prefetched for the neighbours while the
  mask is on; nothing is stored on disk. The comparison view requests one mask per cell.
- **Rationale**: Focus peaking as photographers know it from cameras; computing on the preview
  keeps it fast (~40–80 ms per photo in a worker), one shared definition of "sharp" keeps the mask
  and the suggestions consistent (FR-019c). The coarse 12 × 8 map of R2 is too coarse for "eyes vs
  ears" (FR-019b).
- **Alternatives**: draw the 12 × 8 tiles (too coarse); compute on the GUI thread (violates
  Principle IV); store masks in the catalog (large, not needed: recomputed quickly).

## R11 — Calibration and test data

- **Decision**: unit tests use synthetic images (black, white, Gaussian-blurred, sharp texture with
  a blurred "face" area, noise) generated in tests; the opt-in calibration (`samples`) uses the
  user's `testdata/` with a small labelled list `testdata/rejects/expected.json` (photo → reasons
  or "keep"), and a report tool `tests/tools/reject_report.py` sweeps the limits (SC-001, SC-002).
  Nothing of the data is committed.
