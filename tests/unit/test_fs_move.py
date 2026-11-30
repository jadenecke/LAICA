"""No-clobber, verified file moves for the export (feature 003, T040, research G11)."""

from __future__ import annotations

import errno
import os
from pathlib import Path

import pytest

from laica.platform import fs_move


def _file(path: Path, data: bytes = b"photo bytes " * 1000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_same_volume_move(tmp_path: Path) -> None:
    src = _file(tmp_path / "a" / "IMG.JPG")
    dst = tmp_path / "b" / "IMG.JPG"
    dst.parent.mkdir()
    assert fs_move.same_volume(src, dst.parent)
    fs_move.move_no_clobber(src, dst)
    assert not src.exists() and dst.read_bytes() == b"photo bytes " * 1000


def test_same_volume_move_never_overwrites(tmp_path: Path) -> None:
    src = _file(tmp_path / "a" / "IMG.JPG", b"new")
    dst = _file(tmp_path / "b" / "IMG.JPG", b"old")
    with pytest.raises(FileExistsError):
        fs_move.move_no_clobber(src, dst)
    assert src.read_bytes() == b"new" and dst.read_bytes() == b"old"


@pytest.mark.skipif(os.name == "nt", reason="hard links are only used on POSIX")
@pytest.mark.parametrize("code", [errno.EPERM, errno.ENOTSUP, errno.EXDEV])
def test_link_unsupported_is_signalled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    src = _file(tmp_path / "a" / "IMG.JPG")
    dst = tmp_path / "IMG.JPG"

    def no_link(_a: object, _b: object) -> None:
        raise OSError(code, "no hard links here")

    monkeypatch.setattr(fs_move.os, "link", no_link)
    with pytest.raises(fs_move.LinkUnsupportedError):
        fs_move.move_no_clobber(src, dst)
    assert src.exists() and not dst.exists()


def test_copy_verify_leaves_no_part_file(tmp_path: Path) -> None:
    src = _file(tmp_path / "a" / "IMG.CR3", os.urandom(3 * 1024 * 1024 + 17))
    dst = tmp_path / "b" / "IMG.CR3"
    dst.parent.mkdir()
    fs_move.copy_verify(src, dst)
    assert dst.read_bytes() == src.read_bytes()
    assert not list(dst.parent.glob(".*.laica-part"))
    fs_move.remove_source(src)
    assert not src.exists()


def test_copy_verify_refuses_an_existing_target(tmp_path: Path) -> None:
    src = _file(tmp_path / "a" / "IMG.JPG", b"new")
    dst = _file(tmp_path / "b" / "IMG.JPG", b"old")
    with pytest.raises(FileExistsError):
        fs_move.copy_verify(src, dst)
    assert dst.read_bytes() == b"old"
    assert not list(dst.parent.glob(".*.laica-part"))


def test_copy_verify_detects_a_bad_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = _file(tmp_path / "a" / "IMG.JPG")
    dst = tmp_path / "b" / "IMG.JPG"
    dst.parent.mkdir()
    real = fs_move._hash_file

    def corrupt(path: Path) -> str:
        return "0" * 64 if path.name.endswith(".laica-part") else real(path)

    monkeypatch.setattr(fs_move, "_hash_file", corrupt)
    with pytest.raises(fs_move.VerifyError):
        fs_move.copy_verify(src, dst)
    assert not dst.exists() and src.exists()
    assert not list(dst.parent.glob(".*.laica-part"))


def test_move_back_and_cleanup(tmp_path: Path) -> None:
    src = _file(tmp_path / "a" / "IMG.JPG")
    dst = tmp_path / "b" / "IMG.JPG"
    dst.parent.mkdir()
    fs_move.move(src, dst)
    fs_move.move(dst, src)  # moving back uses the same safe path
    assert src.exists() and not dst.exists()
    stale = _file(tmp_path / "b" / "sub" / ".IMG.JPG.laica-part", b"half")
    keep = _file(tmp_path / "b" / "sub" / "other.JPG", b"x")
    assert fs_move.cleanup_parts(tmp_path / "b") == 1
    assert not stale.exists() and keep.exists()


def test_move_falls_back_to_copy_across_volumes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = _file(tmp_path / "a" / "IMG.JPG")
    dst = tmp_path / "b" / "IMG.JPG"
    dst.parent.mkdir()
    monkeypatch.setattr(fs_move, "same_volume", lambda _a, _b: False)
    calls: list[str] = []
    real = fs_move.copy_verify
    monkeypatch.setattr(fs_move, "copy_verify", lambda a, b: (calls.append("copy"), real(a, b))[1])
    fs_move.move(src, dst)
    assert calls == ["copy"] and dst.exists() and not src.exists()
