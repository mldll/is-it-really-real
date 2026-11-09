"""Test helper (task M4-04): a port of the `dwtDct` encoder of `invisible-watermark` 0.2.0 and the
seeded pictures the watermark fixtures are made from. Never part of the skill folder.

`encode` mirrors `imwatermark.maxDct.EmbedMaxDct.encode` with `scales = [0, 36, 36]` and block
4, including its quirks: the U channel is transformed as the array's own dtype (an 8-bit
picture is written back with numpy's float-to-uint8 cast), and the inverse transform receives
the horizontal and vertical detail bands swapped (`pywt.idwt2((ca1, (v1, h1, d1)))`). Both Haar
steps are bit-identical to PyWavelets 1.8. `tests/fixtures/watermarks/record.py` imports this
module in the reference environment to check the port both ways.
"""

import math

import cv2
import numpy as np
from numpy.typing import NDArray

SCALE = 36
BLOCK = 4
_HAAR = math.sqrt(0.5)

# The payloads, as the generators' reference code builds them (ADR-0021 section 6).
SD_V1_BITS = [int(b) for b in np.unpackbits(np.frombuffer(b"StableDiffusionV1", dtype=np.uint8))]
SDXL_BITS = [int(b) for b in bin(0b101100111110110010010000011110111011000110011110)[2:]]
FLUX_BITS = [int(b) for b in bin(0b001010101111111010000111100111001111010100101110)[2:]]
PAYLOADS = {"sd-v1": SD_V1_BITS, "sdxl-diffusers": SDXL_BITS, "flux": FLUX_BITS}


def seeded_picture(seed: int, width: int, height: int, texture: float = 30.0) -> NDArray[np.uint8]:
    """A photo-like RGB picture: smooth colour gradients and soft shapes plus fine texture
    (Gaussian, `texture` grey levels), the same for one seed on every platform (numpy's PCG64).

    The texture matters: the `dwtDct` vote of a 4x4 block is its largest approximation value,
    and on smooth content moving that value can make a neighbour the largest, so a smooth picture
    loses bits that a textured one (like a real photo or a generator's output) keeps.
    """
    rng = np.random.default_rng(seed)
    y, x = np.mgrid[0:height, 0:width].astype(np.float64)
    picture = np.zeros((height, width, 3))
    for channel in range(3):
        fx, fy = rng.uniform(0.5, 2.5, size=2)
        phase = rng.uniform(0, 2 * np.pi)
        picture[..., channel] = 128 + 60 * np.sin(
            2 * np.pi * (fx * x / width + fy * y / height) + phase
        )
    for _ in range(4):
        cx, cy = rng.uniform(0, width), rng.uniform(0, height)
        radius = rng.uniform(0.1, 0.3) * min(width, height)
        mask = np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / (2 * radius**2))
        picture += mask[..., None] * rng.uniform(-50, 50, size=3)
    picture += rng.normal(0, texture, size=picture.shape)
    return np.clip(np.rint(picture), 0, 255).astype(np.uint8)


def _haar(channel: NDArray[np.float64]) -> tuple[NDArray[np.float64], ...]:
    """`pywt.dwt2(channel, "haar")`: (cA, cH, cV, cD), bit-identical."""
    lo = channel[0::2] * _HAAR + channel[1::2] * _HAAR
    hi = channel[0::2] * _HAAR - channel[1::2] * _HAAR
    ca = lo[:, 0::2] * _HAAR + lo[:, 1::2] * _HAAR
    cv = lo[:, 0::2] * _HAAR - lo[:, 1::2] * _HAAR
    ch = hi[:, 0::2] * _HAAR + hi[:, 1::2] * _HAAR
    cd = hi[:, 0::2] * _HAAR - hi[:, 1::2] * _HAAR
    return ca, ch, cv, cd


def _inverse(ca: NDArray[np.float64], ch: NDArray[np.float64], cv: NDArray[np.float64],
             cd: NDArray[np.float64]) -> NDArray[np.float64]:  # fmt: skip
    """`pywt.idwt2((ca, (ch, cv, cd)), "haar")`, bit-identical: along columns, then rows."""

    def along(lo: NDArray[np.float64], hi: NDArray[np.float64], axis: int) -> NDArray[np.float64]:
        shape = list(lo.shape)
        shape[axis] *= 2
        out = np.empty(shape)
        even: list[slice] = [slice(None), slice(None)]
        odd: list[slice] = [slice(None), slice(None)]
        even[axis], odd[axis] = slice(0, None, 2), slice(1, None, 2)
        out[tuple(even)] = lo * _HAAR + hi * _HAAR
        out[tuple(odd)] = lo * _HAAR - hi * _HAAR
        return out

    return along(along(ca, cv, 1), along(ch, cd, 1), 0)


def _embed(ca: NDArray[np.float64], bits: list[int]) -> None:
    """`EmbedMaxDct.encode_frame` with `diffuse_dct_matrix`, in place, block by block."""
    rows, cols = ca.shape[0] // BLOCK, ca.shape[1] // BLOCK
    num = 0
    for i in range(rows):
        for j in range(cols):
            block = ca[i * BLOCK : (i + 1) * BLOCK, j * BLOCK : (j + 1) * BLOCK]
            bit = bits[num % len(bits)]
            pos = int(np.argmax(np.abs(block.flatten()[1:]))) + 1
            r, c = pos // BLOCK, pos % BLOCK
            value = block[r][c]
            if value >= 0.0:
                block[r][c] = (value // SCALE + 0.25 + 0.5 * bit) * SCALE
            else:
                block[r][c] = -1.0 * (abs(value) // SCALE + 0.25 + 0.5 * bit) * SCALE
            num += 1


def encode(bgr: NDArray[np.uint8], bits: list[int]) -> NDArray[np.uint8]:
    """`WatermarkEncoder` with `set_watermark("bits", bits)` and `encode(bgr, "dwtDct")`."""
    rows, cols = bgr.shape[0] // 4 * 4, bgr.shape[1] // 4 * 4
    yuv = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV)
    ca, ch, cv, cd = _haar(yuv[:rows, :cols, 1].astype(np.float64))
    _embed(ca, bits)
    yuv[:rows, :cols, 1] = _inverse(ca, cv, ch, cd)  # the reference swaps cH and cV here
    return np.asarray(cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR), dtype=np.uint8)
