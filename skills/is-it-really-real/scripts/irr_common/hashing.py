"""Cryptographic hashing of files and bytes (sha256). Perceptual hashes: `irr_common.perceptual`."""

import hashlib
from pathlib import Path


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase hex sha256 of `data`.

    Equal digests mean byte-identical content; they say nothing about visual similarity.
    """
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path, chunk_size: int = 1 << 20) -> str:
    """Return the lowercase hex sha256 of the file at `path`, reading it in chunks.

    Memory use is bounded by `chunk_size`. The digest identifies the exact bytes; a re-encoded
    or resized copy of the same picture has a different digest.
    """
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be positive, got {chunk_size}")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()
