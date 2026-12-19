# LAICA

LAICA is a local, assistive photo culling app. It shows a shoot as a fast gallery in which each
JPG and its matching RAW form one item. Photos are grouped into series taken close together that
look alike.

- You keep, reject and rate photos entirely from the keyboard.
- You compare the candidates of a series side by side.
- You finish a shoot in one step: the keepers go into one folder per series, the rejects to the
  Trash.

Along the way LAICA can recognise people, main subjects and objects, and it suggests obvious
failures to remove. Suggestions only: the decision is always yours. Files you reject leave the
folder only after you have reviewed and confirmed a list of them.

## Guarantees

- **Strictly local.** No network access, no telemetry. All AI models are bundled and run on your
  computer, on the graphics card when one is usable. The test suite fails any test that opens a
  socket.
- **You decide.** LAICA never marks, rates or removes anything on its own.
- **No silent deletion.** Reject is only a mark.
  - Files are removed only in **Finish**, after an overview of every file involved (JPG, RAW and
    `.xmp` sidecars) and an explicit confirmation.
  - They go to the system Trash / Recycle Bin. Permanent deletion needs a second confirmation.
  - Unmarked photos are never touched.
- **Export never overwrites.** **Finish** moves only the kept photos, after the same overview and
  confirmation.
  - An existing file is never replaced (a clash gets ` (2)`).
  - A move to another drive is copied and checked (SHA-256) before the original is removed.
  - A photo is never left split between source and target.
  - Exported files get a date and running number in front of their name
    (`2026-06-01_0001_DSCF1234.RAF`); files in the shoot folder are never renamed.
- **Only two modules move or remove files**: `src/laica/core/finalize.py` and
  `src/laica/core/export.py`, with its file operations in `src/laica/platform/fs_move.py`. A lint
  rule and a test enforce it. (LAICA's own files are the exception: the thumbnail cache, an
  anonymous dataset that you delete from LAICA, and Settings ▸ Storage ▸ "Delete all LAICA data",
  which lists every file LAICA created and deletes them after you type "confirm".)
- **Anonymous mode keeps a shoot apart.** A folder opened anonymously is stored only in one
  dataset file at a place you choose; nothing goes into LAICA's catalog, people database or
  caches, and nothing from them is used. Delete the file (or use "Delete this anonymous dataset")
  and LAICA keeps nothing of the shoot. A test checks LAICA's folders byte for byte after an
  anonymous session.
- **Originals are never modified.** Marks and ratings live in LAICA's own catalog in the per-user
  data folder, not in your photo folders.
- **Faces stay on your computer.** Face recognition (find the people in a shoot, filter by person)
  runs only after you allow it once.
  - Face data is kept in a separate `people.sqlite3` in the per-user data folder.
  - Deleting a person, a folder's faces or all people data removes it completely: the file is
    rewritten.
  - It can be switched off in the People menu.
- **Suggestions never remove anything.** LAICA lists obvious failures in a separate
  **Suggested to remove** section: black or white frames, blurred photos, a soft face or main
  subject while something else is sharp, badly exposed or accidental shots. Only you reject them,
  and a photo taken back returns to its group.

## What LAICA does

**Culling**
- Opens a folder with all its subfolders (one per card, place or part of the day): each folder
  under its own heading, and a key jumps between folders; "Separate folders" can be switched off
  per folder (e.g. a series the camera split into two folders). Further folders (another card,
  another drive) can be added to the same session, also in anonymous mode.
- Keep, reject, rate and filter from the keyboard; undo everything.
- The **large view** with zoom to 100 % and 200 %.
- **Rotate** (quarter turns) and **crop** (free or fixed aspect ratio); shown everywhere, never
  written into your files.
- A **comparison** of a group's candidates, four at a time or up to 16; zooming moves all of them
  together, or each on its own with Link zoom off.
- **Auto-advance** moves on to the next photo you have not kept or rejected yet.

**Groups and stacks**
- Series are grouped automatically by time, look, subject and content (photos of the same scene
  from another angle stay together), never across folders; a group's name starts with its
  folder's name. Your corrections are never overridden.
- **Stacks**: camera brackets, HDR, panoramas and composites are one item.

**People** (after you allow it once)
- Find the faces in a shoot, name the people, and filter or find by person.
- Names are suggested in other folders.

**Subjects and objects**
- The main subject of each photo and everyday objects ("dog", "bicycle"), shown as frames.
- Used for "Subject out of focus", for grouping, and to find photos by object ("dog").

**Descriptions and search**
- A detailed English description of each photo in the sidebar ("Two people walking on a beach at
  sunset. The sky is orange …"); groups are named by a short summary, unique in the folder.
- Find photos by describing them (Ctrl/⌘+F: "rings on hands"), or show the photos most like the
  selected one (Alt+S). Groups are named by what they show unless you named them.

**Suggested to remove**
- Obvious failures with their reason, and exact duplicates (the same picture under another name,
  with other file dates or less EXIF; the most complete copy is kept). "Show why" outlines what was judged.
- A **sharpness mask** shows the sharp areas of any photo.

**Finish**
- One overview for the end of culling: kept photos are moved into one folder per group (or all into
  one folder), rejected files go to the Trash, unmarked photos stay. One confirmation runs both parts.
- A cropped photo is exported unchanged plus a cropped copy of its JPEG (`…_crop.jpg`) and, for
  its RAW file, an `.xmp` sidecar with the crop (applied by Lightroom and darktable). RAW-only photos
  get the sidecar only; LAICA does not develop RAW files.
- Works for the whole folder or for one group whose photos are all decided.

## Licences

LAICA uses only open-source components. Their licences are:
- listed in `specs/005-face-recognition/contracts/licenses.md`,
  `specs/007-object-recognition/contracts/licenses.md` and
  `specs/010-image-descriptions/contracts/licenses.md`;
- shipped in `src/laica/licenses/` (index in its `README.txt`);
- shown under Help → About.

The bundled models:
- faces: YuNet (MIT) and SFace (Apache-2.0);
- objects: YOLOX-tiny (Apache-2.0);
- main subject: U²-Net-p (Apache-2.0; ONNX export MIT);
- search and similar photos: OpenCLIP ViT-B/32, DataComp-XL weights (MIT; 8-bit, ≈ 200 MB);
- descriptions: Florence-2-base (MIT; int8, ≈ 275 MB).

They run with OpenCV (Apache-2.0) and ONNX Runtime (MIT; Core ML on macOS).

The two description models are not in git (GitHub refuses files over 100 MB). When they are
missing, LAICA offers at start-up to download them (≈ 475 MB; also View ▸ "Download description
models…" and Settings ▸ AI and people). Nothing starts without your OK and nothing about your
photos is sent: the search model comes from this project's GitHub release `models-v1`, the caption
model from Hugging Face (`onnx-community/Florence-2-base`, a fixed revision). Every file is
checked against its SHA-256 before it is stored in LAICA's data folder; without the models,
descriptions are switched off. To build them yourself instead, use `tests/tools/export_clip.py`
and `tests/tools/fetch_florence2.py` in a separate environment.

LAICA's own licence is to be chosen before publication.

## Install

**macOS (Apple silicon):** download `LAICA-<version>-macOS-arm64.dmg` from the project's GitHub
Releases, open it and drag LAICA into Applications. The app is not signed with an Apple developer
certificate yet, so the first time right-click LAICA in Applications and choose **Open** (then
**Open** again). The description models (about 475 MB) are offered for download at the first
start; nothing is downloaded without your consent. The app and a source checkout use the same data
folders (Settings ▸ Storage), so they share decisions, people and downloaded models.

**From source** (Windows, macOS or Linux; Python 3.12):

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pip install -e ".[gpu-windows]"      # optional: AI models on the graphics card (Windows, DirectML)
pip install -e ".[gpu-cuda]"         # optional: AI models on an NVIDIA GPU (Linux, needs CUDA)
```

## Run

```bash
python -m laica                      # then Ctrl/⌘+O, or drop a folder on the window
python -m laica /path/to/shoot
```

**The sidebar** on the right (`I` hides it) is about the current photo:
- its group;
- the people in the folder;
- its type, subject and objects;
- its histogram;
- its file, capture time, camera, lens and exposure.

**The status bar** at the bottom holds what concerns the whole folder. Each item opens a small box
with details when clicked:
- the view and thumbnail size;
- the active filters;
- the background work, step by step;
- the folder;
- your progress (✓ kept, ✕ rejected, ○ unmarked, ★ rated, ? suggested).

Press `?` for a quick sheet of all keyboard shortcuts. **Help ▸ Keyboard Shortcuts** (Ctrl/⌘+/)
opens a searchable list that can stay open while you work. **Help ▸ Quick Start** (Shift+F1)
walks through a culling pass.

The most important keys:

| Action | Key |
|--------|-----|
| Keep / Reject / Clear mark | P / X / U |
| Rate 1–5, clear rating | 1…5, 0 |
| Next / previous unmarked photo | N / Shift+N |
| Large view on / off | Enter / Space |
| Zoom fit ↔ 100 %, zoom steps | Z, + / − |
| Undo / Redo | Ctrl/⌘+Z / Ctrl/⌘+Shift+Z |
| Filter by mark, unrated only | Ctrl/⌘+0…4 |
| Filter by minimum rating | Shift+0…5 |
| Clear all filters | Esc |
| Sidebar on / off, key hints on / off | I / H |
| Full screen, hide the status bar | F / Tab |
| View details, filter details | Ctrl/⌘+Shift+V / Ctrl/⌘+Shift+K |
| Background work, folder, progress details | Ctrl/⌘+Shift+J / Ctrl/⌘+Shift+L / Ctrl/⌘+Shift+I |
| Show in Finder / Explorer, copy file path | Ctrl/⌘+Shift+F / Ctrl/⌘+Shift+C |
| Next / previous group | Alt+↓ / Alt+↑ |
| Merge with next / previous group, split before this photo | M / Shift+M / S |
| Move selected photos to next / previous group | Alt+→ / Alt+← |
| Merge the groups of the selection, new group from it | J / Shift+J |
| Rename group, regroup the folder | F2 / Ctrl/⌘+Shift+G |
| Gallery ↔ group gallery, group bands on / off | G / Shift+G |
| Reject the group's unmarked photos, the whole group | Shift+X / Ctrl/⌘+Shift+X |
| Compare the group's candidates | C |
| Open / close a stack | E |
| Find a person or an object, person / object filter on / off | Ctrl/⌘+F / Ctrl/⌘+9 |
| Frames (faces, subject, objects) in the large view | Shift+F |
| People of this folder, person library | Ctrl/⌘+Shift+M / Ctrl/⌘+Shift+P |
| Go to "Suggested to remove", next suggestion | Shift+R / B |
| Not a reject, reject all suggested | D / Ctrl/⌘+Shift+B |
| Show why, sharpness mask (large view) | Shift+D / Shift+S |
| Filter: suggested to remove | Alt+B |
| Finish: export kept, trash rejected (Trash part first / export part first) | Ctrl/⌘+Enter / Ctrl/⌘+E |
| Finish this group (all its photos decided) | Ctrl/⌘+Shift+Enter |
| In Finish: export part, Trash part, date + number names on / off | Alt+E / Alt+T / Alt+N |
| Link zoom in the comparison | L |
| Similar photos / search for this photo's description | Alt+S / Alt+D |

**Settings** (Ctrl/⌘+,) holds every switch and default in pages — General (auto-advance,
reopening the last folder, full RAW, thumbnail size), View (group bands, group gallery, sidebar,
key hints, type badges, sharpness mask), Comparison (zoom together, star threshold), Finish (which
parts are on, date + number names, where export folders are created), Suggestions, and AI and
people. Changes apply at once and are remembered.

Every shortcut can be changed in **Help ▸ Keyboard Shortcuts**: select an action, choose
**Change…** and press the new keys. **Reset** and **Reset all** go back. **Settings ▸ Reset
everything to defaults** resets all settings and shortcuts; your culling progress and recent
folders stay.

### Groups, comparison and export

The workflow has two modes:
- In the **gallery** you fix the groups, which are shown as faint bands.
- In the **group gallery** (G) every group has its own row(s) with a header. Keep the best photo,
  then Shift+X rejects the group's remaining unmarked photos and moves on to the next group.
  Ctrl/⌘+Shift+X rejects the whole group. The header has buttons for both and for Compare.

A small panel in the bottom-left corner shows the keys for the current mode (H hides it).

**How grouping works**
- After a folder has loaded, LAICA groups photos taken within seconds of each other: first by
  time, then by how alike they look once it has analysed the thumbnails.
- When subjects are recognised, a clear change of subject also starts a new group, if the photos
  also look different or were taken further apart.
- It errs towards more, smaller groups; merging is one key.
- Groups never span two days.
- Your corrections and names are kept in the catalog and are never overridden by automatic
  regrouping.

**The comparison** (C) shows the group's candidates four at a time; Alt+Plus / Alt+Minus (or the
"− n +" in its top bar) show 1, 2, 4, 6, 9, 12 or 16 at once. Which photos are candidates:
1. the selection, if you selected several photos;
2. otherwise photos with at least the remembered star rating;
3. otherwise kept photos;
4. otherwise all.

Rejecting one (X) closes the gap. Zooming (the wheel with Ctrl/⌘, a pinch, a double-click, Z, +
and −) moves all four together; L unlinks them so that each photo zooms on its own (the one under
the pointer, or the focused one for the keys). Enter keeps the photos that are left.

**Finish** (Ctrl/⌘+Enter or Ctrl/⌘+E; one group: Ctrl/⌘+Shift+Enter) exports into the folder you
choose (default: `<folder> — export` next to the shoot):
- one sub-folder per group of two or more photos, named after the group;
- one `Singles` folder for photos that are alone in their group;
- or, with "All into one folder" (Alt+F), every photo directly in the export folder.

A cropped photo also gets `<JPEG name>_crop.jpg` next to it (if it has a JPEG), and its RAW file
`<RAW name>.xmp` with the
crop and orientation (never over an existing file).

Only kept photos move, with their RAW, JPG and sidecars. Their names get the capture date and a
running number in front, in shooting order; a later finish into the same folder continues after
the highest number there (Alt+N keeps the original names). In the same step the rejected photos go
to the Trash; unmarked photos stay. Folder names are made safe for Windows, macOS and Linux, and an
existing folder of the same name is added to. Undo cannot move files back.

### Background analysis

LAICA analyses each folder in the background, in a low-priority process, while you keep culling.
The status bar's background-work box lists each step: done (✓), running, or waiting. The steps,
in order:
1. photo details;
2. exact duplicates (only candidates are read in full); duplicates are not analysed further until
   you take the suggestion back;
3. grouping (look);
4. panoramas;
5. faces;
6. subjects and objects;
7. sharpness and exposure;
8. descriptions (about 1.5 s per photo on one processor core; the selected photo first).

Results are cached, so re-opening a folder is instant. The large view always goes first:
background work waits while it loads your photo. Subject and object recognition can be switched
off in Settings; then everything works as without it. The AI models use the graphics card when
one is usable (Settings), and the processor otherwise.

### Mouse and trackpad

- **Large view**: the mouse wheel zooms at the pointer (fit … 200 %); pinch on a trackpad does
  the same. When zoomed in, swipe with two fingers or drag to move around. Double-click switches
  between fit and 100 %.
- **Gallery**: pinch, or Ctrl/⌘ + mouse wheel, changes the thumbnail size; the wheel scrolls.
  - Drag selected photos onto another group to move them there, or onto the boundary between two
    groups for a new group.
  - Drag a group by its name onto another group to merge the two.
  - Double-click a group's name to rename it (Esc cancels), or a photo to open it large.
  - Right-click a photo for a menu of everything you can do with it and its group.
- **Status bar**: click an item for its details. The view box has the thumbnail size slider; the
  filter box has the filter chips.
- **Comparison**: the wheel and a two-finger swipe slide through the candidates. Ctrl/⌘ + wheel
  and pinch zoom all photos at the pointer; when zoomed, swipe or drag to move around.

Platform notes:
- macOS keeps its menu bar visible; Tab hides only the status bar there.
- Apple's Magic Mouse reports its surface like a trackpad, so swiping on it pans instead of
  zooming. Ctrl/⌘ + swipe zooms.
- On Windows, a precision-touchpad pinch arrives as Ctrl + wheel and zooms.
- On Linux, "Show in File Manager" selects the file in file managers that support the freedesktop
  interface (Nautilus, Dolphin, Nemo, Caja, Thunar). Otherwise it opens the folder.

## Develop

```bash
ruff check .                         # lint, including the file-removal ban
mypy                                 # strict typing of the whole program
pytest                               # unit, integration and UI tests (no network)
pytest tests/perf -m perf            # performance budgets (slow; CPU-only reference machine)
LAICA_REAL_TRASH=1 pytest tests/integration/test_finalize_real_trash.py   # uses the real Trash
python -m tests.tools.make_sample_folder /tmp/laica-sample   # folder for manual checks
python -m tests.tools.make_sample_folder /tmp/laica-groups --groups   # series for grouping
LAICA_SECOND_VOLUME=/Volumes/USB pytest tests/integration/test_export_cross_volume.py
pip install -e ".[package]" && packaging/build_macos.sh   # macOS app + dmg in dist/ (runs --self-check)
```

Pushing a tag `vX.Y.Z` that equals `laica.__version__` builds the dmg on GitHub and attaches it to
that release (`.github/workflows/package-macos.yml`); "Run workflow" builds it without releasing.

Design documents are in `specs/`, one folder per feature:

| Folder | Feature |
|--------|---------|
| `001-core-culling-gallery` | Core culling gallery |
| `002-help-zoom-qol` | Help, zoom and quality-of-life actions |
| `003-photo-groups` | Photo groups, comparison and export |
| `004-image-type-recognition` | Image types and stacks |
| `005-face-recognition` | Faces and people |
| `006-reject-suggestions` | Suggested to remove |
| `007-object-recognition` | Subjects and objects |
| `008-cleanup-polish` | Cleanup and polish |
| `009-finish-and-export` | Finish and export |
| `010-image-descriptions` | Image descriptions and search |
| `011-content-grouping` | Content-aware grouping |
| `012-subfolders` | Subfolders |
| `013-anonymous-mode` | Anonymous mode and Settings ▸ Storage |
| `014-packaging` | macOS app |

The project rules are in `.specify/memory/constitution.md`.

## Glossary

The app uses one term per concept:

| Term | Meaning |
|------|---------|
| **Large view** | One photo, zoomable |
| **Comparison** | Four candidates side by side |
| **Group** | A series of photos |
| **Stack** | Frames that belong together: bracket, HDR, panorama |
| **Suggested to remove** | LAICA's suggestions, never decisions |
| **Subject** | What a photo is about, outlined |
| **Objects** | Everyday things LAICA can name |
| **Background work** | The analysis running while you cull |
| **Finish** | Export the kept photos and move the rejected ones to the Trash, after one overview |
| **Undecided** | Neither kept nor rejected (stars do not count) |
