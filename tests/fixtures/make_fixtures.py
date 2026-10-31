"""Deterministic synthetic media fixtures for the test suite (task M0-05).

Generates a camera-like JPEG with EXIF and a family of derived and unrelated files with known
relationships, so later tests can check matching, metadata and forensics logic without
committing binary media.

Usage as a CLI::

    uv run python tests/fixtures/make_fixtures.py OUT_DIR [--seed N]

Determinism means: the same seed in the same environment gives identical decoded pixels. It
does not mean identical bytes across Pillow, libjpeg or ffmpeg versions, so tests should assert
properties (sizes, differences, metadata), not file hashes.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray
from PIL import ExifTags, Image, ImageDraw, ImageFilter, PngImagePlugin, TiffImagePlugin

CAMERA_SIZE = (1024, 768)
CAMERA_QUALITY = 92
RECOMPRESSED_QUALITY = 60
CROP_FRACTION = 0.6
PATCH_SIZE = 128
# Match fixtures (M3-03, ADR-0016 section 1), each far from the class thresholds.
ROTATED_CROP_SIDE = 0.71  # half the area: crop of the camera picture rotated by 1 degree
ROTATION_DEG = 1.0
BRIGHTNESS_SHIFT = 5  # grey levels added everywhere: still `recompressed`
FLAT_SIZE = (640, 480)
FLAT_GREY = (128, 128, 128)
BLUR_RADIUS = 6  # with a 10 % vertical stretch: hashes stay close, features do not align
STRETCH = 0.9
VIDEO_SIZE = (320, 240)
VIDEO_FPS = 25
VIDEO_SCENES = 3

# String forms of the values written into camera.jpg (GPS in decimal degrees).
EXIF_VALUES: dict[str, str] = {
    "DateTimeOriginal": "2024:05:17 14:32:10",
    "Make": "IRR-Test",
    "Model": "Synthetic Cam",
    "GPSLatitude": "46.2",
    "GPSLatitudeRef": "N",
    "GPSLongitude": "6.15",
    "GPSLongitudeRef": "E",
}

AI_XMP = """<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/">
   <Iptc4xmpExt:DigitalSourceType>http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia</Iptc4xmpExt:DigitalSourceType>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""

# Shaped like the "parameters" chunk written by common diffusion front-ends.
AI_PARAMETERS = (
    "a photo of a mountain lake at sunset, highly detailed\n"
    "Negative prompt: blurry, low quality\n"
    "Steps: 30, Sampler: DPM++ 2M Karras, CFG scale: 7, Seed: 1234, Size: 768x512, "
    "Model: synthetic-test-model"
)

Image8 = NDArray[np.uint8]


@dataclass(frozen=True)
class EditInfo:
    """Where the local edit in `edited` sits."""

    box: tuple[int, int, int, int]  # x0, y0, x1, y1 of the pasted patch in camera.jpg coordinates
    source: tuple[int, int, int, int]  # region of camera.jpg the patch was copied from


@dataclass(frozen=True)
class MediaFixtures:
    """Paths of the generated fixtures and the facts tests may rely on."""

    camera: Path  # 1024x768 JPEG q92, EXIF: DateTimeOriginal, Make, Model, GPS
    resized: Path  # camera at 50% (512x384), no EXIF
    crop: Path  # central 60% of camera (614x461 at crop_box), no EXIF
    crop_box: tuple[int, int, int, int]
    recompressed: Path  # camera re-encoded at quality 60, no EXIF
    edited: Path  # camera with a 128x128 patch copied from another region, EXIF kept
    edit_info: EditInfo
    different: Path  # unrelated scene (different seed), no EXIF
    ai_tagged: Path  # PNG with XMP DigitalSourceType trainedAlgorithmicMedia + "parameters"
    no_meta: Path  # camera pixels re-saved as JPEG without EXIF/XMP
    video: Path | None  # 3 scenes x 1 s, 320x240 MP4; None when ffmpeg is missing
    exif: dict[str, str]  # the EXIF values written into camera.jpg
    crop_rotated: Path  # camera rotated 1 degree, central 71 % of each side (half the area)
    brighter: Path  # camera + 5 grey levels, same size
    flat: Path  # 640x480 flat grey PNG
    flat_recompressed: Path  # the same grey as a quality-60 JPEG
    stretched_blur: Path  # camera blurred (radius 6) and stretched to 90 % height
    mirrored: Path  # camera flipped left to right


def make_scene(seed: int, size: tuple[int, int]) -> Image8:
    """Render a seeded procedural scene: gradient, texture and corner-rich shapes.

    The result has enough edges and corners for feature matching. It is not meant to look
    like a photograph and says nothing about natural-image statistics.
    """
    width, height = size
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    base = rng.uniform(40, 215, size=3).astype(np.float32)
    slope = rng.uniform(-90, 90, size=(2, 3)).astype(np.float32)
    canvas = (
        base[None, None, :]
        + (xx / width)[..., None] * slope[0][None, None, :]
        + (yy / height)[..., None] * slope[1][None, None, :]
    )
    # Low-amplitude texture so flat areas are not perfectly smooth.
    canvas += rng.normal(0, 4, size=(height, width, 3)).astype(np.float32)
    img = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), "RGB")

    draw = ImageDraw.Draw(img)
    scale = min(width, height)
    for _ in range(40):
        kind = int(rng.integers(0, 4))
        colour = tuple(int(c) for c in rng.integers(0, 256, size=3))
        x0 = int(rng.integers(0, width))
        y0 = int(rng.integers(0, height))
        w = int(rng.integers(scale // 20, scale // 4))
        h = int(rng.integers(scale // 20, scale // 4))
        if kind == 0:
            draw.rectangle((x0, y0, x0 + w, y0 + h), fill=colour)
        elif kind == 1:
            draw.ellipse((x0, y0, x0 + w, y0 + h), fill=colour)
        elif kind == 2:
            points = [
                (int(rng.integers(x0 - w, x0 + w)), int(rng.integers(y0 - h, y0 + h)))
                for _ in range(3)
            ]
            draw.polygon(points, fill=colour)
        else:
            cell = max(4, w // 6)
            other = tuple(255 - c for c in colour)
            for i in range(6):
                for j in range(6):
                    fill = colour if (i + j) % 2 == 0 else other
                    cx, cy = x0 + i * cell, y0 + j * cell
                    draw.rectangle((cx, cy, cx + cell - 1, cy + cell - 1), fill=fill)
    return np.asarray(img, dtype=np.uint8)


def crop_box(size: tuple[int, int], fraction: float = CROP_FRACTION) -> tuple[int, int, int, int]:
    """Central box covering `fraction` of each dimension, rounded to whole pixels."""
    width, height = size
    cw, ch = round(width * fraction), round(height * fraction)
    x0, y0 = (width - cw) // 2, (height - ch) // 2
    return (x0, y0, x0 + cw, y0 + ch)


def _rational(value: float) -> TiffImagePlugin.IFDRational:
    return TiffImagePlugin.IFDRational(round(value * 10000), 10000)


def _dms(decimal: float) -> tuple[TiffImagePlugin.IFDRational, ...]:
    degrees = int(decimal)
    minutes_full = (decimal - degrees) * 60
    minutes = int(round(minutes_full, 6))
    seconds = round((minutes_full - minutes) * 60, 4)
    return (_rational(degrees), _rational(minutes), _rational(seconds))


def camera_exif() -> Image.Exif:
    """EXIF block with the fixed values in `EXIF_VALUES`."""
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = EXIF_VALUES["Make"]
    exif[ExifTags.Base.Model] = EXIF_VALUES["Model"]
    exif[ExifTags.Base.DateTime] = EXIF_VALUES["DateTimeOriginal"]
    exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
    exif_ifd[ExifTags.Base.DateTimeOriginal] = EXIF_VALUES["DateTimeOriginal"]
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    gps[ExifTags.GPS.GPSVersionID] = b"\x02\x03\x00\x00"
    gps[ExifTags.GPS.GPSLatitudeRef] = EXIF_VALUES["GPSLatitudeRef"]
    gps[ExifTags.GPS.GPSLatitude] = _dms(float(EXIF_VALUES["GPSLatitude"]))
    gps[ExifTags.GPS.GPSLongitudeRef] = EXIF_VALUES["GPSLongitudeRef"]
    gps[ExifTags.GPS.GPSLongitude] = _dms(float(EXIF_VALUES["GPSLongitude"]))
    return exif


def _save_jpeg(pixels: Image8, path: Path, quality: int, exif: Image.Exif | None = None) -> None:
    img = Image.fromarray(pixels, "RGB")
    if exif is None:
        img.save(path, "JPEG", quality=quality)
    else:
        img.save(path, "JPEG", quality=quality, exif=exif)


def _decode(path: Path) -> Image8:
    with Image.open(path) as img:
        return np.asarray(img.convert("RGB"), dtype=np.uint8)


def _choose_edit(pixels: Image8) -> EditInfo:
    """Pick target and source patches (8-px aligned) whose contents differ the most.

    Alignment to the JPEG block grid keeps re-encoding changes inside the box.
    """
    height, width = pixels.shape[:2]
    target = (width // 2 - PATCH_SIZE // 2) // 8 * 8, (height // 2 - PATCH_SIZE // 2) // 8 * 8
    tx, ty = target
    target_patch = pixels[ty : ty + PATCH_SIZE, tx : tx + PATCH_SIZE].astype(np.int16)
    best: tuple[float, int, int] | None = None
    step = PATCH_SIZE
    for sy in range(0, height - PATCH_SIZE + 1, step):
        for sx in range(0, width - PATCH_SIZE + 1, step):
            if abs(sx - tx) < PATCH_SIZE and abs(sy - ty) < PATCH_SIZE:
                continue
            patch = pixels[sy : sy + PATCH_SIZE, sx : sx + PATCH_SIZE].astype(np.int16)
            score = float(np.abs(patch - target_patch).mean())
            if best is None or score > best[0]:
                best = (score, sx, sy)
    assert best is not None
    _, sx, sy = best
    return EditInfo(
        box=(tx, ty, tx + PATCH_SIZE, ty + PATCH_SIZE),
        source=(sx, sy, sx + PATCH_SIZE, sy + PATCH_SIZE),
    )


def _write_ai_png(pixels: Image8, path: Path) -> None:
    info = PngImagePlugin.PngInfo()
    info.add_text("parameters", AI_PARAMETERS)
    info.add_itxt("XML:com.adobe.xmp", AI_XMP)
    Image.fromarray(pixels, "RGB").save(path, "PNG", pnginfo=info)


def _write_video(seed: int, path: Path) -> Path | None:
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        return None
    frames = bytearray()
    for scene in range(VIDEO_SCENES):
        still = make_scene(seed + 7919 * (scene + 1), VIDEO_SIZE)
        for i in range(VIDEO_FPS):
            # Slight brightness drift so frames within a scene are similar but not identical.
            frames += np.clip(still.astype(np.int16) + i // 5, 0, 255).astype(np.uint8).tobytes()
    width, height = VIDEO_SIZE
    cmd = [
        ffmpeg,
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(VIDEO_FPS),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-threads",
        "1",
        "-pix_fmt",
        "yuv420p",
        "-g",
        str(VIDEO_FPS),
        "-bitexact",
        "-map_metadata",
        "-1",
        str(path),
    ]
    try:
        subprocess.run(  # noqa: S603
            cmd, input=bytes(frames), check=True, capture_output=True, timeout=60
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        # An ffmpeg without libx264 (or a hung one) must not break the image fixtures.
        return None
    return path


def make_all(out_dir: Path, seed: int = 1234) -> MediaFixtures:
    """Generate every fixture into `out_dir` (created if needed) and describe them.

    Derived copies (resized, crop, recompressed, no_meta) are made from the decoded camera.jpg,
    as a re-upload would be. Only camera.jpg and edited.jpg carry EXIF.
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    camera = out_dir / "camera.jpg"
    _save_jpeg(make_scene(seed, CAMERA_SIZE), camera, CAMERA_QUALITY, camera_exif())
    decoded = _decode(camera)
    width, height = CAMERA_SIZE

    resized = out_dir / "resized.jpg"
    half = Image.fromarray(decoded, "RGB").resize(
        (width // 2, height // 2), Image.Resampling.LANCZOS
    )
    half.save(resized, "JPEG", quality=CAMERA_QUALITY)

    box = crop_box(CAMERA_SIZE)
    crop = out_dir / "crop.jpg"
    x0, y0, x1, y1 = box
    _save_jpeg(np.ascontiguousarray(decoded[y0:y1, x0:x1]), crop, CAMERA_QUALITY)

    recompressed = out_dir / "recompressed.jpg"
    _save_jpeg(decoded, recompressed, RECOMPRESSED_QUALITY)

    edit_info = _choose_edit(decoded)
    edited_pixels = decoded.copy()
    sx0, sy0, sx1, sy1 = edit_info.source
    tx0, ty0, tx1, ty1 = edit_info.box
    edited_pixels[ty0:ty1, tx0:tx1] = decoded[sy0:sy1, sx0:sx1]
    edited = out_dir / "edited.jpg"
    _save_jpeg(edited_pixels, edited, CAMERA_QUALITY, camera_exif())

    different = out_dir / "different.jpg"
    _save_jpeg(make_scene(seed + 1_000_003, CAMERA_SIZE), different, CAMERA_QUALITY)

    ai_tagged = out_dir / "ai_tagged.png"
    _write_ai_png(make_scene(seed + 2_000_003, (768, 512)), ai_tagged)

    no_meta = out_dir / "no_meta.jpg"
    _save_jpeg(decoded, no_meta, CAMERA_QUALITY)

    video = _write_video(seed, out_dir / "video.mp4")

    camera_image = Image.fromarray(decoded, "RGB")
    rotated = camera_image.rotate(ROTATION_DEG, resample=Image.Resampling.BICUBIC)
    rx0, ry0, rx1, ry1 = crop_box(CAMERA_SIZE, ROTATED_CROP_SIDE)
    crop_rotated = out_dir / "crop_rotated.jpg"
    _save_jpeg(np.asarray(rotated.crop((rx0, ry0, rx1, ry1))), crop_rotated, CAMERA_QUALITY)

    brighter = out_dir / "brighter.jpg"
    shifted = np.clip(decoded.astype(np.int16) + BRIGHTNESS_SHIFT, 0, 255).astype(np.uint8)
    _save_jpeg(shifted, brighter, CAMERA_QUALITY)

    flat = out_dir / "flat.png"
    Image.new("RGB", FLAT_SIZE, FLAT_GREY).save(flat, "PNG")
    flat_recompressed = out_dir / "flat_q60.jpg"
    Image.new("RGB", FLAT_SIZE, FLAT_GREY).save(flat_recompressed, "JPEG", quality=60)

    stretched_blur = out_dir / "stretched_blur.jpg"
    blurred = camera_image.filter(ImageFilter.GaussianBlur(BLUR_RADIUS))
    blurred.resize((width, round(height * STRETCH)), Image.Resampling.LANCZOS).save(
        stretched_blur, "JPEG", quality=CAMERA_QUALITY
    )

    mirrored = out_dir / "mirrored.jpg"
    _save_jpeg(np.ascontiguousarray(decoded[:, ::-1]), mirrored, CAMERA_QUALITY)

    return MediaFixtures(
        camera=camera,
        resized=resized,
        crop=crop,
        crop_box=box,
        recompressed=recompressed,
        edited=edited,
        edit_info=edit_info,
        different=different,
        ai_tagged=ai_tagged,
        no_meta=no_meta,
        video=video,
        exif=dict(EXIF_VALUES),
        crop_rotated=crop_rotated,
        brighter=brighter,
        flat=flat,
        flat_recompressed=flat_recompressed,
        stretched_blur=stretched_blur,
        mirrored=mirrored,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: write the fixtures and print one line per file."""
    parser = argparse.ArgumentParser(description="Generate synthetic media fixtures.")
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--seed", type=int, default=1234)
    args = parser.parse_args(argv)
    fixtures = make_all(args.out_dir, seed=args.seed)
    for name in ("camera", "resized", "crop", "recompressed", "edited", "different"):
        print(f"{name}: {getattr(fixtures, name)}")
    print(f"ai_tagged: {fixtures.ai_tagged}")
    print(f"no_meta: {fixtures.no_meta}")
    print(f"video: {fixtures.video if fixtures.video else 'skipped (ffmpeg not found)'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
