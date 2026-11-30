# Research: Core Culling Gallery

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md) | **Date**: 2026-11-29

Each entry records the decision, why it was chosen, and what else was considered.

R14–R17 were added after the spec clarifications of 2026-11-29 (unticking single files, zoom, and
restoring a moved folder); R3, R5, R6, R8 and R13 were updated for them.

## R1. Language and runtime

- **Decision**: Python 3.12, using the existing `.venv/` virtualenv.
- **Rationale**: The project is already set up for Python 3.12. Python has mature, cross-platform
  bindings for every piece this feature needs (GUI, RAW previews, JPEG decoding, trash). Later
  features need local AI inference, where Python has the strongest local runtimes (ONNX Runtime
  with CPU, CUDA, DirectML and Core ML providers).
- **Alternatives considered**: Rust + Tauri, and C++ + Qt, are faster but slow down iteration and
  make the later AI work harder. Electron would bundle a browser and makes native-speed image
  decoding harder.

## R2. GUI toolkit

- **Decision**: PySide6 (Qt 6, LTS line ≥ 6.8) with Qt Widgets. The gallery is a `QListView` in
  icon mode with a custom model and delegate, so only visible items are painted. A dark Fusion
  palette plus a small style sheet provides the theme.
- **Rationale**: Runs on Windows, macOS and Linux with native file dialogs, drag-and-drop, high-DPI
  support and a solid shortcut system. Model/view virtualisation keeps 1,000+ items smooth because
  only visible cells are drawn. PySide6 is LGPL and maintained by the Qt Company.
- **Alternatives considered**: QML/Qt Quick looks more modern out of the box, but Python ↔ QML
  data binding adds complexity and is harder to test. Tkinter and wxPython have weaker
  virtualised views and theming. Dear PyGui is fast but has a non-native look and weak
  file-dialog and accessibility support.

## R3. RAW previews

- **Decision**: `rawpy` (LibRaw bindings), using `extract_thumb()` to read the largest embedded
  JPEG preview. Full RAW processing happens only for zoom, when the user has turned the setting on
  (R15).
- **Rationale**: Almost all cameras embed a JPEG preview. On most current bodies it is full size,
  on some (older Nikon, some Sony and Panasonic models) it is only 1–2 MP. Extracting it takes a
  few milliseconds, compared with about 1–3 s to process the full RAW. LibRaw supports every
  format in FR-004, including CR3. rawpy ships wheels for Windows, macOS (x86_64 and arm64) and
  Linux.
- **Preview size vs. full size**: The full sensor size is read from `rawpy` (`sizes.width`,
  `sizes.height`, after orientation) and stored per item. When the preview is smaller than full
  size, the large view shows a "preview resolution" notice at high zoom (FR-010c).
- **Alternatives considered**: Calling the `exiftool` binary (`-PreviewImage`) is robust, but it
  is an external Perl tool and starting a process per file is slow.
- **Fallback**: If a RAW has no embedded preview, or its preview is a bitmap rather than a JPEG,
  the item shows a placeholder plus a "no preview" note. It can still be culled. With the
  full-RAW setting on, the large view processes the RAW instead.

## R4. JPEG decoding and scaling

- **Decision**: Pillow, with `Image.draft()` for decode-time downscaling (libjpeg DCT scaling)
  followed by a resize to the target size. This is used for both camera JPEGs and embedded RAW
  previews.
- **Rationale**: Draft mode decodes a 24 MP JPEG at 1/2, 1/4 or 1/8 scale, roughly 4–8× faster than
  a full decode. That makes thumbnails cheap and keeps large-view prefetch within budget. Pillow
  releases the GIL while decoding, so a thread pool scales across cores.
- **Alternatives considered**: PyTurboJPEG is somewhat faster but needs the system libturbojpeg,
  which hurts portability. `QImageReader.setScaledSize` has similar speed, but would tie the core
  to Qt and make it harder to test without a GUI.

## R5. Capture time, orientation and fingerprint metadata

- **Decision**: `exifread` reads EXIF, including maker notes, from these sources:
  - JPEG and TIFF-based RAWs (CR2, NEF, ARW, DNG, ORF, RW2, PEF): read directly.
  - CR3: a small ISO-BMFF box reader in `laica.core.metadata` extracts the `CMT1` (IFD0), `CMT2`
    (EXIF IFD) and `CMT3` (Canon maker notes) boxes. Each is a self-contained TIFF structure and
    is passed to exifread.
  - RAF: the EXIF block of the embedded JPEG in the RAF header is read.
  - No capture time found: the file modification time is used and the item is marked as using a
    fallback time.
- **Fields read**:

  | Field | EXIF / maker-note tags (first found wins) |
  |-------|-------------------------------------------|
  | Capture time | `DateTimeOriginal`, then `DateTimeDigitized` |
  | Sub-seconds | `SubSecTimeOriginal` |
  | Camera make / model | `Make`, `Model` |
  | Body serial number | `BodySerialNumber`, then the maker-note `SerialNumber` (Canon, Nikon, Fujifilm, Olympus, Sony) |
  | Shutter / image count | maker-note `ShutterCount` or `ImageNumber` / `FileNumber` (vendor-specific, best effort) |
  | Orientation | `Orientation` |

  Serial number and shutter count are optional. Many cameras write them, but not all.
- **Rationale**: exifread is pure Python, reads only the header and needs no native libraries.
  The CR3 box reader is about 60 lines and avoids a native dependency just for Canon's newest
  format. For pairs, the JPEG's EXIF is used.
- **Alternatives considered**: `pyexiv2` has wider format support but adds a native dependency
  whose wheel availability is uneven. Calling exiftool has the same drawbacks as in R3.
- **Ordering behaviour**: Items appear in file-name order as soon as the folder is scanned. Then a
  parallel metadata pass runs, typically under 1 s for 1,000 files. When it finishes, items are
  re-ordered once by capture time, keeping the current selection. Metadata is cached in the
  session store, so reopening a folder is immediately in capture-time order.

## R6. Threading model

- **Decision**: A shared `concurrent.futures.ThreadPoolExecutor` for decoding and metadata, sized
  to the number of CPU cores minus one, with a minimum of 2. Results reach the GUI through Qt
  signals (queued connections). Jobs are prioritised in this order: large-view current item,
  then large-view neighbours (±2), then visible thumbnails, then metadata (capture time and
  fingerprint), then off-screen thumbnails. (Updated during implementation: metadata runs before
  off-screen thumbnails, because the one-time capture-time re-order waits for it.) Pending jobs for items scrolled out of view are cancelled.
- **Zoom-aware prefetch**: At fit-to-window, neighbours are prefetched at screen size. When the
  large view is zoomed in, the current item and its ±1 neighbours are also decoded at full preview
  resolution, because zoom carries over to the next item (FR-010b). The ±2 neighbours stay at
  screen size. If the user moves faster than prefetch, the screen-size image is shown scaled up
  straight away and replaced by the sharp one when ready, so navigation never waits.
- **Memory**: A 24 MP RGB image is about 72 MB, so full-resolution decodes are capped at 3 (current
  item ±1, about 220 MB) and evicted first.
- **Rationale**: Decoding releases the GIL, so threads give real parallelism without the startup
  and serialisation cost of processes. Prioritising keeps the "next image < 100 ms" budget even
  while a large folder is still loading or the view is zoomed.
- **Alternatives considered**: A process pool avoids the GIL entirely, but sending pixel buffers
  between processes costs more than it saves for decodes this short. Decoding only the visible
  crop of a JPEG is not available in Pillow. Qt's `QThreadPool` works too, but would put Qt types
  into the core layer.
- **Revisit trigger**: If the perf benchmarks (quickstart P1, P2, P6) miss budget because of GIL
  contention, move decoding to a process pool that shares memory.
- **Update (implementation, P4)**: The revisit trigger fired for P4 (GUI stall during a cold load
  of 1,000 files): pure-Python work on the worker threads (EXIF parsing, fingerprints, image
  bookkeeping) competed with the GUI thread for the GIL. Now:
  - The prioritised thread scheduler stays, and still decodes large-view images (few, large,
    GIL-free decodes, where sending pixels between processes would cost more than it saves).
  - Gallery thumbnails and metadata run in a `spawn`-based process pool
    (`imaging/decode_pool.py`) with half the CPU cores (at least 2), at lower OS priority. The
    scheduler threads only wait for results, so priorities and cancellation are unchanged.
    Thumbnails come back as pixels already in Qt's RGB32 layout; metadata comes back in batches
    of 25 items.
  - If the pool cannot start or a worker dies, work continues on the threads (logged).
  - The scheduler keeps one heap per concurrency-limited lane, so choosing the next job no longer
    scans thousands of queued thumbnails under the lock.
  - Metadata and off-screen thumbnails start 100 ms after a folder is shown, so they don't compete
    with the gallery's first layout and paint.

## R7. Thumbnail cache

- **Decision**: An in-memory LRU of decoded thumbnails (about 256 MB cap) plus an on-disk cache
  of 512 px JPEG thumbnails in the per-user cache directory (`platformdirs.user_cache_dir`).
  Entries are keyed by absolute path, size and modification time.
- **Rationale**: Reopening a folder that was culled before then loads thumbnails at disk speed.
  Thumbnails are generated once at the largest gallery size (512 px) and scaled down for smaller
  sizes, so resizing (FR-007) never triggers a re-decode. Nothing is written to the user's photo
  folder.
- **Alternatives considered**: Caching only in memory would make every reopen re-decode. Storing
  the cache inside the photo folder pollutes the user's folders and conflicts with the
  constitution's "no change to the user's files" spirit.

## R8. Session persistence

- **Decision**: SQLite (Python stdlib `sqlite3`) in WAL mode, one database file in the per-user
  data directory (`platformdirs.user_data_dir("LAICA")`). Each folder session is keyed by the
  folder's normalised absolute path. Every mark or rating change is committed straight away. Each
  item row also stores its photo fingerprint, which is indexed so moved folders can be found
  (R16).
- **Rationale**: Committed WAL transactions survive crashes and forced quits (SC-007). SQLite is
  part of Python on every platform. Keeping the store outside the photo folder satisfies "never
  modify originals" and needs no write access to the photo folder, for example on read-only
  cards.
- **Alternatives considered**: A JSON file per folder risks partial writes, needs careful atomic
  renames and cannot search across sessions for a fingerprint. Writing XMP sidecars now is out
  of scope (spec assumption) and would create files in the user's folder.
- **Item identity**: Within a session, an item is keyed by its folder and its lower-cased base
  name. Across sessions, items are matched by fingerprint (R16). The files table records each
  file's name, size and modification time, so files that changed or disappeared can be detected
  when the folder is reopened or finalized.

## R9. Removing files (trash)

- **Decision**: `send2trash` for moving files to the trash on all platforms. If the trash call
  fails for a file whose volume has no trash (`TrashPermissionError`, or `OSError` on volumes
  without a trash), finalize stops. It then asks for a separate, explicit confirmation before
  deleting permanently with `os.remove`, as required by FR-026.
- **Rationale**: send2trash is the established cross-platform library. It uses the native APIs
  on macOS and Windows and the freedesktop trash spec on Linux.
- **Safety architecture**:
  - All file removal lives in one module, `laica/core/finalize.py`.
  - A ruff `banned-api` rule forbids `os.remove`, `os.unlink`, `pathlib.Path.unlink`,
    `shutil.rmtree`, `shutil.move` and `send2trash` everywhere else.
  - Finalize works in two phases. `plan_removal()` builds an immutable `RemovalPlan`, and
    `execute()` accepts only that plan together with a confirmation object that only the
    overview dialog creates.
  - Before each removal, the file's size and modification time are checked again against the
    plan. A file that changed or is missing is reported, not removed.
- **Alternatives considered**: Writing trash support per platform ourselves duplicates
  send2trash, with more bugs.

## R10. Watching the folder for changes

- **Decision**: A background thread checks the open folder once a second with `os.stat`
  (modification time, inode, device; plus the entry names while the timestamp is younger than
  3 s, for file systems with coarse timestamps such as FAT). Changes are debounced to 500 ms and
  trigger a rescan that compares against the current item list. An unreadable folder is reported
  as unavailable and reported back once it is readable again.
- **Rationale**: Only one directory is watched, since subfolders are out of scope. Polling works
  the same on all three platforms, also on network shares where native change notification is
  unreliable, and a hanging drive only blocks the polling thread. A change shows up within about
  1.5 s.
- **Alternatives considered**: `QFileSystemWatcher` was the first choice, but adding a large
  directory takes ~20 ms inside a C++ call that keeps the GIL, which stalled the GUI thread even
  from another thread (found while fixing P4). `watchdog` is an extra dependency with no benefit for
  a single directory.

## R11. Testing strategy

- **Decision**:
  - pytest for the core (pairing, sessions, history, fingerprint matching, finalize planning and
    execution against a temporary trash stub).
  - pytest-qt for UI behaviour (key presses → state changes, zoom, dialog flows).
  - pytest-socket to fail any test that opens a network connection (constitution: no network).
  - A `tests/perf/` suite with simple timing assertions against the success criteria. It runs on
    demand and before releases.
  - CI on GitHub Actions with a Windows, macOS and Linux matrix.
- **Fixtures**:
  - Pairing and finalize tests use generated dummy files; only extensions and names matter.
  - Preview, metadata and fingerprint tests use synthetic RAW files generated at test time by
    `tests/helpers/raw_fixtures.py`: valid DNGs that LibRaw reads (including one with a small
    preview), CR3-shaped files with `CMT1`–`CMT3` boxes, and RAF headers with an EXIF JPEG.
    (Updated during implementation: Git LFS is not available, and generated files keep the
    suite offline, small and reproducible. Real camera samples can be added later as an
    optional, skipped-if-missing suite.)
  - Perf tests generate synthetic 24 MP JPEGs, with embedded-thumbnail DNG copies, into a
    temporary directory.
  - Fingerprint tests generate JPEGs with chosen EXIF values using Pillow.

## R12. Packaging and tooling

- **Decision**:
  - `pyproject.toml` with a `src/` layout.
  - ruff for linting and formatting, including the `banned-api` rule from R9.
  - mypy in strict mode for `laica/core`.
  - PyInstaller builds one-folder apps per platform. Release packaging is set up later; this
    feature only needs `python -m laica`.
- **Rationale**: These are standard and well documented, and PyInstaller supports PySide6, rawpy
  and Pillow on all three platforms.

## R13. Keyboard shortcuts across platforms

- **Decision**:
  - Single-letter and number keys (P, X, U, Z, 0–5, +, −, ?) are bound through one central action
    registry. Modifier combinations use `QKeySequence` standard keys where they exist (Open, Undo,
    Redo, Preferences), so Ctrl on Windows and Linux maps to Cmd on macOS.
  - Number keys accept both the main row and the numpad.
  - `+` also accepts `=`, so it works without Shift on US layouts.
  - Some keys act differently depending on the view. The registry routes them by the active view:
    − / + resize thumbnails in the gallery and zoom in the large view, and Shift+arrow keys
    extend the selection in the gallery and pan in the large view.
- **Rationale**: Meets FR-029 and constitution Principle VII with native behaviour on each OS.
  The full list is in [contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md).

## R14. Zoom levels and rendering

- **Decision**:
  - Zoom is expressed relative to the photo's full size (R3).
  - Available levels are computed per item: `fit` plus each of 50%, 75% and 100% that is larger
    than the fit scale. If fit is already at least 100% (a small image in a big window), only
    `fit` is offered.
  - Z switches between `fit` and 100%. − and + step through the available levels.
  - Zooming in from `fit` centres on the mouse pointer if it is over the image, otherwise on the
    image centre.
  - The view stores its position as a relative centre point (0–1 on each axis), so it carries
    over between items of different sizes (FR-010b).
  - The source image is the best available one (FR-010c). If it is smaller than the requested
    size it is scaled up, and a "preview resolution" notice is shown.
  - The image is painted with `QPainter` and smooth scaling of a `QImage` that is already decoded;
    no new decode is needed to change zoom (SC-002a).
- **Rationale**: Changing zoom only re-paints from memory, so it stays far below 100 ms. Using a
  relative position keeps burst comparison working even when the paired JPG and the RAW preview
  differ in size.
- **Alternatives considered**: `QGraphicsView` offers zoom and pan out of the box, but adds
  scene-graph overhead and makes it harder to keep the exact zoom levels the spec requires.

## R15. Optional full RAW processing for zoom

- **Decision**:
  - With "Process full RAW for zoom" on (FR-010d, off by default), and only when the zoom
    requested is larger than the best available preview, the RAW is processed by
    `rawpy.postprocess()`.
  - Settings: camera white balance, 8-bit output, the default AHD demosaic, and no automatic
    brightness change, so the result looks like the camera preview.
  - It runs in a dedicated single-worker `multiprocessing` process. Moving to another item, or
    leaving the large view, cancels it by terminating and restarting the worker. Waiting for it to
    finish would block the next request for 1–3 s.
  - Results are kept in memory for the current item and the last 2 items; nothing is written to
    disk.
  - Progress is shown as an indicator on the large view. When the result is ready, it replaces
    the preview without changing zoom or position.
- **Rationale**: LibRaw processing can run for seconds and is not guaranteed to release the GIL.
  A separate process keeps the GUI and the decode threads responsive, and can be cancelled hard.
  Leaving the setting off by default keeps CPU-only machines fast (constitution Principle V).
- **Alternatives considered**: Running it in the shared thread pool could stall preview decoding
  while processing. Half-size processing (`half_size=True`) is faster, but does not give true
  100%, which is the point of the setting.

## R16. Photo fingerprint and matching a moved folder

- **Decision**: Each item's fingerprint is a SHA-256 over this normalised tuple:
  `(make, model, body_serial or "", DateTimeOriginal, SubSecTimeOriginal or "",
  shutter_count or "")`.
  - If that tuple has no capture time, the fallback fingerprint is
    `("name", lower-cased base name, size of the largest image file)`, and the item is flagged
    `fingerprint_is_fallback`.
  - Within one folder, items with identical fingerprints (for example a high-speed burst without
    sub-seconds or count) are told apart by their lower-cased base name (FR-017a). When matching,
    an identical fingerprint is first paired with the same base name, then with any leftover in
    capture order.
- **Matching**:
  - When a folder with no stored session finishes its metadata pass, its fingerprints are looked
    up in the indexed `item.fingerprint` column of all other sessions.
  - A session is a candidate if the matched items reach at least 90% of the new folder's items
    (FR-017b). Fallback fingerprints count only if their size also matches.
  - Only the best candidate is offered: most matches first, then most recently updated.
  - The prompt is a banner that does not block culling, and shows the earlier path, the date and
    the number of matching photos.
  - "Restore" applies the earlier marks and ratings as one undoable change, only to matching
    items that the user has not marked or rated yet in this session, so nothing they just did is
    overwritten.
  - "Start fresh" records the decision for this folder, and the prompt is not shown again.
    Dismissing the banner without choosing means it is asked again next time.
- **Rationale**: Capture time with sub-seconds, together with the body serial number, is unique in
  practice and survives copying, renaming and drive-letter changes. Hashing keeps the index small.
  The fallback keeps matching working for files without EXIF, and requires the size to match to
  avoid false matches on reused names such as `IMG_0001`.
- **Alternatives considered**: Hashing whole files is the most exact, but reading every byte of
  1,000 RAWs takes minutes on a card reader and breaks the 3 s open budget. Matching by file
  names only is fooled by camera counter resets. Restoring automatically was rejected in the
  clarification.

## R17. Unticking files in the finalize overview

- **Decision**: The overview holds a mutable `RemovalSelection` (a set of unticked file names) in
  the UI. Each change rebuilds the immutable `RemovalPlan` through
  `plan_removal(session, unticked)`, which is pure and fast (well under 10 ms for 1,000 items).
  The plan applies the sidecar rules from the spec's edge cases:
  - a sidecar tied to a file (`IMG_0001.CR3.xmp`) follows that file's tick;
  - a shared sidecar (`IMG_0001.xmp`) is ticked only when all of the item's image files are
    ticked.
- **After execution**:
  - Items with no image files left are removed from the session.
  - Items with image files left have their file list and pair type updated, their mark reset to
    `NONE` and their rating kept (FR-024a).
  - Unticked state is not persisted; cancelling discards it.
- **Rationale**: Recomputing the plan keeps one place in charge of what will be removed, so the
  overview's totals and the files removed always agree (SC-006).
- **Alternatives considered**: Editing the plan in place would break its immutability and the
  link between confirmation and plan id (R9).
