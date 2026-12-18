# Contract: Folder Order, Headings and Boundaries (feature 012)

## Folder order

- Folder key of a photo: its relative directory (`""` for the opened folder's own photos).
- Order of folders: `""` first; then depth first, siblings in **natural order**: parts compared
  case-insensitively, runs of digits as numbers (`Card2` < `Card10`), ties by the exact name.
- Gallery order = folder order, then the existing order inside a folder (capture time, then name;
  or file name). Groups (feature 003) keep their order inside their folder.
- Text search (feature 010): match order across folders, no headings (as no group bands today).

## Headings

- Shown only when at least one subfolder has photos. Then every folder with photos (including
  `""`, shown as the opened folder's name) begins with a heading line across the full width:
  folder path with `›` between parts, and its photo count.
- A folder always starts a new line; the heading is taller and brighter than a day mark and is
  drawn in the gallery (bands on or off) and in the group gallery (above the folder's first group
  header).
- A heading is not a photo: keyboard navigation and selection skip it; clicking it selects the
  folder's first photo.

## Boundaries (grouping rules version 6)

- Rule 0 (new): photos are partitioned by folder before anything else; rules 1–8 (version 5,
  feature 011) apply inside each folder unchanged; days are split inside folders.
- "Series n" counts per folder and day.
- Stack recognition runs per folder; no stack spans folders.
- Refused user edits (nothing changes, message "Groups stay within their folder" / "Stacks stay
  within their folder"): dropping photos on another folder's group or group boundary, moving
  photos to a group of another folder, merging groups of two folders, making a stack of photos
  from two folders.
- A flat folder (only `""`) gives exactly the version 5 result.

## Group names (extends feature 003 names and feature 010 content names)

> Changed 2026-12-18 (user request): the separator is " - " (was " · "); the folder name stays
> also when folder separation is off (feature 015; the folder of the group's first photo); the
> preference `groups.folder_names` (Settings ▸ View, default on) switches it off.

- Applies only when at least one subfolder has photos.
- Folder label: the subfolder's last path part; when two subfolders share a last part, the whole
  relative path with " › " between parts. The opened folder's own photos have no label.
- Suggested name of a group in a labelled folder: `<label> · <YYYY-MM-DD HH-MM Series n>`; a
  single: `<label> · <YYYY-MM-DD HH-MM-SS>`; content name: `<label> · <content name>`. The export
  folder names use these full names; the gallery's band titles and pills leave out the date as
  today (`Card10 · 14-30 Series 1`), since the day mark shows it.
- A name given by the user is shown and exported unchanged.

## Export layout (feature 009 contracts/export-names.md, unchanged)

- The export is flat, as if all photos came from one folder: group folders and one `Singles`
  folder directly in the export folder; no folder of the tree is recreated.
- Group folder names come from the group names above, so groups of different folders get
  different folders; clashes (e.g. two user names alike) and file-name clashes (`A/IMG_1.JPG`,
  `B/IMG_1.JPG` in `Singles`) use the existing " (2)" rule.
- Number prefix: one running number in gallery order (folder order, then capture time).
- The export folder must not be the opened folder or anywhere inside it (unchanged check).
