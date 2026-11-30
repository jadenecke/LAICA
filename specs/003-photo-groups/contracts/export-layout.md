# Contract: Export Layout and Safety

What `core/export.py` and the export overview guarantee (spec US4, FR-025–FR-033; research
G11–G13). This text is also shown, shortened, in the overview ("How export works").

## What is exported

- Only photos marked **Keep**. Rejected and unmarked photos stay in the source folder.
- Every file of a photo moves together: JPG, RAW and sidecars (`.xmp` …) tied to it.
- If unmarked photos exist, the overview shows "N photos are still unmarked and will stay in the
  source folder" with a "Show unmarked photos" button.

## Layout

```text
<target>/                         default: <parent of source>/<source name> — export
├── <group name>/                 one per group with ≥ 2 members (in the group's order)
│   ├── IMG_0412.CR3
│   ├── IMG_0412.JPG
│   └── IMG_0412.xmp
├── <other group name>/
└── Singles/                      all photos that are alone in their group
```

- A group with ≥ 2 members of which only one is kept still gets its own folder.
- Groups with no kept photo get no folder.
- File names are unchanged unless they clash (below).

## Names

- Folder name = the group's display name, sanitised for Windows, macOS and Linux: characters
  `< > : " / \ | ? *` and control characters → `-`; leading/trailing spaces and trailing dots
  removed; Windows reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`,
  case-insensitive, with or without extension) get `_` appended; empty → `Group`; at most 120
  characters.
- Unique folders: a name used by two groups of the same export gets ` (2)`, ` (3)` … The literal
  name `Singles` is reserved for singles; a group named "Singles" becomes `Singles (2)`.
- Existing folders: a sub-folder already in the target under a final name (e.g. from an earlier
  export) is reused; photos are added to it, clashing files get the photo-wide ` (n)` suffix below,
  and the overview marks the row "adds to existing folder". Repeated exports of a shoot therefore
  collect each group and `Singles` in one folder each.
- File clash inside a folder: the whole photo gets ` (2)` before each extension
  (`IMG_0412 (2).CR3`, `IMG_0412 (2).JPG`, `IMG_0412 (2).xmp`), so its files keep matching names.
- The overview shows every final folder name and marks renamed clashes.

## Safety

1. Nothing is moved before the user ticks "Move N photos (X GB) out of <source>" and presses Move
   (`ExportConfirmation.from_user(plan)`); the confirmation binds to the plan id.
2. The target must not be the source folder or inside it; it must be writable and have room for
   cross-volume moves (checked in the overview).
3. Before moving each file, its size and modification time must match the plan; otherwise that
   photo is skipped and reported.
4. No existing file is ever overwritten (no-clobber link/rename; research G11).
5. Cross-volume: copy to a hidden `.<name>.laica-part` file, verify size and SHA-256 against the
   source, then give it its final name, then remove the source file.
6. A photo is never left split: if any of its files fails, its already-moved files are moved
   back and it is reported as failed.
7. Cancel takes effect between photos. Leftover `.laica-part` files from a crash are removed on
   the next export into the same target.
8. Only `core/export.py` (with its OS primitives in `platform/fs_move.py`, importable only by
   `export.py`) and `core/finalize.py` may remove or move files (ruff `banned-api`,
   `tests/unit/test_removal_isolation.py`).

## Afterwards

- Moved photos disappear from the source gallery; `export_log` keeps target path, mark, rating
  and group name.
- Undo cannot move files back; the summary says so and offers "Show in Finder / Explorer / File
  Manager" for the target.
