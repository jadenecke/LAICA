# Feature Specification: Added Folders (and folder names in group names)

**Feature Branch**: `016-folder-in-group-names` · **Created**: 2026-12-18 · **Status**: Implemented

**Input**: "please have the group names still include the folder name by default separated by a
dash (-)" · "can we add functionality to add another folder to the currently loaded folder? this
should both work for the regular and anonymous laica"

## Decisions

- **Folder names in group names**: LAICA's own group names start with the folder's name and " - "
  ("Card10 - 14-30 Series 1"), also when folder separation is off (the folder of the group's first
  photo). Settings ▸ View ▸ "Folder name in group names" (default on) switches it off. User names
  are never changed.
- **Added folders**: File ▸ Add folder to this session (Mod+Alt+A) adds any folder (with its
  subfolders) to the open session; File ▸ Remove added folder (Mod+Alt+Shift+A) takes one out. The
  list belongs to the session: in the catalog, or in the anonymous dataset (nothing in the general
  catalog then).
- Photos of an added folder are identified by their absolute path (keys and file names), so
  `folder / f.name` keeps working everywhere and their decisions follow them.
- Each added folder is a section after the opened folder's tree, headed by its name (subfolders as
  "Name › sub"); grouping, stacks, duplicates, Finish and folder navigation treat it like a
  subfolder.
- An added folder that is not available (drive not connected) and a removed one: its photos are
  left untouched in the store (not missing, not pruned) and return when it is available / added
  again.
- Refused: the opened folder or anything inside its tree, a folder containing the opened folder,
  a folder already added or inside / containing an added one, and (anonymous) a folder containing
  the dataset.
- The export folder may not be inside any of the session's folders.
- Storage is additive (`session_root`); the catalog version is unchanged.

## Tests

`tests/unit/test_folders.py` (keys, scope, order, scan), `tests/ui/test_added_folders.py` (add,
decisions kept, unavailable drive, remove and re-add, refusals, export check, anonymous session),
`tests/ui/test_subfolders.py` and `tests/unit/test_grouping.py` (folder names with " - ").
