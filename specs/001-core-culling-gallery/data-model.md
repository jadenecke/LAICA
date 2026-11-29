# Data Model: Core Culling Gallery

**Feature**: [spec.md](spec.md) | **Research**: [research.md](research.md)

There are two layers:
- In-memory domain objects in `laica.core.models`, plain Python with no Qt.
- The persisted session store, SQLite (research R8). The store schema is in
  [contracts/session-store.md](contracts/session-store.md).

## Enumerations

| Enum | Values | Notes |
|------|--------|-------|
| `FileRole` | `JPEG`, `RAW`, `SIDECAR` | Assigned from the file extension (see Formats below) |
| `PairType` | `JPEG_RAW`, `RAW_ONLY`, `JPEG_ONLY` | Derived from the item's files (FR-003) |
| `Mark` | `NONE`, `KEEP`, `REJECT` | User decision (FR-011) |
| `SortOrder` | `CAPTURE_TIME`, `FILE_NAME` | FR-005; default `CAPTURE_TIME` |
| `PreviewState` | `PENDING`, `READY`, `NO_PREVIEW`, `ERROR` | Per item, for placeholder and error display |
| `ZoomLevel` | `FIT`, `Z50`, `Z75`, `Z100` | Large view (FR-010a); available levels are computed per item (research R14) |
| `RestoreDecision` | `NONE`, `RESTORED`, `DECLINED` | Per folder session (FR-017b/c) |

## Entities

### FolderSession

One opened folder and its culling state.

| Field | Type | Rules |
|-------|------|-------|
| `folder_path` | absolute, normalised path | Primary key. Case-folded on case-insensitive filesystems |
| `sort_order` | `SortOrder` | Persisted; default `CAPTURE_TIME` |
| `last_selected_key` | item key or null | Restored on reopen |
| `restore_decision` | `RestoreDecision` | Default `NONE`. `DECLINED` stops the restore prompt for this folder (FR-017c) |
| `restored_from` | folder path or null | The earlier session that marks were restored from, kept for information |
| `items` | ordered list of `Item` | Ordered by `sort_order`, ties broken by `base_key` |
| `opened_at` / `updated_at` | timestamps | Housekeeping |

### Item

One exposure as shown in the gallery. A culling decision applies to the whole item (FR-013).

| Field | Type | Rules |
|-------|------|-------|
| `base_key` | string | Base name without extension, lower-cased. Unique within a folder |
| `display_name` | string | Base name in its original case, taken from the first JPEG, else the first RAW |
| `files` | list of `ImageFile` | At least one JPEG or RAW. Sidecars are attached but never make up an item on their own |
| `pair_type` | `PairType` | Derived: has JPEG and RAW → `JPEG_RAW`; RAW only → `RAW_ONLY`; JPEG only → `JPEG_ONLY`. Re-derived after a partial finalize (FR-024a) |
| `capture_time` | datetime or null | From EXIF (research R5); file modification time as a fallback |
| `capture_time_is_fallback` | bool | True if the modification time was used |
| `orientation` | EXIF orientation 1–8 | Applied when displaying the image |
| `full_width` / `full_height` | int or null | Full photo size after orientation (research R3); zoom levels are relative to it |
| `fingerprint` | hex string | SHA-256 of the EXIF identity tuple (research R16, FR-017a) |
| `fingerprint_is_fallback` | bool | True if built from base name + size because EXIF was missing |
| `mark` | `Mark` | Default `NONE` |
| `rating` | int 0–5 | Default 0 (no stars). Independent of `mark` (FR-012) |
| `preview_source` | reference to an `ImageFile` | The paired JPEG if there is one, else the RAW's embedded preview |
| `preview_state` | `PreviewState` | Not persisted |

**Validation**:
- `rating` must be in 0..5. `mark` must be a `Mark` value.
- Changing `mark` never changes `rating`, and the other way round.
- If several JPEGs or RAWs share a base key (spec edge case), all are attached to the same item.
  The preview source is picked in this order: JPEG (alphabetically first), then RAW
  (alphabetically first).
- `fingerprint` need not be unique within a folder; duplicates are told apart by `base_key` when
  matching (research R16).

### ImageFile

One file on disk that belongs to an item.

| Field | Type | Rules |
|-------|------|-------|
| `name` | string | File name only, original case |
| `role` | `FileRole` | From the extension |
| `size_bytes` | int | Read when the folder is scanned; refreshed on rescan |
| `mtime_ns` | int | Read when the folder is scanned; used to detect changes before finalize (research R9) |
| `sidecar_of` | file name or null | Sidecars only: the image file a sidecar such as `IMG_0001.CR3.xmp` is tied to. Null for a shared sidecar such as `IMG_0001.xmp` |

**Sidecar matching**: An `.xmp` file is attached to the item whose base key equals either
- its base name (`IMG_0001.xmp`; shared, `sidecar_of = null`), or
- its base name with the image extension removed (`IMG_0001.CR3.xmp`; `sidecar_of =
  IMG_0001.CR3`).

### ViewerState (in memory, not persisted)

The large view's state; it carries over between items (FR-010b).

| Field | Type | Rules |
|-------|------|-------|
| `zoom` | `ZoomLevel` | Default `FIT`. If the level is not available for the new item, the nearest available lower level is used |
| `center` | (x, y), each 0–1 | Relative centre of the visible area; ignored at `FIT` |
| `source_is_full_resolution` | bool | False → show the "preview resolution" notice (FR-010c) |
| `develop_state` | `IDLE`, `RUNNING`, `READY`, `FAILED` | Full RAW processing for the current item (FR-010d) |

### Settings (persisted preferences)

| Key | Type | Default |
|-----|------|---------|
| `thumbnail_size` | int px, 96–512 | 192 |
| `auto_advance` | bool | true |
| `full_raw_zoom` | bool | **false** (FR-010d) |

### Decision history (in memory only)

The ordered undo and redo stacks of `DecisionChange` entries (FR-015).

| Field | Type | Rules |
|-------|------|-------|
| `item_keys` | list of base keys | One change can cover several selected items (spec US2 scenario 7) or all restored items |
| `kind` | `mark`, `rating` or `restore` | `restore` holds both mark and rating per item (FR-017c) |
| `before` | map base_key → previous value(s) | |
| `after` | value, or map base_key → value(s) for `restore` | Same new value for all items, except for `restore` |

- A new change clears the redo stack.
- Undo and redo write through to the session store just like a normal change.
- History is limited to the current session and capped at 1,000 entries.
  Marks persist across sessions; history does not.
- Undoing a `restore` also sets `restore_decision` back to `NONE`.

### SessionMatch (result of moved-folder detection)

| Field | Type | Rules |
|-------|------|-------|
| `source_folder` | path | Path of the earlier session |
| `source_updated_at` | timestamp | Shown in the prompt |
| `matched` | map new base_key → source base_key | Built by the pairing rules in research R16 |
| `match_ratio` | float | `len(matched) / items in the new folder`; must be ≥ 0.90 to be offered |

### RemovalSelection (in the UI, mutable, not persisted)

| Field | Type | Rules |
|-------|------|-------|
| `unticked` | set of file names | Starts empty: every file of every rejected item is ticked (FR-013). Discarded on cancel |

### RemovalPlan (immutable)

Built by `plan_removal(session, unticked)` when finalize opens, and rebuilt every time the
selection changes (FR-022, FR-024, research R17).

| Field | Type | Rules |
|-------|------|-------|
| `id` | string | New for every rebuild; confirmation is tied to it |
| `folder_path` | path | |
| `entries` | list of `RemovalEntry` | One per item with `mark == REJECT` that still has at least one ticked image file |
| `RemovalEntry.item_key` / `display_name` | | |
| `RemovalEntry.remove` | list of `ImageFile` snapshots | Ticked files, plus sidecars as decided by the sidecar rules |
| `RemovalEntry.keep` | list of `ImageFile` snapshots | Unticked files, plus sidecars that stay; shown in the overview |
| `RemovalEntry.partial` | bool | True if `keep` contains an image file |
| `item_count` / `file_count` / `total_bytes` | ints | Derived from `remove` only |
| `unmarked_count` | int | Items with `mark == NONE`, shown as "will stay in place" (FR-023) |
| `created_at` | timestamp | |

**Sidecar rules (applied in `plan_removal`)**:
- A sidecar with `sidecar_of = F` is removed if and only if `F` is ticked and the sidecar itself
  is not unticked.
- A shared sidecar is removed only if every image file of the item is ticked and the sidecar
  itself is not unticked.
- A rejected item whose image files are all unticked is left out of `entries`. The UI then sets
  its mark to `NONE` as an undoable change (FR-024).

### RemovalResult

| Field | Type | Rules |
|-------|------|-------|
| `trashed` | list of paths | |
| `deleted_permanently` | list of paths | Only after the second confirmation (FR-026) |
| `failed` | list of (`path`, `reason`) | Reasons: `missing`, `changed_since_plan`, `permission_denied`, `locked`, `no_trash_declined`, `other` |

**Applying the result to the session**:
- An item with no image files left on disk is removed from the session.
- An item with image files left (a partial entry, or failures) stays. Its file list and pair type
  are refreshed and its rating is kept (FR-024a).
  - Partial entry: the mark is reset to `NONE`.
  - Entry with failed files and nothing deliberately kept: the mark stays `REJECT`, so the user
    can retry (FR-027).

## Formats

| Role | Extensions (case-insensitive) |
|------|-------------------------------|
| JPEG | `.jpg`, `.jpeg` |
| RAW | `.cr2`, `.cr3`, `.nef`, `.nrw`, `.arw`, `.srf`, `.sr2`, `.raf`, `.orf`, `.rw2`, `.pef`, `.dng` |
| SIDECAR | `.xmp` |

All other files are ignored and never removed (spec edge case).

## State transitions

### Mark (per item)

```text
NONE ──P──▶ KEEP        KEEP ──X──▶ REJECT        any ──U──▶ NONE
NONE ──X──▶ REJECT      REJECT ──P──▶ KEEP
```

- Every transition is reversible with undo, and none of them touches the files on disk (FR-016).
- An item can also go from `REJECT` to `NONE` when the user takes it out of the finalize overview,
  or unticks all of its image files (FR-024), or when finalize removed only part of it (FR-024a).

### Zoom (large view)

```text
FIT ◀──Z──▶ Z100
FIT ──+──▶ next larger available level ──+──▶ … ──+──▶ Z100
Z100 ──−──▶ next smaller available level ──−──▶ … ──−──▶ FIT
next/previous item: keep zoom + center (clamp to the levels available for the new item)
```

### Moved-folder restore

```text
Open folder (no stored session) ──metadata pass done──▶ find best SessionMatch
  no match ≥ 90% ──▶ normal session
  match ──▶ Banner shown (culling continues)
Banner ──Restore──▶ apply marks/ratings to matched, still-untouched items (one undoable change);
                    restore_decision = RESTORED
Banner ──Start fresh──▶ restore_decision = DECLINED (never asked again for this folder)
Banner ──dismiss──▶ restore_decision stays NONE (asked again on next open)
```

### Finalize flow

```text
Idle ──open finalize──▶ Overview(plan, unticked = ∅)
Overview ──tick/untick file──▶ Overview(new plan)
Overview ──take item out (or untick all its image files)──▶ Overview(new plan)   [mark → NONE, undoable]
Overview ──cancel──▶ Idle                                [no change on disk; unticked discarded]
Overview ──confirm──▶ Executing ──▶ Result
Executing ──trash unavailable for file(s)──▶ PermanentDeleteConfirm
PermanentDeleteConfirm ──confirm──▶ Executing (permanent delete for those files)
PermanentDeleteConfirm ──decline──▶ Result (those files failed: no_trash_declined)
Result ──close──▶ Idle (session updated per "Applying the result")
```
