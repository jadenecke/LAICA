"""Image descriptions (feature 010, specs/010-image-descriptions/data-model.md): the image vector
for text search and the generated English sentence per culling unit, the in-memory index over a
folder, and the content names of groups (contracts/search-and-names.md "Content names").

Pure: no Qt, no model runtime.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

DIM = 512
# Both model versions (research R1, R2); another value means "describe again".
MODEL_ID = "clip-vitb32-datacompxl-int8+florence2-base-int8:1"

Vec = NDArray[np.float32]


@dataclass(frozen=True)
class Description:
    key: str
    signature: str
    vector: Vec  # data-model.md Description.vector: 512, L2-normalised
    caption: str  # data-model.md Description.caption: one sentence, stripped


def normalise(v: NDArray[np.floating]) -> Vec:
    v = np.asarray(v, dtype=np.float32).reshape(-1)
    n = float(np.linalg.norm(v))
    return (v / n).astype(np.float32) if n > 0 else v


def pack(vector: NDArray[np.floating]) -> bytes:
    """512 × float16 (data-model.md Description.vector)."""
    v = normalise(vector)
    if v.shape != (DIM,):
        raise ValueError(f"vector must have {DIM} values, got {v.shape}")
    return v.astype("<f2").tobytes()


def unpack(blob: bytes) -> Vec:
    v = np.frombuffer(blob, dtype="<f2").astype(np.float32)
    if v.shape != (DIM,):
        raise ValueError("bad vector blob")
    return normalise(v)


def clean_caption(text: str) -> str:
    """One sentence, single spaces, no special tokens left, ends with a full stop."""
    text = re.sub(r"<[^>]*>", " ", text)
    text = " ".join(text.split()).strip()
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else text + "."


class DescriptionIndex:
    """The described photos of one folder: keys, an ``n × 512`` matrix and the captions."""

    def __init__(self) -> None:
        self.keys: list[str] = []
        self._row: dict[str, int] = {}
        self.matrix: Vec = np.zeros((0, DIM), dtype=np.float32)
        self.captions: dict[str, str] = {}
        self.signatures: dict[str, str] = {}

    @classmethod
    def from_rows(cls, rows: Mapping[str, tuple[str, str, bytes, str]], current: Mapping[str, str],
                  model: str = MODEL_ID) -> DescriptionIndex:
        """Rows from the catalog; only those whose signature and model still match ``current``
        (item key → signature) are kept (data-model.md Description.signature, .model)."""
        idx = cls()
        idx.add(Description(k, sig, unpack(blob), caption)
                for k, (sig, m, blob, caption) in rows.items()
                if m == model and current.get(k) == sig)
        return idx

    def add(self, items: Iterable[Description]) -> None:
        new: list[Vec] = []
        for d in items:
            row = self._row.get(d.key)
            if row is not None:
                self.matrix[row] = normalise(d.vector)
            else:
                self._row[d.key] = self.matrix.shape[0] + len(new)
                new.append(normalise(d.vector))
                self.keys.append(d.key)
            self.captions[d.key] = d.caption
            self.signatures[d.key] = d.signature
        if new:
            self.matrix = np.vstack([self.matrix, np.stack(new)]).astype(np.float32)

    def __contains__(self, key: object) -> bool:
        return key in self._row

    def __len__(self) -> int:
        return len(self.keys)

    def vector_of(self, key: str) -> Vec | None:
        row = self._row.get(key)
        return None if row is None else self.matrix[row]

    def caption_of(self, key: str) -> str | None:
        return self.captions.get(key)

    def row_of(self, key: str) -> int | None:
        return self._row.get(key)


# --------------------------------------------------------------------------------------------
# Content names (US3, research R7, contracts/search-and-names.md)
# --------------------------------------------------------------------------------------------

_ARTICLES = {"a", "an", "the"}
_LEADING = ("there is ", "there are ", "this is ", "this image shows ", "the image shows ",
            "an image of ", "a picture of ", "a photo of ", "a close up of ", "a close-up of ")
_CUTS = (",", " that ", " while ", " which ", " who ")
_FILLERS = {"is", "are", "standing", "sitting", "looking", "posing", "smiling", "holding"}
_TRAILING = {"of", "on", "in", "at", "with", "and", "to", "for", "from", "by", "near", "under",
             "behind", "next", "front", "down", "up", "over", "into", "through", "across", "along",
             "around", *_ARTICLES}
MAX_NAME_WORDS = 4


def name_from(caption: str) -> str:
    """A group name of at most four content words from a caption ("" when nothing is left)."""
    text = " " + " ".join(caption.lower().replace(".", " ").split()) + " "
    text = text.strip()
    changed = True
    while changed:
        changed = False
        for lead in _LEADING:
            if text.startswith(lead):
                text, changed = text[len(lead):], True
        first, _sep, rest = text.partition(" ")
        if first in _ARTICLES and rest:
            text, changed = rest, True
    padded = f" {text} "
    cut = min((i for i in (padded.find(c) for c in _CUTS) if i > 0), default=len(padded))
    words = padded[:cut].split()
    words = [w for w in words if w not in _FILLERS]
    kept: list[str] = []
    content = 0
    for w in words:
        if w not in _ARTICLES and w not in _TRAILING:
            if content == MAX_NAME_WORDS:
                break
            content += 1
        kept.append(w)
    while kept and kept[-1] in _TRAILING:
        kept.pop()
    if not kept or all(w in _TRAILING for w in kept):
        return ""
    name = " ".join(kept)
    return name[0].upper() + name[1:]


@dataclass(frozen=True)
class GroupRef:
    """What ``content_names`` needs of a group: id, members, day and start time label."""

    group_id: str
    members: tuple[str, ...]
    day: str  # e.g. "2026-06-01" (neighbours are compared within a day)
    time_label: str  # e.g. "18-40"


def content_names(groups: Sequence[GroupRef], index: DescriptionIndex,
                  representative: Callable[[str], str] | None = None) -> dict[str, tuple[str, str]]:
    """``group id → (name, source key)`` for groups whose members are all described.

    The source is the member closest to the group's mean vector (data-model.md
    Content name.source_key); neighbouring groups of the same day with the same name get their
    start time appended (Content name.name). ``representative`` maps a member key to the key
    whose description counts (a stack's cover); default: the key itself.
    """
    rep = representative or (lambda k: k)
    out: dict[str, tuple[str, str]] = {}
    for g in groups:
        keys = list(dict.fromkeys(rep(k) for k in g.members))
        if not keys or any(k not in index for k in keys):
            continue
        vecs = np.stack([index.vector_of(k) for k in keys])  # type: ignore[misc]
        mean = normalise(vecs.mean(axis=0))
        source = keys[int(np.argmax(vecs @ mean))]
        name = name_from(index.caption_of(source) or "")
        if name:
            out[g.group_id] = (name, source)
    named = [g for g in groups if g.group_id in out]
    clash: set[str] = set()
    for a, b in zip(named, named[1:], strict=False):
        if a.day == b.day and out[a.group_id][0].lower() == out[b.group_id][0].lower():
            clash.update((a.group_id, b.group_id))
    for g in named:
        if g.group_id in clash:
            name, source = out[g.group_id]
            out[g.group_id] = (f"{name} {g.time_label}", source)
    return out
