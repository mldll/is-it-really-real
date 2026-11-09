"""Measure the parked JPEG-ghost redesign on real photos (docs/dev/IDEAS.md I-016; M4-06).

Usage:
    uv run python scripts/dev/ghost_variants.py PHOTO.jpg [PHOTO.jpg ...] [--json OUT.json]

JPEG ghosts (Farid 2009), the local reading of the M4-02 spec, are switched off in
`forensics.py` (ADR-0021 as amended on 2026-11-09). This developer tool runs the candidate
redesign of I-016 on the given files, as stored, and prints per file whether the picture shows
a ghost and which regions it would report. It is a measurement aid for M4-06, not part of the
skill: nothing in `skills/` imports it, and its output is not evidence.

The candidate, on the stored RGB pixels:

1. Re-save at qualities 50, 55, ..., 95 (Pillow, 4:2:0); per 16 px block the mean squared
   channel difference `D_q`.
2. Per block and quality 55-85: the relative dip `(min(D_{q-5}, D_{q+5}) - D_q) /
   min(D_{q-5}, D_{q+5})`. Blocks with a luminance standard deviation below 2, or a flat
   curve, are undefined.
3. The picture's ghost quality `q*` is the quality with the largest median dip over the
   defined blocks; when that median is at most 0.1 the picture shows no ghost and nothing is
   reported. The last save shows as a ghost of the whole picture when its quality is 55-85
   (a resized copy saved at 85 reads `q*` 85), which flags nothing.
4. The dip map at `q*`, undefined blocks set to its median, smoothed by a 3x3 median; flagged:
   defined blocks whose smoothed dip is below half the median. Regions: 4-connected
   components of at least 4 flagged blocks, scored by the mean of `1 - dip / median`.

Numbers measured on 16 public test photos (2026-11-09; ADR-0021 amendment): no false region
on 15 of 16 originals and of 16 re-shares, but 3-15 false regions on 12 of 16 pictures saved at
60 then 90, and the pasted area found in 7-8 of 16 such splices.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/is-it-really-real/scripts"))

import numpy as np
from irr_common import forensics as fx
from irr_common.media import open_image_stored
from numpy.typing import NDArray

QUALITIES = tuple(range(50, 100, 5))
BLOCK = 16
FLAT_STD = 2.0
MIN_DIP = 0.1  # a picture whose best median dip is at most this shows no ghost
FLAG_SHARE = 0.5  # flagged: smoothed dip below this share of the median
MIN_BLOCKS = 4


def curves(rgb: NDArray[np.uint8]) -> NDArray[np.float64]:
    """Per 16 px block and quality: the mean squared channel difference to the re-save."""
    rows, cols = rgb.shape[0] // BLOCK, rgb.shape[1] // BLOCK
    cut = rgb[: rows * BLOCK, : cols * BLOCK]
    out = np.zeros((rows, cols, len(QUALITIES)), dtype=np.float64)
    for q, quality in enumerate(QUALITIES):
        diff = cut.astype(np.int32) - fx.jpeg_roundtrip(np.ascontiguousarray(cut), quality)
        squared = (diff * diff).sum(axis=2)
        out[..., q] = squared.reshape(rows, BLOCK, cols, BLOCK).sum(axis=(1, 3)) / (
            3.0 * BLOCK * BLOCK
        )
    return out


def candidate(rgb: NDArray[np.uint8]) -> dict[str, Any]:
    """The I-016 reading of one picture: `ghost` (q* or None) and `regions` (x, y, w, h, score
    in stored pixels, ranked)."""
    import cv2

    fx.configure()
    curve = curves(rgb)
    rows, cols = curve.shape[:2]
    if rows == 0 or cols == 0:
        return {"ghost": None, "regions": []}
    grey = fx.luminance(rgb)[: rows * BLOCK, : cols * BLOCK].astype(np.float64)
    spread = grey.reshape(rows, BLOCK, cols, BLOCK).std(axis=(1, 3))
    defined = (spread >= FLAT_STD) & (np.ptp(curve, axis=2) > 0)
    if not defined.any():
        return {"ghost": None, "regions": []}
    best_k, best_median, dips = 0, -np.inf, {}
    for k in range(1, len(QUALITIES) - 2):  # qualities 55..85
        neighbours = np.minimum(curve[..., k - 1], curve[..., k + 1])
        dips[k] = (neighbours - curve[..., k]) / np.maximum(neighbours, 1e-9)
        median = float(np.median(dips[k][defined]))
        if median > best_median:
            best_k, best_median = k, median
    if best_median <= MIN_DIP:
        return {"ghost": None, "regions": []}
    dip = np.where(defined, dips[best_k], best_median).astype(np.float32)
    smooth = np.asarray(cv2.medianBlur(dip, 3), dtype=np.float64)
    flagged = defined & (smooth < FLAG_SHARE * best_median)
    scores = np.clip(1.0 - smooth / best_median, 0.0, 1.0)
    found = fx.mask_regions(flagged, scores, BLOCK, MIN_BLOCKS, "low")
    return {
        "ghost": QUALITIES[best_k],
        "regions": [[r.x, r.y, r.width, r.height, round(r.score, 4)] for r in found],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ghost_variants.py", description=__doc__.split("\n")[0])
    parser.add_argument("photos", nargs="+", type=Path)
    parser.add_argument("--json", type=Path, help="also write the results as JSON")
    args = parser.parse_args(argv)
    results = {}
    for path in args.photos:
        with open_image_stored(path) as image:
            rgb = np.ascontiguousarray(np.asarray(image.convert("RGB"), dtype=np.uint8))
        result = candidate(rgb)
        results[path.as_posix()] = result  # the path as given: equal names stay apart
        ghost = result["ghost"] or "none"
        print(f"{path.name}: ghost {ghost}, {len(result['regions'])} region(s)")
    if args.json:
        args.json.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n", "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
