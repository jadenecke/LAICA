# Contract: Core API (`laica.core`, `laica.imaging`, `laica.platform`)

The core layer is the boundary between the UI (`laica.ui`) and all logic. It is pure Python with
no Qt imports, and can be tested without a display. Signatures are given as Python type hints.
Entity fields are defined in [../data-model.md](../data-model.md).

## Scanning and pairing — `laica.core.scanner`

```python
def scan_folder(folder: Path) -> list[Item]
```
- Lists only the top level of `folder`, groups files into items (FR-002, FR-003) and attaches
  sidecars, setting `sidecar_of`.
- Ignores unsupported files.
- Reads only directory entries and `stat`; it does no image I/O, so it is fast.
- Raises `FolderUnavailableError` if the folder is missing or unreadable.

```python
def diff_scan(old: list[Item], new: list[Item]) -> ScanDiff  # added / removed / changed items
```

## Metadata — `laica.core.metadata`

```python
def read_metadata(item: Item) -> ItemMetadata
```
- Returns capture_time, is_fallback, orientation, full_width, full_height, make, model,
  body_serial, subsec and shutter_count.
- Reads only the header, with the CR3 box reader and the RAF embedded EXIF (research R5).
- Never raises for corrupt files; on error it falls back to the file's modification time, and
  optional fields are left as `None`.

## Fingerprint and restore — `laica.core.fingerprint`

```python
def fingerprint(meta: ItemMetadata, item: Item) -> Fingerprint   # value: str, is_fallback: bool
def match_items(new: Sequence[Item], old: Sequence[StoredItem]) -> dict[str, str]  # new key → old key
```
- `fingerprint` hashes the identity tuple from research R16, and falls back to base name plus
  size when there is no capture time.
- `match_items` is deterministic: it pairs identical fingerprints by base name first, then the
  leftovers in capture order. A fallback fingerprint matches only if its size matches too.

## Previews — `laica.imaging.previews`

```python
def load_preview(item: Item, max_edge: int | None) -> PreviewImage | PreviewFailure
```
- `max_edge=None` loads the full resolution of the best available source.
- `PreviewImage` has: `pixels`, `width`, `height`, `is_full_resolution`.
- Uses the paired JPEG if there is one, otherwise the RAW's largest embedded preview (FR-010c,
  research R3, R4).
- Applies the EXIF orientation.
- Thread-safe and free of side effects on disk, apart from the thumbnail cache directory.

`PreviewScheduler` (in `laica.imaging.prefetch`):

```python
request(item_key, max_edge, priority) -> None
cancel(item_key) -> None
set_visible(keys) -> None
set_viewer(current_key, zoomed: bool) -> None
```
- Results are delivered through a callback that the UI layer wraps in a Qt signal.
- Priority order and zoom-aware prefetch follow research R6.

## Full RAW processing — `laica.imaging.raw_develop`

```python
class RawDeveloper:                       # one worker process (research R15)
    def request(item: Item, on_done: Callable[[PreviewImage | PreviewFailure], None]) -> None
    def cancel() -> None                  # terminates and restarts the worker
    def shutdown() -> None
```
- Used only when the setting `full_raw_zoom` is true and the best available preview is smaller
  than the zoom requested.
- A new `request` cancels any job still running.
- Never writes to disk.

## Zoom logic — `laica.core.zoom` (pure, testable)

```python
def available_levels(full_size: tuple[int, int], viewport: tuple[int, int]) -> list[ZoomLevel]
def step(levels: list[ZoomLevel], current: ZoomLevel, direction: Literal[-1, 1]) -> ZoomLevel
def toggle(current: ZoomLevel) -> ZoomLevel                      # FIT ↔ Z100
def carry_over(state: ViewerState, levels: list[ZoomLevel]) -> ViewerState
```
- `available_levels` always contains `FIT`, plus each of 50, 75 and 100% that is larger than the
  fit scale (FR-010a).
- `carry_over` clamps the zoom to the nearest available lower level and keeps `center`.

## Session store — `laica.core.session_store`

```python
class SessionStore:
    def open(folder: Path) -> FolderSession   # creates or loads; reconciles with the scan
    def set_mark(folder: Path, keys: Sequence[str], mark: Mark) -> None
    def set_rating(folder: Path, keys: Sequence[str], rating: int) -> None
    def save_metadata(folder: Path, key: str, meta: ItemMetadata, fp: Fingerprint) -> None
    def save_view_state(folder: Path, last_selected_key: str | None, sort_order: SortOrder) -> None
    def find_session_match(folder: Path, items: Sequence[Item]) -> SessionMatch | None
    def apply_restore(folder: Path, match: SessionMatch) -> DecisionChange
    def set_restore_decision(folder: Path, decision: RestoreDecision) -> None
    def apply_finalize_result(folder: Path, result: RemovalResult, plan: RemovalPlan) -> None
    def get_setting(key: str) -> str | None
    def set_setting(key: str, value: str) -> None
```
- Every mutating call is committed before it returns (FR-017, SC-007).
- `set_rating` raises `ValueError` if the rating is outside 0..5.
- `find_session_match`:
  - Returns `None` if the folder already has a session with `restore_decision != NONE`.
  - Returns `None` if no other session reaches 90% (FR-017b).
  - Otherwise returns the best candidate, per research R16.
- `apply_restore`:
  - Writes marks and ratings only to matched items that are still unmarked and unrated.
  - Sets `restore_decision = RESTORED` and `restored_from`.
  - Returns the `restore` change for the history.
- `apply_finalize_result` applies the rules in data-model "Applying the result to the session".
- Schema: [session-store.md](session-store.md).

## Decision history — `laica.core.history`

```python
class DecisionHistory:
    def apply(change: DecisionChange) -> None
    def record(change: DecisionChange) -> None   # for changes already written (e.g. restore)
    def undo() -> DecisionChange | None
    def redo() -> DecisionChange | None
    can_undo: bool
    can_redo: bool
```
- Writes through to `SessionStore`.
- `apply` and `record` clear the redo stack.

## Finalize — `laica.core.finalize`

This is the only module allowed to remove files; the ruff `banned-api` rule enforces this
(research R9).

```python
def plan_removal(session: FolderSession, unticked: frozenset[str] = frozenset()) -> RemovalPlan
```
- Pure: no disk writes. Fast enough to call on every tick change (research R17).
- Includes the ticked files of items marked `REJECT` and applies the sidecar rules from the data
  model.
- Leaves out items whose image files are all unticked.
- Counts unmarked items (FR-022–FR-024).
- Each call returns a plan with a new `id`.

```python
class RemovalConfirmation:  # can only be built via RemovalConfirmation.from_user(plan)
    plan_id: str
```

```python
def execute(
    plan: RemovalPlan,
    confirmation: RemovalConfirmation,
    trash: TrashBackend,
    on_trash_unavailable: Callable[[list[Path]], bool],
) -> RemovalResult
```
- Raises `ConfirmationMismatchError` if `confirmation.plan_id != plan.id`, so a plan changed
  after confirmation cannot run.
- Removes only the files in `entry.remove` of each entry and never touches files in `entry.keep`
  or anything else (SC-006).
- Before each file, checks the size and modification time again against the plan. A mismatch is
  reported as `failed: changed_since_plan`, and a missing file as `failed: missing`.
- If the trash is unavailable, the affected paths are collected and `on_trash_unavailable`
  (the second confirmation, FR-026) is called once with them. Permanent deletion happens only if
  it returns `True`.
- Keeps going after a per-file failure and returns the full `RemovalResult` (FR-027).

## Platform — `laica.platform`

```python
class TrashBackend(Protocol):
    def trash(path: Path) -> None              # raises TrashUnavailableError | OSError
    def delete_permanently(path: Path) -> None
```
- `SystemTrash` uses send2trash.
- Tests use `RecordingTrash`, which records calls and never removes anything.

```python
def app_data_dir() -> Path
def app_cache_dir() -> Path   # via platformdirs
```
