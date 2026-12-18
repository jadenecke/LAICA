# Data Model: Anonymous Mode (feature 013)

## Anonymous dataset (one SQLite file)

| Part | Content | Rules |
|---|---|---|
| Catalog tables | the general catalog schema (v7): one `folder_session` and its items, decisions, groups, stacks, analysis, descriptions, suggestions, export log, `preference` | exactly one folder session; never copied from the general catalog |
| People tables | the people schema (`person`, `face`, `example_face`, `analysed_item`, `rejection`, `folder_analysis`, `people_setting`) | only this folder's faces and people; never from or to the person library |
| `dataset_meta` | key / value | see below |
| `dataset_thumb` | key (as the disk cache) / 512 px JPEG | the session's thumbnails (research A6, revised); go with the file |

`PRAGMA user_version` = catalog schema version; `journal_mode=DELETE`; `secure_delete=ON`.

### dataset_meta

| Key | Meaning | Rules |
|---|---|---|
| `kind` | `laica-anonymous-dataset` | required; a file without it is not a dataset (refused) |
| `format` | `1` | a newer format is refused (nothing written) |
| `folder` | the folder's absolute path | updated when the user locates a moved folder |
| `created` | ISO date-time | informational |
| `people_schema` | people schema version | replaces `user_version` for the people tables |

## Session mode (window state, not stored)

| Field | Meaning |
|---|---|
| `anonymous` | bool; true while a dataset is open |
| `dataset_path` | the dataset file |
| `store` | the dataset's `SessionStore` (anonymous) or the general one |
| `people_store` | the embedded `PeopleStore` or the general one |
| `thumb_cache_dir` | `None` in anonymous mode (memory only) |
| `library_enabled` | false in anonymous mode |

Transitions: normal → anonymous (open folder anonymously / open dataset) → normal (open a folder
normally, or delete the dataset). Switching closes the current session first.

## Settings overlay

`get_setting(key)` = dataset value, else general value (read only), else default.
Never read from the general store in anonymous mode: `recent.folders` (also what "reopen the last
folder" uses) and `export.last_target_parent` (and any future folder-specific key listed in
[trace-guarantees](contracts/trace-guarantees.md)).
