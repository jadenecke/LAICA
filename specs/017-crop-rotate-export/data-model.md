# Data model: feature 017

## PhotoEdit (core/models.py, frozen)

| Field | Type | Rules |
|-------|------|-------|
| `turns` | int | 0–3 quarter turns clockwise, added on top of the EXIF orientation |
| `crop` | `CropRect \| None` | None = whole picture |

`PhotoEdit()` (turns 0, no crop) is "no edit" and is not stored.

## CropRect (frozen)

| Field | Type | Rules |
|-------|------|-------|
| `x`, `y` | float | 0 ≤ x < 1, 0 ≤ y < 1, fractions of the displayed picture's width / height |
| `w`, `h` | float | > 0; x + w ≤ 1, y + h ≤ 1; short side ≥ 32 px of the full image (checked when applied) |

Displayed picture = stored image + EXIF orientation + `turns`.

## Item (addition)

| Field | Type | Rules |
|-------|------|-------|
| `edit` | `PhotoEdit` | default `PhotoEdit()`; loaded from `item_edit` |

## EditChange (undo history)

| Field | Type | Rules |
|-------|------|-------|
| `edits` | `Mapping[str, tuple[PhotoEdit, PhotoEdit]]` | key → (before, after); one undo step |

## Catalog table `item_edit` (additive, SCHEMA_VERSION stays 7)

```sql
CREATE TABLE IF NOT EXISTS item_edit (
  folder_path TEXT NOT NULL, base_key TEXT NOT NULL,
  turns INTEGER NOT NULL DEFAULT 0,
  cx REAL, cy REAL, cw REAL, ch REAL,       -- NULL = no crop
  PRIMARY KEY (folder_path, base_key),
  FOREIGN KEY (folder_path) REFERENCES folder_session(folder_path) ON DELETE CASCADE)
```

Rows with no edit are deleted (store-internal row removal, not a file removal). Anonymous datasets
hold it like every catalog table; `anonymous.set_folder` re-keys it (add to its table list).

## ExportExtra (core/export.py, frozen)

| Field | Type | Rules |
|-------|------|-------|
| `kind` | `"jpg" \| "xmp"` | `jpg` only for photos with a JPEG |
| `name` | str | JPG: `<stem of the exported JPEG name>_crop.jpg`, clash suffix like images; XMP: `<stem of the exported RAW name>.xmp` |
| `estimated_bytes` | int | JPG: the JPEG's size × the crop's share of its pixels × 1.3 + 64 KB; XMP ~2 KB |

`ExportEntry` gains `extras: tuple[ExportExtra, ...]`, `edit: PhotoEdit`, `notes: tuple[str, ...]`
(e.g. "sidecar skipped: name taken"). `PhotoResult` gains `extra_errors: tuple[str, ...]`.
`ExportPlan` gains `flat: bool`; with flat, `folders` has one `ExportFolder(name="")`.

## Preferences

| Key | Default | Meaning |
|-----|---------|---------|
| `finish.flat` | `false` | export all into one folder |
| `compare.grid` | `4` | photos per comparison page (1, 2, 4, 6, 9, 12, 16) |

## Analysis exclusion (runtime only)

`analysis_excluded()` = { k ∈ `duplicates.copy_of` | state(k) is not DISMISSED with COPY } when
duplicate detection is on, else ∅. Recomputed on `copy_of` change, suggestion change and setting
change; a shrink re-runs `start_analyses()`.
