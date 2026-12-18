# Quickstart: Packaging (feature 014)

```bash
.venv/bin/pip install -e ".[package]"
packaging/build_macos.sh                      # → dist/LAICA.app, dist/LAICA-<version>-macOS-arm64.dmg
dist/LAICA.app/Contents/MacOS/LAICA --self-check
```

| # | Steps | Expected |
|---|---|---|
| K1 | Open the dmg, drag LAICA to Applications, right-click ▸ Open | Main window; About shows the version |
| K2 | Open a test folder (copies of `testdata/`), cull a little | Works as the source version; no extra windows from workers |
| K3 | Start with empty temporary LAICA folders (`LAICA_DATA_DIR=… open -a LAICA` is not possible; use `LAICA_DATA_DIR=… dist/LAICA.app/Contents/MacOS/LAICA`) | Model download offered; nothing downloaded before agreeing |
| K4 | GitHub ▸ Actions ▸ "Package (macOS)" ▸ Run workflow | Green; the dmg is an artifact |
