"""The person library (feature 005 US4) is the "All folders" view of the People window
(``laica.ui.people_board``, change request): one window, in the board's style, for the people of
the open folder and of all folders. This module keeps the former name for callers and tests.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from laica.ui.people_board import LIBRARY, FolderRole, PeopleWindow

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

    from laica.ui.people import PeopleController

__all__ = ["FolderRole", "PersonLibraryDialog"]


class PersonLibraryDialog(PeopleWindow):
    """The People window opened on "All folders" (context B)."""

    def __init__(self, parent: QWidget, people: PeopleController) -> None:
        super().__init__(parent, people, menu_add=getattr(parent, "_menu_add", None), scope=LIBRARY)
