"""Tests for irr_common.media and intake_model.ImageInfo (M2-01 criteria 4-9)."""

import io
import shutil
import struct
import zlib
from pathlib import Path

import numpy as np
import pytest
from irr_common import media
from irr_common.cli import BadInputError, ExitCode, RefusedError
from irr_common.intake_model import MAX_FRAMES_COUNTED, ImageInfo
from irr_common.media import (
    DECODE_FORMATS,
    MAX_IMAGE_PIXELS,
    PIXEL_MODES,
    image_info,
    make_thumbnail,
    open_image,
    open_image_stored,
    open_jpeg_luma,
    sniff_media_type,
)
from irr_common.perceptual import dhash, phash
from PIL import ExifTags, Image, ImageFile, TiffImagePlugin, features
from pydantic import ValidationError

from tests.fixtures.make_fixtures import MediaFixtures, make_scene

# --- helpers ---------------------------------------------------------------------------------


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png_header_only(width: int, height: int) -> bytes:
    """A PNG whose IHDR claims `width`x`height` (RGB) and whose pixel data is one empty block.

    Decoding it fails (exit 2), so a refusal (exit 4) proves the size was checked first.
    """
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"IDAT", zlib.compress(b""))
        + png_chunk(b"IEND", b"")
    )


def orientation_exif(value: int) -> Image.Exif:
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = value
    return exif


def scene(seed: int, size: tuple[int, int] = (64, 48)) -> Image.Image:
    return Image.fromarray(make_scene(seed, size), "RGB")


def ftyp(major: bytes, *compatible: bytes) -> bytes:
    body = b"ftyp" + major + b"\x00\x00\x00\x00" + b"".join(compatible)
    return struct.pack(">I", len(body) + 4) + body


# --- sniff_media_type (criterion 8) ----------------------------------------------------------

EBML_WEBM = bytes.fromhex("1a45dfa3") + b"\x9f\x42\x86\x81\x01\x42\x82\x84webm"


@pytest.mark.parametrize(
    ("head", "expected"),
    [
        (b"\xff\xd8\xff\xe0\x00\x10JFIF\x00", "image/jpeg"),
        (b"\xff\xd8\xff\xe1\x00\x10Exif\x00", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR", "image/png"),
        (b"GIF87a\x01\x00\x01\x00", "image/gif"),
        (b"GIF89a\x01\x00\x01\x00", "image/gif"),
        (b"RIFF\x24\x00\x00\x00WEBPVP8 ", "image/webp"),
        (b"II*\x00\x08\x00\x00\x00", "image/tiff"),
        (b"MM\x00*\x00\x00\x00\x08", "image/tiff"),
        (ftyp(b"heic", b"mif1", b"heic"), "image/heif"),
        (ftyp(b"heix", b"mif1", b"heix"), "image/heif"),
        (ftyp(b"mif1", b"mif1", b"heic"), "image/heif"),
        (ftyp(b"avif", b"mif1", b"avif"), "image/avif"),
        (ftyp(b"mif1", b"mif1", b"avif", b"miaf"), "image/avif"),
        (ftyp(b"isom", b"isom", b"iso2", b"avc1", b"mp41"), "video/mp4"),
        (ftyp(b"mp42", b"mp42", b"isom"), "video/mp4"),
        (ftyp(b"qt  ", b"qt  "), "video/quicktime"),
        (struct.pack(">I", 8) + b"moov" + b"\x00" * 8, "video/quicktime"),
        (struct.pack(">I", 8) + b"mdat" + b"\x00" * 8, "video/quicktime"),
        (struct.pack(">I", 8) + b"wide" + struct.pack(">I", 8) + b"mdat", "video/quicktime"),
        (EBML_WEBM, "video/webm"),
        # 64-bit box size: size field 1, then 8 bytes of size before the major brand.
        (
            struct.pack(">I", 1) + b"ftyp" + (32).to_bytes(8, "big") + b"avif\0\0\0\0mif1avif",
            "image/avif",
        ),
        (struct.pack(">I", 1) + b"ftyp" + (24).to_bytes(8, "big") + b"heic\0\0\0\0", "image/heif"),
    ],
)
def test_sniff_recognises_each_type(head: bytes, expected: str) -> None:
    assert sniff_media_type(head) == expected


@pytest.mark.parametrize(
    "head",
    [
        b"",
        b"hello world, this is plain text\n",
        b"#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:10.0,\nsegment0.ts\n",
        b"ffconcat version 1.0\nfile 'a.mp4'\nfile 'b.mp4'\n",
        b"RIFF\x24\x00\x00\x00WAVEfmt ",
        b"\x00\x00\x00\x18ftyp",  # box header without a brand
        b"\xff\xd8",  # too short for a JPEG marker
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"%PDF-1.7\n",
        b"%!PS-Adobe-3.0 EPSF-3.0\n",
        b"BM\x36\x00\x00\x00",  # BMP: decodable by Pillow, not an accepted type
        b"x" * 64 + b"\x89PNG\r\n\x1a\n",  # signature beyond the first 64 bytes
    ],
)
def test_sniff_returns_none_for_other_content(head: bytes) -> None:
    assert sniff_media_type(head) is None


def test_sniff_reads_bytes_not_names(media: MediaFixtures, tmp_path: Path) -> None:
    disguised = tmp_path / "picture.jpg"
    shutil.copyfile(media.ai_tagged, disguised)
    assert sniff_media_type(disguised.read_bytes()[:64]) == "image/png"
    assert sniff_media_type(media.camera.read_bytes()[:64]) == "image/jpeg"
    # Only the first 64 bytes count: a longer head gives the same answer.
    assert sniff_media_type(media.camera.read_bytes()) == "image/jpeg"
    # A PNG named .jpg opens as the PNG it is.
    assert image_info(disguised).format == "PNG"


def test_sniff_recognises_generated_video(media: MediaFixtures) -> None:
    if media.video is None:
        pytest.skip("ffmpeg not available: no video fixture")
    assert sniff_media_type(media.video.read_bytes()[:64]) == "video/mp4"


# --- image_info: orientation, frames, determinism (criteria 4, 6, 9) -----------------------


def test_image_info_of_camera_fixture(media: MediaFixtures) -> None:
    info = image_info(media.camera)
    assert (info.width, info.height) == (1024, 768)
    assert info.format == "JPEG"
    assert info.mode == "RGB"
    assert info.orientation == 1
    assert info.n_frames == 1
    image = open_image(media.camera)
    assert (info.phash, info.dhash) == (phash(image), dhash(image))


def test_orientation_6_swaps_size_and_keeps_hashes(tmp_path: Path) -> None:
    upright = scene(5)
    upright_path = tmp_path / "upright.png"
    upright.save(upright_path)
    # Orientation 6 means "rotate 90 degrees clockwise to display": store the pixels rotated
    # the other way, so the displayed image equals `upright`.
    stored = upright.transpose(Image.Transpose.ROTATE_90)
    rotated_path = tmp_path / "rotated.png"
    stored.save(rotated_path, exif=orientation_exif(6))
    assert Image.open(rotated_path).size == (48, 64)

    info = image_info(rotated_path)
    assert (info.width, info.height) == (64, 48)
    assert info.orientation == 6
    assert np.array_equal(np.asarray(open_image(rotated_path)), np.asarray(upright))
    plain = image_info(upright_path)
    assert (info.phash, info.dhash) == (plain.phash, plain.dhash)


def test_orientation_6_in_a_jpeg(tmp_path: Path) -> None:
    path = tmp_path / "rotated.jpg"
    scene(6, (320, 240)).save(path, "JPEG", quality=90, exif=orientation_exif(6))
    info = image_info(path)
    assert (info.width, info.height, info.orientation) == (240, 320, 6)


def test_open_image_stored_does_not_apply_the_orientation(tmp_path: Path) -> None:
    """M4-01: forensics reads the stored pixel grid; `open_image` shows the oriented picture."""
    path = tmp_path / "rotated.jpg"
    scene(6, (320, 240)).save(path, "JPEG", quality=90, exif=orientation_exif(6))
    stored = open_image_stored(path)
    assert stored.size == (320, 240)
    oriented = open_image(path)
    assert oriented.size == (240, 320)
    assert np.array_equal(
        np.asarray(stored.transpose(Image.Transpose.ROTATE_270)), np.asarray(oriented)
    )
    with pytest.raises(BadInputError):
        open_image_stored(tmp_path / "missing.jpg")


@pytest.mark.parametrize("value", [0, 9, 300])
def test_invalid_orientation_is_not_applied(tmp_path: Path, value: int) -> None:
    path = tmp_path / "odd.jpg"
    scene(7).save(path, "JPEG", exif=orientation_exif(value))
    info = image_info(path)
    assert (info.width, info.height, info.orientation) == (64, 48, 1)


def test_animated_gif_reports_frames_and_hashes_frame_0(tmp_path: Path) -> None:
    frames = [scene(seed) for seed in (11, 12, 13)]
    path = tmp_path / "anim.gif"
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)
    info = image_info(path)
    assert info.n_frames == 3
    assert info.format == "GIF"
    with Image.open(path) as gif:
        gif.load()
        first = gif.copy()
        gif.seek(1)
        gif.load()
        second = gif.copy()
    assert (info.phash, info.dhash) == (phash(first), dhash(first))
    assert info.phash != phash(second)


def test_image_info_is_deterministic(media: MediaFixtures) -> None:
    for path in (media.camera, media.ai_tagged, media.crop):
        first, second = image_info(path), image_info(path)
        assert first == second
        assert first.model_dump_json() == second.model_dump_json()


def test_image_info_model_is_frozen_and_strict(media: MediaFixtures) -> None:
    info = image_info(media.camera)
    with pytest.raises(ValidationError):
        info.width = 1  # type: ignore[misc]
    data = info.model_dump()
    for field, bad in [
        ("phash", "ABCDEF0123456789"),
        ("dhash", "0123"),
        ("orientation", 0),
        ("orientation", 9),
        ("n_frames", 0),
        ("n_frames", MAX_FRAMES_COUNTED + 1),
        ("width", 0),
    ]:
        with pytest.raises(ValidationError):
            ImageInfo.model_validate({**data, field: bad})
    with pytest.raises(ValidationError):
        ImageInfo.model_validate({**data, "extra": 1})


@pytest.mark.skipif(not features.check("avif"), reason="this Pillow build cannot encode AVIF")
def test_avif_gets_pixel_features_when_pillow_decodes_it(tmp_path: Path) -> None:
    path = tmp_path / "picture.avif"
    scene(8).save(path, "AVIF", quality=90)
    assert sniff_media_type(path.read_bytes()[:64]) == "image/avif"
    info = image_info(path)
    assert (info.width, info.height, info.format) == (64, 48, "AVIF")


# --- errors (criterion 5) --------------------------------------------------------------------


def test_image_over_the_pixel_limit_is_refused_before_decoding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert MAX_IMAGE_PIXELS < 14200 * 14200
    path = tmp_path / "bomb.png"
    path.write_bytes(png_header_only(14200, 14200))

    def no_decoding(self: ImageFile.ImageFile) -> None:
        raise AssertionError("decoded before the pixel check")

    monkeypatch.setattr(ImageFile.ImageFile, "load", no_decoding)
    for call in (open_image, open_image_stored, image_info):
        with pytest.raises(RefusedError) as caught:
            call(path)
        assert caught.value.code == ExitCode.REFUSED
    # The explicit check does not rely on Pillow's own guard.
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", None)
    with pytest.raises(RefusedError):
        open_image(path)


def test_image_at_the_pixel_limit_is_not_refused_by_size(tmp_path: Path) -> None:
    # 10000 x 20000 = 2e8, exactly the limit: allowed by size, then the empty data fails.
    path = tmp_path / "limit.png"
    path.write_bytes(png_header_only(10_000, 20_000))
    with pytest.raises(BadInputError):
        open_image(path)


@pytest.mark.parametrize("limit", [1000, 2000])
def test_pillow_bomb_error_and_warning_map_to_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: int
) -> None:
    # 64x48 = 3072 px: above 2 * 1000 (Pillow raises the error), between 2000 and 4000 (warning).
    path = tmp_path / "small.png"
    scene(9).save(path)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", limit)
    with pytest.raises(RefusedError):
        open_image(path)


def test_truncated_jpeg_is_bad_input(media: MediaFixtures, tmp_path: Path) -> None:
    data = media.camera.read_bytes()
    path = tmp_path / "truncated.jpg"
    path.write_bytes(data[: len(data) // 2])
    with pytest.raises(BadInputError) as caught:
        image_info(path)
    assert caught.value.code == ExitCode.BAD_INPUT


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("text.jpg", b"not an image at all\n"),
        ("empty.png", b""),
        ("fake.heic", ftyp(b"heic", b"mif1", b"heic") + b"\x00" * 64),
        ("garbage.gif", b"GIF89a" + b"\xff" * 40),
    ],
)
def test_unreadable_or_unsupported_is_bad_input(tmp_path: Path, name: str, data: bytes) -> None:
    path = tmp_path / name
    path.write_bytes(data)
    with pytest.raises(BadInputError):
        image_info(path)


def test_formats_outside_the_sniffed_types_are_not_decoded(tmp_path: Path) -> None:
    # Pillow can read BMP (and EPS through Ghostscript); the skill decodes only sniffed types.
    path = tmp_path / "picture.bmp"
    scene(10).save(path, "BMP")
    with pytest.raises(BadInputError):
        open_image(path)


def test_missing_file_is_bad_input(tmp_path: Path) -> None:
    with pytest.raises(BadInputError):
        open_image(tmp_path / "missing.jpg")


def open_fds() -> int | None:
    fd_dir = Path("/proc/self/fd")
    return len(list(fd_dir.iterdir())) if fd_dir.is_dir() else None


@pytest.mark.parametrize("kind", ["jpeg", "gif", "tiff", "corrupt"])
def test_open_image_leaves_no_file_open(media: MediaFixtures, tmp_path: Path, kind: str) -> None:
    # Counted through /proc on Linux; on Windows an open handle would block deleting the file.
    path = tmp_path / f"copy.{kind}"
    frames = [scene(seed) for seed in (21, 22, 23)]
    if kind == "jpeg":
        shutil.copyfile(media.camera, path)
    elif kind == "corrupt":
        path.write_bytes(b"GIF89a" + b"\xff" * 40)
    else:
        frames[0].save(path, kind.upper(), save_all=True, append_images=frames[1:])
    before = open_fds()
    for call in (open_image, open_image_stored, image_info):
        try:
            call(path)
        except BadInputError:
            assert kind == "corrupt"
    assert open_fds() == before
    path.unlink()


# --- thumbnails (criterion 7) ----------------------------------------------------------------


def decode(data: bytes) -> Image.Image:
    image = Image.open(io.BytesIO(data))
    image.load()
    return image


def test_thumbnail_of_camera_is_small_rgb_jpeg(media: MediaFixtures) -> None:
    data = make_thumbnail(open_image(media.camera))
    assert sniff_media_type(data[:64]) == "image/jpeg"
    thumb = decode(data)
    assert thumb.format == "JPEG"
    assert thumb.mode == "RGB"
    assert thumb.size == (512, 384)
    assert make_thumbnail(open_image(media.camera)) == data  # deterministic


def test_thumbnail_is_encoded_at_quality_85() -> None:
    reference = io.BytesIO()
    scene(3).save(reference, "JPEG", quality=85)
    expected = decode(reference.getvalue())
    thumb = decode(make_thumbnail(scene(3)))
    assert isinstance(thumb, ImageFile.ImageFile)
    assert getattr(thumb, "quantization", None) == getattr(expected, "quantization", None)


def test_thumbnail_respects_max_side_and_does_not_enlarge() -> None:
    assert decode(make_thumbnail(scene(1, (300, 900)), max_side=100)).size == (33, 100)
    assert decode(make_thumbnail(scene(1, (100, 50)))).size == (100, 50)
    with pytest.raises(ValueError, match="max_side"):
        make_thumbnail(scene(1), max_side=0)


@pytest.mark.parametrize("mode", ["RGBA", "LA", "P"])
def test_transparent_pixels_are_composited_on_white(mode: str) -> None:
    rgba = Image.new("RGBA", (64, 32), (255, 0, 0, 0))
    rgba.paste((0, 0, 255, 255), (0, 0, 32, 32))  # opaque blue left half
    if mode == "LA":
        image = rgba.convert("LA")
    elif mode == "P":
        image = Image.new("P", (64, 32), 1)  # index 1 (red) is transparent
        image.putpalette([0, 0, 255, 255, 0, 0])
        image.paste(0, (0, 0, 32, 32))
        image.info["transparency"] = 1
    else:
        image = rgba
    thumb = np.asarray(decode(make_thumbnail(image)), dtype=np.int16)
    assert thumb.shape == (32, 64, 3)
    assert (thumb[:, 40:] >= 245).all()  # transparent half is white, not red or black
    assert (thumb[:, :24].mean(axis=(0, 1)) != (255, 255, 255)).any()


@pytest.mark.parametrize("mode", ["L", "CMYK", "I;16", "1"])
def test_thumbnail_of_other_modes_is_rgb(mode: str) -> None:
    image = scene(2).convert("L" if mode in ("I;16", "1") else "RGB").convert(mode)
    thumb = decode(make_thumbnail(image))
    assert thumb.mode == "RGB"
    assert thumb.size == (64, 48)


def test_media_sets_pillow_guard_to_the_skill_limit() -> None:
    assert media.MAX_IMAGE_PIXELS == 200_000_000
    assert Image.MAX_IMAGE_PIXELS == MAX_IMAGE_PIXELS


# --- robustness of decoding (review of M2-01) ------------------------------------------------


def small_files(tmp_path: Path) -> list[Path]:
    """A small file of every decoded type, for byte-flip sweeps."""
    image = scene(30).resize((16, 12))
    paths = []
    for name in DECODE_FORMATS:
        if name not in Image.SAVE or (name == "AVIF" and not features.check("avif")):
            continue
        path = tmp_path / f"small.{name.lower()}"
        image.save(path, name)
        paths.append(path)
    return paths


@pytest.mark.slow
@pytest.mark.filterwarnings("ignore::UserWarning")  # Pillow's notes on skipped corrupt tags
def test_corrupted_files_are_bad_input_never_a_crash(tmp_path: Path) -> None:
    # Every byte of every small file flipped in turn: the result is decoded pixels, exit 2 or
    # exit 4, never another exception (exit 70). A corrupt AVIF once raised RuntimeError.
    outcomes: set[str] = set()
    for original in small_files(tmp_path):
        data = original.read_bytes()
        mutated = tmp_path / f"mutated{original.suffix}"
        for offset in range(len(data)):
            flipped = bytearray(data)
            flipped[offset] ^= 0xFF
            mutated.write_bytes(bytes(flipped))
            try:
                image_info(mutated)
                outcomes.add("ok")
            except (BadInputError, RefusedError) as err:
                outcomes.add(type(err).__name__)
    assert {"ok", "BadInputError"} <= outcomes


@pytest.mark.skipif(not features.check("avif"), reason="this Pillow build cannot encode AVIF")
def test_corrupt_avif_is_bad_input(tmp_path: Path) -> None:
    path = tmp_path / "broken.avif"
    scene(8).save(path, "AVIF")
    data = bytearray(path.read_bytes())
    data[81] ^= 0xFF  # an item property: the decoder raises RuntimeError
    path.write_bytes(bytes(data))
    with pytest.raises(BadInputError):
        image_info(path)


def test_lab_tiff_is_hashed_as_rgb(tmp_path: Path) -> None:
    path = tmp_path / "lab.tif"
    rgb = scene(31)
    rgb.convert("LAB").save(path, "TIFF")
    info = image_info(path)
    assert info.mode == "LAB"
    as_rgb = open_image(path)
    assert as_rgb.mode == "RGB"
    assert (info.phash, info.dhash) == (phash(as_rgb), dhash(as_rgb))
    assert decode(make_thumbnail(as_rgb)).mode == "RGB"


@pytest.mark.parametrize("mode", sorted(PIXEL_MODES))
def test_every_accepted_mode_can_be_hashed_and_thumbnailed(mode: str) -> None:
    image = Image.new(mode, (16, 12))
    assert len(phash(image)) == len(dhash(image)) == 16
    assert decode(make_thumbnail(image)).mode == "RGB"


def test_multi_page_tiff_counts_pages(tmp_path: Path) -> None:
    path = tmp_path / "pages.tif"
    frames = [scene(seed) for seed in (41, 42, 43)]
    frames[0].save(path, save_all=True, append_images=frames[1:])
    info = image_info(path)
    assert info.n_frames == 3
    assert info.phash == phash(frames[0])


@pytest.mark.slow
def test_frame_count_stops_at_the_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Pillow's TIFF `n_frames` walks the whole page chain in quadratic time: a few MB of pages
    # take minutes. The count seeks page by page and stops at the cap instead.
    path = tmp_path / "many.tif"
    page = Image.new("L", (1, 1))
    page.save(path, save_all=True, append_images=[page] * (MAX_FRAMES_COUNTED + 200))

    def uncapped(self: TiffImagePlugin.TiffImageFile) -> int:
        raise AssertionError("counted every page")

    monkeypatch.setattr(TiffImagePlugin.TiffImageFile, "n_frames", property(uncapped))
    assert image_info(path).n_frames == MAX_FRAMES_COUNTED


def test_decodes_names_the_types_this_pillow_build_decodes() -> None:
    for media_type in ("image/jpeg", "image/png", "image/gif", "image/webp", "image/tiff"):
        assert media.decodes(media_type)
    assert not media.decodes("image/heif")
    assert not media.decodes("video/mp4")
    assert media.decodes("image/avif") == features.check("avif")


def test_inspect_image_gives_the_info_and_the_oriented_pixels(media: MediaFixtures) -> None:
    from irr_common.media import inspect_image

    info, pixels = inspect_image(media.camera)
    assert info == image_info(media.camera)
    assert pixels.size == (info.width, info.height)


# --- open_jpeg_luma (M4-02) ------------------------------------------------------------------


def test_open_jpeg_luma_gives_the_unconverted_luminance_plane(tmp_path: Path) -> None:
    path = tmp_path / "rotated.jpg"
    scene(6, (320, 240)).save(path, "JPEG", quality=80, exif=orientation_exif(6))
    plane = open_jpeg_luma(path)
    assert plane is not None
    assert (plane.luma.mode, plane.luma.size, plane.table_id) == ("L", (320, 240), 0)
    with Image.open(path) as image:
        assert plane.tables == {k: tuple(v) for k, v in image.quantization.items()}  # type: ignore[attr-defined]
        converted = np.asarray(image.convert("YCbCr"))[..., 0].astype(int)
    # The RGB round trip of `convert` clips saturated colours; the decoder's own plane does not.
    assert np.abs(converted - np.asarray(plane.luma, dtype=int)).mean() < 1.0


def test_open_jpeg_luma_of_grey_cmyk_and_rgb_coded_files(tmp_path: Path) -> None:
    grey = tmp_path / "grey.jpg"
    scene(1).convert("L").save(grey, "JPEG", quality=80)
    plane = open_jpeg_luma(grey)
    assert plane is not None
    assert (plane.luma.mode, plane.table_id) == ("L", 0)
    cmyk = tmp_path / "cmyk.jpg"
    scene(1).convert("CMYK").save(cmyk, "JPEG", quality=80)
    assert open_jpeg_luma(cmyk) is None
    rgb = tmp_path / "rgb.jpg"
    scene(1).convert("RGB").save(rgb, "JPEG", quality=80, keep_rgb=True)
    assert open_jpeg_luma(rgb) is None


def test_open_jpeg_luma_refuses_what_open_image_refuses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "big.jpg"
    scene(1, (200, 100)).save(path, "JPEG")
    monkeypatch.setattr(media, "MAX_IMAGE_PIXELS", 10_000)
    with pytest.raises(RefusedError):
        open_jpeg_luma(path)
    (tmp_path / "png.jpg").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 64)
    monkeypatch.setattr(media, "MAX_IMAGE_PIXELS", 200_000_000)
    with pytest.raises(BadInputError):
        open_jpeg_luma(tmp_path / "png.jpg")
