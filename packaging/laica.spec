# PyInstaller recipe for the macOS app (feature 014, specs/014-packaging/plan.md).
# Build with packaging/build_macos.sh; this file is not shipped.
# ruff: noqa
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 - defined by PyInstaller
sys.path.insert(0, str(ROOT / "src"))

from laica import __version__  # noqa: E402
from laica.imaging import caption_model, clip_model  # noqa: E402

# The large description models are downloaded on first start (research P2).
EXCLUDED_MODELS = {clip_model.IMAGE_FILE, clip_model.TEXT_FILE, caption_model.VISION_FILE,
                   caption_model.EMBED_FILE, caption_model.ENCODER_FILE, caption_model.DECODER_FILE}
BUNDLE_ID = "app.laica.LAICA"

datas = [(src, dst) for src, dst in collect_data_files("laica", excludes=["**/__pycache__"])
         if Path(src).name not in EXCLUDED_MODELS]

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=["laica.selfcheck", "laica.imaging.decode_pool"],
    excludes=["tkinter", "pytest", "PyInstaller"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz, a.scripts, [], exclude_binaries=True, name="LAICA", console=False,
    target_arch="arm64", codesign_identity=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="LAICA")  # noqa: F821
app = BUNDLE(  # noqa: F821
    coll,
    name="LAICA.app",
    bundle_identifier=BUNDLE_ID,
    version=__version__,
    info_plist={
        "CFBundleName": "LAICA",
        "CFBundleDisplayName": "LAICA",
        "CFBundleShortVersionString": __version__,
        "CFBundleVersion": __version__,
        "LSMinimumSystemVersion": "13.0",
        "NSHighResolutionCapable": True,
        "LSApplicationCategoryType": "public.app-category.photography",
    },
)
