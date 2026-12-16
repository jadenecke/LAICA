"""Synthetic content vectors (feature 011): unit vectors on a circle, so the content similarity
of two of them is the cosine of their angle difference. Deterministic, no model."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

DIM = 512


def at(angle: float, plane: int = 0) -> NDArray[np.float32]:
    """A unit vector at ``angle`` (radians) in the plane of axes ``2*plane`` and ``2*plane + 1``."""
    v = np.zeros(DIM, dtype=np.float32)
    v[2 * plane], v[2 * plane + 1] = math.cos(angle), math.sin(angle)
    return v


def angle_for(similarity: float) -> float:
    """The angle whose cosine is ``similarity``."""
    return math.acos(max(-1.0, min(1.0, similarity)))


def chain(keys: Sequence[str], steps: Sequence[float]) -> dict[str, NDArray[np.float32] | None]:
    """Vectors for ``keys``: the first at angle 0, each next one ``angle_for(step)`` further, so
    neighbours have content similarity ``step`` and drift away from the first photo."""
    out: dict[str, NDArray[np.float32] | None] = {}
    angle = 0.0
    for i, k in enumerate(keys):
        if i:
            angle += angle_for(steps[i - 1])
        out[k] = at(angle)
    return out

