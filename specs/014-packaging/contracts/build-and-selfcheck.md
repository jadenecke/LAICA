# Contract: Build and Self-Check (feature 014)

## Command line (`laica.app.main`)

| Argument | Effect |
|---|---|
| `--version` | prints `LAICA <version>`, exit 0, no window |
| `--self-check` | loads the bundled models and resources, prints one line per check, exit 0 if all pass, 1 otherwise; no window, no network, no write to LAICA's folders |

Checks: YuNet + SFace (OpenCV DNN), YOLOX-tiny + U²-Net-p (ONNX Runtime, CPU), CLIP and Florence-2
vocabularies, licence texts present; CLIP / Florence-2 model files: "downloaded on first start"
(not a failure).

## Build (`packaging/build_macos.sh`)

1. `pip install -e ".[package]"` must have been run.
2. Produces `dist/LAICA.app` and `dist/LAICA-<version>-macOS-arm64.dmg`.
3. Fails if the app's self-check fails.

## Workflow (`.github/workflows/package-macos.yml`)

- Triggers: tags `v*`, manual dispatch.
- Tag `vX.Y.Z` must equal `v` + `laica.__version__`, else fail before building.
- Uploads the dmg as an artifact; for tags, attaches it to release `vX.Y.Z` (created if missing).
