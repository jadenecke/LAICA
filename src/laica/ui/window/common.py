"""Constants and small helpers shared by the main window and its mixins (feature 008)."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

from laica.core.models import (
    Item,
)
from laica.core.similarity import DESCRIPTOR_VERSION, Descriptor
from laica.imaging.decode_pool import (
    descriptor_signature,
)

EMPTY_PAGE, GALLERY_PAGE, LOUPE_PAGE, COMPARE_PAGE = 0, 1, 2, 3
TYPE_FILTER_BY_CHIP = {"HDR": "composites", "Brackets": "brackets", "Panoramas": "panoramas", "Plain": "plain"}
TYPE_CHIPS_BY_FILTER = {v: k for k, v in TYPE_FILTER_BY_CHIP.items()}
META_BATCH = 25  # items per metadata job (one process round trip, one GUI delivery)
FIRST_PAINT_GRACE_MS = 100  # background work waits for the gallery's first paint
EXPOSURE_CACHE_SIZE = 2000
DEVELOP_DELAY_MS = 300  # full RAW processing starts this long after the last zoom change
EXPOSURE_DELAY_MS = 150  # gallery: exposure data for the sidebar once navigation pauses
DESC_BATCH = 32  # photos per similarity-descriptor job (feature 003, research G3)
DESC_DEFER_MS = 3000  # feature 008: the analysis waits at most this long for the large view's photos
PANO_BATCH = 32  # neighbour pairs per panorama-shift job (feature 004, research T6)
REGROUP_DELAY_MS = 250  # new descriptors are applied to the grouping in bursts, not one by one


def valid_descriptors(items: list[Item], stored: dict[str, tuple[str, Descriptor]]) -> dict[str, Descriptor | None]:
    """Stored descriptors whose photo is unchanged and whose version is current (FR-006)."""
    result: dict[str, Descriptor | None] = {}
    for it in items:
        row = stored.get(it.base_key)
        if row is not None and row[0] == descriptor_signature(it) and row[1].version == DESCRIPTOR_VERSION:
            result[it.base_key] = row[1]
    return result


class InfoBanner(QFrame):
    """A slim, non-blocking message bar above the gallery."""

    def __init__(self, text: str, on_close: Callable[[], None] | None = None) -> None:
        super().__init__()
        self.setObjectName("banner")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 6, 8, 6)
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        lay.addWidget(self.label, 1)
        close = QPushButton("✕")
        close.setFlat(True)
        close.setFixedWidth(28)
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(self.close_banner)
        lay.addWidget(close)
        self._on_close = on_close

    def close_banner(self) -> None:
        self.hide()
        self.deleteLater()
        if self._on_close:
            self._on_close()


# Model analyses and measurements share one lane: together at most ANALYSIS_JOBS run at a time,
# so previews and thumbnails keep the CPU while browsing (feature 007 perf). Descriptors and
# panorama shifts stay in the background lane (grouping needs them first).
ANALYSIS_KINDS = ("face", "focus", "quality", "subjects", "subject_focus", "describe")
ANALYSIS_JOBS = 1
SUBJECT_KINDS = ("subjects", "subject_focus")  # their own lane while idle when the GPU runs them
BACKGROUND_ACTIVE = 2  # low-priority jobs at once while the user works (thumbnails off screen,
#                        descriptors, panoramas, duplicates); while idle all but one decode process


