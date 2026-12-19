"""Tests for the detector plugin interface of `aigen.py` (task M4-05), by acceptance criterion.

The plugins are the two fixture scripts in `tests/fixtures/detectors/`, run through manifests
that name `sys.executable` (no shebang, so the same tests run on the `windows` workflow, AC8).
Subjects are measured by the real `intake.py` before `aigen.py` runs, as in a run of the skill.
"""

import hashlib
import io
import json
import math
import sys
from pathlib import Path
from typing import Any

import aigen
import pytest
from irr_common import detectors as detectors_module
from irr_common import media as irr_media
from irr_common import tools
from irr_common.aigen_model import DETECTORS_SCHEMA, DetectorPlugin, DetectorsResult
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    DetectorRuleError,
    EvidenceSpec,
    OriginRuleError,
    add_evidence,
)
from irr_common.board_model import Evidence
from irr_common.board_rules import derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.rundir import RunDir
from PIL import Image

from tests.fixtures import detectors as plugins
from tests.test_aigen import cli, make_run, save_png
from tests.watermark_encoder import seeded_picture

SHA8 = 8


def subject_png(tmp_path: Path, name: str = "flood.png") -> Path:
    return save_png(seeded_picture(3, 256, 192), tmp_path / "src" / name)


def subject_with_metadata(tmp_path: Path) -> Path:
    """A JPEG carrying EXIF (camera and GPS fields), an ICC profile and an XMP packet."""
    path = tmp_path / "src" / "camera.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.fromarray(seeded_picture(4, 256, 192), "RGB")
    exif = Image.Exif()
    exif[0x010F] = "ExampleCam"  # Make
    exif[0x0110] = "Model 1"  # Model
    icc = b"\x00" * 128 + b"fake-icc-profile"
    xmp = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF/></x:xmpmeta>'
    image.save(path, "JPEG", quality=92, exif=exif, icc_profile=icc, xmp=xmp)
    with Image.open(path) as check:
        assert check.getexif()
        assert "icc_profile" in check.info
        assert "xmp" in check.info
    return path


@pytest.fixture
def run(tmp_path: Path, capsys: Any) -> RunDir:
    return make_run(tmp_path, subject_png(tmp_path), capsys)


def run_aigen(run: RunDir, capsys: Any, *extra: str) -> tuple[int, str, str]:
    return cli(aigen.main, ["--run", str(run.path), *extra], capsys)


def detector_args(*manifests: Path) -> list[str]:
    return [arg for path in manifests for arg in ("--detector", str(path))]


def detectors_record(run: RunDir) -> Path:
    [path] = sorted((run.path / "aigen").glob("detectors-*.json"))
    return path


def result_of(path: Path) -> DetectorsResult:
    return DetectorsResult.model_validate(json.loads(path.read_text("utf-8"))["result"])


def forbid_processes(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"a process was started: {args}")

    monkeypatch.setattr(tools, "run_tool", fail)
    monkeypatch.setattr(detectors_module, "run_tool", fail)


# --- AC1: off by default ---------------------------------------------------------------------


def test_without_detector_no_plugin_runs_and_no_record_is_written(
    run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    forbid_processes(monkeypatch)
    code, out, err = run_aigen(run, capsys)
    assert code == 0, err
    assert not list((run.path / "aigen").glob("detectors-*"))
    assert not (run.path / "aigen" / "plugin-input").exists()
    assert not [
        line for line in out.splitlines() if line.startswith(("detector", "note: a plugin"))
    ]


# --- AC2: a plugin's score -------------------------------------------------------------------


def test_fixed_score_gives_ok_its_score_and_an_untrusted_label(tmp_path: Path, capsys: Any) -> None:
    run = make_run(tmp_path, subject_with_metadata(tmp_path), capsys)
    manifest = plugins.fixed_score(tmp_path / "plugins")
    code, out, err = run_aigen(run, capsys, *detector_args(manifest))
    assert code == 0, err
    path = detectors_record(run)
    doc = json.loads(path.read_text("utf-8"))
    assert doc["schema"] == DETECTORS_SCHEMA == "irr.detectors/1"
    result = result_of(path)
    subject = result.subject
    assert path.name == f"detectors-{subject.sha256[:SHA8]}.json"
    [picture] = result.pictures
    assert (picture.path, picture.sha256, picture.keyframe) == (subject.path, subject.sha256, None)
    [found] = picture.detectors
    manifest_sha = hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert (found.name, found.family, found.status, found.reason) == (
        "example-detector", "ai-detector:example-detector", "ok", None)  # fmt: skip
    assert found.score == 0.87
    assert (found.manifest_sha256, found.plugin_version, found.network) == (
        manifest_sha, "1.0.0", False)  # fmt: skip
    assert found.model_sha256 is None
    raw = doc["result"]["pictures"][0]["detectors"][0]
    assert raw["label"] == {"text": "likely-ai", "untrusted": True}
    assert raw["reported_version"] == {"text": "fixed-1.0", "untrusted": True}
    # The input copy: a PNG under aigen/plugin-input/, named by the picture's sha8, recorded.
    assert found.input.path == f"aigen/plugin-input/{subject.sha256[:SHA8]}.png"
    copy = run.path / found.input.path
    data = copy.read_bytes()
    assert hashlib.sha256(data).hexdigest() == found.input.sha256
    for chunk in (b"eXIf", b"iCCP", b"iTXt", b"tEXt", b"zTXt", b"ExampleCam", b"xmpmeta"):
        assert chunk not in data
    with Image.open(copy) as png:
        assert png.format == "PNG"
        assert not png.getexif()
        assert not {"exif", "icc_profile", "xmp", "XML:com.adobe.xmp"} & set(png.info)
        with Image.open(run.path / subject.path) as original:
            assert png.size == original.size
            assert png.convert("RGB").tobytes() == original.convert("RGB").tobytes()
    # The summary names the detectors record on the line before `-> <aigen record>`.
    lines = out.rstrip().splitlines()
    assert lines[-1].startswith("-> ")
    assert "/aigen/aigen-" in lines[-1]
    assert lines[-2].endswith(run.relative(path))
    assert any("example-detector ok 0.87" in line for line in lines)


def test_the_record_lists_its_inputs_and_params(tmp_path: Path, run: RunDir, capsys: Any) -> None:
    first = plugins.fixed_score(tmp_path / "plugins", "one")
    second = plugins.fixed_score(tmp_path / "plugins", "two", "--score", "0.25")
    code, _, err = run_aigen(run, capsys, *detector_args(first, second))
    assert code == 0, err
    doc = json.loads(detectors_record(run).read_text("utf-8"))
    paths = [ref["path"] for ref in doc["inputs"]]
    copies = [
        f"aigen/plugin-input/manifest-{hashlib.sha256(m.read_bytes()).hexdigest()[:SHA8]}.json"
        for m in (first, second)
    ]
    assert paths == ["input/flood.png", "intake/intake.json", *copies]
    for ref, manifest in zip(doc["inputs"][2:], (first, second), strict=True):
        assert (run.path / ref["path"]).read_bytes() == manifest.read_bytes()
        assert ref["sha256"] == hashlib.sha256(manifest.read_bytes()).hexdigest()
    assert doc["params"] == {"detectors": copies, "file": "input/flood.png"}
    names = [d.name for d in result_of(detectors_record(run)).pictures[0].detectors]
    assert names == ["one", "two"]
    assert str(tmp_path) not in json.dumps(doc)  # no path outside the run is recorded


def test_two_runs_give_the_same_record(tmp_path: Path, run: RunDir, capsys: Any) -> None:
    manifest = plugins.fixed_score(tmp_path / "plugins")
    run_aigen(run, capsys, *detector_args(manifest))
    first = json.loads(detectors_record(run).read_text("utf-8"))
    run_aigen(run, capsys, *detector_args(manifest))
    second = json.loads(detectors_record(run).read_text("utf-8"))
    assert (first["result"], first["inputs"]) == (second["result"], second["inputs"])


def test_out_names_the_aigen_record_only(tmp_path: Path, run: RunDir, capsys: Any) -> None:
    manifest = plugins.fixed_score(tmp_path / "plugins")
    code, out, err = run_aigen(run, capsys, "--out", "notes/w.json", *detector_args(manifest))
    assert code == 0, err
    assert (run.path / "notes/w.json").is_file()
    assert detectors_record(run).parent == run.path / "aigen"
    assert out.rstrip().splitlines()[-1].endswith("notes/w.json")


def test_out_may_not_name_the_detectors_record(run: RunDir, capsys: Any) -> None:
    sha8 = load_board(run).subject_files[0].sha256[:SHA8]
    code, _, _ = run_aigen(run, capsys, "--out", f"aigen/detectors-{sha8}.json")
    assert code == 4


def test_a_video_runs_each_plugin_on_each_keyframe(tmp_path: Path, capsys: Any, media: Any) -> None:
    if media.video is None:
        pytest.skip("ffmpeg is not installed")
    run = make_run(tmp_path, media.video, capsys)
    manifest = plugins.fixed_score(tmp_path / "plugins")
    code, _, err = run_aigen(run, capsys, *detector_args(manifest))
    assert code == 0, err
    doc = json.loads(detectors_record(run).read_text("utf-8"))
    assert [ref["path"] for ref in doc["inputs"]][2].endswith("keyframes.json")
    result = result_of(detectors_record(run))
    assert len(result.pictures) >= 2
    assert [p.keyframe for p in result.pictures] == list(range(len(result.pictures)))
    for picture in result.pictures:
        [found] = picture.detectors
        assert found.status == "ok"
        assert found.input.path == f"aigen/plugin-input/{picture.sha256[:SHA8]}.png"


# --- AC3: misbehaving plugins ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "reason"),
    [
        ("text", "not one JSON object"),
        ("score-1.5", "score"),
        ("nan", "not one JSON object"),
        ("two-objects", "not one JSON object"),
        ("exit-1", "exit code 1"),
        ("no-score", "score"),
        ("bool-score", "score"),
        ("long-label", "label"),
        ("extra-key", "unknown field"),
        ("array", "not one JSON object"),
        ("big", "more than 65536 bytes"),
        ("not-utf8", "not one JSON object"),
    ],
)
def test_bad_output_fails_with_a_reason_and_the_record_is_written(
    tmp_path: Path, run: RunDir, capsys: Any, mode: str, reason: str
) -> None:
    manifest = plugins.bad_output(tmp_path / "plugins", mode)
    code, out, err = run_aigen(run, capsys, *detector_args(manifest))
    assert code == 0, err
    [found] = result_of(detectors_record(run)).pictures[0].detectors
    assert found.status == "failed"
    assert found.reason is not None
    assert reason in found.reason
    assert (found.score, found.label, found.reported_version) == (None, None, None)
    assert "bad failed" in out


@pytest.mark.slow
def test_a_timeout_fails_and_the_next_plugin_still_runs(
    tmp_path: Path, run: RunDir, capsys: Any
) -> None:
    slow = plugins.bad_output(tmp_path / "plugins", "sleep", name="slow", timeout_s=1)
    good = plugins.fixed_score(tmp_path / "plugins")
    code, _, err = run_aigen(run, capsys, *detector_args(slow, good))
    assert code == 0, err
    slow_result, good_result = result_of(detectors_record(run)).pictures[0].detectors
    assert (slow_result.status, slow_result.reason) == ("failed", "timed out after 1 s")
    assert (good_result.status, good_result.score) == ("ok", 0.87)


def test_a_command_that_cannot_start_fails(
    tmp_path: Path, run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def cannot_start(*args: Any, **kwargs: Any) -> Any:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(detectors_module, "run_tool", cannot_start)
    code, _, err = run_aigen(run, capsys, *detector_args(plugins.fixed_score(tmp_path / "p")))
    assert code == 0, err
    [found] = result_of(detectors_record(run)).pictures[0].detectors
    assert (found.status, found.reason) == ("failed", "could not start: Permission denied")


@pytest.mark.parametrize(
    ("stdout", "expected"),
    [
        (b'{"score": 0}\n', ("ok", 0.0)),
        (b'{"score": 1}', ("ok", 1.0)),
        (b'  {"score": 0.5}  \r\n', ("ok", 0.5)),
        (b'{"score": -0.01}', ("failed", None)),
        (b'{"score": "0.5"}', ("failed", None)),
        (b'{"score": 1e999}', ("failed", None)),
        (b'{"score": 0.5, "score": 0.6}', ("failed", None)),
        (b'{"score": 0.5, "label": 3}', ("failed", None)),
        (b'{"score": 0.5, "version": ["1"]}', ("failed", None)),
        (b"\xef\xbb\xbf" + b'{"score": 0.5}', ("failed", None)),
        (b"", ("failed", None)),
        (b"[" * 5000 + b"]" * 5000, ("failed", None)),
    ],
)
def test_parse_output(stdout: bytes, expected: tuple[str, float | None]) -> None:
    parsed = detectors_module.parse_output(stdout)
    assert (parsed.status, parsed.score) == expected
    assert (parsed.reason is None) == (expected[0] == "ok")


def test_a_label_is_stripped_of_hidden_characters() -> None:
    parsed = detectors_module.parse_output('{"score": 0.5, "label": "a​i\\u0007"}'.encode())
    assert parsed.label is not None
    assert parsed.label.text == "ai"


# --- AC4: local plugins only -----------------------------------------------------------------


def test_network_true_is_exit_2_and_nothing_runs(
    tmp_path: Path, run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    forbid_processes(monkeypatch)
    manifest = plugins.manifest(tmp_path / "p", "online", ["x.py", "{image}"], network=True)
    code, _, err = run_aigen(run, capsys, *detector_args(manifest))
    assert code == 2
    assert "network" in err
    assert not (run.path / "aigen").exists()


def test_allow_upload_is_an_unknown_argument(run: RunDir, capsys: Any) -> None:
    code, _, err = run_aigen(run, capsys, "--allow-upload")
    assert code == 2
    assert "--allow-upload" in err


# --- AC5: manifest errors --------------------------------------------------------------------


def write_manifest(directory: Path, data: Any, name: str = "m.json") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


GOOD = plugins.manifest_data("good", [str(plugins.FIXED_SCORE), "{image}"])


@pytest.mark.parametrize(
    "changes",
    [
        {"argv": [sys.executable, str(plugins.FIXED_SCORE)]},  # no {image}
        {"argv": [sys.executable, "{image}", "{image}"]},  # two placeholders
        {"argv": [sys.executable, "--in={image}"]},  # not a whole element
        {"argv": [sys.executable, "--in={image}", "{image}"]},
        {"argv": ["{image}"]},  # the program cannot be the image
        {"argv": []},
        {"argv": [sys.executable, "", "{image}"]},
        {"argv": [sys.executable, "a\x00b", "{image}"]},
        {"argv": "python run.py {image}"},
        {"name": "Example"},
        {"name": "a_b"},
        {"name": "a" * 41},
        {"name": "-a"},
        {"name": ""},
        {"timeout_s": 0},
        {"timeout_s": 601},
        {"timeout_s": 1.5},
        {"timeout_s": True},
        {"network": None},  # required
        {"network": 0},
        {"comment": "unknown field"},
        {"schema": "irr.detector-plugin/2"},
        {"version": ""},
        {"version": "1.0 beta"},
        {"model_sha256": "abc"},
    ],
)
def test_an_invalid_manifest_is_exit_2(
    tmp_path: Path, run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch, changes: Any
) -> None:
    forbid_processes(monkeypatch)
    data = {**GOOD, **changes}
    data = {key: value for key, value in data.items() if value is not None}
    code, _, err = run_aigen(run, capsys, *detector_args(write_manifest(tmp_path / "p", data)))
    assert code == 2, err
    assert not (run.path / "aigen").exists()


@pytest.mark.parametrize(
    "content",
    [
        b"not json",
        b'{"schema": "irr.detector-plugin/1", "schema": "irr.detector-plugin/1"}',
        b"\xff\xfe",
        b"[]",
    ],
)
def test_an_unreadable_manifest_is_exit_2(
    tmp_path: Path, run: RunDir, capsys: Any, content: bytes
) -> None:
    path = tmp_path / "m.json"
    path.write_bytes(content)
    code, _, _ = run_aigen(run, capsys, *detector_args(path))
    assert code == 2


def test_a_manifest_over_64_kib_is_exit_2(tmp_path: Path, run: RunDir, capsys: Any) -> None:
    data = {**GOOD, "argv": [sys.executable, str(plugins.FIXED_SCORE), "{image}"]}
    text = json.dumps(data)
    path = tmp_path / "big.json"
    path.write_text(text[:-1] + " " * (64 * 1024) + "}", encoding="utf-8")
    json.loads(path.read_text("utf-8"))  # still valid JSON
    code, _, err = run_aigen(run, capsys, *detector_args(path))
    assert code == 2
    assert "64 KiB" in err


def test_a_missing_manifest_is_exit_2(tmp_path: Path, run: RunDir, capsys: Any) -> None:
    code, _, _ = run_aigen(run, capsys, *detector_args(tmp_path / "none.json"))
    assert code == 2


def test_two_manifests_with_one_name_are_exit_2(
    tmp_path: Path, run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    forbid_processes(monkeypatch)
    first = plugins.fixed_score(tmp_path / "a")
    second = plugins.fixed_score(tmp_path / "b")
    code, _, err = run_aigen(run, capsys, *detector_args(first, second))
    assert code == 2
    assert "example-detector" in err


def test_more_than_eight_detectors_are_exit_2(tmp_path: Path, run: RunDir, capsys: Any) -> None:
    manifests = [plugins.fixed_score(tmp_path / "p", f"d{n}") for n in range(9)]
    code, _, _ = run_aigen(run, capsys, *detector_args(*manifests))
    assert code == 2


@pytest.mark.parametrize("program", ["irr-no-such-detector-program", "/no/such/dir/detector"])
def test_a_command_not_found_is_exit_3(
    tmp_path: Path, run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch, program: str
) -> None:
    forbid_processes(monkeypatch)
    data = {**GOOD, "argv": [program, "{image}"]}
    code, _, err = run_aigen(run, capsys, *detector_args(write_manifest(tmp_path / "p", data)))
    assert code == 3
    assert program in err
    assert not (run.path / "aigen").exists()


def test_the_manifest_model_reports_its_family() -> None:
    plugin = DetectorPlugin.model_validate(GOOD)
    assert plugin.family == "ai-detector:good"
    assert plugin.argv[-1] == "{image}"


def test_load_manifest_raises_bad_input(tmp_path: Path) -> None:
    with pytest.raises(BadInputError):
        detectors_module.load_manifest(write_manifest(tmp_path, {**GOOD, "network": True}))


# --- irr_media.png_without_metadata --------------------------------------------------------------


def test_png_without_metadata_is_lossless_and_bare() -> None:
    image = Image.fromarray(seeded_picture(5, 64, 48), "RGB")
    image.info["icc_profile"] = b"profile"
    data = irr_media.png_without_metadata(image)
    with Image.open(io.BytesIO(data)) as png:
        assert png.format == "PNG"
        assert png.size == (64, 48)
        assert png.convert("RGB").tobytes() == image.tobytes()
        assert "icc_profile" not in png.info
    assert irr_media.png_without_metadata(image) == data  # deterministic


def test_png_without_metadata_composites_transparency_on_white() -> None:
    image = Image.new("RGBA", (4, 4), (10, 20, 30, 0))
    with Image.open(io.BytesIO(irr_media.png_without_metadata(image))) as png:
        assert png.mode == "RGB"
        assert png.getpixel((0, 0)) == (255, 255, 255)


# --- AC6 and AC7: on the board ---------------------------------------------------------------


def add(run: RunDir, **fields: Any) -> Evidence:
    values: dict[str, Any] = {
        "target": "H:ai_generated", "direction": "supports", "kind": "detector",
        "strength": 3.0, "why": "The plugin's score.",
    }  # fmt: skip
    values.update(fields)
    current = load_board(run)
    updated, result = add_evidence(current, run, EvidenceSpec(**values))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, **fields: Any) -> BadInputError:
    with pytest.raises(BadInputError) as exc:
        add(run, **fields)
    return exc.value


@pytest.fixture
def plugin_run(tmp_path: Path, run: RunDir, capsys: Any) -> RunDir:
    """A run whose detectors record holds three plugins' results on the subject."""
    manifests = [plugins.fixed_score(tmp_path / "p", name, "--score", "0.99")
                 for name in ("alpha", "beta", "example-detector")]  # fmt: skip
    code, _, err = run_aigen(run, capsys, *detector_args(*manifests))
    assert code == 0, err
    return run


def record(run: RunDir) -> str:
    return run.relative(detectors_record(run))


def pointer(j: int) -> str:
    return f"/result/pictures/0/detectors/{j}"


def test_a_detector_item_citing_the_result_is_accepted_with_origin_subject(
    plugin_run: RunDir,
) -> None:
    item = add(plugin_run, file=record(plugin_run), pointer=pointer(2),
               family="ai-detector:example-detector")  # fmt: skip
    assert item.origin == "subject"
    assert item.gate_tags == []  # AC7: the schema registers no predicate


@pytest.mark.parametrize("family", ["ai-detector:example-detector", "watermark"])
def test_a_computed_item_citing_the_record_is_refused(plugin_run: RunDir, family: str) -> None:
    err = refused(plugin_run, kind="computed", strength=20.0, file=record(plugin_run),
                  pointer=pointer(2), family=family)  # fmt: skip
    if family == "watermark":  # the cap bypass of the M4-00 review: refused as detector-only
        assert isinstance(err, DetectorRuleError)
        assert err.violation == "DETECTOR_ONLY"
    else:
        assert "use --kind detector" in err.message


def test_a_detector_item_of_another_family_is_refused(plugin_run: RunDir) -> None:
    refused(plugin_run, file=record(plugin_run), pointer=pointer(2), family="ela",
            target="H:manipulated")  # fmt: skip


def test_an_item_on_the_input_copy_takes_origin_subject(plugin_run: RunDir) -> None:
    [found, *_] = result_of(detectors_record(plugin_run)).pictures[0].detectors
    err = refused(plugin_run, file=found.input.path, family="ai-detector:mine",
                  origin="domain:example.org")  # fmt: skip
    assert isinstance(err, OriginRuleError)
    assert err.violation == "ORIGIN_MISMATCH"
    item = add(plugin_run, file=found.input.path, family="ai-detector:mine")
    assert item.origin == "subject"


def test_three_plugins_never_exceed_ln5_or_decide_ai_generated(plugin_run: RunDir) -> None:
    for j, name in enumerate(("alpha", "beta", "example-detector")):
        add(plugin_run, file=record(plugin_run), pointer=pointer(j), family=f"ai-detector:{name}")
    board = load_board(plugin_run)
    assert score_targets(board)["H:ai_generated"].score <= math.log(5) + 1e-12
    result, tags = check_board(board, plugin_run)
    assert not [i for i in result.issues if i.level == "violation"], result.issues
    assert derive_verdict(board, tags).verdict != "AI_GENERATED"


@pytest.mark.parametrize(
    ("target", "direction"),
    [("H:authentic", "supports"), ("H:ai_generated", "contradicts"), ("C1", "supports")],
)
def test_a_plugin_item_on_another_target_or_direction_is_refused(
    plugin_run: RunDir, target: str, direction: str
) -> None:
    err = refused(plugin_run, file=record(plugin_run), pointer=pointer(0),
                  family="ai-detector:alpha", target=target, direction=direction)  # fmt: skip
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"


@pytest.mark.parametrize("kind", ["read", "observed", "inferred"])
def test_other_kinds_citing_the_record_are_refused(plugin_run: RunDir, kind: str) -> None:
    fields: dict[str, Any] = {"kind": kind, "file": record(plugin_run), "family": None,
                              "strength": 2.0}  # fmt: skip
    if kind == "read":
        fields.update(quote="likely-ai", origin="domain:example.org")
    err = refused(plugin_run, **fields)
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_ONLY"


# --- AC8: no shebang -------------------------------------------------------------------------


def test_fixture_manifests_run_the_plugins_through_sys_executable(tmp_path: Path) -> None:
    for path in (plugins.fixed_score(tmp_path), plugins.bad_output(tmp_path, "text")):
        argv = json.loads(path.read_text("utf-8"))["argv"]
        assert argv[0] == sys.executable
        assert argv[1].endswith(".py")


# --- review follow-ups -----------------------------------------------------------------------


def test_the_plugin_copy_is_oriented_as_displayed(tmp_path: Path, capsys: Any) -> None:
    path = tmp_path / "src" / "turned.jpg"
    path.parent.mkdir(parents=True)
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation: shown turned 90 degrees clockwise
    Image.fromarray(seeded_picture(6, 256, 128), "RGB").save(path, "JPEG", exif=exif)
    run = make_run(tmp_path, path, capsys)
    code, _, err = run_aigen(run, capsys, *detector_args(plugins.fixed_score(tmp_path / "p")))
    assert code == 0, err
    [found] = result_of(detectors_record(run)).pictures[0].detectors
    with Image.open(run.path / found.input.path) as png:
        assert png.size == (128, 256)


def test_an_invalid_manifest_is_reported_before_a_missing_program(
    tmp_path: Path, run: RunDir, capsys: Any
) -> None:
    missing = write_manifest(tmp_path / "p", {**GOOD, "argv": ["irr-no-such-program", "{image}"]})
    invalid = write_manifest(tmp_path / "q", {**GOOD, "name": "Bad"})
    code, _, _ = run_aigen(run, capsys, *detector_args(missing, invalid))
    assert code == 2


def test_a_bad_manifest_is_exit_2_even_without_opencv(
    tmp_path: Path, run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "cv2", None)
    bad = write_manifest(tmp_path / "p", {**GOOD, "timeout_s": 0})
    code, _, _ = run_aigen(run, capsys, *detector_args(bad))
    assert code == 2


def test_the_summary_keeps_every_detector_line_when_it_is_long() -> None:
    watermark = [f"keyframe {n}: ..." for n in range(12)] + ["more", "a match", "note"]
    detector = [f"detector d{n} ok 0.5" for n in range(8)] + ["note", "detectors record: x"]
    lines = aigen.fit_summary(watermark, detector)
    assert len(lines) == aigen.SUMMARY_BUDGET
    assert lines[-len(detector) :] == detector
    assert lines[-len(detector) - 1] == "... (2 more watermark lines)"
    assert aigen.fit_summary(["a"], ["b"]) == ["a", "b"]
