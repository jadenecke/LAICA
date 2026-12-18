#!/usr/bin/env bash
# Build LAICA.app and the disk image (feature 014, contracts/build-and-selfcheck.md).
# Needs: pip install -e ".[package]". Output: dist/LAICA.app, dist/LAICA-<version>-macOS-arm64.dmg
set -euo pipefail
cd "$(dirname "$0")/.."
PY="${PYTHON:-python}"
VERSION="$("$PY" -c 'import laica; print(laica.__version__)')"
rm -rf build dist
"$PY" -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging/laica.spec
APP="dist/LAICA.app"
"$APP/Contents/MacOS/LAICA" --self-check
STAGE="build/dmg"
rm -rf "$STAGE" && mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
cp packaging/dmg-readme.txt "$STAGE/Read me first.txt"
DMG="dist/LAICA-${VERSION}-macOS-arm64.dmg"
hdiutil create -volname "LAICA ${VERSION}" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
echo "Built $DMG ($(du -h "$DMG" | cut -f1))"
