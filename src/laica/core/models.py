"""Domain model for LAICA (see specs/001-core-culling-gallery/data-model.md).

Plain Python, no Qt. Everything the UI shows or persists is defined here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path

# --------------------------------------------------------------------------------------------
# Enumerations
# --------------------------------------------------------------------------------------------


class FileRole(StrEnum):
    JPEG = "JPEG"
    RAW = "RAW"
    SIDECAR = "SIDECAR"


IMAGE_ROLES = frozenset({FileRole.JPEG, FileRole.RAW})


class PairType(StrEnum):
    JPEG_RAW = "JPEG_RAW"
    RAW_ONLY = "RAW_ONLY"
    JPEG_ONLY = "JPEG_ONLY"


class Mark(StrEnum):
    NONE = "NONE"
    KEEP = "KEEP"
    REJECT = "REJECT"


class SortOrder(StrEnum):
    CAPTURE_TIME = "CAPTURE_TIME"
    FILE_NAME = "FILE_NAME"


class PreviewState(StrEnum):
    PENDING = "PENDING"
    READY = "READY"
    NO_PREVIEW = "NO_PREVIEW"
    ERROR = "ERROR"


# Zoom (feature 002, data-model.md ViewerState): a continuous scale relative to the photo's full
# size; ``None`` means fit-to-window. The keys step through these stops.
MAX_SCALE = 2.0
ZOOM_STOPS: tuple[float, ...] = (0.5, 0.75, 1.0, 2.0)


class RestoreDecision(StrEnum):
    NONE = "NONE"
    RESTORED = "RESTORED"
    DECLINED = "DECLINED"


class DevelopState(StrEnum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    READY = "READY"
    FAILED = "FAILED"


class DecisionKind(StrEnum):
    MARK = "mark"
    RATING = "rating"
    RESTORE = "restore"


class GroupOrigin(StrEnum):
    """Where a group came from (feature 003, data-model.md Group.origin, research G5)."""

    SUGGESTED = "SUGGESTED"
    USER = "USER"


class FailureReason(StrEnum):
    MISSING = "missing"
    CHANGED_SINCE_PLAN = "changed_since_plan"
    PERMISSION_DENIED = "permission_denied"
    LOCKED = "locked"
    NO_TRASH_DECLINED = "no_trash_declined"
    OTHER = "other"


# --------------------------------------------------------------------------------------------
# Settings (data-model.md Settings)
# --------------------------------------------------------------------------------------------

THUMBNAIL_MIN = 96
THUMBNAIL_MAX = 512
THUMBNAIL_STEP = 32
THUMBNAIL_DEFAULT = 192

SETTING_DEFAULTS: dict[str, str] = {
    "thumbnail_size": str(THUMBNAIL_DEFAULT),
    "auto_advance": "true",
    "full_raw_zoom": "false",
    # Feature 002 (data-model.md, Preferences)
    "recent.folders": "[]",
    "startup.reopen_last": "false",
    "view.chrome_hidden": "false",
    # Information sidebar
    "view.sidebar": "true",
    # Feature 003 (specs/003-photo-groups/data-model.md, Preferences)
    "view.groups": "true",
    "view.group_gallery": "false",  # US7: a row per group, for picking the best of each
    "view.key_hints": "true",  # US7: key hints in the bottom-left corner
    "compare.min_rating": "1",
    "export.last_target_parent": "",
}

RATING_MIN = 0
RATING_MAX = 5
HISTORY_CAP = 1000
RESTORE_MATCH_THRESHOLD = 0.90


def validate_rating(rating: int) -> int:
    """data-model.md Item.rating: int 0..5."""
    if isinstance(rating, bool) or not isinstance(rating, int):
        raise ValueError(f"rating must be an int in 0..5, got {rating!r}")
    if not RATING_MIN <= rating <= RATING_MAX:
        raise ValueError(f"rating must be in 0..5, got {rating}")
    return rating


def validate_mark(mark: Mark | str) -> Mark:
    try:
        return Mark(mark)
    except ValueError as exc:
        raise ValueError(f"invalid mark {mark!r}") from exc


GROUP_NAME_MAX = 120


def validate_group_name(name: str | None) -> str | None:
    """data-model.md Group.name: stripped, 1–120 characters, no control characters.

    Empty text (or ``None``) means "use the suggested name" and returns ``None``.
    """
    if name is None:
        return None
    text = name.replace("\t", " ").replace("\r", " ").replace("\n", " ").strip()  # pasted text
    if not text:
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in text):
        raise ValueError("a group name cannot contain control characters")
    if len(text) > GROUP_NAME_MAX:
        raise ValueError(f"a group name has at most {GROUP_NAME_MAX} characters")
    return text


def clamp_thumbnail_size(size: int) -> int:
    return max(THUMBNAIL_MIN, min(THUMBNAIL_MAX, size))


# --------------------------------------------------------------------------------------------
# Entities
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ImageFile:
    """One file on disk that belongs to an item."""

    name: str
    role: FileRole
    size_bytes: int
    mtime_ns: int
    sidecar_of: str | None = None  # sidecars only: the image file the sidecar is tied to

    @property
    def is_image(self) -> bool:
        return self.role in IMAGE_ROLES


@dataclass
class Item:
    """One exposure as shown in the gallery; decisions apply to the whole item."""

    base_key: str
    display_name: str
    files: list[ImageFile]
    capture_time: datetime | None = None
    capture_time_is_fallback: bool = False
    orientation: int = 1
    full_width: int | None = None
    full_height: int | None = None
    fingerprint: str | None = None
    fingerprint_is_fallback: bool = False
    mark: Mark = Mark.NONE
    rating: int = 0
    preview_state: PreviewState = PreviewState.PENDING
    missing: bool = False  # in the store but no longer on disk (session-store reconciliation)

    def __post_init__(self) -> None:
        self.mark = validate_mark(self.mark)
        self.rating = validate_rating(self.rating)
        if not any(f.is_image for f in self.files):
            raise ValueError(f"item {self.base_key!r} needs at least one JPEG or RAW file")
        if not 1 <= self.orientation <= 8:
            self.orientation = 1

    # -- derived -------------------------------------------------------------------------

    @property
    def image_files(self) -> list[ImageFile]:
        return [f for f in self.files if f.is_image]

    @property
    def jpeg_files(self) -> list[ImageFile]:
        return sorted((f for f in self.files if f.role is FileRole.JPEG), key=lambda f: f.name.lower())

    @property
    def raw_files(self) -> list[ImageFile]:
        return sorted((f for f in self.files if f.role is FileRole.RAW), key=lambda f: f.name.lower())

    @property
    def sidecars(self) -> list[ImageFile]:
        return [f for f in self.files if f.role is FileRole.SIDECAR]

    @property
    def pair_type(self) -> PairType:
        has_jpeg = any(f.role is FileRole.JPEG for f in self.files)
        has_raw = any(f.role is FileRole.RAW for f in self.files)
        if has_jpeg and has_raw:
            return PairType.JPEG_RAW
        return PairType.RAW_ONLY if has_raw else PairType.JPEG_ONLY

    @property
    def preview_source(self) -> ImageFile:
        """JPEG (alphabetically first), else RAW (alphabetically first)."""
        jpegs = self.jpeg_files
        return jpegs[0] if jpegs else self.raw_files[0]

    @property
    def largest_image_size(self) -> int:
        return max(f.size_bytes for f in self.image_files)

    # -- mutation with validation --------------------------------------------------------

    def set_mark(self, mark: Mark | str) -> None:
        self.mark = validate_mark(mark)

    def set_rating(self, rating: int) -> None:
        self.rating = validate_rating(rating)


@dataclass
class FolderSession:
    """One opened folder and its culling state."""

    folder_path: Path
    items: list[Item] = field(default_factory=list)
    sort_order: SortOrder = SortOrder.CAPTURE_TIME
    last_selected_key: str | None = None
    restore_decision: RestoreDecision = RestoreDecision.NONE
    restored_from: str | None = None
    is_new: bool = False  # True if the store had no session for this folder before
    opened_at: datetime | None = None
    updated_at: datetime | None = None

    def item(self, key: str) -> Item:
        for it in self.items:
            if it.base_key == key:
                return it
        raise KeyError(key)

    def item_map(self) -> dict[str, Item]:
        return {it.base_key: it for it in self.items}

    def counts(self) -> dict[Mark, int]:
        result = {m: 0 for m in Mark}
        for it in self.items:
            result[it.mark] += 1
        return result

    def path_of(self, f: ImageFile) -> Path:
        return self.folder_path / f.name


@dataclass
class ViewerState:
    """The large view's state; carries over between items (FR-010b)."""

    scale: float | None = None  # None = fit to window (follows resizes); else ≤ MAX_SCALE
    center: tuple[float, float] = (0.5, 0.5)
    source_is_full_resolution: bool = True
    develop_state: DevelopState = DevelopState.IDLE


@dataclass(frozen=True)
class DecisionChange:
    """One undoable change. For ``restore``, before/after map key -> (mark, rating)."""

    item_keys: tuple[str, ...]
    kind: DecisionKind
    before: Mapping[str, object]
    after: object


@dataclass(frozen=True)
class Group:
    """A series of photos of one folder (feature 003, data-model.md Group).

    ``members`` are item keys in gallery order (capture time, then file name). ``name`` is the
    user's name, ``None`` while the suggested name is used. The start time and the suggested name
    need the items' capture times and are derived by ``laica.core.grouping``.
    """

    id: str
    folder: str
    name: str | None
    origin: GroupOrigin
    members: tuple[str, ...]
    day: date | None

    def __post_init__(self) -> None:
        if not self.members:
            raise ValueError(f"group {self.id!r} has no members")
        object.__setattr__(self, "origin", GroupOrigin(self.origin))
        object.__setattr__(self, "name", validate_group_name(self.name))

    @property
    def is_single(self) -> bool:
        return len(self.members) == 1

    @property
    def is_user(self) -> bool:
        return self.origin is GroupOrigin.USER


@dataclass(frozen=True)
class GroupingChange:
    """One undoable grouping edit (data-model.md GroupingChange, research G6).

    ``before`` / ``after`` are the full records of the affected groups; groups only in
    ``before`` were deleted by the change, groups only in ``after`` were created.
    """

    before: tuple[Group, ...]
    after: tuple[Group, ...]
    label: str

    @property
    def item_keys(self) -> tuple[str, ...]:
        keys: dict[str, None] = {}
        for g in (*self.after, *self.before):
            keys.update(dict.fromkeys(g.members))
        return tuple(keys)


@dataclass(frozen=True)
class ItemMetadata:
    capture_time: datetime | None
    is_fallback: bool
    orientation: int = 1
    full_width: int | None = None
    full_height: int | None = None
    make: str | None = None
    model: str | None = None
    body_serial: str | None = None
    subsec: str | None = None
    shutter_count: str | None = None


@dataclass(frozen=True)
class ExposureInfo:
    """Exposure data for the large view's information panel (feature 002 US4, data-model.md).

    Read on demand for the shown photo, never during folder load, and not stored.
    """

    camera: str | None = None  # make + model (model alone if it already names the make)
    lens: str | None = None
    focal_length_mm: float | None = None
    f_number: float | None = None
    exposure_time_s: float | None = None
    iso: int | None = None
    exposure_bias_ev: float | None = None


@dataclass(frozen=True)
class Fingerprint:
    value: str
    is_fallback: bool


@dataclass(frozen=True)
class StoredItem:
    """An item row of an earlier session, as used for moved-folder matching."""

    base_key: str
    fingerprint: str
    fingerprint_is_fallback: bool
    fallback_size: int | None
    capture_time: datetime | None
    mark: Mark
    rating: int


@dataclass(frozen=True)
class SessionMatch:
    source_folder: str
    source_updated_at: datetime | None
    matched: Mapping[str, str]  # new base_key -> source base_key
    match_ratio: float


@dataclass(frozen=True)
class RemovalEntry:
    item_key: str
    display_name: str
    remove: tuple[ImageFile, ...]
    keep: tuple[ImageFile, ...]

    @property
    def partial(self) -> bool:
        return any(f.is_image for f in self.keep)


@dataclass(frozen=True)
class RemovalPlan:
    id: str
    folder_path: Path
    entries: tuple[RemovalEntry, ...]
    unmarked_count: int
    created_at: datetime

    @property
    def item_count(self) -> int:
        return len(self.entries)

    @property
    def file_count(self) -> int:
        return sum(len(e.remove) for e in self.entries)

    @property
    def total_bytes(self) -> int:
        return sum(f.size_bytes for e in self.entries for f in e.remove)

    def files_to_remove(self) -> list[tuple[RemovalEntry, ImageFile]]:
        return [(e, f) for e in self.entries for f in e.remove]


@dataclass
class RemovalResult:
    trashed: list[Path] = field(default_factory=list)
    deleted_permanently: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, FailureReason]] = field(default_factory=list)

    @property
    def removed(self) -> list[Path]:
        return [*self.trashed, *self.deleted_permanently]

    def removed_names(self) -> set[str]:
        return {p.name for p in self.removed}


def mark_counts(items: Sequence[Item]) -> dict[Mark, int]:
    result = {m: 0 for m in Mark}
    for it in items:
        result[it.mark] += 1
    return result
