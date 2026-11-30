# Quickstart & Validation: Help Menu, Gesture Zoom and Quality-of-Life Improvements

**Feature**: [spec.md](spec.md) · **Contracts**: [keyboard-shortcuts.md](contracts/keyboard-shortcuts.md),
[pointer-input.md](contracts/pointer-input.md)

## Prerequisites

```sh
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m tests.tools.make_sample_folder /tmp/laica-sample --pairs 20 --raw-only 3 --jpeg-only 3
```

For the gesture checks you need a trackpad (MacBook, Windows precision touchpad, or a Linux laptop
on Wayland or X11 with XInput 2.4) and a mouse with a wheel.

## Automated checks

```sh
.venv/bin/ruff check .
.venv/bin/mypy src/laica/core
.venv/bin/pytest                      # unit, integration and UI tests
.venv/bin/pytest tests/perf -m perf   # P1–P7 and the new zoom-update budget
```

Expected: all pass; the shortcut contract test covers every row of both keyboard contracts.

## Manual scenarios

Run `.venv/bin/python -m laica /tmp/laica-sample`.

| # | Scenario | Expected |
|---|----------|----------|
| H1 | Open the Help menu with the mouse, then with the keyboard (Alt+H on Windows/Linux) | Keyboard Shortcuts, Show shortcut sheet, Quick Start, About LAICA, each with its key |
| H2 | Press Mod+/, type `rej` | Only "Reject" rows remain, grouped by view |
| H3 | Type `z` in the search field | Actions whose key is Z (zoom toggle) are listed; typing `mod+z` lists undo; no photo was marked by typing |
| H4 | Leave the reference open, click the gallery, press P and X | Marks are set; the reference stays open |
| H5 | Open the large view, then the reference | "Large view" group is listed first |
| H6 | Press ? | The quick sheet opens and names Mod+/ for the full list |
| H7 | Start with no folder | The empty window shows the open key and the help keys |
| H8 | Shift+F1, then Help ▸ About | Quick Start lists the real keys; About shows version, "works entirely on this computer", licences; works with networking off |
| Z1 | Large view, pinch out on the trackpad over an eye in the photo | Smooth zoom, the eye stays under the fingers; percentage shown |
| Z2 | Turn the mouse wheel over a detail, with and without Mod | Zooms ≈19 % per notch at the pointer; stops at 200 % and at fit without bounce |
| Z3 | At fit, swipe with two fingers | Nothing happens |
| Z4 | Zoomed in, swipe with two fingers, then flick | Pans and coasts; stops at the image edges |
| Z5 | Zoom to about 63 % by gesture, press + then − | 75 %, then 50 % |
| Z6 | Zoom by gesture, press → | Next photo at the same zoom and relative position |
| Z7 | Gallery: pinch, then Mod+wheel | Thumbnails resize smoothly, selection stays visible; size remembered after restart; plain wheel scrolls |
| Z8 | Windows only: pinch on a precision touchpad | Zooms (arrives as Mod+wheel) |
| Q1 | Mark a few photos, leave gaps, press N repeatedly, then Shift+N | Lands only on unmarked photos, wraps; with a "kept" filter, nothing unmarked → "No unmarked photos left" |
| Q2 | Large view, press I, move to the next photo, restart | Panel shows file, time, camera, lens, focal length, f-number, shutter, ISO, "n of m", mark, rating; missing values "—"; still on after restart |
| Q3 | Open three folders, then File ▸ Open Recent and Mod+Shift+O | Most recent first; keyboard choice works |
| Q4 | Rename one of those folders, choose it in Open Recent | Message with "Remove from list" |
| Q5 | Settings ▸ "Reopen last folder at start", restart | Last folder opens; if moved away, the empty window says so |
| Q6 | Press F, then F (and Ctrl+Cmd+F / F11) | Full screen on the current monitor and back to the previous size |
| Q7 | Press Tab, then X | Status bar (and menu bar on Windows/Linux) hidden; a short toast confirms the reject; Tab brings them back; state remembered |
| Q8 | Select a JPG+RAW item, Mod+Shift+F and Mod+Shift+C | File manager shows the JPG selected (Linux: folder at least); clipboard holds its path |
| G1 | Repeat Z1–Z7 and Q6–Q8 on Windows and Linux | Same behaviour (differences noted in the validation record) |
| G2 | Magic Mouse (macOS), if available | Swipe pans when zoomed (it reports like a trackpad); documented behaviour |

Record results in `checklists/validation.md` (created during implementation).
