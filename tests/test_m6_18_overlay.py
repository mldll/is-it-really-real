"""A border overlay is no edit (task M6-18, acceptance criteria 1 and 2; ADR-0030 section 1,
EVIDENCE-RULES section 7, `NEAR_DUP` and `LOCAL_EDIT` rows).

A pair that would be `edited` whose one differing region touches the border of the compared
overlap and covers at most 5 % of it is `near_duplicate` with `overlay: true` and the region's
box; it counts for `NEAR_DUP` and `EARLIER_COPY`, never for `LOCAL_EDIT`, and a row near a limit
is never re-classed. The pictures are synthetic: the camera fixture with a striped "logo"
pasted on the block grid of the reduced overlap (32 subject pixels per block), so the region's
share is known exactly (20 of 768 blocks: 2.6 %, the R2 social card of M6-05).
"""

from pathlib import Path
from typing import Any

import firstseen
import match
import numpy as np
import pytest
from irr_common import align
from irr_common.board_gates import GateTag
from irr_common.firstseen_model import TimelineCandidate
from irr_common.match_model import MatchCandidate
from irr_common.rundir import RunDir
from PIL import Image

from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_firstseen import candidate, record, tags_at
from tests.test_irr_common_align import grey
from tests.test_match import (
    by_name,
    cli,
    fetch_output,
    image_item,
    make_run,
    result_of,
    run_match,
)

C = GateTag
BLOCK = 32  # subject pixels per block of the camera fixture's reduced overlap (1024 -> 512)
CORNER = (864, 0, 160, 128)  # top-right, 5 x 4 blocks: 20 of 768 blocks, 2.6 % of the overlap


def logo(base: np.ndarray[Any, Any], box: tuple[int, int, int, int]) -> np.ndarray[Any, Any]:
    """`base` with black and white stripes (4 px) over `box` (x, y, w, h): every block of the box
    differs from any photo by far more than the block limit."""
    out = base.copy()
    x, y, w, h = box
    stripes = np.where((np.arange(w)[None, :] // 4) % 2 == 0, 0, 255).astype(np.uint8)
    out[y : y + h, x : x + w] = np.repeat(stripes, h, axis=0)[:, :, None]
    return out


def camera_pixels(media: MediaFixtures) -> np.ndarray[Any, Any]:
    with Image.open(media.camera) as img:
        return np.asarray(img.convert("RGB"))


def card(media: MediaFixtures, path: Path, *boxes: tuple[int, int, int, int]) -> Path:
    """The camera fixture with a logo in each box, lossless (only the boxes differ)."""
    pixels = camera_pixels(media)
    for box in boxes:
        pixels = logo(pixels, box)
    Image.fromarray(pixels).save(path)
    return path


def matched(
    tmp_path: Path, media: MediaFixtures, capsys: Any, **cards: Path
) -> tuple[RunDir, dict[str, MatchCandidate], str]:
    run = make_run(tmp_path, media.camera, capsys)
    items = [image_item(run, path, name=name) for name, path in cards.items()]
    path = run_match(run, capsys, fetch_output(run, items))
    return run, by_name(result_of(path)), capsys.readouterr().out


# --- AC1: the R2 shape, a logo in a corner ----------------------------------------------------


def test_the_corner_logo_is_one_region_of_2_6_percent(media: MediaFixtures, tmp_path: Path) -> None:
    """The precondition: without the overlay rule the pair is `edited` (one region, 2.6 %)."""
    pair = align.align_pair(grey(media.camera), grey(card(media, tmp_path / "c.png", CORNER)))
    assert pair is not None
    geo, cmp = pair
    assert align.pixel_class(geo, cmp) == "edited"
    assert (cmp.regions, cmp.blocks) == (1, 20)
    assert cmp.area == pytest.approx(20 / 768)
    assert 0.025 < cmp.area < 0.027
    assert cmp.bbox == CORNER
    assert align.touches_border(cmp)
    assert align.is_overlay(geo, cmp)
    assert not align.near_threshold(geo, cmp)


def test_a_corner_logo_is_a_near_duplicate_overlay_row(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run, rows, _ = matched(
        tmp_path, media, capsys, **{"card.png": card(media, tmp_path / "a.png", CORNER)}
    )
    row = rows["card.png"]
    assert (row.cls, row.overlay, row.overlay_box) == ("near_duplicate", True, CORNER)
    assert row.near_threshold is False
    assert row.local_difference is None  # no mask: the row is no edit
    assert not list((run.path / "match").glob("diffs/*"))
    assert row.alignment is not None
    assert row.alignment.psnr_db is None  # over the unflagged blocks: identical
    assert row.alignment.overlap_box == (0, 0, 1024, 768)


def test_the_summary_names_the_overlay(tmp_path: Path, media: MediaFixtures, capsys: Any) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    item = image_item(run, card(media, tmp_path / "a.png", CORNER), name="card.png")
    rel = fetch_output(run, [item])
    code, out, err = cli(match.main, ["--run", str(run.path), "--fetch", rel], capsys)
    assert code == 0, err
    assert "M1 near_duplicate (overlay at the border):" in out


def test_the_thresholds_record_the_overlay_limit() -> None:
    assert match.thresholds(align)["overlay_max_area"] == align.OVERLAY_MAX_AREA == 0.05


def test_firstseen_copies_the_overlay_flag(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    item = image_item(run, card(media, tmp_path / "a.png", CORNER), name="card.png")
    path = run_match(run, capsys, fetch_output(run, [item]))
    (row,) = result_of(path).candidates
    fields = firstseen._row_fields(firstseen.Joined(candidate=row, image=item, page=None))
    assert fields["overlay"] is True
    assert fields["cls"] == "near_duplicate"
    dated = TimelineCandidate.model_validate(
        {**fields, "archived_at": "2020-01-01T00:00:00Z", "archive_status": "found",
         "page_first_archived_at": None}
    )  # fmt: skip
    assert dated.overlay is True


def test_the_overlay_row_gives_earlier_copy_and_never_local_edit(run_gates: RunDir) -> None:
    """The firstseen row of the branded copy, archived years before C1 (a time claim of 2024):
    `NEAR_DUP` and `EARLIER_COPY`, no `LOCAL_EDIT`."""
    row = candidate("M1", "near_duplicate", "2020-01-01T00:00:00Z", overlay=True)
    assert tags_at(run_gates, record(row), "/result/candidates/0") == {C.NEAR_DUP, C.EARLIER_COPY}
    assert tags_at(run_gates, record(row), "/result/candidates/0", target="H:manipulated",
                   direction="supports") == {C.NEAR_DUP}  # fmt: skip


def test_an_edited_row_marked_overlay_never_gives_local_edit(run_gates: RunDir) -> None:
    """EVIDENCE-RULES `LOCAL_EDIT`: "and the candidate is not a row with `overlay: true`", also
    for a row whose class says `edited` (a record written by hand)."""
    plain = candidate("M1", "edited", "2020-01-01T00:00:00Z")
    pointer, target = "/result/candidates/0", "H:manipulated"
    assert C.LOCAL_EDIT in tags_at(run_gates, record(plain), pointer, target=target,
                                   direction="supports")  # fmt: skip
    marked = candidate("M1", "edited", "2020-01-01T00:00:00Z", overlay=True)
    assert tags_at(run_gates, record(marked), pointer, target=target, direction="supports") == set()


def test_an_overlay_copy_archived_first_withholds_a_later_local_edit(run_gates: RunDir) -> None:
    """It counts like any `NEAR_DUP` class, also where copies withhold (B-138 c)."""
    overlay = candidate("M1", "near_duplicate", "2019-01-01T00:00:00Z", overlay=True)
    edited = candidate("M2", "edited", "2020-01-01T00:00:00Z")
    tags = tags_at(run_gates, record(overlay, edited), "/result/candidates/1",
                   target="H:manipulated", direction="supports")  # fmt: skip
    assert C.LOCAL_EDIT not in tags


@pytest.fixture(scope="module")
def run_gates(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    from tests.gate_records import RUN_ID
    from tests.gate_records import make_run as make_gate_run

    return make_gate_run(tmp_path_factory.mktemp("overlay") / RUN_ID)


# --- AC1: a row near a limit is never re-classed -------------------------------------------


def test_an_overlay_pair_near_a_limit_stays_edited(
    tmp_path: Path, media: MediaFixtures, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The overlay test comes after the existing near-limit flags (ADR-0030 section 1): a flagged
    row keeps its class and its flag, and so gives no tag."""
    monkeypatch.setattr(align, "near_threshold", lambda geo, cmp: True)
    _, rows, _ = matched(
        tmp_path, media, capsys, **{"card.png": card(media, tmp_path / "a.png", CORNER)}
    )
    row = rows["card.png"]
    assert (row.cls, row.overlay, row.near_threshold) == ("edited", False, True)
    assert row.overlay_box is None
    assert row.local_difference is not None


# --- AC2: away from the border, above 5 %, two regions: as before M6-18 --------------------------


CENTRE = (448, 320, 160, 128)  # 2.6 %, touching no border
LARGE = (704, 0, 320, 192)  # 10 x 6 blocks: 7.8 %, at the border
OTHER_CORNER = (0, 640, 160, 128)  # bottom-left


@pytest.mark.parametrize(
    ("boxes", "expected"),
    [((CENTRE,), "edited"), ((LARGE,), "edited"), ((CORNER, OTHER_CORNER), None)],
    ids=["centre", "above-5-percent", "two-regions"],
)
def test_other_differences_keep_their_class(
    tmp_path: Path,
    media: MediaFixtures,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
    boxes: tuple[tuple[int, int, int, int], ...],
    expected: str | None,
) -> None:
    path = card(media, tmp_path / "a.png", *boxes)
    _, rows, _ = matched(tmp_path / "with", media, capsys, **{"card.png": path})
    monkeypatch.setattr(align, "is_overlay", lambda geo, cmp: False)  # the rule before M6-18
    _, before, _ = matched(tmp_path / "without", media, capsys, **{"card.png": path})
    row = rows["card.png"]
    assert (row.overlay, row.overlay_box) == (False, None)
    assert row.cls == before["card.png"].cls
    if expected is not None:
        assert row.cls == expected
    else:  # two regions are never a local difference: no pixel class
        assert row.cls in ("near_duplicate", "different")


def test_the_border_test_reads_the_edge_of_the_overlap() -> None:
    """A flagged block in the outer row or column of the grid, or next to a block outside the
    overlap (a warped crop's edge), touches the border; one inside does not."""
    valid = np.ones((6, 8), dtype=bool)
    flagged = np.zeros_like(valid)
    flagged[2, 3] = True
    cmp = align.Comparison(flagged, valid, 1, 1 / 48, 30.0, 40.0, (0, 0, 1, 1), 1.0, (0, 0))
    assert not align.touches_border(cmp)
    valid_cut = valid.copy()
    valid_cut[2, 4] = False  # the overlap ends next to the flagged block
    assert align.touches_border(align.Comparison(flagged, valid_cut, 1, 1 / 47, 30.0, 40.0,
                                                 (0, 0, 1, 1), 1.0, (0, 0)))  # fmt: skip
    edge = np.zeros_like(valid)
    edge[5, 3] = True
    assert align.touches_border(align.Comparison(edge, valid, 1, 1 / 48, 30.0, 40.0,
                                                 (0, 0, 1, 1), 1.0, (0, 0)))  # fmt: skip


def test_the_model_ties_the_box_to_the_flag() -> None:
    base = {
        "id": "M1", "image": {"path": "pages/images/a.jpg", "sha256": "a" * 64},
        "fetch": {"path": "pages/fetch.json", "sha256": "b" * 64}, "candidate": None,
        "page_url": None, "image_url": "https://x.example/a.jpg", "class": "near_duplicate",
        "keyframe": None, "phash_distance": 2, "dhash_distance": 3, "alignment": None,
        "local_difference": None, "flat": False,
    }  # fmt: skip
    assert MatchCandidate.model_validate(base).overlay is False  # records before M6-18
    MatchCandidate.model_validate({**base, "overlay": True, "overlay_box": [0, 0, 5, 5]})
    for bad in ({"overlay": True}, {"overlay_box": [0, 0, 5, 5]}):
        with pytest.raises(ValueError, match="overlay_box"):
            MatchCandidate.model_validate({**base, **bad})


def test_a_logo_at_the_corner_of_a_cropped_card_is_an_overlay(
    media: MediaFixtures, tmp_path: Path
) -> None:
    """A social card is often a crop: the border is the crop's edge, where the overlap ends
    (a similarity alignment)."""
    x0, y0, x1, y1 = media.crop_box
    pixels = camera_pixels(media)[y0:y1, x0:x1]
    path = tmp_path / "cropped-card.png"
    Image.fromarray(logo(pixels, (0, 0, 100, 80))).save(path)
    pair = align.align_pair(grey(media.camera), grey(path))
    assert pair is not None
    geo, cmp = pair
    assert geo.relation == "similarity"
    assert align.pixel_class(geo, cmp) == "edited"
    assert align.touches_border(cmp)
    assert cmp.area <= align.OVERLAY_MAX_AREA
    assert align.is_overlay(geo, cmp)
    centre = tmp_path / "cropped-centre.png"
    Image.fromarray(logo(pixels, (260, 190, 100, 80))).save(centre)
    pair = align.align_pair(grey(media.camera), grey(centre))
    assert pair is not None
    assert align.pixel_class(*pair) == "edited"
    assert not align.is_overlay(*pair)
