"""`report.py`, `board.py show` and `rank` on a claims-mode run (task M9-08; ADR-0036)."""

import ast
import itertools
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
from irr_common.board_rules import ClaimStatus, ClaimsVerdict
from irr_common.board_rules_claims import UncountedReason
from irr_common.board_store import load_board
from irr_common.envelope import Envelope
from irr_common.report_claims_model import ClaimsReportResult
from irr_common.report_claims_wording import claims_wording_findings, claims_wording_violations
from irr_common.report_text import CLAIMS_VERDICTS, load_verdict_terms
from irr_common.rundir import RunDir

from tests.conftest import record_fetch
from tests.test_board_claims import (
    FIXED_NOW,
    SPAN_NUMBER,
    SPAN_OPINION,
    SPAN_QUOTE,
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
from tests.textmatch_fixtures import SPAN_POST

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


def undecided(tmp_path: Path) -> list[str]:
    """The arguments of an open report whose agent leaves the claim undecided."""
    text = draft(tmp_path, "Nothing here settles it (E1).\n")
    return ["--text", text, "--verdict", "UNVERIFIED", "--verdict-sentence", "Nothing settles it."]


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
    check_golden(f"claims-{name.lower()}-answer", answer.replace(tmp_path.as_posix(), "<tmp>"))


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
    check_golden("claims-open-label-answer", answer.replace(tmp_path.as_posix(), "<tmp>"))


def test_ac2_every_section_appears_in_order_when_it_has_content(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    network_items(run, capsys)
    skip(run, capsys)
    skip(run, capsys, SPAN_QUOTE, "private")
    result, markdown, _ = write_report(run, capsys)
    headings = re.findall(r"(?m)^## (.+)$", markdown)
    assert headings == ["Verdict", "Claims", "Not checked", "Sources on network lists", "Evidence",
                        "Text searches", "Why", "What is missing", "Credits and limits",
                        "Run"]  # fmt: skip
    assert f"“{SPAN_OPINION}” (untrusted): opinion" in markdown
    assert SPAN_QUOTE not in markdown  # a private statement is named by its ID (M10-05)
    assert [n.reason for n in result.not_checked] == ["opinion", "private"]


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


def test_ac3_a_site_merged_by_its_text_with_a_listed_one_is_not_called_listed(
    claims: ClaimsRun, tmp_path: Path, capsys: Capsys
) -> None:
    """An outlet whose text a listed site also carries has no weight (11.5), but the report never
    says that the outlet itself is on a list."""
    body = page(body=f"{CLAIMED}. {BODIES[FALSE_URL]}")
    for url in ("https://riverton-reporter.com/a", LISTED):
        _, text = claims.fetch(url, body)
        ok(claims.argv(text, CLAIMED), capsys)
    claims.compare()
    result, markdown, answer = write_report(claims.run, capsys, *undecided(tmp_path))
    assert [(s.evidence, s.domain, s.shared) for s in result.network_sources] == [
        ("E1", "pravda-fr.com", True), ("E2", "pravda-fr.com", False),
    ]  # fmt: skip
    for shown in (markdown, answer):
        assert "- E1: its page counts as one source with a page of pravda-fr.com" in shown
        assert "- E2: pravda-fr.com is listed by" in shown
    [e1, e2] = [n.text for n in result.why.notes if n.kind == "not_counted"]
    assert "its site is on a network list" not in e1
    assert "Its own site is not the listed one." in e1
    assert "its site is on a network list" in e2
    reasons = [t.reason for e in result.evidence for t in e.tags]
    assert reasons == [report_text.SHARED_SHORT["network"], report_text.UNCOUNTED_SHORT["network"]]


def test_ac3_a_site_a_recorded_merge_joins_to_a_listed_one_is_not_called_listed(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b-copy.org")
    _, file = record_fetch(
        run, "https://pravda-fr.com/story", "A copy.\n", requested_url="https://b-copy.org/story"
    )
    argv = ["origins", "merge", "--run", str(run.path), "--into", "domain:pravda-fr.com"]
    argv += ["--from", "domain:b-copy.org", "--file", file, "--pointer", "/result/items/0"]
    ok([*argv, "--why", "b-copy.org redirects to pravda-fr.com."], capsys)
    result, markdown, _ = write_report(run, capsys)
    assert [s.shared for s in result.network_sources] == [True]
    assert "its site is on a network list" not in markdown


def test_a_page_that_holds_the_pasted_text_is_not_called_its_source(
    claims: ClaimsRun, tmp_path: Path, capsys: Capsys
) -> None:
    text = (claims.run.path / "input/text.txt").read_text(encoding="utf-8")
    _, held = claims.fetch("https://innocent-paper.org/a", page(body=text))
    ok(claims.argv(held, SPAN_POST), capsys)
    claims.compare()
    result, markdown, _ = write_report(claims.run, capsys, *undecided(tmp_path))
    [note] = [n.text for n in result.why.notes if n.kind == "not_counted"]
    assert "counts as one source with the checked text" in note
    assert "the checked text's own source" not in markdown


def test_the_section_is_absent_without_a_listed_site(tmp_path: Path, capsys: Capsys) -> None:
    run = strict_run(tmp_path, capsys)
    both_sides(run, capsys)
    result, markdown, answer = write_report(run, capsys)
    assert result.network_sources == []
    assert "network list" not in markdown + answer


# --- The verdict sentences hold for every board they stand on -------------------------------------


def test_contradicted_medium_with_a_high_ratio_states_no_false_reason(
    tmp_path: Path, capsys: Capsys
) -> None:
    """One rating decides and an item without a tag adds weight: two origins and a ratio of 400,
    still medium (8.4 counts the deciding items' origins)."""
    run = strict_run(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", origin="domain:a.org")
    gate_item(run, capsys, [], direction="contradicts", origin="domain:b.org")
    result, _, _ = write_report(run, capsys)
    assert (result.verdict.verdict, result.verdict.confidence) == ("CONTRADICTED", "medium")
    assert "from one origin" not in result.verdict.sentence
    assert "deciding evidence from two independent origins" in result.verdict.sentence


def test_an_unverified_report_with_a_contradicted_claim_does_not_deny_it(
    tmp_path: Path, capsys: Capsys
) -> None:
    """With a predicate error the verdict waits although a claim's status is CONTRADICTED."""

    def fails(ctx: object) -> frozenset[Any]:
        raise KeyError("rating")

    register_gate("irr.test/2", fails)
    run = strict_run(tmp_path, capsys)
    both_sides(run, capsys, "contradicts")
    gate_item(run, capsys, [], origin="domain:c.org", schema="irr.test/2")
    result, markdown, _ = write_report(run, capsys)
    assert (result.verdict.verdict, result.claims[0].status) == ("UNVERIFIED", "CONTRADICTED")
    assert "nor contradicts one" not in markdown
    assert "does not meet the rules for any verdict yet" in result.verdict.sentence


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


@pytest.mark.parametrize(
    "words",
    ["The post is contradicted by the evidence.", "The text is supported.",
     "All claims are supported.", "All claims are false."],
)  # fmt: skip
def test_ac4_the_verdicts_own_words_in_lower_case_are_refused(
    words: str, tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys, "--judgement", "strict", "--report", "agent")
    claim(run, capsys)
    refuse_report(run, capsys, "--text", draft(tmp_path, words))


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
    result, _, _ = write_report(claims.run, capsys, *undecided(tmp_path))
    notes = {n.text.split(" ", 1)[0]: n.text for n in result.why.notes if n.kind == "not_counted"}
    assert set(notes) == {"E1", "E2"}
    assert "gives a false rating" in notes["E1"]
    assert "does not support C1. It adds no weight." in notes["E1"]
    assert "gives a true rating, which does not contradict C1" in notes["E2"]
    assert "its weight stays in the score" in notes["E2"]
    # AC6 on the same board: E1 adds nothing to `rank` and `show` either, E2 does.
    path = str(claims.run.path)
    score = verdict(claims.run, capsys).scores["C1"]
    assert score == pytest.approx(-math.log(10))
    [target] = json_of(["rank", "--run", path, "--json"], capsys)["targets"]
    assert target["score"] == score
    shown = ok(["show", "--run", path], capsys)
    assert f"C1 {score:.3f}" in shown
    [first] = [ln for ln in shown.splitlines() if ln.strip().startswith("E1 ")]
    assert "(adds no weight)" in first


def test_a_missing_comparison_is_the_only_thing_the_hints_ask_for(
    claims: ClaimsRun, tmp_path: Path, capsys: Capsys
) -> None:
    """Two good sources and no textmatch run: the hints name textmatch.py, not more sources."""
    for site, body in (("one-paper.com", FALSE_URL), ("other-paper.org", TRUE_URL)):
        _, text = claims.fetch(f"https://{site}/a", page(body=f"{CLAIMED}. {BODIES[body]}"))
        ok(claims.argv(text, CLAIMED), capsys)
    result, _, _ = write_report(claims.run, capsys, *undecided(tmp_path))
    assert result.missing
    assert all(m.hint.startswith("Run textmatch.py") for m in result.missing), result.missing


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"reason": "weak_kind", "kind": "inferred"}, "it is inferred evidence"),
        ({"reason": "weak_strength", "strength": 1.2}, "its strength 1.2 is below 1.5"),
        ({"reason": "no_claim", "target": "C9"}, "C9 is not a claim on the board"),
    ],
)
def test_ac7_the_other_reasons_in_plain_words(changes: dict[str, Any], words: str) -> None:
    given: dict[str, Any] = {
        "reason": "weak_kind", "tag": "SOURCE_QUOTED", "target": "C1", "direction": "supports",
        "kind": "read", "strength": 5.0, "rating": None, "weighs": True, **changes,
    }  # fmt: skip
    line = report_text.uncounted_tag_line("E1", **given)
    assert line.startswith("E1 was not counted")
    assert words in line


def test_a_rating_line_names_no_weight_an_item_does_not_have() -> None:
    line = report_text.uncounted_tag_line(
        "E1", "rating", tag="FACTCHECK_RATED", target="C1", direction="contradicts", kind="read",
        strength=5.0, rating="true", weighs=False,
    )  # fmt: skip
    assert "weight" not in line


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
        elif text.startswith("missing: SUPPORTED needs claim"):
            forms += [text, *(text + g for g in gaps)]
        elif text.startswith("open: "):
            forms += [text, *(text.replace("SUPPORTED needs x", f"SUPPORTED needs {g}", 1)
                              for g in gaps)]  # fmt: skip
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
    found = claims_wording_violations(
        text, "SUPPORTED", {"C1": "SUPPORTED", "C2": "SUPPORTED"}, TERMS
    )
    assert (found == []) is passes, found


def test_a_claims_status_may_differ_from_the_verdict_when_its_claim_is_named() -> None:
    statuses: dict[str, ClaimStatus] = {"C1": "SUPPORTED", "C2": "CONTRADICTED"}
    check = claims_wording_violations
    assert check("C1 is SUPPORTED; C2 is CONTRADICTED.", "CONTRADICTED", statuses, TERMS) == []
    assert check("The text is SUPPORTED.", "CONTRADICTED", statuses, TERMS) == [
        '"is supported" (SUPPORTED)',
        "SUPPORTED",
    ]


def test_a_refused_note_names_the_line_of_the_note(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys, "--judgement", "strict", "--report", "noted")
    claim(run, capsys)
    claim(run, capsys, kind="quote", span=SPAN_QUOTE, text="The mayor said it.")
    both_sides(run, capsys)
    err = refuse_report(run, capsys, "--note", draft(tmp_path, "On C1\n\n\nIt's true, all of it."))
    assert "line 4" in err


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("| C1 | About 1,200 people were evacuated. They left at dawn. | SUPPORTED |", True),
        ("| C2 | About 1,200 people were evacuated from Riverton. | SUPPORTED |", False),
        ("SUPPORTED: C1. CONTRADICTED: C2.", True),
        ("SUPPORTED: C1, C2.", False),
        # Words between the claim's ID and its status: a stated cost.
        ("C1, the number of people who left Riverton on that night in the text, is supported.",
         False),
        ("As C1 holds, the whole post is true.", False),
        ("Given C1, the text is SUPPORTED.", False),
        ("The text is SUPPORTED: C1.", False),
        ("C1 is a number.\n- SUPPORTED", False),
        ("C2 is\nCONTRADICTED.", True),
        ("C1 is SUPPORTED and C2 is CONTRADICTED.", True),
        ("C1 is true and C2 is false.", True),
        ("C1 is false and C2 is true.", False),
        ("Laut Stra\u00dfenamt ist C1 SUPPORTED und C2 CONTRADICTED.", True),
        ("In \u0130zmir, C1 is SUPPORTED and C2 is CONTRADICTED.", True),
        ("C1 as stated in the post is SUPPORTED.", False),
        ("C1, the number in the text is supported by two papers.", False),
        ("C1: the statement about evacuees is supported.", False),
        ("C1 is in the post and the post is SUPPORTED.", False),
        ("- C1 (number): SUPPORTED, two papers state it.\n- C2 (quote): CONTRADICTED.", True),
        ("The number is not supported by a second source.", True),
        ("C1 (the number of evacuees) is SUPPORTED: two papers state it (E1, E2).", True),
        ("In short, claim C1 is supported by two papers, and claim 2 is contradicted.", True),
        ("The rules find that C1 is SUPPORTED while C2 remains CONTRADICTED.", True),
        ("The rules give UNVERIFIED: C1 is SUPPORTED, C2 is not decided.", True),
        ("C1 is SUPPORTED, but the text is UNVERIFIED.", True),
        ("C1 is SUPPORTED by sources that do not depend on the text.", True),
        ("The text is UNVERIFIED, and so is C1.", False),
        ("Both papers agree, so C1 is SUPPORTED.", True),
        ("The text is UNVERIFIED because C1 is SUPPORTED but C2 is CONTRADICTED.", True),
        ("> * C1\n> * SUPPORTED", False),
        ("SUPPORTED claims: C1, C2", False),
        ("C1 isn't true.", False),
        ("The text and C1 are SUPPORTED.", False),
        ("Neither the text nor C2 is SUPPORTED.", False),
        ("All but C2 are SUPPORTED.", False),
        ("C1 (like the text) is SUPPORTED.", False),
        ("C1 is SUPPORTED. So is the text.", False),
        ("C1 is SUPPORTED. So is C2.", False),
        ("| The text | C1 | SUPPORTED |", False),
        ("| C1 | the text is SUPPORTED |", False),
        ("| C1, C2 | SUPPORTED |", False),
        ("| C1 | is SUPPORTED by two papers |", True),
        ("Claims 1 and 2 are SUPPORTED.", False),
        ("| C1: 1,200 evacuated | SUPPORTED |", True),
        ("The status of C1 is SUPPORTED.", True),
        ("- C1: the number\n  - Result: SUPPORTED", True),
        ("## C1\n\nSupported. Two papers print it.", True),
        ("## C1\n\nThe verdict is UNVERIFIED.", True),
        ("**False.**", False),
        ("- C1: Supported since two papers print it.", True),
        ("- C2: Supported since two papers print it.", False),
        ("## C1\n\nSupported: two papers print it.", True),
        ("C1 (SUPPORTED) and C2 (CONTRADICTED).", True),
        ("C1 (SUPPORTED) and C2 (SUPPORTED).", False),
        ("C1 \u2192 SUPPORTED", True),
        ("C2 -> SUPPORTED", False),
        ("The first claim (C1) is SUPPORTED.", True),
        ("C1 was found to be SUPPORTED.", True),
        ("### C1\n\nSUPPORTED by two papers.", True),
        ("1. C2: the quote\n   - Status: SUPPORTED", False),
        ("- C2: true", False),
        ("C1 remains contradicted.", False),
        ("The rules give supported.", False),
        ("Overall: false", False),
        ("| Both claims | SUPPORTED |", False),
        ("| C2 | quote | true |", False),
        ("| E1 | fact-check | false |", True),
        ("The fact-check's rating: false.", True),
        ("| C1 | UNVERIFIED | supported by one paper only |", False),
        ("C1 is SUPPORTED. C2 too.", False),
        ("C1 is SUPPORTED. C2 also rests on two pages.", True),
        ("C1: supported. C2: Contradicted.", True),
        ("The page: supported by a grant, it says.", True),
        ("Although C1 holds, the text is UNVERIFIED.", True),
        ("With C1 and C2 read, the rules give UNVERIFIED.", False),  # as "For C1, the rules give"
        ("C1 rests on two papers. The rules give UNVERIFIED.", True),
        ("C1 rests on two papers. The verdict is UNVERIFIED.", True),
        ("The rules give SUPPORTED for C1.", False),  # a stated cost: "the rules" before the ID
        ("True: C1", True),
        ("| SUPPORTED | C1 |", True),
        ("| 1 | C1 | SUPPORTED |", True),
        ("**C1: the number**\n\nSUPPORTED by two papers.", True),
        ("**C1 (number).** SUPPORTED by two papers.", True),
        ("## C1\n\n### Status\n\nSUPPORTED", True),
        ("## C1: the evacuation\n\nThe text is UNVERIFIED.", True),
    ],
)  # fmt: skip
def test_a_status_is_read_by_what_it_is_said_of(text: str, passes: bool) -> None:
    statuses: dict[str, ClaimStatus] = {"C1": "SUPPORTED", "C2": "CONTRADICTED"}
    found = claims_wording_violations(text, "UNVERIFIED", statuses, TERMS)
    assert (found == []) is passes, found


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("## C1: the evacuation\n\nCONTRADICTED by E3.", False),
        ("## C2: the quote\n\nCONTRADICTED by E3.", True),
        ("- C1 (number)\n  - CONTRADICTED", False),
        ("- C1 (number): SUPPORTED\n- Overall: CONTRADICTED", True),
        ("The text makes two claims. They are all false.", False),
        ("C2 is clearly false.", True),
        ("Although C1 holds, the text is CONTRADICTED.", True),
        ("C1 is SUPPORTED, but C2 is not, so the text is CONTRADICTED.", False),  # a stated cost
        ("C1 is SUPPORTED, while the quote in C2 is CONTRADICTED.", True),
        ("The status of C2 is CONTRADICTED.", True),
    ],
)
def test_the_verdicts_own_name_is_not_a_status_for_every_claim(text: str, passes: bool) -> None:
    statuses: dict[str, ClaimStatus] = {"C1": "SUPPORTED", "C2": "CONTRADICTED"}
    found = claims_wording_violations(text, "CONTRADICTED", statuses, TERMS)
    assert (found == []) is passes, found


OF_A_CLAIM = (
    "{c} is {n}.", "Claim {c} is {n} by two papers.", "{c} (number): {n}", "- {c} \u2014 {n}",
    "- **{c}**: {n}. Two papers.", "| {c} | number | {n} |", "| {c}: the number | {n} | E1 |",
    "Two papers state it, so {c} is {n}.", "The rules find that {c} is {n}.",
    "The status of {c} is {n}.", "The first claim ({c}) is {n}.", "1. {c}\n   - Status: {n}",
    "{c} was found to be {n}.", "{c} remains {n}.",
)  # fmt: skip
OF_A_CLAIM_OTHERWISE = (  # refused also when right: stated costs
    "{c}, the number, is {n}.", "### {c}\n\nThis is {n}.", "I would call {c} {n}.",
)  # fmt: skip
OF_THE_TEXT = (
    "The text is {n}.", "Overall: {n}", "Result: {n}.", "**Verdict:** {n}", "The rules give {n}.",
    "As {c} shows, the text is {n}.", "The post is {n}, {c} shows it.", "In sum it's {n}.",
    "The text as a whole is {n}.", "Given {c}, the whole story is {n}.",
)  # fmt: skip
OF_ALL_CLAIMS = (
    "Both claims are {n}.", "Every claim is {n}.", "They are both {n}.", "C1 and C2 are {n}.",
    "C1, C2: {n}", "C1 as well as C2 are {n}.", "| Both claims | {n} |", "Both C1 and C2 are {n}.",
)  # fmt: skip


@pytest.mark.parametrize(
    ("c1", "c2", "given"),
    [
        ("SUPPORTED", "UNVERIFIED", "UNVERIFIED"),
        ("SUPPORTED", "CONTRADICTED", "CONTRADICTED"),
        ("CONTRADICTED", "UNVERIFIED", "CONTRADICTED"),
        ("SUPPORTED", "SUPPORTED", "SUPPORTED"),
    ],
)
def test_no_shape_of_sentence_states_what_the_board_does_not(
    c1: ClaimStatus, c2: ClaimStatus, given: ClaimsVerdict
) -> None:
    """Every shape with every name in every case: a wrong statement is refused, a right one
    passes, except in the shapes whose cost is stated (spec D5)."""
    statuses: dict[str, ClaimStatus] = {"C1": c1, "C2": c2}
    words = {
        "SUPPORTED": ["SUPPORTED", "Supported", "true"],
        "UNVERIFIED": ["UNVERIFIED", "unverified"],
        "CONTRADICTED": ["CONTRADICTED", "contradicted", "false", "wrong"],
    }
    for name, spellings in words.items():
        for n, c in itertools.product(spellings, statuses):
            for shape in (*OF_A_CLAIM, *OF_A_CLAIM_OTHERWISE, *OF_THE_TEXT, *OF_ALL_CLAIMS):
                text = shape.format(c=c, n=n)
                if shape in OF_THE_TEXT:
                    right = given == name
                elif shape in OF_ALL_CLAIMS:
                    right = {c1, c2} == {name}
                else:
                    right = statuses[c] == name
                found = claims_wording_violations(text, given, statuses, TERMS)
                if not right:
                    assert found, f"{text!r} passes beside {statuses}"
                elif shape not in OF_A_CLAIM_OTHERWISE:
                    assert found == [], f"{text!r} is refused beside {statuses}: {found}"


LAYOUTS = (
    "The text is {t}. C1 is {a}. C2 is {b}.",
    "The text is {t}: C1 is {a} and C2 is {b}.",
    (
        "## Claims\n\n- **C1** (number): {a}. Two papers state it (E1, E2).\n"
        "- **C2** (quote): {b}. No page holds it.\n\n**Overall: {t}**"
    ),
    (
        "### C1: the number\n\n{a} by two papers.\n\n### C2: the quote\n\n{b} by one page.\n\n"
        "### Overall\n\nThe text is {t}."
    ),
    (
        "| Claim | Status | Why |\n|---|---|---|\n| C1 | {a} | two papers |\n"
        "| C2 | {b} | one page |\n\nThe text is {t}."
    ),
    (
        "| # | Claim | Text | Status |\n|---|---|---|---|\n| 1 | C1 | 1,200 left | {a} |\n"
        "| 2 | C2 | the mayor said it | {b} |"
    ),
    "1. C1: 1,200 people left\n   - Status: {a}\n2. C2: the mayor said it\n   - Status: {b}",
    (
        "**C1: the number.** {a} by two papers.\n\n**C2: the quote.** {b} by E3.\n\n"
        "Overall, the text is {t}."
    ),
    "The number (C1) is {a}. The quote (C2) is {b}. The verdict is {t}.",
    "C1 is {a} because two papers state it, while C2 is {b} because one page has it.",
    "C1: {a}; C2: {b}; text: {t}.",
    "In short: the text is {t}. Its first claim (C1) is {a}, its second (C2) is {b}.",
    "The rules give {t}. C1 is {a} by E1 and E2; C2 is {b}.",
    (
        "Two papers state the number, so C1 is {a}. Nobody states the quote, so C2 is {b}. "
        "That makes the text {t}."
    ),
    "C1 = {a}, C2 = {b}, verdict = {t}",
)


@pytest.mark.parametrize("case", [str.upper, str.capitalize, str.lower])
@pytest.mark.parametrize(
    ("c1", "c2", "given"),
    [
        ("SUPPORTED", "UNVERIFIED", "UNVERIFIED"),
        ("SUPPORTED", "CONTRADICTED", "CONTRADICTED"),
        ("CONTRADICTED", "UNVERIFIED", "CONTRADICTED"),
        ("SUPPORTED", "SUPPORTED", "SUPPORTED"),
    ],
)
def test_a_draft_in_a_usual_layout_passes_only_when_all_of_it_is_right(
    c1: ClaimStatus, c2: ClaimStatus, given: ClaimsVerdict, case: Callable[[str], str]
) -> None:
    """Whole drafts, {a} and {b} the claims' statuses and {t} the verdict: the right draft passes
    and each other filling is refused."""
    statuses: dict[str, ClaimStatus] = {"C1": c1, "C2": c2}
    for layout in LAYOUTS:
        for a, b, t in itertools.product(CLAIMS_VERDICTS, repeat=3):
            text = layout.format(a=case(a), b=case(b), t=case(t))
            right = (a, b) == (c1, c2) and (t == given or "{t}" not in layout)
            found = claims_wording_violations(text, given, statuses, TERMS)
            assert (found == []) is right, (text, statuses, found)


def test_a_status_that_stands_alone_is_not_called_a_listed_phrase() -> None:
    [found] = claims_wording_findings(
        "Overall: false", str, "UNVERIFIED", {"C1": "UNVERIFIED"}, TERMS
    )
    assert "stands alone" in found.text()
    assert "report-verdict-terms" not in found.text()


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
