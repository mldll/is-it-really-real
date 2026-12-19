"""Tests for `report.py` (task M6-02), by acceptance criterion.

Boards reach each verdict through the real `board.py` CLI, with gate tags from the test-only
predicate for `irr.test/1` (the tags listed in the cited object, as in
`tests/test_board_cli_check_verdict.py`). The offline case `ooc-0001` and the walkthrough
scenarios of `docs/BOARD-WALKTHROUGH.md` (`scripts/dev/board_demo.py`) give the golden reports
`tests/golden/report/*.md`; set `IRR_UPDATE_GOLDEN=1` to rewrite them after a deliberate change.
The modes and the wording check are in `tests/test_report_modes.py`, untrusted text in
`tests/test_report_untrusted.py`.
"""

import ast
import itertools
import json
import os
import re
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import board
import board_demo
import evidence
import pytest
import report
import run_case
from irr_common import envelope
from irr_common.board_gates import GateContext, GateTag, clear_gates_for_tests, register_gate
from irr_common.board_store import load_board
from irr_common.cli import run_main
from irr_common.envelope import Envelope, InputRef, read_envelope
from irr_common.match_model import MatchCandidate
from irr_common.outputs import read_ledger
from irr_common.report_build import _match_row
from irr_common.report_inputs import VERDICT_FILE
from irr_common.report_model import SCHEMA, ReportResult
from irr_common.report_text import (
    BROWSER_ONLY,
    EVIDENCE_IMAGE_NOT_MADE,
    MISSING_HINTS,
    NEAR_LIMIT,
    NEAR_LIMIT_HOLD_LOOKUP,
    NOT_MEANING,
    OPEN_METEO_CREDIT,
    OPEN_METEO_URL,
    TAG_NEVER_A_GATE,
    UNMATCHED,
    VERDICT_SENTENCES,
    VERDICTS,
    missing_hint,
    skip_notice,
)
from irr_common.rundir import RunDir

from tests.conftest import REPO_ROOT, msys_spellings, record_fetched_text, write_test_output
from tests.test_gates_intake import write_plain_intake

TEST_SCHEMA = "irr.test/1"
FIXED_NOW = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)
QUOTE = "the photo was taken on 1 March 2026"
PAGE_TEXT = f"Local news. Residents said {QUOTE} near the bridge.\n"
REPORT_JSON = "report/report.json"
REPORT_MD = "report/report.md"
GOLDEN = Path(__file__).resolve().parent / "golden" / "report"
OOC = REPO_ROOT / "cases" / "ooc-0001"
SKIP_NOTICE_WORDS = (
    "Reverse image search was not run ({reason}). Earlier copies of this picture were not "
    "looked for, so the result cannot show that the picture is older than claimed."
)


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


def raises_on_meta_ai(ctx: GateContext) -> frozenset[GateTag]:
    if "META_AI" in ctx.target_object.get("tags", ()):
        raise KeyError("digital_source_type")
    return frozenset()


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)


# --- helpers -------------------------------------------------------------------------------------


def cli(main: Any, argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def ok(main: Any, argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    code, out, err = cli(main, argv, capsys)
    assert code == 0, err
    return out


def new_run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *claims: str | tuple[str, str, str],
    mode: str = "strict",
    context: str = "Flood in X on 1 March 2026",
    judgement: str = "strict",
) -> RunDir:
    """A run (report mode `mode`, judgement `judgement`) with the given claims: a kind, or
    (kind, text, value JSON)."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir(parents=True, exist_ok=True)
    subject.write_bytes(b"fake jpeg bytes")
    out = ok(board.main, ["init", "--run", str(tmp_path / "irr-runs"), "--subject", str(subject),
                          "--context", context, "--report", mode,
                          "--judgement", judgement], capsys)  # fmt: skip
    run_line = next(line for line in out.splitlines() if line.startswith("run: "))
    run = RunDir.open(Path(run_line.removeprefix("run: ")))
    for claim in claims:
        kind, text, value = claim if isinstance(claim, tuple) else (claim, f"A {claim} claim.", "")
        argv = ["claim", "add", "--run", str(run.path), "--kind", kind, "--text", text]
        ok(board.main, [*argv, *(["--value", value] if value else [])], capsys)
    write_plain_intake(run)
    record_fetched_text(run, "https://example.com/news", PAGE_TEXT, rel="pages/abc.txt")
    return run


def add(run: RunDir, capsys: pytest.CaptureFixture[str], **fields: Any) -> None:
    argv = ["evidence", "add", "--run", str(run.path)]
    for key, value in {"why": "Test evidence.", "origin": "subject", **fields}.items():
        argv += [f"--{key.replace('_', '-')}", str(value)]
    ok(board.main, argv, capsys)


def computed(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    tags: list[str],
    extra: dict[str, Any] | None = None,
    **fields: Any,
) -> None:
    """An item citing a new irr.test/1 output whose cited object shows `tags` (and holds
    `extra`)."""
    number = len(load_board(run).evidence) + 1
    rel = f"out/e{number}.json"
    write_test_output(run, rel, {"tags": tags, "output": rel, **(extra or {})})
    values = {"target": "C1", "direction": "contradicts", "kind": "computed", "strength": 20,
              "file": rel, "family": f"fam{number}"}  # fmt: skip
    add(run, capsys, **{**values, **fields})


def read_item(run: RunDir, capsys: pytest.CaptureFixture[str], **fields: Any) -> None:
    values = {"target": "C1", "direction": "supports", "kind": "read", "strength": 4,
              "file": "pages/abc.txt", "quote": QUOTE, "origin": "domain:example.com"}  # fmt: skip
    add(run, capsys, **{**values, **fields})


def verdict(run: RunDir, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    out = ok(board.main, ["verdict", "--run", str(run.path), "--json"], capsys)
    result: dict[str, Any] = json.loads(out)["result"]
    return result


def make_report(
    run: RunDir, capsys: pytest.CaptureFixture[str], *extra: str, skipped: str | None = "declined"
) -> tuple[Envelope[ReportResult], str, str]:
    """report.py on `run` (by default stating that no reverse search ran: declined)."""
    argv = ["--run", str(run.path), *extra]
    if skipped is not None:
        argv += ["--search-skipped", skipped]
    out = ok(report.main, argv, capsys)
    doc = read_envelope(run.path / REPORT_JSON, ReportResult)
    return doc, (run.path / REPORT_MD).read_text("utf-8"), out


def snapshot(run: RunDir) -> dict[str, bytes]:
    return {
        p.relative_to(run.path).as_posix(): p.read_bytes()
        for p in sorted(run.path.rglob("*"))
        if p.is_file()
    }


# --- boards for every verdict (AC3) ----------------------------------------------------------


def board_for(
    kind: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    mode: str = "strict",
    judgement: str = "strict",
) -> RunDir:
    """A run whose verdict is `kind` (`VERDICT/confidence` or an UNVERIFIED cause), in report
    mode `mode` and judgement `judgement` (`open` needs mode `agent`)."""
    if kind.startswith("AI_GENERATED"):
        run = new_run(tmp_path, capsys, "event", mode=mode, judgement=judgement)
        computed(run, capsys, ["C2PA_AI"], target="H:ai_generated", direction="supports")
        if kind.endswith("high"):
            computed(run, capsys, [], target="H:ai_generated", direction="supports", strength=10)
    elif kind.startswith("MANIPULATED"):
        run = new_run(tmp_path, capsys, "event", mode=mode, judgement=judgement)
        computed(run, capsys, ["LOCAL_EDIT"], target="H:manipulated", direction="supports",
                 origin="domain:a-site.com")  # fmt: skip
        if kind.endswith("high"):
            computed(run, capsys, ["LOCAL_EDIT"], target="H:manipulated", direction="supports",
                     strength=10, origin="domain:b-site.org")  # fmt: skip
    elif kind.startswith("OUT_OF_CONTEXT"):
        run = new_run(tmp_path, capsys, "time", mode=mode, judgement=judgement)
        computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
        if kind.endswith("high"):
            computed(run, capsys, ["EARLIER_COPY"], strength=10, origin="domain:b-site.org")
    elif kind.startswith("AUTHENTIC"):
        run = new_run(tmp_path, capsys, "time", mode=mode, judgement=judgement)
        computed(run, capsys, ["C2PA_CAPTURE"], target="H:authentic", direction="supports")
        computed(run, capsys, ["C2PA_CAPTURE"], target="C1", direction="supports")
        if kind.endswith("high"):
            computed(run, capsys, [], target="H:authentic", direction="supports", strength=10)
            computed(run, capsys, [], target="C1", direction="supports", strength=10)
    elif kind == "UNVERIFIED/conflict":
        run = new_run(tmp_path, capsys, "time", mode=mode, judgement=judgement)
        computed(run, capsys, ["ORIGIN_TRACED"], target="H:authentic", direction="supports")
        computed(run, capsys, ["META_AI"], target="H:ai_generated", direction="supports",
                 strength=5)  # fmt: skip
    elif kind == "UNVERIFIED/predicate_error":
        run = new_run(tmp_path, capsys, "time", mode=mode, judgement=judgement)
        register_gate(TEST_SCHEMA, raises_on_meta_ai)
        computed(run, capsys, ["META_AI"], target="H:ai_generated", direction="supports",
                 strength=5)  # fmt: skip
    else:  # UNVERIFIED/missing: one weak read item, no gate
        run = new_run(tmp_path, capsys, "time", mode=mode, judgement=judgement)
        read_item(run, capsys)
    verdict(run, capsys)
    return run


VERDICT_CASES = [
    ("AI_GENERATED/high", "AI_GENERATED", "high"),
    ("AI_GENERATED/medium", "AI_GENERATED", "medium"),
    ("MANIPULATED/high", "MANIPULATED", "high"),
    ("MANIPULATED/medium", "MANIPULATED", "medium"),
    ("OUT_OF_CONTEXT/high", "OUT_OF_CONTEXT", "high"),
    ("OUT_OF_CONTEXT/medium", "OUT_OF_CONTEXT", "medium"),
    ("AUTHENTIC/high", "AUTHENTIC", "high"),
    ("AUTHENTIC/medium", "AUTHENTIC", "medium"),
    ("UNVERIFIED/conflict", "UNVERIFIED", "none"),
    ("UNVERIFIED/predicate_error", "UNVERIFIED", "none"),
    ("UNVERIFIED/missing", "UNVERIFIED", "none"),
]


@pytest.mark.parametrize(
    ("kind", "expected", "confidence"), VERDICT_CASES, ids=[c[0] for c in VERDICT_CASES]
)
def test_ac3_each_verdict_renders_its_sentence_and_what_it_does_not_mean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str, expected: str, confidence: str
) -> None:
    run = board_for(kind, tmp_path, capsys)
    doc, md, out = make_report(run, capsys)
    r = doc.result
    assert (r.verdict.verdict, r.verdict.confidence) == (expected, confidence)
    sentence = VERDICT_SENTENCES[(expected, confidence)]  # type: ignore[index]  # parametrised as plain strings
    assert r.verdict.not_meaning == NOT_MEANING[expected]  # type: ignore[index]  # parametrised as plain strings
    if expected == "UNVERIFIED":  # G12 (M6-15): "not decided", a direction when a note shows one
        sentence = r.verdict.sentence
        assert sentence.startswith("Not decided: ")
        assert f"**Verdict: UNVERIFIED** (not decided). {sentence}" in md
        assert "confidence" not in md.split("## 2.")[0]
    else:
        assert r.verdict.sentence == sentence
        assert f"**{expected}** (confidence: {confidence}). {sentence}" in md
    assert NOT_MEANING[expected] in md  # type: ignore[index]  # parametrised as plain strings
    assert sentence in out
    kinds = {n.kind for n in r.why.notes}
    if kind == "UNVERIFIED/conflict":
        assert "conflict" in kinds
        assert r.verdict.integrity == "CONFLICT"
    if kind == "UNVERIFIED/predicate_error":
        assert "predicate_error" in kinds
    if expected == "UNVERIFIED":
        assert r.missing
        assert all(row.hint for row in r.missing)
        assert "## 4. What is missing" in md
        assert r.why.deciding == []
    else:
        assert r.why.deciding


def test_ac3_every_verdict_and_confidence_has_one_template() -> None:
    pairs = {
        (v, c) for v in VERDICTS for c in (("none",) if v == "UNVERIFIED" else ("high", "medium"))
    }
    assert set(VERDICT_SENTENCES) == pairs
    assert set(NOT_MEANING) == set(VERDICTS)
    assert all(s.endswith(".") for s in [*VERDICT_SENTENCES.values(), *NOT_MEANING.values()])


# --- AC1: only a current verdict is rendered -----------------------------------------------------


@pytest.fixture
def ooc_board(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    return board_for("OUT_OF_CONTEXT/medium", tmp_path, capsys)


@pytest.mark.parametrize(
    "change", ["missing", "board_changed", "cited_file", "uncited_timeline", "hand_edit"]
)
def test_ac1_a_missing_or_stale_verdict_is_exit_1_and_writes_nothing(
    ooc_board: RunDir, capsys: pytest.CaptureFixture[str], change: str
) -> None:
    run = ooc_board
    path = run.path / VERDICT_FILE
    if change == "missing":
        path.unlink()
    elif change == "board_changed":
        ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "other",
                        "--text", "Another claim."], capsys)  # fmt: skip
    elif change == "cited_file":
        cited = run.path / load_board(run).evidence[0].file
        cited.write_text(cited.read_text("utf-8").replace("EARLIER_COPY", "NEAR_DUP"), "utf-8")
    elif change == "uncited_timeline":
        # A latest firstseen record of the run whose tags are unknown: the verdict derived now
        # is UNVERIFIED (ADR-0025 section 7), though no input hash of verdict.json changed.
        write_test_output(run, "timeline/late.json", {"not": "a timeline"},
                          schema="irr.firstseen/1")  # fmt: skip
    else:
        data = json.loads(path.read_text("utf-8"))
        data["result"]["confidence"] = "high"
        path.write_text(json.dumps(data), "utf-8")
    before = snapshot(run)
    code, _, err = cli(report.main, ["--run", str(run.path), "--search-skipped", "declined"],
                       capsys)  # fmt: skip
    assert code == 1, err
    assert "run board.py verdict first" in err
    assert snapshot(run) == before


# --- AC2: the offline case and the walkthrough boards match their golden reports ---------------


def normalise(markdown: str) -> str:
    """The skill version and the verdict's sha256 vary across releases and clocks."""
    markdown = re.sub(r"(sha256 of verdict\.json: )[0-9a-f]{64}", r"\1<sha256>", markdown)
    return re.sub(r"(Skill version: ).*", r"\1<version>", markdown)


def check_golden(name: str, markdown: str) -> None:
    path = GOLDEN / f"{name}.md"
    text = normalise(markdown)
    if os.environ.get("IRR_UPDATE_GOLDEN") == "1":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8", newline="\n")
    assert path.is_file(), f"{path} is missing: run with IRR_UPDATE_GOLDEN=1"
    assert text == path.read_text("utf-8"), f"{name}: report.md differs from {path}"


@pytest.fixture
def ooc_case(tmp_path: Path, no_real_network: None, monkeypatch: pytest.MonkeyPatch) -> RunDir:
    """The offline case, its run made in report mode strict."""
    clear_gates_for_tests()
    monkeypatch.setenv("IRR_OFFLINE", "1")
    monkeypatch.setenv("IRR_REPORT", "strict")
    outcomes = run_case.run_case(OOC, keep=tmp_path / "kept")
    assert outcomes[0].verdict is not None
    assert outcomes[0].verdict["verdict"] == "OUT_OF_CONTEXT"
    return RunDir.open(tmp_path / "kept" / "main" / "20260101T000000Z-0000000a")


@pytest.mark.slow
def test_ac2_the_offline_case_matches_its_golden_report(
    ooc_case: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    doc, md, out = make_report(ooc_case, capsys, skipped=None)
    check_golden("ooc-0001", md)
    assert md.startswith("Report mode: strict")
    assert [h for h in md.splitlines() if h.startswith("## ")] == [
        "## 1. Verdict", "## 2. Claimed context", "## 3. Why", "## 4. What is missing",
        "## 5. Earliest copies", "## 6. Evidence", "## 7. Searches run", "## 8. Evidence image",
        "## 9. Credits and limits", "## 10. Run",
    ]  # fmt: skip
    r = doc.result
    assert r.verdict.verdict == "OUT_OF_CONTEXT"
    [timeline] = r.copies.timelines
    assert [(c.candidate, c.archived_at, c.domain, c.earliest) for c in timeline.copies] == [
        ("M2", "2015-03-01T12:00:00Z", "example.org", True)
    ]
    [search] = r.searches.reverse
    assert (search.mode, search.status, search.candidates, search.copies, search.ran) == (
        "import", "ok", 2, 1, True
    )  # fmt: skip
    assert r.searches.skip_notice is None
    assert r.searches.browser_only_notice is None
    assert out.splitlines()[-1].endswith(REPORT_MD)
    # The record validates and lists what it read.
    raw = json.loads((ooc_case.path / REPORT_JSON).read_text("utf-8"))
    assert raw["schema"] == SCHEMA
    assert {i["path"] for i in raw["inputs"]} >= {
        VERDICT_FILE, "board.json", "timeline/firstseen.json", "search/revsearch-manual.json",
        "match/match.json",
    }  # fmt: skip
    assert read_ledger(ooc_case)[-1].schema_ == SCHEMA
    # Determinism: a second report of the same verdict gives the same result.
    second, md2, _ = make_report(ooc_case, capsys, skipped=None)
    assert second.result == r
    assert md2 == md


WALKTHROUGH_WITH_VERDICT = [s for s in board_demo.SCENARIOS if s.number != 6]


@pytest.mark.parametrize("scenario", WALKTHROUGH_WITH_VERDICT, ids=lambda s: f"scenario-{s.number}")
def test_ac2_the_walkthrough_boards_match_their_golden_reports(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    scenario: board_demo.Scenario,
) -> None:
    clear_gates_for_tests()
    board_demo.register_demo_gates()
    monkeypatch.setenv("IRR_REPORT", "strict")
    monkeypatch.setenv("IRR_JUDGEMENT", "strict")  # report strict needs it settled (M8-02)
    demo = board_demo.start(tmp_path, scenario.number)
    scenario.build(demo)
    doc, md, _ = make_report(demo.run, capsys)
    check_golden(f"walkthrough-{scenario.number}", md)
    assert doc.result.searches.skip_reason == "declined"


# --- AC4: every missing: note form has a hint ----------------------------------------------------

# Sample values for the expressions board_rules formats into `missing:` notes. An expression not
# listed fails the test: a new note form needs a sample here and a row in MISSING_HINTS.
SAMPLES: dict[str, tuple[str, ...]] = {
    "status": ("AI_GENERATED", "MANIPULATED", "AUTHENTIC"),
    "target": ("H:ai_generated", "H:manipulated", "H:authentic"),
    "_T_TEXT": ("2.303",),
    "_is_text(view, target)": ("it is 0.000 (ratio 1)",),
    "_is_text(view, other)": ("it is 3.000 (ratio 20)",),
    "_is_text(view, claim.id)": ("it is 0.000 (ratio 1)",),
    "other": ("H:manipulated", "H:ai_generated"),
    "_ratio_text(view.support[other])": ("20",),
    "_or_list(tags)": ("EARLIER_COPY, CONTEXT_CONTRA or FACTCHECK_MATCH",),
    "claim.id": ("C1",),
    "claim.kind": ("time", "place", "event"),
    "older.file": ("timeline/firstseen.json",),
    "older.candidate": ("M2",),
    "older.archived_at": ("2015-03-01T12:00:00Z",),
    "first.candidate": ("M3",),
    "first.file": ("timeline/firstseen.json",),
    "where": ("input/a.jpg (E1)",),
    "c.file": ("match/match-1a2b3c4d.json",),
    "c.candidate": ("M2",),
    "', '.join(errors)": ("E1, timeline/x.json",),
}


def _forms(node: ast.AST) -> list[ast.Constant | ast.JoinedStr]:
    """Every string literal or f-string of board_rules.py that starts with "missing: "."""
    found: list[ast.Constant | ast.JoinedStr] = []
    inside = {id(v) for j in ast.walk(node) if isinstance(j, ast.JoinedStr) for v in j.values}
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if id(child) in inside:
                continue
            if child.value.startswith("missing: "):
                found.append(child)
        elif isinstance(child, ast.JoinedStr):
            first = child.values[0] if child.values else None
            if isinstance(first, ast.Constant) and str(first.value).startswith("missing: "):
                found.append(child)
    return found


def _samples(form: ast.Constant | ast.JoinedStr) -> list[str]:
    if isinstance(form, ast.Constant):
        return [str(form.value)]
    parts: list[tuple[str, ...]] = []
    for value in form.values:
        if isinstance(value, ast.Constant):
            parts.append((str(value.value),))
        else:
            assert isinstance(value, ast.FormattedValue)
            source = ast.unparse(value.value)
            assert source in SAMPLES, f"no sample for {{{source}}} in a missing: note"
            parts.append(SAMPLES[source])
    return ["".join(p) for p in itertools.product(*parts)]


def test_ac4_every_missing_note_form_of_board_rules_has_exactly_one_hint() -> None:
    source = (REPO_ROOT / "skills/is-it-really-real/scripts/irr_common/board_rules.py").read_text(
        "utf-8"
    )
    tree = ast.parse(source)
    # Parts joined by `+` start with the f-string form; a nested JoinedStr inside a BinOp is
    # found by ast.walk as well.
    forms = _forms(tree)
    assert len(forms) >= 17
    for form in forms:
        for sample in _samples(form):
            matching = [p for p, _ in MISSING_HINTS if re.search(p, sample)]
            assert len(matching) == 1, f"{sample!r} matches {matching}"
            assert missing_hint(sample)


def test_ac4_real_missing_notes_find_their_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("UNVERIFIED/missing", tmp_path, capsys)
    doc, md, _ = make_report(run, capsys)
    notes = [n.text for n in doc.result.why.notes if n.kind == "missing"]
    assert notes
    assert all(missing_hint(n) for n in notes)
    assert "What would settle it:" in md


# --- AC8: searches ---------------------------------------------------------------------------


def revsearch(
    run: RunDir,
    rel: str,
    *,
    mode: str,
    engine: str | None = "bing",
    candidates: int = 0,
    outcome: str | None = None,
) -> InputRef:
    subject = load_board(run).subject_files[0]
    rows = [
        {"id": f"K{i}", "engine": engine or "manual", "rank": i,
         "page_url": f"https://site{i}.example.com/p", "image_url": None,
         "page_domain": f"site{i}.example.com", "title": None, "crawl_date": None,
         "imported": mode == "import"}
        for i in range(1, candidates + 1)
    ]  # fmt: skip
    browser = None
    if mode == "browser":
        browser = {"parser": "bing-web/1", "browser": None, "browser_version": None,
                   "headless": None, "outcome": outcome or "ok", "page": None,
                   "screenshot": None}  # fmt: skip
    result = {"subject": subject.model_dump(), "upload": None, "links": [], "candidates": rows,
              "engine": engine, "mode": mode, "browser": browser}  # fmt: skip
    tool = "browsersearch" if mode == "browser" else "revsearch"
    return write_test_output(run, rel, result, schema="irr.revsearch/1", tool=tool)


def match_record(run: RunDir, search: InputRef, classes: list[str]) -> None:
    subject = load_board(run).subject_files[0]
    fetch = InputRef(path="fetch/f.json", sha256="b" * 64)
    rows = [
        {"id": f"M{i}", "image": {"path": f"pages/images/{i}.jpg", "sha256": "c" * 64},
         "fetch": fetch.model_dump(), "candidate": {"revsearch_sha256": search.sha256,
                                                    "id": f"K{i}"},
         "page_url": None, "image_url": f"https://site{i}.example.com/i.jpg", "class": cls,
         "keyframe": None, "phash_distance": None, "dhash_distance": None, "alignment": None,
         "local_difference": None, "flat": False}
        for i, cls in enumerate(classes, start=1)
    ]  # fmt: skip
    result = {"subject": subject.model_dump(), "candidates": rows, "thresholds": {}, "tools": {}}
    write_test_output(run, "match/m.json", result, schema="irr.match/1", tool="match")


@pytest.fixture
def search_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    return board_for("UNVERIFIED/missing", tmp_path, capsys)


@pytest.mark.parametrize("reason", ["declined", "no-provider"])
def test_ac8_without_a_search_record_the_skip_notice_gives_the_reason(
    search_run: RunDir, capsys: pytest.CaptureFixture[str], reason: str
) -> None:
    doc, md, out = make_report(search_run, capsys, skipped=reason)
    words = {"declined": "the person did not agree to the upload",
             "no-provider": "no search provider was available"}[reason]  # fmt: skip
    notice = SKIP_NOTICE_WORDS.format(reason=words)
    assert doc.result.searches.skip_notice == notice == skip_notice(reason)  # type: ignore[arg-type]  # parametrised as plain strings
    assert notice in md
    assert notice in out
    assert doc.result.searches.browser_only_notice is None


def test_ac8_without_a_search_record_the_flag_is_required(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    before = snapshot(search_run)
    code, _, err = cli(report.main, ["--run", str(search_run.path)], capsys)
    assert code == 2
    assert "--search-skipped" in err
    assert snapshot(search_run) == before


def test_ac8_a_links_record_is_no_search(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    revsearch(search_run, "search/links.json", mode="links", engine=None)
    assert cli(report.main, ["--run", str(search_run.path)], capsys)[0] == 2
    doc, _, _ = make_report(search_run, capsys, skipped="declined")
    [row] = doc.result.searches.reverse
    assert (row.mode, row.status, row.ran) == ("links", "links", False)
    assert doc.result.searches.skip_notice is not None


def test_ac8_bing_and_lens_blocked_give_the_failed_notice_not_the_browser_sentence(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    revsearch(search_run, "search/bing.json", mode="browser", outcome="blocked")
    revsearch(search_run, "search/lens.json", mode="browser", engine="google-lens",
              outcome="blocked")  # fmt: skip
    doc, md, _ = make_report(search_run, capsys, skipped="failed")
    s = doc.result.searches
    assert [(r.status, r.ran) for r in s.reverse] == [("blocked", False), ("blocked", False)]
    assert s.skip_notice == SKIP_NOTICE_WORDS.format(reason="every provider ended with an error")
    assert s.browser_only_notice is None
    assert BROWSER_ONLY not in md


def test_ac8_failed_without_a_failed_search_is_exit_2(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    revsearch(search_run, "search/links.json", mode="links", engine=None)
    code, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                     "failed"], capsys)  # fmt: skip
    assert code == 2
    assert "no failed search" in err


def test_ac8_a_browser_search_without_a_copy_gives_the_browser_only_sentence(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    search = revsearch(search_run, "search/bing.json", mode="browser", candidates=2)
    match_record(search_run, search, ["different", "different"])
    doc, md, _ = make_report(search_run, capsys, skipped=None)
    s = doc.result.searches
    assert [(r.status, r.candidates, r.copies, r.ran) for r in s.reverse] == [("ok", 2, 0, True)]
    assert s.browser_only_notice == BROWSER_ONLY
    assert BROWSER_ONLY in md
    assert s.skip_notice is None


def test_ac8_a_browser_search_with_a_copy_gives_no_browser_only_sentence(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    search = revsearch(search_run, "search/bing.json", mode="browser", candidates=2)
    match_record(search_run, search, ["different", "near_duplicate"])
    # ADR-0032 Q6: a copy no timeline dates is a missing: note, so the verdict is derived again.
    verdict(search_run, capsys)
    doc, _, _ = make_report(search_run, capsys, skipped=None)
    assert doc.result.searches.reverse[0].copies == 1
    assert doc.result.searches.browser_only_notice is None


def test_ac8_an_api_search_that_ran_gives_neither_notice(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    revsearch(search_run, "search/vision.json", mode="api", engine="vision", candidates=0)
    doc, _, _ = make_report(search_run, capsys, skipped=None)
    s = doc.result.searches
    assert [(r.status, r.ran) for r in s.reverse] == [("no_results", True)]
    assert s.skip_notice is None
    assert s.browser_only_notice is None
    code, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                     "declined"], capsys)  # fmt: skip
    assert code == 2  # a reason when a search ran would state a false reason
    assert "ran" in err


def test_ac8_fact_check_records_are_listed(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    result: dict[str, Any] = {"mode": "links", "query": None, "image_url": None, "language": None,
              "links": [], "reviews": [], "tools": {"factcheckers_sha256": "d" * 64}}  # fmt: skip
    write_test_output(search_run, "factcheck/links.json", result, schema="irr.factcheck/1",
                      tool="factcheck")  # fmt: skip
    doc, md, _ = make_report(search_run, capsys)
    assert [(f.mode, f.reviews) for f in doc.result.searches.factchecks] == [("links", 0)]
    assert "| factcheck/links.json | links | 0 |" in md


def factcheck_import(run: RunDir, reviews: int) -> None:
    """An `irr.factcheck/1` record of mode `import` (M8-07): review pages found by text."""
    rows = [{"id": f"K{i}", "url": f"https://fullfact.org/online/review-{i}/", "claim_text": None,
             "claimant": None, "claim_date": None, "publisher_name": None,
             "publisher_site": None, "title": None, "textual_rating": None, "review_date": None,
             "language": None, "listed_publisher": "Full Fact"}
            for i in range(1, reviews + 1)]  # fmt: skip
    result: dict[str, Any] = {"mode": "import", "query": None, "image_url": None,
              "language": None, "links": [], "reviews": rows,
              "tools": {"factcheckers_sha256": "d" * 64}}  # fmt: skip
    write_test_output(run, "factcheck/import.json", result, schema="irr.factcheck/1",
                      tool="factcheck")  # fmt: skip


def test_m8_07_a_review_import_is_no_reverse_search(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """M8-07 AC7: a failed Bing search and review pages imported as a fact-check record: the
    run still says that no reverse search ran (`--search-skipped failed` is accepted), and the
    import is listed as a fact-check search with its reviews."""
    revsearch(search_run, "search/bing.json", mode="browser", outcome="parse_failed")
    factcheck_import(search_run, 2)
    doc, md, _ = make_report(search_run, capsys, skipped="failed")
    s = doc.result.searches
    assert [(r.status, r.ran) for r in s.reverse] == [("parse_failed", False)]
    assert s.skip_notice == SKIP_NOTICE_WORDS.format(reason="every provider ended with an error")
    assert [(f.mode, f.reviews) for f in s.factchecks] == [("import", 2)]
    assert "| factcheck/import.json | import | 2 |" in md
    assert "No fact-check record is a reverse search." in md


def test_m8_08_a_text_search_answer_is_a_search_that_did_not_run(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """M8-08 AC7: a run whose only reverse search ended `text_search` shows it in the table as
    a search that did not run and accepts `--search-skipped failed`."""
    revsearch(search_run, "search/bing.json", mode="browser", outcome="text_search")
    doc, md, _ = make_report(search_run, capsys, skipped="failed")
    s = doc.result.searches
    assert [(r.status, r.ran) for r in s.reverse] == [("text_search", False)]
    assert s.skip_notice == SKIP_NOTICE_WORDS.format(reason="every provider ended with an error")
    assert "| text_search | 0 |" in md


def test_m8_07_a_revsearch_import_of_reviews_would_hide_the_failed_search(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """Why M8-07 moved review pages off `revsearch.py import --engine manual`: such a record
    counts as a reverse search that ran, so the failed search can no longer be stated."""
    revsearch(search_run, "search/bing.json", mode="browser", outcome="parse_failed")
    revsearch(search_run, "search/manual.json", mode="import", engine="manual", candidates=1)
    code, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                     "failed"], capsys)  # fmt: skip
    assert code == 2
    assert "ran" in err


def test_m8_07_the_fact_check_sentence_shows_only_with_a_fact_check_record(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    _, md, _ = make_report(search_run, capsys)
    assert "No fact-check record is a reverse search." not in md


def test_ac8_a_search_record_changed_since_recorded_is_exit_2(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    revsearch(search_run, "search/vision.json", mode="api", engine="vision")
    path = search_run.path / "search" / "vision.json"
    path.write_text(path.read_text("utf-8").replace('"api"', '"api" '), "utf-8")
    code, _, err = cli(report.main, ["--run", str(search_run.path)], capsys)
    assert code == 2
    assert "not the file the ledger records" in err


# --- AC9: a cited match row near a limit or not confirmed ---------------------------------------


def test_ac9_match_row_sentences_for_unmatched_reason_and_near_threshold() -> None:
    row = MatchCandidate.model_validate(
        {"id": "M1", "image": {"path": "pages/images/1.jpg", "sha256": "c" * 64},
         "fetch": {"path": "fetch/f.json", "sha256": "b" * 64}, "candidate": None,
         "page_url": None, "image_url": "https://a.example.com/i.jpg", "class": "different",
         "keyframe": None, "phash_distance": None, "dhash_distance": None, "alignment": None,
         "local_difference": None, "flat": False, "unmatched_reason": "pixels_differ",
         "near_threshold": True}
    )  # fmt: skip
    shown = _match_row(row)
    assert (shown.unmatched_reason, shown.near_threshold) == ("pixels_differ", True)
    assert shown.sentence == f"{UNMATCHED['pixels_differ']}; {NEAR_LIMIT}"
    plain = _match_row(row.model_copy(update={"unmatched_reason": None, "near_threshold": False}))
    assert plain.sentence is None


@pytest.mark.slow
def test_ac9_a_cited_different_row_shows_why_it_was_not_confirmed(
    ooc_case: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    match = json.loads((ooc_case.path / "match" / "match.json").read_text("utf-8"))
    reason = match["result"]["candidates"][0]["unmatched_reason"]
    assert match["result"]["candidates"][0]["class"] == "different"
    add(ooc_case, capsys, target="C1", direction="supports", kind="inferred", strength=1,
        file="match/match.json", pointer="/result/candidates/0", origin="agent",
        why="The other picture is not this one.")  # fmt: skip
    verdict(ooc_case, capsys)
    doc, md, _ = make_report(ooc_case, capsys, skipped=None)
    row = next(e for e in doc.result.evidence if e.id == "E2")
    assert row.match is not None
    assert (row.match.match_class, row.match.unmatched_reason) == ("different", reason)
    assert row.match.sentence == UNMATCHED[reason]
    assert f"E2, cited row M1: class different; {UNMATCHED[reason]}" in md


@pytest.mark.parametrize("failed", [True, False], ids=["failed-lookup", "flagged-row"])
def test_m6_21_a_hold_from_a_failed_lookup_says_to_run_firstseen_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], failed: bool
) -> None:
    """M6-21 (ADR-0030 section 10): the cited earliest copy says "AI" while a whole copy's
    archive lookup failed: the item's `NEAR_LIMIT_HOLD` row says to run `firstseen.py` again
    once the archive answers. A hold from a flagged row alone keeps the general reason, which
    no longer says only "a row decided near a limit"."""
    from tests.test_board_timeline import AI, CREDIT, T11, cand, rec

    run = new_run(tmp_path, capsys, "event")
    m2 = cand("M2", "recompressed", T11, ai_statements=[AI], near_threshold=not failed)
    m1 = cand("M1", "recompressed", None, archive_status="unavailable", attributions=[CREDIT])
    record = rec(m1, m2) if failed else rec(m2)
    write_test_output(run, "timeline/firstseen.json", record, schema="irr.firstseen/1")
    add(run, capsys, target="H:ai_generated", direction="supports", kind="computed",
        strength=20, file="timeline/firstseen.json", pointer="/result/earliest",
        family="firstseen", origin="domain:site-m2.com")  # fmt: skip
    verdict(run, capsys)
    doc, md, _ = make_report(run, capsys)
    [row] = [t for t in doc.result.evidence[0].tags if t.tag == "NEAR_LIMIT_HOLD"]
    assert not row.counted
    # M6-23 (ADR-0030 section 13): the failed credited copy puts TRACED_HOLD on the same item
    traced = [t for t in doc.result.evidence[0].tags if t.tag == "TRACED_HOLD"]
    assert [(t.counted, t.reason) for t in traced] == (
        [(False, TAG_NEVER_A_GATE["TRACED_HOLD"])] if failed else []
    )
    expected = NEAR_LIMIT_HOLD_LOOKUP if failed else TAG_NEVER_A_GATE["NEAR_LIMIT_HOLD"]
    assert row.reason == expected
    assert ("Run firstseen.py again when the archive can be reached" in md) is failed
    assert (
        "a copy of unknown order or a failed archive lookup" in TAG_NEVER_A_GATE["NEAR_LIMIT_HOLD"]
    )


# --- AC10: the Open-Meteo credit --------------------------------------------------------------


def test_ac10_a_weather_record_gives_the_open_meteo_credit(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    doc, md, _ = make_report(search_run, capsys)
    assert doc.result.credits == []
    assert OPEN_METEO_CREDIT not in md
    write_test_output(search_run, "context/weather.json", {"stand-in": True},
                      schema="irr.weather/1")  # fmt: skip
    doc, md, _ = make_report(search_run, capsys)
    assert [(c.text, c.url) for c in doc.result.credits] == [(OPEN_METEO_CREDIT, OPEN_METEO_URL)]
    assert f"- {OPEN_METEO_CREDIT}: <{OPEN_METEO_URL}>" in md


# --- AC11: the evidence image ------------------------------------------------------------------


@pytest.mark.slow
def test_ac11_a_current_evidence_image_is_embedded_and_a_stale_one_is_not(
    ooc_case: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    ok(evidence.main, ["--run", str(ooc_case.path)], capsys)
    doc, md, _ = make_report(ooc_case, capsys, skipped=None)
    assert doc.result.evidence_image is not None
    assert doc.result.evidence_image.path == "report/evidence.jpg"
    assert "![The evidence image](<evidence.jpg>)" in md
    assert "report/evidence.json" in {i.path for i in doc.inputs}
    # The board moves on and the verdict is made again: the image was drawn from the old one.
    ok(board.main, ["claim", "add", "--run", str(ooc_case.path), "--kind", "other",
                    "--text", "Another claim."], capsys)  # fmt: skip
    verdict(ooc_case, capsys)
    doc, md, _ = make_report(ooc_case, capsys, skipped=None)
    assert doc.result.evidence_image is None
    assert EVIDENCE_IMAGE_NOT_MADE in md
    assert "![" not in md


# --- AC12: the ORIGIN_TRACED conflict note (B-142) ------------------------------------------------


def test_ac12_the_origin_traced_conflict_note_says_the_copy_carries_a_credit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("UNVERIFIED/conflict", tmp_path, capsys)
    doc, md, _ = make_report(run, capsys)
    [note] = [n.text for n in doc.result.why.notes if n.kind == "conflict"]
    assert "the earliest copy carries a credit" in note
    assert "a person's capture" not in note
    assert "the earliest copy carries a credit" in md


# --- AC13: irr.report/1 is never evidence; the script contract -----------------------------------


def test_ac13_the_report_cannot_be_cited(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    make_report(search_run, capsys)
    for kind in ("computed", "inferred"):
        code, _, err = cli(board.main, ["evidence", "add", "--run", str(search_run.path),
                                        "--target", "C1", "--direction", "supports", "--kind",
                                        kind, "--strength", "2", "--file", REPORT_JSON,
                                        "--family", "report", "--origin", "subject", "--why",
                                        "The report says so."], capsys)  # fmt: skip
        assert code == 2, kind
        assert "board's own outputs" in err or "board's own output" in err
    # A copy outside report/ is still the board's own output by its schema.
    shutil.copy(search_run.path / REPORT_JSON, search_run.path / "out-copy.json")
    code, _, err = cli(board.main, ["evidence", "add", "--run", str(search_run.path), "--target",
                                    "C1", "--direction", "supports", "--kind", "inferred",
                                    "--strength", "2", "--file", "out-copy.json", "--origin",
                                    "agent", "--why", "The report says so."], capsys)  # fmt: skip
    assert code == 2
    assert "irr.report/1" in err


@pytest.mark.parametrize(
    ("out", "code"),
    [("search/r.json", 4), ("report/verdict.json", 4), ("report/evidence.json", 4),
     ("report/r.txt", 4), ("../r.json", 4), ("report/report.JSON", 4),
     ("report/second.json", 0)],
)  # fmt: skip
def test_ac13_out_must_name_a_record_under_report(
    search_run: RunDir, capsys: pytest.CaptureFixture[str], out: str, code: int
) -> None:
    before = snapshot(search_run)
    got, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                    "declined", "--out", out], capsys)  # fmt: skip
    assert got == code, err
    if code:
        assert snapshot(search_run) == before
    else:
        assert (search_run.path / "report" / "second.md").is_file()


def test_b227_report_must_be_spelled_so_on_every_platform(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """`REPORT/r.json` is exit 4 also where the file system ignores case (Windows resolved it
    to the existing `report/` and accepted it, Linux refused it; B-227), relative or absolute."""
    before = snapshot(search_run)
    for out in ("REPORT/r.json", str(search_run.path / "Report" / "r.json")):
        got, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                        "declined", "--out", out], capsys)  # fmt: skip
        assert got == 4, err
        assert "--out must name a file under report/" in err
    assert snapshot(search_run) == before


def test_b227_a_folder_that_resolves_to_report_is_read_by_its_typed_name(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """What Windows does to `REPORT/` (it resolves to `report/`), a link does on Linux: the
    resolved path lies under `report/`, the typed one does not, so it is exit 4 (B-227)."""
    try:
        (search_run.path / "REPORT").symlink_to(
            search_run.path / "report", target_is_directory=True
        )
    except OSError:
        pytest.skip("symlinks are not available")
    before = snapshot(search_run)
    got, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                    "declined", "--out", "REPORT/r.json"], capsys)  # fmt: skip
    assert got == 4, err
    assert snapshot(search_run) == before


def test_b227_git_bash_forms_are_exit_4_on_every_platform(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """`/c/...` and `/tmp/...` that reach the script unconverted are not mapped: they lead
    outside the run on Linux and on Windows alike."""
    before = snapshot(search_run)
    for out in msys_spellings(search_run.path / "report" / "r.json"):
        got, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                        "declined", "--out", out], capsys)  # fmt: skip
        assert got == 4, (out, err)
    assert snapshot(search_run) == before


def test_b227_a_prefix_that_leads_into_the_run_is_accepted(
    search_run: RunDir, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """Only the part inside the run is read for its spelling: `../<run-id>/report/...` and an
    absolute path through a linked runs folder are accepted."""
    outs = [f"../{search_run.path.name}/report/back.json"]
    link = tmp_path / "linked-runs"
    try:
        link.symlink_to(search_run.path.parent, target_is_directory=True)
        outs.append(str(link / search_run.path.name / "report" / "linked.json"))
    except OSError:
        pass  # no symlinks on this machine: the climbing form is still checked
    for out in outs:
        got, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                        "declined", "--out", out], capsys)  # fmt: skip
        assert got == 0, (out, err)
        assert (search_run.path / "report" / Path(out).name).with_suffix(".md").is_file()


def test_ac13_help_says_what_the_report_means_and_does_not_mean(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, _ = cli(report.main, ["--help"], capsys)
    assert code == 0
    text = " ".join(out.split())
    assert "not that it proves the media or its context genuine or false" in text
    assert "not that the media is fake" in text


def test_ac13_a_run_that_does_not_exist_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, _ = cli(report.main, ["--run", str(tmp_path / "nope")], capsys)
    assert code == 2


def test_b225_no_other_schema_is_written_under_report(
    search_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    from irr_common.cli import RefusedError

    with pytest.raises(RefusedError, match=r"under report/"):
        write_test_output(search_run, "report/fake.json", {"tags": []})
    with pytest.raises(RefusedError, match=r"under report/"):
        write_test_output(search_run, "Report/verdict.json", {"tags": []}, schema="irr.match/1")
    assert not (search_run.path / "report" / "fake.json").exists()


# --- AC17: the mode is the run's recorded setting --------------------------------------------


def test_ac17_a_setting_changed_after_init_does_not_change_the_mode(
    search_run: RunDir, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IRR_REPORT", "agent")
    doc, md, _ = make_report(search_run, capsys)
    assert doc.result.mode == "strict"
    assert md.startswith("Report mode: strict")


def test_section_4_lists_a_claim_left_unverified_under_a_decided_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Since M6-10 (ADR-0029) the board's `open:` note names the claim and what would decide
    it, with the open-claim hint; the report's own row is left for claims no note names."""
    from irr_common.report_text import OPEN_HINTS

    run = new_run(tmp_path, capsys, "time", "event")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    verdict(run, capsys)
    doc, md, _ = make_report(run, capsys)
    assert doc.result.verdict.verdict == "OUT_OF_CONTEXT"
    [row] = doc.result.missing
    assert row.note.startswith("open: C2 (event) is UNVERIFIED: SUPPORTED needs ")
    assert row.hint == OPEN_HINTS[0][1]
    assert "open: C2 (event) is UNVERIFIED" in md


def test_section_4_keeps_its_own_row_for_an_open_source_claim(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M6-10: the board writes `open:` notes for time, place and event claims only; an open
    `source` claim under a decided verdict keeps the report's own row."""
    from irr_common.report_text import CLAIM_OPEN_HINT, CLAIM_OPEN_NOTE

    run = new_run(tmp_path, capsys, "time", "source")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    verdict(run, capsys)
    doc, _, _ = make_report(run, capsys)
    assert doc.result.verdict.verdict == "OUT_OF_CONTEXT"
    assert [(m.note, m.hint) for m in doc.result.missing] == [
        (CLAIM_OPEN_NOTE.format(claim="C2", kind="source"), CLAIM_OPEN_HINT)
    ]


def test_the_walkthrough_shows_the_golden_report_of_scenario_2() -> None:
    text = (REPO_ROOT / "docs" / "BOARD-WALKTHROUGH.md").read_text("utf-8")
    block = re.search(r"<!-- report: scenario 2 -->\n````markdown\n(.*?)\n````", text, re.DOTALL)
    assert block is not None
    assert block.group(1) + "\n" == (GOLDEN / "walkthrough-2.md").read_text("utf-8")


# --- M6-02 review decisions (maintainer, 2026-11-23) ------------------------------------------


@pytest.mark.parametrize("schema", ["irr.revsearch/1", "irr.match/1", "irr.factcheck/1"])
def test_c4_a_search_record_from_another_tool_is_exit_2(
    search_run: RunDir, capsys: pytest.CaptureFixture[str], schema: str
) -> None:
    # A match record the board can read (ADR-0032 Q6 reads every latest match record).
    odd: dict[str, Any] = {"candidates": []} if schema == "irr.match/1" else {"anything": True}
    write_test_output(search_run, "search/odd.json", odd, schema=schema)
    before = snapshot(search_run)
    code, _, err = cli(report.main, ["--run", str(search_run.path), "--search-skipped",
                                     "declined"], capsys)  # fmt: skip
    assert code == 2
    assert "was recorded by test" in err
    assert snapshot(search_run) == before


@pytest.mark.parametrize(
    ("kind", "details"),
    [("OUT_OF_CONTEXT/medium", ["EARLIER_COPY"]), ("AI_GENERATED/medium", ["C2PA_AI"]),
     ("MANIPULATED/high", ["LOCAL_EDIT"]), ("AUTHENTIC/medium", ["C2PA_CAPTURE"]),
     ("UNVERIFIED/conflict", [])],
)  # fmt: skip
def test_b10_the_verdict_names_what_each_deciding_tag_rests_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], kind: str, details: list[str]
) -> None:
    from irr_common.report_text import TAG_SENTENCES

    run = board_for(kind, tmp_path, capsys)
    doc, md, _ = make_report(run, capsys)
    expected = [TAG_SENTENCES[t] for t in details]
    assert doc.result.verdict.details == expected
    for sentence in expected:
        assert sentence in md
    assert all("real" not in s.split() for s in doc.result.verdict.details)


def test_b10_out_of_context_with_an_authentic_capture_says_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from irr_common.report_text import CAPTURE_TOO, TAG_SENTENCES

    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["C2PA_CAPTURE"], target="H:authentic", direction="supports")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    verdict(run, capsys)
    doc, _, _ = make_report(run, capsys)
    r = doc.result.verdict
    assert (r.verdict, r.integrity) == ("OUT_OF_CONTEXT", "AUTHENTIC_CAPTURE")
    assert r.details == [TAG_SENTENCES["EARLIER_COPY"], CAPTURE_TOO]


def test_b10_every_tag_that_can_decide_has_a_sentence() -> None:
    # The tags that can satisfy a gate somewhere (board_rules' own table of where each counts).
    from irr_common.board_rules import _GATE_PLACES
    from irr_common.report_text import TAG_SENTENCES

    assert set(TAG_SENTENCES) == {str(t) for t in _GATE_PLACES}
