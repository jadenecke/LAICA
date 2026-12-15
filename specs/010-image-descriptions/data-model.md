# Data Model: Image Descriptions (feature 010)

## Description (per culling unit)

| Field | Type | Rule |
|-------|------|------|
| `folder_path` | text | the folder, as for the other analysis tables |
| `item_key` | text | the culling unit (a pair once; a closed stack by its cover frame) |
| `signature` | text | file signature the result was computed from; a changed file → re-analysed |
| `model` | text | `"<clip id>+<caption id>"`; another value → re-analysed (model update) |
| `vector` | 512 × float16 | image vector, L2-normalised (research R1) |
| `caption` | text | one English sentence, ≤ 24 tokens, stripped; may be empty when the model gave nothing |
| `detail` | text | the detailed description (`<DETAILED_CAPTION>`, ≤ 64 tokens, leading "The image shows" dropped); "" when none (rows of schema v6) |

Stored in catalog table `item_description` (schema v6; v7 adds `detail`, model id `:2`, so v6 rows are described again), primary key (`folder_path`, `item_key`).
Loaded per folder into `DescriptionIndex` (keys, a `n × 512` float32 matrix, captions).

## Search (in memory, not stored)

| Field | Type | Rule |
|-------|------|------|
| `kind` | `TEXT` \| `SIMILAR` | |
| `query` | text \| item key | the text as typed, or the photo for "similar" |
| `matches` | list of (key, score) | best first, at most 500; scores per [contracts/search-and-names.md](contracts/search-and-names.md) |
| `pending` | int | photos without a description yet (shown with the results) |

State: none → active (filter on, gallery ordered by score) → cleared (Escape / filter clear).
New results while active re-run the search (debounced, 500 ms), keeping the selection.

## Content name (derived, per group)

| Field | Type | Rule |
|-------|------|------|
| `group_id` | text | |
| `source_key` | text | the photo whose vector is closest to the group's mean vector |
| `name` | text | `name_from(caption)`, ≤ 4 content words; unique in the folder: a distinguishing word, else the start time, else a number (contracts/search-and-names.md) |

Shown only when every photo of the group has a description, `descriptions.group_names` is on and
the group has no user name. Never stored; user renames are stored as today.

## Preferences

| Key | Default | Meaning |
|-----|---------|---------|
| `descriptions.enabled` | `true` | analysis, sidebar line, free-text search |
| `descriptions.group_names` | `true` | content names for groups |
