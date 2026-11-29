# Quickstart & Validation: Core Culling Gallery

This guide shows how to run the feature and check, end to end, that it meets the
[spec](spec.md). Interfaces are defined in [contracts/](contracts/), and entities and states in
[data-model.md](data-model.md).

## Prerequisites

- Python 3.12 with the project virtualenv at `.venv/`.
- Windows 10+, macOS 13+, or a Linux desktop (X11 or Wayland) that has a freedesktop trash.
- Git LFS, for the RAW sample fixtures.

## Setup

```bash
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
git lfs pull                         # tests/fixtures/raw/*
```

## Run

```bash
python -m laica                      # empty window, then Mod+O to open a folder
python -m laica /path/to/shoot       # opens a folder directly
```

## Automated checks

```bash
ruff check .                         # includes the banned-api rule: only core/finalize.py may remove files
mypy src/laica/core
pytest                               # unit + integration + UI; pytest-socket blocks network access
pytest tests/perf -m perf            # performance budgets; run on a CPU-only machine
```

Every check must pass on Windows, macOS and Linux (CI matrix).

## Manual validation scenarios

Create a test folder with:

```bash
python -m tests.tools.make_sample_folder /tmp/laica-sample --pairs 20 --raw-only 3 --jpeg-only 3 --sidecars 5
```

The tool copies or generates JPEG+RAW pairs (with a DNG standing in for the RAW), files that are
RAW only or JPEG only, `.xmp` sidecars (shared and tied to one file), one corrupt file and one
`.txt` file. The JPEGs carry distinct EXIF capture times, sub-seconds and a serial number, so
fingerprints can be checked. Use the RAW fixtures in `tests/fixtures/raw/` (including
`small-preview`) for V20 and V21.

| # | Story | Steps | Expected |
|---|-------|-------|----------|
| V1 | US1 | Open the sample folder | 26 items. Pairs, RAW-only and JPEG-only items are badged correctly. The corrupt item shows a placeholder. The `.txt` file is not shown |
| V2 | US1 | Press +/− several times, then drag the size control | Thumbnails resize immediately and the selection stays visible. The size is remembered after a restart |
| V3 | US1 | Use the arrow keys, Home/End and PgUp/PgDn | The selection moves and the view scrolls with it |
| V4 | US2 | Using only the keyboard: P, X, U on several items; Mod+Z, then Mod+Shift+Z | Marks are applied and the selection auto-advances after P/X. Undo and redo restore the exact states. The folder is byte-for-byte unchanged (compare file hashes before and after) |
| V5 | US2 | Select three items with Shift+→, press X | All three are rejected; one undo restores all three |
| V6 | US2 | Force-quit the app (kill the process) right after marking, then reopen the folder | All marks and ratings are present |
| V7 | US3 | Enter, then →/← a few times, P/X/3, then Esc | The large view shows each item with no visible wait. Marks and ratings apply. Back in the gallery, the last viewed item is selected |
| V8 | US4 | Press 1–5 and 0 in both views; mark a rated item P | Stars show correctly; the mark does not change the rating |
| V9 | US4 | Mod+2 (rejected), Shift+3 (at least 3 stars), then Esc | The filters combine correctly; Esc shows everything again |
| V10 | US5 | Reject 4 items (one with a sidecar), press Mod+Enter | The overview lists 4 items with every JPEG, RAW and XMP file, the correct file count and total size, and the number of unmarked items |
| V11 | US5 | In the overview, press U on one item, then Esc | Totals drop to 3 items. After cancelling, nothing on disk has changed and the item is unmarked |
| V12 | US5 | Mod+Enter, then Mod+Enter to confirm | Exactly the listed files are in the system trash and can be restored from it. Kept and unmarked files are untouched. The result dialog reports the counts |
| V13 | US5 | Rename one rejected file outside the app, then finalize | That file is reported as missing or changed; the others are trashed |
| V14 | US5 | Finalize on a volume without a trash (e.g. a FAT USB stick on Linux) | A second, explicit permanent-delete confirmation appears. Declining it leaves the files on disk and reports them |
| V15 | — | Press ? | The shortcut overview lists every shortcut in [keyboard-shortcuts.md](contracts/keyboard-shortcuts.md) |
| V16 | — | Disconnect the network and repeat V1–V12 and V17–V25 | Everything works the same |
| V17 | US3 | In the large view, hover over a detail and press Z; press Z again | Shows 100% centred on the pointer, then back to fit |
| V18 | US3 | Press + repeatedly from fit, then − back; repeat with a small window and a large one | Steps fit → 50% → 75% → 100%; 50% and 75% are skipped when they are not larger than fit |
| V19 | US3 | Zoom to 100%, pan with Shift+arrow keys and drag, then press → several times | Each next item opens at 100% at the same relative spot; no visible wait with prefetch warm |
| V20 | US3 | Open a RAW-only item whose embedded preview is small (fixture `small-preview`) and zoom to 100% with the full-RAW setting off | A "preview resolution" notice is shown; nothing is processed in the background |
| V21 | US3 | Mod+, → turn on "Process full RAW for zoom", repeat V20, then press → before it finishes | A progress indicator appears, the sharp image replaces the preview without moving the view, and moving on cancels the job. The setting is still on after a restart |
| V22 | US5 | Reject a JPEG+RAW item with `IMG.CR3.xmp` and `IMG.xmp`; in the overview untick its RAW (Space) | The RAW and `IMG.CR3.xmp` move to "kept", `IMG.xmp` stays because not all image files are removed, and the totals drop. After confirming, the item stays in the gallery as RAW only and unmarked, with its rating kept |
| V23 | US5 | In the overview, untick both files of an item; then cancel and reopen finalize | The item leaves the removal set and becomes unmarked (undoable). After reopening, all files of the remaining rejected items are ticked again |
| V24 | US2 | Cull and rate the sample folder, quit, copy it to a new location, rename two files, open the copy | The banner offers to restore from the original path with its date and match count. Mod+R restores marks and ratings, including on the renamed files; Mod+Z undoes it in one step |
| V25 | US2 | Open another copy and choose "Start fresh" (Mod+Shift+R), then reopen it | No marks are restored, and the banner does not appear again for that folder |

## Performance validation (SC-001 – SC-003)

`pytest tests/perf -m perf` creates 1,000 synthetic 24 MP JPEG+DNG pairs and asserts:

| Check | Budget |
|-------|--------|
| P1: Open folder → first thumbnails painted (cold cache) | ≤ 3 s |
| P2: Next item in large view, with prefetch warm | ≤ 100 ms, 95th percentile |
| P3: Key press → mark visible in the model and on screen | ≤ 50 ms, 95th percentile |
| P4: GUI thread never blocked for more than 50 ms during load, thumbnail generation, fingerprint matching and full RAW processing | Measured with a watchdog timer |
| P5: Zoom level change on a loaded item (SC-002a) | ≤ 100 ms, 95th percentile |
| P6: Next item in large view while zoomed to 100%, with prefetch warm | ≤ 100 ms, 95th percentile |
| P7: Fingerprint lookup of 1,000 items against a store of 50,000 items | ≤ 500 ms, off the GUI thread |

Run on a reference mid-range laptop with no dedicated GPU; record the hardware in the test output.
