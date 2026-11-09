"""Synthetic pictures for `forensics.py` tests (tasks M4-01, M4-02), generated from fixed seeds.

Nothing here is committed media: every picture is built when a test needs it. The pictures
have the property each method measures (a once-compressed patch in a twice-compressed JPEG; a
patch with another noise level), not the look or statistics of real photographs.
"""

import io
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

Image8 = NDArray[np.uint8]
Box = tuple[int, int, int, int]  # x, y, width, height

# AC1 (M4-01 spec): the background is saved at 60, a patch from the uncompressed source is
# pasted, and the result is saved at 95 (the spec's starting pair, which shows contrast on the
# fine texture below).
ELA_FIRST_QUALITY = 60
ELA_FINAL_QUALITY = 95
ELA_SIZE = (1024, 768)
ELA_BOX: Box = (400, 304, 128, 96)  # on the 16 px grid
NOISE_SIZE = (1024, 768)
NOISE_BOX: Box = (416, 288, 160, 160)
NOISE_SIGMA = 2.0
NOISE_PATCH_SIGMA = 8.0
NOISE_BLUR = 3.0  # Gaussian blur of the low patch: its noise falls well below sigma 0.5


def texture(seed: int, size: tuple[int, int], amplitude: float = 15.0) -> Image8:
    """A fine seeded texture (blurred white noise, sigma 0.6 px, `amplitude` grey levels) on a
    smooth colour field: high-frequency detail everywhere, no sharp edges."""
    width, height = size
    rng = np.random.default_rng(seed)
    channels = []
    for _ in range(3):
        fine = cv2.GaussianBlur(rng.normal(0, 1, (height, width)).astype(np.float32), (0, 0), 0.6)
        coarse = cv2.GaussianBlur(rng.normal(0, 1, (height, width)).astype(np.float32), (0, 0), 40)
        channels.append(128 + fine / fine.std() * amplitude + coarse / coarse.std() * 25)
    return np.clip(np.stack(channels, axis=2), 0, 255).astype(np.uint8)


def _jpeg_bytes(
    pixels: Image8, quality: int, exif: Image.Exif | None = None, *, progressive: bool = False
) -> bytes:
    buffer = io.BytesIO()
    image = Image.fromarray(pixels, "RGB")
    if exif is None:
        image.save(buffer, "JPEG", quality=quality, progressive=progressive)
    else:
        image.save(buffer, "JPEG", quality=quality, exif=exif, progressive=progressive)
    return buffer.getvalue()


def _decode(data: bytes) -> Image8:
    with Image.open(io.BytesIO(data)) as image:
        return np.array(image.convert("RGB"), dtype=np.uint8)


def ela_pixels(seed: int = 11, *, patch: bool = True, box: Box = ELA_BOX) -> Image8:
    """The picture before its final save: the texture saved at `ELA_FIRST_QUALITY` and decoded,
    with (when `patch`) the `box` area copied back from the uncompressed texture."""
    source = texture(seed, ELA_SIZE)
    once = _decode(_jpeg_bytes(source, ELA_FIRST_QUALITY))
    if patch:
        x, y, w, h = box
        once[y : y + h, x : x + w] = source[y : y + h, x : x + w]
    return once


def ela_jpeg(
    path: Path, seed: int = 11, *, patch: bool = True, orientation: int | None = None
) -> Path:
    """`ela_pixels` saved at `ELA_FINAL_QUALITY` to `path`, with an EXIF orientation if given
    (the stored pixels are the same either way)."""
    exif = None
    if orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = orientation
    path.write_bytes(_jpeg_bytes(ela_pixels(seed, patch=patch), ELA_FINAL_QUALITY, exif))
    return path


NoisePatch = Literal["none", "high", "low"]


def smooth_field(seed: int, size: tuple[int, int]) -> NDArray[np.float64]:
    """A smooth seeded colour field (no texture, no edges), as floats."""
    width, height = size
    rng = np.random.default_rng(seed)
    channels = []
    for _ in range(3):
        coarse = cv2.GaussianBlur(rng.normal(0, 1, (height, width)).astype(np.float32), (0, 0), 30)
        channels.append(128 + coarse / coarse.std() * 35)
    return np.stack(channels, axis=2).astype(np.float64)


def noise_pixels(
    seed: int = 5,
    patch: NoisePatch = "none",
    *,
    size: tuple[int, int] = NOISE_SIZE,
    box: Box = NOISE_BOX,
) -> Image8:
    """A smooth field with Gaussian noise of sigma 2 and, in `box`, noise of sigma 8 (`high`)
    or the noisy picture blurred so its noise falls below sigma 0.5 (`low`)."""
    base = smooth_field(seed, size)
    rng = np.random.default_rng(seed + 1000)
    noisy = base + rng.normal(0, NOISE_SIGMA, base.shape)
    x, y, w, h = box
    if patch == "high":
        noisy[y : y + h, x : x + w] = base[y : y + h, x : x + w] + rng.normal(
            0, NOISE_PATCH_SIGMA, (h, w, 3)
        )
    elif patch == "low":
        blurred = cv2.GaussianBlur(noisy.astype(np.float32), (0, 0), NOISE_BLUR)
        noisy[y : y + h, x : x + w] = blurred[y : y + h, x : x + w]
    return np.clip(np.round(noisy), 0, 255).astype(np.uint8)


def save_png(pixels: Image8, path: Path) -> Path:
    Image.fromarray(pixels, "RGB").save(path, "PNG")
    return path


def save_jpeg(pixels: Image8, path: Path, quality: int = 95) -> Path:
    path.write_bytes(_jpeg_bytes(pixels, quality))
    return path


def iou(a: Box, b: Box) -> float:
    """Intersection over union of two (x, y, width, height) boxes."""
    ax0, ay0, aw, ah = a
    bx0, by0, bw, bh = b
    w = max(0, min(ax0 + aw, bx0 + bw) - max(ax0, bx0))
    h = max(0, min(ay0 + ah, by0 + bh) - max(ay0, by0))
    inter = w * h
    return inter / (aw * ah + bw * bh - inter)


def overlaps(a: Box, b: Box) -> bool:
    return iou(a, b) > 0


# M4-02 (`jpeg_dq`): pictures saved at fixed qualities. `ghost_jpeg` is the former AC2 splice
# (a background saved at 60, then at 90, with a 128x128 patch from the uncompressed source):
# since JPEG ghosts were switched off (ADR-0021 amendment of 2026-11-09) it checks that
# `jpeg_dq` gives no region, and it feeds `scripts/dev/ghost_variants.py`'s tests. Amplitude 8
# is the background on which the ghost of the first save is clear (on stronger textures it is
# not readable at all).
DQ_SIZE = (1024, 768)
DQ_SEED = 3
GHOST_AMPLITUDE = 8.0
GHOST_FIRST_QUALITY = 60
GHOST_FINAL_QUALITY = 90
GHOST_BOX: Box = (448, 320, 128, 128)


def dq_jpeg(
    path: Path,
    qualities: tuple[int, ...],
    *,
    seed: int = DQ_SEED,
    amplitude: float = 15.0,
    patch: Box | None = None,
    progressive: bool = False,
) -> Path:
    """The texture saved at each quality in turn (decoded between saves) to `path`; with
    `patch`, that box is copied from the uncompressed texture before the last save."""
    source = texture(seed, DQ_SIZE, amplitude)
    pixels = source
    for quality in qualities[:-1]:
        pixels = _decode(_jpeg_bytes(pixels, quality))
    if patch is not None:
        x, y, w, h = patch
        pixels = pixels.copy()
        pixels[y : y + h, x : x + w] = source[y : y + h, x : x + w]
    path.write_bytes(_jpeg_bytes(pixels, qualities[-1], progressive=progressive))
    return path


def ghost_jpeg(path: Path, *, patch: bool = True) -> Path:
    """The AC2 picture (AC3 without the patch)."""
    return dq_jpeg(
        path, (GHOST_FIRST_QUALITY, GHOST_FINAL_QUALITY), amplitude=GHOST_AMPLITUDE,
        patch=GHOST_BOX if patch else None,
    )  # fmt: skip


def flat_jpeg(path: Path, size: tuple[int, int] = (256, 192)) -> Path:
    """A single-colour JPEG (quality 85)."""
    pixels = np.full((size[1], size[0], 3), (120, 140, 160), dtype=np.uint8)
    path.write_bytes(_jpeg_bytes(pixels, 85))
    return path


def renumber_luma_table(data: bytes, new_id: int = 2) -> bytes:
    """`data` with quantisation table 0 renamed to `new_id` in its DQT segment and in the
    frame header's components that use it: a valid JPEG without a table 0."""
    out = bytearray(data)
    pos = 2
    while pos + 4 <= len(out):
        if out[pos] != 0xFF:
            raise ValueError("unexpected byte outside a segment")
        marker = out[pos + 1]
        length = int.from_bytes(out[pos + 2 : pos + 4], "big")
        body = pos + 4
        if marker == 0xDB:  # DQT: (Pq << 4 | Tq) then 64 or 128 bytes, repeated
            at = body
            while at < pos + 2 + length:
                precision, table = out[at] >> 4, out[at] & 0x0F
                if table == 0:
                    out[at] = (precision << 4) | new_id
                at += 1 + (128 if precision else 64)
        elif marker in (0xC0, 0xC1, 0xC2):  # SOF: components of 3 bytes after 6 header bytes
            count = out[body + 5]
            for c in range(count):
                tq = body + 6 + 3 * c + 2
                if out[tq] == 0:
                    out[tq] = new_id
        elif marker == 0xDA:  # SOS: entropy-coded data follows
            break
        pos += 2 + length
    return bytes(out)


# M4-03 (`copy_move`): a coarser texture than `texture`. SIFT needs blob-like structure at a few
# scales to find enough keypoints inside a 120 px block (the fine texture above gives about 20
# there, most of them cut by the block's edge); this one gives the 8000 keypoints SIFT keeps.
CM_SIZE = (1024, 768)
CM_SEED = 11
CM_SOURCE: Box = (400, 300, 120, 120)
CM_TARGET: Box = (600, 300, 120, 120)  # AC1: 200 px to the right, same row
CM_SCALE = 1.2
CM_ROTATION = 15.0  # degrees, counter-clockwise as displayed (cv2.getRotationMatrix2D's sign)
CM_TURNED_SOURCE: Box = (300, 300, 120, 120)
CM_TURNED_CENTRE = (720.0, 380.0)  # where the centre of the scaled and turned copy lands
CM_TILE = 256  # 4 x 3 tiles: a few repeats, as of windows on a facade


def blob_texture(
    seed: int, size: tuple[int, int], sigmas: tuple[float, ...] = (1.5, 3.0, 6.0)
) -> Image8:
    """A seeded colour texture: the sum of white noise blurred at each of `sigmas`, 40 grey
    levels of spread per channel, no smooth areas and no repeated structure."""
    width, height = size
    rng = np.random.default_rng(seed)
    channels = []
    for _ in range(3):
        acc = np.zeros((height, width), dtype=np.float32)
        for sigma in sigmas:
            layer = cv2.GaussianBlur(
                rng.normal(0, 1, (height, width)).astype(np.float32), (0, 0), sigma
            )
            acc += layer / layer.std()
        channels.append(128 + acc / acc.std() * 40)
    return np.clip(np.stack(channels, axis=2), 0, 255).astype(np.uint8)


def copied_pixels(
    seed: int = CM_SEED, *, source: Box = CM_SOURCE, target: Box | None = CM_TARGET
) -> Image8:
    """`blob_texture` with the `source` block copied unchanged onto `target` (none: no copy)."""
    pixels = blob_texture(seed, CM_SIZE)
    if target is not None:
        sx, sy, w, h = source
        tx, ty = target[:2]
        pixels[ty : ty + h, tx : tx + w] = pixels[sy : sy + h, sx : sx + w]
    return pixels


def turned_matrix() -> NDArray[np.float64]:
    """The 2x3 matrix that scales `CM_TURNED_SOURCE` by `CM_SCALE`, turns it by `CM_ROTATION`
    about its centre and moves that centre to `CM_TURNED_CENTRE`."""
    x, y, w, h = CM_TURNED_SOURCE
    centre = (x + w / 2, y + h / 2)
    matrix = np.asarray(cv2.getRotationMatrix2D(centre, CM_ROTATION, CM_SCALE), dtype=np.float64)
    matrix[:, 2] += np.asarray(CM_TURNED_CENTRE) - np.asarray(centre)
    return matrix


def turned_pixels(seed: int = CM_SEED) -> tuple[Image8, Box]:
    """`blob_texture` with `CM_TURNED_SOURCE` scaled, turned and pasted at `CM_TURNED_CENTRE`
    (bilinear), and the bounding box of the pasted area."""
    pixels = blob_texture(seed, CM_SIZE)
    width, height = CM_SIZE
    matrix = turned_matrix()
    warped = cv2.warpAffine(pixels, matrix, (width, height), flags=cv2.INTER_LINEAR)
    block = np.zeros((height, width), dtype=np.uint8)
    x, y, w, h = CM_TURNED_SOURCE
    block[y : y + h, x : x + w] = 255
    area = cv2.warpAffine(block, matrix, (width, height), flags=cv2.INTER_NEAREST) > 0
    out = pixels.copy()
    out[area] = warped[area]
    ys, xs = np.nonzero(area)
    x0, y0, x1, y1 = int(np.min(xs)), int(np.min(ys)), int(np.max(xs)), int(np.max(ys))
    return out, (x0, y0, x1 - x0 + 1, y1 - y0 + 1)


def tiled_pixels(seed: int = CM_SEED, size: tuple[int, int] = CM_SIZE) -> Image8:
    """A `CM_TILE` px tile of `blob_texture` repeated over the picture, with Gaussian noise
    (sigma 2) and one save at quality 90: the known false positive of copy-move (repeated
    structure that is not an edit). Exact tiles give no pair at all: every keypoint then has
    several neighbours at distance 0, and g2NN keeps none of them (0 / 0 is not below 0.5)."""
    width, height = size
    tile = blob_texture(seed, (CM_TILE, CM_TILE))
    reps = (height // CM_TILE + 1, width // CM_TILE + 1, 1)
    tiled = np.tile(tile, reps)[:height, :width].astype(np.float64)
    noisy = tiled + np.random.default_rng(seed + 1).normal(0, 2, tiled.shape)
    return _decode(_jpeg_bytes(np.clip(np.round(noisy), 0, 255).astype(np.uint8), 90))


def large_copied_pixels(seed: int = CM_SEED) -> tuple[Image8, Box, Box]:
    """A 4000x3000 picture (a 2000x1500 `blob_texture` enlarged twice) with a 240 px block
    copied 480 px to the right, and the source and target boxes in its pixels."""
    small = blob_texture(seed, (2000, 1500))
    pixels = np.asarray(cv2.resize(small, (4000, 3000), interpolation=cv2.INTER_LINEAR))
    source: Box = (1600, 1200, 240, 240)
    target: Box = (2080, 1200, 240, 240)
    sx, sy, w, h = source
    tx, ty = target[:2]
    pixels[ty : ty + h, tx : tx + w] = pixels[sy : sy + h, sx : sx + w]
    return np.ascontiguousarray(pixels), source, target
