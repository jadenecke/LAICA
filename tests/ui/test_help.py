"""Help menu, Quick Start, About, "?" sheet footer and empty-page hint (US1; T010)."""

from __future__ import annotations

import importlib.metadata
from pathlib import Path

from PySide6.QtWidgets import QLabel

from laica.ui import help_content
from laica.ui.main_window import MainWindow


def _menu_texts(window: MainWindow, menu: str) -> list[str]:
    return [a.text() for a in window.menus[menu].actions() if not a.isSeparator()]


def test_help_menu_entries(window: MainWindow) -> None:
    texts = _menu_texts(window, "Help")
    ref = window.registry.action("help.reference").shortcut_label()
    qs = window.registry.action("help.quick_start").shortcut_label()
    assert f"Keyboard Shortcuts\t{ref}" in texts
    assert any(t.startswith("Quick Start\t") and t.endswith(qs) for t in texts)
    assert any(t.startswith("Show shortcut sheet") for t in texts)
    assert "About LAICA" in texts


def test_quick_start_keys_resolve(window: MainWindow) -> None:
    ids = help_content.placeholder_ids(help_content.QUICK_START_TEMPLATE)
    assert {"file.open", "cull.keep", "cull.reject", "loupe.toggle", "cull.finalize"} <= ids
    for aid in ids:
        assert window.registry.action(aid).chords, aid
    html = help_content.render_quick_start(window.registry)
    assert "{key:" not in html
    assert window.registry.action("cull.keep").shortcut_label() in html


def test_quick_start_dialog(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    dialog = window.open_quick_start()
    qtbot.waitUntil(dialog.isVisible)
    assert "keeps" in dialog.browser.toPlainText()
    dialog.close()


def test_about_offline(qtbot, window: MainWindow) -> None:  # noqa: ANN001
    # pytest-socket blocks the network for the whole suite; About must not need it.
    dialog = window.open_about()
    qtbot.waitUntil(dialog.isVisible)
    text = dialog.text()
    assert importlib.metadata.version("laica") in text
    assert "entirely on this computer" in text
    for name, _licence in help_content.LICENCES:
        assert name in text
    dialog.close()


def test_sheet_footer_names_reference(window: MainWindow) -> None:
    window.overlay.rebuild()
    label = window.registry.action("help.reference").shortcut_label()
    texts = " ".join(lbl.text() for lbl in window.overlay.findChildren(QLabel))
    assert "Keyboard Shortcuts" in texts and label in texts


def test_empty_page_hint(window: MainWindow) -> None:
    text = window.empty_label.text()
    assert window.registry.action("file.open").shortcut_label() in text
    assert window.registry.action("help.reference").shortcut_label() in text
    assert "?" in text


# -- feature 008 (T017): every key in the README's key table exists ------------------------------

_KEY_NAMES = {"Esc": "Escape", "+": "Plus", "−": "Minus", "↓": "Down", "↑": "Up", "→": "Right", "←": "Left",
              "/": "Slash"}


def _readme_keys() -> list[tuple[str, str]]:
    """(action text, key spec) for every key in README.md's "Action | Key" table."""
    import re

    root = Path(__file__).resolve().parents[2]
    lines = (root / "README.md").read_text().splitlines()
    start = lines.index("| Action | Key |")
    out = []
    for line in lines[start + 2:]:
        if not line.startswith("|"):
            break
        action, keys = (c.strip() for c in line.strip("|").split("|"))
        for token in re.split(r" / |, ", keys):
            token = token.strip().replace("Ctrl/⌘+", "Mod+")
            m = re.fullmatch(r"(.*?)(\d)…(\d)", token)
            parts = [f"{m.group(1)}{d}" for d in range(int(m.group(2)), int(m.group(3)) + 1)] if m else [token]
            for part in parts:
                *mods, key = part.split("+") if not part.endswith("+") else [*part[:-1].split("+")[:-1], "+"]
                key = _KEY_NAMES.get(key, key)
                out.append((action, "+".join([*mods, key]) if mods else key))
    return out


def test_readme_keys_exist(window: MainWindow) -> None:
    from laica.ui.shortcuts import ALL_CONTEXTS, chord

    keys = _readme_keys()
    assert len(keys) > 60
    missing = [(a, k) for a, k in keys
               if not any(window.registry.binding(ctx, chord(k)) is not None for ctx in ALL_CONTEXTS)]
    assert not missing, missing
