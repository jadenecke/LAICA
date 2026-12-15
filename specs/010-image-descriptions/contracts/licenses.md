# Contract: Licences (feature 010)

Additions to the licence overview (`src/laica/licenses/`, `tests/unit/test_licenses.py`):

| Component | Licence | File |
|-----------|---------|------|
| OpenCLIP ViT-B/32 DataComp-XL weights (LAION / DataComp) | MIT | `OpenCLIP-MIT.txt` |
| OpenCLIP code used for the export / tokeniser vocabulary (CLIP BPE, OpenAI) | MIT | `CLIP-MIT.txt` |
| Florence-2-base weights and vocabulary (Microsoft) | MIT | `Florence2-MIT.txt` |
| ONNX Runtime (all platforms now) | MIT | already `ONNXRuntime-MIT.txt` |
| truststore (the system's certificates for the model download) | MIT | `truststore-MIT.txt` |

Note for the licence decision (before packaging): the OpenCLIP model card states that "any deployed
use case of the model … is currently out of scope" (a research recommendation, not a licence
term). Fallback without this note: SigLIP base (Apache-2.0), research R1.

## Files (T005)

Not in git (each > 50 MB; GitHub refuses files > 100 MB): made by `tests/tools/export_clip.py` and
`tests/tools/fetch_florence2.py`, checked by SHA-256 at run time; the vocabularies are in git.

| File | Bytes | SHA-256 |
|------|-------|---------|
| `clip_bpe_vocab.json` | 671355 | `ff3506339c4b6f62b3f3474c47b7477fa817348a047c133179205c974330c4c1` |
| `clip_vitb32_image.onnx` | 106211894 | `68f2b69ce979e8db40c437305831c1622fd2b581efadf70ff481da0d3e6a4211` |
| `clip_vitb32_text.onnx` | 94244798 | `aeb9b8586c7ea0c00fce5b16d5bd9bd7d88c12583389bd1d9787ad77aeb8aecf` |
| `florence2_base_decoder.onnx` | 98177854 | `7ffecf4dd98784308878fd52a7f95ed64f5ed025b4785f6f105450be8fe2be04` |
| `florence2_base_embed.onnx` | 39390496 | `8818c58a214e53bf7e22c48bb4674c2fa3112b9539c3ce4075a2eac797b1ef74` |
| `florence2_base_encoder.onnx` | 43651493 | `a0459867dc116e8e49f53073e368e45c21169d0b0dd7dc350abed06926e0d835` |
| `florence2_base_vision.onnx` | 93788211 | `ec0649c0307316190b6b91ffb4582c82bb3ed19202b66395990fe340c27c07e5` |
| `florence2_vocab.json` | 526238 | `5562937c46a9caa8abe80f7734f516bbfc44199f1a016ea99047e29c83f38460` |
