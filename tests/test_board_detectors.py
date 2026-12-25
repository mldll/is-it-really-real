"""Detector families, detector targets, declared origins for every schema and `WATERMARK_AI`
on the board (task M4-07, ADR-0021 sections 1, 2, 6 and 7), by acceptance criterion.

The M4 schemas do not exist yet: tests register stand-ins (`irr.fixture/<n>`, or the fixed names
`irr.forensics/1` and `irr.detectors/1`) and remove them afterwards with
`forget_schema_for_tests`, since `clear_gates_for_tests` removes only `irr.test/*`.
"""

import ast
import hashlib
import importlib
import re
import sys
import types
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from irr_common import board_gates
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    DetectorRuleError,
    EvidenceSpec,
    OriginRuleError,
    add_evidence,
    check_detector_rules,
)
from irr_common.board_gates import (
    GateContext,
    GateTag,
    all_registered_schemas,
    clear_gates_for_tests,
    declared_origin,
    detector_family_declared,
    forget_schema_for_tests,
    has_origin_resolver,
    register_detector_families,
    register_families,
    register_gate,
    register_origin,
    register_origin_resolver,
    restore_schema_for_tests,
)
from irr_common.board_model import Evidence
from irr_common.board_rules import derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, run_main
from irr_common.outputs import BOARD_SCHEMA_PREFIXES
from irr_common.rundir import RunDir

from tests.conftest import SCRIPTS_DIR, record_fetched_text, write_test_output
from tests.test_gates_intake import write_plain_intake

TEST_SCHEMA = "irr.test/1"
FIXTURE = "irr.fixture/1"  # a production-like schema name, registered only in a test
DETECTOR_ONLY = "irr.fixture/2"
PAGE = "Residents said the flood photo was made by an image generator last week."
FORENSIC = ("ela", "noise", "jpeg-dq", "copy-move")
M = "H:manipulated"  # M5-05: detector items target a hypothesis, never a claim


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    target = ctx.target_object
    return (
        frozenset(GateTag(t) for t in target.get("tags", ()))
        if hasattr(target, "get")
        else (frozenset())
    )


STAND_INS = (FIXTURE, DETECTOR_ONLY, "irr.forensics/1", "irr.detectors/1")


@pytest.fixture(autouse=True)
def registry() -> Iterator[dict[str, list[Any]]]:
    """Test registrations of production-like names are removed afterwards, and whatever was
    registered under them before (the production registration of `irr.forensics/1`, M4-01) is
    put back. Yields what was saved, for tests that need the production registrations."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    saved = {schema: forget_schema_for_tests(schema) for schema in STAND_INS}
    yield saved
    clear_gates_for_tests()
    for schema, registrations in saved.items():
        restore_schema_for_tests(schema, registrations)


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    assert isinstance(exc.value.code, int)
    return exc.value.code, out, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A run with claim C1 (event)."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    code, _, err = cli(["init", "--run", str(target), "--subject", str(subject),
                        "--context", "A flood in X"], capsys)  # fmt: skip
    assert code == 0, err
    run = RunDir.open(target)
    code, _, err = cli(["claim", "add", "--run", str(run.path), "--kind", "event",
                        "--text", "A flood in X."], capsys)  # fmt: skip
    assert code == 0, err
    write_plain_intake(run, "intake/plain.json")  # every subject file is measured (M6-09)
    return run


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "supports", "kind": "detector", "strength": 3.0,
        "file": "out/a.json", "origin": "subject", "family": "pixel-stats",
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


def codes(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    found: dict[str, list[str | None]] = {}
    for issue in result.issues:
        if issue.level == "violation":
            found.setdefault(issue.code, []).append(issue.evidence_id)
    return found


def side_file(run: RunDir, rel: str, data: bytes = b"\x89PNG\r\n\x1a\n map") -> str:
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


# --- AC1: detector families are detector evidence --------------------------------------------


@pytest.mark.parametrize("family", [*FORENSIC, "ai-detector:x"])
@pytest.mark.parametrize("kind", ["computed", "read", "observed", "inferred"])
@pytest.mark.parametrize("cited", ["envelope", "plain"])
def test_a_detector_family_on_another_kind_is_refused(
    run: RunDir, family: str, kind: str, cited: str
) -> None:
    write_test_output(run, "out/a.json", {"text": "a quoted string here", "tags": []})
    page = record_fetched_text(run, "https://example.org/p", PAGE)
    file = "out/a.json" if cited == "envelope" else page
    quote = "a quoted string here" if cited == "envelope" else "made by an image generator"
    err = refused(run, kind=kind, family=family, file=file, strength=2.0,
                  quote=quote if kind == "read" else None,
                  origin="agent" if kind in ("observed", "inferred") else "subject")  # fmt: skip
    assert f"family {family} is detector output: use --kind detector" in err.message


@pytest.mark.parametrize("family", [*FORENSIC, "ai-detector:x"])
def test_a_detector_family_as_detector_is_accepted(run: RunDir, family: str) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    target = "H:ai_generated" if family.startswith("ai-detector:") else "H:manipulated"
    item = add(run, family=family, target=target)
    assert (item.kind, item.family) == ("detector", family)


# --- AC2: detector items and declared detector families --------------------------------------


@pytest.mark.parametrize("schema", ["irr.intake/1", "irr.match/1", "irr.firstseen/1"])
def test_a_detector_item_citing_a_production_record_without_detector_families_is_refused(
    run: RunDir, schema: str
) -> None:
    write_test_output(run, "out/p.json", {"files": [], "candidates": []}, schema=schema)
    err = refused(run, file="out/p.json", family="pixel-stats")
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "FAMILY_UNDECLARED"
    assert "declares none" in err.message


def test_a_detector_item_on_a_test_schema_or_a_plain_file_takes_any_family(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    # M5-05 (ADR-0025 amendment A1): a detector item targets a claim only through an item rule.
    assert add(run, family="pixel-stats", target="H:manipulated").family == "pixel-stats"
    side_file(run, "crops/c1.png")
    assert add(run, family="another-tool", file="crops/c1.png", origin="agent",
               target="H:manipulated").origin == "agent"  # fmt: skip


# --- AC3: registered detector families -------------------------------------------------------


def test_registered_detector_families_and_a_prefix_entry(run: RunDir) -> None:
    register_detector_families(FIXTURE, ["ela", "ai-detector:*"])
    register_origin(FIXTURE, "subject")
    write_test_output(run, "out/f.json", {"tags": []}, schema=FIXTURE)
    assert add(run, file="out/f.json", family="ela", target="H:manipulated").family == "ela"
    assert add(run, file="out/f.json", family="ai-detector:foo", target="H:ai_generated")
    err = refused(run, file="out/f.json", family="noise", target="H:manipulated")
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "FAMILY_UNDECLARED"
    declared = frozenset({"ela", "ai-detector:*"})
    assert not detector_family_declared(declared, "ai-detector:")
    assert detector_family_declared(declared, "ai-detector:x")
    assert not detector_family_declared(declared, "ai-detectorx")
    assert codes(run) == {}
    register_detector_families(FIXTURE, ["noise"])  # the registration changes under the board
    assert codes(run)["FAMILY_UNDECLARED"] == ["E1", "E2"]


def test_detector_family_registration_checks_spelling() -> None:
    with pytest.raises(ValueError, match="invalid detector family"):
        register_detector_families(FIXTURE, ["ELA"])
    with pytest.raises(ValueError, match="invalid detector family"):
        register_detector_families(FIXTURE, ["ai-detector:*x"])
    with pytest.raises(ValueError, match="invalid detector family"):
        register_detector_families(FIXTURE, ["noise:*"])  # no family can match that prefix
    register_detector_families(FIXTURE, ["ai-detector:hive"])  # an exact AI detector name
    assert detector_family_declared(frozenset({"ai-detector:hive"}), "ai-detector:hive")
    assert not detector_family_declared(frozenset({"ai-detector:hive"}), "ai-detector:other")


# --- AC4: B-094 ------------------------------------------------------------------------------


SCHEMA_NAME_RE = re.compile(r"[A-Z_]*SCHEMA")
# Production records an item may name but that need neither an origin nor a resolver, with the
# reason (M10-06, B-378). `test_the_records_without_an_origin_satisfy_no_gate` holds the reasons.
WITHOUT_ORIGIN = {
    "irr.crop/1": "the record says where a crop was cut; an observed item cites the PNG (origin "
    "`agent`), and the board refuses the record as computed, read, "
    "observed or detector evidence",
    "irr.textmatch/1": "the board reads it itself to join origins (EVIDENCE-RULES 11.5); it "
    "states nothing about a claim, and the board refuses it as computed, read, observed or "
    "detector evidence",
}


def script_schemas(scripts: Path) -> set[str]:
    """The schemas the scripts in `scripts` name: by a `...SCHEMA` constant of their own, or by
    one they import from `irr_common`, under whatever name. A constant read through its module
    (`x_model.SCHEMA`) is not seen; no script does that."""
    named: set[str] = set()
    for script in sorted(scripts.glob("*.py")):
        text = script.read_text(encoding="utf-8")
        named |= set(re.findall(r'^[A-Z_]*SCHEMA = "(irr\.[a-z0-9-]+/[0-9]+)"', text, re.M))
        for node in ast.walk(ast.parse(text)):
            if not isinstance(node, ast.ImportFrom) or not (node.module or "").startswith(
                "irr_common"
            ):
                continue
            module = importlib.import_module(node.module or "")
            for alias in node.names:
                if SCHEMA_NAME_RE.fullmatch(alias.name):
                    named.add(getattr(module, alias.name))
    return named


def schemas_without_origin(scripts: Path = SCRIPTS_DIR) -> list[str]:
    """The repository rule (ADR-0021 section 1): production schemas, registered or named by a
    script (`script_schemas`), that declare neither an origin nor a resolver.

    Excluded: `irr.test/*`; the board's own schemas (never evidence); `irr.doctor/1`, whose
    envelope is printed, never written into a run (`run_id` null), so it can never be cited;
    the records of `WITHOUT_ORIGIN`, each with its reason."""
    named = script_schemas(scripts)
    if scripts == SCRIPTS_DIR:  # the scan still reads scripts, and what they import
        assert {"irr.intake/1", "irr.fetch/1", "irr.match/1", "irr.textmatch/1"} <= named
    return sorted(
        schema
        for schema in named | set(all_registered_schemas())
        if not schema.startswith(board_gates.TEST_SCHEMA_PREFIX)
        and not schema.startswith(BOARD_SCHEMA_PREFIXES)
        and schema != "irr.doctor/1"
        and schema not in WITHOUT_ORIGIN
        and declared_origin(schema) is None
        and not has_origin_resolver(schema)
    )


def production(saved: dict[str, list[Any]]) -> None:
    """Put back the production registrations the `registry` fixture removed for this test."""
    for schema, registrations in saved.items():
        restore_schema_for_tests(schema, registrations)


def test_every_production_schema_declares_an_origin_or_a_resolver(
    registry: dict[str, list[Any]],
) -> None:
    production(registry)
    assert schemas_without_origin() == []


def test_a_schema_that_is_only_imported_is_found(
    registry: dict[str, list[Any]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """B-378: a stub script that names its schema only by an import, as `textmatch.py` does."""
    production(registry)
    stub = types.ModuleType("irr_common.stub_model")
    stub.SCHEMA = "irr.fixture/3"  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "irr_common.stub_model", stub)
    script = tmp_path / "stub.py"
    for line in ("import SCHEMA", "import SCHEMA as STUB", "import (\n    SCHEMA,\n)"):
        script.write_text(f"from irr_common.stub_model {line}\n", encoding="utf-8")
        assert schemas_without_origin(tmp_path) == ["irr.fixture/3"], line
    script.write_text("from irr_common.crop_model import SCHEMA\n", encoding="utf-8")
    assert schemas_without_origin(tmp_path) == []


@pytest.mark.parametrize("schema", sorted(WITHOUT_ORIGIN))
def test_the_records_without_an_origin_satisfy_no_gate(
    schema: str, run: RunDir, registry: dict[str, list[Any]]
) -> None:
    """The reasons of `WITHOUT_ORIGIN`: still used by a script, still undeclared, and refused as
    evidence of every kind that could satisfy a gate."""
    production(registry)
    assert schema in script_schemas(SCRIPTS_DIR)
    assert declared_origin(schema) is None
    assert not has_origin_resolver(schema)
    write_test_output(run, "out/x.json", {"text": "a quoted string here"}, schema=schema)
    codes = {}
    for fields in (
        {"kind": "computed", "family": "match", "strength": 20.0},
        {"kind": "read", "quote": "a quoted string here", "origin": "domain:example.org"},
        {"kind": "observed", "origin": "agent"},
        {"kind": "detector", "target": M, "family": "ela"},
    ):
        err = refused(run, file="out/x.json", **fields)
        codes[fields["kind"]] = getattr(err, "violation", None)
    assert codes == {
        "computed": "FAMILY_UNDECLARED",
        "read": "READ_NOT_FETCHED",
        "observed": "OBSERVED_NOT_PICTURE",
        "detector": "FAMILY_UNDECLARED",
    }


def test_a_read_item_cannot_quote_a_schema_without_origin_or_resolver(
    run: RunDir, registry: dict[str, list[Any]]
) -> None:
    production(registry)
    register_gate(FIXTURE, tags_from_file)
    write_test_output(run, "out/x.json", {"text": "a quoted string here"}, schema=FIXTURE)
    err = refused(run, kind="read", file="out/x.json", quote="a quoted string here",
                  origin="domain:example.org", strength=5.0)  # fmt: skip
    assert isinstance(err, OriginRuleError)
    assert err.violation == "READ_NOT_FETCHED"
    assert FIXTURE in err.message
    assert schemas_without_origin() == [FIXTURE]  # the repository check reports it
    forget_schema_for_tests(FIXTURE)
    assert FIXTURE not in all_registered_schemas()
    assert schemas_without_origin() == []


def test_clear_gates_for_tests_keeps_production_like_registrations() -> None:
    register_gate(FIXTURE, tags_from_file)
    clear_gates_for_tests()
    assert FIXTURE in all_registered_schemas()
    forget_schema_for_tests(FIXTURE)
    assert FIXTURE not in all_registered_schemas()


# --- AC5, AC6, AC7: WATERMARK_AI -------------------------------------------------------------


def tagged(run: RunDir, rel: str, *tags: str) -> str:
    write_test_output(run, rel, {"tags": list(tags), "text": "a quoted string here"})
    return rel


def verdict(run: RunDir) -> Any:
    result, tags = check_board(load_board(run), run)
    assert not [i for i in result.issues if i.level == "violation"], result.issues
    return derive_verdict(load_board(run), tags)


def outside_page(run: RunDir, host: str) -> str:
    return record_fetched_text(run, f"https://{host}/p", PAGE)


def test_watermark_ai_needs_an_outside_corroboration(run: RunDir) -> None:
    add(run, kind="computed", family="watermark", strength=20.0, target="H:ai_generated",
        file=tagged(run, "out/w.json", "WATERMARK_AI"))  # fmt: skip
    assert verdict(run).verdict != "AI_GENERATED"  # alone: no outside item
    add(run, kind="read", quote="made by an image generator", strength=5.0,
        target="H:ai_generated", file=outside_page(run, "news.example.org"),
        origin="domain:example.org")  # fmt: skip
    report = verdict(run)
    assert report.verdict == "AI_GENERATED"
    assert [g.tag for g in report.deciding_gates] == ["WATERMARK_AI"]


def test_watermark_ai_is_corroborated_by_a_meta_ai_items_outside_origin(run: RunDir) -> None:
    """ADR-0029 (replacing "not corroborated by the origin of a META_AI item"): the subject's
    watermark and an outside origin's items are two origins."""
    add(run, kind="computed", family="watermark", strength=20.0, target="H:ai_generated",
        file=tagged(run, "out/w.json", "WATERMARK_AI"))  # fmt: skip
    add(run, kind="computed", family="exif", strength=2.0, target="H:ai_generated",
        origin="domain:example.org", file=tagged(run, "out/m.json", "META_AI"))  # fmt: skip
    add(run, kind="read", quote="made by an image generator", strength=5.0,
        target="H:ai_generated", file=outside_page(run, "news.example.org"),
        origin="domain:example.org")  # fmt: skip
    assert verdict(run).verdict == "AI_GENERATED"


@pytest.mark.parametrize("capture", ["C2PA_CAPTURE", "ORIGIN_TRACED"])
@pytest.mark.parametrize(
    ("kind", "target", "direction", "strength"),
    [("computed", "H:ai_generated", "supports", 20.0), ("inferred", "C1", "contradicts", 1.0),
     ("detector", "H:manipulated", "supports", 1.5)],  # M5-05: never H:authentic
)  # fmt: skip
def test_watermark_ai_conflicts_with_a_capture_tag(
    run: RunDir, capture: str, kind: str, target: str, direction: str, strength: float
) -> None:
    add(run, kind="computed", family="c2pa", strength=20.0, target="H:authentic",
        file=tagged(run, "out/c.json", capture))  # fmt: skip
    family = {"computed": "watermark", "detector": "pixel-stats", "inferred": None}[kind]
    add(run, kind=kind, family=family, strength=strength, target=target, direction=direction,
        origin="agent" if kind == "inferred" else "subject",
        file=tagged(run, "out/w.json", "WATERMARK_AI"))  # fmt: skip
    report = verdict(run)
    assert report.integrity == "CONFLICT"
    note = next(n for n in report.notes if n.startswith("conflict: "))
    assert f"{capture} (E1)" in note
    assert "WATERMARK_AI (E2)" in note


def test_a_predicate_error_on_a_watermark_item_holds_the_verdict(run: RunDir) -> None:
    def broken(ctx: GateContext) -> frozenset[GateTag]:
        if "WATERMARK_AI" in ctx.target_object.get("tags", ()):
            raise RuntimeError("decoder failed")
        return frozenset()

    register_gate(TEST_SCHEMA, broken)
    add(run, kind="computed", family="watermark", strength=20.0, target="H:ai_generated",
        file=tagged(run, "out/w.json", "WATERMARK_AI"))  # fmt: skip
    result, tags = check_board(load_board(run), run)
    report = derive_verdict(load_board(run), tags, result.predicate_errors, result.run_facts)
    assert (report.verdict, report.confidence) == ("UNVERIFIED", "none")
    assert any(n.startswith("predicate error: E1") for n in report.notes)


# --- AC9: files about the subject ------------------------------------------------------------


def test_files_about_the_subject_carry_the_subject_origin(run: RunDir) -> None:
    subject = load_board(run).subject_files[0].path
    maps = side_file(run, "forensics/maps/ela.png")
    plugin = side_file(run, "aigen/plugin-input/subject.png")
    for rel, target in ((subject, M), (maps, M), (plugin, "H:ai_generated")):  # M5-05: not C1
        err = refused(run, file=rel, target=target, origin="domain:example.com")
        assert isinstance(err, OriginRuleError)
        assert err.violation == "ORIGIN_MISMATCH"
    item = add(run, file=maps, family="ela", target="H:manipulated", origin=None)  # Q4
    assert item.origin == "subject"
    assert add(run, file=subject, target=M, origin=None).origin == "subject"
    assert add(run, file=plugin, target="H:ai_generated", origin=None).origin == "subject"


def test_a_map_counts_in_its_records_group_and_a_subject_file_in_intakes(run: RunDir) -> None:
    register_origin("irr.forensics/1", "subject")
    register_detector_families("irr.forensics/1", FORENSIC)
    write_test_output(run, "forensics/forensics.json",
                      {"pictures": [{"methods": {"noise": {"status": "ok"}}}]},
                      schema="irr.forensics/1")  # fmt: skip
    maps = side_file(run, "forensics/maps/ela.png")
    add(run, file=maps, family="ela", target="H:manipulated", origin=None)
    add(run, file="forensics/forensics.json", family="noise", target="H:manipulated",
        pointer="/result/pictures/0/methods/noise")  # fmt: skip  # Q4: one method's result
    groups = score_targets(load_board(run))["H:manipulated"].groups
    assert [(g.origin, g.family_or_kind, g.evidence_ids) for g in groups] == [
        ("subject", "schema:irr.forensics/1", ["E1", "E2"])
    ]
    subject = load_board(run).subject_files[0].path
    add(run, file=subject, family="ela", target="H:manipulated", origin=None)
    labels = sorted(
        (g.origin, g.family_or_kind) for g in score_targets(load_board(run))["H:manipulated"].groups
    )
    assert labels == [("subject", "schema:irr.forensics/1"), ("subject", "schema:irr.intake/1")]


# --- AC10: detector-only schemas -------------------------------------------------------------


def test_a_detector_only_schema_is_cited_only_by_detector_items(run: RunDir) -> None:
    register_detector_families(DETECTOR_ONLY, ["ai-detector:*"])
    register_origin(DETECTOR_ONLY, "subject")
    write_test_output(run, "out/d.json", {"label": "a quoted string here"}, schema=DETECTOR_ONLY)
    for fields in ({"kind": "read", "quote": "a quoted string here", "strength": 5.0},
                   {"kind": "observed", "strength": 2.0}, {"kind": "inferred", "strength": 2.0},
                   {"kind": "computed", "family": "watermark", "strength": 5.0}):  # fmt: skip
        err = refused(run, file="out/d.json", target="H:ai_generated", **fields)
        assert isinstance(err, DetectorRuleError), fields
        assert err.violation == "DETECTOR_ONLY", fields
    assert add(run, file="out/d.json", family="ai-detector:hive", target="H:ai_generated")


def test_check_reports_detector_only_when_a_registration_changes(run: RunDir) -> None:
    register_origin(DETECTOR_ONLY, "subject")
    register_families(DETECTOR_ONLY, ["watermark"])
    write_test_output(run, "out/d.json", {"label": "x"}, schema=DETECTOR_ONLY)
    add(run, kind="inferred", file="out/d.json", strength=2.0, origin="agent")  # B-088
    assert codes(run) == {}
    register_families(DETECTOR_ONLY, [])
    register_detector_families(DETECTOR_ONLY, ["ai-detector:*"])
    assert codes(run)["DETECTOR_ONLY"] == ["E1"]


@pytest.mark.parametrize("schema", ["irr.forensics/1", "irr.aigen/1", "irr.detectors/1"])
def test_read_never_quotes_the_m4_records(run: RunDir, schema: str) -> None:
    write_test_output(run, "out/m.json", {"status": "a quoted string here"}, schema=schema)
    # target H:ai_generated: the only one an irr.aigen/1 citation may have (B-157), so the
    # refusal shown is the read rule's
    err = refused(run, kind="read", file="out/m.json", quote="a quoted string here",
                  strength=5.0, origin="subject", target="H:ai_generated")  # fmt: skip
    assert isinstance(err, OriginRuleError)
    assert err.violation == "READ_NOT_FETCHED"
    assert schema in board_gates.READ_REFUSED_SCHEMAS


# --- AC11: boards written before -------------------------------------------------------------


def stored_item(run: RunDir, **fields: Any) -> None:
    """Append an item to board.json as a board written before M4-07 could hold it."""
    current = load_board(run)
    side_file(run, "crops/c1.png")
    values: dict[str, Any] = {
        "id": f"E{len(current.evidence) + 1}", "target": "C1", "direction": "supports",
        "kind": "detector", "strength": 3.0, "file": "crops/c1.png",
        "file_sha256": hashlib.sha256((run.path / "crops/c1.png").read_bytes()).hexdigest(),
        "origin": "service:x", "family": "pixel-stats", "why": "x", "cited_schema": None,
    }  # fmt: skip
    values.update(fields)
    item = Evidence.model_validate(values)
    updated = current.model_copy(update={"evidence": [*current.evidence, item]})
    save_board(run, updated, expected_revision=current.revision)


def test_an_ordinary_older_board_still_checks_clean(run: RunDir) -> None:
    stored_item(run, target="H:manipulated")  # M5-05: a detector item on C1 is DETECTOR_TARGET
    assert codes(run) == {}


@pytest.mark.parametrize(
    ("fields", "code"),
    [
        ({"family": "ela"}, "DETECTOR_TARGET"),
        ({"family": "ela", "kind": "observed", "origin": "agent"}, "FAMILY_UNDECLARED"),
        ({"family": "ai-detector:x", "target": "H:authentic"}, "DETECTOR_TARGET"),
    ],
)
def test_an_older_board_with_a_refused_combination_gets_its_code(
    run: RunDir, fields: dict[str, Any], code: str
) -> None:
    # A forensic family on another kind still loads (the model refuses only ai-detector
    # there), and check reports it.
    stored_item(run, **fields)
    assert code in codes(run)


def test_an_older_board_with_a_typed_origin_on_a_subject_file_is_origin_mismatch(
    run: RunDir,
) -> None:
    subject = load_board(run).subject_files[0]
    stored_item(run, file=subject.path, file_sha256=subject.sha256, origin="domain:example.com")
    assert "ORIGIN_MISMATCH" in codes(run)


# --- AC12: detector targets ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("family", "target", "direction", "ok"),
    [
        ("ela", "H:authentic", "contradicts", False),
        ("ela", "H:authentic", "supports", False),
        ("ela", "C1", "supports", False),
        ("ela", "H:manipulated", "contradicts", False),
        ("ela", "H:manipulated", "supports", True),
        ("ai-detector:x", "H:authentic", "supports", False),
        ("ai-detector:x", "H:ai_generated", "contradicts", False),
        ("ai-detector:x", "H:ai_generated", "supports", True),
    ],
)
def test_detector_output_supports_only_its_hypothesis(
    run: RunDir, family: str, target: str, direction: str, ok: bool
) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    if ok:
        assert add(run, family=family, target=target, direction=direction)
        return
    err = refused(run, family=family, target=target, direction=direction)
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"


@pytest.mark.parametrize(
    ("rel", "allowed"),
    [("forensics/maps/ela.png", "H:manipulated"), ("aigen/plugin-input/s.png", "H:ai_generated")],
)
def test_detector_items_on_maps_and_plugin_copies_have_a_fixed_target(
    run: RunDir, rel: str, allowed: str
) -> None:
    side_file(run, rel)
    for target in ("H:authentic", "C1", "H:manipulated", "H:ai_generated"):
        if target == allowed:
            continue
        err = refused(run, file=rel, target=target, origin=None)
        assert isinstance(err, DetectorRuleError)
        assert err.violation == "DETECTOR_TARGET"
    family = "ela" if rel.startswith("forensics/maps/") else "pixel-stats"  # Q4: the map's
    assert add(run, file=rel, target=allowed, family=family, origin=None).origin == "subject"


@pytest.mark.parametrize(
    ("rel", "family", "target"),
    [("forensics/maps/ela.png", "ai-detector:x", "H:ai_generated"),
     ("forensics/maps/ela.png", "ai-detector:x", "H:manipulated"),
     ("aigen/plugin-input/s.png", "ela", "H:manipulated"),
     ("aigen/plugin-input/s.png", "ela", "H:ai_generated")],
)  # fmt: skip
def test_a_family_and_a_file_naming_two_hypotheses_support_neither(
    run: RunDir, rel: str, family: str, target: str
) -> None:
    """Review finding: family and file are judged separately, so a forensic map cited with an
    AI-detector family (or a plugin copy with a forensic family) counts for no target."""
    side_file(run, rel)
    err = refused(run, file=rel, family=family, target=target, origin=None)
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"
    assert "two hypotheses" in err.message


def test_subject_paths_compare_case_insensitively(run: RunDir) -> None:
    rel = side_file(run, "FORENSICS/Maps/ela.png")
    err = refused(run, file=rel, target="C1", origin=None)
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"
    assert add(run, file=rel, family="ela", target="H:manipulated", origin=None).origin == (
        "subject"
    )
    upload = side_file(run, "Search/Upload/abc.jpg")
    assert add(run, file=upload, target=M, origin=None).origin == "subject"


def test_a_resolver_still_decides_the_origin_of_a_detector_item(run: RunDir) -> None:
    """Review finding: with the M3 attack tests now refusing detector items on production
    schemas first, this keeps `ORIGIN_UNRESOLVED` covered for `detector` items: a test schema
    with a resolver and no detector-family declaration."""
    resolver_schema = "irr.test/7"
    register_origin_resolver(resolver_schema, lambda doc, obj, ptr: "domain:example.org"
                             if ptr == "/result/items/0" else None)  # fmt: skip
    write_test_output(run, "out/r.json", {"items": [{"url": "x"}]}, schema=resolver_schema)
    err = refused(run, file="out/r.json", pointer="/result", origin="domain:example.org",
                  target=M)  # fmt: skip  # M5-05: never a claim without an item rule
    assert isinstance(err, OriginRuleError)
    assert err.violation == "ORIGIN_UNRESOLVED"
    item = add(run, file="out/r.json", pointer="/result/items/0", origin=None, target=M)
    assert item.origin == "domain:example.org"


def test_an_older_board_with_a_forensic_item_for_another_target_gets_detector_target(
    run: RunDir,
) -> None:
    stored_item(run, family="noise", target="H:authentic")
    assert codes(run)["DETECTOR_TARGET"] == ["E1"]


def test_a_signed_capture_stays_authentic_whatever_forensic_items_the_board_holds(
    run: RunDir,
) -> None:
    """I17 worked case: forensic items can only support H:manipulated, within the detector cap,
    so they never contradict or outweigh a signed capture."""
    add(run, kind="computed", family="c2pa", strength=20.0, target="H:authentic",
        file=tagged(run, "out/c.json", "C2PA_CAPTURE"))  # fmt: skip
    for host in ("a.example.org", "b.example.net"):
        add(run, kind="read", quote="made by an image generator", strength=10.0, target="C1",
            file=record_fetched_text(run, f"https://{host}/p", PAGE), origin=None)  # fmt: skip
    assert verdict(run).verdict == "AUTHENTIC"
    for n, family in enumerate(FORENSIC):
        method = family.replace("-", "_")  # maps are named by method key (ADR-0028 Q4)
        side_file(run, f"forensics/maps/{method}.png", f"map {n}".encode())
        add(run, file=f"forensics/maps/{method}.png", family=family, target="H:manipulated",
            origin=None)  # fmt: skip
        add(run, kind="detector", family=family, target="H:manipulated", origin="service:x",
            file=tagged(run, f"out/f{n}.json"))  # fmt: skip
    report = verdict(run)
    assert report.verdict == "AUTHENTIC"
    assert report.integrity == "AUTHENTIC_CAPTURE"


# --- I16, I17: properties --------------------------------------------------------------------


KINDS = ("computed", "read", "observed", "inferred", "detector")
FAMILIES = (*FORENSIC, "ai-detector:x", "match", "pixel-stats", None)
TARGETS = ("C1", "H:authentic", "H:manipulated", "H:ai_generated")


@settings(max_examples=300, deadline=None)
@given(
    kind=st.sampled_from(KINDS),
    family=st.sampled_from(FAMILIES),
    target=st.sampled_from(TARGETS),
    direction=st.sampled_from(["supports", "contradicts"]),
    schema=st.sampled_from([None, TEST_SCHEMA, DETECTOR_ONLY]),
    path=st.sampled_from(["out/a.json", "forensics/maps/e.png", "aigen/plugin-input/s.png",
                          "Forensics/MAPS/e.png", "input/subject.jpg"]),
)  # fmt: skip
def test_i16_and_i17_detector_output_is_detector_evidence_for_its_hypothesis(
    kind: str, family: str | None, target: str, direction: str, schema: str | None, path: str
) -> None:
    """I16: an item of a detector family, or citing a detector-only schema, is never anything
    but `detector`. I17: an item of a forensic family supports `H:manipulated`, an item of an
    `ai-detector:*` family `H:ai_generated`, never another target or direction; no `detector`
    item has target `H:authentic` (ADR-0025 section 1)."""
    register_detector_families(DETECTOR_ONLY, ["pixel-stats", "match", *FORENSIC, "ai-detector:*"])
    try:
        check_detector_rules(kind=kind, family=family, target=target, direction=direction,
                             schema=schema, canonical=path)  # fmt: skip
    except DetectorRuleError:
        return
    finally:
        forget_schema_for_tests(DETECTOR_ONLY)
    if family in FORENSIC or (family or "").startswith("ai-detector:") or schema == DETECTOR_ONLY:
        assert kind == "detector"
    if kind == "detector":  # ADR-0025 section 1 (M5-05): whatever the family and file
        assert target != "H:authentic"
    if family in FORENSIC:
        assert (target, direction) == ("H:manipulated", "supports")
    if (family or "").startswith("ai-detector:"):
        assert (target, direction) == ("H:ai_generated", "supports")
    folded = path.casefold()
    if kind == "detector" and folded.startswith("forensics/maps/"):
        assert (target, direction) == ("H:manipulated", "supports")
    if kind == "detector" and folded.startswith("aigen/plugin-input/"):
        assert (target, direction) == ("H:ai_generated", "supports")


def test_a_frame_sampled_near_a_keyframe_counts_as_the_subject_in_intakes_group(
    run: RunDir,
) -> None:
    """ADR-0032 Q10: `match/frames/` joins the subject-file origin table of section 5 step 4,
    with group `schema:irr.intake/1`, as `intake/keyframes/` has: a detector item citing a
    sampled frame gets origin `subject`, never an agent-named one."""
    frame = side_file(run, "match/frames/1a2b3c4d/f-00005040.png")
    err = refused(run, file=frame, target=M, origin="domain:example.com")
    assert isinstance(err, OriginRuleError)
    assert err.violation == "ORIGIN_MISMATCH"
    item = add(run, file=frame, family="ela", target=M, origin=None)
    assert item.origin == "subject"
    groups = score_targets(load_board(run))[M].groups
    assert [(g.origin, g.family_or_kind) for g in groups] == [("subject", "schema:irr.intake/1")]
