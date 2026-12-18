# Research: Packaging (feature 014)

## P1. Build tool

**Decision**: PyInstaller 6 (one-folder, windowed `.app`).

**Rationale**: Mature PySide6, OpenCV and ONNX Runtime hooks; the same recipe builds Windows and
Linux later; ad-hoc code signature on Apple silicon is applied automatically, which arm64 needs to
start at all.

**Alternatives considered**: Briefcase (needs its own project layout), Nuitka (compiles; slower
builds, larger effort), py2app (macOS only).

## P2. What goes into the bundle

**Decision**: All resources of the `laica` package (small ONNX models, vocabularies, licence texts,
`py.typed` not needed) except `clip_vitb32_image.onnx`, `clip_vitb32_text.onnx` and the four
`florence2_base_*.onnx` files; they are downloaded on first start (existing feature 010
download, consented).

**Rationale**: ~470 MB less; the download already exists, verifies SHA-256 and stores in the
shared data folder (a user of the source version already has them).

**Alternatives considered**: bundle everything (600–700 MB dmg; can be a later "offline" variant).

## P3. Worker processes in the frozen app

**Decision**: The launcher calls `multiprocessing.freeze_support()` before anything else (as
`python -m laica` does); `decode_pool` and `raw_develop` already use the spawn context.

**Rationale**: Without it every spawned worker would start another LAICA (FR-004).

## P4. Self-check

**Decision**: `--self-check` loads the bundled models with the same loaders the app uses (so a
missing hidden import or data file fails), checks vocabularies and licence files, and exits 0/1
without creating a window or touching the network.

**Rationale**: CI cannot click through a GUI; this catches the typical packaging failures (missing
data files, missing native libraries).

## P5. Bundle metadata

**Decision**: Name "LAICA", bundle id `app.laica.LAICA`, version from `laica.__version__`,
minimum macOS 13, `NSHighResolutionCapable`. No personal names (FR-008).

## P6. Release automation

**Decision**: Workflow on `v*` tags and manual runs, `macos-14` (Apple silicon); fails early when
the tag is not `v<__version__>`; attaches the dmg with the GitHub CLI (`gh release upload`,
creating the release if needed) using the workflow token with `contents: write`.

**Rationale**: No third-party release action needed; the GitHub CLI is preinstalled on runners.

## P7. Not in this step

Code signing and notarisation (Apple Developer account), Intel / universal builds, Windows and
Linux packages, an auto-updater (would need consent; constitution I).
