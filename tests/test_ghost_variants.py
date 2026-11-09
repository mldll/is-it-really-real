"""Tests for `scripts/dev/ghost_variants.py`, the measurement aid for the parked JPEG-ghost
redesign (docs/dev/IDEAS.md I-016). Synthetic pictures only; the real-photo numbers are in
ADR-0021's amendment of 2026-11-09."""

import io
from pathlib import Path
from typing import Any

import ghost_variants
import numpy as np
import pytest
from PIL import Image

from tests.fixtures import forensics_fixtures as ff


def decoded(path: Path) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"), dtype=np.uint8)


def overlap(region: list[Any], box: ff.Box) -> float:
    return ff.iou((region[0], region[1], region[2], region[3]), box)


def test_the_candidate_finds_the_patch_of_the_spliced_picture(tmp_path: Path) -> None:
    result = ghost_variants.candidate(decoded(ff.ghost_jpeg(tmp_path / "g.jpg")))
    assert result["ghost"] == 60
    assert result["regions"]
    assert overlap(result["regions"][0], ff.GHOST_BOX) >= 0.5


def test_the_candidate_reports_no_region_for_a_resized_or_flat_picture(tmp_path: Path) -> None:
    """Resizing removes the earlier ghost; the last save (85) shows as a ghost of the whole
    picture, which flags nothing."""
    spliced = decoded(ff.ghost_jpeg(tmp_path / "g.jpg"))
    small = Image.fromarray(spliced).resize((768, 576), Image.Resampling.BOX)
    buffer = io.BytesIO()
    small.save(buffer, "JPEG", quality=85)
    with Image.open(buffer) as again:
        resized = np.asarray(again.convert("RGB"), dtype=np.uint8)
    assert ghost_variants.candidate(resized) == {"ghost": 85, "regions": []}
    flat = decoded(ff.flat_jpeg(tmp_path / "flat.jpg"))
    assert ghost_variants.candidate(flat) == {"ghost": None, "regions": []}


def test_the_cli_prints_and_writes_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    photo = ff.ghost_jpeg(tmp_path / "g.jpg")
    out = tmp_path / "out.json"
    assert ghost_variants.main([str(photo), "--json", str(out)]) == 0
    assert capsys.readouterr().out.startswith("g.jpg: ghost 60, ")
    assert '"ghost": 60' in out.read_text("utf-8")
