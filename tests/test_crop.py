"""Tests for `crop.py` (task M6-07, ADR-0027 section 5), by acceptance criterion. No network.

The source pictures are the synthetic camera fixture (`tests/fixtures/make_fixtures.py`) and
small PNGs written here (an EXIF orientation 6 copy, an earlier crop, a keyframe, a fetched
picture), so every expected pixel is known.
"""

import hashlib
import json
import os
import re
import struct
from pathlib import Path
from typing import Any

import context
import crop
import numpy as np
import pytest
from irr_common.crop_model import NOTE, SCHEMA, CropResult
from irr_common.envelope import Envelope, read_envelope
from irr_common.hashing import sha256_file
from irr_common.media import open_image
from irr_common.outputs import latest_records
from irr_common.rundir import RunDir
from PIL import ExifTags, Image
from pydantic import ValidationError

from tests.context_fixtures import CROP, KYIV_MORNING, KYIV_PLACE, make_crop, make_run, run_cli
from tests.fixtures.make_fixtures import MediaFixtures, make_scene

pytestmark = pytest.mark.usefixtures("no_real_network")

CAMERA = "input/camera.jpg"
BOX = "100,50,64,40"


def init_run(tmp_path: Path, capsys: Any, subject: Path) -> RunDir:
    import board

    target = tmp_path / "runs" / "20260101T000000Z-0000000c"
    code, _, err = run_cli(
        board,
        ["init", "--run", str(target), "--subject", str(subject), "--context", "A street"],
        capsys,
    )
    assert code == 0, err
    return RunDir.open(target)


@pytest.fixture
def run(tmp_path: Path, capsys: Any, media: MediaFixtures) -> RunDir:
    return init_run(tmp_path, capsys, media.camera)


def crop_cli(run: RunDir, capsys: Any, *argv: str, source: str = CAMERA,
             box: str = BOX) -> tuple[int, str, str]:  # fmt: skip
    return run_cli(crop, ["--run", str(run.path), "--from", source, "--box", box, *argv], capsys)


def only_record(run: RunDir) -> tuple[str, Envelope[CropResult]]:
    (path,) = sorted((run.path / "crops").glob("crop-*.json"))
    return path.relative_to(run.path).as_posix(), read_envelope(path, CropResult)


def png_chunks(data: bytes) -> list[bytes]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    chunks, pos = [], 8
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        chunks.append(data[pos + 4 : pos + 8])
        pos += 12 + length
    return chunks


def pixels(path: Path) -> np.ndarray[Any, Any]:
    return np.asarray(open_image(path).convert("RGB"))


def snapshot(run: RunDir) -> dict[str, bytes | None]:
    """Every file (its bytes) and folder (None) of the run."""
    return {
        p.relative_to(run.path).as_posix(): p.read_bytes() if p.is_file() else None
        for p in sorted(run.path.rglob("*"))
    }


# --- AC1: the crop's pixels are the oriented source's box, with no metadata -------------------


def test_a_box_of_the_camera_picture_gives_its_pixels_without_metadata(
    run: RunDir, capsys: Any
) -> None:
    code, _out, err = crop_cli(run, capsys)
    assert code == 0, err
    source_sha = sha256_file(run.path / CAMERA)
    name = f"crops/{source_sha[:8]}-100-50-64-40.png"
    png = run.path / name
    assert np.array_equal(pixels(png), pixels(run.path / CAMERA)[50:90, 100:164])
    data = png.read_bytes()
    assert png_chunks(data) == [b"IHDR", b"IDAT", b"IEND"]  # no eXIf, iTXt (XMP), tEXt, iCCP
    with Image.open(png) as image:
        assert image.mode == "RGB"
        assert dict(image.getexif()) == {}
        assert image.info == {}
    path, doc = only_record(run)
    assert path == f"crops/crop-{hashlib.sha256(name.split('/')[1].encode()).hexdigest()[:8]}.json"
    assert doc.schema_ == SCHEMA
    result = doc.result
    assert (result.source.path, result.source.sha256) == (CAMERA, source_sha)
    assert (result.source.width, result.source.height) == (1024, 768)
    assert (result.box.x, result.box.y, result.box.w, result.box.h) == (100, 50, 64, 40)
    assert result.zoom is None
    assert (result.crop.path, result.crop.sha256) == (name, hashlib.sha256(data).hexdigest())
    assert (result.crop.width, result.crop.height) == (64, 40)
    assert [(ref.path, ref.sha256) for ref in doc.inputs] == [(CAMERA, source_sha)]
    assert latest_records(run)[path].schema_ == SCHEMA


# --- AC2: a zoom repeats each pixel N x N ------------------------------------------------------


def test_zoom_4_repeats_each_source_pixel_4_by_4(run: RunDir, capsys: Any) -> None:
    code, _, err = crop_cli(run, capsys, "--zoom", "4")
    assert code == 0, err
    _, doc = only_record(run)
    assert doc.result.zoom == 4
    assert doc.result.crop.path.endswith("-100-50-64-40-z4.png")
    assert (doc.result.crop.width, doc.result.crop.height) == (256, 160)
    box = pixels(run.path / CAMERA)[50:90, 100:164]
    zoomed = pixels(run.path / doc.result.crop.path)
    assert zoomed.shape == (160, 256, 3)
    assert np.array_equal(zoomed, np.repeat(np.repeat(box, 4, axis=0), 4, axis=1))


# --- AC3: an EXIF orientation 6 picture is cut in display coordinates -------------------------


def test_an_orientation_6_picture_is_cropped_as_a_person_sees_it(
    tmp_path: Path, capsys: Any
) -> None:
    upright = Image.fromarray(make_scene(7, (96, 64)), "RGB")
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6  # rotate 90 degrees clockwise to display
    turned = tmp_path / "src" / "turned.png"
    turned.parent.mkdir()
    upright.transpose(Image.Transpose.ROTATE_90).save(turned, exif=exif)
    with Image.open(turned) as stored:
        assert stored.size == (64, 96)
    run = init_run(tmp_path, capsys, turned)
    code, _, err = crop_cli(run, capsys, source="input/turned.png", box="80,10,16,40")
    assert code == 0, err  # x + w = 96 fits the displayed width only
    _, doc = only_record(run)
    assert (doc.result.source.width, doc.result.source.height) == (96, 64)
    expected = np.asarray(upright)[10:50, 80:96]
    assert np.array_equal(pixels(run.path / doc.result.crop.path), expected)


# --- AC4: refusals give the documented exit code and write nothing -----------------------------


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--box", "1000,50,64,40"], "1024x768"),
        (["--box", "100,750,64,40"], "1024x768"),
        (["--box", "100,50,7,40"], "at least 8"),
        (["--box", "100,50,64,7"], "at least 8"),
        (["--box", "100,50,64"], "X,Y,W,H"),
        (["--box", "100,50,64,4.5"], "X,Y,W,H"),
        (["--box", "-1,50,64,40"], "X,Y,W,H"),
        (["--box", "+1,50,64,40"], "X,Y,W,H"),
        (["--box", "1_0,50,64,40"], "X,Y,W,H"),
        (["--zoom", "1"], "2-8"),
        (["--zoom", "9"], "2-8"),
        (["--zoom", "x"], "2-8"),
        (["--zoom", "+3"], "2-8"),
        (["--box", "0,0,600,40", "--zoom", "8"], "4096"),
    ],
)
def test_a_bad_box_or_zoom_is_exit_2_and_writes_nothing(
    run: RunDir, capsys: Any, argv: list[str], message: str
) -> None:
    before = snapshot(run)
    box = argv[argv.index("--box") + 1] if "--box" in argv else BOX
    rest = [a for i, a in enumerate(argv) if a != "--box" and (i == 0 or argv[i - 1] != "--box")]
    code, _out, err = crop_cli(run, capsys, *rest, box=box)
    assert code == 2
    assert message in err
    assert snapshot(run) == before


def test_the_largest_zoom_within_4096_px_is_accepted(run: RunDir, capsys: Any) -> None:
    code, _, err = crop_cli(run, capsys, "--zoom", "8", box="0,0,512,8")
    assert code == 0, err
    assert only_record(run)[1].result.crop.width == 4096


def put(run: RunDir, rel: str, data: bytes | None = None) -> str:
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    if data is None:
        Image.fromarray(make_scene(3, (48, 32)), "RGB").save(path, "PNG")
    else:
        path.write_bytes(data)
    return rel


@pytest.mark.parametrize(
    ("source", "code", "message"),
    [
        ("pages/images/broken.jpg", 2, "cannot decode"),
        ("pages/images/missing.png", 2, "no such file"),
        ("search/browser/bing-0000000a.png", 2, "search/browser"),
        ("forensics/maps/x/y-ela.png", 2, "picture of the run"),
        (".irr/outputs.jsonl", 2, "picture of the run"),
        ("board.json", 2, "picture of the run"),
        ("../outside.png", 4, "outside the run"),
        ("pages/images", 2, "picture of the run"),
        ("pages/images/sub", 2, "no such file"),
    ],
)
def test_a_source_that_is_not_a_picture_of_the_run_writes_nothing(
    run: RunDir, capsys: Any, source: str, code: int, message: str
) -> None:
    put(run, "pages/images/broken.jpg", b"\xff\xd8\xff\xe0 not a jpeg")
    put(run, "search/browser/bing-0000000a.png")
    put(run, "forensics/maps/x/y-ela.png")
    put(run, "../outside.png")
    (run.path / "pages" / "images" / "sub").mkdir()
    before = snapshot(run)
    got, _, err = crop_cli(run, capsys, source=source, box="0,0,8,8")
    assert got == code, err
    assert message in err
    assert snapshot(run) == before


def test_an_absolute_path_outside_the_run_is_exit_4(
    run: RunDir, capsys: Any, media: MediaFixtures
) -> None:
    before = snapshot(run)
    code, _, err = crop_cli(run, capsys, source=str(media.camera))
    assert code == 4
    assert "outside the run" in err
    assert snapshot(run) == before


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_a_link_to_a_picture_of_the_run_is_exit_2(run: RunDir, capsys: Any) -> None:
    put(run, "pages/images/real.png")
    (run.path / "pages" / "images" / "link.png").symlink_to("real.png")
    (run.path / "crops").mkdir()
    (run.path / "crops" / "linked").symlink_to(run.path / "pages" / "images")
    (run.path / "pages" / "images" / "sub").mkdir()
    (run.path / "crops" / "deep").symlink_to(run.path / "pages" / "images" / "sub")
    before = snapshot(run)
    sources = ("pages/images/link.png", "crops/linked/real.png", "crops/deep/../real.png")
    for source in sources:
        code, _, err = crop_cli(run, capsys, source=source, box="0,0,8,8")
        assert code == 2, err
        assert "link" in err
    assert snapshot(run) == before


@pytest.mark.parametrize(
    "out", ["crops/a.png", "CROPS/b.PNG", "board.json", "input/x.json", "intake/intake.json"]
)
def test_a_refused_out_writes_neither_the_record_nor_the_png(
    run: RunDir, capsys: Any, out: str
) -> None:
    import intake

    assert run_cli(intake, ["--run", str(run.path)], capsys)[0] == 0
    before = snapshot(run)
    code, _, err = crop_cli(run, capsys, "--out", out)
    assert code == 4, err
    assert snapshot(run) == before


def test_out_may_not_name_the_source(run: RunDir, capsys: Any) -> None:
    rel = put(run, "pages/images/a.json")  # a picture under any name is still the source
    before = snapshot(run)
    code, _, err = crop_cli(run, capsys, "--out", rel, source=rel, box="0,0,8,8")
    assert code == 4
    assert "source" in err
    assert snapshot(run) == before


def test_a_missing_run_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    code, _, err = run_cli(
        crop, ["--run", str(tmp_path / "nope"), "--from", CAMERA, "--box", BOX], capsys
    )
    assert code == 2
    assert "run directory" in err


# --- AC5: determinism ----------------------------------------------------------------------------


def test_the_same_call_twice_gives_the_same_result_and_png(run: RunDir, capsys: Any) -> None:
    assert crop_cli(run, capsys, "--zoom", "3")[0] == 0
    path, first = only_record(run)
    raw_first = json.loads((run.path / path).read_text("utf-8"))
    png_first = (run.path / first.result.crop.path).read_bytes()
    assert crop_cli(run, capsys, "--zoom", "3")[0] == 0
    _, second = only_record(run)
    raw_second = json.loads((run.path / path).read_text("utf-8"))
    assert second.result == first.result
    assert (run.path / second.result.crop.path).read_bytes() == png_first
    raw_first.pop("created_at")
    raw_second.pop("created_at")
    assert raw_first == raw_second


# --- Sources other than the subject: a keyframe, a fetched picture, an earlier crop ------------


@pytest.mark.parametrize(
    "source",
    ["intake/keyframes/0000000a/kf-0001.png", "pages/images/abc-def.png", "crops/street.png"],
)
def test_keyframes_fetched_pictures_and_earlier_crops_can_be_cut(
    run: RunDir, capsys: Any, source: str
) -> None:
    put(run, source)
    code, _, err = crop_cli(run, capsys, source=source, box="8,4,16,12")
    assert code == 0, err
    _, doc = only_record(run)
    sha = sha256_file(run.path / source)
    assert doc.result.source.sha256 == sha
    assert doc.result.crop.path == f"crops/{sha[:8]}-8-4-16-12.png"
    expected = pixels(run.path / source)[4:16, 8:24]
    assert np.array_equal(pixels(run.path / doc.result.crop.path), expected)


def test_a_crop_of_a_crop_names_its_own_source(run: RunDir, capsys: Any) -> None:
    assert crop_cli(run, capsys)[0] == 0
    _, first = only_record(run)
    code, _, err = crop_cli(run, capsys, "--zoom", "2", source=first.result.crop.path,
                            box="8,8,16,16")  # fmt: skip
    assert code == 0, err
    records = [read_envelope(p, CropResult) for p in sorted((run.path / "crops").glob("*.json"))]
    (second,) = [r for r in records if r.result.source.path == first.result.crop.path]
    expected = pixels(run.path / CAMERA)[58:74, 108:124]
    zoomed = np.repeat(np.repeat(expected, 2, axis=0), 2, axis=1)
    assert np.array_equal(pixels(run.path / second.result.crop.path), zoomed)


def test_transparent_pixels_are_composited_on_white(run: RunDir, capsys: Any) -> None:
    path = run.path / "pages" / "images" / "clear.png"
    path.parent.mkdir(parents=True)
    Image.new("RGBA", (16, 16), (10, 20, 30, 0)).save(path)
    code, _, err = crop_cli(run, capsys, source="pages/images/clear.png", box="0,0,8,8")
    assert code == 0, err
    _, doc = only_record(run)
    assert (pixels(run.path / doc.result.crop.path) == 255).all()


# --- AC6: context.py sun --crop accepts the crop --------------------------------------------------


def test_context_sun_accepts_a_crop_made_by_crop_py(tmp_path: Path, capsys: Any) -> None:
    sun_run = make_run(tmp_path, capsys, KYIV_MORNING, KYIV_PLACE)
    make_crop(sun_run)
    code, _, err = crop_cli(sun_run, capsys, source=CROP, box="0,0,16,8")
    assert code == 0, err
    _, doc = only_record(sun_run)
    argv = ["sun", "--run", str(sun_run.path), "--time", "C1", "--place", "C2",
            "--crop", doc.result.crop.path, "--shows", "direct-sunlight"]  # fmt: skip
    code, _out, err = run_cli(context, argv, capsys)
    assert code == 0, err
    (record,) = sorted((sun_run.path / "context").glob("sun-*.json"))
    assert json.loads(record.read_text("utf-8"))["result"]["crop"] == {
        "path": doc.result.crop.path,
        "sha256": doc.result.crop.sha256,
    }


# --- AC7: script contract -------------------------------------------------------------------------


def test_help_says_what_a_crop_means(capsys: Any) -> None:
    with pytest.raises(SystemExit) as exc:
        crop.main(["--help"])
    assert exc.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    assert "not what is there" in text
    assert "Exit codes" in text


def test_the_summary_is_short_ends_with_the_record_and_carries_the_note(
    run: RunDir, capsys: Any
) -> None:
    code, out, _ = crop_cli(run, capsys, "--zoom", "2")
    assert code == 0
    lines = out.splitlines()
    assert len(lines) <= 25
    path, doc = only_record(run)
    assert lines[-1] == f"-> {(run.path / path).as_posix()}"
    assert NOTE in out
    assert CAMERA in out
    assert doc.result.crop.path in out
    assert re.search(r"\b128x80\b", out)


def test_the_result_model_refuses_inconsistent_records() -> None:
    good = {
        "source": {"path": CAMERA, "sha256": "a" * 64, "width": 100, "height": 50},
        "box": {"x": 10, "y": 10, "w": 20, "h": 10},
        "zoom": 2,
        "crop": {"path": "crops/x.png", "sha256": "b" * 64, "width": 40, "height": 20},
    }
    CropResult.model_validate(good)
    for change, message in (
        ({"box": {"x": 90, "y": 10, "w": 20, "h": 10}}, "inside the source"),
        ({"zoom": None}, "times the zoom"),
        ({"zoom": 9}, "less than or equal to 8"),
        ({"crop": {"path": "crops/x.png", "sha256": "b" * 64, "width": 20, "height": 10}},
         "times the zoom"),
    ):  # fmt: skip
        with pytest.raises(ValidationError, match=message):
            CropResult.model_validate({**good, **change})


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
def test_a_link_inside_the_run_that_leads_outside_is_exit_4(
    run: RunDir, capsys: Any, media: MediaFixtures
) -> None:
    (run.path / "pages" / "images").mkdir(parents=True)
    (run.path / "pages" / "images" / "out.jpg").symlink_to(media.camera)
    before = snapshot(run)
    code, _, err = crop_cli(run, capsys, source="pages/images/out.jpg")
    assert code == 4
    assert "outside the run" in err
    assert snapshot(run) == before


@pytest.mark.skipif(os.name == "nt", reason="symlinks need privileges on Windows")
@pytest.mark.parametrize("target", ["input", ".irr", "pages"])
def test_a_linked_crops_folder_is_refused_and_nothing_is_written(
    run: RunDir, capsys: Any, target: str
) -> None:
    put(run, "pages/images/x.png")
    (run.path / target).mkdir(exist_ok=True)
    (run.path / "crops").symlink_to(run.path / target)
    before = snapshot(run)
    code, _, err = crop_cli(run, capsys, "--out", "other/rec.json", source="pages/images/x.png",
                            box="0,0,8,8")  # fmt: skip
    assert code == 4, err
    assert snapshot(run) == before


def test_a_picture_over_the_pixel_limit_is_exit_4_and_writes_nothing(
    run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from irr_common import media

    monkeypatch.setattr(media, "MAX_IMAGE_PIXELS", 1000)
    before = snapshot(run)
    code, _, err = crop_cli(run, capsys)
    assert code == 4
    assert "too large" in err
    assert snapshot(run) == before


def test_out_may_not_name_the_source_in_another_case(run: RunDir, capsys: Any) -> None:
    rel = put(run, "pages/images/b.json")
    before = snapshot(run)
    code, _, err = crop_cli(run, capsys, "--out", "Pages/Images/B.json", source=rel,
                            box="0,0,8,8")  # fmt: skip
    assert code == 4, err
    assert snapshot(run) == before
