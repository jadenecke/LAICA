# Validation Record: Help Menu, Gesture Zoom and Quality-of-Life Improvements

**Feature**: [spec.md](../spec.md) · **Guide**: [quickstart.md](../quickstart.md)
**Machine**: macOS 15 (Darwin 24.6), Apple silicon (arm64), Python 3.12.0, PySide6 6.12.0
(offscreen Qt platform for automated runs)

## Baseline (before this feature, branch `002-help-zoom-qol` at the spec commits)

| Check | Result |
|-------|--------|
| `ruff check .` | ✅ pass |
| `mypy src/laica/core` | ✅ pass |
| `pytest` | ✅ 235 passed, 1 skipped (real-trash test, opt-in locally) |

## After implementation (2026-11-30)

| Check | Result |
|-------|--------|
| `ruff check .` | ✅ pass |
| `mypy src/laica/core` (strict) | ✅ pass |
| `pytest` | ✅ 344 passed, 1 skipped; 8 consecutive full runs without a crash (before: about 1 crash in 8 runs, see below) |

### Quickstart scenarios → coverage

| # | Scenario | Covered by | Status (macOS, offscreen) |
|---|----------|------------|---------------------------|
| H1 | Help menu entries with keys | `tests/ui/test_help.py::test_help_menu_entries` | ✅ automated |
| H2 | Search "rej" | `test_shortcut_reference.py::test_search_by_name` | ✅ automated |
| H3 | Search "z" / "mod+z"; typing marks nothing | `test_single_character_matches_keys_only`, `test_escape_closes_and_typing_marks_nothing` | ✅ automated |
| H4 | Reference stays open while culling | `test_stays_open_while_culling` | ✅ automated |
| H5 | Current view first | `test_active_context_first` | ✅ automated |
| H6 | "?" sheet names Mod+/ | `test_help.py::test_sheet_footer_names_reference` | ✅ automated |
| H7 | Empty window names keys | `test_help.py::test_empty_page_hint` | ✅ automated |
| H8 | Quick Start keys, About offline | `test_quick_start_keys_resolve`, `test_quick_start_dialog`, `test_about_offline` | ✅ automated |
| Z1–Z2 | Pinch / wheel zoom at pointer, limits | `tests/ui/test_gesture_zoom.py` (synthesised events), `tests/unit/test_zoom.py` | ✅ automated · ✅ real trackpad (user, 2026-11-30) · ⏳ wheel mouse |
| Z3–Z4 | Swipe: nothing at fit, pans when zoomed | `test_trackpad_swipe_pans_only_when_zoomed` | ✅ automated · ✅ real trackpad (user, 2026-11-30) |
| Z5–Z6 | Keys step from gesture scale; carry-over | `test_keys_step_from_gesture_scale`, `test_gesture_zoom_carries_to_next_item` | ✅ automated |
| Z7 | Gallery pinch / Mod+wheel | `tests/ui/test_gallery.py::test_mod_wheel_and_pinch_resize` and neighbours | ✅ automated · ✅ real trackpad (user, 2026-11-30) |
| Z8 | Windows precision-touchpad pinch | — | ⏳ Windows |
| Q1 | N / Shift+N, filter, none left | `tests/ui/test_qol_actions.py::test_next_unmarked*`, `test_none_left_shows_message`, `tests/unit/test_navigation.py` | ✅ automated |
| Q2 | Info panel values, follows, remembered | `tests/ui/test_info_panel.py`, `tests/unit/test_exposure.py` | ✅ automated |
| Q3–Q5 | Recent folders, missing folder, reopen at start | `test_qol_actions.py::test_recent*`, `test_reopen_last_folder*`, `tests/unit/test_recent.py` | ✅ automated |
| Q6 | Full screen and back | `test_fullscreen_toggle_restores_state` | ✅ automated (offscreen window states) · ⏳ real display |
| Q7 | Tab hides chrome, toast, remembered | `test_hide_chrome_with_tab`, `test_tab_in_dialog_keeps_focus_behaviour` | ✅ automated |
| Q8 | Show in Finder / copy path | `tests/unit/test_reveal.py` (launchers patched), `test_reveal_uses_jpeg_of_pair`, `test_copy_path` | ✅ automated · ⏳ real Finder/Explorer/Linux file managers |
| G1–G2 | Windows / Linux; Magic Mouse | — | ⏳ open |

The large view with the info panel and the shortcut reference were also rendered offscreen and
checked visually.

### Performance (`pytest tests/perf -m perf`)

The machine was again under heavy load from other software (load average 9–14 on 8 cores).

| Check | Budget | Measured | Status |
|-------|--------|----------|--------|
| P1 open folder → first thumbnails | ≤ 3 s | 0.75 s | ✅ |
| P2 next item, large view (95th pct) | ≤ 100 ms | 17–55 ms | ✅ |
| P3 key → mark visible (95th pct) | ≤ 50 ms | 28 ms | ✅ |
| P4 longest GUI stall during cold load | ≤ 50 ms | 50–83 ms | ❌ under today's load, also on `main` (see below) |
| P5 zoom change (95th pct) | ≤ 100 ms | 24–48 ms | ✅ |
| P6 next item at 100 % (95th pct) | ≤ 100 ms | 34–94 ms | ✅ |
| P7 fingerprint lookup | ≤ 500 ms | 7 ms | ✅ |
| 002 SC-003 wheel zoom update (95th pct), anchor drift | ≤ 100 ms, ≤ 2 px | 25 ms, 0.0 px | ✅ |

Notes:
- **P4**: run alternately with the `main` branch (eight rounds each), the medians were the
  same within noise (main ≈ 64 ms, this branch ≈ 62 ms). Feature 002 does not make loading
  slower; the budget was missed by the machine's load on this day (it measured 43–49 ms on
  `main` during feature 001's validation). Recheck on an idle machine.
- **P2/P5/P6 are higher than in feature 001's record** (P2 8–10 ms then). Most of the difference
  is the test harness: keys are now delivered through the native window, as the system delivers
  them (needed since the registry filters there), and that delivery also runs the pending
  repaint inside the measured interval (4–25 ms per key in the offscreen platform). Inside the
  app, key handling takes about 0.3 ms. All are within budget.
- Garbage collection now runs on the GUI thread (crash fix below); full collections take
  10–17 ms there. Startup objects are frozen (`gc.freeze`) to keep this short. Measured with the
  collector timer disabled, P2/P5 did not change.

### Crash fix found during this feature

About 1 in 8 full test runs crashed (segmentation fault) before this feature, on `main` too. Two
native causes, from macOS crash reports:
1. The shortcut registry was an application-wide Python event filter, so PySide built wrappers
   for every object receiving events, including objects being destroyed → crash in
   `QObject::property`. The registry now filters only the native windows of the main window and
   its modal dialogs (`ActionRegistry.attach`).
2. Python's garbage collector ran on worker threads and walked PySide wrappers
   (`SbkObject_tp_traverse`) while the GUI thread destroyed the Qt objects → crash. Collection now
   runs on the GUI thread only (`ui/gc_guard.py`).

## Not yet done

- Hands-on trackpad check done by the user on macOS (2026-11-30): looks fine.
- Still open: a wheel mouse, real camera files and Finder reveal by hand, and the Windows/Linux
  runs (Z8, G1, G2).
- P4 recheck on an idle machine.
