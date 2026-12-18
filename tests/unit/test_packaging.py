"""The packaging recipe (feature 014): what is left out, metadata, one version."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = (ROOT / "packaging" / "laica.spec").read_text()


def test_the_large_description_models_are_left_out() -> None:
    from laica.imaging import caption_model, clip_model

    names = {clip_model.IMAGE_FILE, clip_model.TEXT_FILE, caption_model.VISION_FILE, caption_model.EMBED_FILE,
             caption_model.ENCODER_FILE, caption_model.DECODER_FILE}
    for attr in ("IMAGE_FILE", "TEXT_FILE"):
        assert f"clip_model.{attr}" in SPEC
    for attr in ("VISION_FILE", "EMBED_FILE", "ENCODER_FILE", "DECODER_FILE"):
        assert f"caption_model.{attr}" in SPEC
    from laica.imaging import model_download

    assert {s.name for s in model_download.SOURCES} == names  # exactly what the app downloads


def _owner() -> str:
    """The GitHub account in the model release URL: the only place a personal name may appear."""
    from laica.imaging.model_download import RELEASE

    return RELEASE.split("github.com/")[1].split("/")[0].lower()


def test_bundle_metadata_has_no_personal_names() -> None:
    ident = re.search(r'BUNDLE_ID = "([^"]+)"', SPEC)
    assert ident is not None and ident.group(1) == "app.laica.LAICA"
    for text in (SPEC, (ROOT / "packaging" / "dmg-readme.txt").read_text(),
                 (ROOT / "packaging" / "build_macos.sh").read_text()):
        assert _owner() not in text.lower()


def test_one_version_for_app_dmg_and_about() -> None:
    import importlib.metadata

    import laica

    assert 'dynamic = ["version"]' in (ROOT / "pyproject.toml").read_text()
    assert importlib.metadata.version("laica") == laica.__version__
    assert "__version__" in SPEC and "laica.__version__" in (ROOT / "packaging" / "build_macos.sh").read_text()


def test_the_launcher_starts_workers_safely() -> None:
    text = (ROOT / "packaging" / "launcher.py").read_text()
    assert text.index("freeze_support()") < text.index("from laica.app import main")
