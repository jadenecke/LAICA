# LAICA

Local, assistive photo culling. LAICA shows a shoot as a fast gallery in which every JPG and its
matching RAW are one item. You keep, reject and rate photos entirely from the keyboard, and the
files you reject leave the folder only after you have reviewed and confirmed a list of them.

## Guarantees

- **Strictly local.** No network access, no telemetry. The test suite fails any test that opens
  a socket.
- **You decide.** LAICA never marks, rates or removes anything on its own.
- **No silent deletion.** Reject is only a mark. Files are removed only in **Finalize**, after an
  overview of every file involved (JPG, RAW and `.xmp` sidecars) and an explicit confirmation.
  They go to the system Trash / Recycle Bin. Permanent deletion needs a second confirmation.
  Only one module (`src/laica/core/finalize.py`) may remove files, and a lint rule enforces it.
- **Originals are never modified.** Marks and ratings live in LAICA's own catalog in the per-user
  data folder, not in your photo folders.

## Install

Requires Python 3.12 on Windows, macOS or Linux.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

## Run

```bash
python -m laica                      # then Ctrl/⌘+O, or drop a folder on the window
python -m laica /path/to/shoot
```

The sidebar on the right shows the folder, your progress (kept, rejected, unmarked, rated), the
active filter, and the selected photo's file, capture time, camera, lens and exposure. Press `I`
to hide or show it.

Press `?` for a quick sheet of all keyboard shortcuts, or **Help ▸ Keyboard Shortcuts**
(Ctrl/⌘+/) for a searchable list that can stay open while you work. **Help ▸ Quick Start**
(Shift+F1) walks through a culling pass. The most important keys:

| Action | Key |
|--------|-----|
| Keep / Reject / Clear mark | P / X / U |
| Rate 1–5, clear rating | 1–5, 0 |
| Next / previous unmarked photo | N / Shift+N |
| Large view on / off | Enter or Space (Esc to leave) |
| Zoom fit ↔ 100 %, zoom steps (fit, 50, 75, 100, 200 %) | Z, + / − (in the large view) |
| Sidebar on / off (folder, progress, filter, photo info) | I |
| Undo / Redo | Ctrl/⌘+Z, Ctrl/⌘+Shift+Z |
| Filter by mark / minimum rating | Ctrl/⌘+0…3, Shift+1…5 (Esc clears) |
| Full screen / hide menu and status bar | F (also F11, or Ctrl+⌘+F on macOS) / Tab |
| Recent folders | Ctrl/⌘+Shift+O |
| Show in Finder / Explorer, copy file path | Ctrl/⌘+Shift+F, Ctrl/⌘+Shift+C |
| Finalize (review and remove rejected files) | Ctrl/⌘+Enter |

### Mouse and trackpad

- **Large view**: the mouse wheel zooms at the pointer (fit … 200 %); pinch on a trackpad does
  the same. When zoomed in, swipe with two fingers or drag to move around. Double-click switches
  between fit and 100 %.
- **Gallery**: pinch, or Ctrl/⌘ + mouse wheel, changes the thumbnail size; the wheel scrolls.

Platform notes:
- macOS keeps its menu bar visible; Tab hides only the status bar there.
- Apple's Magic Mouse reports its surface like a trackpad, so swiping on it pans instead of
  zooming. Ctrl/⌘ + swipe zooms.
- On Windows, a precision-touchpad pinch arrives as Ctrl + wheel and zooms.
- On Linux, "Show in File Manager" selects the file in file managers that support the
  freedesktop interface (Nautilus, Dolphin, Nemo, Caja, Thunar); otherwise it opens the folder.

## Develop

```bash
ruff check .                         # lint, including the file-removal ban
mypy src/laica/core                  # strict typing of the core
pytest                               # unit, integration and UI tests (no network)
pytest tests/perf -m perf            # performance budgets (slow; CPU-only reference machine)
LAICA_REAL_TRASH=1 pytest tests/integration/test_finalize_real_trash.py   # uses the real Trash
python -m tests.tools.make_sample_folder /tmp/laica-sample   # folder for manual checks
```

Design documents are in `specs/` (one folder per feature: `001-core-culling-gallery`,
`002-help-zoom-qol`). The project rules are in `.specify/memory/constitution.md`.
