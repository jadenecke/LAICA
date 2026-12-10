# Validation: Image Descriptions (feature 010)

## Baseline (T001)

- Branch `010-image-descriptions` from main `fe84962`: `ruff` clean, `mypy` no issues in 92 files,
  `pytest` 1191 passed, 2 skipped, 15 deselected.

## Models (T002–T005)

- `onnxruntime` 1.32 on all platforms (T002).
- CLIP (T003): dynamic int8 lost too much (text cosine 0.91–0.96 against PyTorch); 8-bit weights
  in blocks of 32 (weight-only) plus an fp16 token table give ≥ 0.9999. Image 106 MB, text 94 MB;
  ≈ 0.25 s (image) / 0.1 s (text) on one CPU core.
- Florence-2-base (T004): community int8 files. One CPU core per caption: 768 px 2.7 s, 512 px
  1.3 s (fp32 5.8 s, q4 6.0 s). Captions at 512 px as good as at 768 px on testdata/mixed →
  512 px. Vector + caption together ≈ 1.5 s per photo → 1,000 photos ≈ 25 min (SC-003 ≤ 30 min).
- The large ONNX files are not in git (GitHub refuses files > 100 MB); see contracts/licenses.md.

## Calibration (T039, testdata/mixed, 223 photos)

- `testdata/mixed` is almost all close-ups of rugs, sofas and chairs (sharpness test shots), so it
  tests only part of the search. Content that is there ranks first ("carpet" 139 matches, "sofa" 42,
  "chair" 56, "rocking chair" 10, "close up" 95); absent content stays below `T_MATCH` 0.03 ("dog",
  "car", "tree", "food", "building": top scores ≤ 0.026), except "table" (two rug photos at 0.036).
  `T_MATCH` 0.03 and `T_RAW` 0.20 stay.
- Captions: plausible on clear frames ("A close up of a chair in a dark room"); on out-of-focus
  frames the caption model invents content ("A group of people standing in a church" for a blurred
  foreground) — CLIP correctly does not match "church" or "people" there.
- Similar photos: nearest-photo similarity p10 0.971, p50 0.992 in this homogeneous set → `T_SIMILAR`
  0.80 → **0.90**, at most 100 results.
- Names: "A close up of a rug on a wooden floor." → "Rug on a wooden floor".
- **Open**: SC-001 / SC-003a / SC-004 need varied samples (people, animals, outdoors) judged by
  the user; `testdata/faces` is empty.

## Performance (T040)

- 010-P15: description per photo 1,520 ms (one process) → 1,000 photos ≈ 25 min (≤ 30 min);
  text search over 1,000 photos 301 ms including the text model's first load; similar photos < 1 ms.
- One photo per job, so the selected photo waits for at most one running job (≈ 1.5 s + 1.5 s).
- All 16 perf budgets pass with descriptions off in the browsing budgets (as for 006 / 007).

## Full checks (T042)

- `ruff` clean, `mypy` no issues in 100 files, `pytest` three runs: 1270 passed, 2 skipped each
  (model tests included: the files are installed here).
- End-to-end on a copy of 4 testdata photos: described by the real analysis process, saved
  (4 rows), "chair" finds the chair and the couch.

## Walkthrough D1–D8 (T043)

Open: waiting for the user (on a copy of `testdata/mixed` only).
