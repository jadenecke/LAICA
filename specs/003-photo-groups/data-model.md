# Data Model: Photo Groups, Best-of-Group Comparison and Grouped Export

**Feature**: [spec.md](spec.md) · **Research**: [research.md](research.md)

The catalog schema moves from version 1 to **2** (additive: new tables only; a version-1 catalog
is upgraded in place, a newer one still opens read-only as in feature 001).

## Group (`core/models.py`, table `photo_group`)

| Field | Type | Rule |
|-------|------|------|
| `id` | `str` (UUID4 hex) | Stable for the group's lifetime; new id on split for the second part |
| `folder` | `str` | Normalised folder key (`SessionStore.key`) |
| `name` | `str \| None` | User-typed name; `None` = use the suggestion. Stripped, 1–120 characters, no control characters |
| `origin` | `SUGGESTED \| USER` | `USER` once the user merged, split, moved photos into/out of, or renamed the group (research G5) |
| `members` | `tuple[str, ...]` | Item keys ordered by capture time (then file name); ≥ 1 member; an item is in exactly one group |
| `day` | `date` | Local capture date of the first member; all members must share it **for SUGGESTED groups**; USER groups may span days only if the user moved photos across days |

Derived (not stored): `start_time` (first member's capture time), `is_single` (1 member),
`suggested_name`, `display_name` (= `name` or `suggested_name`), `tint` (0/1 alternating among
multi-photo groups in gallery order).

- `suggested_name` = `"<YYYY-MM-DD> <HH-MM> Series <n>"`, where `n` is the group's 1-based position
  among the day's groups; singles: `"<YYYY-MM-DD> <HH-MM-SS>"`.
- Transitions (each produces one `GroupingChange`, research G6):
  - `merge(a, b)`: members = a ∪ b ordered; keeps the earlier group's id; name = earlier group's
    `name` unless only the later one has a user name; origin USER.
  - `split(g, at_item)`: first part keeps id, name and origin USER; second part new id, `name =
    None`, origin USER. `at_item` must not be the first member.
  - `move(items, target | new_after)`: removes items from their groups (emptied groups are
    deleted), adds them to the target (or a new USER group); all touched groups become USER.
  - `rename(g, name)`: `name` set (or cleared with empty text → suggestion), origin USER.
  - `regroup_all()`: deletes all groups of the folder and suggests anew (user confirmed).

## Grouping (`core/grouping.py`)

Per folder: the groups plus the lookup `item_key → group_id`.

- Invariants: every present item is in exactly one group; groups are non-empty; gallery order is
  groups by `start_time`, then members by capture time.
- `suggest(items, descriptors, keep: Grouping)` re-segments only items not in USER groups
  ([grouping-rules.md](contracts/grouping-rules.md)); SUGGESTED groups whose members are unchanged
  keep their ids (so the selection and sidebar stay stable).
- Missing items leave their group; new items are segmented with their non-USER neighbours.

## Descriptor (`core/similarity.py`, table `item_descriptor`)

| Field | Type | Rule |
|-------|------|------|
| `folder`, `item_key` | `str` | Item identity |
| `signature` | `str` | Primary file name + size + mtime_ns; a change invalidates the row |
| `version` | `int` | `DESCRIPTOR_VERSION`; other versions are ignored and recomputed |
| `phash` | 64-bit `int` | DCT hash of the 32×32 luminance thumbnail |
| `grid` | 192 bytes | 8×8 Lab means, quantised to uint8 |
| `hist` | 128 bytes | HSV 8×4×4 histogram, normalised, quantised to uint8 |

`similarity(a, b) → float in [0, 1]`, symmetric, `similarity(a, a) == 1`.

## GroupingChange (`core/models.py`)

| Field | Type | Rule |
|-------|------|------|
| `before` | `tuple[Group, ...]` | Affected groups before (full records) |
| `after` | `tuple[Group, ...]` | Affected groups after |
| `label` | `str` | "Merge groups", "Split group", "Move to group", "Rename group", "Regroup" (shown in Edit ▸ Undo) |

Undo replaces `after` with `before` (and vice versa for redo) in memory and in the store, in one
transaction. Shares the history (cap `HISTORY_CAP`) with `DecisionChange`.

## ComparisonSession (`ui/compare_view.py`, in memory)

| Field | Type | Rule |
|-------|------|------|
| `group_id` | `str` | Group being compared |
| `source` | `SELECTION \| STARS \| KEPT \| ALL` | How candidates were chosen (research G9) |
| `threshold` | `int` 1–5 | For `STARS`; preference `compare.min_rating` (default 1) |
| `candidates` | `list[str]` | Item keys in gallery order; removing (reject) drops one |
| `first` | `int` | Index of the top-left tile, `0 ≤ first < len(candidates)`; a page slide moves it by 4, moving the focus past the bottom/top row moves it by 2 (one row) |
| `focus` | `int` | Index of the focused candidate, always shown |
| `view` | `ViewerState` | Shared zoom (scale relative to full size, relative centre) |

Layout: `n = len(candidates) - first` capped at 4; `n ≥ 3` → 2×2, `n == 2` → 1×2, `n == 1` → 1×1.

## ExportPlan / ExportResult (`core/export.py`)

| ExportPlan field | Type | Rule |
|------------------|------|------|
| `id` | `str` | Unique per plan; `ExportConfirmation` binds to it |
| `source` | `Path` | Source folder |
| `target` | `Path` | Must not be inside `source`; created if missing |
| `folders` | `tuple[ExportFolder, ...]` | `name` (final, sanitised, unique within the plan), `group_ids`, `entries`, `exists` (`bool`: folder already in the target and reused; contracts/export-layout.md) |
| `entries` | per photo: `item_key`, files (`ImageFile` with expected size/mtime), final target names | Only items with mark KEEP |
| `unmarked_count` | `int` | Items with mark NONE (warning, FR-032) |
| `total_bytes` | `int` | Sum of file sizes |

`ExportResult`: per photo `MOVED | SKIPPED_CHANGED | FAILED(reason)`, the target paths, and
`cancelled: bool`.

## ExportLog (table `export_log`)

One row per moved photo: `folder`, `item_key`, `target_path`, `group_name`, `mark`, `rating`,
`exported_at`. Written in the same transaction that removes the item from the source session.

## Preferences (new keys)

| Key | Type | Default | Meaning |
|-----|------|---------|---------|
| `view.groups` | bool | `true` | Grouped gallery display (FR-010) |
| `compare.min_rating` | int | `1` | Star threshold for comparison candidates |
| `export.last_target_parent` | str | `""` | Folder last used as export target parent |
| `view.group_gallery` | bool | `false` | Group gallery (a row per group) instead of the gallery (US7) |
| `view.key_hints` | bool | `true` | Key hints panel in the bottom-left corner (US7) |

## Filter state (`ui/gallery_model.py`, in memory)

`GalleryFilterProxy` gains `unrated_only: bool`. `unrated_only` and `min_rating > 0` are mutually
exclusive (setting one clears the other); either combines with `mark_filter`.
