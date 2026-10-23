"""Tests for irr_common.jsonio (M0-03 acceptance criteria 1 and 2)."""

import json
import os
import stat
import sys
from pathlib import Path

import pytest
from irr_common.cli import ExitCode, RefusedError
from irr_common.jsonio import atomic_write_bytes, atomic_write_text, canonical_dumps


def test_canonical_dumps_is_independent_of_key_order() -> None:
    a = {"b": 1, "a": {"y": [3, 2], "x": None}, "c": "z"}
    b = {"c": "z", "a": {"x": None, "y": [3, 2]}, "b": 1}
    assert canonical_dumps(a).encode("utf-8") == canonical_dumps(b).encode("utf-8")


def test_canonical_dumps_format() -> None:
    text = canonical_dumps({"b": "Grüße 東京", "a": 1})
    assert text.endswith("\n")
    assert not text.endswith("\n\n")
    assert "Grüße 東京" in text
    assert "\\u" not in text
    assert text.index('"a"') < text.index('"b"')
    assert text.splitlines()[1] == '  "a": 1,'
    assert json.loads(text) == {"a": 1, "b": "Grüße 東京"}


def test_canonical_dumps_rejects_nan() -> None:
    with pytest.raises(ValueError, match="Out of range float"):
        canonical_dumps({"x": float("nan")})


def _assert_ordinary_file_mode(path: Path) -> None:
    """0644 on POSIX; Windows has no permission bits, only a read-only attribute (must be off)."""
    mode = path.stat().st_mode
    if sys.platform == "win32":
        assert mode & stat.S_IWRITE
    else:
        assert mode & 0o777 == 0o644


def _leftovers(directory: Path, keep: str) -> list[str]:
    return sorted(p.name for p in directory.iterdir() if p.name != keep)


def test_atomic_write_text_writes_and_replaces(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    atomic_write_text(target, "first\n")
    atomic_write_text(target, "second ✓\n")
    assert target.read_bytes() == "second ✓\n".encode()
    assert _leftovers(tmp_path, "out.json") == []


def test_atomic_write_text_failed_encoding_keeps_previous_content(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    target.write_text("previous\n", encoding="utf-8")
    # A lone surrogate cannot be encoded as UTF-8: the write fails part-way through.
    with pytest.raises(UnicodeEncodeError):
        atomic_write_text(target, "x" * 100_000 + "\ud800" + "tail")
    assert target.read_text(encoding="utf-8") == "previous\n"
    assert _leftovers(tmp_path, "out.json") == []


def test_atomic_write_text_failed_fsync_keeps_previous_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "out.json"
    target.write_text("previous\n", encoding="utf-8")

    def failing_fsync(fd: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", failing_fsync)
    with pytest.raises(OSError, match="disk full"):
        atomic_write_text(target, "new content\n")
    assert target.read_text(encoding="utf-8") == "previous\n"
    assert _leftovers(tmp_path, "out.json") == []


def test_atomic_write_text_failed_write_without_previous_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "new.json"

    def failing_replace(self: Path, target: Path) -> Path:
        raise OSError("rename failed")

    monkeypatch.setattr(Path, "replace", failing_replace)
    with pytest.raises(OSError, match="rename failed"):
        atomic_write_text(target, "content\n")
    assert list(tmp_path.iterdir()) == []


def test_atomic_write_text_file_mode_is_0644(tmp_path: Path) -> None:
    target = tmp_path / "out.json"
    atomic_write_text(target, "x\n")
    _assert_ordinary_file_mode(target)


def test_atomic_write_bytes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "blob.bin"
    atomic_write_bytes(target, b"\x00\xff old")
    atomic_write_bytes(target, b"\x00\xff new")
    assert target.read_bytes() == b"\x00\xff new"
    _assert_ordinary_file_mode(target)

    def failing_fsync(fd: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", failing_fsync)
    with pytest.raises(OSError, match="disk full"):
        atomic_write_bytes(target, b"never")
    assert target.read_bytes() == b"\x00\xff new"
    assert _leftovers(tmp_path, "blob.bin") == []


def test_atomic_write_refuses_read_only_target(tmp_path: Path) -> None:
    # M0-09 AC5: the same result on Linux and Windows. POSIX could replace a read-only file
    # (only the directory's permissions count), Windows cannot; both refuse, and keep the file.
    target = tmp_path / "subject.jpg"
    target.write_bytes(b"original")
    target.chmod(stat.S_IRUSR)
    try:
        with pytest.raises(RefusedError, match="read-only") as excinfo:
            atomic_write_bytes(target, b"replacement")
        assert excinfo.value.code == ExitCode.REFUSED
        assert target.read_bytes() == b"original"
        assert _leftovers(tmp_path, "subject.jpg") == []
    finally:
        target.chmod(stat.S_IRUSR | stat.S_IWUSR)
