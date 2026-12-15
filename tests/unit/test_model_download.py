"""Downloading the description models (feature 010): verified before writing, never the network
in tests (fake openers; pytest runs with sockets disabled)."""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

import pytest

from laica.imaging import caption_model as cm
from laica.imaging import clip_model
from laica.imaging import model_download as md

ROOT = Path(__file__).resolve().parents[2]
PAYLOAD = b"model bytes " * 1000


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> md.Source:
    monkeypatch.setitem(clip_model.MODEL_SHA256, "fake.onnx", hashlib.sha256(PAYLOAD).hexdigest())
    return md.Source("fake.onnx", "https://example.invalid/fake.onnx", len(PAYLOAD))


def serving(data: bytes):  # noqa: ANN201
    return lambda _url: io.BytesIO(data)


def test_download_writes_the_verified_file(fake: md.Source, tmp_path: Path) -> None:
    seen: list[int] = []
    done = md.download([fake], seen.append, dest=tmp_path, opener=serving(PAYLOAD))
    assert done == ["fake.onnx"]
    assert (tmp_path / "fake.onnx").read_bytes() == PAYLOAD
    assert sum(seen) == len(PAYLOAD)


def test_a_damaged_download_writes_nothing(fake: md.Source, tmp_path: Path) -> None:
    with pytest.raises(md.DownloadError, match="damaged"):
        md.download([fake], dest=tmp_path, opener=serving(PAYLOAD[:-1] + b"x"))
    assert not (tmp_path / "fake.onnx").exists()


def test_a_file_larger_than_expected_is_refused(fake: md.Source, tmp_path: Path) -> None:
    with pytest.raises(md.DownloadError, match="larger"):
        md.download([fake], dest=tmp_path, opener=serving(PAYLOAD * 3))
    assert not (tmp_path / "fake.onnx").exists()


def test_network_errors_become_download_errors(fake: md.Source, tmp_path: Path) -> None:
    def offline(_url: str) -> io.BytesIO:
        raise OSError("no route to host")

    with pytest.raises(md.DownloadError, match="no route to host"):
        md.download([fake], dest=tmp_path, opener=offline)


def test_cancelling_stops_the_download(fake: md.Source, tmp_path: Path) -> None:
    with pytest.raises(md.Cancelled):
        md.download([fake], cancelled=lambda: True, dest=tmp_path, opener=serving(PAYLOAD))
    assert not (tmp_path / "fake.onnx").exists()


def test_the_sources_are_the_large_description_files_of_the_contract() -> None:
    names = {s.name for s in md.SOURCES}
    assert names == {clip_model.IMAGE_FILE, clip_model.TEXT_FILE, cm.VISION_FILE, cm.EMBED_FILE,
                     cm.ENCODER_FILE, cm.DECODER_FILE}
    table = (ROOT / "specs/010-image-descriptions/contracts/licenses.md").read_text()
    import laica.imaging.description_models  # noqa: F401  (registers the caption SHA-256 values)

    for s in md.SOURCES:
        assert s.url.startswith("https://")
        assert f"| `{s.name}` | {s.size} | `{s.sha256}` |" in table
    florence = [s.url for s in md.SOURCES if "huggingface.co" in s.url]
    assert florence and all(re.search(r"/resolve/[0-9a-f]{40}/", u) for u in florence)  # pinned


def test_a_downloaded_copy_is_used_before_the_bundled_file(tmp_path: Path) -> None:
    # LAICA_DATA_DIR points into tmp_path (tests/conftest.py)
    target = clip_model.models_dir() / clip_model.IMAGE_FILE
    assert clip_model.model_path(clip_model.IMAGE_FILE) != target
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"x")
    assert clip_model.model_path(clip_model.IMAGE_FILE) == target
