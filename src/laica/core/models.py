"""Domain model for LAICA (see specs/001-core-culling-gallery/data-model.md).

Plain Python, no Qt. Everything the UI shows or persists is defined here.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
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


class Drive(StrEnum):
    """How the camera released the shutter (feature 004, data-model.md ShotInfo.drive)."""

    SINGLE = "SINGLE"
    CONTINUOUS = "CONTINUOUS"  # burst (e.g. Fujifilm CL / CH): plain photos, never a bracket
    BRACKET = "BRACKET"
    UNKNOWN = "UNKNOWN"


class BracketKind(StrEnum):
    """What a camera bracket steps (data-model.md ShotInfo.bracket_kind).

    ``UNKNOWN`` = the camera only set its bracketing flag; the kind is then taken from what
    changes between the frames (contracts/type-markings.md). ``PANORAMA`` and ``PIXEL_SHIFT`` are
    sequences the camera marks as such (Canon stitch assist, Fujifilm pixel shift).
    """

    AE = "AE"
    ISO = "ISO"
    WB = "WB"
    FILM = "FILM"
    DR = "DR"
    FLASH = "FLASH"
    APERTURE = "APERTURE"
    FOCUS = "FOCUS"
    PANORAMA = "PANORAMA"
    PIXEL_SHIFT = "PIXEL_SHIFT"
    NONE = "NONE"
    UNKNOWN = "UNKNOWN"


class CompositeKind(StrEnum):
    """An in-camera result made from several exposures (data-model.md ShotInfo.composite)."""

    NONE = "NONE"
    HDR = "HDR"
    MULTI = "MULTI"
    PIXEL_SHIFT = "PIXEL_SHIFT"
    FOCUS_STACK = "FOCUS_STACK"
    LOW_LIGHT = "LOW_LIGHT"
    PANORAMA = "PANORAMA"
    GENERAL = "GENERAL"


class StackKind(StrEnum):
    """data-model.md Stack.kind."""

    EXPOSURE_BRACKET = "EXPOSURE_BRACKET"
    ISO_BRACKET = "ISO_BRACKET"
    WB_BRACKET = "WB_BRACKET"
    FILM_BRACKET = "FILM_BRACKET"
    DR_BRACKET = "DR_BRACKET"
    FLASH_BRACKET = "FLASH_BRACKET"
    APERTURE_BRACKET = "APERTURE_BRACKET"
    FOCUS_BRACKET = "FOCUS_BRACKET"
    PIXEL_SHIFT = "PIXEL_SHIFT"
    PANORAMA = "PANORAMA"
    COMPOSITE = "COMPOSITE"
    MIXED = "MIXED"


class StackOrigin(StrEnum):
    """data-model.md Stack.origin: recognition re-forms only CAMERA / SUGGESTED stacks."""

    CAMERA = "CAMERA"
    SUGGESTED = "SUGGESTED"
    CONFIRMED = "CONFIRMED"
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
    "view.sidebar_layout": "",  # dragged section heights, JSON {title: px}; "" = natural heights
    # Feature 006 (specs/006-reject-suggestions/data-model.md, Preferences)
    "rejects.level": "cautious",  # cautious, normal, off
    "rejects.off": "",  # reasons switched off, comma-separated
    "rejects.duplicates": "false",  # weaker near-duplicates for all groups
    "rejects.section_open": "true",
    "view.sharpness_mask": "false",
    "view.sharpness_mask_colour": "accent",  # accent or contrast
    "view.people_split": "",  # People window: [tiles, faces] heights, JSON; "" = default
    # Feature 007 (specs/007-object-recognition/data-model.md, Preferences)
    "subjects.enabled": "true",
    "ai.accelerator": "auto",  # auto: AI models on the GPU when available; cpu: never
    # Feature 003 (specs/003-photo-groups/data-model.md, Preferences)
    "view.groups": "true",
    # Feature 009 (specs/009-finish-and-export/data-model.md, Preferences)
    "finish.prefix": "true",  # exported files named <date>_<number>_<name>
    "finish.export_on": "true",
    "finish.trash_on": "true",
    "compare.link_zoom": "true",
    # Feature 017 (specs/017-crop-rotate-export/data-model.md, Preferences)
    "finish.flat": "false",  # export all photos into the export folder itself
    "compare.grid": "4",  # photos per comparison page (1, 2, 4, 6, 9, 12, 16)
    # Feature 010 (specs/010-image-descriptions/data-model.md, Preferences)
    "descriptions.enabled": "true",
    "descriptions.group_names": "true",
    "descriptions.download_ask": "true",  # offer to download missing models at start-up
    "view.group_gallery": "false",  # US7: a row per group, for picking the best of each
    "view.key_hints": "true",  # US7: key hints in the bottom-left corner
    "folders.subfolders": "true",  # feature 012: a folder opens with all its subfolders
    "groups.folder_names": "true",  # the subfolder's name in front of LAICA's group names
    # Feature 004 (specs/004-image-type-recognition/data-model.md, Preferences)
    "view.type_badges": "true",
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


MIN_CROP_PX = 32  # feature 017: the crop's short side, in pixels of the full image, at least


@dataclass(frozen=True)
class CropRect:
    """Feature 017 (data-model.md CropRect): fractions of the displayed picture (EXIF orientation
    and the user's quarter turns applied)."""

    x: float
    y: float
    w: float
    h: float

    def __post_init__(self) -> None:
        eps = 1e-6
        if not (0 <= self.x < 1 and 0 <= self.y < 1 and self.w > 0 and self.h > 0
                and self.x + self.w <= 1 + eps and self.y + self.h <= 1 + eps):
            raise ValueError(f"crop outside the picture: {self}")


@dataclass(frozen=True)
class PhotoEdit:
    """Feature 017 (data-model.md PhotoEdit): quarter turns clockwise on top of the EXIF
    orientation, and an optional crop. ``PhotoEdit()`` is no edit."""

    turns: int = 0
    crop: CropRect | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "turns", int(self.turns) % 4)

    @property
    def is_none(self) -> bool:
        return self.turns == 0 and self.crop is None


NO_EDIT = PhotoEdit()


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
    shot: ShotInfo | None = None  # feature 004: how the camera took it (metadata pass / catalog)
    edit: PhotoEdit = NO_EDIT  # feature 017: rotation and crop (catalog, never the files)

    def __post_init__(self) -> None:
        self.mark = validate_mark(self.mark)
        self.rating = validate_rating(self.rating)
        if not any(f.is_image for f in self.files):
            raise ValueError(f"item {self.base_key!r} needs at least one JPEG or RAW file")
        if not 1 <= self.orientation <= 8:
            self.orientation = 1

    # -- derived -------------------------------------------------------------------------

    @property
    def subfolder(self) -> str:
        """Feature 012 (data-model.md Item.subfolder): the folder below the opened one that holds
        this photo, original case ("" for the opened folder's own photos)."""
        name = self.files[0].name if self.files else ""
        i = name.rfind("/")
        return name[:i] if i >= 0 else ""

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

    @property
    def signature(self) -> str:
        """Primary file name, size and mtime: cached analysis is valid while it is unchanged."""
        src = self.preview_source
        return f"{src.name}:{src.size_bytes}:{src.mtime_ns}"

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
    folder_sections: bool = True  # feature 015: subfolders separated (feature 012) or as one folder
    roots: list[Path] = field(default_factory=list)  # feature 016: folders added to the session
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

    def shot(self, key: str) -> ShotInfo | None:
        """The item's ShotInfo (feature 004), ``None`` until the metadata pass has read it."""
        for it in self.items:
            if it.base_key == key:
                return it.shot
        return None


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


# --------------------------------------------------------------------------------------------
# Feature 004: image types and stacks (specs/004-image-type-recognition/data-model.md)
# --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ShotInfo:
    """What the camera recorded about how a photo was taken (data-model.md ShotInfo)."""

    make: str | None = None
    model: str | None = None
    serial: str | None = None
    exposure_time: float | None = None  # seconds
    f_number: float | None = None
    iso: int | None = None
    exposure_bias: float | None = None  # EV
    focal_length: float | None = None  # mm
    focus_distance: float | None = None  # metres or a maker's relative focus position
    drive: Drive = Drive.UNKNOWN
    sequence: int | None = None  # 1-based position in the camera's burst / bracket
    bracket_kind: BracketKind = BracketKind.NONE
    bracket_value: float | None = None
    composite: CompositeKind = CompositeKind.NONE
    composite_frames: int | None = None
    composite_mode: str | None = None
    film_mode: int | None = None
    wb_bracket: int | None = None
    dynamic_range: int | None = None
    evidence: tuple[str, ...] = ()
    signature: str = ""
    reader_version: int = 0

    def __post_init__(self) -> None:
        object.__setattr__(self, "drive", Drive(self.drive))
        object.__setattr__(self, "bracket_kind", BracketKind(self.bracket_kind))
        object.__setattr__(self, "composite", CompositeKind(self.composite))
        object.__setattr__(self, "evidence", tuple(self.evidence))

    @property
    def body(self) -> tuple[str, str, str]:
        """Camera body identity: frames of different bodies never form a stack (FR-013)."""
        return (self.make or "", self.model or "", self.serial or "")

    @property
    def exposure_value(self) -> float | None:
        """Brightness the exposure aims for, in stops (higher = brighter photo); includes ISO."""
        if not self.exposure_time or not self.f_number or self.exposure_time <= 0 or self.f_number <= 0:
            return None
        ev = math.log2(self.exposure_time) - 2 * math.log2(self.f_number)
        if self.iso:
            ev += math.log2(self.iso / 100)
        return ev

    def to_dict(self) -> dict[str, object]:
        d = asdict(self)
        d["evidence"] = list(self.evidence)
        return d

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> ShotInfo:
        names = {f.name for f in fields(cls)}
        kwargs = {k: v for k, v in data.items() if k in names}
        ev = kwargs.get("evidence")
        kwargs["evidence"] = tuple(ev) if isinstance(ev, list | tuple) else ()
        return cls(**kwargs)  # type: ignore[arg-type]


@dataclass(frozen=True)
class Stack:
    """Frames that belong together (data-model.md Stack). ``members`` in shooting order."""

    id: str
    folder: str
    kind: StackKind
    members: tuple[str, ...]
    cover: str
    origin: StackOrigin

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", StackKind(self.kind))
        object.__setattr__(self, "origin", StackOrigin(self.origin))
        object.__setattr__(self, "members", tuple(self.members))
        if len(self.members) < 2:
            raise ValueError(f"stack {self.id!r} needs at least two members")
        if len(set(self.members)) != len(self.members):
            raise ValueError(f"stack {self.id!r} has duplicate members")
        if self.cover not in self.members:
            raise ValueError(f"stack {self.id!r}: cover {self.cover!r} is not a member")

    @property
    def is_suggestion(self) -> bool:
        return self.origin is StackOrigin.SUGGESTED

    @property
    def is_kept_by_recognition(self) -> bool:
        """CONFIRMED / USER stacks are never re-formed by recognition (FR-011)."""
        return self.origin in (StackOrigin.CONFIRMED, StackOrigin.USER)


STACK_CHANGE_LABELS = ("Confirm stack", "Make stack", "Take out of stack", "Dissolve stack", "Set cover")


@dataclass(frozen=True)
class StackChange:
    """One undoable stack edit (data-model.md StackChange); undo restores ``before``.

    Stacks only in ``before`` were removed by the change, stacks only in ``after`` were created.
    ``dismissed`` lists member sets the change marks as "do not suggest again" (FR-017).
    """

    before: tuple[Stack, ...]
    after: tuple[Stack, ...]
    label: str
    dismissed: tuple[tuple[str, ...], ...] = ()

    @property
    def item_keys(self) -> tuple[str, ...]:
        keys: dict[str, None] = {}
        for s in (*self.after, *self.before):
            keys.update(dict.fromkeys(s.members))
        return tuple(keys)


@dataclass(frozen=True)
class PanoPair:
    """Cached shift between two neighbouring photos (data-model.md PanoPair, research T6).

    ``dx`` / ``dy`` are fractions of the frame (b's content moved by that much relative to a),
    ``peak`` the phase-correlation strength. Valid while both signatures are unchanged.
    """

    a: str
    b: str
    signature_a: str
    signature_b: str
    dx: float
    dy: float
    peak: float


# --------------------------------------------------------------------------------------------
# Feature 005: faces and persons (specs/005-face-recognition/data-model.md)
# --------------------------------------------------------------------------------------------

PERSON_NAME_MAX = 120
FACE_VECTOR_BYTES = 128 * 4  # SFace description: 128 float32, little-endian


class FaceState(StrEnum):
    """data-model.md FolderFace.state."""

    UNNAMED = "UNNAMED"
    SUGGESTED = "SUGGESTED"
    NAMED = "NAMED"
    CONFIRMED = "CONFIRMED"
    IGNORED = "IGNORED"


def validate_person_name(name: str) -> str:
    """data-model.md Person.name: 1–120 characters, trimmed."""
    text = " ".join(str(name).split())
    if not text:
        raise ValueError("a person needs a name")
    if len(text) > PERSON_NAME_MAX:
        raise ValueError(f"a name has at most {PERSON_NAME_MAX} characters")
    return text


@dataclass(frozen=True)
class Person:
    """data-model.md Person: a name in the person library, shared by all folders."""

    id: str
    name: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "name", validate_person_name(self.name))


@dataclass(frozen=True)
class Face:
    """data-model.md FolderFace: one face found in one photo of a folder."""

    id: int
    folder: str
    item: str
    signature: str
    box: tuple[float, float, float, float]  # x, y, w, h as fractions of the upright photo
    landmarks: tuple[float, ...]  # 5 points (x, y), fractions
    score: float
    vector: bytes  # FACE_VECTOR_BYTES
    crop: bytes | None = None  # 96 px JPEG for the sidebar
    state: FaceState = FaceState.UNNAMED
    person_id: str | None = None
    similarity: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "state", FaceState(self.state))
        if len(self.vector) != FACE_VECTOR_BYTES:
            raise ValueError("a face description has 128 float32 values")
        if self.state in (FaceState.SUGGESTED, FaceState.NAMED, FaceState.CONFIRMED) and not self.person_id:
            raise ValueError(f"a {self.state.value.lower()} face needs a person")
        if self.state in (FaceState.UNNAMED, FaceState.IGNORED) and self.person_id:
            raise ValueError(f"an {self.state.value.lower()} face has no person")

@dataclass(frozen=True)
class ExampleFace:
    """data-model.md ExampleFace: comparison data only, no image."""

    person_id: str
    vector: bytes
    year: int | None = None
    source: str = ""


@dataclass(frozen=True)
class PeopleChange:
    """One undoable people edit (data-model.md PeopleChange); undo restores ``before``.

    ``faces_*`` are full face records, ``persons_*`` person records (a person only in
    ``persons_before`` was removed, only in ``persons_after`` created); ``rejections_added`` are
    (face id, person id) pairs this change records as "not this person".
    """

    faces_before: tuple[Face, ...]
    faces_after: tuple[Face, ...]
    label: str
    persons_before: tuple[Person, ...] = ()
    persons_after: tuple[Person, ...] = ()
    rejections_added: tuple[tuple[int, str], ...] = ()

    @property
    def item_keys(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(f.item for f in (*self.faces_after, *self.faces_before)))


class SuggestionStatus(StrEnum):
    """Feature 006, data-model.md SuggestionState.state."""

    CONFIRMED = "CONFIRMED"  # rejected from the "Suggested to remove" section (stays there)
    DISMISSED = "DISMISSED"  # taken back: not suggested again for ``reasons``


@dataclass(frozen=True)
class SuggestionState:
    """data-model.md SuggestionState: the user's answer to a removal suggestion."""

    state: SuggestionStatus
    reasons: tuple[str, ...]
    signature: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "state", SuggestionStatus(self.state))
        object.__setattr__(self, "reasons", tuple(self.reasons))


@dataclass(frozen=True)
class EditChange:
    """Feature 017 (data-model.md EditChange): rotation / crop of photos, one undo step."""

    edits: Mapping[str, tuple[PhotoEdit, PhotoEdit]]  # key -> (before, after)
    label: str = "Edit"

    @property
    def item_keys(self) -> tuple[str, ...]:
        return tuple(self.edits)


@dataclass(frozen=True)
class SuggestionChange:
    """One undoable answer to removal suggestions (data-model.md SuggestionChange): marks and
    suggestion states change together; undo restores both. ``mark_after`` None = marks unchanged;
    a state of None = no state (an open suggestion again)."""

    item_keys: tuple[str, ...]
    marks_before: Mapping[str, Mark]
    mark_after: Mark | None
    states_before: Mapping[str, SuggestionState | None]
    states_after: Mapping[str, SuggestionState | None]
    label: str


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
    shot: ShotInfo | None = None  # feature 004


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


