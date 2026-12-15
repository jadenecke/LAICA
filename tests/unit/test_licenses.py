"""Every component and model LAICA ships is listed with its licence (feature 005, T043;
contracts/licenses.md "Checks")."""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

from laica.ui import help_content

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "specs/005-face-recognition/contracts/licenses.md"
CONTRACT_007 = ROOT / "specs/007-object-recognition/contracts/licenses.md"
CONTRACT_010 = ROOT / "specs/010-image-descriptions/contracts/licenses.md"


def _dependencies() -> list[str]:
    text = (ROOT / "pyproject.toml").read_text()
    block = text.split("dependencies = [", 1)[1].split("]", 1)[0]
    return [re.split(r"[<>=!~ ]", line.strip().strip('",'))[0] for line in block.splitlines()
            if line.strip().startswith('"')]


def test_every_dependency_is_in_the_about_dialog_and_the_contract() -> None:
    about = {d.lower() for d in help_content._DISTRIBUTIONS.values()}  # noqa: SLF001
    contract = (CONTRACT.read_text() + CONTRACT_007.read_text() + CONTRACT_010.read_text()).lower()
    for dep in _dependencies():
        assert dep.lower() in about, f"{dep} missing from the About dialog"
        name = {"opencv-python-headless": "opencv", "send2trash": "send2trash"}.get(dep.lower(), dep.lower())
        assert name in contract, f"{dep} missing from contracts/licenses.md"


def test_every_bundled_model_is_listed() -> None:
    files = {p.name for p in resources.files("laica.models").iterdir() if p.name.endswith(".onnx")}
    described = {f for fs in help_content.DESCRIPTION_MODELS.values() for f in fs}
    assert set(help_content.MODELS.values()) <= files  # in git
    assert files <= set(help_content.MODELS.values()) | described  # feature 010's may be missing (not in git)
    contract = CONTRACT.read_text() + CONTRACT_007.read_text() + CONTRACT_010.read_text()
    names = {n for n, _lic in help_content.LICENCES}
    for component, file in help_content.MODELS.items():
        assert component in names and file in contract
    for component, fs in help_content.DESCRIPTION_MODELS.items():
        assert component in names and all(f in contract for f in fs)


def test_every_named_licence_text_is_shipped() -> None:
    texts = help_content.licence_texts()
    assert "README.txt" in texts
    joined = " ".join(texts)
    needed = {"Apache-2.0": "Apache-2.0", "MIT": "MIT", "BSD-3-Clause": "BSD-3-Clause", "LGPL-2.1": "LGPL-2.1",
              "LGPL-3.0": "LGPL-3.0", "PSF-2.0": "PSF-2.0", "MIT-CMU": "MIT-CMU"}
    for _component, licence in help_content.LICENCES:
        for key, file_part in needed.items():
            if key in licence:
                assert file_part in joined, f"no text for {licence}"
    readme = texts["README.txt"]
    for component in ("OpenCV", "FFmpeg", "YuNet", "SFace", "Qt", "LibRaw", "YOLOX", "U2-Net", "rembg",
                      "OpenCLIP", "Florence-2"):
        assert component in readme
    for file in [*help_content.MODELS.values(), *(f for fs in help_content.DESCRIPTION_MODELS.values() for f in fs)]:
        assert file in readme, f"{file} missing from licenses/README.txt"
