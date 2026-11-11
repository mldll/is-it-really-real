"""Measure the two parked loosenings of `match.py` on pairs of pictures (ADR-0023 section 4.1,
B-134; docs/dev/IDEAS.md I-015; M4-06).

Usage:
    uv run python scripts/dev/match_variants.py --pair SUBJECT CANDIDATE [--pair ...]

For each pair it prints one table row: the class `match.py` gives today, the class with each
variant, the PSNR of today's comparison and the spread of ORB's inliers over the 3x3 grid of
the overlap (cells with at least `SUPPORT_CELL_INLIERS` inliers, and how many cells have
subject detail). The variants:

(a) `spread_detail`: the spread rule of the tone-mapped fallback counts only the grid cells
    where the subject has detail (at least `SUPPORT_CELL_INLIERS` ORB keypoints of the
    subject), so a copy over black space is not refused for cells where no feature can exist;
(b) `tone_curve`: the tone-mapped fallback fits a monotone non-decreasing tone curve
    (isotonic regression of subject on candidate luminance over the valid blocks) instead of
    one gain and offset.

Both are parameters of `irr_common.align` (`align.Variant`) whose defaults are today's rules,
so the skill's behaviour does not change. M4-06 adopts a variant only if no look-alike pair or
neighbouring frame passes it. This is a developer measurement aid: nothing in `skills/` imports
it, it writes nothing into runs, and its output is not evidence.
"""

import argparse
import hashlib
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "skills" / "is-it-really-real" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import match  # noqa: E402
import numpy as np  # noqa: E402
from irr_common import align  # noqa: E402
from irr_common.media import open_image  # noqa: E402

VARIANTS: dict[str, align.Variant] = {
    "a": align.Variant(spread_detail=True),
    "b": align.Variant(tone_curve=True),
}
HEADER = ("subject", "candidate", "today", "with a", "with b", "psnr_db", "cells")


class _AlignWith:
    """`irr_common.align` with `align_pair` bound to one variant, so `match.classify` (which
    takes the module) classifies a pair exactly as `match.py` does, under that variant."""

    def __init__(self, variant: align.Variant) -> None:
        self._variant = variant

    def __getattr__(self, name: str) -> Any:
        return getattr(align, name)

    def align_pair(
        self, subject: align.Grey, candidate: align.Grey
    ) -> tuple[align.Geometry, align.Comparison] | None:
        return align.align_pair(subject, candidate, self._variant)


@dataclass(frozen=True)
class Row:
    """One pair: the classes today and with each variant, today's PSNR and inlier spread."""

    subject: str
    candidate: str
    today: str
    with_a: str
    with_b: str
    psnr_db: float | None
    cells: str

    def cols(self) -> tuple[str, ...]:
        psnr = "-" if self.psnr_db is None else f"{self.psnr_db:.2f}"
        return (self.subject, self.candidate, self.today, self.with_a, self.with_b, psnr,
                self.cells)  # fmt: skip


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _label(outcome: Any) -> str:
    if outcome.cls == "different":
        return f"different ({outcome.reason})"
    return str(outcome.cls)


def spread(subject: align.Grey, candidate: align.Grey, geo: align.Geometry | None) -> str:
    """`<cells with inliers>/9 (detail <cells with subject detail>)` over the overlap's box, or
    `-` without a geometry or an ORB transform."""
    if geo is None:
        return "-"
    found = align._estimate_points(subject, candidate)
    if found is None:
        return "-"
    _, points = found
    s_h, s_w = subject.shape
    c_h, c_w = candidate.shape
    footprint = align._clip(align._apply(geo.matrix, align._corners(c_w, c_h)), s_w, s_h)
    if len(footprint) < 3:
        return "-"
    low, high = np.min(footprint, axis=0), np.max(footprint, axis=0)
    box = (float(low[0]), float(low[1]), float(high[0]), float(high[1]))
    used = int(align._cells(points, box).sum())
    detail = int(align._cells(align._subject_detail(subject), box).sum())
    return f"{used}/9 (detail {detail})"


def compare_pair(subject: Path, candidate: Path) -> Row:
    """The row of one pair. The candidate is compared with the subject as `match.py` compares a
    fetched image with a still subject (orientation, fallbacks and hashes included); a turned
    or mirrored candidate's cells are counted as it lies upright."""
    picture = match._picture(align, subject, None, _sha256(subject))
    image = open_image(candidate).convert("RGB")
    grey = align.luminance(np.asarray(image))
    sha = _sha256(candidate)
    today = match.classify(align, picture, sha, image, grey)
    others = {name: match.classify(_AlignWith(v), picture, sha, image, grey)
              for name, v in VARIANTS.items()}  # fmt: skip
    psnr: float | None = None
    cells = "-"
    if today.geometry is not None and today.comparison is not None:
        cmp = today.comparison
        value = cmp.psnr_unflagged_db if today.cls == "edited" else cmp.psnr_db
        psnr = None if np.isinf(value) else float(value)
        upright = np.ascontiguousarray(grey[:, ::-1]) if today.geometry.mirrored else grey
        upright = np.ascontiguousarray(np.rot90(upright, -today.geometry.quarter_turns))
        cells = spread(picture.grey, upright, today.geometry)
    return Row(subject.name, candidate.name, _label(today), _label(others["a"]),
               _label(others["b"]), psnr, cells)  # fmt: skip


def table(rows: Sequence[Row]) -> list[str]:
    """The rows as a plain-text table with a header, columns padded to their widest cell."""
    cols = [HEADER, *(row.cols() for row in rows)]
    widths = [max(len(c[i]) for c in cols) for i in range(len(HEADER))]
    return ["  ".join(cell.ljust(w) for cell, w in zip(c, widths, strict=True)).rstrip()
            for c in cols]  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="match_variants.py",
        description=(
            "Compare picture pairs with match.py's rules today and with the two parked "
            "loosenings of ADR-0023 section 4.1: (a) spread rule over cells with subject "
            "detail, (b) a monotone tone curve. Prints one table row per pair; writes nothing."
        ),
        epilog="Developer measurement aid for M4-06; its output is not evidence.",
    )
    parser.add_argument(
        "--pair",
        nargs=2,
        action="append",
        required=True,
        metavar=("SUBJECT", "CANDIDATE"),
        type=Path,
        help="a subject picture and a candidate picture (repeatable)",
    )
    args = parser.parse_args(argv)
    for line in table([compare_pair(s, c) for s, c in args.pair]):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
