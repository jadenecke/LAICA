# Validation: feature 017

Run 2026-12-19, offscreen (`QT_QPA_PLATFORM=offscreen`), temporary LAICA folders.

| Check | Result |
|-------|--------|
| ruff | clean |
| mypy (strict) | clean, 115 files |
| pytest (all) | 1,512 passed, 2 skipped |
| Perf: decision latency, 1,000 photos (989 suggested) | median 20 ms, max 59 ms (budget 100 ms) |
| Perf: decision latency, 8,000 photos (7,989 suggested) | median 132 ms, max 413 ms (budget 400 ms median) |
| Decision writes off the GUI thread | yes (perf test) |

## Quickstart scenarios

| # | Scenario | How checked | Result |
|---|----------|-------------|--------|
| Q1 | Rotate | `tests/ui/test_rotate_crop.py` (keys, one undo step, persistence, files unchanged) | ✅ |
| Q2 | Crop | `tests/ui/test_rotate_crop.py` (keys, mouse, reset, cancel, undo, minimum size, turn while cropping) | ✅ |
| Q3 | Overlays follow edits | face frame on a turned and cropped photo (`test_large_view_shows_the_edited_shape_and_maps_faces`) | ✅ |
| Q4 | Export extras | `tests/ui/test_export_crop.py` (originals byte-identical, cropped JPEG = crop size ±1 px, RAW-only: sidecar only, two sidecars); `tests/unit/test_export_extras.py` | ✅ |
| Q5 | Sidecar in Lightroom / darktable | manual — **open for the user** (Affinity: rating and title only, tested by the user before planning) | ⏳ |
| Q6 | Flat export | `tests/ui/test_export_crop.py`, `tests/unit/test_export_extras.py` | ✅ |
| Q7 | Comparison grid | `tests/ui/test_compare_grid.py`, `tests/unit/test_compare_grid.py` | ✅ |
| Q8 | Duplicates first | `tests/ui/test_duplicates_first.py` (job order, copy not analysed, taken back → analysed, detection off) | ✅ |
| Q9 | Decisions on a real 8,000-photo folder on a USB drive | manual — **open for the user** | ⏳ |
| Q10 | Anonymous mode | `tests/unit/test_session_store_edits.py` (edits kept and re-keyed in a dataset); trace test `tests/ui/test_anonymous_mode.py` passes | ✅ |

## Not run

- `packaging/build_macos.sh` (the app build): the new code uses Pillow and NumPy, which the app
  already bundles; no new data file or native dependency.
