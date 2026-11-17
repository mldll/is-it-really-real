"""Tests for the synthetic media fixtures (task M0-05)."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import ExifTags, Image

from tests.conftest import requires_tool
from tests.fixtures.make_fixtures import (
    CROP_FRACTION,
    EXIF_VALUES,
    MediaFixtures,
    crop_box,
    make_all,
)

IMAGE_FIELDS = (
    "camera",
    "resized",
    "crop",
    "recompressed",
    "edited",
    "different",
    "ai_tagged",
    "no_meta",
)

needs_ffmpeg = requires_tool("ffmpeg", "ffprobe")


def _pixels(path: Path) -> NDArray[np.int16]:
    with Image.open(path) as img:
        return np.asarray(img.convert("RGB"), dtype=np.int16)


def _mad(a: NDArray[np.int16], b: NDArray[np.int16]) -> float:
    return float(np.abs(a - b).mean())


# AC1: determinism


def test_same_seed_gives_identical_pixels(media: MediaFixtures, tmp_path: Path) -> None:
    again = make_all(tmp_path / "again")
    for name in IMAGE_FIELDS:
        first = _pixels(getattr(media, name))
        second = _pixels(getattr(again, name))
        assert np.array_equal(first, second), name


def test_different_seed_gives_different_camera(media: MediaFixtures, tmp_path: Path) -> None:
    other = make_all(tmp_path / "other", seed=99)
    assert _mad(_pixels(media.camera), _pixels(other.camera)) > 20


def test_different_is_unrelated_to_camera(media: MediaFixtures) -> None:
    assert _mad(_pixels(media.camera), _pixels(media.different)) > 20


# AC2: EXIF and metadata-free copy


def test_camera_exif_values(media: MediaFixtures) -> None:
    assert media.exif == EXIF_VALUES
    with Image.open(media.camera) as img:
        assert img.format == "JPEG"
        assert img.size == (1024, 768)
        exif = img.getexif()
        exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)

    assert exif[ExifTags.Base.Make] == "IRR-Test"
    assert exif[ExifTags.Base.Model] == "Synthetic Cam"
    assert exif_ifd[ExifTags.Base.DateTimeOriginal] == "2024:05:17 14:32:10"

    def degrees(dms: tuple[float, float, float]) -> float:
        return float(dms[0]) + float(dms[1]) / 60 + float(dms[2]) / 3600

    assert gps[ExifTags.GPS.GPSLatitudeRef] == "N"
    assert gps[ExifTags.GPS.GPSLongitudeRef] == "E"
    assert degrees(gps[ExifTags.GPS.GPSLatitude]) == pytest.approx(46.2, abs=1e-6)
    assert degrees(gps[ExifTags.GPS.GPSLongitude]) == pytest.approx(6.15, abs=1e-6)


def test_no_meta_has_no_exif_or_xmp(media: MediaFixtures) -> None:
    with Image.open(media.no_meta) as img:
        assert img.format == "JPEG"
        assert len(img.getexif()) == 0
        assert "exif" not in img.info
        assert "xmp" not in img.info
    raw = media.no_meta.read_bytes()
    assert b"Exif\x00\x00" not in raw
    assert b"http://ns.adobe.com/xap/1.0/" not in raw
    assert b"x:xmpmeta" not in raw


# AC3: local edit


def test_edited_differs_only_inside_box(media: MediaFixtures) -> None:
    camera = _pixels(media.camera)
    edited = _pixels(media.edited)
    assert camera.shape == edited.shape
    x0, y0, x1, y1 = media.edit_info.box
    assert (x1 - x0, y1 - y0) == (128, 128)

    inside = np.zeros(camera.shape[:2], dtype=bool)
    inside[y0:y1, x0:x1] = True
    diff = np.abs(camera - edited).mean(axis=2)
    assert float(diff[inside].mean()) > 20
    assert float(diff[~inside].mean()) < 3


# AC4: geometry of resized and cropped copies


def test_resized_is_half_size(media: MediaFixtures) -> None:
    with Image.open(media.resized) as img:
        assert img.size == (512, 384)
    with Image.open(media.camera) as cam:
        expected = np.asarray(
            cam.convert("RGB").resize((512, 384), Image.Resampling.LANCZOS), dtype=np.int16
        )
    assert _mad(_pixels(media.resized), expected) < 5


def test_crop_matches_central_region(media: MediaFixtures) -> None:
    assert CROP_FRACTION == 0.6
    box = crop_box((1024, 768))
    assert box == (205, 153, 819, 614)
    assert media.crop_box == box
    with Image.open(media.crop) as img:
        assert img.size == (614, 461)
    x0, y0, x1, y1 = box
    region = _pixels(media.camera)[y0:y1, x0:x1]
    assert _mad(_pixels(media.crop), region) < 3


def test_recompressed_is_lower_quality_copy(media: MediaFixtures) -> None:
    camera = _pixels(media.camera)
    recompressed = _pixels(media.recompressed)
    assert recompressed.shape == camera.shape
    assert 0 < _mad(camera, recompressed) < 6
    assert media.recompressed.stat().st_size < media.camera.stat().st_size


# AC5: AI-generation metadata


def test_ai_tagged_png_metadata(media: MediaFixtures) -> None:
    with Image.open(media.ai_tagged) as img:
        assert img.format == "PNG"
        info = dict(img.info)
    xmp = info.get("XML:com.adobe.xmp")
    assert isinstance(xmp, str)
    assert "Iptc4xmpExt:DigitalSourceType" in xmp
    assert (
        "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia</Iptc4xmpExt:"
        "DigitalSourceType>" in xmp
    )
    params = info.get("parameters")
    assert isinstance(params, str)
    assert "Steps:" in params
    assert "Seed:" in params
    # Generators write a plain tEXt chunk, not iTXt.
    assert b"tEXtparameters\x00" in media.ai_tagged.read_bytes()


# AC6: video


def _ffprobe_duration(path: Path) -> float:
    out = subprocess.run(  # noqa: S603
        [  # noqa: S607
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=width,height,codec_type",
            "-of",
            "json",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=60,
        text=True,
    ).stdout
    data = json.loads(out)
    video = [s for s in data["streams"] if s["codec_type"] == "video"]
    assert (video[0]["width"], video[0]["height"]) == (320, 240)
    return float(data["format"]["duration"])


def _frame_at(path: Path, seconds: float) -> NDArray[np.int16]:
    raw = subprocess.run(  # noqa: S603
        [  # noqa: S607
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            f"{seconds:.2f}",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        check=True,
        capture_output=True,
        timeout=60,
    ).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(240, 320, 3).astype(np.int16)


@needs_ffmpeg
def test_video_has_three_distinct_scenes(media: MediaFixtures) -> None:
    assert media.video is not None
    assert _ffprobe_duration(media.video) == pytest.approx(3.0, abs=0.2)
    frames = [_frame_at(media.video, t) for t in (0.5, 1.5, 2.5)]
    assert _mad(frames[0], frames[1]) > 20
    assert _mad(frames[1], frames[2]) > 20
    assert _mad(frames[0], frames[2]) > 20
    # Within one scene the content is stable.
    assert _mad(_frame_at(media.video, 0.2), frames[0]) < 10


def test_video_is_none_without_ffmpeg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tests.fixtures.make_fixtures.shutil.which", lambda _name: None)
    fixtures = make_all(tmp_path / "noff")
    assert fixtures.video is None
    assert fixtures.camera.is_file()


# AC7: speed


def test_generation_is_fast(tmp_path: Path) -> None:
    """CPU time of this process (about 0.2 s), not wall time, which machine load stretches;
    ffmpeg's encoding runs in a child process and is bounded by its own 60 s timeout."""
    start = time.process_time()
    make_all(tmp_path / "timed")
    elapsed = time.process_time() - start
    assert elapsed < 5.0, f"{elapsed:.2f} s of CPU time"


# CLI


def test_cli_writes_all_files(tmp_path: Path) -> None:
    from tests.fixtures.make_fixtures import main

    out = tmp_path / "cli"
    assert main([str(out)]) == 0
    names = {p.name for p in out.iterdir()}
    assert {
        "camera.jpg",
        "resized.jpg",
        "crop.jpg",
        "recompressed.jpg",
        "edited.jpg",
        "different.jpg",
        "ai_tagged.png",
        "no_meta.jpg",
    } <= names
