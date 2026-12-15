"""Synthetic descriptions for tests (feature 010, T007): unit vectors with a controlled cosine to a
query vector, captions, a fake text encoder, and storing them in the catalog before a folder opens.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import numpy as np

from laica.core.descriptions import DIM, MODEL_ID, Vec, normalise, pack
from laica.core.session_store import SessionStore


def axis(i: int) -> Vec:
    v = np.zeros(DIM, dtype=np.float32)
    v[i] = 1.0
    return v


NEUTRAL = axis(0)  # the "a photo" prompt


def toward(target: Vec, cos: float, other: int = 511) -> Vec:
    """A unit vector with cosine ``cos`` to ``target`` (the rest along axis ``other``)."""
    rest = axis(other)
    return normalise(cos * normalise(target) + float(np.sqrt(max(0.0, 1 - cos * cos))) * rest)


def photo(query: Vec, cos_query: float, cos_neutral: float = 0.2, other: int = 300) -> Vec:
    """A photo vector with given cosines to a query vector (orthogonal to NEUTRAL) and NEUTRAL."""
    q = normalise(query)
    rest = axis(other)
    s = float(np.sqrt(max(0.0, 1 - cos_query ** 2 - cos_neutral ** 2)))
    return normalise(cos_query * q + cos_neutral * NEUTRAL + s * rest)


class FakeTextEncoder:
    """``text → vector``; unknown texts map to a fixed far-away vector."""

    def __init__(self, vectors: Mapping[str, Vec]) -> None:
        self.vectors = {k: normalise(v) for k, v in vectors.items()}
        self.calls: list[str] = []

    def __call__(self, text: str) -> Vec:
        self.calls.append(text)
        if text in self.vectors:
            return self.vectors[text]
        return axis(400)


def store_descriptions(store: SessionStore, folder: Path, rows: Mapping[str, tuple[str, Vec, str]],
                       model: str = MODEL_ID) -> None:
    """``key → (signature, vector, caption)`` straight into the catalog (items must exist)."""
    store.save_descriptions(folder, [(k, sig, model, pack(v), cap, "") for k, (sig, v, cap) in rows.items()])
