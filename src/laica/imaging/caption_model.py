"""The caption model for feature 010 (research R2): Florence-2-base (Microsoft, MIT), ONNX files
of the ``onnx-community/Florence-2-base`` layout (vision encoder, token embeddings, text encoder,
merged decoder with past key / values), weights quantised by ``tests/tools/fetch_florence2.py``.

``caption(img)`` runs the ``<CAPTION>`` task: one short English sentence, greedy decoding without
repeating a 3-gram, at most ``MAX_NEW_TOKENS``. ``describe(img)`` also runs
``<DETAILED_CAPTION>`` (two or three sentences, at most ``MAX_DETAIL_TOKENS``) on the same image
features: the vision encoder, most of the cost, runs once. CPU through ONNX Runtime (one thread by default:
the analysis must not compete with browsing). Nothing leaves the machine.
"""

from __future__ import annotations

import threading
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from laica.core.caption_tokens import CaptionTokens
from laica.imaging.clip_model import cpu_session, model_path

VISION_FILE = "florence2_base_vision.onnx"
EMBED_FILE = "florence2_base_embed.onnx"
ENCODER_FILE = "florence2_base_encoder.onnx"
DECODER_FILE = "florence2_base_decoder.onnx"
VOCAB_FILE = "florence2_vocab.json"
FILES = (VISION_FILE, EMBED_FILE, ENCODER_FILE, DECODER_FILE, VOCAB_FILE)

SIZE = 512  # 768 (trained) is 2× slower on the CPU; captions as good on testdata (T004)
MAX_NEW_TOKENS = 24
MAX_DETAIL_TOKENS = 64
# "<DETAILED_CAPTION>": "Describe in detail what is shown in the image." (Florence-2's task prompt,
# ids from the model's tokenizer.json at the revision in imaging/model_download.py)
DETAIL_PROMPT_IDS = (0, 47066, 21700, 11, 4617, 99, 16, 2343, 11, 5, 2274, 4, 2)
NO_REPEAT_NGRAM = 3
_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def preprocess(img: Image.Image, size: int = SIZE) -> NDArray[np.float32]:
    """Resize to size × size (no crop, as Florence-2's processor), ImageNet mean / std."""
    img = img.convert("RGB").resize((size, size), Image.Resampling.BICUBIC)
    a = (np.asarray(img, dtype=np.float32) / 255.0 - _MEAN) / _STD
    return np.ascontiguousarray(a.transpose(2, 0, 1)[None])


def _banned(tokens: list[int], n: int = NO_REPEAT_NGRAM) -> set[int]:
    """Tokens that would repeat an n-gram already generated."""
    if len(tokens) < n - 1:
        return set()
    prefix = tuple(tokens[len(tokens) - (n - 1):])
    return {tokens[i + n - 1] for i in range(len(tokens) - n + 1) if tuple(tokens[i:i + n - 1]) == prefix}


class CaptionModel:
    def __init__(self, threads: int = 1) -> None:
        self.threads = threads
        self._lock = threading.Lock()
        self._s: dict[str, Any] = {}
        self._tok: CaptionTokens | None = None

    def _session(self, name: str) -> Any:
        """Loaded once (under the lock); runs need no lock: several photos may be described at
        once from different threads (ONNX Runtime sessions run concurrently)."""
        s = self._s.get(name)
        if s is None:
            with self._lock:
                s = self._s.get(name)
                if s is None:
                    s = self._s[name] = cpu_session(model_path(name), self.threads)
        return s

    def tokens(self) -> CaptionTokens:
        if self._tok is None:
            with self._lock:
                if self._tok is None:
                    self._tok = CaptionTokens.from_file(model_path(VOCAB_FILE))
        return self._tok

    def caption(self, img: Image.Image) -> str:
        pixels = preprocess(img)
        image = self._session(VISION_FILE).run(None, {"pixel_values": pixels})[0]
        return self._generate(image, list(self.tokens().prompt_ids), MAX_NEW_TOKENS)

    def describe(self, img: Image.Image) -> tuple[str, str]:
        """``(short caption, detailed description)`` of one photo."""
        pixels = preprocess(img)
        image = self._session(VISION_FILE).run(None, {"pixel_values": pixels})[0]
        short = self._generate(image, list(self.tokens().prompt_ids), MAX_NEW_TOKENS)
        detail = self._generate(image, list(DETAIL_PROMPT_IDS), MAX_DETAIL_TOKENS)
        return short, detail

    def _generate(self, image: NDArray[np.float32], prompt_ids: list[int], max_new: int) -> str:
        tok = self.tokens()
        embed = self._session(EMBED_FILE)
        encoder, decoder = self._session(ENCODER_FILE), self._session(DECODER_FILE)
        prompt = embed.run(None, {"input_ids": np.array([prompt_ids], dtype=np.int64)})[0]
        enc_in = np.concatenate([image, prompt], axis=1).astype(np.float32)
        mask = np.ones(enc_in.shape[:2], dtype=np.int64)
        hidden = encoder.run(None, {"inputs_embeds": enc_in, "attention_mask": mask})[0]

        inputs = {i.name: i for i in decoder.get_inputs()}
        past_names = [n for n in inputs if n.startswith("past_key_values.")]
        out_names = [o.name for o in decoder.get_outputs()]
        heads, head_dim = 12, 64
        past: dict[str, NDArray[np.float32]] = {n: np.zeros((1, heads, 0, head_dim), dtype=np.float32)
                                                for n in past_names}
        generated: list[int] = []
        token = tok.decoder_start
        for step in range(max_new + 1):
            emb = embed.run(None, {"input_ids": np.array([[token]], dtype=np.int64)})[0]
            feed: dict[str, Any] = {"inputs_embeds": emb, "encoder_hidden_states": hidden,
                                    "encoder_attention_mask": mask, **past}
            if "use_cache_branch" in inputs:
                feed["use_cache_branch"] = np.array([step > 0])
            outs = dict(zip(out_names, decoder.run(None, feed), strict=True))
            logits = outs["logits"][0, -1].astype(np.float64)
            for name in past_names:
                present = outs.get("present." + name[len("past_key_values."):])
                if present is not None and (step == 0 or ".decoder." in name):
                    past[name] = present
            if step == 0:
                token = tok.bos  # forced first token (generation_config: forced_bos_token_id)
                generated.append(token)
                continue
            for t in _banned(generated):
                logits[t] = -np.inf
            token = int(np.argmax(logits))
            if token == tok.eos:
                break
            generated.append(token)
        return tok.decode(generated)
