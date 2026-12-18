# Contract: Anonymous Dataset File (feature 013)

## Identity

- SQLite 3 file; suggested extension `.laica` (any name is accepted).
- `dataset_meta.kind = "laica-anonymous-dataset"` and `format = 1` identify it. Opening any other
  file as a dataset is refused with "This is not an anonymous LAICA dataset"; nothing is written
  to it.
- `format` newer than supported: refused with "This dataset was made by a newer LAICA"; nothing is
  written to it.

## Content

See [data-model](../data-model.md). Exactly one folder session. People tables embedded. No row is
ever copied from `sessions.sqlite3` or `people.sqlite3`.

## Storage rules

- `journal_mode=DELETE`, `synchronous=FULL`, `secure_delete=ON`, foreign keys on.
- At rest (no write in progress) the dataset is a single file; the `-journal` file exists only
  during a write transaction (or after a crash, until the next opening rolls it back).
- The dataset may not be inside the photo folder or any of its subfolders; the window refuses such
  a location (FR-011).
- Replacing an existing dataset requires a confirmation and starts empty (never merges).

## Reopening

- The folder path comes from `dataset_meta.folder`. If it is missing or unavailable, the user
  locates the folder; every row of the old folder key inside the dataset (catalog `folder_path`,
  people `folder`) moves to the new key, so the photos match again by their relative keys. The new
  path is written to `dataset_meta.folder`. Nothing outside the dataset is consulted.

## Deleting (`core/anonymous.delete_dataset`)

1. The session is closed (all connections closed).
2. The file, and a `-journal` file if present, are overwritten with zeros in full, `fsync`ed and
   removed.
3. Nothing else is touched (there is nothing else).
