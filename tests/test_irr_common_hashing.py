"""Tests for irr_common.hashing (M0-03 acceptance criterion 3)."""

import hashlib
from pathlib import Path

import pytest
from irr_common.hashing import sha256_bytes, sha256_file


@pytest.mark.parametrize(
    "data",
    [b"", b"hello world", bytes(range(256)) * 10_000],
    ids=["empty", "small", "multi-chunk"],
)
def test_sha256_file_matches_hashlib(tmp_path: Path, data: bytes) -> None:
    path = tmp_path / "data.bin"
    path.write_bytes(data)
    expected = hashlib.sha256(data).hexdigest()
    assert sha256_file(path) == expected
    assert sha256_file(path, chunk_size=1000) == expected
    assert sha256_bytes(data) == expected


def test_sha256_is_lowercase_hex() -> None:
    digest = sha256_bytes(b"abc")
    assert digest == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_sha256_file_rejects_non_positive_chunk_size(tmp_path: Path) -> None:
    path = tmp_path / "x"
    path.write_bytes(b"x")
    with pytest.raises(ValueError, match="chunk_size"):
        sha256_file(path, chunk_size=0)
