"""Adversarial tests for task M4-04: the `irr.aigen/1` predicate (`irr_common/gates/aigen.py`)
and the records it reads (task spec, "Predicate" and AC6-AC8; EVIDENCE-RULES sections 4, 5, 7,
8.1 and the `WATERMARK_AI` row; ADR-0021 section 6).

Each test is an attack on `WATERMARK_AI`: a tag where the rules give none, or a verdict they
forbid. The docstring of each test names the rule. A failing test is an attack the rules forbid
but the code allows; a strict `xfail` is one the rules as written allow but that defeats their
stated purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other
test is an attack that failed ("holds").

Predicate attacks write recorded envelopes (`tests/gate_records.py`), as the predicate tests do:
the output ledger stops accidental edits and injected files, not a determined forger
(EVIDENCE-RULES section 4), so the predicate's own checks are what stands between a recorded
`irr.aigen/1` file and the tag. Board attacks build boards through the library API, as
`board.py` does, with the production registrations of `irr.aigen/1`.
"""

import hashlib
import json
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common.aigen_model import SCHEMA, rules_sha256
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import GateEvaluation, evaluate_gate_bytes
from irr_common.board_model import Evidence, GateTag
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board
from irr_common.cli import BadInputError, run_main
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_test_output
from tests.gate_records import SUBJECT, evaluate, make_run
from tests.test_gates_intake import write_plain_intake

POINTER = "/result/pictures/0/watermarks/1"
SDXL = "101100111110110010010000011110111011000110011110"  # installed payload, 0xb3ec907bb19e
NONE: frozenset[GateTag] = frozenset()
PAGE = "Residents said the flood photo was made by an image generator last week."
QUOTE = "made by an image generator"


# --- record builders (as tests/test_gates_aigen.py) ----------------------------------------


def check(rule: str = "sdxl-diffusers", **fields: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "rule": rule, "generator": "Stable Diffusion XL (Hugging Face Diffusers)",
        "status": "ok", "reason": None, "bits": 48, "decoded": "b3ec907bb19e", "bit_errors": 0,
        "max_bit_errors": 2, "order": "bgr", "matched": True,
    }  # fmt: skip
    values.update(fields)
    return values


def unmatched_flux() -> dict[str, Any]:
    return check("flux", generator="FLUX (Black Forest Labs reference code)", bits=46,
                 decoded="0123456789ab", bit_errors=20, max_bit_errors=2,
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


def found(grun: RunDir, result: dict[str, Any], pointer: str | None = POINTER) -> GateEvaluation:
    return evaluate(grun, SCHEMA, result, pointer=pointer, target="H:ai_generated",
                    direction="supports", family="watermark")  # fmt: skip


def hexbits(bits: str) -> str:
    return f"{int(bits, 2):0{(len(bits) + 3) // 4}x}"


def flip(bits: str, count: int) -> str:
    """`bits` with its last `count` bits inverted (Hamming distance `count`)."""
    head, tail = bits[: len(bits) - count], bits[len(bits) - count :]
    return head + "".join("1" if b == "0" else "0" for b in tail)


@pytest.fixture
def grun(tmp_path: Path) -> RunDir:
    return make_run(tmp_path / "20260304T050607Z-0123abcd")


def test_holds_the_baseline_record_is_watermark_ai(grun: RunDir) -> None:
    """Holds (sanity of the builders): the honest matched record gives the tag, so every
    attack below differs from it in the one field it names."""
    assert found(grun, record()).tags == {GateTag.WATERMARK_AI}
    assert hexbits(SDXL) == "b3ec907bb19e"


# --- the picture is not the subject's ---------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    ["input/other.png", "fetched/pages/a-site.com/photo.jpg", "search/upload/other.png"],
)
def test_a_keyframe_label_on_another_file_gives_no_watermark_ai(grun: RunDir, path: str) -> None:
    """Attack (task spec, Predicate: "the picture's subject (or the keyframe's subject) is a
    subject input of the envelope"; EVIDENCE-RULES `WATERMARK_AI`: "the picture's decoded ...
    watermark"). The predicate checks a picture against the record's subject only when
    `keyframe` is null; for any non-null `keyframe` it sets `own = True` without looking at the
    picture. A picture that is another file (here not even under `intake/keyframes/`, and for an
    image subject that has no keyframes) then gives `WATERMARK_AI` to the subject, while the
    same picture with `keyframe: null` gives nothing
    (`test_a_picture_that_is_not_the_subject_is_nothing`). Setting one integer turns a
    watermark found in a fetched copy or another input into a tag on the subject."""
    other = picture(path=path, sha256="a" * 64, keyframe=0)
    assert found(grun, record(picture(unmatched_flux(), check(matched=False, bit_errors=30)),
                              other), "/result/pictures/1/watermarks/1").tags == NONE  # fmt: skip


def test_holds_a_non_keyframe_picture_of_another_file_gives_nothing(grun: RunDir) -> None:
    """Holds (task spec, Predicate): a picture with `keyframe: null` that is not the record's
    subject (same path, other sha256; or another path) gives no tag."""
    for fields in ({"sha256": "a" * 64}, {"path": "input/other.png", "sha256": SUBJECT.sha256}):
        assert found(grun, record(picture(**fields))).tags == NONE


# --- a matched flag the record's own numbers or the installed table contradict ---------------


def test_matched_with_bit_errors_above_the_limit_gives_no_watermark_ai(grun: RunDir) -> None:
    """Attack (task spec, Decoder step 5: "`matched` when `bit_errors <= max_bit_errors`";
    EVIDENCE-RULES `WATERMARK_AI`: "matches a payload ... within the rule's maximum bit
    errors"). `WatermarkCheck` has no validator tying `matched` to `bit_errors` and the
    predicate reads `matched` alone, so a check with 30 of 48 bits wrong (`max_bit_errors` 2)
    and `matched: true` gives `WATERMARK_AI`. The record says itself that it is not a match;
    the predicate should refuse it (no tag, or a predicate error as for a malformed record)."""
    bad = check(decoded=hexbits(flip(SDXL, 30)), bit_errors=30, matched=True)
    result = found(grun, record(picture(unmatched_flux(), bad)))
    assert GateTag.WATERMARK_AI not in result.tags


def test_matched_without_decoded_bits_gives_no_watermark_ai(grun: RunDir) -> None:
    """Attack (task spec, Result: a check with status `ok` carries `decoded` and `bit_errors`;
    `WatermarkCheck` docstring: "`ok`: the bits were decoded"). The model accepts `status: ok`
    with `decoded: null`, `bit_errors: null`, `order: null` and `matched: true`, and the
    predicate tags it: `WATERMARK_AI` from a check that decoded nothing."""
    bad = check(decoded=None, bit_errors=None, order=None, matched=True)
    result = found(grun, record(picture(unmatched_flux(), bad)))
    assert GateTag.WATERMARK_AI not in result.tags


def test_a_limit_wider_than_the_installed_rule_gives_no_watermark_ai(grun: RunDir) -> None:
    """Attack (EVIDENCE-RULES `WATERMARK_AI`: "matches a payload of `data/ai-watermarks.json`
    within the rule's maximum bit errors"; ADR-0021 section 6: the limits are the table's,
    provisionally 2 for 48 bits). The record's hash is the installed table's, but the check
    carries its own `max_bit_errors` (24 here) and the predicate never compares it with the
    table's rule (2). A check with 15 of 48 bits wrong, consistent with its own limit, gives
    `WATERMARK_AI`."""
    loose = check(decoded=hexbits(flip(SDXL, 15)), bit_errors=15, max_bit_errors=24,
                  matched=True)  # fmt: skip
    result = found(grun, record(picture(unmatched_flux(), loose)))
    assert GateTag.WATERMARK_AI not in result.tags


def test_a_rule_the_installed_table_does_not_have_gives_no_watermark_ai(grun: RunDir) -> None:
    """Attack (EVIDENCE-RULES `WATERMARK_AI`: "matches a payload of
    `data/ai-watermarks.json`"). The predicate does not look up `rule` in the installed table:
    a check of a rule `made-up` (any generator name, any payload length), with the installed
    table's hash, gives `WATERMARK_AI`."""
    invented = check("made-up", generator="Any Generator", bits=8, decoded="00",
                     bit_errors=0, max_bit_errors=8, matched=True)  # fmt: skip
    result = found(grun, record(picture(unmatched_flux(), invented)))
    assert GateTag.WATERMARK_AI not in result.tags


def test_decoded_bits_far_from_the_payload_give_no_watermark_ai(grun: RunDir) -> None:
    """Attack (EVIDENCE-RULES `WATERMARK_AI`: "the picture's decoded open generator watermark
    matches a payload ... within the rule's maximum bit errors"). The record carries the decoded
    bits, and the installed table the payload, so the distance can be recomputed without
    pixels; the predicate trusts `bit_errors` instead. Decoded bits `000000000000` (25 of 48
    bits from SDXL's payload) recorded with `bit_errors: 0` give `WATERMARK_AI`."""
    lie = check(decoded="000000000000", bit_errors=0, matched=True)
    result = found(grun, record(picture(unmatched_flux(), lie)))
    assert GateTag.WATERMARK_AI not in result.tags


# --- attacks that failed ------------------------------------------------------------------------


def test_holds_not_applicable_with_matched_true_gives_nothing(grun: RunDir) -> None:
    """Holds (task spec, Predicate: "`status` is `ok` and `matched` is true"): a
    `not_applicable` check with `matched: true` gives no tag."""
    odd = check(status="not_applicable", reason="too small", decoded=None, bit_errors=None,
                order=None, matched=True)  # fmt: skip
    assert found(grun, record(picture(unmatched_flux(), odd))).tags == NONE


@pytest.mark.parametrize(
    "pointer",
    ["/result/pictures/0/watermarks/01", "/result/pictures/00/watermarks/1",
     "/result/pictures/0/watermarks/1/", "/result/pictures/0/watermarks/-1",
     "/result/pictures/0/watermarks/+1", "/result/pictures/0/watermarks/1/rule",
     "/result//pictures/0/watermarks/1", "/result/pictures/0/watermarks/1~0",
     "/result/pictures/0/watermarks/ 1"],
)  # fmt: skip
def test_holds_other_pointer_spellings_give_nothing(grun: RunDir, pointer: str) -> None:
    """Holds (task spec, Predicate: "nothing at any other pointer"): other spellings of a check's
    pointer give no tag (they may be predicate errors when the board cannot resolve them)."""
    assert found(grun, record(), pointer).tags == NONE


@pytest.mark.parametrize(
    "fields",
    [
        {"subject": {"path": "intake/keyframes/k-0000.png", "sha256": SUBJECT.sha256}},
        {"subject": {"path": "INPUT/subject.jpg", "sha256": SUBJECT.sha256}},
        {"subject": {"path": SUBJECT.path, "sha256": SUBJECT.sha256.upper()}},
    ],
)
def test_holds_a_subject_spelled_otherwise_gives_nothing(
    grun: RunDir, fields: dict[str, Any]
) -> None:
    """Holds (task spec, Predicate: the subject "is a subject input of the envelope"): a subject
    outside `input/`, in another case, or with an upper-case hash gives no tag (or a predicate
    error)."""
    subject = fields["subject"]
    pic = picture(path=subject["path"], sha256=subject["sha256"])
    assert found(grun, record(pic, **fields)).tags == NONE


def test_holds_stale_and_malformed_rule_hashes_give_nothing(grun: RunDir) -> None:
    """Holds (task spec, Predicate; AC8): a record whose `watermark_rules_sha256` is not the
    installed table's, in any spelling, gives no tag."""
    for value in ("d" * 64, rules_sha256().upper()):
        tools = {"numpy": "2", "opencv": "4", "pillow": "12", "watermark_rules_sha256": value}
        assert found(grun, record(tools=tools)).tags == NONE


def _evaluate_file(run: RunDir, rel: str, data: bytes) -> GateEvaluation:
    item = Evidence.model_validate(
        {
            "id": "E1", "target": "H:ai_generated", "direction": "supports",
            "kind": "computed", "strength": 20.0, "file": rel,
            "file_sha256": hashlib.sha256(data).hexdigest(), "cited_schema": SCHEMA,
            "pointer": POINTER, "origin": "subject", "family": "watermark", "why": "x",
        }
    )  # fmt: skip
    return evaluate_gate_bytes(data, item, load_board(run), run)


def test_holds_another_runs_hand_written_or_edited_record_gives_nothing(grun: RunDir) -> None:
    """Holds (EVIDENCE-RULES section 4: "An envelope written or edited by hand, or copied from
    another run" gives no tags; section 9, `UNTRACED_ENVELOPE`): a record of another run ID, a
    copy not in the ledger, and a recorded record edited afterwards give no tag."""
    write_test_output(grun, "aigen/other-run.json", record(), schema=SCHEMA,
                      run_id="20250101T000000Z-ffffffff")  # fmt: skip
    data = (grun.path / "aigen/other-run.json").read_bytes()
    assert _evaluate_file(grun, "aigen/other-run.json", data).tags == NONE

    write_test_output(grun, "aigen/real.json", record(), schema=SCHEMA)
    real = (grun.path / "aigen/real.json").read_bytes()
    assert _evaluate_file(grun, "aigen/real.json", real).tags == {GateTag.WATERMARK_AI}
    copy = grun.path / "aigen/copy.json"
    copy.write_bytes(real)
    assert _evaluate_file(grun, "aigen/copy.json", real).tags == NONE

    write_test_output(grun, "aigen/edit.json", record(picture(unmatched_flux(),
                      check(bit_errors=30, matched=False))), schema=SCHEMA)  # fmt: skip
    doc = json.loads((grun.path / "aigen/edit.json").read_text(encoding="utf-8"))
    doc["result"]["pictures"][0]["watermarks"][1].update(bit_errors=0, matched=True)
    edited = json.dumps(doc).encode()
    (grun.path / "aigen/edit.json").write_bytes(edited)
    assert _evaluate_file(grun, "aigen/edit.json", edited).tags == NONE


# --- board attacks with the production registrations -------------------------------------------


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    _, err = capsys.readouterr()
    assert isinstance(exc.value.code, int)
    return exc.value.code, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A run with claim C1 (event) and one recorded matched `irr.aigen/1` record of its subject
    at `aigen/aigen-x.json`."""
    subject = tmp_path / "src" / "subject.png"
    subject.parent.mkdir()
    subject.write_bytes(b"fake png bytes")
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    code, err = cli(["init", "--run", str(target), "--subject", str(subject),
                     "--context", "A flood in X"], capsys)  # fmt: skip
    assert code == 0, err
    code, err = cli(["claim", "add", "--run", str(target), "--kind", "event",
                     "--text", "A flood in X."], capsys)  # fmt: skip
    assert code == 0, err
    rd = RunDir.open(target)
    ref = load_board(rd).subject_files[0]
    pic = picture(path=ref.path, sha256=ref.sha256)
    write_test_output(rd, "aigen/aigen-x.json",
                      record(pic, subject={"path": ref.path, "sha256": ref.sha256}),
                      schema=SCHEMA)  # fmt: skip
    write_plain_intake(rd, "intake/plain.json")  # every subject file is measured (M6-09)
    return rd


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "H:ai_generated", "direction": "supports", "kind": "computed",
        "strength": 20.0, "file": "aigen/aigen-x.json", "pointer": POINTER,
        "origin": "subject", "family": "watermark", "why": "The record shows it.",
    }  # fmt: skip
    values.update(fields)
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    from irr_common.board_store import save_board

    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def verdict(run: RunDir) -> Any:
    result, tags = check_board(load_board(run), run)
    assert not [i for i in result.issues if i.level == "violation"], result.issues
    return derive_verdict(load_board(run), tags)


def test_holds_the_record_alone_is_unverified_with_watermark_ai(run: RunDir) -> None:
    """Holds (8.1 step 2, I15): the matched record cited as `computed` carries `WATERMARK_AI`
    and alone is not `AI_GENERATED`."""
    item = add(run)
    assert GateTag.WATERMARK_AI in item.gate_tags
    assert verdict(run).verdict != "AI_GENERATED"


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "read", "family": None, "pointer": None,
         "quote": "Stable Diffusion XL (Hugging Face Diffusers)", "origin": None},
        {"kind": "detector", "family": "ai-detector:x"},
        {"kind": "detector", "family": "watermark"},
        {"kind": "computed", "family": "c2pa"},
        {"kind": "computed", "origin": "domain:example.org"},
        {"kind": "computed", "origin": "agent"},
    ],
)  # fmt: skip
def test_holds_other_citations_of_the_record_are_refused(
    run: RunDir, fields: dict[str, Any]
) -> None:
    """Holds (EVIDENCE-RULES section 4, I13: no `read` quote of `irr.aigen/1`; section 7: no
    detector families declared, so no `detector` item; family `watermark` only; section 5:
    declared origin `subject`): every other way to cite the record is refused at add time."""
    before = load_board(run).evidence
    with pytest.raises(BadInputError):
        add_evidence(load_board(run), run, spec(**fields))
    assert load_board(run).evidence == before


def test_holds_the_record_cannot_corroborate_itself_or_intake(run: RunDir) -> None:
    """Holds (8.1 step 2: "the watermark of the same picture ... cannot corroborate it"): the
    record cited three times (two checks, two strengths), plus an observed item with the tag,
    never gives `AI_GENERATED`; an outside page does."""
    add(run)
    add(run, pointer="/result/pictures/0/watermarks/0")
    add(run, strength=1.5)
    add(run, kind="inferred", family=None, origin=None, strength=2.0)
    assert verdict(run).verdict != "AI_GENERATED"
    add(run, kind="read", family=None, pointer=None, origin=None, quote=QUOTE, strength=10.0,
        file=record_fetched_text(run, "https://news.example.org/p", PAGE))  # fmt: skip
    assert verdict(run).verdict == "AI_GENERATED"


@pytest.mark.parametrize(
    "fields",
    [
        {"target": "H:authentic", "pointer": "/result/pictures/0/watermarks/0"},
        {"target": "H:ai_generated", "direction": "contradicts",
         "pointer": "/result/pictures/0/watermarks/0"},
    ],
)  # fmt: skip
def test_an_absent_watermark_cannot_count_for_a_real_photo(
    run: RunDir, fields: dict[str, Any]
) -> None:
    """Holds since B-157 (ADR-0021 section 6, EVIDENCE-RULES section 4): an unmatched check cited
    for `H:authentic`, or against `H:ai_generated`, is refused (`DETECTOR_TARGET`)."""
    with pytest.raises(BadInputError, match="can only support H:ai_generated"):
        add_evidence(load_board(run), run, spec(**fields))


# --- B-157: the `watermark` family only supports H:ai_generated ------------------------------

ABSENT = "/result/pictures/0/watermarks/0"  # the unmatched FLUX check of the fixture record


@pytest.mark.parametrize("kind", ["observed", "inferred"])
@pytest.mark.parametrize("family", [None, "invisible-watermark", "metadata"])
@pytest.mark.parametrize(
    "fields",
    [
        {"target": "H:authentic"},
        {"target": "H:ai_generated", "direction": "contradicts"},
        {"target": "C1"},
    ],
)  # fmt: skip
def test_holds_an_absent_watermark_cited_without_the_family_is_refused(
    run: RunDir, kind: str, family: str | None, fields: dict[str, Any]
) -> None:
    """Holds (EVIDENCE-RULES section 4, B-157, I17; ADR-0021 section 6): any item citing
    `irr.aigen/1`, whatever its kind and family, only supports `H:ai_generated`, so an unmatched
    check cited as `observed` or `inferred` with no family or another family is refused for
    `H:authentic`, against `H:ai_generated` and for a claim."""
    with pytest.raises(BadInputError, match="can only support H:ai_generated"):
        add_evidence(
            load_board(run),
            run,
            spec(kind=kind, family=family, origin=None, strength=2.0, pointer=ABSENT, **fields),
        )


def test_holds_an_absent_watermark_cannot_lower_a_corroborated_ai_verdict(run: RunDir) -> None:
    """Holds (B-157, I17, ADR-0021 section 6): with a matched check and an outside page,
    `AI_GENERATED` is `high`; `observed` items citing the unmatched check of the same record
    against `H:ai_generated` or for `H:authentic` are refused, so the verdict stays."""
    add(run)
    add(run, kind="read", family=None, pointer=None, origin=None, quote=QUOTE, strength=10.0,
        file=record_fetched_text(run, "https://news.example.org/p", PAGE))  # fmt: skip
    before = verdict(run)
    assert (before.verdict, before.confidence) == ("AI_GENERATED", "high")
    for fields in ({"direction": "contradicts"}, {"target": "H:authentic"}):
        with pytest.raises(BadInputError, match="can only support H:ai_generated"):
            add(run, kind="inferred", family=None, origin=None, strength=2.0, pointer=ABSENT,
                **fields)  # fmt: skip
    after = verdict(run)
    assert (after.verdict, after.confidence) == ("AI_GENERATED", "high")


@pytest.mark.parametrize(
    "family", ["Watermark", " watermark ", chr(0xFF57) + "atermark", "WATERMARK"]
)
@pytest.mark.parametrize("target", ["H:authentic", "C1"])
def test_holds_watermark_spellings_are_refused_for_another_target(
    run: RunDir, family: str, target: str
) -> None:
    """Holds (B-157, section 3: one canonical family spelling): case, whitespace and
    full-width variants of `watermark` are canonicalised before the rule and refused
    (`DETECTOR_TARGET`); `watermark:x`, `watermarks` and invisible characters are refused as
    families."""
    with pytest.raises(BadInputError, match="can only support H:ai_generated"):
        add_evidence(load_board(run), run, spec(family=family, target=target, pointer=ABSENT))
    for bad in ("watermark:x", "watermarks", "watermark​"):
        with pytest.raises(BadInputError):
            add_evidence(load_board(run), run, spec(family=bad, target="H:authentic"))


@pytest.mark.parametrize("kind", ["observed", "inferred", "detector"])
def test_holds_the_watermark_family_on_another_kind_is_refused(run: RunDir, kind: str) -> None:
    """Holds (B-157, "of any kind"): an `observed` or `inferred` item of family `watermark` for
    `H:authentic` is refused; a `detector` item citing the record is refused (no detector
    families declared)."""
    with pytest.raises(BadInputError):
        add_evidence(load_board(run), run, spec(kind=kind, origin=None, strength=2.0,
                                                pointer=ABSENT, target="H:authentic"))  # fmt: skip


@pytest.mark.parametrize("family", ["watermark", "Watermark", "watermark\n"])
def test_holds_an_older_board_with_a_watermark_for_a_real_photo_fails_check(
    run: RunDir, family: str
) -> None:
    """Holds (B-157: "reported by `check` (`DETECTOR_TARGET`)"): a board written before the rule,
    with a `computed` watermark item for `H:authentic`, is reported by `check`; a stored
    family in another spelling does not load."""
    add(run, pointer=ABSENT)
    path = run.path / "board.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["result"]["evidence"][0].update(target="H:authentic", family=family)
    path.write_text(json.dumps(doc), encoding="utf-8")
    if family != "watermark":
        with pytest.raises(BadInputError):
            load_board(run)
        return
    result, _ = check_board(load_board(run), run)
    assert "DETECTOR_TARGET" in {i.code for i in result.issues if i.level == "violation"}
