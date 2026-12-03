# LAICA

Local, assistive photo culling. LAICA shows a shoot as a fast gallery in which every JPG and its
matching RAW are one item, grouped into series of photos taken close together that look alike.
You keep, reject and rate photos entirely from the keyboard, compare the candidates of a series
side by side, and export the keepers into one folder per series. Files you reject leave the
folder only after you have reviewed and confirmed a list of them.

## Guarantees

- **Strictly local.** No network access, no telemetry. The test suite fails any test that opens
  a socket.
- **You decide.** LAICA never marks, rates or removes anything on its own.
- **No silent deletion.** Reject is only a mark. Files are removed only in **Finalize**, after an
  overview of every file involved (JPG, RAW and `.xmp` sidecars) and an explicit confirmation.
  They go to the system Trash / Recycle Bin. Permanent deletion needs a second confirmation.
- **Export never overwrites.** **Export** moves only the kept photos, after an overview and an
  explicit confirmation; an existing file is never replaced (a clash gets ` (2)`), moves to
  another drive are copied and checked (SHA-256) before the original is removed, and a photo is
  never left split between source and target.
- Only two modules may move or remove files (`src/laica/core/finalize.py` and
  `src/laica/core/export.py`, with its file operations in `src/laica/platform/fs_move.py`); a
  lint rule and a test enforce it.
- **Originals are never modified.** Marks and ratings live in LAICA's own catalog in the per-user
  data folder, not in your photo folders.
- **Faces stay on your computer.** Face recognition (find the people in a shoot, filter by
  person) runs only after you allow it once, entirely offline with bundled models. Face data is
  kept in a separate `people.sqlite3` in the per-user data folder; deleting a person, a folder's
  faces or all people data removes it completely (the file is rewritten), and it can be switched
  off in the People menu.
- **Suggestions never remove anything.** LAICA suggests obvious failures (black or white frames,
  blurred photos, a soft face while something else is sharp, badly exposed or accidental shots) in
  a separate "Suggested to remove" section; only you reject them, and a photo taken back returns to
  its group.

## Licences

LAICA uses only open-source components; their licences are listed in
`specs/005-face-recognition/contracts/licenses.md`, shipped in `src/laica/licenses/` (index in its
`README.txt`) and shown under Help → About → Licences. The bundled face models are YuNet (MIT) and
SFace (Apache-2.0) from the OpenCV model zoo, run with OpenCV (Apache-2.0; its wheels bundle FFmpeg
under the LGPL-2.1). LAICA's own licence: to be chosen before publication.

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
filters (click a chip to filter), the selected photo's group and its file, capture time, camera,
lens and exposure. Press `I` to hide or show it.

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
| Filter: unrated only | Ctrl/⌘+4 |
| Next / previous group | Alt+↓ / Alt+↑ (⌥ on macOS) |
| Merge with next / previous group, split before this photo | M / Shift+M, S |
| Move selected photos to next / previous group | Alt+→ / Alt+← |
| Merge the groups of the selected photos / new group from the selection | J / Shift+J |
| Rename group, regroup folder automatically | F2, Ctrl/⌘+Shift+G |
| Gallery ↔ group gallery (a row per group) | G |
| Group bands on / off | Shift+G |
| Reject the group's unmarked photos / the whole group | Shift+X / Ctrl/⌘+Shift+X |
| Key hints (bottom-left) on / off | H |
| Compare the group's candidates (2×2) | C — then X rejects, Enter keeps the rest, Esc leaves |
| Export kept photos by group | Ctrl/⌘+E |
| Finalize (review and remove rejected files) | Ctrl/⌘+Enter |
| Clear culling progress for this folder (asks first) | Ctrl/⌘+Shift+Backspace |

Every shortcut can be changed: **Help ▸ Keyboard Shortcuts**, select an action, **Change…**, and
press the new keys (**Reset** / **Reset all** go back). **Settings ▸ Reset everything to defaults**
resets all settings and shortcuts (your culling progress and recent folders stay).

### Groups, comparison and export

The workflow has two modes: in the **gallery** you fix the groups (they are shown as faint
bands); in the **group gallery** (G) every group has its own row(s) with a header — keep the best
photo, then Shift+X rejects the group's remaining unmarked photos and moves on to the next group
(Ctrl/⌘+Shift+X rejects the whole group; the header has buttons for both and for Compare). A small
panel in the bottom-left corner shows the keys for the current mode (H hides it).

After a folder has loaded, LAICA groups photos taken within seconds of each other, first by time
and then, once it has analysed the thumbnails, by how alike they look. It errs towards more,
smaller groups; merging is one key. Groups never span two days. Your corrections and names are
kept in the catalog and are never overridden by automatic regrouping.

The comparison (C) shows the group's candidates four at a time — the selection if you selected
several photos, otherwise photos with at least the remembered star rating, otherwise kept, otherwise
all. Rejecting one (X) closes the gap; zoom is shared by all four photos; Enter keeps the photos
that are left.

Export (Ctrl/⌘+E) creates, in the folder you choose (default: `<folder> — export` next to the
shoot), one sub-folder per group of two or more photos, named after the group, and one `Singles`
folder for photos that are alone in their group. Only kept photos move, with their RAW, JPG and
sidecars; rejected and unmarked photos stay. Folder names are made safe for Windows, macOS and
Linux; an existing folder of the same name is added to. Undo cannot move exported files back.

### Mouse and trackpad

- **Large view**: the mouse wheel zooms at the pointer (fit … 200 %); pinch on a trackpad does
  the same. When zoomed in, swipe with two fingers or drag to move around. Double-click switches
  between fit and 100 %.
- **Gallery**: pinch, or Ctrl/⌘ + mouse wheel, changes the thumbnail size; the wheel scrolls.
  Drag selected photos onto another group to move them there, or onto the boundary between two
  groups for a new group. Drag a group by its name onto another group to merge the two. A new
  group name is kept as soon as you leave the name field (Esc cancels). Double-click a group's name to rename it, a photo to open it large. Right-click a photo
  for a menu of everything you can do with it and its group.
- **Comparison**: the wheel and a two-finger swipe slide through the candidates; Ctrl/⌘ + wheel
  and pinch zoom all photos at the pointer; when zoomed, swipe or drag to move around.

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
python -m tests.tools.make_sample_folder /tmp/laica-groups --groups   # series for grouping
LAICA_SECOND_VOLUME=/Volumes/USB pytest tests/integration/test_export_cross_volume.py
```

Design documents are in `specs/` (one folder per feature: `001-core-culling-gallery`,
`002-help-zoom-qol`, `003-photo-groups`). The project rules are in `.specify/memory/constitution.md`.
