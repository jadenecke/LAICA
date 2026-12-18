# Data Model: Packaging (feature 014)

No stored data changes. Build artefacts:

| Artefact | Content | Rules |
|---|---|---|
| `dist/LAICA.app` | PyInstaller one-folder bundle | excludes the files in `EXCLUDED_MODELS`; Info.plist per research P5 |
| `dist/LAICA-<version>-macOS-arm64.dmg` | the app, an Applications link, "Read me first.txt" | `<version>` = `laica.__version__`; under 400 MB (SC-001) |
| Self-check result | text summary, exit status | 0 only when every bundled resource loads (FR-005) |
