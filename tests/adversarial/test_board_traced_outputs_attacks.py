"""Adversarial tests for M2-11 (ADR-0011): traced outputs, one group per measurement, declared
families and origins (docs/EVIDENCE-RULES.md sections 3, 4, 5, 7, 9 and I3).

Each test is an attack on the board as changed by M2-11 that succeeded when it was written: the
board produced a score, group or confidence the rules forbid. The docstring names the rule it
protects and the attack.

Gate tags come from a test predicate returning the tags listed in the cited object's `tags`
field. `irr.test/2` stands in for a schema that measures the subject (declared origin
`subject`, like `irr.intake/1` from M2-07); `irr.test/1` declares nothing.
"""

import json
import math
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from hypothesis import find, settings
from hypothesis.errors import NoSuchExample
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence, family_splits
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    register_gate,
    register_origin,
)
from irr_common.board_model import Board
from irr_common.board_rules import derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, RefusedError, run_main
from irr_common.rundir import RunDir
from irr_common.textnorm import MAX_TEXT_BYTES

from tests.conftest import write_test_output

TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"
NOTE = "declares trained algorithmic media"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    target = ctx.target_object
    if not hasattr(target, "get"):
        return frozenset()
    return frozenset(GateTag(t) for t in target.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    for schema in (TEST_SCHEMA, SUBJECT_SCHEMA):
        register_gate(schema, tags_from_file)
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A run with claim C1 (event) made through the CLI."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    code, out, err = cli(
        ["init", "--run", str(tmp_path / "irr-runs"), "--subject", str(subject), "--context", "X"],
        capsys,
    )
    assert code == 0, err
    run_line = next(line for line in out.splitlines() if line.startswith("run: "))
    run = RunDir.open(Path(run_line.removeprefix("run: ")))
    code, _, err = cli(
        ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood in X."],
        capsys,
    )
    assert code == 0, err
    return run


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "H:ai_generated",
        "direction": "supports",
        "kind": "computed",
        "strength": 20.0,
        "file": "intake/intake.json",
        "origin": "subject",
        "family": "c2pa",
        "why": "The output shows it.",
    }
    values.update(fields)
    if values["kind"] not in ("computed", "detector") and "family" not in fields:
        values["family"] = None
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Board:
    current = load_board(run)
    updated, _ = add_evidence(current, run, spec(**fields))
    return save_board(run, updated, expected_revision=current.revision)


def ai_board(run: RunDir) -> None:
    """`intake/intake.json` (declared origin `subject`) shows C2PA_AI and is quotable as NOTE;
    cited once as computed evidence (ln 20: a lone signed manifest)."""
    write_test_output(
        run, "intake/intake.json", {"tags": ["C2PA_AI"], "note": NOTE}, schema=SUBJECT_SCHEMA
    )
    add(run)


def assert_lone_manifest(run: RunDir) -> None:
    """AC8 / walkthrough Q3: ln 20 for H:ai_generated, AI_GENERATED at confidence medium."""
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    score = score_targets(current)["H:ai_generated"]
    groups = [(g.origin, g.family_or_kind, g.evidence_ids) for g in score.groups]
    assert math.isclose(score.score, math.log(20.0)), groups
    report = derive_verdict(current, tags)
    assert (report.verdict, report.confidence) == ("AI_GENERATED", "medium")


# --- One subject measurement counts once, however and wherever it is cited ----------------------


@pytest.mark.parametrize("origin", ["subject", "domain:example.com"])
@pytest.mark.parametrize("how", ["copied", "recorded"])
def test_a_subject_output_under_a_non_json_name_does_not_count_again(
    run: RunDir, how: str, origin: str
) -> None:
    """Section 5 (`schema:<group>`: everything measured on the subject by one schema counts
    once per target and direction, however and wherever it is cited), section 3
    (`cited_schema` is the schema of the cited file when it is an `irr` envelope; an item of
    any kind citing a schema with a declared origin carries that origin) and M2-11 AC8.

    Attack: put the same `irr.test/2` envelope of this run at a `.txt` name, either as a byte
    copy of `intake.json` (`copied`) or as a second output the script recorded with
    `--out intake/again.txt` (`recorded`, a traced output: `--out` accepts any suffix), and
    quote it as `read` evidence (10). `envelope_schema` only parses `.json` names, so the
    item gets `cited_schema` None: no declared-origin check (any origin is accepted) and the
    label `read`, a second group. A lone manifest then scores ln 200 and reaches `high`.
    """
    ai_board(run)
    if how == "copied":
        copy = run.path / "notes" / "again.txt"
        copy.parent.mkdir()
        shutil.copyfile(run.path / "intake" / "intake.json", copy)
        cited = "notes/again.txt"
    else:
        write_test_output(
            run, "intake/again.txt", {"tags": ["C2PA_AI"], "note": NOTE}, schema=SUBJECT_SCHEMA
        )
        cited = "intake/again.txt"
    try:
        add(run, kind="read", strength=10.0, quote=NOTE, file=cited, origin=origin)
    except BadInputError:
        return  # refused: the measurement cannot pose as another source
    assert_lone_manifest(run)


def test_quoting_the_boards_own_verdict_does_not_raise_confidence(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 4 / ADR-0011 decision 2 (B-036): the board's own outputs (`irr.verdict/*`) are
    never evidence of a measurement; M2-11 AC8: a lone C2PA_AI stays at ln 20 and confidence
    `medium` however it is cited.

    Attack: write the verdict to `report/v1.json` (AI_GENERATED, medium), then cite that
    verdict as `read` evidence quoting its verdict string. Only `computed` citations of board
    schemas are refused, so the board's restatement of the manifest becomes a second group
    (label `read`, origin `agent`) and the next verdict is `high`: the board's output feeds
    its own confidence.
    """
    ai_board(run)
    code, out, err = cli(["verdict", "--run", str(run.path), "--out", "report/v1.json"], capsys)
    assert code == 0, err
    assert "confidence: medium" in out
    try:
        add(
            run,
            kind="read",
            strength=10.0,
            quote="AI_GENERATED",
            file="report/v1.json",
            pointer="/result/verdict",
            origin="agent",
        )
    except BadInputError:
        return
    assert_lone_manifest(run)


# --- Adding evidence never weakens the direction it is added to ---------------------------------


def test_adding_contradicting_evidence_never_removes_a_contradiction(run: RunDir) -> None:
    """`board_rules.score_targets` (adding a contradicting item never raises a score, adding
    a supporting item never lowers it; also `test_adding_a_supporting_item_never_lowers_the_
    score`) and section 8.2 / I7: a contradiction that holds is not undone by more evidence
    against the claim.

    Attack (a transitive method-key grouping tried during review): two contradicting outputs
    of one origin, `match` on `out/a.json` (EARLIER_COPY, 5) and `wayback` on `out/b.json` (5),
    are two groups: ratio 1/25, OUT_OF_CONTEXT. A third contradicting item, `match` on
    `out/b.json`, shared a key with each and joined them into one group: ratio 1/5, and the
    verdict fell to UNVERIFIED. Now groups are keyed by family (a fixed key per item) and one
    output takes one family, so the bridge is refused and further items never join groups.
    """
    write_test_output(run, "out/a.json", {"tags": ["EARLIER_COPY"]})
    write_test_output(run, "out/b.json", {"tags": [], "x": 1})
    write_test_output(run, "out/c.json", {"tags": [], "x": 2})
    common = {"target": "C1", "direction": "contradicts", "strength": 5.0}
    common["origin"] = "domain:example.com"
    add(run, **common, file="out/a.json", family="match")
    add(run, **common, file="out/b.json", family="wayback")
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    before = score_targets(current)["C1"].score
    assert derive_verdict(current, tags).verdict == "OUT_OF_CONTEXT"  # control
    with pytest.raises(BadInputError, match="one output, one family"):
        add(run, **common, file="out/b.json", family="match")
    add(run, **common, file="out/c.json", family="match")  # joins the match group only
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    score = score_targets(current)["C1"]
    groups = [(g.family_or_kind, g.evidence_ids) for g in score.groups]
    assert score.score <= before + 1e-12, groups
    assert derive_verdict(current, tags).verdict == "OUT_OF_CONTEXT", groups


# --- Second audit (c175417): cited_schema detection, board outputs, property tests --------------


def verdict_copy(run: RunDir, capsys: pytest.CaptureFixture[str]) -> bytes:
    """Write the verdict of the lone-manifest board to `report/v1.json`; return its bytes."""
    code, out, err = cli(["verdict", "--run", str(run.path), "--out", "report/v1.json"], capsys)
    assert code == 0, err
    assert "confidence: medium" in out
    return (run.path / "report" / "v1.json").read_bytes()


def write_copy(run: RunDir, rel: str, data: bytes) -> str:
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


def meta_ai_board(run: RunDir) -> None:
    """`intake/intake.json` (declared origin `subject`) shows only META_AI, cited once as
    computed evidence: unsigned AI metadata without a second group, so UNVERIFIED (8.1 step 2)."""
    write_test_output(
        run, "intake/intake.json", {"tags": ["META_AI"], "note": NOTE}, schema=SUBJECT_SCHEMA
    )
    add(run)
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    assert derive_verdict(current, tags).verdict == "UNVERIFIED"  # control


def assert_meta_ai_uncorroborated(run: RunDir) -> None:
    """8.1 step 2: META_AI needs a supporting gate item for H:ai_generated in another group;
    a reading of the subject's own measurement is in the measurement's group (section 5)."""
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    score = score_targets(current)["H:ai_generated"]
    groups = [(g.origin, g.family_or_kind, g.evidence_ids) for g in score.groups]
    report = derive_verdict(current, tags)
    assert (report.verdict, report.confidence) == ("UNVERIFIED", "none"), groups


@pytest.mark.parametrize("tag", ["C2PA_AI", "META_AI"])
def test_a_subject_output_saved_with_a_utf8_bom_is_still_the_subjects_measurement(
    run: RunDir, tag: str
) -> None:
    """Section 3 (`cited_schema` is the schema of the cited file when it is an `irr` envelope,
    under any file name), section 5 (an item of any kind citing a schema with a declared origin
    carries that origin and is in the `schema:<group>` group), 8.1 step 2 (META_AI needs a
    second group) and M2-11 AC8.

    Attack: a byte copy of `intake.json` saved with a UTF-8 BOM (what "save as UTF-8 with BOM"
    in an editor does) at `notes/copy.txt`, quoted as `read` evidence (10) with origin
    `domain:example.com`. `envelope_schema` looks for `{` after ASCII whitespace and the strict
    parser refuses the BOM, so the item gets `cited_schema` None: no origin check, label
    `read`, a second group from a second origin. A lone C2PA_AI manifest then scores ln 200
    at confidence `high`; a lone META_AI (UNVERIFIED) becomes AI_GENERATED `high`, the
    subject's own metadata corroborating itself.
    """
    if tag == "C2PA_AI":
        ai_board(run)
    else:
        meta_ai_board(run)
    data = (run.path / "intake" / "intake.json").read_bytes()
    cited = write_copy(run, "notes/copy.txt", b"\xef\xbb\xbf" + data)
    try:
        add(run, kind="read", strength=10.0, quote=NOTE, file=cited, origin="domain:example.com")
    except BadInputError:
        return  # refused: the measurement cannot pose as another source
    if tag == "C2PA_AI":
        assert_lone_manifest(run)
    else:
        assert_meta_ai_uncorroborated(run)


@pytest.mark.xfail(
    strict=True,
    reason="rule gap, [ARCH] for the maintainer (M2-11 follow-up): cited_schema is read by "
    "exact envelope parsing, so any edit that keeps the text (a header line, an extra key, a "
    "wrapper) hides a copy of a subject output from the declared-origin rule and its schema "
    "group; closing it needs a rule such as matching cited text against recorded outputs",
)
@pytest.mark.parametrize("edit", ["header-line", "extra-key", "wrapped-in-list", "trailing-nul"])
def test_an_edited_copy_of_a_subject_output_cannot_corroborate_the_subject(
    run: RunDir, edit: str
) -> None:
    """Section 5 (declared origins: "an item of any kind citing an envelope of such a schema
    must carry that origin, so a reading of the subject's own measurements cannot pose as an
    independent source", ADR-0011 decision 6) and 8.1 step 2 (META_AI needs a supporting gate
    item in another group). Possibly a rule gap: section 3 defines `cited_schema` only for a
    file that "is an irr envelope", and these copies no longer parse as one; if the maintainer
    keeps the literal rule, this becomes a strict xfail with a backlog entry ([ARCH]).

    Attack: the subject's own META_AI measurement (`intake.json`, declared origin `subject`,
    UNVERIFIED alone) copied into `notes/copy.txt` with a small edit that leaves its text
    intact: a header line ("intake output:"), one extra key, wrapped in a JSON list, or a
    trailing NUL byte. Quoted as `read` evidence (10) from `domain:example.com`, the copy is
    not recognised as the subject's measurement (`cited_schema` None), so it is accepted as an
    independent second group and the verdict is AI_GENERATED at confidence `high`.
    """
    meta_ai_board(run)
    data = (run.path / "intake" / "intake.json").read_bytes()
    doc = json.loads(data)
    edited = {
        "header-line": b"intake output:\n" + data,
        "extra-key": json.dumps({**doc, "saved_by": "agent"}, indent=2).encode(),
        "wrapped-in-list": json.dumps([doc], indent=2).encode(),
        "trailing-nul": data + b"\x00",
    }[edit]
    cited = write_copy(run, "notes/copy.txt", edited)
    try:
        add(run, kind="read", strength=10.0, quote=NOTE, file=cited, origin="domain:example.com")
    except BadInputError:
        return
    assert_meta_ai_uncorroborated(run)


def test_a_subject_output_padded_over_16_mib_keeps_its_declared_origin(run: RunDir) -> None:
    """Section 3 (`cited_schema` for an `irr` envelope under any file name), section 5 (an
    item of any kind citing a schema with a declared origin carries that origin and counts in
    the schema's group) and M2-11 AC8 (a lone C2PA_AI scores ln 20 and stays `medium`).

    Attack: `intake.json` with whitespace appended to just over `MAX_TEXT_BYTES` (still a
    valid envelope of the same schema) at `notes/big.bin`, cited as `detector` (3, origin
    `service:x`, family `ela`) and `observed` (3, origin `agent`). Files over the limit with a
    non-`.json` name are hashed but never parsed (`read_cited_file(keep_small=True)` returns
    no bytes), so both items get `cited_schema` None: no origin check, two more groups, ln 180
    and confidence `high` from one signed manifest.
    """
    ai_board(run)
    data = (run.path / "intake" / "intake.json").read_bytes()
    padded = data.rstrip() + b" " * (MAX_TEXT_BYTES + 1) + b"\n"
    cited = write_copy(run, "notes/big.bin", padded)
    for fields in (
        {"kind": "detector", "strength": 3.0, "family": "ela", "origin": "service:x"},
        {"kind": "observed", "strength": 3.0, "origin": "agent"},
    ):
        try:
            add(run, file=cited, **fields)
        except (BadInputError, RefusedError):
            continue  # refused: the measurement cannot pose as another source
    assert_lone_manifest(run)


@pytest.mark.parametrize("form", ["utf8-bom", "padded-over-16-mib"])
def test_a_copy_of_the_boards_own_verdict_is_never_evidence(
    run: RunDir, capsys: pytest.CaptureFixture[str], form: str
) -> None:
    """Section 3 (rejected at add time: "an item of any kind citing one of the board's own
    outputs") and section 4 / ADR-0011 decision 2 (B-036: the board's own outputs are "never
    evidence of any kind"); M2-11 AC8 (a lone C2PA_AI stays `medium`).

    Attack: the verdict `report/v1.json` (AI_GENERATED, medium) copied to `notes/v.txt` either
    with a UTF-8 BOM, then quoted as `read` evidence (10, origin `agent`), or padded with
    whitespace to just over `MAX_TEXT_BYTES`, then cited as `observed` evidence (3). Both copies
    escape `check_board_output` (`cited_schema` None: the BOM fails the parse, the large file
    is never parsed); the BOM copy lifts the next verdict to `high`.
    """
    ai_board(run)
    data = verdict_copy(run, capsys)
    if form == "utf8-bom":
        cited = write_copy(run, "notes/v.txt", b"\xef\xbb\xbf" + data)
        fields: dict[str, Any] = {"kind": "read", "strength": 10.0}
        fields["quote"] = '"verdict": "AI_GENERATED"'
    else:
        cited = write_copy(run, "notes/v.txt", data + b" " * (MAX_TEXT_BYTES + 1))
        fields = {"kind": "observed", "strength": 3.0}
    with pytest.raises(  # refused as the board's output, or as JSON too large to read (exit 4)
        (BadInputError, RefusedError), match=r"never evidence|looks like a JSON document"
    ):
        add(run, file=cited, origin="agent", **fields)


def test_generated_invariant_boards_can_all_be_built_through_intake(tmp_path: Path) -> None:
    """M2-11 AC7 (invariants I1-I11 hold, property tests green with recorded outputs) and
    section 5 ("one output, one family": a second family for the same bytes is refused at add
    time).

    Attack on the test suite: `tests/test_board_invariants.py` generates boards on which two
    `computed` items cite identical bytes (e.g. two `untagged` envelopes `{"text": QUOTE}` at
    `out/e1.json` and `out/e2.json`) under two families. About 0.7 % of generated scenarios do
    (14 of 2000 measured), so the I5 test, which builds its scenario through `add_evidence`
    (`materialise`), fails with "one output, one family" in a sizeable share of runs (and
    every run once Hypothesis has stored the example), while the pure-function invariants are
    checked on boards that intake can never produce. The generator should keep one family per
    cited content (or vary the bytes per item).
    """
    from tests import test_board_invariants as invariants

    try:
        scenario = find(
            invariants.scenarios(max_noise=4),
            lambda s: bool(family_splits(s.board())),
            settings=settings(max_examples=5000, database=None, derandomize=True),
        )
    except NoSuchExample:
        return  # the generator no longer produces boards that intake refuses
    split = [
        (c.evidence.id, c.evidence.family, c.evidence.file, c.evidence.file_sha256[:12])
        for c in scenario.items
    ]
    try:
        invariants.materialise(scenario, tmp_path)
    except BadInputError as err:
        pytest.fail(f"a generated board is refused by intake: {err.message}; items: {split}")
