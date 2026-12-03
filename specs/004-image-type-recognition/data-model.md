# Data Model: Image Type Recognition

**Feature**: [spec.md](spec.md) · **Research**: [research.md](research.md)

Catalog schema version 2 → **3** (additive: new tables only; a v2 catalog upgrades in place, a
newer one opens read-only as before).

## ShotInfo (`core/models.py`, table `item_shot`)

What the camera recorded about how a photo was taken (research T2). One per item, read in the
metadata pass, cached while the item's files are unchanged.

| Field | Type | Rule |
|-------|------|------|
| `make`, `model`, `serial` | `str \| None` | Camera body; stacks never span bodies (FR-013) |
| `exposure_time` | `float \| None` | Seconds |
| `f_number` | `float \| None` | |
| `iso` | `int \| None` | |
| `exposure_bias` | `float \| None` | EV |
| `focal_length` | `float \| None` | mm |
| `focus_distance` | `float \| None` | metres, or a maker's focus position (relative); `None` if not recorded |
| `drive` | `SINGLE \| CONTINUOUS \| BRACKET \| UNKNOWN` | From the maker's drive / release / burst mode |
| `sequence` | `int \| None` | Position in the camera's burst / bracket (1-based) |
| `bracket_kind` | `AE \| ISO \| WB \| FILM \| DR \| FLASH \| APERTURE \| FOCUS \| PANORAMA \| PIXEL_SHIFT \| NONE \| UNKNOWN` | From the maker's bracket mode; `UNKNOWN` = flag only (the stack decides the kind from what changes); `PANORAMA` / `PIXEL_SHIFT` = sequences the camera marks as such (Canon stitch assist, OM panorama, Fujifilm pixel shift) |
| `bracket_value` | `float \| None` | Step or this frame's offset where recorded |
| `composite` | `NONE \| HDR \| MULTI \| PIXEL_SHIFT \| FOCUS_STACK \| LOW_LIGHT \| PANORAMA \| GENERAL` | In-camera result marking |
| `composite_frames` | `int \| None` | Frames used (Fujifilm 0x1151, EXIF 0xA461, Panasonic MergedImages, …) |
| `composite_mode` | `str \| None` | e.g. "light" (Fujifilm multiple exposure), "HDR 2 EV" |
| `film_mode` | `int \| None` | Film simulation / picture style (Fujifilm 0x1401); stepping → film bracket |
| `wb_bracket` | `int \| None` | White-balance bracket setting (Fujifilm 0x1102); present → WB bracket |
| `dynamic_range` | `int \| None` | Dynamic range % (Fujifilm 0x140B: 100 / 200 / 400); stepping → DR bracket |
| `evidence` | `tuple[str, ...]` | Human-readable markings used, e.g. "Fujifilm CompositeImageMode = HDR (3 frames)" |
| `signature`, `reader_version` | `str`, `int` | Invalidate on file change or reader update |

## ImageType (`core/imagetypes.py`, derived, not stored separately)

| Field | Type | Rule |
|-------|------|------|
| `kind` | `PLAIN \| COMPOSITE \| SEQUENCE_FRAME` | Plain includes bursts (FR-004, clarification Q3) |
| `subtype` | composite subtype or sequence kind | |
| `label` | `str` | Badge text: "HDR", "MULTI", "PIXEL", "STACK", "PANO", "±EV", "ISO", "WB", "FILM", "DR", "FOCUS" |
| `description` | `str` | Sidebar text, e.g. "In-camera HDR · 3 frames" |
| `from_camera` | `bool` | Camera marking vs. suggestion |

## Stack (`core/stacks.py`, tables `stack`, `stack_member`)

| Field | Type | Rule |
|-------|------|------|
| `id` | `str` (32 hex) | Recognised stacks: a hash of folder and member set (stable while it is unchanged); user stacks: UUID4 |
| `folder` | `str` | Folder key |
| `kind` | `EXPOSURE_BRACKET \| ISO_BRACKET \| WB_BRACKET \| FILM_BRACKET \| DR_BRACKET \| FLASH_BRACKET \| APERTURE_BRACKET \| FOCUS_BRACKET \| PIXEL_SHIFT \| PANORAMA \| COMPOSITE \| MIXED` | `MIXED` for user-made stacks of mixed kinds |
| `members` | `tuple[str, ...]` | Item keys in shooting order; ≥ 2; an item is in at most one stack |
| `cover` | `str` | A member; default by kind (result / 0 EV frame / middle frame); user-changeable (clarification) |
| `origin` | `CAMERA \| SUGGESTED \| CONFIRMED \| USER` | Recognition re-forms only CAMERA / SUGGESTED stacks; CONFIRMED / USER are kept (FR-011) |
| `open` | `bool` | In memory only: collapsed (default) or opened in the gallery |

Derived: `expected_frames` (camera's planned count, for "incomplete"), `counts` (kept / rejected /
unmarked), `label` / `description` like ImageType.

Invariants: members share one camera body (FR-013); all members are in one group (FR-012).

Transitions (each one `StackChange`, shared undo history):
- `confirm(s)`: SUGGESTED → CONFIRMED.
- `create(keys)` / `merge(stacks)`: one USER stack of the selected items / stacks (`T`).
- `remove(keys)`: members leave; a stack left with < 2 members is dissolved; origin → USER.
- `dissolve(s)`: stack removed; for SUGGESTED / CAMERA stacks the member set is recorded in
  `stack_dismissed` so it is not suggested again (FR-017).
- `set_cover(s, key)`: cover changes; origin → USER if it was CAMERA / SUGGESTED.

## StackChange (`core/models.py`)

Like `GroupingChange`: `before` / `after` stack records and a `label` ("Confirm stack",
"Make stack", "Take out of stack", "Dissolve stack", "Set cover"); undo restores `before`.

## PanoPair (table `pano_pair`)

Cached phase-correlation result for two neighbouring items: `a`, `b`, `signature_a`,
`signature_b`, `dx`, `dy` (fractions of the frame), `peak` (correlation strength).

## Decisions on stacks (feature 001 Item.mark / rating)

Marks and ratings stay per item. A decision on a **closed** stack's tile is applied to all members
as one `DecisionChange` (clarification Q1, FR-010); inside an open stack to the selected frames.

## Export (feature 003 ExportPlan)

`ExportEntry` gains `stack_folder: str | None`: the sub-folder (inside the group folder) for
members of a stack with ≥ 2 kept frames ([contracts/export-layout.md](contracts/export-layout.md)).

## Preferences (new keys)

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `view.type_badges` | bool | `true` | Show type badges on thumbnails |
