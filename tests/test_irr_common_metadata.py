"""Tests for irr_common.metadata and the metadata models (M2-02 criteria 1-9)."""

import json
import shutil
import stat
import struct
import subprocess
import sys
import time
import zlib
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import get_args

import pytest
from irr_common import metadata
from irr_common.cli import BadInputError, ExitCode, IrrError, RefusedError, UnavailableError
from irr_common.hashing import sha256_file
from irr_common.intake_model import MAX_TAGS, MAX_VALUE_CHARS, MetadataNote, MetadataResult
from irr_common.metadata import ai_rules_sha256, load_ai_rules, read_metadata
from irr_common.untrusted import EXIF_DATETIME_RE, OFFSET_RE, TAG_KEY_RE, bounded_text, matches
from PIL import Image, PngImagePlugin
from pydantic import ValidationError

from tests.conftest import need_tool, requires_tool
from tests.fixtures.make_fixtures import AI_XMP, EXIF_VALUES, MediaFixtures

needs_exiftool = requires_tool("exiftool")
EXTRACTORS = ["exiftool", "pillow"]

CAPTURE_XMP = AI_XMP.replace("trainedAlgorithmicMedia", "digitalCapture")
COMFY_PROMPT = '{"3": {"class_type": "KSampler", "inputs": {"seed": 1, "steps": 20}}}'
COMFY_WORKFLOW = '{"last_node_id": 9, "nodes": [{"id": 3, "type": "KSampler"}]}'
ENTITY_XMP = (
    '<?xml version="1.0"?>\n<!DOCTYPE x [<!ENTITY t "trainedAlgorithmicMedia">]>\n'
    + AI_XMP.replace("trainedAlgorithmicMedia", "&t;")
)


# --- helpers ---------------------------------------------------------------------------------


def exe_for(kind: str) -> str | None:
    """The exiftool path for the "exiftool" extractor (skip or fail per conftest), else None."""
    return need_tool("exiftool") if kind == "exiftool" else None


def read(path: Path, kind: str) -> MetadataResult:
    result = read_metadata(path, exiftool=exe_for(kind))
    assert result.extractor == kind
    return result


def rules_of(result: MetadataResult) -> set[str]:
    return {d.rule for d in result.ai_declarations}


def write_png(path: Path, texts: dict[str, str], *, itxt: dict[str, str] | None = None) -> Path:
    info = PngImagePlugin.PngInfo()
    for key, value in texts.items():
        info.add_text(key, value)
    for key, value in (itxt or {}).items():
        info.add_itxt(key, value)
    Image.new("RGB", (16, 12), (90, 120, 150)).save(path, "PNG", pnginfo=info)
    return path


def make_stub(tmp_path: Path, code: str) -> str:
    """An executable `exiftool` that runs `code` (Python) with the arguments it was given."""
    script = tmp_path / "stub_exiftool.py"
    script.write_text(code, encoding="utf-8")
    if sys.platform == "win32":
        exe = tmp_path / "exiftool.cmd"
        exe.write_text(f'@"{sys.executable}" "{script}" %*\r\n', encoding="utf-8")
    else:
        exe = tmp_path / "exiftool"
        # Not `exec`: the stub's Python is a grandchild, as wrapper scripts produce in practice.
        exe.write_text(f'#!/bin/sh\n"{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return str(exe)


def stub_printing(tmp_path: Path, version: str, output: str, exit_code: int = 0) -> str:
    """A stub that prints `version` for `-ver` and otherwise reads stdin and prints `output`."""
    return make_stub(
        tmp_path,
        "import sys\n"
        f"if sys.argv[1:] == ['-ver']:\n    print({version!r})\n    sys.exit(0)\n"
        "sys.stdin.read()\n"
        f"sys.stdout.write({output!r})\n"
        f"sys.exit({exit_code})\n",
    )


def strings_outside_untrusted(node: object, path: str = "") -> Iterator[tuple[str, str]]:
    """Every string value in a dumped result that is not inside an untrusted-text object."""
    if isinstance(node, dict):
        if node.get("untrusted") is True and set(node) == {"text", "untrusted"}:
            return
        for key, value in node.items():
            yield from strings_outside_untrusted(value, f"{path}/{key}")
    elif isinstance(node, list):
        for i, item in enumerate(node):
            yield from strings_outside_untrusted(item, f"{path}/{i}")
    elif isinstance(node, str):
        yield path, node


@pytest.fixture(scope="module")
def files(media: MediaFixtures, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Extra fixtures of this task, made from the session's media fixtures."""
    out = tmp_path_factory.mktemp("metadata")
    with Image.open(media.no_meta) as img:
        pixels = img.convert("RGB")
    capture = out / "capture_xmp.jpg"
    pixels.save(capture, "JPEG", quality=90, xmp=CAPTURE_XMP.encode("utf-8"))
    comfy = out / "comfy.png"
    small = pixels.resize((64, 48))
    info = PngImagePlugin.PngInfo()
    info.add_text("prompt", COMFY_PROMPT)
    info.add_text("workflow", COMFY_WORKFLOW)
    small.save(comfy, "PNG", pnginfo=info)
    cafe = out / "café.jpg"
    shutil.copyfile(media.camera, cafe)
    return {"capture_xmp": capture, "comfy": comfy, "cafe": cafe}


# --- AC1: capture fields of camera.jpg --------------------------------------------------------


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_camera_capture_fields_equal_the_exif_values(media: MediaFixtures, kind: str) -> None:
    result = read(media.camera, kind)
    capture = result.capture
    assert capture.datetime_original == EXIF_VALUES["DateTimeOriginal"]
    assert capture.make is not None
    assert capture.make.text == EXIF_VALUES["Make"]
    assert capture.model is not None
    assert capture.model.text == EXIF_VALUES["Model"]
    assert capture.gps_lat == pytest.approx(float(EXIF_VALUES["GPSLatitude"]), abs=1e-7)
    assert capture.gps_lon == pytest.approx(float(EXIF_VALUES["GPSLongitude"]), abs=1e-7)
    assert capture.gps_alt_m is None
    assert result.ai_declarations == []
    assert result.tags["IFD0:Make"] == capture.make


# --- AC2, AC3: AI declarations ----------------------------------------------------------------


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_ai_png_declares_source_type_and_parameters(media: MediaFixtures, kind: str) -> None:
    result = read(media.ai_tagged, kind)
    assert rules_of(result) == {"xmp-digital-source-type", "png-parameters"}
    fields = {(d.rule, d.field) for d in result.ai_declarations}
    assert fields == {
        ("png-parameters", "PNG:Parameters"),
        ("xmp-digital-source-type", "XMP-iptcExt:DigitalSourceType"),
    }
    assert [t.text for t in result.xmp_digital_source_types] == [
        "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia"
    ]
    assert [d.rule for d in result.ai_declarations] == sorted(
        d.rule for d in result.ai_declarations
    )


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_comfy_png_declares_prompt_and_workflow(files: dict[str, Path], kind: str) -> None:
    result = read(files["comfy"], kind)
    assert {(d.rule, d.field) for d in result.ai_declarations} == {
        ("png-prompt-workflow", "PNG:Prompt"),
        ("png-prompt-workflow", "PNG:Workflow"),
    }


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_capture_source_type_and_no_metadata_declare_nothing(
    media: MediaFixtures, files: dict[str, Path], kind: str
) -> None:
    capture = read(files["capture_xmp"], kind)
    assert capture.ai_declarations == []
    assert [t.text for t in capture.xmp_digital_source_types] == [
        "http://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture"
    ]
    plain = read(media.no_meta, kind)
    assert plain.ai_declarations == []
    assert plain.xmp_digital_source_types == []


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_bare_source_type_term_is_a_declaration_and_case_matters(tmp_path: Path, kind: str) -> None:
    bare = AI_XMP.replace("http://cv.iptc.org/newscodes/digitalsourcetype/", "")
    upper = AI_XMP.replace("trainedAlgorithmicMedia", "TrainedAlgorithmicMedia")
    hit = write_png(tmp_path / "bare.png", {}, itxt={"XML:com.adobe.xmp": bare})
    miss = write_png(tmp_path / "upper.png", {}, itxt={"XML:com.adobe.xmp": upper})
    assert rules_of(read(hit, kind)) == {"xmp-digital-source-type"}
    assert rules_of(read(miss, kind)) == set()


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_edit_source_type_is_not_a_declaration(tmp_path: Path, kind: str) -> None:
    edit = AI_XMP.replace("trainedAlgorithmicMedia", "compositeWithTrainedAlgorithmicMedia")
    path = write_png(tmp_path / "edit.png", {}, itxt={"XML:com.adobe.xmp": edit})
    result = read(path, kind)
    assert result.ai_declarations == []
    assert len(result.xmp_digital_source_types) == 1


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_parameters_without_sampler_is_not_a_declaration(tmp_path: Path, kind: str) -> None:
    path = write_png(tmp_path / "p.png", {"parameters": "a lake\nSteps: 30, CFG scale: 7"})
    result = read(path, kind)
    assert result.ai_declarations == []
    assert result.tags["PNG:Parameters"] is not None


@pytest.mark.parametrize("kind", EXTRACTORS)
@pytest.mark.parametrize("prompt", ["a lake at sunset", "[1, 2, 3]", "{bad json}", '"text"'])
def test_prompt_that_is_not_a_json_object_is_not_a_declaration(
    tmp_path: Path, kind: str, prompt: str
) -> None:
    path = write_png(tmp_path / "p.png", {"prompt": prompt, "workflow": COMFY_WORKFLOW})
    assert read(path, kind).ai_declarations == []


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_prompt_without_workflow_is_not_a_declaration(tmp_path: Path, kind: str) -> None:
    path = write_png(tmp_path / "p.png", {"prompt": COMFY_PROMPT})
    assert read(path, kind).ai_declarations == []


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_prompt_above_one_mib_is_not_a_declaration(tmp_path: Path, kind: str) -> None:
    big = json.dumps({"pad": "x" * (1024 * 1024)})
    path = write_png(tmp_path / "p.png", {}, itxt={"prompt": big, "workflow": COMFY_WORKFLOW})
    result = read(path, kind)
    assert result.ai_declarations == []
    assert result.truncated  # the 1 MiB value is stored cut


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_long_declaration_value_is_cut_and_marked(tmp_path: Path, kind: str) -> None:
    text = "lake " * 400 + "\nSteps: 30, Sampler: Euler"
    result = read(write_png(tmp_path / "p.png", {"parameters": text}), kind)
    (declaration,) = result.ai_declarations
    assert declaration.value.text == text[:MAX_VALUE_CHARS]
    assert result.truncated


def test_software_and_creator_tool_are_reported_not_declared(tmp_path: Path) -> None:
    xmp = AI_XMP.replace(
        "<Iptc4xmpExt:DigitalSourceType>http://cv.iptc.org/newscodes/digitalsourcetype/"
        "trainedAlgorithmicMedia</Iptc4xmpExt:DigitalSourceType>",
        "",
    ).replace(
        'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"',
        'xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:CreatorTool="Some AI Generator 2.0"',
    )
    path = write_png(
        tmp_path / "t.png", {"Software": "Image Generator"}, itxt={"XML:com.adobe.xmp": xmp}
    )
    result = read(path, "pillow")
    assert result.capture.creator_tool is not None
    assert result.capture.creator_tool.text == "Some AI Generator 2.0"
    assert result.ai_declarations == []


# --- AC4: every string is pattern-checked or untrusted; limits ---------------------------------

NOTES = set(get_args(MetadataNote))
RULES = {"xmp-digital-source-type", "png-parameters", "png-prompt-workflow"}


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_every_string_from_the_file_is_untrusted_or_pattern_checked(
    media: MediaFixtures, files: dict[str, Path], kind: str
) -> None:
    for path in (media.camera, media.ai_tagged, files["comfy"], files["capture_xmp"]):
        result = read(path, kind)
        assert all(matches(TAG_KEY_RE, key) for key in result.tags)
        for where, value in strings_outside_untrusted(result.model_dump(mode="json")):
            leaf = where.rpartition("/")[2]
            if where.startswith("/ai_declarations/"):
                assert value in RULES if leaf == "rule" else matches(TAG_KEY_RE, value), where
            elif where.startswith("/notes/"):
                assert value in NOTES, where
            elif leaf == "datetime_original":
                assert matches(EXIF_DATETIME_RE, value)
            elif leaf == "offset_time_original":
                assert matches(OFFSET_RE, value)
            else:
                assert where in {"/extractor", "/exiftool_version"}, (where, value)


def test_patterns_match_whole_strings_only() -> None:
    assert matches(OFFSET_RE, "+01:00")
    assert not matches(OFFSET_RE, "+01:00\n")
    assert not matches(OFFSET_RE, "+01:00\nX")
    assert matches(EXIF_DATETIME_RE, "2024:05:17 14:32:10")
    assert not matches(EXIF_DATETIME_RE, "2024:05:17 14:32:10\n")
    assert not matches(EXIF_DATETIME_RE, "\uff12\uff10\uff12\uff14:05:17 14:32:10")  # fullwidth
    assert matches(TAG_KEY_RE, "XMP-iptcExt:DigitalSourceType")
    for bad in ("PNG:Bad Key", "PNG:Bad\nKey", "NoGroup", "PNG:", ":Name", "A:" + "x" * 129):
        assert not matches(TAG_KEY_RE, bad), bad
    assert not matches(TAG_KEY_RE, 3)


def test_bounded_text_cuts_and_replaces_undecodable_characters() -> None:
    whole = bounded_text("abc", 3)
    assert whole.text.text == "abc"
    assert not whole.cut
    cut = bounded_text("abcd", 3)
    assert cut.text.text == "abc"
    assert cut.cut
    assert cut.text.untrusted
    assert bounded_text("a\udcff", 5).text.text == "a?"
    with pytest.raises(ValueError, match="at least 1"):
        bounded_text("a", 0)


def exiftool_json(tags: Mapping[str, object]) -> str:
    return json.dumps([{"SourceFile": "/x/input/a.jpg", "ExifTool:ExifToolVersion": 13.0, **tags}])


def test_bad_keys_and_values_from_exiftool_are_dropped_and_counted(tmp_path: Path) -> None:
    tags = {
        "PNG:Bad Key": "x",
        "PNG:Bad\nKey": "x",
        "XMP-x:Ok": "fine",
        "ExifIFD:OffsetTimeOriginal": "+01:00\nX",
        "ExifIFD:DateTimeOriginal": "2024:13:40 25:61:00",  # right form, not a date
        "GPS:GPSLatitude": 46.2,  # no reference: refused
        "PNG:Nested": {"a": 1},
        "System:FileName": "a.jpg",
        "File:Thumbnail": "(Binary data 512 bytes, use -b option to extract)",
    }
    exe = stub_printing(tmp_path, "13.00", exiftool_json(tags))
    result = read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)
    assert result.extractor == "exiftool"
    assert result.exiftool_version == "13.00"
    assert set(result.tags) == {
        "ExifIFD:DateTimeOriginal",
        "ExifIFD:OffsetTimeOriginal",
        "GPS:GPSLatitude",
        "XMP-x:Ok",
    }
    assert result.capture.offset_time_original is None
    assert result.capture.datetime_original is None
    assert result.capture.gps_lat is None
    assert result.dropped == 6  # two keys, one nested value, offset, date, latitude


def test_values_are_cut_at_1000_characters_and_marked(tmp_path: Path) -> None:
    exe = stub_printing(tmp_path, "13.00", exiftool_json({"IFD0:Make": "M" * 1500}))
    result = read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)
    make = result.tags["IFD0:Make"]
    assert not isinstance(make, int | float | bool)
    assert make is not None
    assert len(make.text) == MAX_VALUE_CHARS
    assert result.capture.make == make
    assert result.truncated


def test_more_than_2000_tags_are_cut_in_key_order_and_marked(tmp_path: Path) -> None:
    tags = {f"XMP-x:T{i:05d}": i for i in range(MAX_TAGS + 5, 0, -1)}
    exe = stub_printing(tmp_path, "13.00", exiftool_json(tags))
    result = read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)
    assert list(result.tags) == sorted(tags)[:MAX_TAGS]
    assert result.truncated
    assert result.dropped == 0


def test_list_numbers_and_odd_json_values_from_exiftool(tmp_path: Path) -> None:
    digits = "1" * 5000  # beyond Python's int digit limit: kept as text, not a crash
    raw = (
        '[{"SourceFile": "a", "QuickTime:CompatibleBrands": ["isom", "avc1"], '
        f'"PNG:Comment": {digits}, "XMP-x:Big": 1e999, "XMP-x:NaN": NaN, "XMP-x:Flag": true, '
        '"XMP-x:Num": 3, "XMP-x:Num": 4, "XMP-x:F": 2.5, "XMP-x:Null": null}]'
    )
    exe = stub_printing(tmp_path, "13.00", raw)
    result = read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)
    tags = result.tags
    brands = tags["QuickTime:CompatibleBrands"]
    assert brands is not None
    assert not isinstance(brands, int | float | bool)
    assert brands.text == "isom, avc1"
    comment = tags["PNG:Comment"]
    assert comment is not None
    assert not isinstance(comment, int | float | bool)
    assert comment.text == digits[:MAX_VALUE_CHARS]
    for key, text in (("XMP-x:Big", "1e999"), ("XMP-x:NaN", "NaN")):
        value = tags[key]
        assert value is not None
        assert not isinstance(value, int | float | bool)
        assert value.text == text
    assert tags["XMP-x:Flag"] is True
    assert tags["XMP-x:Num"] == 3  # first of duplicate keys
    assert tags["XMP-x:F"] == 2.5
    assert tags["XMP-x:Null"] is None
    MetadataResult.model_validate_json(result.model_dump_json())


def test_gps_references_give_signed_coordinates_and_altitude(tmp_path: Path) -> None:
    tags = {
        "GPS:GPSLatitude": 33.5,
        "GPS:GPSLatitudeRef": "S",
        "GPS:GPSLongitude": 70.25,
        "GPS:GPSLongitudeRef": "W",
        "GPS:GPSAltitude": 12.5,
        "GPS:GPSAltitudeRef": 1,
    }
    exe = stub_printing(tmp_path, "13.00", exiftool_json(tags))
    capture = read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe).capture
    assert (capture.gps_lat, capture.gps_lon, capture.gps_alt_m) == (-33.5, -70.25, -12.5)


def test_out_of_range_gps_is_dropped(tmp_path: Path) -> None:
    tags = {"GPS:GPSLatitude": 95.0, "GPS:GPSLatitudeRef": "N", "GPS:GPSAltitude": "high"}
    exe = stub_printing(tmp_path, "13.00", exiftool_json(tags))
    result = read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)
    assert result.capture.gps_lat is None
    assert result.capture.gps_alt_m is None
    assert result.dropped == 2


def test_model_refuses_values_beyond_the_limits() -> None:
    base: dict[str, object] = {
        "extractor": "pillow",
        "exiftool_version": None,
        "capture": {},
        "xmp_digital_source_types": [],
        "ai_declarations": [],
        "tags": {},
        "truncated": False,
        "dropped": 0,
        "notes": [],
    }
    MetadataResult.model_validate(base)
    long_text = {"text": "x" * (MAX_VALUE_CHARS + 1), "untrusted": True}
    for bad in (
        {"tags": {"PNG:Bad Key": 1}},
        {"tags": {"PNG:A": long_text}},
        {"tags": {"PNG:A": "plain string"}},
        {"tags": {"PNG:A": float("nan")}},
        {"capture": {"offset_time_original": "+01:00\nX"}},
        {"notes": ["text the file chose"]},
        {"capture": {"gps_lat": 91.0}},
        {"xmp_digital_source_types": [{"text": "x", "untrusted": True}] * 17},
        {
            "ai_declarations": [
                {
                    "rule": "software-name",
                    "field": "IFD0:Software",
                    "value": {"text": "x", "untrusted": True},
                }
            ]
        },
    ):
        with pytest.raises(ValidationError):
            MetadataResult.model_validate({**base, **bad})


# --- AC5: exiftool missing, too old, hanging, broken ---------------------------------------------


def test_without_exiftool_pillow_reads_the_file(media: MediaFixtures) -> None:
    result = read_metadata(media.camera, exiftool=None)
    assert result.extractor == "pillow"
    assert result.exiftool_version is None


def test_old_exiftool_is_refused_with_exit_3_and_the_install_hint(tmp_path: Path) -> None:
    exe = stub_printing(tmp_path, "12.30", exiftool_json({}))
    with pytest.raises(UnavailableError) as caught:
        read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)
    assert caught.value.code == ExitCode.UNAVAILABLE
    assert "12.30" in caught.value.message
    assert "12.38" in caught.value.message
    assert caught.value.hint is not None
    assert "exiftool" in caught.value.hint


def test_version_comparison_is_decimal(tmp_path: Path) -> None:
    # exiftool versions are decimal numbers: 12.4 is 12.40, newer than 12.38.
    exe = stub_printing(tmp_path, "12.4", exiftool_json({}))
    assert read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe).exiftool_version == "12.4"


@pytest.mark.parametrize("version", ["", "twelve", "12.76.1", "12.76\nextra"])
def test_unparsable_version_is_exit_3(tmp_path: Path, version: str) -> None:
    exe = stub_printing(tmp_path, version, exiftool_json({}))
    with pytest.raises(UnavailableError):
        read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)


def test_hanging_exiftool_is_exit_3(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(metadata, "EXIFTOOL_TIMEOUT_S", 0.5)
    exe = make_stub(
        tmp_path,
        "import sys, time\n"
        "if sys.argv[1:] == ['-ver']:\n    print('13.00')\n    sys.exit(0)\n"
        "time.sleep(30)\n",
    )
    with pytest.raises(UnavailableError, match="timed out"):
        read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)


@pytest.mark.parametrize(
    ("output", "exit_code"),
    [("this is not JSON", 0), ("[]", 0), ('{"SourceFile": "a"}', 0), (exiftool_json({}), 1)],
)
def test_non_json_or_failing_exiftool_is_exit_3(
    tmp_path: Path, output: str, exit_code: int
) -> None:
    exe = stub_printing(tmp_path, "13.00", output, exit_code)
    with pytest.raises(UnavailableError):
        read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)


def test_exiftool_error_on_a_broken_file_is_a_note_not_exit_3(tmp_path: Path) -> None:
    output = exiftool_json({"ExifTool:Error": "File format error", "File:FileType": "GIF"})
    exe = stub_printing(tmp_path, "13.00", output, exit_code=1)
    result = read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)
    assert result.notes == ["exiftool reported an error reading the file; tags may be incomplete"]
    assert set(result.tags) == {"File:FileType"}


def test_exiftool_warning_is_a_note(tmp_path: Path) -> None:
    exe = stub_printing(tmp_path, "13.00", exiftool_json({"ExifTool:Warning": "odd"}))
    result = read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)
    assert result.notes == ["exiftool reported a warning reading the file"]


@needs_exiftool
@pytest.mark.parametrize("content", [b"", b"GIF89a\x00\x00\x00", b"II*\x00\xff\xff\xff\x7f"])
def test_real_exiftool_on_a_broken_file_gives_a_result(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "broken.bin"
    path.write_bytes(content)
    result = read(path, "exiftool")
    assert "exiftool reported an error reading the file; tags may be incomplete" in result.notes


def test_oversized_exiftool_output_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(metadata, "EXIFTOOL_MAX_OUTPUT_BYTES", 1000)
    exe = stub_printing(tmp_path, "13.00", exiftool_json({"PNG:A": "x" * 5000}))
    with pytest.raises(RefusedError):
        read_metadata(tmp_path / "stub_exiftool.py", exiftool=exe)


def test_missing_exiftool_program_is_exit_3(tmp_path: Path) -> None:
    path = write_png(tmp_path / "a.png", {})
    with pytest.raises(UnavailableError):
        read_metadata(path, exiftool=str(tmp_path / "no-such-exiftool"))


def test_missing_file_is_exit_2(tmp_path: Path) -> None:
    for exe in (None, str(tmp_path / "unused")):
        with pytest.raises(BadInputError):
            read_metadata(tmp_path / "missing.jpg", exiftool=exe)


def test_exiftool_gets_its_arguments_and_file_name_on_stdin(tmp_path: Path) -> None:
    exe = make_stub(
        tmp_path,
        "import json, sys\n"
        "if sys.argv[1:] == ['-ver']:\n    print('13.00')\n    sys.exit(0)\n"
        "lines = sys.stdin.buffer.read().decode('utf-8').splitlines()\n"
        "print(json.dumps([{'SourceFile': 'x', 'XMP-x:Argv': ' '.join(sys.argv[1:]),"
        " 'XMP-x:Stdin': '|'.join(lines)}]))\n",
    )
    path = write_png(tmp_path / "-é #1.png", {})  # leading dash; `|` is not allowed on Windows
    tags = read_metadata(path, exiftool=exe).tags
    argv, stdin = tags["XMP-x:Argv"], tags["XMP-x:Stdin"]
    assert argv is not None
    assert not isinstance(argv, int | float | bool)
    assert stdin is not None
    assert not isinstance(stdin, int | float | bool)
    assert argv.text == "-charset filename=utf8 -@ -"
    assert stdin.text == "|".join(["-j", "-G1", "-a", "-n", "--", str(path.absolute())])


@pytest.mark.skipif(sys.platform == "win32", reason="Windows file names cannot hold a newline")
def test_file_name_with_a_line_break_is_refused_for_exiftool(tmp_path: Path) -> None:
    path = write_png(tmp_path / "a\nb.png", {})
    with pytest.raises(BadInputError, match="line break"):
        read_metadata(path, exiftool=stub_printing(tmp_path, "13.00", exiftool_json({})))
    assert read_metadata(path, exiftool=None).extractor == "pillow"


@needs_exiftool
def test_real_exiftool_meets_the_minimum_version() -> None:
    version = metadata.exiftool_version(need_tool("exiftool"))
    assert float(version) >= float(metadata.EXIFTOOL_MIN_VERSION)


# --- AC6: XMP with entities, oversized or malformed is not parsed (Pillow) ---------------------


@pytest.mark.parametrize(
    ("packet", "note"),
    [
        (ENTITY_XMP, "XMP packet with a DTD or entity declaration not parsed"),
        ("<x:xmpmeta", "XMP packet is not well-formed XML; not parsed"),
        (AI_XMP + " " * (1024 * 1024), "XMP packet larger than 1 MiB not parsed"),
    ],
    # Short IDs: Windows refuses an environment variable (PYTEST_CURRENT_TEST) above 32767
    # characters, which a 1 MiB packet in the ID would exceed.
    ids=["entity", "malformed", "oversized"],
)
def test_unsafe_or_broken_xmp_is_skipped_with_a_note(
    tmp_path: Path, packet: str, note: str
) -> None:
    path = write_png(tmp_path / "x.png", {}, itxt={"XML:com.adobe.xmp": packet})
    result = read_metadata(path, exiftool=None)
    assert result.notes == [note]
    assert result.ai_declarations == []
    assert result.xmp_digital_source_types == []


def jpeg_with_xmp(path: Path, packet: bytes) -> Path:
    Image.new("RGB", (16, 12), (10, 20, 30)).save(path, "JPEG", xmp=packet)
    return path


def test_utf16_xmp_cannot_hide_an_entity_declaration(tmp_path: Path) -> None:
    packet = b"\xfe\xff" + ENTITY_XMP.encode("utf-16-be")
    result = read_metadata(jpeg_with_xmp(tmp_path / "x.jpg", packet), exiftool=None)
    assert result.notes == ["XMP packet with a DTD or entity declaration not parsed"]
    assert result.ai_declarations == []


def test_utf16_xmp_without_declarations_is_read(tmp_path: Path) -> None:
    packet = b"\xff\xfe" + AI_XMP.encode("utf-16-le")
    result = read_metadata(jpeg_with_xmp(tmp_path / "x.jpg", packet), exiftool=None)
    assert rules_of(result) == {"xmp-digital-source-type"}


@pytest.mark.parametrize(
    "encoding", ["x-nonexistent", "rot13", "base64", "shift_jis", "utf-32", "utf-7", "idna"]
)
def test_xmp_declaring_an_odd_encoding_does_not_crash(tmp_path: Path, encoding: str) -> None:
    packet = f'<?xml version="1.0" encoding="{encoding}"?>\n{AI_XMP}'.encode()
    result = read_metadata(jpeg_with_xmp(tmp_path / "x.jpg", packet), exiftool=None)
    assert result.notes in ([], ["XMP packet is not well-formed XML; not parsed"])


def test_xmp_that_is_not_utf8_is_skipped_with_a_note(tmp_path: Path) -> None:
    packet = AI_XMP.replace("\ufeff", "").replace('rdf:about=""', 'rdf:about="caf\xe9"')
    packet_bytes = packet.encode("latin-1")
    result = read_metadata(jpeg_with_xmp(tmp_path / "x.jpg", packet_bytes), exiftool=None)
    assert result.notes == ["XMP packet is not UTF-8 or UTF-16 text; not parsed"]


def test_xmp_rdf_resource_and_bag_values_are_read(tmp_path: Path) -> None:
    xmp = AI_XMP.replace(
        "<Iptc4xmpExt:DigitalSourceType>http://cv.iptc.org/newscodes/digitalsourcetype/"
        "trainedAlgorithmicMedia</Iptc4xmpExt:DigitalSourceType>",
        '<Iptc4xmpExt:DigitalSourceType rdf:resource="http://cv.iptc.org/newscodes/'
        'digitalsourcetype/trainedAlgorithmicMedia"/>'
        '<dc:subject xmlns:dc="http://purl.org/dc/elements/1.1/"><rdf:Bag>'
        "<rdf:li>lake</rdf:li><rdf:li>sunset</rdf:li></rdf:Bag></dc:subject>",
    )
    path = write_png(tmp_path / "x.png", {}, itxt={"XML:com.adobe.xmp": xmp})
    result = read_metadata(path, exiftool=None)
    assert rules_of(result) == {"xmp-digital-source-type"}
    subject = result.tags["XMP-dc:Subject"]
    assert subject is not None
    assert not isinstance(subject, int | float | bool)
    assert subject.text == "lake, sunset"


# --- AC7: non-ASCII file names ----------------------------------------------------------------


@needs_exiftool
def test_non_ascii_file_name_is_read_by_exiftool(files: dict[str, Path]) -> None:
    result = read(files["cafe"], "exiftool")
    assert result.capture.make is not None
    assert result.capture.make.text == EXIF_VALUES["Make"]
    assert result.capture.datetime_original == EXIF_VALUES["DateTimeOriginal"]


# --- AC8: video -------------------------------------------------------------------------------


@requires_tool("exiftool", "ffmpeg")
def test_video_has_quicktime_tags_with_exiftool_and_none_without(media: MediaFixtures) -> None:
    assert media.video is not None
    with_tool = read(media.video, "exiftool")
    assert any(key.startswith("QuickTime:") for key in with_tool.tags)
    without = read_metadata(media.video, exiftool=None)
    assert without.extractor == "none"
    assert without.tags == {}
    assert without.ai_declarations == []


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def test_truncated_png_keeps_the_text_before_the_pixels(tmp_path: Path) -> None:
    path = write_png(tmp_path / "p.png", {"parameters": "lake\nSteps: 20, Sampler: Euler"})
    data = path.read_bytes()
    path.write_bytes(data[: data.index(b"IDAT") + 20])  # pixel data cut short
    result = read_metadata(path, exiftool=None)
    assert result.extractor == "pillow"
    assert rules_of(result) == {"png-parameters"}


def test_large_png_text_is_read_without_decoding_the_pixels(tmp_path: Path) -> None:
    # 15000 x 15000 = 225 Mpx: above the decode limit, below Pillow's refusal at twice it.
    ihdr = struct.pack(">IIBBBBB", 15000, 15000, 8, 2, 0, 0, 0)
    text = b"parameters\x00lake\nSteps: 20, Sampler: Euler"
    path = tmp_path / "big.png"
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + png_chunk(b"IHDR", ihdr)
        + png_chunk(b"tEXt", text)
        + png_chunk(b"IDAT", zlib.compress(b""))
        + png_chunk(b"IEND", b"")
    )
    start = time.process_time()  # CPU time (no exiftool child here): load stretches wall time
    result = read_metadata(path, exiftool=None)
    assert time.process_time() - start < 5
    assert rules_of(result) == {"png-parameters"}


def test_png_exif_chunk_is_read_by_pillow(media: MediaFixtures, tmp_path: Path) -> None:
    with Image.open(media.camera) as img:
        exif = img.getexif()
        path = tmp_path / "exif.png"
        img.convert("RGB").resize((32, 24)).save(path, "PNG", exif=exif)
    capture = read_metadata(path, exiftool=None).capture
    assert capture.make is not None
    assert capture.make.text == EXIF_VALUES["Make"]


def test_file_pillow_cannot_open_gives_extractor_none(tmp_path: Path) -> None:
    path = tmp_path / "clip.mp4"
    path.write_bytes(b"\x00\x00\x00\x18ftypisom\x00\x00\x02\x00isomiso2" + b"\x00" * 64)
    assert read_metadata(path, exiftool=None).extractor == "none"


# --- AC9: determinism, rules file -------------------------------------------------------------


@pytest.mark.parametrize("kind", EXTRACTORS)
def test_same_file_and_tool_give_the_same_result(
    media: MediaFixtures, files: dict[str, Path], kind: str
) -> None:
    for path in (media.camera, media.ai_tagged, files["comfy"]):
        first, second = read(path, kind), read(path, kind)
        assert first == second
        assert first.model_dump_json() == second.model_dump_json()
        assert list(first.tags) == sorted(first.tags)
        assert MetadataResult.model_validate_json(first.model_dump_json()) == first


def test_exiftool_drops_the_system_groups(media: MediaFixtures) -> None:
    tags = read(media.camera, "exiftool").tags
    assert not [key for key in tags if key.split(":")[0] in {"System", "ExifTool", "SourceFile"}]


def test_rules_file_loads_and_its_hash_is_reported() -> None:
    rules = load_ai_rules().rules
    assert rules.xmp_digital_source_type.ai_generated_terms == ["trainedAlgorithmicMedia"]
    assert ai_rules_sha256() == sha256_file(metadata.RULES_PATH)
    assert metadata.RULES_PATH.is_relative_to(Path(metadata.__file__).resolve().parents[2])


def test_broken_rules_file_is_an_internal_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken = tmp_path / "ai-metadata.json"
    broken.write_text('{"schema": "irr.ai-metadata-rules/1"}', encoding="utf-8")
    monkeypatch.setattr(metadata, "RULES_PATH", broken)
    load_ai_rules.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="broken skill install"):
            load_ai_rules()
    finally:
        load_ai_rules.cache_clear()
    assert not issubclass(RuntimeError, IrrError)


# --- M3-11: QuickTime creation time (B-053), normalised XMP source types (ADR-0017 s1) --------


@pytest.mark.parametrize(
    ("raw", "expected", "dropped"),
    [
        ("2024:05:17 12:32:10", "2024-05-17T12:32:10Z", 0),
        ("0000:00:00 00:00:00", None, 0),  # the format's "not set" value
        ("2024:13:40 25:61:00", None, 1),
        (12345, None, 1),
    ],
)
def test_quicktime_create_date_is_utc_rfc3339(
    raw: object, expected: str | None, dropped: int
) -> None:
    cuts = metadata._Cuts(0)
    fields = metadata._capture({"QuickTime:CreateDate": raw}, cuts)  # type: ignore[dict-item]  # a deliberately odd value
    assert fields.quicktime_create_date == expected
    assert cuts.dropped == dropped


@requires_tool("exiftool", "ffmpeg")
def test_a_video_reads_its_quicktime_time(media: MediaFixtures, tmp_path: Path) -> None:
    """The fixture video has the "not set" value (ffmpeg writes zero times in bit-exact mode),
    so a copy with a creation time set is read."""
    assert media.video is not None
    dated = tmp_path / "dated.mp4"
    subprocess.run(  # noqa: S603 - fixed argument list
        [
            need_tool("ffmpeg"),
            *("-v", "error", "-i", str(media.video), "-c", "copy"),
            *("-metadata", "creation_time=2024-05-17T12:32:10Z", str(dated)),
        ],
        check=True,
        timeout=60,
    )
    result = read_metadata(dated, exiftool=need_tool("exiftool"))
    assert result.capture.quicktime_create_date == "2024-05-17T12:32:10Z"
    assert (
        read_metadata(media.video, exiftool=need_tool("exiftool")).capture.quicktime_create_date
        is None
    )
    assert read_metadata(dated, exiftool=None).capture.quicktime_create_date is None


@pytest.mark.parametrize(
    "spelling",
    [
        "https://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia",
        "http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia/",
        "trainedAlgorithmicMedia",
    ],
)
def test_xmp_source_type_spellings_are_one_declaration(spelling: str) -> None:
    raw = {"XMP-iptcExt:DigitalSourceType": spelling}
    found = metadata._declarations(raw, metadata._Cuts(0))
    assert [d.rule for d in found] == ["xmp-digital-source-type"]
