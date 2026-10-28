"""Tests for irr_common.jpegfp and the JPEG fingerprint models (M2-04 criteria 1-7)."""

import io
import random
import struct
import subprocess
import sys
from pathlib import Path
from typing import get_args

import pytest
from irr_common.intake_model import MAX_SEGMENTS, JpegFingerprint, JpegHint, JpegParseError
from irr_common.jpegfp import (
    HINT_MEANINGS,
    IJG_CHROMA,
    IJG_LUMA,
    MAX_EXTENDED,
    MAX_MARKERS,
    ZIGZAG,
    ijg_quality,
    ijg_table,
    jpeg_fingerprint,
)
from PIL import Image

from tests.conftest import SCRIPTS_DIR
from tests.fixtures.c2pa_fixtures import CAPTURE, actions, make_ca, sign
from tests.fixtures.make_fixtures import CAMERA_QUALITY, RECOMPRESSED_QUALITY, MediaFixtures

C2PA_UUID = b"c2pa\x00\x11\x00\x10\x80\x00\x00\xaa\x00\x38\x9b\x71"


# --- helpers ---------------------------------------------------------------------------------


def pillow_jpeg(mode: str = "RGB", size: tuple[int, int] = (64, 48), **save: object) -> bytes:
    img = Image.new(mode, size, "gray" if mode == "L" else (90, 140, 200))
    out = io.BytesIO()
    img.save(out, "JPEG", **save)
    return out.getvalue()


def segment(marker: int, payload: bytes) -> bytes:
    return struct.pack(">BBH", 0xFF, marker, len(payload) + 2) + payload


def insert_after_soi(data: bytes, *segments: bytes) -> bytes:
    assert data[:2] == b"\xff\xd8"
    return data[:2] + b"".join(segments) + data[2:]


def dqt_offsets(data: bytes) -> list[int]:
    """Offsets of each DQT segment's payload (after the length field)."""
    offsets, pos = [], 2
    while data[pos + 1] != 0xDA:
        length = int.from_bytes(data[pos + 2 : pos + 4], "big")
        if data[pos + 1] == 0xDB:
            offsets.append(pos + 4)
        pos += 2 + length
    return offsets


def jumbf_app11(box_type: bytes = C2PA_UUID) -> bytes:
    """One APP11 JPEG XT segment holding the start of a JUMBF superbox with a jumd box."""
    jumd = b"jumd" + box_type + b"\x03" + b"c2pa\x00"
    body = struct.pack(">I", 8 + len(jumd)) + jumd
    superbox = struct.pack(">I", 8 + len(body)) + b"jumb" + body
    return segment(0xEB, b"JP" + struct.pack(">HI", 1, 1) + superbox)


# --- tables and the quality estimate ----------------------------------------------------------


def test_annex_k_tables_are_stored_in_zigzag_order() -> None:
    assert sorted(ZIGZAG) == list(range(64))
    assert IJG_LUMA[:10] == (16, 11, 12, 14, 12, 10, 16, 14, 13, 14)
    assert IJG_CHROMA[:6] == (17, 18, 18, 24, 21, 24)
    assert IJG_LUMA[-1] == 99


def test_ijg_scaling_matches_libjpeg() -> None:
    assert ijg_table(IJG_LUMA, 50) == IJG_LUMA
    assert ijg_table(IJG_LUMA, 100) == (1,) * 64
    assert ijg_table(IJG_LUMA, 1) == (255,) * 64  # 5000% clamped to baseline
    assert ijg_table(IJG_LUMA, 25)[0] == 32  # 5000 // 25 = 200 %
    assert ijg_table(IJG_LUMA, 75)[0] == 8  # 200 - 150 = 50 %
    with pytest.raises(ValueError, match="1-100"):
        ijg_table(IJG_LUMA, 0)


def test_quality_ties_go_to_the_higher_quality() -> None:
    # Chrominance entries are all >= 17, so qualities 1-3 all clamp every entry to 255.
    assert ijg_table(IJG_CHROMA, 1) == ijg_table(IJG_CHROMA, 3) == (255,) * 64
    assert ijg_table(IJG_CHROMA, 4) != (255,) * 64
    assert ijg_quality((255,) * 64, IJG_CHROMA) == (3, True)
    assert ijg_quality((1,) * 64, IJG_LUMA) == (100, True)


@pytest.mark.parametrize("quality", [1, 10, 49, 50, 51, 75, 85, 95, 100])
def test_quality_of_every_pillow_save_is_exact(quality: int) -> None:
    fp = jpeg_fingerprint(pillow_jpeg(quality=quality))
    luma = ijg_table(IJG_LUMA, quality)
    assert fp.quant_tables[0].values == list(luma)
    assert all(t.ijg_exact for t in fp.quant_tables)
    assert ijg_table(IJG_LUMA, fp.estimated_quality or 0) == luma


# --- criterion 1: camera.jpg and recompressed.jpg ---------------------------------------------


def test_camera_jpg_has_exact_ijg_tables_and_exif(media: MediaFixtures) -> None:
    fp = jpeg_fingerprint(media.camera.read_bytes())
    assert fp.is_jpeg
    assert fp.parse_error is None
    assert fp.estimated_quality == CAMERA_QUALITY == 92
    assert [(t.id, t.precision, t.ijg_quality, t.ijg_exact) for t in fp.quant_tables] == [
        (0, 0, 92, True),
        (1, 0, 92, True),
    ]
    assert fp.quant_tables[0].values == list(ijg_table(IJG_LUMA, 92))
    assert fp.quant_tables[1].values == list(ijg_table(IJG_CHROMA, 92))
    assert "IJG_STANDARD_TABLES" in fp.hints
    assert "NON_STANDARD_TABLES" not in fp.hints
    assert "NO_EXIF" not in fp.hints
    assert any(s.marker == "APP1" and s.ident == "Exif" for s in fp.segments)
    assert (fp.sof, fp.width, fp.height, fp.trailing_bytes) == ("SOF0", 1024, 768, 0)
    assert fp.segments[-1].marker == "SOS"
    assert fp.restart_interval is None


def test_recompressed_jpg_estimates_quality_60(media: MediaFixtures) -> None:
    fp = jpeg_fingerprint(media.recompressed.read_bytes())
    assert fp.estimated_quality == RECOMPRESSED_QUALITY == 60
    assert "IJG_STANDARD_TABLES" in fp.hints


# --- criterion 2: NO_EXIF and trailing data ---------------------------------------------------


def test_no_meta_jpg_has_no_exif_hint(media: MediaFixtures) -> None:
    fp = jpeg_fingerprint(media.no_meta.read_bytes())
    assert "NO_EXIF" in fp.hints
    assert fp.parse_error is None


def test_bytes_after_eoi_are_counted(media: MediaFixtures) -> None:
    data = media.camera.read_bytes()
    assert "TRAILING_DATA" not in jpeg_fingerprint(data).hints
    fp = jpeg_fingerprint(data + b"appended payload \xff\xd9 more")
    assert "TRAILING_DATA" in fp.hints
    assert fp.trailing_bytes == len(b"appended payload \xff\xd9 more")
    assert fp.parse_error is None


def test_mpf_file_reports_its_further_images_as_trailing_data() -> None:
    first = pillow_jpeg(quality=80)
    second = pillow_jpeg(quality=70)
    mpf = segment(0xE2, b"MPF\x00" + b"MM\x00\x2a" + b"\x00" * 8)
    fp = jpeg_fingerprint(insert_after_soi(first, mpf) + second)
    assert fp.trailing_bytes == len(second)
    assert {"MPF_MULTI_IMAGE", "TRAILING_DATA"} <= set(fp.hints)
    assert fp.estimated_quality == 80  # the first image's tables


# --- criterion 3: non-standard tables ---------------------------------------------------------


def test_a_changed_table_entry_is_non_standard_and_nearest(media: MediaFixtures) -> None:
    data = bytearray(media.camera.read_bytes())
    luma = dqt_offsets(bytes(data))[0]
    assert data[luma] == 0x00  # 8-bit, table 0
    data[luma + 1 + 10] += 3  # one zigzag entry of the luma table
    fp = jpeg_fingerprint(bytes(data))
    assert fp.parse_error is None
    assert fp.quant_tables[0].ijg_exact is False
    assert fp.quant_tables[0].ijg_quality == 92
    assert fp.quant_tables[1].ijg_exact is True
    assert fp.estimated_quality == 92
    assert "NON_STANDARD_TABLES" in fp.hints
    assert "IJG_STANDARD_TABLES" not in fp.hints


def test_a_table_far_from_any_ijg_table_gives_the_nearest_quality() -> None:
    data = bytearray(pillow_jpeg(quality=50))
    luma = dqt_offsets(bytes(data))[0]
    data[luma + 1 : luma + 65] = bytes([40] * 64)  # flat table: no scaled Annex K table
    fp = jpeg_fingerprint(bytes(data))
    expected, exact = ijg_quality([40] * 64, IJG_LUMA)
    assert not exact
    assert fp.quant_tables[0].ijg_quality == fp.estimated_quality == expected
    assert "NON_STANDARD_TABLES" in fp.hints


def test_sixteen_bit_tables_are_read_and_the_last_definition_wins() -> None:
    values = list(ijg_table(IJG_LUMA, 50))
    dqt = segment(0xDB, b"\x10" + b"".join(struct.pack(">H", v) for v in values))
    base = pillow_jpeg(quality=90)
    last = dqt_offsets(base)[-1]
    after_dqts = last + int.from_bytes(base[last - 2 : last], "big") - 2
    fp = jpeg_fingerprint(base[:after_dqts] + dqt + base[after_dqts:])
    assert fp.parse_error is None
    assert len([s for s in fp.segments if s.marker == "DQT"]) == 3
    table0 = fp.quant_tables[0]
    assert (table0.id, table0.precision, table0.values) == (0, 1, values)
    assert (table0.ijg_quality, table0.ijg_exact) == (50, True)
    assert fp.estimated_quality == 50
    assert fp.quant_tables[1].ijg_quality == 90


def test_low_quality_sixteen_bit_libjpeg_tables_are_standard() -> None:
    # libjpeg without force_baseline (cjpeg without -baseline) writes 16-bit tables, unclamped
    # at 255, from quality 23 down.
    base = pillow_jpeg(quality=50)
    offsets = dqt_offsets(base)
    start, end = offsets[0] - 4, offsets[-1] + 65
    for quality in (10, 23):
        luma = ijg_table(IJG_LUMA, quality, MAX_EXTENDED)
        chroma = ijg_table(IJG_CHROMA, quality, MAX_EXTENDED)
        assert max(luma) > 255
        dqts = b"".join(
            segment(0xDB, bytes([0x10 | i]) + b"".join(struct.pack(">H", v) for v in table))
            for i, table in enumerate((luma, chroma))
        )
        fp = jpeg_fingerprint(base[:start] + dqts + base[end:])
        assert fp.parse_error is None
        assert [(t.precision, t.ijg_quality, t.ijg_exact) for t in fp.quant_tables] == [
            (1, quality, True),
            (1, quality, True),
        ]
        assert "IJG_STANDARD_TABLES" in fp.hints


# --- criterion 4: subsampling -----------------------------------------------------------------


@pytest.mark.parametrize(("subsampling", "expected"), [(0, "4:4:4"), (1, "4:2:2"), (2, "4:2:0")])
def test_subsampling_of_pillow_saves(subsampling: int, expected: str) -> None:
    fp = jpeg_fingerprint(pillow_jpeg(quality=85, subsampling=subsampling))
    assert fp.subsampling == expected


def test_greyscale_has_no_subsampling_and_one_table() -> None:
    fp = jpeg_fingerprint(pillow_jpeg("L", quality=75))
    assert fp.subsampling is None
    assert [(t.id, t.ijg_quality, t.ijg_exact) for t in fp.quant_tables] == [(0, 75, True)]
    assert fp.estimated_quality == 75


# --- other layout fields ----------------------------------------------------------------------


def test_progressive_file_is_parsed_to_its_eoi() -> None:
    fp = jpeg_fingerprint(pillow_jpeg(size=(200, 120), quality=80, progressive=True))
    assert fp.sof == "SOF2"
    assert fp.parse_error is None
    assert fp.trailing_bytes == 0
    assert fp.estimated_quality == 80


def test_restart_interval_is_reported() -> None:
    dri = segment(0xDD, struct.pack(">H", 4))
    fp = jpeg_fingerprint(insert_after_soi(pillow_jpeg(quality=80), dri))
    assert fp.restart_interval == 4
    assert fp.parse_error is None


def test_app_signatures_and_hints() -> None:
    segments = [
        segment(0xE1, b"http://ns.adobe.com/xap/1.0/\x00<x/>"),
        segment(0xE1, b"http://ns.adobe.com/xmp/extension/\x00" + b"0" * 40),
        segment(0xE2, b"ICC_PROFILE\x00\x01\x01"),
        segment(0xED, b"Photoshop 3.0\x008BIM"),
        segment(0xEE, b"Adobe\x00\x64\x00\x00\x00\x00\x01"),
        segment(0xE5, b"something else"),
        segment(0xFE, b"a comment"),
    ]
    fp = jpeg_fingerprint(insert_after_soi(pillow_jpeg(), *segments))
    assert [(s.marker, s.ident) for s in fp.segments[:7]] == [
        ("APP1", "XMP"),
        ("APP1", "ExtendedXMP"),
        ("APP2", "ICC_PROFILE"),
        ("APP13", "Photoshop 3.0"),
        ("APP14", "Adobe"),
        ("APP5", None),
        ("COM", None),
    ]
    assert {"PHOTOSHOP_IRB", "ADOBE_APP14", "NO_EXIF"} <= set(fp.hints)
    assert fp.hints == sorted(fp.hints)


def test_every_hint_states_its_meaning() -> None:
    assert set(HINT_MEANINGS) == set(get_args(JpegHint))
    for text in HINT_MEANINGS.values():
        assert " not " in text or "nothing" in text or "only" in text


# --- criterion 5: malformed input -------------------------------------------------------------


def error_of(data: bytes) -> JpegFingerprint:
    fp = jpeg_fingerprint(data)
    assert fp.is_jpeg
    assert fp.parse_error is not None
    assert fp.parse_error in get_args(JpegParseError)
    return fp


def test_truncated_scan_keeps_the_headers(media: MediaFixtures) -> None:
    data = media.camera.read_bytes()
    fp = error_of(data[: len(data) // 2])
    assert fp.parse_error == "no EOI marker after the first SOS"
    assert fp.estimated_quality == 92
    assert fp.width == 1024
    assert fp.trailing_bytes == 0
    assert "TRAILING_DATA" not in fp.hints


@pytest.mark.parametrize("cut", [1, 3, 5, 21, 100])
def test_truncated_headers_give_a_parse_error(media: MediaFixtures, cut: int) -> None:
    error_of(media.camera.read_bytes()[: 2 + cut])


def test_truncation_before_sos_withholds_no_exif() -> None:
    data = pillow_jpeg()
    fp = error_of(data[: dqt_offsets(data)[0] + 10])
    assert "NO_EXIF" not in fp.hints
    assert [s.ident for s in fp.segments] == ["JFIF"]


def test_segment_length_past_the_end() -> None:
    fp = error_of(b"\xff\xd8" + b"\xff\xe1\xff\xff" + b"Exif\x00\x00" + b"\x00" * 30)
    assert fp.parse_error == "segment length runs past the end of the file"
    assert fp.segments == []


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"\xff\xd8\xff\xe0\x00\x01", "segment length below 2"),
        (b"\xff\xd8\x00\x00\x00\x00", "expected a marker"),
        (b"\xff\xd8\xff\xd9", "EOI before the first SOS"),
        (b"\xff\xd8\xff\xd8\x00\x00", "SOI marker inside the file"),
        (b"\xff\xd8", "file ends inside the marker segments"),
        (b"\xff\xd8\xff\xdb\x00\x05\x00\x01\x02", "malformed DQT segment"),
        (b"\xff\xd8\xff\xdb\x00\x43\x24" + b"\x01" * 64, "malformed DQT segment"),
        (b"\xff\xd8\xff\xc0\x00\x05\x08\x00\x10", "malformed SOF segment"),
        (
            b"\xff\xd8\xff\xc0\x00\x0b\x08\x00\x10\x00\x10\x03" + b"\x00" * 3,
            "malformed SOF segment",
        ),
        (b"\xff\xd8\xff\xdd\x00\x03\x00", "malformed DRI segment"),
    ],
)
def test_malformed_segments(data: bytes, message: str) -> None:
    assert error_of(data).parse_error == message


def test_more_than_max_segments() -> None:
    assert MAX_SEGMENTS == 1000
    apps = [segment(0xE5, b"")] * (MAX_SEGMENTS + 1)
    fp = error_of(insert_after_soi(pillow_jpeg(), *apps))
    assert fp.parse_error == "more than 1000 segments before the first SOS"
    assert len(fp.segments) == MAX_SEGMENTS
    assert fp.quant_tables == []


def test_exactly_max_segments_is_accepted() -> None:
    data = pillow_jpeg()
    present = len(jpeg_fingerprint(data).segments)
    apps = [segment(0xE5, b"")] * (MAX_SEGMENTS - present)
    fp = jpeg_fingerprint(insert_after_soi(data, *apps))
    assert fp.parse_error is None
    assert len(fp.segments) == MAX_SEGMENTS


def test_fill_bytes_and_restart_markers_are_skipped() -> None:
    data = pillow_jpeg(size=(64, 64), quality=80)
    # Fill bytes before the first segment marker.
    fp = jpeg_fingerprint(b"\xff\xd8\xff\xff\xff" + data[3:])
    assert fp.parse_error is None
    assert fp.estimated_quality == 80
    # Restart markers, TEM and stuffed bytes in the scan are not segments.
    scan = data.rindex(b"\xff\xd9")
    fp = jpeg_fingerprint(
        data[:scan] + b"\xff\xd0\x12\xff\x00\x34\xff\x01\xff\xff\xd9" + data[scan:]
    )
    assert fp.parse_error is None
    assert fp.trailing_bytes == 2  # the inserted EOI ends the image; the original EOI trails


def test_runs_of_fill_bytes_are_skipped_at_once() -> None:
    data = pillow_jpeg(quality=80)
    fp = jpeg_fingerprint(data[:2] + b"\xff" * 100_000 + data[2:])
    assert fp.parse_error is None
    assert fp.estimated_quality == 80
    fp = jpeg_fingerprint(b"\xff\xd8" + b"\xff" * 1000)
    assert fp.parse_error == "file ends inside the marker segments"


def test_standalone_markers_before_sos_are_bounded() -> None:
    data = pillow_jpeg()
    assert jpeg_fingerprint(insert_after_soi(data, b"\xff\x01" * MAX_MARKERS)).parse_error is None
    fp = error_of(insert_after_soi(data, b"\xff\x01" * (MAX_MARKERS + 1)))
    assert fp.parse_error == "more than 10000 standalone markers before the first SOS"
    assert MAX_MARKERS == 10_000


def test_markers_after_sos_are_bounded() -> None:
    data = pillow_jpeg()
    eoi = data.rindex(b"\xff\xd9")
    ok = data[:eoi] + segment(0xFE, b"") * (MAX_MARKERS - 1) + data[eoi:]
    assert jpeg_fingerprint(ok).parse_error is None
    fp = error_of(data[:eoi] + segment(0xFE, b"") * MAX_MARKERS + data[eoi:])
    assert fp.parse_error == "more than 10000 markers after the first SOS"
    assert fp.estimated_quality is not None


def test_png_and_other_data_are_not_jpeg(media: MediaFixtures) -> None:
    for data in (media.ai_tagged.read_bytes(), b"", b"\xff", b"GIF89a"):
        fp = jpeg_fingerprint(data)
        assert not fp.is_jpeg
        assert fp.model_dump() == {
            "is_jpeg": False,
            "segments": [],
            "sof": None,
            "width": None,
            "height": None,
            "subsampling": None,
            "quant_tables": [],
            "estimated_quality": None,
            "restart_interval": None,
            "trailing_bytes": 0,
            "hints": [],
            "parse_error": None,
        }


@pytest.mark.parametrize("seed", range(40))
def test_random_corruption_never_raises(media: MediaFixtures, seed: int) -> None:
    rng = random.Random(seed)
    data = bytearray(media.camera.read_bytes()[:4000])
    for _ in range(rng.randint(1, 20)):
        data[rng.randrange(2, len(data))] = rng.randrange(256)
    fp = jpeg_fingerprint(bytes(data[: rng.randrange(2, len(data))]))
    JpegFingerprint.model_validate(fp.model_dump())


# --- criterion 6: JUMBF -----------------------------------------------------------------------


def test_c2pa_jumbf_segment_gives_the_hint() -> None:
    fp = jpeg_fingerprint(insert_after_soi(pillow_jpeg(), jumbf_app11()))
    assert fp.segments[0].marker == "APP11"
    assert fp.segments[0].ident == "JUMBF"
    assert "C2PA_JUMBF" in fp.hints


def test_other_jumbf_types_and_other_app11_do_not() -> None:
    other = jumbf_app11(b"\x00" * 16)
    plain = segment(0xEB, b"XX" + b"\x00" * 20)
    fp = jpeg_fingerprint(insert_after_soi(pillow_jpeg(), other, plain))
    assert [s.ident for s in fp.segments[:2]] == ["JUMBF", None]
    assert "C2PA_JUMBF" not in fp.hints


def test_c2pa_signed_jpeg_gives_the_hint(media: MediaFixtures, tmp_path: Path) -> None:
    signed = sign(
        media.camera,
        tmp_path / "signed.jpg",
        make_ca("IRR JPEG Root"),
        [actions({"action": "c2pa.created", "digitalSourceType": CAPTURE})],
    )
    fp = jpeg_fingerprint(signed.read_bytes())
    assert fp.parse_error is None
    assert "C2PA_JUMBF" in fp.hints
    assert any(s.marker == "APP11" and s.ident == "JUMBF" for s in fp.segments)
    assert fp.estimated_quality == 92  # signing does not re-encode


# --- criterion 7: determinism and imports -----------------------------------------------------


def test_fingerprint_is_deterministic(media: MediaFixtures) -> None:
    data = media.camera.read_bytes()
    assert jpeg_fingerprint(data) == jpeg_fingerprint(data)
    assert jpeg_fingerprint(data).model_dump_json() == jpeg_fingerprint(data).model_dump_json()


def test_jpegfp_loads_without_third_party_packages_but_pydantic() -> None:
    code = (
        "import sys; import irr_common.jpegfp; "
        "print(sorted(m for m in ('PIL', 'numpy', 'c2pa', 'httpx') if m in sys.modules))"
    )
    done = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, "-c", code], cwd=SCRIPTS_DIR, capture_output=True, text=True, check=True
    )
    assert done.stdout.strip() == "[]"
