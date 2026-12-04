# Data Model: Subjects and Objects (feature 007)

All types are in `core/subjects.py` (pure, mypy strict) unless noted. Boxes are `(x, y, w, h)` as
fractions of the oriented photo, as for faces.

## ObjectBox

| Field | Type | Rule |
|-------|------|------|
| kind | `int` | Index into `OBJECT_NAMES` (80 COCO kinds, English, help-listed; FR-002) |
| box | `tuple[float, float, float, float]` | Inside 0–1; w, h > 0 |
| confidence | `float` | ≥ `SHOW_CONFIDENCE` (contracts/subject-rules.md §1); lower ones are not stored |

`name` is derived: `OBJECT_NAMES[kind]`.

## SubjectInfo (per culling unit and file signature)

| Field | Type | Rule |
|-------|------|------|
| version | `int` | `SUBJECTS_VERSION`; another version means analyse again |
| objects | `tuple[ObjectBox, ...]` | At most `MAX_OBJECTS` (40), by confidence |
| clear | `bool` | False means "no clear subject" (R4) |
| box | box or `None` | Set only when `clear` |
| mask | `bytes` (128 = 32 × 32 bits) or `None` | A grid over the whole photo, row by row; set only when `clear` |
| area | `float` | Share of the photo covered by the mask, 0–1 |
| contrast | `float` | Saliency inside minus outside, 0–1 |
| name | `int \| None` | Kind of the matching object (R4.3) or `None` (unnamed subject) |
| from_object | `bool` | The subject came from the largest-object fallback (R4.4) |

Methods and functions:

- `pack()` and `unpack()` (R7 layout).
- `tokens()` returns `{"obj:<name>", …}`.
- `subject_sign(info, persons)` returns `dict[str, float]` (R6).
- `subject_similarity(a, b)` returns `float | None` (R6).
- `choose_subject(saliency: NDArray, objects) -> SubjectInfo` holds the R4 rules. The saliency map
  comes from the model wrapper, so the rules stay testable with synthetic maps.

## SubjectFocus

| Field | Type | Rule |
|-------|------|------|
| base_key, signature | `str` | Same signature as `item_subjects`, otherwise stale |
| focus | `float` | `quality.subject_focus` (0 ≈ no focused edge, 1 ≈ focused); NaN means too few edges, so no judgement |

## SubjectBox (in `core/rejects.py`)

`SubjectBox(box, name: str | None, focus: float | None)` is passed to `judge()` / `subject_candidate()`
alongside `FaceBox`es. `focus` stays `None` until it has been measured. Rule 6b only applies when
no face of at least `FACE_SEEN` exists (FR-004).

## Grouping additions (`core/grouping.py`)

- `Thresholds` gains:
  - `change_max` 0.15
  - `same_min` 0.60
  - `s_change_look` 0.70
  - `s_same` 0.60
- `suggest(..., subjects: Mapping[str, Mapping[str, float] | None] | None = None)` takes each
  unit's subject sign; `None` means analysed with nothing known.
- A day uses rule 4b only when every free key of the day is in `subjects`.
- `GROUPING_VERSION` = 4.

## Catalog schema v5 (`core/session_store.py`)

```sql
CREATE TABLE IF NOT EXISTS item_subjects (
    folder_path TEXT NOT NULL, base_key TEXT NOT NULL,
    signature TEXT NOT NULL, version INTEGER NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (folder_path, base_key));
CREATE TABLE IF NOT EXISTS subject_focus (
    folder_path TEXT NOT NULL, base_key TEXT NOT NULL,
    signature TEXT NOT NULL, focus REAL NOT NULL,
    PRIMARY KEY (folder_path, base_key));
```

- The migration v4 → v5 only creates these tables.
- Store methods:
  - `load_subjects(folder)` returns `{key: (signature, blob)}`;
  - `save_subjects(folder, rows)`;
  - `load_subject_focus` / `save_subject_focus`.
- Writes go through `MainWindow._persist_queue`.
- "Forget this folder" removes the rows with the folder's other rows.

## Preferences

| Key | Type | Default |
|-----|------|---------|
| `subjects.enabled` | bool | `true` |

## State and lifecycle

```text
photo opened ──(descriptors done)──► queued ──► analysed (SubjectInfo, cached by signature)
analysed ──(rule 6b candidate)──► focus requested ──► SubjectFocus cached
file changed (signature) ──► stale: analysed again; focus and earlier answers for the old version dropped (006 rules)
subjects.enabled = off ──► nothing scheduled; cached rows ignored (kept)
```

Derived (never stored):
- the section membership (006);
- suggested groups (stored as groups, as today);
- presence tokens;
- sidebar text.
