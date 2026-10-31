"""Perceptual hashes of decoded pixels (pHash, dHash) and their Hamming distance.

Both hashes are 64 bits, written as 16 lowercase hex digits, and bit-compatible with
ImageHash 4.3 (`str(imagehash.phash(img))`, `str(imagehash.dhash(img))`), so values can be
compared with those of published tools (parity test: `tests/test_irr_common_perceptual.py`).
This module is separate from `hashing.py` because it needs numpy and Pillow: scripts that hash
only files (`board.py`, `doctor.py`) import `hashing.py` and need not declare either.

A small distance means the pictures look alike at thumbnail scale: the same scene resized,
recompressed or lightly edited. It does not prove that one is a copy of the other, and a large
distance does not prove they are unrelated (crops, mirroring and rotation change the hash).
Matching thresholds are set by M3, not here. On a flat (single-colour) image the DCT
coefficients other than DC are rounding noise, so its pHash bits are noise: they may differ
from ImageHash's and between platforms (seen in the M2-08 validation).
"""

from dataclasses import dataclass
from functools import cache

import numpy as np
from numpy.typing import NDArray
from PIL import Image

HASH_SIZE = 8  # bits per side: 8 x 8 = 64 bits
PHASH_SIZE = HASH_SIZE * 4  # pHash keeps the lowest 8 x 8 frequencies of a 32 x 32 DCT
HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


@dataclass(frozen=True)
class ImageHashes:
    """pHash and dHash of one decoded image (16 lowercase hex digits each)."""

    phash: str
    dhash: str


@cache
def _dct_matrix(n: int) -> NDArray[np.float64]:
    """Unnormalised DCT-II matrix: `M @ x` equals `scipy.fftpack.dct(x)` (type 2, norm None)."""
    k = np.arange(n, dtype=np.float64)[:, None]
    i = np.arange(n, dtype=np.float64)[None, :]
    matrix = 2.0 * np.cos(np.pi * k * (2.0 * i + 1.0) / (2.0 * n))
    matrix.setflags(write=False)
    return matrix


def _bits_to_hex(bits: NDArray[np.bool_]) -> str:
    """Row-major bits, most significant first, as zero-padded lowercase hex (ImageHash format)."""
    flat = bits.flatten()
    value = 0
    for bit in flat:
        value = (value << 1) | int(bit)
    return f"{value:0{(flat.size + 3) // 4}x}"


def phash(image: Image.Image) -> str:
    """Perceptual hash: signs of the low-frequency DCT coefficients against their median.

    Grey levels, 32 x 32 LANCZOS, 2-D DCT-II, top-left 8 x 8, bit = coefficient > median.
    Robust to resizing, recompression and small colour changes; not to crops or rotation.
    """
    grey = image.convert("L").resize((PHASH_SIZE, PHASH_SIZE), Image.Resampling.LANCZOS)
    pixels = np.asarray(grey, dtype=np.float64)
    dct = _dct_matrix(PHASH_SIZE)
    # dct along axis 0, then along axis 1, as ImageHash does with scipy.fftpack.
    coefficients = (dct @ pixels) @ dct.T
    low = coefficients[:HASH_SIZE, :HASH_SIZE]
    return _bits_to_hex(low > np.median(low))


def dhash(image: Image.Image) -> str:
    """Difference hash: whether each pixel is brighter than its left neighbour.

    Grey levels, 9 x 8 (width x height) LANCZOS, bit = pixel > left neighbour, row-major.
    Cheap and robust to resizing and recompression; sensitive to crops and mirroring.
    """
    grey = image.convert("L").resize((HASH_SIZE + 1, HASH_SIZE), Image.Resampling.LANCZOS)
    pixels = np.asarray(grey)
    return _bits_to_hex(pixels[:, 1:] > pixels[:, :-1])


FLAT_ENERGY_RATIO = 1e-6  # ADR-0016 section 1 (B-054): AC energy below 1e-6 of DC energy


def is_flat(image: Image.Image) -> bool:
    """Whether `image` is flat: the AC energy of its 32 x 32 DCT (grey levels, LANCZOS, as for
    `phash`) is below `FLAT_ENERGY_RATIO` of the DC energy, or zero as for a black picture
    (ADR-0016 section 1, B-054).

    The pHash bits of a flat picture are rounding noise, so `match.py` does not compare them;
    `phash` itself is unchanged. Flat says the picture has no structure at thumbnail scale (a
    single colour, a black frame), not that it is empty or unimportant.
    """
    grey = image.convert("L").resize((PHASH_SIZE, PHASH_SIZE), Image.Resampling.LANCZOS)
    pixels = np.asarray(grey, dtype=np.float64)
    dct = _dct_matrix(PHASH_SIZE)
    energy = ((dct @ pixels) @ dct.T) ** 2
    dc = float(energy[0, 0])
    ac = float(energy.sum()) - dc
    return ac == 0.0 or ac < FLAT_ENERGY_RATIO * dc


def image_hashes(image: Image.Image) -> ImageHashes:
    """Both perceptual hashes of `image` (see `phash` and `dhash` for what they mean)."""
    return ImageHashes(phash=phash(image), dhash=dhash(image))


def hamming(a: str, b: str) -> int:
    """Number of differing bits between two hex hashes of the same length.

    0 means identical hashes, not identical pictures. Raises ValueError when the lengths differ
    or either value is empty or not plain hex (no prefix, sign, separators or spaces).
    """
    for value in (a, b):
        if not value or not set(value) <= HEX_DIGITS:
            raise ValueError(f"not a hex hash: {value!r}")
    if len(a) != len(b):
        raise ValueError(f"hash lengths differ: {len(a)} and {len(b)} hex digits")
    return (int(a, 16) ^ int(b, 16)).bit_count()
