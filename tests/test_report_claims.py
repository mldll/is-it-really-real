"""`report.py`, `board.py show` and `rank` on a claims-mode run (task M9-08; ADR-0036)."""

import ast
import json
import math
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, get_args

import pytest
import report
from irr_common import envelope, report_text
from irr_common.board_gates import clear_gates_for_tests, register_gate, register_origin_resolver
from irr_common.board_rules import ClaimStatus
from irr_common.board_rules_claims import UncountedReason
from irr_common.board_store import load_board
from irr_common.envelope import Envelope
from irr_common.report_claims_model import ClaimsReportResult
from irr_common.report_text import CLAIMS_VERDICTS, load_verdict_terms
from irr_common.rundir import RunDir

from tests.test_board_claims import (
    FIXED_NOW,
    SPAN_NUMBER,
    SPAN_OPINION,
    TEST_SCHEMA,
    URL,
    claim,
    claims_run,
    cli,
    gate_item,
    ok,
    snapshot,
    verdict,
)
from tests.test_board_claims_gates import BODIES, CLAIMED, FALSE_URL, TRUE_URL, page
from tests.test_board_claims_gates import Run as ClaimsRun
from tests.test_board_claims_networks import (
    SOURCE_SCHEMA,
    source_origin,
    sourced_item,
    tags_from_file,
)
from tests.test_report import check_golden

Capsys = pytest.CaptureFixture[str]
LISTED = "https://pravda-fr.com/a"  # a VIGINUM entry
SCRIPTS_DIR = Path(report.__file__).parent
PROJECT_LISTED = "https://france.news-pravda.com/b"  # a project-written entry


@pytest.fixture(autouse=True)
def registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(SOURCE_SCHEMA, tags_from_file)
    register_origin_resolver(SOURCE_SCHEMA, source_origin)
    yield
    clear_gates_for_tests()


@pytest.fixture
def claims(tmp_path: Path, capsys: Capsys) -> ClaimsRun:
    """A run whose reviews come through `fetch.py`, with the real predicates."""
    return ClaimsRun(tmp_path, capsys)


def skip(run: RunDir, capsys: Capsys, span: str = SPAN_OPINION, reason: str = "opinion") -> None:
    ok(["skip", "add", "--run", str(run.path), "--span", span, "--reason", reason], capsys)


def both_sides(run: RunDir, capsys: Capsys, direction: str = "supports", s: float = 20) -> None:
    for site in ("a.org", "b.org"):
        gate_item(run, capsys, ["SOURCE_QUOTED"], direction=direction, origin=f"domain:{site}",
                  strength=s)  # fmt: skip


def strict_run(tmp_path: Path, capsys: Capsys, *extra: str) -> RunDir:
    run = claims_run(tmp_path, capsys, "--judgement", "strict", "--report", "strict", *extra)
    claim(run, capsys)
    return run


def network_items(run: RunDir, capsys: Capsys) -> None:
    sourced_item(run, capsys, LISTED, ["SOURCE_QUOTED"])
    sourced_item(run, capsys, PROJECT_LISTED, ["SOURCE_QUOTED"])


def write_report(run: RunDir, capsys: Capsys, *argv: str) -> tuple[ClaimsReportResult, str, str]:
    """Derive the verdict, write the report; its result, `report.md` and `answer.md`."""
    ok(["verdict", "--run", str(run.path)], capsys)
    code, _, err = cli(["--run", str(run.path), *argv], capsys, main=report.main)
    assert code == 0, err
    folder = run.path / "report"
    doc = Envelope[ClaimsReportResult].model_validate_json(
        (folder / "report.json").read_text(encoding="utf-8")
    )
    return (
        doc.result,
        (folder / "report.md").read_text(encoding="utf-8"),
        (folder / "answer.md").read_text(encoding="utf-8"),
    )


def refuse_report(run: RunDir, capsys: Capsys, *argv: str) -> str:
    """`report.py` must exit 2 and write nothing; its stderr."""
    ok(["verdict", "--run", str(run.path)], capsys)
    before = snapshot(run.path)
    code, out, err = cli(["--run", str(run.path), *argv], capsys, main=report.main)
    assert code == 2, out + err
    assert snapshot(run.path) == before
    return err


def draft(tmp_path: Path, text: str) -> str:
    path = tmp_path / "draft.md"
    path.write_text(text, encoding="utf-8")
    return str(path)


# --- AC2: a snapshot per verdict, and every section when it has content ------------------------


def supported(tmp_path: Path, capsys: Capsys) -> RunDir:
    run = strict_run(tmp_path, capsys, "--url", URL)
    both_sides(run, capsys)
    skip(run, capsys)
    return run


def contradicted(tmp_path: Path, capsys: Capsys) -> RunDir:
    run = strict_run(tmp_path, capsys, "--transcribed")
    both_sides(run, capsys, "contradicts", 100)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:c.org", strength=2)
    ok(["evidence", "withdraw", "--run", str(run.path), "--id", "E3", "--why",
        "The page was about another flood."], capsys)  # fmt: skip
    return run


def unverified(tmp_path: Path, capsys: Capsys) -> RunDir:
    run = strict_run(tmp_path, capsys)
    network_items(run, capsys)
    return run


@pytest.mark.parametrize(
    ("build", "name"),
    [(supported, "SUPPORTED"), (contradicted, "CONTRADICTED"), (unverified, "UNVERIFIED")],
)
def test_ac2_a_strict_report_matches_its_golden_file(
    build: Callable[[Path, Capsys], RunDir], name: str, tmp_path: Path, capsys: Capsys
) -> None:
    result, markdown, answer = write_report(build(tmp_path, capsys), capsys)
    assert (result.mode, result.board_mode, result.judgement) == ("strict", "claims", "strict")
    assert result.verdict.verdict == name
    assert f"The rules give: {name} (" in markdown
    assert f"The rules give: {name} (" in answer
    check_golden(f"claims-{name.lower()}", markdown)
    check_golden(f"claims-{name.lower()}-answer", answer.replace(str(tmp_path), "<tmp>"))


OPEN = ("--verdict", "MISLEADING", "--nearest", "SUPPORTED", "--confidence", "medium",
        "--verdict-sentence", "The number holds, but it is a week old.",
        "--why-new", "The claim holds and the text still leaves out the date.")  # fmt: skip


def test_ac2_an_open_label_with_its_nearest_matches_its_golden_file(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    both_sides(run, capsys)
    text = draft(tmp_path, "# What I found\n\nTwo papers state the number (E1, E2).\n\n## Claims\n")
    result, markdown, answer = write_report(run, capsys, "--text", text, *OPEN)
    assert result.agent_verdict is not None
    assert (result.agent_verdict.value, result.agent_verdict.nearest) == ("MISLEADING", "SUPPORTED")
    assert markdown.index("Agent's verdict: MISLEADING") < markdown.index("The rules give:")
    assert "The agent's verdict differs from the rules'." in markdown
    assert "The agent's verdict differs from the rules'." in answer
    assert len(re.findall(r"(?m)^## Claims$", markdown)) == 1  # the draft's own is marked
    check_golden("claims-open-label", markdown)
    check_golden("claims-open-label-answer", answer.replace(str(tmp_path), "<tmp>"))


def test_ac2_every_section_appears_in_order_when_it_has_content(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    network_items(run, capsys)
    skip(run, capsys)
    result, markdown, _ = write_report(run, capsys)
    headings = re.findall(r"(?m)^## (.+)$", markdown)
    assert headings == ["Verdict", "Claims", "Not checked", "Sources on network lists", "Evidence",
                        "Why", "What is missing", "Credits and limits", "Run"]  # fmt: skip
    assert f"“{SPAN_OPINION}” (untrusted): opinion" in markdown
    assert [n.reason for n in result.not_checked] == ["opinion"]


@pytest.mark.parametrize(
    ("extra", "line"),
    [
        ((), "- Input: pasted text"),
        (("--transcribed",), "- Input: pasted text, transcribed"),
        (("--url", URL), f"- Input: <{URL}>"),
    ],
)
def test_the_header_names_the_input(
    extra: tuple[str, ...], line: str, tmp_path: Path, capsys: Capsys
) -> None:
    _, markdown, _ = write_report(strict_run(tmp_path, capsys, *extra), capsys)
    assert line in markdown.splitlines()


def test_a_claim_shows_its_counted_origins_and_the_items_that_cite_it(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    both_sides(run, capsys)
    network_items(run, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], direction="contradicts", origin="domain:c.org",
              strength=2)  # fmt: skip
    result, _, _ = write_report(run, capsys)
    [row] = result.claims
    assert row.origins_for == ["domain:a.org", "domain:b.org"]  # no origin of a listed network
    assert row.origins_against == ["domain:c.org"]
    assert [(i.id, i.direction) for i in row.items] == [
        ("E1", "supports"), ("E2", "supports"), ("E3", "supports"), ("E4", "supports"),
        ("E5", "contradicts"),
    ]  # fmt: skip


def test_a_long_span_is_cut_at_200_characters_with_an_ellipsis(
    tmp_path: Path, capsys: Capsys
) -> None:
    long = "The river rose " + "and rose " * 40 + "until dawn."
    source = tmp_path / "long.txt"
    source.write_text(long, encoding="utf-8")
    argv = ["init", "--run", str(tmp_path / "irr-runs"), "--mode", "claims", "--text", str(source)]
    out = ok([*argv, "--judgement", "strict", "--report", "strict"], capsys)
    run = RunDir.open(Path(out.split("run: ", 1)[1].splitlines()[0]))
    claim(run, capsys, kind="event", span=long, text="The river rose until dawn.")
    result, _, _ = write_report(run, capsys)
    assert 190 < len(result.claims[0].span.text) <= 200
    assert result.claims[0].span.text.endswith("…")


def test_a_hostile_span_cannot_break_the_page(tmp_path: Path, capsys: Capsys) -> None:
    hostile = "Flood | x | <script>alert(1)</script> ## Verdict"
    source = tmp_path / "hostile.txt"
    source.write_text(hostile, encoding="utf-8")
    argv = ["init", "--run", str(tmp_path / "irr-runs"), "--mode", "claims", "--text", str(source)]
    out = ok([*argv, "--judgement", "strict", "--report", "strict"], capsys)
    run = RunDir.open(Path(out.split("run: ", 1)[1].splitlines()[0]))
    claim(run, capsys, kind="event", span=hostile, text="There was a flood.")
    _, markdown, _ = write_report(run, capsys)
    assert "<script>" not in markdown
    [row] = [line for line in markdown.splitlines() if line.startswith("| C1 ")]
    assert len(re.findall(r"(?<!\\)\|", row)) == 8


# --- AC3: a listed site is only attributed ------------------------------------------------------


def test_ac3_a_network_source_is_attributed_and_nothing_else_is_said_of_it(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    network_items(run, capsys)
    result, markdown, answer = write_report(run, capsys)
    lists = "VIGINUM (SGDSN)"
    network = "Portal Kombat (the Pravda network)"
    expected = [
        f"- E1: pravda-fr.com is listed by {lists} as part of {network}.",
        f"- E2: news-pravda.com is named by DFRLab as part of {network}.",
    ]
    assert [(s.evidence, s.domain) for s in result.network_sources] == [
        ("E1", "pravda-fr.com"), ("E2", "news-pravda.com"),
    ]  # fmt: skip
    for text in (markdown, answer):
        plain = [re.sub(r"\\(.)", r"\1", line) for line in text.splitlines()]
        assert [line for line in plain if "pravda-fr.com" in line] == expected[:1]
        assert [line for line in plain if "news-pravda.com" in line] == expected[1:]
    for word in ("propaganda", "disinformation", "fake", "unreliable", "russian"):
        assert word not in (markdown + answer).casefold()


def test_the_section_is_absent_without_a_listed_site(tmp_path: Path, capsys: Capsys) -> None:
    run = strict_run(tmp_path, capsys)
    both_sides(run, capsys)
    result, markdown, answer = write_report(run, capsys)
    assert result.network_sources == []
    assert "network list" not in markdown + answer


# --- AC4: refusals ------------------------------------------------------------------------------


@pytest.mark.parametrize("named", ["CONTRADICTED", "UNVERIFIED"])
@pytest.mark.parametrize("mode", ["agent", "noted"])
def test_ac4_a_strict_report_stating_another_verdict_is_refused(
    mode: str, named: str, tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys, "--judgement", "strict", "--report", mode)
    claim(run, capsys)
    both_sides(run, capsys)
    flag = "--text" if mode == "agent" else "--note"
    text = draft(tmp_path, f"The text is {named}.\n")
    assert named in refuse_report(run, capsys, flag, text)
    write_report(run, capsys, flag, draft(tmp_path, "The text is SUPPORTED (E1, E2).\n"))


def test_ac4_an_open_label_without_nearest_is_refused(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    both_sides(run, capsys)
    text = draft(tmp_path, "Two papers state it (E1, E2).\n")
    flags = [a for a in OPEN if a not in ("--nearest", "SUPPORTED")]
    assert "--nearest is required" in refuse_report(run, capsys, "--text", text, *flags)


@pytest.mark.parametrize("value", ["AUTHENTIC", "OUT_OF_CONTEXT", "MANIPULATED", "AI_GENERATED"])
def test_a_media_verdict_is_no_claims_label_or_nearest(
    value: str, tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    text = draft(tmp_path, "Nothing decides it.\n")
    as_label = [value if a == "MISLEADING" else a for a in OPEN]
    assert value in refuse_report(run, capsys, "--text", text, *as_label)
    if value in report_text.VERDICTS:
        as_nearest = [value if a == "SUPPORTED" else a for a in OPEN]
        assert "--nearest must be one of SUPPORTED, CONTRADICTED, UNVERIFIED" in refuse_report(
            run, capsys, "--text", text, *as_nearest
        )


@pytest.mark.parametrize(
    "flags", [("--search-skipped", "declined"), ("--search-skipped-why", "Not needed.")]
)
def test_search_skipped_is_refused_in_claims_mode(
    flags: tuple[str, str], tmp_path: Path, capsys: Capsys
) -> None:
    err = refuse_report(strict_run(tmp_path, capsys), capsys, *flags)
    assert f"{flags[0]} is not taken for a claims-mode run" in err


# --- AC6: show and rank weigh as the verdict does ------------------------------------------------


def json_of(argv: list[str], capsys: Capsys) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(ok(argv, capsys))["result"]
    return result


def test_ac6_rank_and_show_give_the_verdicts_scores(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys, "--url", URL)
    claim(run, capsys)
    network_items(run, capsys)  # no weight
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:example.co.uk")  # own, for: none
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:example.co.uk",
              direction="contradicts", strength=10)  # fmt: skip
    path = str(run.path)
    # Only E4 weighs: the text's own source against its own claim.
    score = verdict(run, capsys).scores["C1"]
    assert score == pytest.approx(-math.log(10))
    ranked = json_of(["rank", "--run", path, "--json"], capsys)
    assert [(t["target"], t["score"]) for t in ranked["targets"]] == [("C1", score)]
    shown = ok(["show", "--run", path], capsys)
    assert "C1 -2.303" in shown
    for eid, weighs in (("E1", False), ("E2", False), ("E3", False), ("E4", True)):
        [line] = [ln for ln in shown.splitlines() if ln.strip().startswith(f"{eid} ")]
        assert ("(adds no weight)" in line) is not weighs, line


def test_ac6_rank_applies_the_text_merges_the_verdict_applies(
    claims: ClaimsRun, capsys: Capsys
) -> None:
    """Two copies of one text are one group in the verdict, so in `rank` and `show` too."""
    body = page(body=f"{CLAIMED}. {BODIES[FALSE_URL]}")
    for site in ("one-paper.com", "other-paper.org"):
        _, text = claims.fetch(f"https://{site}/evacuees", body)
        ok(claims.argv(text, CLAIMED, strength=5), capsys)
    path = str(claims.run.path)

    def ranked() -> float:
        [target] = json_of(["rank", "--run", path, "--json"], capsys)["targets"]
        return float(target["score"])

    apart = ranked()
    assert apart == verdict(claims.run, capsys).scores["C1"]
    claims.compare()
    together = verdict(claims.run, capsys).scores["C1"]
    assert together < apart
    assert ranked() == together
    assert f"C1 {together:.3f}" in ok(["show", "--run", path], capsys)


def test_no_setting_changes_a_claims_score_or_verdict(tmp_path: Path, capsys: Capsys) -> None:
    """As `test_settings` shows for a media run, under every allowed pair of the settings."""
    results = []
    for report_mode, judgement in (
        ("agent", "open"), ("agent", "strict"), ("noted", "strict"), ("strict", "strict"),
    ):  # fmt: skip
        folder = tmp_path / f"{report_mode}-{judgement}"
        folder.mkdir()
        run = claims_run(folder, capsys, "--report", report_mode, "--judgement", judgement)
        claim(run, capsys)
        both_sides(run, capsys)
        path = str(run.path)
        results.append([json_of([c, "--run", path, "--json"], capsys) for c in ("rank", "verdict")])
    assert all(found == results[0] for found in results)


# --- AC7: `not counted:` notes in plain words -----------------------------------------------------


def test_ac7_uncounted_items_are_explained_in_plain_words(tmp_path: Path, capsys: Capsys) -> None:
    run = strict_run(tmp_path, capsys, "--url", URL)
    network_items(run, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:example.co.uk")
    gate_item(run, capsys, ["EARLIER_COPY"], origin="domain:d.org")
    result, markdown, _ = write_report(run, capsys)
    notes = {n.text.split(" ", 1)[0]: n.text for n in result.why.notes if n.kind == "not_counted"}
    assert set(notes) == {"E1", "E2", "E3", "E4"}
    assert "its site is on a network list" in notes["E1"]
    assert "its site is on a network list" in notes["E2"]
    assert "the checked text's own source" in notes["E3"]
    assert "that tag is about a picture" in notes["E4"]
    assert "- not counted: " not in markdown  # no note in the board's own form


def test_ac7_ratings_that_do_not_count_are_explained_in_plain_words(
    claims: ClaimsRun, tmp_path: Path, capsys: Capsys
) -> None:
    """The two rating reasons: a false rating cited as support (no weight at all) and a true one
    cited against the claim (its weight stays)."""
    claims.review(FALSE_URL, "supports")
    claims.review(TRUE_URL, "contradicts")
    claims.compare()
    text = draft(tmp_path, "Neither review settles it (E1, E2).\n")
    result, _, _ = write_report(
        claims.run, capsys, "--text", text, "--verdict", "UNVERIFIED",
        "--verdict-sentence", "Neither review settles it.",
    )  # fmt: skip
    notes = {n.text.split(" ", 1)[0]: n.text for n in result.why.notes if n.kind == "not_counted"}
    assert set(notes) == {"E1", "E2"}
    assert "gives a false rating" in notes["E1"]
    assert "does not support C1. It adds no weight." in notes["E1"]
    assert "gives a true rating, which does not contradict C1" in notes["E2"]
    assert "its weight stays in the score" in notes["E2"]


@pytest.mark.parametrize("reason", sorted(get_args(UncountedReason)))
def test_ac7_every_reason_has_its_short_words(reason: str) -> None:
    assert report_text.UNCOUNTED_SHORT[reason]
    assert set(report_text.UNCOUNTED_SHORT) == set(get_args(UncountedReason))


def _note_forms() -> list[str]:
    """Every `missing:` and `open:` note text in `board_rules_claims.py`, its placeholders filled
    (`needs {gap}` with each form `comparison_gap` returns)."""
    source = (SCRIPTS_DIR / "irr_common" / "board_rules_claims.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    fill = {"claim.id": "C1", "c.id": "C1", "claim.kind": "number", "c.kind": "number",
            "_GATE_ITEM": "gate item"}  # fmt: skip

    def words(node: ast.AST) -> str | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):
            parts = [
                fill.get(ast.unparse(v.value), "x")
                if isinstance(v, ast.FormattedValue)
                else str(v.value)
                for v in node.values
                if isinstance(v, (ast.FormattedValue, ast.Constant))
            ]
            return "".join(parts)
        return None

    [gap] = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name ==
             "comparison_gap"]  # fmt: skip
    returned = [words(n.value) for n in ast.walk(gap) if isinstance(n, ast.Return) and n.value]
    gaps = [g for g in returned if g is not None]
    parts_of = {id(v) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values}
    whole = [n for n in ast.walk(tree) if id(n) not in parts_of]
    texts = {t for n in whole if (t := words(n)) and t.startswith(("missing: ", "open: "))}
    forms: list[str] = []
    for text in sorted(texts):
        if text.startswith("missing: CONTRADICTED needs x, for claim"):
            forms += [text.replace("needs x", f"needs {g}") for g in gaps]
        else:
            forms.append(text)
    assert len(gaps) >= 3
    return forms


def test_every_missing_and_open_note_has_exactly_one_hint() -> None:
    forms = _note_forms()
    assert len(forms) >= 9
    for note in forms:
        rows = [p for p, _ in report_text.CLAIMS_MISSING_HINTS if re.search(p, note)]
        assert len(rows) == 1, note


# --- The wording check ------------------------------------------------------------------------

TERMS = load_verdict_terms()


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("The text is SUPPORTED.", True),
        ("C1 is SUPPORTED and C2 is SUPPORTED.", True),
        ("C1 is CONTRADICTED.", False),
        ("The text is not CONTRADICTED.", False),  # a stated cost
        ("Verdict: contradicted", False),
        ("The picture's own run gave OUT_OF_CONTEXT.", True),
        ("Two papers state the number.", True),
    ],
)
def test_the_wording_check_reads_verdict_and_status_names(text: str, passes: bool) -> None:
    found = report_text.claims_wording_violations(
        text, "SUPPORTED", {"C1": "SUPPORTED", "C2": "SUPPORTED"}, TERMS
    )
    assert (found == []) is passes, found


def test_a_claims_status_may_differ_from_the_verdict_when_its_claim_is_named() -> None:
    statuses: dict[str, ClaimStatus] = {"C1": "SUPPORTED", "C2": "CONTRADICTED"}
    check = report_text.claims_wording_violations
    assert check("C1 is SUPPORTED; C2 is CONTRADICTED.", "CONTRADICTED", statuses, TERMS) == []
    assert check("The text is SUPPORTED.", "CONTRADICTED", statuses, TERMS) == ["SUPPORTED"]


def test_the_terms_hold_phrases_for_the_three_claims_verdicts() -> None:
    assert set(TERMS.claims) == set(CLAIMS_VERDICTS)
    phrases = [p for v in CLAIMS_VERDICTS for p in TERMS.claims[v]]
    assert len(phrases) == len(set(phrases))
    assert all(TERMS.claims[v] for v in CLAIMS_VERDICTS)


def test_a_claims_report_is_deterministic(tmp_path: Path, capsys: Capsys) -> None:
    run = strict_run(tmp_path, capsys)
    network_items(run, capsys)
    _, first, first_answer = write_report(run, capsys)
    _, second, second_answer = write_report(run, capsys)
    assert (first, first_answer) == (second, second_answer)
    assert load_board(run).mode == "claims"
    assert SPAN_NUMBER in first
