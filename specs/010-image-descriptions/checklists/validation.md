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
