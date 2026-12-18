# Research: Anonymous Mode (feature 013)

## A1. What LAICA writes or reads outside the photo folder today

**Decision**: The complete list, each with its anonymous-mode handling:

| Place | Content | Anonymous mode |
|---|---|---|
| `sessions.sqlite3` (data dir) | folder sessions, items, decisions, groups, stacks, analysis, descriptions, export log, preferences, recent folders, last folder | not written; preferences *read* as starting values only |
| `people.sqlite3` (data dir) | faces, people, person library across folders, consent | not read, not written |
| `thumbs-v1/` (cache dir) | 512 px JPEG thumbnails, written by worker processes | not used: thumbnails in memory only |
| `coreml/` (cache dir) | compiled model caches | allowed (no shoot data, FR-006) |
| `models/` (data dir) | downloaded description models | allowed (no shoot data) |
| Moved-folder restore | reads other sessions' fingerprints from `sessions.sqlite3` | off |
| Person library | names suggested from other folders | off |
| Export | remembers the last target's parent in preferences | kept in the dataset |
| Qt file dialogs | the platform may remember the last directory | see A7 |

**Rationale**: Found by searching all uses of `app_data_dir`, `app_cache_dir`, `SessionStore`,
`PeopleStore`, `ThumbnailCache` and preference writes; no log files, no temporary files
(`raw_develop` works in memory).

**Alternatives considered**: none; this is the inventory the guarantees rest on. The trace test
(A8) keeps it honest.

## A2. One file for everything

**Decision**: The dataset is one SQLite file with the catalog schema (as `sessions.sqlite3`, one
folder session), the people tables (as `people.sqlite3`; table names do not overlap), and
`dataset_meta(key, value)`: `kind = "laica-anonymous-dataset"`, `format = 1`, `folder`, `created`,
`people_schema`. `PRAGMA user_version` stays the catalog's.

**Rationale**: Reuses both stores unchanged, so every feature (groups, stacks, faces, quality,
subjects, descriptions, Finish) works without anonymous special cases. One file satisfies "delete
the file, no trace".

**Alternatives considered**: a directory per dataset (several files to delete, easy to leave
parts); separate catalog and people files (two files); an in-memory database saved on exit (data
loss on a crash, memory use for large shoots).

## A3. No companion files

**Decision**: `journal_mode=DELETE` (rollback journal) and `secure_delete=ON` on the dataset; no
WAL. `synchronous=FULL`.

**Rationale**: WAL keeps `-wal` and `-shm` files next to the database while it is open and after a
crash; a rollback journal exists only during a write transaction and is removed when it commits.
`secure_delete` overwrites freed pages, so deleted rows do not linger inside the file either.
Writes are fewer and batched (persist queue), so the slower journal mode is acceptable; measured in
P1.

**Alternatives considered**: WAL with `wal_checkpoint(TRUNCATE)` on close (files remain while open
and after a crash); `journal_mode=MEMORY` (a crash can corrupt the file).

## A4. Settings without merging

**Decision**: An anonymous `SessionStore` answers `get_setting` from its own `preference` table,
else from the general store (read only), else the default; `set_setting` writes only to the
dataset. Folder-specific preferences (`recent.folders`, which "reopen the last folder" also uses, and
`export.last_target_parent`) are never read from the general store in anonymous mode.

**Rationale**: The user's keys, thumbnail size and switches apply, but nothing is copied into the
dataset unless changed there, and nothing goes back.

**Alternatives considered**: defaults only (the user's custom keys would vanish in anonymous mode);
copying all settings in (general information merged into the dataset).

## A5. People without the library

**Decision**: The people controller gets `library_enabled=False`: no examples from other folders,
no suggested names from the library, naming a person never adds to the library, "All folders"
view shows only this dataset. Face consent is asked per dataset and stored in it.

**Rationale**: Faces are the most sensitive data; the library is exactly the cross-folder link the
user wants cut.

**Alternatives considered**: a read-only library (still general information flowing in).

## A6. Thumbnails in memory only — revised: inside the dataset

**Revision (2026-12-18)**: in a 6,000-photo session on a USB hard disk, thumbnails kept only in
memory (about 250 fit) were dropped and decoded again from the slow drive whenever the user
scrolled back. Thumbnails are now stored as 512 px JPEGs in the dataset's `dataset_thumb` table
(about 50 kB per photo, ~300 MB for 6,000 photos), so the photo drive is read once; they stay in
the one file and go with it when it is deleted. Workers open a short connection per thumbnail
(`mode=rw`, never creating the file), so nothing keeps the dataset open. The original decision
follows.

**Decision**: `cache_dir=None` for every worker task; `thumbnail_task` then decodes and returns the
image without touching disk; the GUI's in-memory LRU works as today. Discard calls skip the disk.

**Rationale**: Thumbnails are pictures of the shoot; storing them in the dataset would grow it by
~50 kB per photo and slow writes; a separate cache would be a second file.

**Alternatives considered**: thumbnails as blobs in the dataset (size, write load; possible later
as an option).

## A7. File dialogs and other operating-system traces

**Decision**: The anonymous dialogs use Qt's own (non-native) dialog objects created per use with
history disabled; LAICA never calls `saveState`. Traces the operating system keeps by itself (the
Trash after Finish, Spotlight / Windows Search indexes, swap, OS recent items when the user opens
files in other apps) are listed in the help text as outside LAICA's control.

**Rationale**: Native dialogs on macOS and Windows may store the last directory in the app's
platform preferences; Qt's widget dialog stores history only when its state is saved.

**Alternatives considered**: native dialogs (convenient, but may remember the folder outside
LAICA's control).

## A8. Proving "no trace"

**Decision**: A UI test runs a full anonymous session (open, mark, group, analysis stubs, faces
stubs, export plan, close) with `LAICA_DATA_DIR` and `LAICA_CACHE_DIR` pointing to empty temporary
folders that already contain a general catalog with data; it compares a byte-level snapshot of both
folders before and after (only allowed model files may differ) and searches them for the folder
path and photo names. A unit test checks the dataset is the only file at rest and that
`delete_dataset` leaves nothing.

**Rationale**: SC-001/SC-002 are only credible when tested end to end.

**Alternatives considered**: code review only (misses new writers added by later features; the
test catches them).

## A9. Deleting the dataset

**Decision**: "Delete this anonymous dataset…" (confirmation required) closes the session, then
overwrites the file (and a leftover journal) with zeros, `fsync`s, and removes it. The help text
notes that on SSDs and copy-on-write file systems overwriting cannot guarantee the old blocks are
gone; full-disk encryption is the reliable protection.

**Rationale**: Gives the user a one-step way to end the dataset; honest about storage limits.

**Alternatives considered**: plain unlink (content stays on disk until reused); moving to the Trash
(the dataset would sit in the Trash, a trace).
