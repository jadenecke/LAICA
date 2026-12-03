"""Everything LAICA stores about one person, as text (feature 005, person library: "Stored data").

Shows the background data, not the photos: the person record, the example faces that recognise
the person in other folders (128 numbers each), every face linked to the person in a folder
(its numbers, position, detection score, state) and the "not this person" answers. Face
thumbnails are stored for faces in folders; they are listed by size only.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from PySide6.QtGui import QFontDatabase, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from laica.core.faces import EXAMPLES_MAX, EXAMPLES_STORE_ALL, choose_examples, is_auto_name

STATE_WORDS = {"NAMED": "named by you", "CONFIRMED": "suggestion confirmed", "SUGGESTED": "suggested",
               "UNNAMED": "unnamed", "IGNORED": "ignored"}


def _numbers(blob: bytes, per_line: int = 8, indent: str = "      ") -> list[str]:
    v = np.frombuffer(bytes(blob), dtype="<f4")
    return [indent + " ".join(f"{x:+.4f}" for x in v[i:i + per_line]) for i in range(0, len(v), per_line)]


def _list(text: str) -> str:
    try:
        return ", ".join(f"{float(x):.3f}" for x in json.loads(text))
    except (ValueError, TypeError):
        return str(text)


def person_report(record: Mapping[str, Any]) -> str:
    """The stored data of ``PeopleStore.person_record`` as readable text."""
    person = record.get("person")
    if person is None:
        return "This person is no longer in the library."
    name = person["name"]
    examples: Sequence[Mapping[str, Any]] = record.get("examples", [])
    faces: Sequence[Mapping[str, Any]] = record.get("faces", [])
    rejections: Sequence[Mapping[str, Any]] = record.get("rejections", [])
    out = [
        f"PERSON  {name}",
        f"  Internal id:   {person['id']}",
        f"  Name:          {'a placeholder LAICA gave (rename it to name the person)' if is_auto_name(name) else 'given by you'}",
        f"  Created:       {person['created_at']}",
        f"  Last changed:  {person['updated_at']}",
        f"  Stored in:     {record.get('path', '')}",
        "",
        f"EXAMPLE FACES  {len(examples)} — {min(len(examples), EXAMPLES_MAX)} of them (marked ●) recognise "
        f"{name} in other folders",
        "  Each is a description of a face as 128 numbers (512 bytes); no picture is kept.",
    ]
    if EXAMPLES_STORE_ALL:
        out.append(f"  For calibration, every named / confirmed face is kept; recognition uses up to {EXAMPLES_MAX}.")
    used = set(choose_examples([bytes(e["vector"]) for e in examples], EXAMPLES_MAX)) if examples else set()
    for i, e in enumerate(examples):
        mark = "●" if i in used else "○"
        out.append(f"  {mark} #{e['position'] + 1}  year {e['year'] or '—'}  from {e['source'] or '—'}")
        out.extend(_numbers(e["vector"]))
    folders = sorted({f["folder"] for f in faces})
    out += ["", f"FACES IN FOLDERS  {len(faces)} in {len(folders)} folder{'s' if len(folders) != 1 else ''}",
            "  Found by LAICA in your photos and linked to this person. Each keeps the 128 numbers, where",
            "  the face is in the photo (fractions of width / height), the detector's score and a small",
            "  face thumbnail (listed by size only)."]
    for folder in folders:
        out += ["", f"  {folder}"]
        for f in (f for f in faces if f["folder"] == folder):
            sim = f"  similarity {f['similarity']:.3f}" if f["similarity"] is not None else ""
            crop = f"  thumbnail {len(f['crop']) / 1024:.1f} KB JPEG" if f["crop"] is not None else "  no thumbnail"
            out += [f"    {f['item']}  face {f['id']}  {STATE_WORDS.get(f['state'], f['state'])}"
                    f"  score {f['score']:.3f}{sim}{crop}",
                    f"      box (x, y, w, h): {_list(f['box'])}",
                    f"      landmarks (eyes, nose, mouth corners): {_list(f['landmarks'])}",
                    f"      file signature: {f['signature']}",
                    "      description:"]
            out.extend(_numbers(f["vector"], indent="        "))
    out += ["", f"“NOT THIS PERSON” ANSWERS  {len(rejections)}",
            "  Faces you said are not this person; they are never suggested as this person again."]
    for r in rejections:
        where = f"{r['folder']} · {r['item']}" if r["folder"] else "(face no longer stored)"
        out.append(f"    face {r['face_id']}  {where}")
    out += ["", "Deleting the person in the library removes all of the above from this computer."]
    return "\n".join(out)


class PersonDataDialog(QDialog):
    def __init__(self, parent: QWidget, title: str, text: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Stored data · {title}")
        self.resize(760, 620)
        lay = QVBoxLayout(self)
        intro = QLabel("Everything LAICA keeps about this person in its people database on this computer.")
        intro.setObjectName("dim")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.text = QPlainTextEdit(text)
        self.text.setReadOnly(True)
        self.text.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.text.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        lay.addWidget(self.text, 1)
        buttons = QHBoxLayout()
        copy = QPushButton("Copy all")
        copy.setAutoDefault(False)
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(self.text.toPlainText()))
        buttons.addWidget(copy)
        buttons.addStretch(1)
        close = QPushButton("Close  Esc")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        lay.addLayout(buttons)
