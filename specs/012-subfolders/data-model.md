# Data Model: Subfolders (feature 012)

No catalog schema change. New meaning of existing fields and two derived values.

## Item (photo) — changed meaning

| Field | Meaning | Rules |
|---|---|---|
| `base_key` | Relative POSIX path of the base name, case-folded: `img_1`, `b/c/img_1` | Unique per opened folder; `/` only as separator; no leading `/`, no `.`/`..` parts; the folder's own photos have no `/` (unchanged keys, FR-015) |
| `files[].name` | Relative POSIX path with original case: `B/C/IMG_1.JPG` | All files of an item share the same directory part (FR-003) |
| `display_name` | Base name without folder: `IMG_1` | Unchanged |
| `subfolder` (derived) | Directory part of `base_key` in original case of the first file: `B/C`, `""` for own photos | From `files[0].name`; never stored |

## Subfolder (derived, not stored)

| Field | Meaning |
|---|---|
| `path` | Relative POSIX path (`""` = the opened folder) |
| `name` | Heading text: the relative path with " › " between parts (`B › C`) |
| `label` | Name part used in group names (see Folder label) |
| `order_key` | Tuple of natural sort keys of the parts; `""` first, then depth first |
| `count` | Photos in it (status folder box) |

Validation: only folders that contain at least one photo exist as Subfolder; skipped and unreadable
folders are listed separately by the scan (see [scan-rules](contracts/scan-rules.md)).

## Scan result

| Field | Meaning |
|---|---|
| `items` | As today, with relative keys |
| `directories` | Every scanned directory (relative), for the watcher |
| `unreadable` | Relative paths that could not be read |
| `over_limit` | True when the photo count passed `limit` (FR-014); `items` then holds only the top level |

## Scope

`TREE` (default) or `TOP`, from the preference `folders.subfolders` (`"true"` / `"false"`, default
`"true"`), or `TOP` for one opening after the large-tree question. Reconciliation rules:

- In scope: today's rules (added / changed / missing / pruned).
- Out of scope (`TOP` and key contains `/`): row left untouched; not loaded; not missing; not pruned.

## Group and Stack — new invariant

All members of a group and of a stack have the same `subfolder`. Suggestions never break it
(partitioned by folder); edits that would break it are refused (`FolderBoundaryError`) without any
change. Suggested names "Series n" count per (subfolder, day). `GROUPING_VERSION` = 6.

## GroupInfo (gallery) — new fields

| Field | Meaning |
|---|---|
| `subfolder` | The item's subfolder path |
| `folder_start` | First shown photo of its subfolder in gallery order (draws the heading) |

## Folder label (derived)

| Field | Meaning |
|---|---|
| `label` | Last part of the subfolder path; the whole path joined with " › " when another subfolder has the same last part; none for `""` or when no subfolder has photos |

Suggested and content names of a group in a subfolder = `label + " · " + name as before`. User names
are never prefixed.

## Export — unchanged layout

Flat as for one folder (group folders and one `Singles` in the target); group folder names come from
the (prefixed) display names; numbering (with prefix) in gallery order: folder, then capture time.
