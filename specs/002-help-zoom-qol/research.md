# Research: Help Menu, Gesture Zoom and Quality-of-Life Improvements

**Feature**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

This feature builds on feature 001 and keeps its stack (Python 3.12, PySide6 6.12, Qt Widgets).
Research numbers continue from feature 001's
[research.md](../001-core-culling-gallery/research.md) (R1–R17) with an `H` prefix for this
feature.

## H1. Shortcut reference window and keyboard focus

- **Decision**:
  - A non-modal top-level window (`ShortcutReference`), one per main window, created on first use
    and reused. It holds a search field and a list grouped by context, built from the
    `ActionRegistry` every time it is shown or the active context changes (FR-005).
  - Groups: the active contexts first, in the order `context_provider()` returns them, then the
    other contexts, then "Everywhere" (global actions).
  - Search matches case-insensitively on the action title, its group, and every spelling of its
    keys: the display label (`⌘⇧Z`, `Ctrl+Shift+Z`), the spec (`Mod+Shift+Z`) and the bare key
    name (`Z`, `Esc`, `?`). A single typed character matches only key names exactly (so "Z" does
    not list every action whose title contains a z), longer text matches titles and keys as
    substrings.
  - The registry's application-wide event filter used to dispatch every key press. It is now
    installed on the native windows (`QWindow`) of the main window and its modal dialogs
    (finalize, settings) via `ActionRegistry.attach`, and it never acts when the focus widget is a
    text input (`QLineEdit`, `QTextEdit`, `QPlainTextEdit`, `QAbstractSpinBox`). Key presses reach
    the native window before the focused widget, so the registry still sees them first. The
    reference window therefore receives normal typing, and Escape closes it (FR-004).
  - *Implementation note*: the application-wide filter also caused a rare crash (about 1 in 8
    full test runs before this feature): PySide builds a Python wrapper for every object whose
    events pass the filter, including objects that are being destroyed. A second rare crash came
    from Python's garbage collector running on worker threads while the GUI thread destroyed Qt
    objects; `ui/gc_guard.py` now runs collection on the GUI thread only, with the usual
    thresholds. Tests send keys to the native window (`tests/ui/conftest.py::send_key`), as the
    system does.
  - The "?" / F1 sheet stays as it is (a quick look, any key closes it) and gains a footer line
    "Full list and search: Help ▸ Keyboard Shortcuts (Mod+/)" (FR-008).
- **Rationale**: Reusing the registry means the reference can never drift from the real bindings
  (SC-002). Scoping the event filter fixes a latent bug: any future text field would otherwise
  turn typing into culling decisions.
- **Alternatives considered**:
  - Making the existing overlay searchable: it covers the photos and closes on the next key, so
    it cannot stay open while culling (US1 scenario 4).
  - A dock widget inside the main window: it shrinks the photo area (Principle IX), and on macOS a
    separate window can sit on a second screen.

## H2. Shortcut for the reference, quick start and about

- **Decision**: Mod+/ opens the shortcut reference (a common "show shortcuts" binding, free in
  every context). Shift+F1 opens Quick Start. About has no direct key; like every menu entry it is
  reachable with the keyboard through the menu bar (Alt+H on Windows and Linux, Ctrl+F2 then H on
  macOS). On macOS, Qt moves "About LAICA" to the application menu automatically (`AboutRole`).
  `/` is matched by the physical key (US `/`, DE `Shift+7`) the same way digits are matched today
  (R13): the chord normaliser maps `Qt.Key_Slash` and, with Mod held, the key that produces `/` or
  `?` on the layout.
- **Rationale**: About is opened once; a dedicated key would add noise to the reference. See the
  Complexity Tracking note in [plan.md](plan.md) for FR-029.
- **Alternatives considered**: F1 for the reference (already the quick sheet), Mod+? (needs Shift
  on most layouts and collides with the existing `?` binding when Shift is dropped).

## H3. Quick Start and About content

- **Decision**:
  - Quick Start is a single scrollable page (`QTextBrowser`, links disabled) generated from a
    short template in `src/laica/ui/help_content.py`. Every key in it is filled in from the
    registry by action id (`{key:cull.keep}`), so the guide follows the real bindings. A test
    fails if the template refers to an unknown action id.
  - About shows the app name, version (`importlib.metadata.version("laica")`), the line "LAICA
    works entirely on this computer. No photos, metadata or usage data leave it.", and a table of
    bundled components with their versions and licence identifiers. The licence list is a static
    table in `help_content.py` (PySide6/Qt: LGPL-3.0; rawpy: MIT; LibRaw: LGPL-2.1 or CDDL-1.0;
    Pillow: MIT-CMU; exifread: BSD-3-Clause; send2trash: BSD-3-Clause; platformdirs: MIT;
    Python: PSF-2.0); versions are read with `importlib.metadata` at runtime. Nothing contacts the
    network (FR-007).
- **Rationale**: Package metadata does not carry reliable licence fields (rawpy has none), so a
  reviewed static table is more accurate. Keys filled from the registry keep the guide honest.
- **Alternatives considered**: Bundling HTML help files or opening a web page (Principle I: must
  work offline; a browser hop is slower).

## H4. Continuous zoom model

- **Decision**:
  - The large view's zoom becomes a continuous scale. `ViewerState.zoom` (the `ZoomLevel` enum)
    is replaced by `ViewerState.scale: float | None`, where `None` means "fit to window" (it
    follows window resizes) and a float is the scale relative to the photo's full size.
  - `MAX_SCALE = 2.0` (200 %, clarification Q2). The minimum is the fit scale; zooming out below
    fit returns to `None` (fit).
  - Stops for the keys: fit, 0.5, 0.75, 1.0, 2.0. "+" goes to the smallest stop larger than the
    current scale by more than 1 %, "−" to the largest stop smaller by more than 1 %, skipping
    stops at or below fit (FR-016). Z toggles fit ↔ 1.0 as today, double-click too.
  - A gesture or wheel zoom multiplies the scale by a factor and clamps it to
    `[fit, MAX_SCALE]`; reaching fit (within 1 %) snaps to `None`. Clamping does not bounce.
  - Anchor: the image point under the anchor position stays under it. With the centre kept as a
    relative point (R14), the new centre is
    `c' = a + (c − a) · s / s'` in full-image coordinates, where `a` is the anchor's image
    point, converted to relative coordinates and clamped (SC-003: ≤ 2 px drift away from edges).
  - Carry-over to the next photo (FR-017): keep the scale if it is above the new photo's fit
    scale and at most 200 %, otherwise fit; keep the relative centre.
  - The pure functions live in `core/zoom.py` (no Qt): `fit_scale`, `clamp_scale`,
    `zoom_by(state, factor, anchor_rel, full, viewport)`, `next_stop`, `toggle`, `carry_over`.
- **Rationale**: One scalar covers keys, gestures and wheel uniformly, and keeps the existing
  tested behaviour (stops, toggle, carry-over) as special cases. Keeping `None` for fit preserves
  "fit follows the window" on resize.
- **Alternatives considered**: Keeping the enum and adding a `CUSTOM` member plus a float: two
  sources of truth for the same thing.

## H5. Telling trackpad gestures from mouse wheels

- **Decision**: In the large view (`LoupeView`):
  - `QNativeGestureEvent` with `ZoomNativeGesture` (macOS; Linux X11 with XInput 2.4 and Wayland
    pointer-gestures) → `zoom_by(1 + value)`, anchored at the event position.
  - `QWheelEvent` is classified as **trackpad scroll** if any of these hold:
    `event.pointingDevice().type() == QInputDevice.DeviceType.TouchPad`, `event.phase()` is not
    `NoScrollPhase`, or `pixelDelta()` is non-zero. Otherwise it is a **mouse wheel**.
  - Mouse wheel (with or without Ctrl/Cmd): `zoom_by(2 ** (angleDelta.y / 120 / 4))`, i.e.
    about ×1.19 per 15° notch, proportional for high-resolution wheels (FR-011).
  - Trackpad scroll with Ctrl/Cmd: `zoom_by(2 ** (pixelDelta.y / 400))` (proportional, FR-011).
    On Windows a precision-touchpad pinch arrives as Ctrl+wheel, so it zooms through this path
    too.
  - Trackpad scroll without modifier: pan by `pixelDelta` (or `angleDelta / 120 × 40 px` if no
    pixel delta) when zoomed in, ignored at fit (US2 scenario 4). Momentum (`ScrollMomentum`)
    phases pan as well, which gives the native "flick" feel.
  - If nothing identifies the input as a trackpad, it is treated as a mouse wheel (FR-012).
    Apple's Magic Mouse reports phases and pixel deltas, so it pans; this matches how it scrolls
    elsewhere on macOS and is noted in the quickstart.
- **Gallery**: `GalleryList` handles `ZoomNativeGesture` and Ctrl/Cmd+wheel (both device kinds)
  by scaling the thumbnail size by the same factors, clamped to 96–512 px. Plain wheel and
  trackpad scroll keep Qt's normal scrolling (FR-018).
- **Rationale**: Qt 6 exposes the device type, scroll phases and pixel deltas on all three
  platforms; together they classify the common devices correctly. The fallback is the user's
  chosen default (wheel = zoom).
- **Alternatives considered**: `QPinchGesture` via `grabGesture`: it is built for touch screens,
  is unreliable for trackpads on macOS, and needs extra setup on each platform.

## H6. Smooth rendering while zooming

- **Decision**:
  - Gesture and wheel updates are coalesced: each event updates the target state, and one repaint
    is scheduled (`update()`), so Qt merges bursts into one paint per frame.
  - While a gesture is active (and for 150 ms after the last zoom event) the image is painted
    with `SmoothPixmapTransform` off; a single-shot timer then repaints once with smooth scaling.
    Only the visible source rectangle is drawn (as today), so a frame costs roughly the visible
    pixels, not the 24 MP image.
  - The zoom percentage is drawn as a rounded label in the view (reusing `_note`) while it
    changes and for 1 s afterwards (FR-015).
  - Gallery resizing by gesture: the thumbnail size is updated at most once per 16 ms; the list
    relayout (`doItemsLayout`) is cheap with uniform item sizes. The size is saved by the existing
    debounced view-state timer.
- **Rationale**: Fast transform for intermediate frames keeps each update well under the 100 ms
  budget (SC-003, P5); the final smooth repaint keeps quality for judging focus.
- **Verification**: A perf test sends 30 synthetic zoom steps to a 24 MP photo and checks the
  95th percentile paint time (≤ 100 ms) and the anchor drift (≤ 2 px).

## H7. Photo information panel (exposure data)

- **Decision**:
  - New `ExposureInfo` (lens, focal length, aperture, shutter speed, ISO, exposure compensation)
    read on demand by `core.metadata.read_exposure(item, folder)`, using the same readers as
    `read_metadata` (exifread for JPEG/TIFF RAWs, the CR3 CMT boxes, the RAF embedded JPEG).
    Tags: `LensModel` 0xA434 (fallback `LensMake`+model, Canon maker-note lens name),
    `FocalLength` 0x920A, `FNumber` 0x829D, `ExposureTime` 0x829A, `ISOSpeedRatings` 0x8827
    (fallback `PhotographicSensitivity`), `ExposureBiasValue` 0x9204.
  - It is **not** read during folder load and **not** stored in the session database: the panel
    asks for it when an item is shown, through a low-cost `info` job on the existing
    `JobScheduler` (run in `decode_pool`, per CLAUDE.md), and the large view's neighbour prefetch
    also requests the next and previous items. Results are kept in an in-memory LRU of 2,000
    entries.
  - Capture time, camera (make + model), mark and rating come from data already loaded. Position
    is "n of m" within the current filtered order.
  - Formatting (pure, in `core`): `1/250 s`, `0.6 s`, `2.5"` style for ≥ 1 s; `f/2.8`; `50 mm`;
    `ISO 400`; `+0.7 EV`. Missing values show "—".
  - The panel is painted inside `LoupeView` (bottom-left corner, semi-transparent), toggled with
    `I`; its state is a preference (`loupe.info_panel`).
- **Rationale**: Reading 6 extra tags for 1,000 files at load time would add work to the load
  that P4 just brought under budget, and would need a schema change. A header read for one item
  takes a few milliseconds and the prefetch hides it.
- **Alternatives considered**: Extending `ItemMetadata` and the `item` table (load cost, schema
  migration); reading synchronously on the GUI thread (forbidden: I/O on the GUI thread).

## H8. Jump to the next undecided photo

- **Decision**: A pure function `core.navigation.find_unmarked(marks, start, direction)` takes the
  marks in the current (filtered, sorted) order and returns the index of the next item with
  `Mark.NONE`, wrapping around, or `None`. The GUI builds the mark list from the filter proxy.
  Keys: `N` (next) and `Shift+N` (previous), contexts G and L. In the gallery the selection moves
  and scrolls; in the large view the shown item changes with zoom carried over, like →/←. When
  nothing is left, the status message "No unmarked photos left" is shown (FR-021).
- **Rationale**: 1,000 marks are scanned in well under a millisecond; a pure function is easy to
  test for wrap-around and filters.

## H9. Recent folders and reopen on start

- **Decision**:
  - Stored as one preference `recent.folders`: a JSON list of `{"path": str, "opened": ISO
    time}`, most recent first, at most 10, de-duplicated by the session store's folder key (case
    and separators normalised per platform, as `SessionStore.key`). Updated when a folder opens
    successfully.
  - File ▸ Open Recent lists them (display: folder name, with the parent path as tooltip and
    dimmed text), plus "Clear list". The menu is built when it is shown and never touches the
    disk (slow network drives, edge case).
  - Choosing an entry checks availability on a worker thread; if missing, a dialog offers
    "Remove from list" / "Keep" (FR-024).
  - `Mod+Shift+O` opens the Open Recent menu as a popup at the window centre, so it is fully
    keyboard reachable (arrow keys + Enter).
  - Setting `startup.reopen_last` (default off) in the settings screen. At start, if no folder was
    given on the command line, the first recent folder opens; if it is unavailable, the empty
    page shows "Last folder not available: <path>" (US5 scenario 3).
- **Rationale**: The preference table already exists; no schema change.

## H10. Full screen and hidden chrome

- **Decision**:
  - Full screen: `F` (G, L), plus the platform convention as a second chord: `Ctrl+Cmd+F` on
    macOS and `F11` on Windows/Linux. Toggles `showFullScreen()` and restores the previous state
    (`showMaximized()` or `showNormal()` with the saved geometry). Full screen uses the screen the
    window is on (Qt default).
  - Hide chrome: `Tab` (G, L) toggles the status bar and, on Windows and Linux, the menu bar
    (`menuBar().setVisible`). On macOS the global menu bar cannot be hidden except in full
    screen, which macOS handles itself. The state is a preference (`view.chrome_hidden`).
  - `Tab` is currently used by Qt for focus traversal; the registry claims it in contexts G and L
    through `ShortcutOverride` (as it already does for other keys), so focus does not move.
    Dialogs (finalize, settings) keep normal Tab behaviour because they are other contexts.
  - Feedback while chrome is hidden: status messages go through one `MainWindow.notify(text)`
    method; when the status bar is hidden it shows a small toast (rounded label, top centre of
    the photo area, fades after 1.5 s) instead (FR-027).
- **Rationale**: `F` and `Tab` match established culling tools and are free in G/L. Keeping the
  OS-standard chords makes full screen discoverable for users who already know them.

## H11. Show in file manager and copy path

- **Decision**: New `platform/reveal.py` with `reveal(path)`:
  - macOS: `QProcess.startDetached("open", ["-R", path])`.
  - Windows: `QProcess.startDetached("explorer.exe", ["/select,", path])`.
  - Linux: D-Bus `org.freedesktop.FileManager1.ShowItems([file_uri], "")` via `QtDBus`
    (supported by Nautilus, Dolphin, Nemo, Caja, Thunar); if the call fails, open the parent
    folder with `QDesktopServices.openUrl` (no selection).
  - Path chosen: the JPG of a pair, else the single file (US7 scenario 2). Copy path puts the
    native absolute path on the clipboard (`QGuiApplication.clipboard().setText`).
  - Keys: `Mod+Shift+F` (show in file manager) and `Mod+Shift+C` (copy path), contexts G and L.
    Menu labels are platform-specific: "Show in Finder" / "Show in Explorer" / "Show in File
    Manager".
  - These calls start a process or send a D-Bus message and return at once; nothing waits on the
    GUI thread. None of them touch the network or change files (FR-030); the ruff ban on file
    removal is unaffected.
- **Rationale**: Each platform's documented way to reveal a file; the D-Bus interface is the
  freedesktop standard.

## H12. Empty window hint

- **Decision**: The empty page text becomes "Open a folder to start culling", then a line with
  the open key (`⌘O` / `Ctrl+O`) and "or drop a folder here", then "Keyboard shortcuts: ? ·
  Help ▸ Keyboard Shortcuts (⌘/)", with labels taken from the registry (FR-009). If
  `startup.reopen_last` failed, the note from H9 is added.

## H13. Testing approach

- **Decision**:
  - Unit (no Qt): `core/zoom.py` (clamp, stops, anchor maths, carry-over), `core/navigation.py`,
    exposure formatting and `read_exposure` on the synthetic RAW fixtures (extended to write the
    exposure tags), recent-folder list logic.
  - UI (pytest-qt, offscreen): synthesised `QWheelEvent` (mouse: angle delta only; trackpad:
    pixel delta and `ScrollUpdate` phase) and `QNativeGestureEvent` objects sent to `LoupeView`
    and `GalleryList`; shortcut reference search and focus handling (typing "p" in the search
    field must not mark a photo); help content keys resolve; info panel toggle and persistence;
    full screen and chrome toggles; reveal/copy with the platform launcher patched.
  - The shortcut contract test (`tests/ui/test_shortcut_contract.py`) is extended with every new
    row of [contracts/keyboard-shortcuts.md](contracts/keyboard-shortcuts.md).
  - Perf: H6 zoom test; P1–P7 re-run (SC-007).
  - Real trackpads and mice cannot be simulated faithfully; the quickstart lists manual checks per
    platform.
