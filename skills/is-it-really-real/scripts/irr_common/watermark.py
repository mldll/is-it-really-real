"""Decoder of the open `dwtDct` watermark (ADR-0021 section 6, task M4-04): numpy and OpenCV.

A port of `imwatermark.maxDct.EmbedMaxDct.decode` of `invisible-watermark` 0.2.0 (MIT,
<https://github.com/ShieldMnt/invisible-watermark>) with its parameters (`scales = [0, 36, 36]`,
block 4), which the Stable Diffusion v1 reference script, Hugging Face Diffusers for SDXL and the
FLUX reference code use with fixed payloads. The package itself is not a dependency (it needs
`torch` and `opencv-python`); `tests/fixtures/watermarks/` holds pictures it encoded, and the
tests check this port against them.

1. The stored pixels as BGR `uint8` (the caller decodes them with Pillow; the reference reads
   files with `cv2.imread`, which can differ on 16-bit PNGs and between JPEG decoders),
   converted with `cv2.COLOR_BGR2YUV`, cropped to multiples of 4 px.
2. Channel 1 (U) only: the approximation band `LL` of a one-level Haar transform over 2x2 pixel
   blocks, computed exactly as PyWavelets does (along rows, then columns, `sqrt(1/2)` weights; ported
   because PyWavelets 1.10 needs Python >= 3.12).
3. The 4x4 blocks of `LL` in row-major order; block `n` votes for bit `n % L` with the
   coefficient of largest magnitude among the 15 after the first: `1` when
   `abs(v) % 36 > 18`.
4. Bit `k` is 1 when the mean of its votes times 255 is above 127.

What a decode says: which bits the U channel carries by that rule. A payload decoded with few
bit errors says the picture carries that payload (anyone can embed it in any picture with the
open encoder); no match says nothing about whether the picture is real, since recompression,
resizing and most generators leave none. A JPEG save at quality 90 already removes the payload
(the reference encoder's JPEGs decode at chance level, M4-04). Stable Diffusion 2.x is not
covered: its reference script was not found, so its payload was not read from the source (M4-00).
"""

import math
from dataclasses import dataclass

import cv2
import numpy as np
from numpy.typing import NDArray

SCALE = 36  # imwatermark.maxDct scales[1]: the U channel's quantisation step
BLOCK = 4
MIN_VOTES = 8  # a rule needs at least this many blocks per bit (`8 * L` blocks)
_HAAR = math.sqrt(0.5)


@dataclass(frozen=True)
class Votes:
    """The per-block votes of one picture (in one channel order), in row-major block order."""

    votes: NDArray[np.uint8]

    @property
    def blocks(self) -> int:
        return int(self.votes.size)

    def bits(self, length: int) -> list[int] | None:
        """The `length` decoded bits, or None with fewer than `MIN_VOTES * length` blocks."""
        if length < 1 or self.blocks < MIN_VOTES * length:
            return None
        sums = np.bincount(np.arange(self.blocks) % length, weights=self.votes, minlength=length)
        counts = np.bincount(np.arange(self.blocks) % length, minlength=length)
        return [int(b) for b in (sums / counts * 255 > 127)]


def haar_ll(channel: NDArray[np.float64]) -> NDArray[np.float64]:
    """The approximation band of a one-level Haar transform, bit-identical to
    `pywt.dwt2(channel, "haar")[0]` for an array of even size."""
    rows = channel[0::2] * _HAAR + channel[1::2] * _HAAR
    return np.asarray(rows[:, 0::2] * _HAAR + rows[:, 1::2] * _HAAR, dtype=np.float64)


def ll_blocks(bgr: NDArray[np.uint8]) -> NDArray[np.float64]:
    """The 4x4 blocks of the U channel's `LL`, row-major, as rows of 16 coefficients."""
    rows, cols = bgr.shape[0] // 4 * 4, bgr.shape[1] // 4 * 4
    yuv = cv2.cvtColor(np.ascontiguousarray(bgr), cv2.COLOR_BGR2YUV)
    ll = haar_ll(yuv[:rows, :cols, 1].astype(np.float64))
    br, bc = ll.shape[0] // BLOCK, ll.shape[1] // BLOCK
    blocks = ll[: br * BLOCK, : bc * BLOCK].reshape(br, BLOCK, bc, BLOCK).swapaxes(1, 2)
    return np.asarray(blocks.reshape(br * bc, BLOCK * BLOCK), dtype=np.float64)


def votes(bgr: NDArray[np.uint8]) -> Votes:
    """Each block's vote: the coefficient of largest magnitude after the first (the first such
    on a tie, as `np.argmax`), `abs(v) % SCALE > SCALE / 2`."""
    blocks = ll_blocks(bgr)
    if blocks.size == 0:
        return Votes(np.zeros(0, dtype=np.uint8))
    pos = np.argmax(np.abs(blocks[:, 1:]), axis=1) + 1
    value = np.abs(blocks[np.arange(blocks.shape[0]), pos])
    return Votes(((value % SCALE) > 0.5 * SCALE).astype(np.uint8))


def bit_errors(decoded: list[int], payload: str) -> int:
    """The Hamming distance between decoded bits and a payload bit string."""
    return sum(1 for bit, want in zip(decoded, payload, strict=True) if str(bit) != want)


def bits_hex(bits: list[int]) -> str:
    """The bits as hex, MSB first, left-padded with zero bits to whole nibbles."""
    padded = "0" * (-len(bits) % 4) + "".join(str(b) for b in bits)
    return "".join(f"{int(padded[i : i + 4], 2):x}" for i in range(0, len(padded), 4))
