"""What LAICA created on this computer, and the reset (delete all LAICA data)."""

from __future__ import annotations

from pathlib import Path

import pytest

from laica.platform import app_files


@pytest.fixture
def dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    data, cache = tmp_path / "data", tmp_path / "cache"
    monkeypatch.setenv("LAICA_DATA_DIR", str(data))
    monkeypatch.setenv("LAICA_CACHE_DIR", str(cache))
    (data / "models").mkdir(parents=True)
    (data / "sessions.sqlite3").write_bytes(b"catalog" * 100)
    (data / "sessions.sqlite3-wal").write_bytes(b"wal")
    (data / "people.sqlite3").write_bytes(b"people")
    (data / "models" / "clip.onnx").write_bytes(b"m" * 1000)
    (data / "notes.txt").write_text("someone else's file")
    (cache / "thumbs-v1" / "ab").mkdir(parents=True)
    (cache / "thumbs-v1" / "ab" / "x.jpg").write_bytes(b"jpg")
    (cache / "coreml").mkdir()
    return data, cache


def test_inventory_lists_what_laica_created_and_marks_the_rest(dirs: tuple[Path, Path]) -> None:
    data, cache = dirs
    files = {f.path: f for f in app_files.inventory()}
    catalog = files[data / "sessions.sqlite3"]
    assert catalog.database and catalog.size == 703  # with its temporary file
    assert catalog.companions == (data / "sessions.sqlite3-wal",) and data / "sessions.sqlite3-wal" not in files
    assert files[data / "models"].model and files[data / "models"].size == 1000
    assert files[cache / "thumbs-v1"].size == 3 and files[cache / "coreml"].ours
    assert not files[data / "notes.txt"].ours


def test_delete_all_needs_the_word_and_keeps_what_is_not_laicas(dirs: tuple[Path, Path]) -> None:
    data, cache = dirs
    for wrong in ("", "yes", "delete"):
        with pytest.raises(PermissionError):
            app_files.delete_all(wrong)
    assert (data / "sessions.sqlite3").exists()
    assert app_files.delete_all("Confirm", keep_models=True) == []
    assert sorted(p.name for p in data.iterdir()) == ["models", "notes.txt"]
    assert not cache.exists()  # nothing else was in it
    assert app_files.delete_all("confirm") == []
    assert sorted(p.name for p in data.iterdir()) == ["notes.txt"]  # never someone else's file
