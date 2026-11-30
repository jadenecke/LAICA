# Data Model: Help Menu, Gesture Zoom and Quality-of-Life Improvements

**Feature**: [spec.md](spec.md) · **Research**: [research.md](research.md)

This feature adds no database tables or columns. New persistent values are rows in the existing
`preference` table ([001 session-store contract](../001-core-culling-gallery/contracts/session-store.md)).
Everything else is in memory.

## ViewerState (changed, `core/models.py`)

The large view's state; carries over between items.

| Field | Type | Rule |
|-------|------|------|
| `scale` | `float \| None` | `None` = fit to window (follows resizes). Otherwise the scale relative to the photo's full size, with `fit_scale < scale ≤ MAX_SCALE` (2.0). Replaces `zoom: ZoomLevel`. |
| `center` | `tuple[float, float]` | Relative point (0–1 per axis) shown at the view centre; clamped so the image covers the view where it is larger than the view. Unchanged. |
| `source_is_full_resolution` | `bool` | Unchanged. |
| `develop_state` | `DevelopState` | Unchanged. |

- `ZoomLevel` is removed; the stops are the constant `ZOOM_STOPS = (0.5, 0.75, 1.0, 2.0)` plus fit.
- Transitions:
  - `zoom_by(factor, anchor)`: `scale' = clamp(effective_scale · factor, fit, 2.0)`;
    `scale' ≤ fit · 1.01` → `None`. The anchor's image point stays put (research H4).
  - `next_stop(+1 | −1)`: nearest stop beyond the current effective scale by more than 1 %,
    skipping stops ≤ fit; none left → unchanged (at the top) or `None` (going down).
  - `toggle()`: `None` → 1.0 (if 1.0 > fit, else unchanged); any scale → `None`.
  - `carry_over(new_fit)`: keep `scale` if `new_fit < scale ≤ 2.0`, else `None`; keep `center`.
- `zoomed` (used by prefetch and the full-RAW trigger of feature 001, FR-010d) means
  `scale is not None`. Full-RAW processing (when the setting is on) is additionally requested only
  when the shown scale needs more pixels than the preview has
  (`scale > preview_width / full_width`), and only 300 ms after the last zoom change, so a
  gesture does not start and cancel processing on every frame.

## ExposureInfo (new, `core/models.py`)

Read on demand for the information panel; not stored.

| Field | Type | Source tag (research H7) |
|-------|------|--------------------------|
| `camera` | `str \| None` | Make 0x010F + Model 0x0110 (feature 001 does not store them, so they are read here too) |
| `lens` | `str \| None` | LensModel 0xA434, fallback maker-note lens name |
| `focal_length_mm` | `float \| None` | FocalLength 0x920A |
| `f_number` | `float \| None` | FNumber 0x829D |
| `exposure_time_s` | `float \| None` | ExposureTime 0x829A |
| `iso` | `int \| None` | ISOSpeedRatings / PhotographicSensitivity 0x8827 |
| `exposure_bias_ev` | `float \| None` | ExposureBiasValue 0x9204 |

- Read from the item's primary metadata file (the same file `read_metadata` uses). Unreadable or
  malformed values become `None`; `read_exposure` never raises.
- Display formatting is a pure function `format_exposure(info) -> dict[str, str]` with "—" for
  `None` (spec US4 scenario 3).

## InfoPanelContent (UI view model, `ui/sidebar.py`)

Shown in the sidebar's Photo section for the large view's photo, or the gallery's current one.

| Field | Source |
|-------|--------|
| File name | primary file name of the item (`IMG_0001.CR3 + JPG` for pairs) |
| Capture time | `ItemMetadata.capture_time` (marked "file time" when `is_fallback`) |
| Camera | `ExposureInfo.camera` |
| Lens, focal length, aperture, shutter, ISO, exposure bias | `ExposureInfo` (shows "…" while loading) |
| Position | "n of m" in the current filtered, sorted order |
| Mark, rating | current decision |

## RecentFolders (new preference `recent.folders`)

JSON list, most recent first.

| Field | Type | Rule |
|-------|------|------|
| `path` | `str` | Absolute folder path as opened |
| `opened` | ISO 8601 `str` | Time the folder was last opened |

- At most 10 entries. Adding an existing folder (same `SessionStore.key`) moves it to the top.
- Invalid JSON or entries are ignored on read (the list is then rebuilt on the next open).
- "Remove from list" and "Clear list" rewrite the preference.

## Preferences (new keys in `preference`)

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `recent.folders` | JSON | `[]` | See above |
| `startup.reopen_last` | bool | `false` | Reopen the most recent folder at start (FR-025) |
| `view.sidebar` | bool | `true` | Information sidebar shown (replaced `loupe.info_panel`, the large view's overlay panel) |
| `view.chrome_hidden` | bool | `false` | Menu bar (Windows/Linux) and status bar hidden (FR-027) |

Full screen is not persisted (a start in full screen is surprising and on macOS opens a new
Space).

## ShortcutReferenceEntry (derived, not stored)

One row per registered `Action` with chords, per context it applies to.

| Field | Source |
|-------|--------|
| `title` | `Action.title` |
| `keys` | `Action.shortcut_label()` |
| `context` | each of `Action.contexts`, or "Everywhere" for global actions |
| `search_text` | title, group, labels, specs and bare key names, lower-cased (research H1) |

Actions without chords are omitted from the reference (they are menu-only, e.g. sort order).
