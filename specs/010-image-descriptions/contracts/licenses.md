# Contract: Licences (feature 010)

Additions to the licence overview (`src/laica/licenses/`, `tests/unit/test_licenses.py`):

| Component | Licence | File |
|-----------|---------|------|
| OpenCLIP ViT-B/32 DataComp-XL weights (LAION / DataComp) | MIT | `OpenCLIP-MIT.txt` |
| OpenCLIP code used for the export / tokeniser vocabulary (CLIP BPE, OpenAI) | MIT | `CLIP-MIT.txt` |
| Florence-2-base weights and vocabulary (Microsoft) | MIT | `Florence2-MIT.txt` |
| ONNX Runtime (all platforms now) | MIT | already `ONNXRuntime-MIT.txt` |

Note for the licence decision (before packaging): the OpenCLIP model card states that "any deployed
use case of the model … is currently out of scope" (a research recommendation, not a licence
term). Fallback without this note: SigLIP base (Apache-2.0), research R1.
