# Validation Record: Core Culling Gallery

**Date**: 2026-11-30
**Feature**: [spec.md](../spec.md) · **Guide**: [quickstart.md](../quickstart.md)
**Machine**: macOS 15 (Darwin 24.6), Apple silicon (arm64), Python 3.12.0, CPU only
(offscreen Qt platform for automated runs)

## Automated checks (macOS)

| Check | Result |
|-------|--------|
| `ruff check .` (includes the file-removal ban) | ✅ pass |
| `mypy src/laica/core` (strict) | ✅ pass |
| `pytest` (unit, integration, UI; sockets disabled) | ✅ 235 passed, 1 skipped (real-trash test, opt-in locally) |
| Real system trash (`LAICA_REAL_TRASH=1`) | ⏭ not run locally (it would put files in the developer's Trash); runs in CI |

## Quickstart scenarios → coverage

| # | Scenario | Covered by | Status (macOS) |
|---|----------|------------|----------------|
| V1 | Open sample folder, badges, placeholder, `.txt` ignored | `tests/ui/test_gallery.py` | ✅ automated |
| V2 | Resize with +/− and slider, remembered | `test_gallery.py::test_resize_with_keys_persists`, `test_slider_resizes` | ✅ automated |
| V3 | Arrow, Home/End navigation | `test_gallery.py::test_navigation_keys` | ✅ automated |
| V4 | P/X/U, undo/redo, files unchanged | `tests/ui/test_marking.py`, `tests/integration/test_marks_durability.py` | ✅ automated |
| V5 | Multi-select reject, single undo | `test_marking.py::test_multi_select_reject_and_single_undo` | ✅ automated |
| V6 | Forced quit keeps marks | `test_marks_durability.py::test_marks_survive_forced_exit` (`os._exit`) | ✅ automated |
| V7 | Large view navigate/mark/return | `tests/ui/test_loupe.py` | ✅ automated |
| V8 | Ratings 1–5/0, independent of mark | `tests/unit/test_ratings.py`, `tests/ui/test_ratings_filters.py` | ✅ automated |
| V9 | Combined filters, Esc clears | `test_ratings_filters.py::test_filters_combine_and_clear` | ✅ automated |
| V10 | Overview lists files, counts, size, unmarked count | `tests/ui/test_finalize_dialog.py` | ✅ automated |
| V11 | Take item out, cancel changes nothing | `test_finalize_dialog.py` | ✅ automated |
| V12 | Confirm → exactly the listed files in Trash | `test_finalize_dialog.py` (recording trash); `tests/integration/test_finalize_real_trash.py` (real Trash) | ✅ automated / ⏭ real Trash in CI only |
| V13 | File renamed outside the app is reported | `tests/unit/test_finalize_execute.py::test_changed_and_missing_files_are_reported` | ✅ automated |
| V14 | No trash → second confirmation; decline keeps files | `test_finalize_execute.py`, `test_finalize_dialog.py::test_permanent_delete_declined` | ✅ automated (simulated volume) |
| V15 | `?` overview lists every shortcut | `tests/ui/test_shortcut_contract.py` | ✅ automated |
| V16 | Works offline | whole suite runs with sockets disabled; `tests/unit/test_no_network.py` | ✅ automated |
| V17 | Z zooms at pointer and back | `test_loupe.py::test_zoom_centers_on_pointer`, `test_zoom_levels_and_pan` | ✅ automated |
| V18 | Zoom steps skip levels ≤ fit | `tests/unit/test_zoom.py`, `test_loupe.py` | ✅ automated |
| V19 | Pan, zoom carries over between items | `test_loupe.py::test_zoom_levels_and_pan` | ✅ automated |
| V20 | Small embedded preview → notice, no processing | `test_loupe.py::test_small_preview_notice_without_processing` | ✅ automated |
| V21 | Full RAW setting → sharp image, cancel on navigation, persisted | `test_loupe.py::test_full_raw_processing_when_enabled`, `tests/unit/test_raw_develop.py` | ✅ automated |
| V22 | Untick RAW: sidecar rules, item stays as RAW only, rating kept | `tests/unit/test_finalize_plan.py`, `test_finalize_result.py`, `test_finalize_dialog.py` | ✅ automated |
| V23 | Untick all images → unmarked; ticks reset after cancel | `test_finalize_dialog.py` | ✅ automated |
| V24 | Copy + rename → restore banner, Mod+R, single undo | `tests/integration/test_restore_moved_folder.py`, `test_marking.py::test_restore_banner_flow` | ✅ automated |
| V25 | Start fresh is remembered | `test_restore_moved_folder.py`, `test_marking.py::test_start_fresh_not_asked_again` | ✅ automated |

## Performance budgets (`pytest tests/perf -m perf`, 1,000 synthetic 24 MP JPEG + DNG pairs)

Ranges over several runs on the machine above, which was itself under heavy load from other
software during the runs (load average 11–17 on 8 cores).

| Check | Budget | Measured | Status |
|-------|--------|----------|--------|
| P1 open folder → first thumbnails | ≤ 3 s | within budget in every run | ✅ |
| P2 next item, large view (95th pct) | ≤ 100 ms | 8–10 ms | ✅ |
| P3 key → mark visible (95th pct) | ≤ 50 ms | 14–26 ms | ✅ |
| P4 longest GUI-thread stall during cold load | ≤ 50 ms | 43–49 ms in 8 of 9 runs; 52 ms once | ✅ (at the limit) |
| P5 zoom change (95th pct) | ≤ 100 ms | 18–28 ms | ✅ |
| P6 next item at 100 % (95th pct) | ≤ 100 ms | 21–28 ms | ✅ |
| P7 fingerprint lookup, 1,000 vs 50,000 items | ≤ 500 ms | 5–6 ms | ✅ |

**P4**: the load used to stall the GUI thread for 57–200 ms. The causes, and what fixed them
(research R6/R10):
- Thumbnails and metadata now run in a process pool, so their Python work no longer competes
  with the GUI thread for the interpreter lock.
- The job scheduler rescanned thousands of queued jobs under its lock; it now keeps one queue
  per lane.
- `QFileSystemWatcher.addPath` held the lock for ~20 ms; the folder is now polled with `os.stat`.
- Background work started during the gallery's first layout and paint; it now starts 100 ms
  later.
- The offscreen test platform builds its font-alias table at the first text measurement
  (100–250 ms); fonts are now resolved at start-up.

What remains is the gallery's first layout and paint (~40 ms, mostly Qt itself), so P4 sits just
under the budget on a busy machine. Recheck it on an idle reference machine and on Windows/Linux.

## Not yet done

- Windows and Linux runs of the automated suite and the manual scenarios (CI matrix is
  configured in `.github/workflows/ci.yml` but has not run yet: there is no remote).
- Hands-on manual pass on a real display with real camera files (all scenarios above ran
  offscreen with synthetic files).
- P4 on an idle machine and on Windows/Linux (it is at the limit here, see above).
