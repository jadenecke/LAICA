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

from laica.core.folders import subfolder_of

DIM = 512
# Both model versions (research R1, R2); another value means "describe again".
MODEL_ID = "clip-vitb32-datacompxl-int8+florence2-base-int8:2"  # :2 adds the detailed description
# A row with only the image vector (first pass; its sentences follow in the second pass).
VECTOR_MODEL_ID = "clip-vitb32-datacompxl-int8:vector"

Vec = NDArray[np.float32]


@dataclass(frozen=True)
class Description:
    key: str
    signature: str
    vector: Vec  # data-model.md Description.vector: 512, L2-normalised
    caption: str | None  # data-model.md Description.caption: one sentence, stripped (None: not yet)
    detail: str = ""  # data-model.md Description.detail: two or three sentences ("" = none)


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


_DETAIL_LEADS = ("the image shows ", "this image shows ", "the image is ", "the picture shows ",
                 "in this image, ", "in the image, ")


def clean_detail(text: str) -> str:
    """The detailed description without "The image shows" at the start (the sidebar says it is a
    description); sentences as the model wrote them."""
    text = " ".join(re.sub(r"<[^>]*>", " ", text).split())
    low = text.lower()
    for lead in _DETAIL_LEADS:
        if low.startswith(lead) and len(text) > len(lead):
            text = text[len(lead):]
            break
    return clean_caption(text)


class DescriptionIndex:
    """The described photos of one folder: keys, an ``n × 512`` matrix and the captions.

    A photo is in the index once it has its vector; its sentences may follow later
    (``captioned``)."""

    def __init__(self) -> None:
        self.keys: list[str] = []
        self._row: dict[str, int] = {}
        self.matrix: Vec = np.zeros((0, DIM), dtype=np.float32)
        self.captions: dict[str, str] = {}
        self.details: dict[str, str] = {}
        self.signatures: dict[str, str] = {}

    @classmethod
    def from_rows(cls, rows: Mapping[str, tuple[str, str, bytes, str, str]], current: Mapping[str, str],
                  model: str = MODEL_ID) -> DescriptionIndex:
        """Rows from the catalog; only those whose signature and model still match ``current``
        (item key → signature) are kept (data-model.md Description.signature, .model). A
        vector-only row (``VECTOR_MODEL_ID``) gives a photo without its sentences yet."""
        idx = cls()
        idx.add(Description(k, sig, unpack(blob), caption if m == model else None, detail if m == model else "")
                for k, (sig, m, blob, caption, detail) in rows.items()
                if m in (model, VECTOR_MODEL_ID) and current.get(k) == sig)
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
            if d.caption is not None:
                self.captions[d.key] = d.caption
                self.details[d.key] = d.detail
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

    def captioned(self, key: str) -> bool:
        """The photo's sentences are known (the second pass is done for it)."""
        return key in self.captions

    def set_caption(self, key: str, caption: str, detail: str) -> None:
        """The sentences of a photo that already has its vector."""
        if key in self._row:
            self.captions[key] = caption
            self.details[key] = detail

    def caption_of(self, key: str) -> str | None:
        return self.captions.get(key)

    def detail_of(self, key: str) -> str | None:
        return self.details.get(key)

    def text_of(self, key: str) -> str:
        """Caption and detailed description together (for matching words)."""
        return f"{self.captions.get(key) or ''} {self.details.get(key) or ''}"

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


# Words that never tell two groups apart (function words and what every description says).
_PLAIN = {
    "the", "and", "with", "are", "was", "were", "has", "have", "been", "being", "its", "this", "that",
    "these", "those", "there", "their", "them", "they", "which", "while", "from", "into", "onto", "over",
    "under", "above", "below", "behind", "front", "side", "top", "bottom", "left", "right", "center",
    "centre", "middle", "near", "next", "around", "against", "also", "some", "other", "each", "one",
    "two", "three", "several", "various", "variety", "different", "image", "picture", "photo", "shows",
    "shown", "appears", "appear", "seems", "seem", "likely", "possibly", "visible", "taken", "view",
    "perspective", "angle", "close", "background", "foreground", "overall", "look", "looking", "giving",
    "creating", "made", "set", "slightly", "very", "both", "can", "could", "may", "might", "her", "his",
    "out", "not", "all", "any", "more", "most", "than", "then", "what", "where", "who", "whose",
    "composed", "consists", "consisting", "featuring", "features", "feature", "include", "includes",
    "including", "arranged", "placed", "covered", "filled", "shades", "tones", "colors", "colours",
    "color", "colour", "colored", "coloured", "design", "piece", "part", "area", "surface", "texture",
    "scene", "setting", "atmosphere", "effect", "unique", "interesting", "beautiful", "nice",
}


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) >= 3 and w not in _PLAIN]


def _distinguishing(groups: Sequence[list[str]], index: DescriptionIndex, name: str) -> list[str]:
    """Per group (its member keys), a word of its descriptions that the others' do not share
    ("" when there is none): a word in at least half of the group's photos and in under half of
    every other group's photos; the most common one, ties in the order of the first description."""
    taken = set(_words(name))
    shares: list[dict[str, float]] = []
    for keys in groups:
        count: dict[str, int] = {}
        for k in keys:
            for w in dict.fromkeys(_words(index.text_of(k))):
                count[w] = count.get(w, 0) + 1
        shares.append({w: c / len(keys) for w, c in count.items() if w not in taken})
    out: list[str] = []
    for i, keys in enumerate(groups):
        order: dict[str, int] = {}
        for n, w in enumerate(_words(index.text_of(keys[0]))):
            order.setdefault(w, n)
        best = [w for w, share in shares[i].items() if share >= 0.5
                and all(other.get(w, 0.0) < 0.5 for j, other in enumerate(shares) if j != i)]
        best.sort(key=lambda w: (-shares[i][w], order.get(w, 1 << 20), w))
        out.append(best[0] if best else "")
    return out


def content_names(groups: Sequence[GroupRef], index: DescriptionIndex,
                  representative: Callable[[str], str] | None = None,
                  per_folder: bool = True) -> dict[str, tuple[str, str]]:
    """``group id → (name, source key)`` for groups whose members are all described.

    The source is the member closest to the group's mean vector (data-model.md
    Content name.source_key). Names are unique in each folder (Content name.name; feature 012:
    the subfolder's label in front makes them unique across folders): groups with
    the same name get a word that tells them apart ("Rug on a wooden floor · checkered"), else
    their start time; a number when even that repeats. ``representative`` maps a member key to
    the key whose description counts (a stack's cover); default: the key itself.
    """
    rep = representative or (lambda k: k)
    out: dict[str, tuple[str, str]] = {}
    members: dict[str, list[str]] = {}
    for g in groups:
        keys = list(dict.fromkeys(rep(k) for k in g.members))
        if not keys or not all(index.captioned(k) for k in keys):
            continue
        vecs = np.stack([index.vector_of(k) for k in keys])  # type: ignore[misc]
        mean = normalise(vecs.mean(axis=0))
        source = keys[int(np.argmax(vecs @ mean))]
        name = name_from(index.caption_of(source) or "")
        if name:
            out[g.group_id] = (name, source)
            members[g.group_id] = [source, *(k for k in keys if k != source)]
    by_name: dict[tuple[str, str], list[GroupRef]] = {}
    for g in groups:
        if g.group_id in out:
            by_name.setdefault((subfolder_of(g.members[0]) if per_folder else "", out[g.group_id][0].lower()), []).append(g)
    for same in by_name.values():
        if len(same) < 2:
            continue
        name = out[same[0].group_id][0]
        words = _distinguishing([members[g.group_id] for g in same], index, name)
        for g, word in zip(same, words, strict=True):
            out[g.group_id] = (f"{name} · {word or g.time_label}", out[g.group_id][1])
    seen: dict[tuple[str, str], int] = {}
    for g in groups:  # still the same (e.g. the same start time on two days): number them
        if g.group_id not in out:
            continue
        name, source = out[g.group_id]
        slot = (subfolder_of(g.members[0]) if per_folder else "", name.lower())
        n = seen[slot] = seen.get(slot, 0) + 1
        if n > 1:
            out[g.group_id] = (f"{name} ({n})", source)
    return out
