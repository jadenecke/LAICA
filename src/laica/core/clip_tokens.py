"""CLIP's byte-level BPE tokeniser (feature 010, research R5), without the ``regex`` / ``ftfy``
libraries: the split pattern is written for Python's ``re``. Pure; the merges come from
``models/clip_bpe_vocab.json``.
"""

from __future__ import annotations

import html
import json
import re
from functools import lru_cache
from pathlib import Path

CONTEXT = 77
SOT = "<|startoftext|>"
EOT = "<|endoftext|>"

# 's 't 're 've 'm 'll 'd | letters | one digit | other non-space runs (underscore included)
_PATTERN = re.compile(r"'s|'t|'re|'ve|'m|'ll|'d|[^\W\d_]+|\d|(?:[^\s\w]|_)+", re.IGNORECASE)


@lru_cache(maxsize=1)
def bytes_to_unicode() -> dict[int, str]:
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return dict(zip(bs, [chr(c) for c in cs], strict=True))


def _pairs(word: tuple[str, ...]) -> set[tuple[str, str]]:
    return {(a, b) for a, b in zip(word, word[1:], strict=False)}


def clean(text: str) -> str:
    text = html.unescape(html.unescape(text))
    return " ".join(text.split()).strip().lower()


class ClipTokenizer:
    def __init__(self, merges: list[str]) -> None:
        self.byte_encoder = bytes_to_unicode()
        pairs = [tuple(m.split()) for m in merges if m]
        vocab = list(self.byte_encoder.values())
        vocab += [v + "</w>" for v in vocab]
        vocab += ["".join(p) for p in pairs]
        vocab += [SOT, EOT]
        self.encoder = {v: i for i, v in enumerate(vocab)}
        self.ranks = {p: i for i, p in enumerate(pairs)}
        self.cache: dict[str, str] = {SOT: SOT, EOT: EOT}
        self.sot = self.encoder[SOT]
        self.eot = self.encoder[EOT]

    @classmethod
    def from_file(cls, path: Path) -> ClipTokenizer:
        return cls(json.loads(path.read_text(encoding="utf-8"))["merges"])

    def _bpe(self, token: str) -> str:
        cached = self.cache.get(token)
        if cached is not None:
            return cached
        word = (*token[:-1], token[-1] + "</w>")
        pairs = _pairs(word)
        if not pairs:
            return token + "</w>"
        while True:
            bigram = min(pairs, key=lambda p: self.ranks.get(p, float("inf")))
            if bigram not in self.ranks:
                break
            first, second = bigram
            new: list[str] = []
            i = 0
            while i < len(word):
                try:
                    j = word.index(first, i)
                except ValueError:
                    new.extend(word[i:])
                    break
                new.extend(word[i:j])
                i = j
                if word[i] == first and i < len(word) - 1 and word[i + 1] == second:
                    new.append(first + second)
                    i += 2
                else:
                    new.append(word[i])
                    i += 1
            word = tuple(new)
            if len(word) == 1:
                break
            pairs = _pairs(word)
        out = " ".join(word)
        self.cache[token] = out
        return out

    def ids(self, text: str) -> list[int]:
        """BPE ids of ``text`` without start / end tokens."""
        out: list[int] = []
        for token in _PATTERN.findall(clean(text)):
            mapped = "".join(self.byte_encoder[b] for b in token.encode("utf-8"))
            out.extend(self.encoder[t] for t in self._bpe(mapped).split(" "))
        return out

    def encode(self, text: str) -> list[int]:
        """77 ids: start, the text, end (cut so that the end token stays), zeros."""
        ids = [self.sot, *self.ids(text), self.eot]
        if len(ids) > CONTEXT:
            ids = [*ids[:CONTEXT - 1], self.eot]
        return ids + [0] * (CONTEXT - len(ids))
