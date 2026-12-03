# Data Model: Face Recognition and Person Search

**Feature**: [spec.md](spec.md) · **Research**: [research.md](research.md)

All face data lives in a **separate database** `people.sqlite3` in LAICA's per-user data
directory (research F7); the culling catalog (`sessions.sqlite3`) is unchanged. Folders and items
are referenced by the catalog's keys (folder key = normalised folder path, item key = base key).

## Person (table `person`)

| Field | Type | Rule |
|-------|------|------|
| `id` | `str` (UUID4 hex) | |
| `name` | `str` | 1–120 characters, trimmed; unique (case-insensitive) — naming a cluster with an existing name adds to that person |
| `created_at`, `updated_at` | ISO time | |

Derived: number of faces and folders (from FolderFace), sample face (cut on the fly, FR-014).

## ExampleFace (table `example_face`) — the person library's memory (clarification)

| Field | Type | Rule |
|-------|------|------|
| `person_id` | `str` | → Person, cascade delete |
| `vector` | 128 × float32 (512 bytes) | SFace description; **no image** (research F6) |
| `year` | `int \| None` | Capture year of the source photo (variety) |
| `source` | `str` | Folder key + item key it came from (informational; not needed to recognise) |

At most `EXAMPLES_MAX` (20) per person; chosen by farthest-point selection among named /
confirmed faces.

## FolderFace (table `face`)

| Field | Type | Rule |
|-------|------|------|
| `id` | `int` | |
| `folder`, `item` | `str` | Catalog keys |
| `signature` | `str` | Item signature (feature 004); a changed file invalidates its faces |
| `box` | 4 × float | x, y, w, h as fractions of the upright photo |
| `landmarks` | 10 × float | 5 points, fractions |
| `score` | `float` | Detection confidence |
| `vector` | 128 × float32 | SFace description |
| `crop` | JPEG bytes (96 px) | For the sidebar; removed with the face |
| `state` | `UNNAMED \| SUGGESTED \| NAMED \| CONFIRMED \| IGNORED` | |
| `person_id` | `str \| None` | Set for SUGGESTED / NAMED / CONFIRMED |
| `similarity` | `float \| None` | For SUGGESTED: the match score |
| `cluster` | `int \| None` | Unnamed cluster number within the folder (recomputed) |

State transitions (each a `PeopleChange`, undoable, research F10):
- UNNAMED → NAMED (name a cluster or a face); SUGGESTED → CONFIRMED (Y) or → UNNAMED + Rejection;
  any → IGNORED (and back); NAMED / CONFIRMED → another person (move) or UNNAMED (remove).
- Recognition (research F5) sets UNNAMED → SUGGESTED only; never touches NAMED / CONFIRMED /
  IGNORED or faces with a Rejection for that person.

## AnalysedItem (table `analysed_item`) — added in implementation

`folder`, `item`, `signature`: every analysed photo, with or without faces, so photos without
faces are not analysed again; a changed signature drops the item's faces and record.

## Rejection (table `rejection`)

`face_id` → FolderFace, `person_id` → Person (both cascade): "this face is not this person".

## FolderAnalysis (table `folder_analysis`)

`folder` (key), `analysed_items` count, `version` (`FACES_VERSION`), `updated_at` — to resume an
interrupted analysis and to know when recognition must re-run.

## Settings (table `people_setting`)

| Key | Values | Default |
|-----|--------|---------|
| `faces.enabled` | `true` / `false` | `true` (clarification) |
| `faces.consent` | `unknown` / `given` / `declined` | `unknown` — the one-time explanation is shown while `unknown` (FR-018a) |

## PeopleChange (core model, history)

`before` / `after` records of the affected faces and persons and a `label` ("Name person", "Merge
persons", "Move face", "Ignore face", "Confirm", "Reject suggestion"); undo restores `before`.
Delete person, clear folder and clear all are **not** PeopleChanges (not undoable; clarification)
and drop history entries that touch the removed data.

## Gallery (feature 001–004 models)

`GalleryFilterProxy.person_filter: PersonFilter | None` with `ids: frozenset[str]` (person ids or
`cluster:<n>`), `mode: ALL | ANY`. `PeopleRole` on `GalleryModel`: the persons of an item
(id, name, state) for badges and the sidebar.

## Deletion guarantees (FR-015–FR-019, SC-005)

| Action | Removes | How |
|--------|---------|-----|
| Delete person | Person, its ExampleFaces, its Rejections and **all FolderFaces linked to it** (vectors and crops) in every folder; those photos are marked for re-analysis, so their faces come back as ordinary unnamed faces the next time the folder is analysed (FR-015: "their faces become unnamed") | rows deleted with `secure_delete`, WAL truncated |
| Clear folder face data | All FolderFaces (vectors, crops) and FolderAnalysis of that folder | rows deleted with `secure_delete`, WAL truncated |
| Clear all people data | Everything in `people.sqlite3` except the two settings | all rows deleted, the file rewritten with `VACUUM` (no old pages remain), WAL truncated — the file itself is not removed, because only finalize and export may remove files (project rule) |
