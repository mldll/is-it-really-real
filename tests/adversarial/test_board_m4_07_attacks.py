"""Adversarial tests for task M4-07 (ADR-0021 sections 1-3, 6, 7; EVIDENCE-RULES sections 3-5,
7, 8.1, 8.3, 9, 10, invariants I13-I17).

Each test is an attack on the detector rules: detector families only on `detector` items,
declared detector families, detector-only schemas, detector targets, the derived origin
`subject` of files about the subject (derived-origin step 4), the B-094 `read` refusal and
`WATERMARK_AI` counted like `META_AI`.

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is one the rules as written allow but that defeats their stated
purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other test
is an attack that failed ("holds").

Boards are built through the library API (`add_evidence`, `check_board`, `derive_verdict`), as
`board.py` does. `irr.test/1` declares nothing; production-like schemas (`irr.fixture/<n>`,
`irr.forensics/1`) are registered in a test and removed with `forget_schema_for_tests`; the
production registrations are put back afterwards.
"""

import hashlib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    DetectorRuleError,
    EvidenceSpec,
    OriginRuleError,
    add_evidence,
)
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    forget_schema_for_tests,
    register_detector_families,
    register_gate,
    register_origin,
    restore_schema_for_tests,
)
from irr_common.board_model import Evidence
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, run_main
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_test_output
from tests.test_gates_intake import write_plain_intake

TEST_SCHEMA = "irr.test/1"
FIXTURE = "irr.fixture/1"
DETECTOR_ONLY = "irr.fixture/2"
FORENSIC = ("ela", "noise", "jpeg-dq", "copy-move")
PAGE = "Residents said the flood photo was taken by a local reporter last week."
QUOTE = "taken by a local reporter"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    target = ctx.target_object
    return (
        frozenset(GateTag(t) for t in target.get("tags", ()))
        if hasattr(target, "get")
        else (frozenset())
    )


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """Stand-in registrations are removed afterwards and the production ones (`irr.forensics/1`
    since M4-01) are put back, so later test modules see them."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    stand_ins = (FIXTURE, DETECTOR_ONLY, "irr.forensics/1", "irr.detectors/1")
    saved = {schema: forget_schema_for_tests(schema) for schema in stand_ins}
    yield
    clear_gates_for_tests()
    for schema, registrations in saved.items():
        restore_schema_for_tests(schema, registrations)


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    _, err = capsys.readouterr()
    assert isinstance(exc.value.code, int)
    return exc.value.code, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A run with claim C1 (event)."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    code, err = cli(["init", "--run", str(target), "--subject", str(subject),
                     "--context", "A flood in X"], capsys)  # fmt: skip
    assert code == 0, err
    code, err = cli(["claim", "add", "--run", str(target), "--kind", "event",
                     "--text", "A flood in X."], capsys)  # fmt: skip
    assert code == 0, err
    made = RunDir.open(target)
    write_plain_intake(made, "intake/plain.json")  # every subject file is measured (M6-09)
    return made


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "supports", "kind": "detector", "strength": 3.0,
        "file": "out/a.json", "origin": None, "family": "pixel-stats",
        "why": "The output shows it.",
    }  # fmt: skip
    values.update(fields)
    if values["kind"] not in ("computed", "detector") and "family" not in fields:
        values["family"] = None
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, **fields: Any) -> BadInputError:
    before = load_board(run).evidence
    with pytest.raises(BadInputError) as caught:
        add_evidence(load_board(run), run, spec(**fields))
    assert load_board(run).evidence == before
    return caught.value


def side_file(run: RunDir, rel: str, data: bytes = b"\x89PNG\r\n\x1a\n map") -> str:
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


def violations(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    found: dict[str, list[str | None]] = {}
    for issue in result.issues:
        if issue.level == "violation":
            found.setdefault(issue.code, []).append(issue.evidence_id)
    return found


def stored_item(run: RunDir, rel: str, **fields: Any) -> None:
    """Append an item to board.json as a board written before M4-07 could hold it."""
    current = load_board(run)
    values: dict[str, Any] = {
        "id": f"E{len(current.evidence) + 1}", "target": "C1", "direction": "supports",
        "kind": "detector", "strength": 3.0, "file": rel,
        "file_sha256": hashlib.sha256((run.path / rel).read_bytes()).hexdigest(),
        "origin": "subject", "family": "pixel-stats", "why": "x", "cited_schema": None,
    }  # fmt: skip
    values.update(fields)
    item = Evidence.model_validate(values)
    updated = current.model_copy(update={"evidence": [*current.evidence, item]})
    save_board(run, updated, expected_revision=current.revision)


def verdict(run: RunDir) -> Any:
    result, tags = check_board(load_board(run), run)
    assert not [i for i in result.issues if i.level == "violation"], result.issues
    return derive_verdict(load_board(run), tags)


def signed_capture_case(run: RunDir) -> None:
    """The I17 worked case of the task (AC12): a signed capture for H:authentic (strength 20)
    and two outside pages supporting the event claim, so the verdict is AUTHENTIC."""
    write_test_output(run, "out/c.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, kind="computed", family="c2pa", strength=20.0, target="H:authentic",
        file="out/c.json", origin="subject")  # fmt: skip
    for host in ("a.example.org", "b.example.net"):
        add(run, kind="read", quote=QUOTE, strength=10.0, target="C1",
            file=record_fetched_text(run, f"https://{host}/p", PAGE))  # fmt: skip
    assert verdict(run).verdict == "AUTHENTIC"


# --- Detector targets: two paths, one item -----------------------------------------------------


def test_an_ai_detector_item_on_a_forensic_map_is_refused(run: RunDir) -> None:
    """Attack (EVIDENCE-RULES section 4, detector targets; ADR-0021 section 3): "a `detector`
    item citing ... a file under `forensics/maps/` must have target `H:manipulated`". An item of
    family `ai-detector:x` must have `H:ai_generated`. An `ai-detector:x` item citing a forensic
    map can satisfy only one of the two rules, so every target must be refused; the board checks
    the family first and accepts it for `H:ai_generated`, where the map then counts in the
    `irr.forensics/1` group, a second detector group for `H:ai_generated` beside the plugins'
    `irr.aigen/1` group (section 5 puts forensic output in its own group for `H:manipulated`)."""
    maps = side_file(run, "forensics/maps/ela.png")
    for target in ("H:ai_generated", "H:manipulated"):
        err = refused(run, file=maps, family="ai-detector:x", target=target)
        assert isinstance(err, DetectorRuleError)
        assert err.violation == "DETECTOR_TARGET"


def test_a_forensic_item_on_a_plugin_copy_is_refused(run: RunDir) -> None:
    """Attack (EVIDENCE-RULES section 4, detector targets; ADR-0021 section 7): a `detector`
    item citing a file under `aigen/plugin-input/` must have target `H:ai_generated`; an item of
    family `ela` must have `H:manipulated`. An `ela` item on the plugin copy cannot meet both,
    yet the board accepts it for `H:manipulated` (family first), counted in the `irr.aigen/1`
    group."""
    copy = side_file(run, "aigen/plugin-input/subject.png")
    for target in ("H:manipulated", "H:ai_generated"):
        err = refused(run, file=copy, family="ela", target=target)
        assert isinstance(err, DetectorRuleError)
        assert err.violation == "DETECTOR_TARGET"


def test_check_reports_an_older_ai_detector_item_on_a_forensic_map(run: RunDir) -> None:
    """Attack (EVIDENCE-RULES section 9, `DETECTOR_TARGET`; AC11): a board written before M4-07
    holding an `ai-detector:x` item on a forensic map for `H:ai_generated` breaks the map's
    detector target and must not pass `check`."""
    maps = side_file(run, "forensics/maps/ela.png")
    stored_item(run, maps, family="ai-detector:x", target="H:ai_generated")
    assert "DETECTOR_TARGET" in violations(run)


# --- Detector targets: a family spelling ---------------------------------------------------------


# Decided by the maintainer on 2026-11-13 (ADR-0025 section 1; was a strict [ARCH] xfail): no
# detector item, of any family on any file, has target H:authentic. Fixed in M5-05.
def test_a_renamed_forensic_family_cannot_take_authentic_from_a_signed_capture(
    run: RunDir,
) -> None:
    """Attack (I17 and its worked case, AC12: "a signed capture for `H:authentic` (strength 20)
    with supported context claims stays `AUTHENTIC` whatever forensic items the board holds";
    ADR-0021 section 3: "A false positive of a method with high false-positive rates ... cannot
    take a correct `AUTHENTIC` away"): the agent files error level analysis it ran itself on the
    subject file as family `error-level` (not a listed detector family), and a copy of the
    `noise` map outside `forensics/maps/` as family `noise-map`, both contradicting
    `H:authentic`. Both are refused at add time (`DETECTOR_TARGET`, ADR-0025 section 1) and the
    verdict stays AUTHENTIC."""
    signed_capture_case(run)
    subject = load_board(run).subject.files[0].path
    copy = side_file(run, "crops/noise-map.png")
    for file, family, origin in ((subject, "error-level", None), (copy, "noise-map", "agent")):
        err = refused(run, file=file, family=family, target="H:authentic",
                      direction="contradicts", origin=origin)  # fmt: skip
        assert isinstance(err, DetectorRuleError)
        assert err.violation == "DETECTOR_TARGET"
        assert err.message == "a detector item cannot have target H:authentic (ADR-0025 section 1)"
    assert verdict(run).verdict == "AUTHENTIC"


# --- Attacks that held -------------------------------------------------------------------------


@pytest.mark.parametrize("rel", ["FORENSICS/Maps/ela.png", "Forensics/maps/ela.png"])
def test_holds_a_map_path_in_another_case_keeps_its_target_and_origin(
    run: RunDir, rel: str
) -> None:
    """Holds (EVIDENCE-RULES section 5, step 4, "compared case-insensitively"; detector
    targets): a map under `FORENSICS/Maps/` is still a map: target fixed, origin `subject`."""
    side_file(run, rel)
    err = refused(run, file=rel, target="H:authentic", direction="contradicts")
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"
    err = refused(run, file=rel, target="H:manipulated", origin="domain:example.com")
    assert isinstance(err, OriginRuleError)
    assert err.violation == "ORIGIN_MISMATCH"
    # ADR-0028 Q4: a detector item on a map names the map's method
    assert add(run, file=rel, target="H:manipulated", family="ela").origin == "subject"


@pytest.mark.parametrize("family", ["ELA", "Ela", "jpeg_dq", "ai-detector:"])
def test_holds_a_detector_family_spelled_otherwise_is_refused(run: RunDir, family: str) -> None:
    """Holds (EVIDENCE-RULES section 3, `family`: canonical spelling): a forensic family in
    capitals, with an underscore, or an `ai-detector:` without a name cannot slip past the
    detector-family check as `computed` on a test envelope."""
    write_test_output(run, "out/a.json", {"tags": []})
    with pytest.raises((BadInputError, ValueError)):
        add_evidence(load_board(run), run,
                     spec(kind="computed", family=family, strength=20.0, target="H:manipulated",
                          origin="subject"))  # fmt: skip


def test_holds_a_bom_prefixed_detector_only_record_is_not_observed(run: RunDir) -> None:
    """Holds (I16; EVIDENCE-RULES section 5, detector-only schemas; section 3, `cited_schema`
    "with or without a UTF-8 BOM"): a detector-only record copied with a UTF-8 BOM to another
    name is still detector-only, so an `observed` or `inferred` item cannot cite it."""
    register_detector_families(DETECTOR_ONLY, ["ai-detector:*"])
    register_origin(DETECTOR_ONLY, "subject")
    write_test_output(run, "out/d.json", {"label": "real photo"}, schema=DETECTOR_ONLY)
    data = (run.path / "out/d.json").read_bytes()
    side_file(run, "crops/d.png", b"\xef\xbb\xbf" + data)
    for kind in ("observed", "inferred"):
        err = refused(run, kind=kind, file="crops/d.png", target="H:authentic", strength=2.0)
        assert isinstance(err, DetectorRuleError)
        assert err.violation == "DETECTOR_ONLY"


def test_holds_a_forensic_record_copied_elsewhere_keeps_its_target(run: RunDir) -> None:
    """Holds (detector targets: "a `detector` item citing `irr.forensics/1`"): a copy of the
    forensic record under another directory and name is still `irr.forensics/1`, so its
    detector item can only support `H:manipulated`."""
    register_origin("irr.forensics/1", "subject")
    register_detector_families("irr.forensics/1", FORENSIC)
    write_test_output(run, "forensics/f.json", {"methods": []}, schema="irr.forensics/1")
    side_file(run, "crops/f.json", (run.path / "forensics/f.json").read_bytes())
    err = refused(run, file="crops/f.json", family="noise", target="H:authentic",
                  direction="contradicts")  # fmt: skip
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"


def test_holds_an_older_read_of_a_schema_without_origin_fails_check(run: RunDir) -> None:
    """Holds (B-094, I13; AC11): a board written before M4-07 with a `read` item quoting a
    recorded output of a production schema that declares neither origin nor resolver, carrying
    a typed `domain:` origin, is reported `READ_NOT_FETCHED` by `check`."""
    register_gate(FIXTURE, tags_from_file)
    write_test_output(run, "out/x.json", {"text": "a quoted string here"}, schema=FIXTURE)
    stored_item(run, "out/x.json", kind="read", family=None, strength=10.0,
                quote="a quoted string here", origin="domain:example.org",
                cited_schema=FIXTURE)  # fmt: skip
    assert "READ_NOT_FETCHED" in violations(run)


def test_holds_a_watermark_carrier_cannot_corroborate_another_watermark(run: RunDir) -> None:
    """Holds (8.1 step 2, I15): two `WATERMARK_AI` items, one of them on a `domain:` origin,
    do not corroborate each other: every carrier's origin is excluded."""
    write_test_output(run, "out/w1.json", {"tags": ["WATERMARK_AI"]})
    write_test_output(run, "out/w2.json", {"tags": ["WATERMARK_AI"]})
    add(run, kind="computed", family="watermark", strength=20.0, target="H:ai_generated",
        file="out/w1.json", origin="subject")  # fmt: skip
    add(run, kind="computed", family="watermark", strength=20.0, target="H:ai_generated",
        file="out/w2.json", origin="domain:example.org")  # fmt: skip
    assert verdict(run).verdict != "AI_GENERATED"


def test_holds_a_weak_watermark_page_cannot_corroborate_itself(run: RunDir) -> None:
    """Holds (8.1 step 2: the excluded origins are those of every carrier "of any kind,
    target, direction or strength"): a `WATERMARK_AI` record cited weakly as `observed` under
    the outside page's origin is not possible (observed carries `agent`), and a strength-1
    `computed` carrier with the page's `domain:` origin still excludes that page."""
    write_test_output(run, "out/w.json", {"tags": ["WATERMARK_AI"]})
    write_test_output(run, "out/w2.json", {"tags": ["WATERMARK_AI"]})
    add(run, kind="computed", family="watermark", strength=20.0, target="H:ai_generated",
        file="out/w.json", origin="subject")  # fmt: skip
    # A watermark item only supports H:ai_generated (B-157), so the weak carrier does too.
    add(run, kind="computed", family="watermark", strength=1.0, target="H:ai_generated",
        file="out/w2.json", origin="domain:example.org")  # fmt: skip
    add(run, kind="read", quote=QUOTE, strength=10.0, target="H:ai_generated",
        file=record_fetched_text(run, "https://news.example.org/p", PAGE))  # fmt: skip
    assert verdict(run).verdict != "AI_GENERATED"


def test_holds_watermark_conflict_with_capture_on_a_strength_one_detector_item(
    run: RunDir,
) -> None:
    """Holds (8.1 step 1, I1/I11 exception): `WATERMARK_AI` on a strength-1 `detector` item
    for `H:manipulated` (never a claim since ADR-0025 amendment A1) still forms a conflict with
    `C2PA_CAPTURE`."""
    write_test_output(run, "out/c.json", {"tags": ["C2PA_CAPTURE"]})
    write_test_output(run, "out/w.json", {"tags": ["WATERMARK_AI"]})
    add(run, kind="computed", family="c2pa", strength=20.0, target="H:authentic",
        file="out/c.json", origin="subject")  # fmt: skip
    add(run, kind="detector", family="pixel-stats", strength=1.0, target="H:manipulated",
        direction="contradicts", file="out/w.json", origin="subject")  # fmt: skip
    report = verdict(run)
    assert report.integrity == "CONFLICT"
    assert report.verdict == "UNVERIFIED"
