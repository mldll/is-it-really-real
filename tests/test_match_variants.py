"""Tests for `scripts/dev/match_variants.py`, the measurement aid for the two parked loosenings
of `match.py` (ADR-0023 section 4.1, B-134; M4-06). Synthetic pictures only."""

from pathlib import Path
from typing import Any

import match_variants
import numpy as np
import pytest
from irr_common import align
from PIL import Image

from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_irr_common_align import changed, textured_strip
from tests.test_match import by_name, fetch_output, image_item, make_run, result_of, run_match


@pytest.mark.slow
def test_todays_column_equals_match_py(tmp_path: Path, media: MediaFixtures, capsys: Any) -> None:
    """AC6: on the synthetic copies, the column `today` is the class `match.py` records."""
    candidates = {
        "identical.jpg": media.camera,
        "recompressed.jpg": media.recompressed,
        "crop_rotated.jpg": media.crop_rotated,
        "edited.jpg": media.edited,
        "different.jpg": media.different,
        "stretched_blur.jpg": media.stretched_blur,
        "mirrored.jpg": media.mirrored,
    }
    run = make_run(tmp_path, media.camera, capsys)
    items = [image_item(run, path, name=name) for name, path in candidates.items()]
    recorded = by_name(result_of(run_match(run, capsys, fetch_output(run, items))))
    for name, path in candidates.items():
        row = match_variants.compare_pair(media.camera, path)
        expected: str = recorded[name].cls
        if expected == "different":
            expected = f"different ({recorded[name].unmatched_reason})"
        assert row.today == expected, name


@pytest.mark.slow
def test_variant_a_accepts_the_textured_strip(tmp_path: Path) -> None:
    """AC6: a subject with a textureless part: today's spread rule refuses the darker copy a
    pixel class (the hashes still make it `near_duplicate`), variant (a) accepts it; variant
    (b) does not change the spread rule."""
    subject, candidate = textured_strip(tmp_path)
    row = match_variants.compare_pair(subject, candidate)
    assert row.today == "near_duplicate"
    assert row.with_a == "recompressed"
    assert row.with_b == "near_duplicate"
    assert row.cells == "3/9 (detail 3)"


@pytest.mark.slow
def test_variant_b_accepts_a_gamma_rendering(tmp_path: Path, media: MediaFixtures) -> None:
    """AC6: a gamma-1.8 rendering: the linear map does not lay it over, the monotone curve does."""
    path = changed(media.camera, tmp_path / "g18.jpg", lambda x: 255 * (x / 255) ** 1.8)
    row = match_variants.compare_pair(media.camera, path)
    assert row.today == "near_duplicate"  # no pixel class; the hashes are close
    assert row.with_a == row.today
    assert row.with_b == "recompressed"
    assert row.psnr_db is not None
    assert row.psnr_db < align.PSNR_CROP_DB


@pytest.mark.slow
def test_neither_variant_lays_an_unrelated_picture_over(media: MediaFixtures) -> None:
    row = match_variants.compare_pair(media.camera, media.different)
    assert (row.today, row.with_a, row.with_b) == ("different (pixels_differ)",) * 3


def test_the_variants_do_not_change_the_rules() -> None:
    assert match_variants.VARIANTS["a"] != align.TODAY
    assert match_variants.VARIANTS["b"] != align.TODAY
    assert align.Variant() == align.TODAY


@pytest.mark.slow
def test_the_cli_prints_one_row_per_pair_and_writes_nothing(
    tmp_path: Path, media: MediaFixtures, capsys: pytest.CaptureFixture[str]
) -> None:
    before = sorted(tmp_path.rglob("*"))
    code = match_variants.main(
        ["--pair", str(media.camera), str(media.recompressed),
         "--pair", str(media.camera), str(media.different)]
    )  # fmt: skip
    assert code == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["subject", "candidate", "today", "with", "a", "with", "b",
                                "psnr_db", "cells"]  # fmt: skip
    assert len(lines) == 3
    assert lines[1].split()[:5] == ["camera.jpg", "recompressed.jpg", "recompressed",
                                    "recompressed", "recompressed"]  # fmt: skip
    assert "different (pixels_differ)" in lines[2]
    assert sorted(tmp_path.rglob("*")) == before


def test_a_flat_candidate_has_no_cells(media: MediaFixtures, tmp_path: Path) -> None:
    flat = tmp_path / "flat.png"
    Image.fromarray(np.full((50, 70, 3), 90, dtype=np.uint8)).save(flat)
    row = match_variants.compare_pair(media.camera, flat)
    assert row.cells == "-"
    assert row.today == "different (not_aligned)"
