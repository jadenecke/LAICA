"""Dark, minimal theme (constitution Principle IX): the image is the focus."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QFontMetrics, QPalette
from PySide6.QtWidgets import QApplication

BG = "#151618"
SURFACE = "#1d1f22"
SURFACE_HI = "#26292d"
BORDER = "#2f3337"
TEXT = "#e6e6e6"
TEXT_DIM = "#9aa0a6"
ACCENT = "#4c9aff"
KEEP = "#3ecf8e"
REJECT = "#ff5c5c"
STAR = "#ffc940"
# Feature 003 (research G7): bands behind photo groups, ~11–14 % lighter than BG.
GROUP_TINT_A = "#272a2f"
GROUP_TINT_B = "#2f3238"
GROUP_CURRENT = "#2d3b4e"  # band of the group the selected photo belongs to
GROUP_DROP = "#36485f"
TYPE_BADGE = "#c9b3ff"  # feature 004: image-type badge text (camera marking)
TYPE_SUGGESTED = "#ffd27a"  # badge text of a stack LAICA suggests
SUGGEST = "#ff9f43"  # feature 006: a removal suggestion (distinct from a reject, Principle II)
SECTION_BAND = "#33281f"  # band of the "Suggested to remove" section
FOLDER_HEADING = "#2a3442"  # feature 012: a subfolder's heading line (stronger than a day mark)
SUBJECT = "#c792ea"  # feature 007: the main subject's outline
OBJECT = "#e0e0e0"  # feature 007: named object frames
MASK_ACCENT = "#3ee07a"  # sharpness mask, default colour
MASK_CONTRAST = "#ff2fd0"  # sharpness mask on bright photos
SELECTED_CELL = "#3a3e45"  # a selected photo's cell (lighter than the bands)  # band of the group a drag would drop into

STYLE_SHEET = f"""
QWidget {{ color: {TEXT}; font-size: 13px; }}
QMainWindow, QDialog {{ background: {BG}; }}
QMenuBar {{ background: {BG}; border: none; }}
QMenuBar::item:selected {{ background: {SURFACE_HI}; }}
QMenu {{ background: {SURFACE}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 5px 24px 5px 16px; border-radius: 4px; }}
QMenu::item:selected {{ background: {SURFACE_HI}; }}
QMenu::item:disabled {{ color: #5c6168; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QStatusBar {{ background: {BG}; color: {TEXT_DIM}; border-top: 1px solid {BORDER}; }}
QStatusBar QLabel {{ color: {TEXT_DIM}; padding: 0 8px; }}
QListView {{ background: {BG}; border: none; outline: none; }}
QTreeWidget {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 6px; outline: none; }}
QTreeWidget::item {{ padding: 3px; }}
QTreeWidget::item:selected {{ background: {SURFACE_HI}; color: {TEXT}; }}
QHeaderView::section {{ background: {SURFACE}; color: {TEXT_DIM}; border: none; padding: 4px; }}
QPushButton {{
    background: {SURFACE_HI}; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 14px;
}}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton:default {{ border-color: {ACCENT}; }}
QPushButton#danger {{ background: #5a1f22; border-color: {REJECT}; }}
QPushButton:disabled, QPushButton#danger:disabled {{
    background: {SURFACE}; border-color: {BORDER}; color: {TEXT_DIM};
}}
QPushButton#chip {{
    background: transparent; border: 1px solid {BORDER}; border-radius: 10px; padding: 1px 7px;
    font-size: 12px; color: {TEXT_DIM};
}}
QLineEdit#groupName {{
    background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 1px 2px;
    font-size: 15px; font-weight: 600;
}}
QLineEdit#groupName:focus {{ background: {SURFACE}; border-color: {ACCENT}; }}
QLineEdit#groupName:hover {{ border-color: {BORDER}; }}
QLineEdit#groupNameInline {{
    background: {SURFACE}; border: 1px solid {ACCENT}; border-radius: 4px; padding: 1px 4px;
    font-size: 15px; font-weight: 600;
}}
QPushButton#chip:hover {{ border-color: {ACCENT}; color: {TEXT}; }}
QPushButton#chip:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: #0d0e10; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    width: 12px; margin: -5px 0; border-radius: 6px; background: {TEXT_DIM};
}}
QCheckBox {{ spacing: 8px; }}
QLabel#dim {{ color: {TEXT_DIM}; }}
QFrame#banner {{ background: {SURFACE_HI}; border-bottom: 1px solid {BORDER}; }}
QToolTip {{ background: {SURFACE}; color: {TEXT}; border: 1px solid {BORDER}; }}
QScrollArea#sidebar {{ background: {SURFACE}; border: none; border-left: 1px solid {BORDER}; }}
QWidget#sidebarBody, QWidget#sidebarSection, QScrollArea#sidebarSectionArea {{ background: {SURFACE}; border: none; }}
QLabel#sidebarHeading {{ color: {TEXT_DIM}; font-size: 11px; font-weight: 600; letter-spacing: 1px; }}
QLabel#sidebarTitle {{ font-size: 15px; font-weight: 600; }}
QFrame#sidebarRule {{ background: {BORDER}; border: none; }}
QProgressBar {{ background: {BORDER}; border: none; border-radius: 2px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}
"""


def warm_fonts(app: QApplication) -> None:
    """Resolve the application font once, at start-up.

    The first text measurement can make Qt build its font-alias table (100–250 ms when the
    platform's default family is missing, e.g. "Sans Serif" on minimal setups). Doing it here keeps
    that cost out of the first folder load (FR-030).
    """
    QFontMetrics(app.font()).horizontalAdvance("LAICA 0123456789")
    bold = QFont(app.font())
    bold.setBold(True)
    QFontMetrics(bold).horizontalAdvance("LAICA 0123456789")


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: SURFACE,
        QPalette.ColorRole.AlternateBase: SURFACE_HI,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE_HI,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.ToolTipBase: SURFACE,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.PlaceholderText: TEXT_DIM,
    }
    for role, color in roles.items():
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(STYLE_SHEET)


def resized_font(font: QFont, delta: float, minimum: float = 8.0, bold: bool | None = None) -> QFont:
    """Copy of ``font`` grown/shrunk by ``delta`` points, whether it is sized in points or pixels."""
    f = QFont(font)
    if f.pointSizeF() > 0:
        f.setPointSizeF(max(minimum, f.pointSizeF() + delta))
    elif f.pixelSize() > 0:
        f.setPixelSize(max(int(minimum * 4 / 3), round(f.pixelSize() + delta * 4 / 3)))
    if bold is not None:
        f.setBold(bold)
    return f
