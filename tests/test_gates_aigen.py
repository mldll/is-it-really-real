"""Tests for the `irr.aigen/1` gate predicate (task M4-04, AC6 and AC9): `WATERMARK_AI` from a
matched watermark check of the installed rule table on the subject, and nothing else.

Records are written as recorded test envelopes (`tests/gate_records.py`) whose inputs are the
board's subject, and evaluated as `board.py check` does.
"""

import hashlib
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from irr_common import aigen_model
from irr_common.aigen_model import SCHEMA, rules_sha256
from irr_common.board_gates import (
    GateEvaluation,
    declared_detector_families,
    declared_origin,
    evaluate_gate_bytes,
)
from irr_common.board_model import Evidence, GateTag
from irr_common.board_store import load_board
from irr_common.gates import aigen as gate
from irr_common.rundir import RunDir

from tests.conftest import SCRIPTS_DIR, write_test_output
from tests.gate_records import SUBJECT, evaluate, make_run

POINTER = "/result/pictures/0/watermarks/1"
NONE: frozenset[GateTag] = frozenset()


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    return make_run(tmp_path / "20260304T050607Z-0123abcd")


def check(rule: str = "sdxl-diffusers", **fields: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "rule": rule, "generator": "Stable Diffusion XL (Diffusers)", "status": "ok",
        "reason": None, "bits": 48, "decoded": "b3ec907bb19e", "bit_errors": 0,
        "max_bit_errors": 2, "order": "bgr", "matched": True,
    }  # fmt: skip
    values.update(fields)
    return values


def unmatched_flux() -> dict[str, Any]:
    return check("flux", generator="FLUX", bits=46, decoded="0123456789ab", bit_errors=20,
                 matched=False)  # fmt: skip


def picture(*checks: dict[str, Any], **fields: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "path": SUBJECT.path, "sha256": SUBJECT.sha256, "keyframe": None, "width": 384,
        "height": 384, "watermarks": list(checks) or [unmatched_flux(), check()],
    }  # fmt: skip
    values.update(fields)
    return values


def record(*pictures: dict[str, Any], **fields: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "subject": {"path": SUBJECT.path, "sha256": SUBJECT.sha256},
        "pictures": list(pictures) or [picture()],
        "tools": {"numpy": "2", "opencv": "4", "pillow": "12",
                  "watermark_rules_sha256": rules_sha256()},
    }  # fmt: skip
    values.update(fields)
    return values


def tags(run: RunDir, result: dict[str, Any], pointer: str | None = POINTER) -> frozenset[Any]:
    found = evaluate(run, SCHEMA, result, pointer=pointer, target="H:ai_generated",
                     direction="supports", family="watermark")  # fmt: skip
    assert found.warnings == (), found.warnings
    return found.tags


# --- AC6 -------------------------------------------------------------------------------------


def test_a_matched_check_is_watermark_ai(run: RunDir) -> None:
    assert tags(run, record()) == {GateTag.WATERMARK_AI}


def test_a_matched_check_in_rgb_order_is_watermark_ai(run: RunDir) -> None:
    assert tags(run, record(picture(unmatched_flux(), check(order="rgb")))) == {
        GateTag.WATERMARK_AI
    }


def keyframe_tags(run: RunDir, frame_path: str, *, listed: bool = True) -> frozenset[Any]:
    folder = f"intake/keyframes/{SUBJECT.sha256[:8]}/"
    kf_ref = write_test_output(run, folder + "keyframes.json", {"frames": []},
                               schema="irr.keyframes/1")  # fmt: skip
    rel = "out/kf.json"
    frame = picture(path=frame_path, sha256="c" * 64, keyframe=0)
    write_test_output(run, rel, record(frame), schema=SCHEMA,
                      inputs=[SUBJECT, kf_ref] if listed else [SUBJECT])  # fmt: skip
    found = evaluate_file(run, rel, POINTER)
    assert found.warnings == (), found.warnings
    return found.tags


def evaluate_file(run: RunDir, rel: str, pointer: str) -> GateEvaluation:
    data = (run.path / rel).read_bytes()
    item = Evidence.model_validate(
        {
            "id": "E1", "target": "H:ai_generated", "direction": "supports", "kind": "computed",
            "strength": 20.0, "file": rel, "file_sha256": hashlib.sha256(data).hexdigest(),
            "cited_schema": SCHEMA, "pointer": pointer, "origin": "subject",
            "family": "watermark", "why": "A watermark record.",
        }
    )  # fmt: skip
    return evaluate_gate_bytes(data, item, load_board(run), run)


def test_a_matched_check_on_a_keyframe_of_the_subject_is_watermark_ai(run: RunDir) -> None:
    path = f"intake/keyframes/{SUBJECT.sha256[:8]}/kf-0000.png"
    assert keyframe_tags(run, path) == {GateTag.WATERMARK_AI}


@pytest.mark.parametrize(
    "path",
    ["input/other.png", "intake/keyframes/00000000/kf-0000.png", "fetched/kf-0000.png",
     f"intake/keyframes/{SUBJECT.sha256[:8]}/other.png"],
)  # fmt: skip
def test_a_keyframe_label_on_another_file_is_nothing(run: RunDir, path: str) -> None:
    assert keyframe_tags(run, path) == NONE


def test_a_keyframe_without_its_keyframes_record_among_the_inputs_is_nothing(
    run: RunDir,
) -> None:
    path = f"intake/keyframes/{SUBJECT.sha256[:8]}/kf-0000.png"
    assert keyframe_tags(run, path, listed=False) == NONE


@pytest.mark.parametrize(
    "fields",
    [
        {"rule": "made-up"},
        {"max_bit_errors": 24, "bit_errors": 15, "decoded": "b3ec907bb19e"},
        {"bits": 44, "decoded": "3ec907bb19e"},
        {"decoded": "000000000000"},
        {"decoded": "b3ec907bb19f", "bit_errors": 0},
    ],
)
def test_a_check_that_disagrees_with_the_table_is_nothing(
    run: RunDir, fields: dict[str, Any]
) -> None:
    assert tags(run, record(picture(unmatched_flux(), check(**fields)))) == NONE


def test_flux_padding_bits_must_be_zero(run: RunDir) -> None:
    flux = check("flux", generator="FLUX", bits=46, decoded="2afe879cf52e", bit_errors=0,
                 max_bit_errors=2)  # fmt: skip
    assert tags(run, record(picture(flux, check())), "/result/pictures/0/watermarks/0") == {
        GateTag.WATERMARK_AI
    }
    padded = {**flux, "decoded": "eafe879cf52e"}
    assert tags(run, record(picture(padded, check())), "/result/pictures/0/watermarks/0") == NONE


def test_an_unmatched_check_is_nothing(run: RunDir) -> None:
    assert tags(run, record(), "/result/pictures/0/watermarks/0") == NONE
    near = picture(unmatched_flux(), check(bit_errors=3, matched=False))
    assert tags(run, record(near)) == NONE


def test_a_not_applicable_check_is_nothing(run: RunDir) -> None:
    small = check(status="not_applicable", reason="too small", decoded=None, bit_errors=None,
                  order=None, matched=False)  # fmt: skip
    assert tags(run, record(picture(unmatched_flux(), small))) == NONE


@pytest.mark.parametrize(
    "pointer",
    [None, "", "/result", "/result/pictures/0", "/result/pictures/0/watermarks",
     "/result/pictures/0/watermarks/1/matched", "/result/subject", "/result/tools"],
)  # fmt: skip
def test_other_pointers_are_nothing(run: RunDir, pointer: str | None) -> None:
    assert tags(run, record(), pointer) == NONE


def test_another_rules_hash_is_nothing(run: RunDir, monkeypatch: pytest.MonkeyPatch) -> None:
    other = record(tools={"numpy": "2", "opencv": "4", "pillow": "12",
                          "watermark_rules_sha256": "d" * 64})  # fmt: skip
    assert tags(run, other) == NONE
    monkeypatch.setattr(gate, "rules_sha256", lambda: "e" * 64)
    assert tags(run, record()) == NONE


def test_the_installed_hash_is_read_from_the_table_at_call_time(
    run: RunDir, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = tmp_path / "ai-watermarks.json"
    table.write_bytes(aigen_model.RULES_PATH.read_bytes() + b"\n")
    before = record()
    monkeypatch.setattr(aigen_model, "RULES_PATH", table)
    assert tags(run, before) == NONE
    assert tags(run, record()) == {GateTag.WATERMARK_AI}


@pytest.mark.parametrize(
    "broken",
    [
        {"pictures": []},
        {"tools": {"numpy": "2"}},
        {"pictures": [picture(check(status="matched"))]},
        {"pictures": [picture(check(decoded="XYZ"))]},
        {"pictures": [picture(check(order="grb"))]},
        {"subject": {"path": SUBJECT.path}},
        {"pictures": [picture(check(bit_errors=30))]},
        {"pictures": [picture(check(decoded=None, bit_errors=None, order=None))]},
        {
            "pictures": [
                picture(
                    check(
                        status="not_applicable",
                        reason="too small",
                        decoded=None,
                        bit_errors=None,
                        order=None,
                    )
                )
            ]
        },
        {"pictures": [picture(check(decoded="b3ec907bb19"))]},
        {"extra": 1},
    ],
)
def test_a_malformed_record_is_a_predicate_error(run: RunDir, broken: dict[str, Any]) -> None:
    found = evaluate(run, SCHEMA, record(**broken), pointer="/result/pictures/0/watermarks/0",
                     target="H:ai_generated", direction="supports", family="watermark")  # fmt: skip
    assert found.tags == NONE
    assert found.warnings


def test_an_index_past_the_lists_is_a_predicate_error(run: RunDir) -> None:
    found = evaluate(run, SCHEMA, record(), pointer="/result/pictures/0/watermarks/7",
                     target="H:ai_generated", direction="supports", family="watermark")  # fmt: skip
    assert found.tags == NONE
    assert found.warnings


@pytest.mark.parametrize(
    "subject",
    [
        {"path": "input/other.jpg", "sha256": SUBJECT.sha256},
        {"path": SUBJECT.path, "sha256": "f" * 64},
        {"path": "fetched/subject.jpg", "sha256": SUBJECT.sha256},
    ],
)
def test_a_record_not_naming_the_subject_is_nothing(run: RunDir, subject: dict[str, str]) -> None:
    pic = picture(path=subject["path"], sha256=subject["sha256"])
    assert tags(run, record(pic, subject=subject)) == NONE


def test_a_picture_that_is_not_the_subject_is_nothing(run: RunDir) -> None:
    other = picture(path="input/other.png", sha256="a" * 64)
    assert tags(run, record(other)) == NONE


# --- declarations ----------------------------------------------------------------------------


def test_the_schema_declares_subject_and_the_watermark_family_only() -> None:
    assert declared_origin(SCHEMA) == "subject"
    assert gate.FAMILIES == ("watermark",)
    assert declared_detector_families(SCHEMA) == frozenset()


# --- AC9: board.py loads the predicate without numpy, OpenCV or Pillow -----------------------


def test_board_loads_the_aigen_declarations_without_pixel_libraries() -> None:
    code = (
        "import sys; import board; import irr_common.gates; "
        "from irr_common.board_gates import registered_schemas; registered_schemas(); "
        "assert 'irr_common.gates.aigen' in sys.modules; "
        "print(sorted(m for m in ('cv2', 'numpy', 'PIL', 'irr_common.watermark') "
        "if m in sys.modules))"
    )
    out = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, "-c", code], cwd=SCRIPTS_DIR, capture_output=True, text=True,
        check=True, timeout=60,
    )  # fmt: skip
    assert out.stdout.strip() == "[]"
