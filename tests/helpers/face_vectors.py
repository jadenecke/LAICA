"""Synthetic SFace-like face descriptions for tests (feature 005, T005).

Real face photos are not part of the repository (privacy, licences). Recognition logic is tested
with unit vectors in 128 dimensions: faces of one person scatter around the person's centre
(cosine to each other ≈ 0.6–0.9), faces of different persons are nearly unrelated (≈ 0–0.3),
like SFace descriptions of real faces.
"""

from __future__ import annotations

import numpy as np

DIM = 128


def _unit(v: np.ndarray) -> np.ndarray:
    return (v / np.linalg.norm(v)).astype(np.float32)


def person(seed: int) -> np.ndarray:
    """A person's centre: a random unit vector."""
    return _unit(np.random.default_rng(seed).normal(size=DIM))


def faces(centre: np.ndarray, n: int, spread: float = 0.55, seed: int = 0) -> list[np.ndarray]:
    """``n`` faces of the person around ``centre``; larger ``spread`` = more varied photos."""
    rng = np.random.default_rng(seed + 7919)
    return [_unit(centre + spread * _unit(rng.normal(size=DIM))) for _ in range(n)]


def look_alike(centre: np.ndarray, sim: float, seed: int = 0) -> np.ndarray:
    """Another person's centre with cosine ``sim`` to ``centre`` (twins, siblings)."""
    rng = np.random.default_rng(seed + 104729)
    other = rng.normal(size=DIM)
    other -= other.dot(centre) * centre  # orthogonal part
    other = _unit(other)
    return _unit(sim * centre + np.sqrt(max(0.0, 1 - sim * sim)) * other)


def to_bytes(v: np.ndarray) -> bytes:
    return np.asarray(v, dtype="<f4").tobytes()


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(_unit(a), _unit(b)))
