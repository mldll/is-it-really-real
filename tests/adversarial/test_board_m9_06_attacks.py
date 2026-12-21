"""Adversarial tests for task M9-06 (claims mode: near-identical page text is one origin;
ADR-0036 section 4 rule 3, EVIDENCE-RULES 11.5 "Near-identical page text", invariant I29).

The evidence-auditor's attacks for acceptance criterion 7: find a way to count two members of
one cluster as two origins, to reach `SUPPORTED` from copies of one text without a comparison
(or with a partial, forged, edited or stale one), to let a page holding the input text (40 words
or more) support the input's claims, or to count copies of one denial as two origins. A passing test
is an attack that held (the board merged, withheld or refused as the rules say); a failing test
is an attack that reaches a status I29 or 11.5 forbids (a hole); a strict `xfail` is an attack
that succeeds where the rules state and accept the gap. Each docstring names the rule it
attacks.

Boards are built through the CLI with the helpers of `tests/test_board_claims_textmatch.py`:
pages are recorded as `fetch.py` records them (`tests.conftest.record_fetch`) and compared with
`textmatch.py` itself; the `source_quoted` stand-in gives M9-07's `SOURCE_QUOTED` to every
claims-mode `read` item quoting a fetched `.txt`. Hand edits are made as an agent could make
them.
"""

import json
import math
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from irr_common import board_check, board_evidence
from irr_common.board_gates import GateEvaluation, GateTag, register_merge_links
from irr_common.board_model import Board, Evidence
from irr_common.board_store import load_board
from irr_common.board_textmatch import text_facts
from irr_common.envelope import InputRef
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, write_test_output
from tests.test_board_claims import (
    cli,
    edit_board,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    gate_item,
    init_argv,
    media_run,
    ok,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    run_of,
    text_file,
    verdict,
)
from tests.test_board_claims_textmatch import (
    INPUT_URL,
    QUOTES,
    Run,
    notes_with,
    source_quoted,  # noqa: F401 - the autouse SOURCE_QUOTED stand-in of that module
)
from tests.test_textmatch import compare
from tests.textmatch_fixtures import (
    CHROME,
    INDEPENDENT,
    PAGES,
    POST,
    REWRITTEN,
    SPAN_POST,
    SYNDICATED,
    UNRELATED,
    WIRE,
)

CHECK_FAILED = 1  # `board.py verdict` refuses while `check` reports violations (section 9)
WIRE_QUOTE = QUOTES["daily"]  # a sentence of the wire story every copy holds
NETWORK_URL = "https://pravda-fr.com/riverton-flood"  # a listed site (bundled list)

# A second page that quotes the post in full, on another site, with its own chrome.
QUOTING_TOO = (
    "Fact check desk | Viral claims | Riverton. We looked at a post shared on Sunday. It "
    "reads: " + POST + " Officials have not confirmed that the bridge collapsed; we asked the "
    "regional water authority and the army for comment and will publish their answers."
)

# A text of its own (invented), long enough to bury a copied story under other words.
SPORTS = (
    "In the regional football league, Eastmere United beat Lowen Rovers three goals to one on "
    "Saturday afternoon in front of a crowd of four thousand. The visitors took an early lead "
    "through a header from a corner, but the home side equalised before half time when their "
    "captain curled a free kick over the wall. After the break a penalty and a late counter "
    "attack settled the match. The manager praised the young goalkeeper, who saved two shots "
    "from close range, and said the team would rest several players before the cup tie on "
    "Wednesday evening. Ticket sales for the cup tie open on Monday at the club shop and "
    "online, and the club asked supporters to arrive early because of roadworks near the "
    "ground. Season tickets for next year will go on sale in June with a discount for under "
    "sixteens and pensioners, the club secretary said in a statement after the match."
)


def read_file(
    board: Run, rel: str, quote: str, *, strength: float = 20, direction: str = "supports"
) -> None:
    argv = ["evidence", "add", "--run", str(board.run.path), "--target", "C1"]
    argv += ["--direction", direction, "--kind", "read", "--strength", f"{strength:g}"]
    argv += ["--file", rel, "--quote", quote, "--why", "The page states it."]
    ok(argv, board.capsys)


def fetch_page(board: Run, name: str, url: str, text: str) -> None:
    """Record a fetch of a page that is not in the fixtures, under `name`."""
    board.texts[name], board.fetches[name] = record_fetch(board.run, url, text)


def verdict_code(run: RunDir, capsys: pytest.CaptureFixture[str]) -> int:
    code, _, _ = cli(["verdict", "--run", str(run.path)], capsys)
    return code


# I29: two members of one cluster never count as two origins


@pytest.mark.parametrize("compare_first", [True, False], ids=["compared-first", "compared-last"])
@pytest.mark.parametrize("order", [("daily", "herald", "post"), ("post", "herald", "daily")])
def test_copies_are_one_origin_in_any_order(
    compare_first: bool,
    order: tuple[str, ...],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """I29: three syndicated copies stay one origin whatever order the items are added in and
    whether the comparison was made before or after them (merges are order-free)."""
    board = Run(tmp_path, capsys)
    board.fetch(*order)
    if compare_first:
        board.compare()
    for name in order:
        board.read(name)
    if not compare_first:
        board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "from two distinct canonical origins (it has 1)")


def test_a_copy_cited_through_a_web_archive_is_still_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 with section 5 step 3: a copy fetched through a Wayback capture reads the archived
    site's origin, which the cluster merges with the outlet it copies."""
    board = Run(tmp_path, capsys)
    board.fetch("daily")
    archived = "https://web.archive.org/web/20260503000000/https://valleyherald.org/news/riverton"
    fetch_page(board, "archived", archived, SYNDICATED["herald"])
    board.read("daily")
    read_file(board, board.texts["archived"], WIRE_QUOTE)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "from two distinct canonical origins (it has 1)")


def test_three_copies_cannot_reach_supported_with_an_independent_report_below_two_origins(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (score): copies count once in the score too, so three copies at the gate floor and
    no second origin cannot lift the score past T by repetition."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald", "post", "cut")
    for name in ("daily", "herald", "post", "cut"):
        board.read(name, strength=5)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert len(report.scores) == 1
    assert report.scores["C1"] == pytest.approx(1.6094379)  # ln 5, one group


# I29: SUPPORTED waits for one comparison of every page


def test_pages_compared_only_in_separate_records_withhold_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (D3): two copies each compared, but only against a third page in two records, were
    never compared with each other: `SUPPORTED` is withheld."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald", "independent")
    board.read("daily")
    board.read("herald")
    board.compare("daily", "independent")
    board.compare("herald", "independent")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "no textmatch output holds all of")


def test_a_comparison_overwritten_by_a_subset_withholds_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: a record that clustered two copies, replaced at its own path by a comparison of a
    subset (the cluster gone), leaves the dropped page in no latest record."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald", "independent")
    board.read("daily")
    board.read("herald")
    fetches = [board.fetches[n] for n in ("daily", "herald", "independent")]
    compare(board.run, capsys, fetches, "--out", "textmatch/mine.json")
    assert board.verdict().claims["C1"] == "UNVERIFIED"  # one origin
    subset = [board.fetches[n] for n in ("daily", "independent")]
    compare(board.run, capsys, subset, "--out", "textmatch/mine.json")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{board.texts['herald']} is in none; run textmatch.py")


def test_a_page_refetched_under_another_path_waits_for_its_own_comparison(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: the same copy fetched again (another `.txt` path: the page's markup changed) is a
    page the earlier comparison does not hold; once compared it joins the cluster."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.compare()
    url, text = PAGES["herald"]
    fetch_page(board, "herald-1", url, text)
    fetch_page(board, "herald-2", url, text + "\nUpdated 9 minutes ago.")
    board.compare("daily", "independent", "herald-1")
    board.read("daily")
    read_file(board, board.texts["herald-2"], WIRE_QUOTE)
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{board.texts['herald-2']} is in none")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "from two distinct canonical origins (it has 1)")


def test_a_supporting_item_below_the_gate_floor_still_needs_its_page_compared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (D2): a weak supporting item adds weight, so its page waits for the comparison too:
    two independent gate items cannot carry an uncompared copy's weight into `SUPPORTED`."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent", "herald")
    board.read("daily", strength=1.5)
    board.read("independent", strength=1.5)
    board.read("herald", strength=1.4)
    board.compare("daily", "independent")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{board.texts['herald']} is in none")


def test_a_withdrawn_items_page_needs_no_comparison_and_adds_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: withdrawing a copy's item removes its page from the pages counted, and with it its
    weight and origin: the two compared independent reports decide, as without it."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent", "herald")
    board.read("daily", strength=4)
    board.read("independent", strength=4)
    board.read("herald", strength=10)
    board.compare("daily", "independent")
    assert board.verdict().claims["C1"] == "UNVERIFIED"
    argv = ["evidence", "withdraw", "--run", str(board.run.path), "--id", "E3", "--why", "Copy."]
    ok(argv, capsys)
    report = board.verdict()
    assert report.claims["C1"] == "SUPPORTED"  # the two compared reports, as without E3
    assert report.scores["C1"] == pytest.approx(2.7725887)  # ln 4 + ln 4: E3 adds nothing


# I29: comparisons that cannot be read as recorded


@pytest.mark.parametrize("how", ["deleted", "symlink", "hardlink", "edited-cluster"])
def test_an_unreadable_comparison_withholds_every_claim(
    how: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (D4): while a latest comparison cannot be read as recorded, what it merged is
    unknown, so `SUPPORTED` is withheld even from a claim whose items count no page."""
    board = Run(tmp_path, capsys)
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    board.fetch("daily", "herald")
    rel = board.compare()
    assert board.verdict().claims["C1"] == "SUPPORTED"
    path = board.run.path / rel
    data = path.read_bytes()
    if how == "deleted":
        path.unlink()
    elif how == "symlink":
        copy = board.run.path / "textmatch" / "copy.json"
        copy.write_bytes(data)
        path.unlink()
        path.symlink_to(copy)
    elif how == "hardlink":
        os.link(path, board.run.path / "textmatch" / "link.json")
    else:
        doc = json.loads(data)
        doc["result"]["clusters"] = []
        doc["result"]["pairs"] = []
        path.write_text(json.dumps(doc), encoding="utf-8")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{rel} cannot be read as recorded")


def test_a_recorded_comparison_of_another_run_withholds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: a recorded `irr.textmatch/1` output naming another run ID is unreadable (what it
    merged is unknown), never an empty comparison."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily")
    board.read("herald")
    rel = board.compare()
    doc = json.loads((board.run.path / rel).read_text(encoding="utf-8"))
    write_test_output(
        board.run,
        "textmatch/other-run.json",
        {**doc["result"], "clusters": [], "pairs": []},
        inputs=[InputRef.model_validate(i) for i in doc["inputs"]],
        schema="irr.textmatch/1",
        run_id="20260101T000000Z-deadbeef",
        tool="textmatch",
    )
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "textmatch/other-run.json cannot be read as recorded")


def test_a_recorded_comparison_naming_a_page_it_did_not_read_withholds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: a record listing a text that is not among its inputs cannot be read as recorded:
    it could hold a page in a record that never compared it."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily")
    board.read("independent")
    rel = board.compare()
    doc = json.loads((board.run.path / rel).read_text(encoding="utf-8"))
    inputs = [InputRef.model_validate(i) for i in doc["inputs"]]
    kept = [i for i in inputs if i.path != board.texts["independent"]]
    write_test_output(
        board.run, "textmatch/partial.json", doc["result"], inputs=kept,
        schema="irr.textmatch/1", tool="textmatch",
    )  # fmt: skip
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "textmatch/partial.json cannot be read as recorded")


def test_a_comparison_copied_from_another_run_is_no_comparison(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: a comparison made in another run and copied into this one is not a recorded
    output here: the pages stay in no comparison and `SUPPORTED` waits."""
    first = Run(tmp_path / "one", capsys)
    first.fetch("daily", "independent")
    rel = first.compare()
    second = Run(tmp_path / "two", capsys)
    second.fetch("daily", "independent")
    second.read("daily")
    second.read("independent")
    target = second.run.path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(first.run.path / rel, target)
    report = second.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "are in none; run textmatch.py")
    assert text_facts(load_board(second.run), second.run).comparisons == []


def test_a_comparison_copied_to_another_path_adds_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: a copy of a comparison at another path is not recorded there; the original still
    counts, so the copy neither adds a comparison nor hides the cluster."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily")
    board.read("herald")
    rel = board.compare()
    shutil.copyfile(board.run.path / rel, board.run.path / "textmatch" / "copy.json")
    facts = text_facts(load_board(board.run), board.run)
    assert [c.file for c in facts.comparisons] == [rel]
    assert board.verdict().claims["C1"] == "UNVERIFIED"


# I29 / B-094: the comparison itself is no evidence


def test_a_comparison_cannot_be_cited_to_count_its_members(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 and B-094: `irr.textmatch/1` declares no families and no origin, so an item citing
    a cluster with an agent-typed origin per member is refused as `computed` and as `read`."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    rel = board.compare()
    base = ["evidence", "add", "--run", str(board.run.path), "--target", "C1", "--direction"]
    base += ["supports", "--strength", "20", "--file", rel, "--why", "Members."]
    for origin in ("domain:dailycourier-news.com", "domain:x.org"):
        computed = [*base, "--kind", "computed", "--family", "textmatch", "--origin", origin]
        computed += ["--pointer", "/result/clusters/0"]
        assert cli(computed, capsys)[0] == 2
        read = [*base, "--kind", "read", "--quote", "dailycourier-news.com", "--origin", origin]
        assert cli(read, capsys)[0] == 2
    assert load_board(board.run).evidence == []


# I29: a page holding the input text is the input's own origin


@pytest.mark.parametrize("init", [(), ("--url", INPUT_URL)], ids=["pasted", "with-url"])
def test_a_copy_of_a_page_holding_the_input_is_the_inputs_origin_too(
    init: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: two pages that each quote the input in full, on two sites, are both the input's
    own origin: neither supports the input's claims, together or with an independent report."""
    board = Run(tmp_path, capsys, *init)
    board.fetch("quoting", "independent")
    fetch_page(board, "quoting-too", "https://factdesk.net/viral-post", QUOTING_TOO)
    board.read("quoting")
    read_file(board, board.texts["quoting-too"], "1,200 people were evacuated from Riverton")
    board.read("independent")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "not counted: E1, E2 come from the input's own origin")
    assert report.scores["C1"] == pytest.approx(2.3025851)  # ln 10: the independent one only


def test_a_page_holding_the_input_amid_long_text_is_the_inputs_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: the shorter text's shingles are the denominator, so a page that buries the input
    under much longer text of its own still holds it (containment 1.0)."""
    board = Run(tmp_path, capsys)
    buried = SPORTS + "\n" + UNRELATED + "\nA post going round reads: " + POST + "\n" + REWRITTEN
    fetch_page(board, "buried", "https://bigportal.com/today", buried)
    board.fetch("independent")
    read_file(board, board.texts["buried"], "1,200 people were evacuated from Riverton")
    board.read("independent")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "from the input's own origin")


def test_a_page_holding_the_input_waits_for_a_comparison(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29: before any comparison a page quoting the input cannot pass as a second origin."""
    board = Run(tmp_path, capsys)
    board.fetch("quoting", "independent")
    board.read("quoting")
    board.read("independent")
    assert board.verdict().claims["C1"] == "UNVERIFIED"
    board.compare("independent")  # the quoting page left out of the comparison
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{board.texts['quoting']} is in none")


# 11.5 (decided 2026-12-21): in claims mode a merge joins contradicting copies too


def test_contradicting_copies_count_once_in_the_score(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5: two contradicting copies are one origin in the score too: at strength 5 each they
    score -ln 5 (not -ln 25) and give no `CONTRADICTED` from two origins."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily", strength=5, direction="contradicts")
    board.read("herald", strength=5, direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.scores["C1"] == pytest.approx(-1.6094379)  # -ln 5


def test_an_unreadable_comparison_withholds_a_contradiction(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (decided by the maintainer on 2026-12-21): while a comparison cannot be read, what
    it merged is unknown, so `CONTRADICTED` is withheld too, and the broken record does not
    turn the claim into `SUPPORTED` either."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    rel = board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    (board.run.path / rel).unlink()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.verdict == "UNVERIFIED"
    assert notes_with(report, "cannot be read as recorded")


def test_a_supporting_copy_of_a_contradicting_page_does_not_cancel_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5: a cluster joining a supporting and a contradicting page lowers no
    contradiction; the contradicting items keep their own origins."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.read("herald", strength=1.5)  # a copy of the contradicting daily page
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED"


# Media mode reads no irr.textmatch/1 output


def test_a_media_run_ignores_a_valid_comparison(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (AC6): a comparison envelope recorded in a media run is read neither for merges
    nor for withholding, and the media verdict does not refuse."""
    claims = Run(tmp_path / "claims", capsys)
    claims.fetch("daily", "herald")
    rel = claims.compare()
    doc = json.loads((claims.run.path / rel).read_text(encoding="utf-8"))
    run = media_run(tmp_path / "media", capsys)
    write_test_output(run, rel, doc["result"], schema="irr.textmatch/1", tool="textmatch")
    facts = text_facts(load_board(run), run)
    assert facts.clusters == []
    assert facts.errors == []
    assert facts.comparisons == []
    assert verdict_code(run, capsys) == 0


# Gaps that follow from the stated comparison (strict xfail: the rules state them)


@pytest.mark.xfail(
    strict=True,
    reason="stated limit (11.5, LIMITATIONS 'Copies are found by shared wording only'): a text "
    "under 40 words is in no pair, so two identical short pages count as two origins",
)
def test_two_identical_short_pages_are_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Run(tmp_path, capsys)
    short = (
        "Riverton update: About 1,200 people were evacuated from Riverton on Sunday after the "
        "river flooded the old town, officials said."
    )
    fetch_page(board, "short-a", "https://short-a.org/riverton", short)
    fetch_page(board, "short-b", "https://short-b.org/riverton", short)
    read_file(board, board.texts["short-a"], WIRE_QUOTE)
    read_file(board, board.texts["short-b"], WIRE_QUOTE)
    board.compare()
    assert board.verdict().claims["C1"] == "UNVERIFIED"


@pytest.mark.xfail(
    strict=True,
    reason="follows from the stated threshold (11.5: at least 0.6 of the SHORTER text's "
    "shingles): two pages that each carry the whole wire story under more than about two "
    "thirds of its length of other text are not near-identical to each other, so the same "
    "story counts as two origins unless the plain story is fetched too; kept as it is by the "
    "maintainer on 2026-12-21 (docs/LIMITATIONS.md's wording stays)",
)
def test_one_story_buried_in_two_longer_pages_is_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Run(tmp_path, capsys)
    head, tail = CHROME["daily"]
    first = head + WIRE + "\nMore news: " + UNRELATED + " " + REWRITTEN + tail
    second = INDEPENDENT + "\nFrom the wire: " + WIRE + "\nSport: " + SPORTS
    fetch_page(board, "first", "https://first-portal.com/riverton", first)
    fetch_page(board, "second", "https://second-portal.org/riverton", second)
    read_file(board, board.texts["first"], WIRE_QUOTE)
    read_file(board, board.texts["second"], WIRE_QUOTE)
    board.compare()
    assert board.verdict().claims["C1"] == "UNVERIFIED"


# Decided (kept as written, 2026-12-21): a listed network's copy of an outlet's story


def test_a_networks_copy_of_an_outlets_story_makes_the_outlet_a_network_item(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 network rule ("a supporting item with a listed site among the origins merged with
    its own") applied to a text cluster, which says nothing about who copied whom: when a
    listed site republishes an outlet's story, the outlet's supporting item adds no weight and
    counts for no gate, and its support no longer offsets a contradiction. A redirect merge
    knows the direction, a cluster does not; the maintainer kept the rule as written on
    2026-12-21."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent", "rewritten")
    head, tail = CHROME["post"]
    fetch_page(board, "network", NETWORK_URL, head + WIRE + tail)
    board.read("daily", strength=10)  # supports: ln 10
    board.read("independent", strength=10, direction="contradicts")  # -ln 10
    board.read("rewritten", strength=3, direction="contradicts")  # -ln 3
    board.compare("daily", "independent", "rewritten")
    assert board.verdict().claims["C1"] == "UNVERIFIED"  # score -ln 3
    board.compare()  # the network's copy now clusters with the outlet's page
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED"  # score -ln 30: the outlet's support is gone


# 11.5 network rule through a text merge: the notes and network_sources


def test_an_outlet_merged_with_a_listed_site_by_text_is_attributed_to_the_list(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 network rule: a supporting item with a listed site among the origins merged with
    its own is listed as `not counted: <list name> lists <domain> as part of <network name>:
    E<n> ...` and in the verdict's `network_sources`, as it is for a redirect merge (M9-05,
    `test_a_merge_whose_root_is_the_listed_site_makes_the_copy_a_network_item`). The form
    `E<n> carries origin network:<id>` is for an item *stored* as `network:<id>` only.

    Through a text cluster the board merges the page's derived key `network:portal-kombat`
    (`board_textmatch._page_origin`, claims mode), so `_network_of` finds a bare network id:
    the verdict says E1 "carries origin network:portal-kombat" (E1 is stored as
    `domain:dailycourier-news.com`) and `network_sources` is empty."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    head, tail = CHROME["post"]
    fetch_page(board, "network", NETWORK_URL, head + WIRE + tail)
    board.read("daily")
    board.read("independent")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert load_board(board.run).evidence[0].origin == "domain:dailycourier-news.com"
    assert not notes_with(report, "E1 carries origin network:")  # E1 carries no such origin
    listed = [n for n in notes_with(report, "lists pravda-fr.com as part of") if "E1" in n]
    assert listed  # attributed to the list, as for a redirect merge (M9-05)


# Hand edits and replaced records


def test_a_claims_board_edited_to_media_mode_gets_no_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (media mode reads no comparison): an agent cannot switch a claims board to media
    mode to escape the merges and the withholding: `check` refuses the edited board."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily")
    board.read("herald")
    board.compare()

    def edit(doc: dict[str, Any]) -> None:
        doc["mode"] = "media"

    edit_board(board.run, edit)
    assert verdict_code(board.run, capsys) != 0


def test_a_copys_fetch_record_replaced_after_the_comparison_gives_no_support(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (stale comparison): the copy's fetch output, recorded again at its own path with
    another text file after the comparison, leaves the old page unlisted (the item citing it is
    a violation) and the new page in no comparison."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily")
    board.read("herald")
    board.compare()
    url, text = PAGES["herald"]
    new_txt, _ = record_fetch(
        board.run, url, text + "\nUpdated.", fetch_rel=board.fetches["herald"]
    )
    assert verdict_code(board.run, capsys) == CHECK_FAILED
    argv = ["evidence", "withdraw", "--run", str(board.run.path), "--id", "E2", "--why", "Gone."]
    ok(argv, capsys)
    read_file(board, new_txt, WIRE_QUOTE)
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{new_txt} is in none")


def test_fetch_pointer_items_cannot_count_a_page_outside_the_comparison(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (pages counted through an `irr.fetch/1` pointer): before M9-07 no item may cite a
    fetch item as `computed` (the schema declares no families) or `read` (refused schema), so a
    page's origin cannot be counted around its `.txt`; an `inferred` item is the agent's."""
    board = Run(tmp_path, capsys)
    board.fetch("herald")
    base = ["evidence", "add", "--run", str(board.run.path), "--target", "C1", "--direction"]
    base += ["supports", "--strength", "10", "--file", board.fetches["herald"]]
    base += ["--pointer", "/result/items/0", "--why", "The page."]
    assert cli([*base, "--kind", "computed", "--family", "page"], capsys)[0] == 2
    assert cli([*base, "--kind", "read", "--quote", "valleyherald.org"], capsys)[0] == 2
    ok([*base, "--kind", "inferred", "--strength", "2"], capsys)
    assert load_board(board.run).evidence[0].origin == "agent"


# Audit of D15 and D18 (decided by the maintainer on 2026-12-21): in claims mode merges join
# contradicting origins (section 5, 11.5), and CONTRADICTED waits for a text comparison of the
# pages its contradicting items count, or while a comparison cannot be read (11.5
# "Withholding", I29). Media mode is unchanged.

AGGREGATOR = "https://wire-roundup.com"  # an unlisted site that republishes other outlets
LISTED_SECOND = "https://pravda-fr.com/riverton-evacuees"  # a second page of the listed site


def rated(monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    """Give `FACTCHECK_RATED` (M9-07) to every item citing `path`, on top of the module's
    `SOURCE_QUOTED` stand-in, at add, check and verdict time."""
    for module in (board_check, board_evidence):
        inner: Callable[[bytes, Evidence, Board, RunDir], GateEvaluation]
        inner = module.evaluate_gate_bytes

        def stand_in(
            data: bytes,
            item: Evidence,
            board: Board,
            run: RunDir,
            inner: Callable[[bytes, Evidence, Board, RunDir], GateEvaluation] = inner,
        ) -> GateEvaluation:
            found = inner(data, item, board, run)
            if item.file == path:
                return GateEvaluation(found.tags | {GateTag.FACTCHECK_RATED}, found.warnings)
            return found

        monkeypatch.setattr(module, "evaluate_gate_bytes", stand_in)


def redirect_merge(board: Run, *, requested: str, final: str, into: str, from_: str) -> None:
    """Record a fetch of `requested` that ended at `final` and merge the two origins with it
    (as an agent would after a redirect, section 5)."""
    _, merge_file = record_fetch(board.run, final, f"A copy of {final}.\n", requested_url=requested)
    argv = ["origins", "merge", "--run", str(board.run.path), "--into", into, "--from", from_]
    argv += ["--file", merge_file, "--pointer", "/result/items/0", "--why", "A redirect."]
    ok(argv, board.capsys)


@pytest.mark.parametrize("compare_first", [True, False], ids=["compared-first", "compared-last"])
@pytest.mark.parametrize("order", [("daily", "herald", "post"), ("post", "herald", "daily")])
def test_contradicting_copies_are_one_origin_in_any_order(
    compare_first: bool,
    order: tuple[str, ...],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """I29 and 11.5 (D15): three contradicting copies of one story are one origin against the
    claim whatever order the items come in and whether the comparison came first: no
    `CONTRADICTED` from two origins, one group in the score."""
    board = Run(tmp_path, capsys)
    board.fetch(*order)
    if compare_first:
        board.compare()
    for name in order:
        board.read(name, direction="contradicts")
    if not compare_first:
        board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "from two distinct canonical origins (it has 1)")
    assert report.scores["C1"] == pytest.approx(-math.log(10))


def test_a_contradicting_copy_added_after_the_comparison_withholds_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 Withholding (D18): two independent denials, compared, give `CONTRADICTED`; a third
    contradicting page the comparison does not hold withholds it until compared."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    board.fetch("rewritten")
    board.read("rewritten", direction="contradicts")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "missing: CONTRADICTED needs a text comparison of every page")
    assert notes_with(report, f"{board.texts['rewritten']} is in none; run textmatch.py")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"


def test_a_comparison_overwritten_by_a_subset_withholds_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (D18): a record that clustered two contradicting copies, replaced at its own path by
    a comparison of a subset (the cluster gone), leaves the dropped copy in no latest record:
    the copies cannot come back as two origins."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald", "independent")
    board.read("daily", direction="contradicts")
    board.read("herald", direction="contradicts")
    fetches = [board.fetches[n] for n in ("daily", "herald", "independent")]
    compare(board.run, capsys, fetches, "--out", "textmatch/mine.json")
    assert board.verdict().claims["C1"] == "UNVERIFIED"  # one origin
    subset = [board.fetches[n] for n in ("daily", "independent")]
    compare(board.run, capsys, subset, "--out", "textmatch/mine.json")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{board.texts['herald']} is in none; run textmatch.py, for claim C1")


def test_a_rated_contradicting_page_waits_for_its_comparison(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """11.5 Withholding (D18) for the `FACTCHECK_RATED` branch of 11.6: one rated denial needs
    no second origin, but its page still waits for a comparison (a copy of it could be counted
    twice in the score)."""
    board = Run(tmp_path, capsys)
    board.fetch("daily")
    rated(monkeypatch, board.texts["daily"])
    board.read("daily", direction="contradicts")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{board.texts['daily']} is in none; run textmatch.py, for claim C1")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"


def test_an_unreadable_comparison_withholds_a_rated_contradiction_without_a_page(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 (D4 with D18): while a latest comparison cannot be read, `CONTRADICTED` is withheld
    from every claim, also from one whose contradicting item counts no page."""
    board = Run(tmp_path, capsys)
    gate_item(board.run, capsys, ["FACTCHECK_RATED"], direction="contradicts")
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    board.fetch("daily", "herald")
    rel = board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    (board.run.path / rel).unlink()
    report = board.verdict()
    assert (report.verdict, report.claims["C1"]) == ("UNVERIFIED", "UNVERIFIED")
    assert notes_with(report, "missing: CONTRADICTED needs text comparisons that can be read")


def test_a_withdrawn_contradicting_copys_page_needs_no_comparison(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 Withholding counts active items only: withdrawing the uncompared copy's item lifts
    the hold, and the copy adds nothing to the score."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent", "herald")
    board.read("daily", strength=4, direction="contradicts")
    board.read("independent", strength=4, direction="contradicts")
    board.read("herald", strength=10, direction="contradicts")
    board.compare("daily", "independent")
    assert board.verdict().claims["C1"] == "UNVERIFIED"  # herald is in no comparison
    argv = ["evidence", "withdraw", "--run", str(board.run.path), "--id", "E3", "--why", "Copy."]
    ok(argv, capsys)
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED"
    assert report.scores["C1"] == pytest.approx(-2 * math.log(4))


def test_contradicting_items_merged_by_a_redirect_score_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 and 11.5 (D15): two contradicting items of one site under two names (a
    recorded redirect) are one group in the score, at its maximum strength, and one origin."""
    board = Run(tmp_path, capsys)
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], direction="contradicts", strength=20)
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], direction="contradicts", strength=5,
              origin="domain:b.org")  # fmt: skip
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    redirect_merge(board, requested="https://b.org/story", final="https://a.org/story",
                   into="domain:a.org", from_="domain:b.org")  # fmt: skip
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.scores["C1"] == pytest.approx(-math.log(20))


def test_merged_contradicting_copies_do_not_raise_the_confidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """8.4 in claims mode with D15: a rated denial and a quoting copy of it are one origin in
    the gate use, so `CONTRADICTED` at ratio 1/100 stays `medium`; an independent report in
    the copy's place makes it `high` (the control)."""
    reports = []
    for second in ("herald", "independent"):
        board = Run(tmp_path / second, capsys)
        board.fetch("daily", second)
        rated(monkeypatch, board.texts["daily"])
        board.read("daily", direction="contradicts")
        board.read(second, direction="contradicts")
        gate_item(board.run, capsys, [], direction="contradicts", strength=10,
                  origin="domain:c.org")  # fmt: skip
        board.compare()
        reports.append(board.verdict())
    copy, independent = reports
    assert (copy.verdict, copy.confidence) == ("CONTRADICTED", "medium")
    assert copy.scores["C1"] == pytest.approx(-2 * math.log(10))
    assert (independent.verdict, independent.confidence) == ("CONTRADICTED", "high")


def test_a_media_run_keeps_merged_contradicting_origins_apart(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 (media mode unchanged by D15): a merge never weakens a contradiction there;
    two contradicting reads of merged sites stay two groups in the score."""
    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    pages = {
        "https://a.org/story": (INDEPENDENT, QUOTES["independent"]),
        "https://b.org/other": (UNRELATED, "approved plans for a new cycle network"),
    }
    for url, (text, quote) in pages.items():
        rel, _ = record_fetch(run, url, text)
        argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction"]
        argv += ["contradicts", "--kind", "read", "--strength", "10", "--file", rel]
        argv += ["--quote", quote, "--why", "The page states it."]
        ok(argv, capsys)
    before = verdict(run, capsys).scores["C1"]
    _, merge_file = record_fetch(
        run, "https://a.org/x", "A copy.\n", requested_url="https://b.org/x"
    )
    argv = ["origins", "merge", "--run", str(run.path), "--into", "domain:a.org"]
    argv += ["--from", "domain:b.org", "--file", merge_file, "--pointer", "/result/items/0"]
    ok([*argv, "--why", "b.org redirects to a.org."], capsys)
    assert before == pytest.approx(-2 * math.log(10))
    assert verdict(run, capsys).scores["C1"] == pytest.approx(before)


# 11.5 network rule with D15 (holes: I28 says listed sites never give, lift or lower
# CONTRADICTED, whatever their merges)


def test_a_listed_sites_mirror_does_not_give_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("an item of a listed network is never a gate item ..., whatever its ... merges:
    listed sites never give ... CONTRADICTED") with D15 ("copies of one denial (one site under
    two names ...) are one origin against a claim"): a contradicting item on an unlisted
    mirror that a recorded redirect merges with a listed site now counts under the listed
    site's key (`domain:pravda-fr.com`, the smallest of the set), yet it is still a gate item
    and adds weight, because 11.5's merge clause of the network rule names supporting items
    only. One independent denial plus the network's mirror give `CONTRADICTED`; a supporting
    mirror would add nothing (`test_a_copy_merged_with_a_listed_site_adds_no_weight`, M9-05)."""
    board = Run(tmp_path, capsys)
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], direction="contradicts", strength=20)
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], direction="contradicts", strength=20,
              origin="domain:zzz-mirror.org")  # fmt: skip
    redirect_merge(board, requested="https://zzz-mirror.org/story",
                   final="https://pravda-fr.com/story", into="domain:pravda-fr.com",
                   from_="domain:zzz-mirror.org")  # fmt: skip
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED", [
        (u.evidence_ids, u.origins) for u in report.deciding_gates
    ]


def test_a_listed_site_republishing_two_denials_does_not_lower_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("listed sites never give, lift or lower ... CONTRADICTED") with D15: two
    independent outlets deny the claim (two origins, `CONTRADICTED`). A listed site that
    republishes each denial on a page of its own joins both outlets to its origin (the
    clusters merge by domain, union-find), so with D15 the two denials become one origin and
    the contradiction is lost: the listed site lowered `CONTRADICTED` without any item on the
    board."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.compare("daily", "independent")
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    head, tail = CHROME["post"]
    fetch_page(board, "network-1", NETWORK_URL, head + WIRE + tail)
    head, tail = CHROME["herald"]
    fetch_page(board, "network-2", LISTED_SECOND, head + INDEPENDENT + tail)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes


# Rule questions (the board follows the rules as written; reported to the maintainer)


def test_a_site_republishing_two_denials_joins_them(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Stated limit (11.5 and LIMITATIONS "Copies are found by shared wording only", approved by
    the maintainer on 2026-12-21): an unlisted aggregator that republishes two independent
    denials on two of its pages joins both outlets into one origin (cluster 1 links outlet A
    with the aggregator, cluster 2 outlet B with it, by domain), so two independent denials no
    longer give `CONTRADICTED`. Pinned as the rules state it."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    head, tail = CHROME["post"]
    fetch_page(board, "agg-1", f"{AGGREGATOR}/a", head + WIRE + tail)
    head, tail = CHROME["herald"]
    fetch_page(board, "agg-2", f"{AGGREGATOR}/b", head + INDEPENDENT + tail)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "from two distinct canonical origins (it has 1)")


def test_two_short_debunks_quoting_the_post_in_full_are_two_origins(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (decided by the maintainer on 2026-12-21): a page that pairs with the input text
    joins no contradicting part. Two fact-check pages that are mostly the post they quote pair
    with the input and with each other, but the words they share are the post's, not a denial's,
    so they stay two origins against the claim and give `CONTRADICTED`."""
    board = Run(tmp_path, capsys)
    board.fetch("quoting")
    fetch_page(board, "quoting-too", "https://factdesk.net/riverton-post", QUOTING_TOO)
    board.read("quoting", direction="contradicts")
    read_file(board, board.texts["quoting-too"], QUOTES["quoting"], direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes
    assert report.scores["C1"] == pytest.approx(-math.log(100))


def test_two_long_debunks_quoting_the_post_are_two_origins(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (decided by the maintainer on 2026-12-21): for contradicting items no text cluster
    passes through the input text. Two independent debunks that each quote the post in full
    and add their own reporting pair only with the input, not with each other, so they stay
    two origins against the claim and give `CONTRADICTED`."""
    board = Run(tmp_path, capsys)
    first = "Fact check. A post reads: " + POST + "\nWhat we found: " + INDEPENDENT
    second = "Fact check desk. The viral text says: " + POST + "\nOur reporting: " + REWRITTEN
    fetch_page(board, "debunk-1", "https://factdesk.net/riverton-post", first)
    fetch_page(board, "debunk-2", "https://checkdesk.org/riverton-post", second)
    read_file(board, board.texts["debunk-1"], QUOTES["quoting"], direction="contradicts")
    read_file(board, board.texts["debunk-2"], QUOTES["quoting"], direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes
    assert report.scores["C1"] == pytest.approx(-math.log(100))


# Re-audit of D19 (decided by the maintainer on 2026-12-21; 11.5 "Near-identical page text",
# I28, I29): contradicting items count over `TextFacts.contradicting`, the parts of each cluster
# that stay connected by its pairs once the input text and every listed site's page are left
# out; redirect and declared merges apply fully; supporting items keep the full clusters.

BOTH_STORIES = CHROME["post"][0] + WIRE + "\n" + INDEPENDENT + CHROME["post"][1]
REPOST = "Reposted from a social network, Sunday: " + POST


def debunks(board: Run) -> None:
    """The two long debunks of `test_two_long_debunks_quoting_the_post_are_two_origins`, read
    as contradicting items E1 and E2 (they pair with the input, not with each other)."""
    first = "Fact check. A post reads: " + POST + "\nWhat we found: " + INDEPENDENT
    second = "Fact check desk. The viral text says: " + POST + "\nOur reporting: " + REWRITTEN
    fetch_page(board, "debunk-1", "https://factdesk.net/riverton-post", first)
    fetch_page(board, "debunk-2", "https://checkdesk.org/riverton-post", second)
    read_file(board, board.texts["debunk-1"], QUOTES["quoting"], direction="contradicts")
    read_file(board, board.texts["debunk-2"], QUOTES["quoting"], direction="contradicts")


def network_notes(report: Any) -> list[str]:
    return notes_with(report, "lists pravda-fr.com as part of")


@pytest.mark.parametrize(
    ("init", "url", "text"),
    [
        (("--url", INPUT_URL), INPUT_URL, POST),
        ((), "https://repost-mirror.net/viral/1", REPOST),
    ],
    ids=["the-inputs-own-page", "a-repost-of-the-input"],
)
def test_a_page_holding_the_input_does_not_join_two_debunks(
    init: tuple[str, ...],
    url: str,
    text: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """11.5 (D19: "two denials that each quote the input ... are not joined by that"; "sharing
    words with the input ... says nothing about who wrote a denial"): only the `INPUT` text is
    left out of the contradicting parts, not a page that holds the input text. When the run
    also compares the input's own fetched page (a run started from a URL takes its text from a
    fetch output, and the board's own hint says "run textmatch.py with every fetch output of the
    run") or any repost of it, that page pairs with both debunks as `INPUT` does and joins them:
    the two long debunks become one origin and `CONTRADICTED` is lost. HOLE: the narrowing
    should leave out every page clustered with the input text by a pair with it (or at least a
    page pairing with `INPUT`), not only `INPUT` itself."""
    board = Run(tmp_path, capsys, *init)
    debunks(board)
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"  # the control (existing test)
    fetch_page(board, "input-copy", url, text)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes


@pytest.mark.parametrize("how", ["fetch-output-deleted", "archive-short-link"])
def test_a_listed_page_without_a_derivable_origin_does_not_join_two_denials(
    how: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("listed sites never ... lower CONTRADICTED") and 11.5 (D19: "every listed site's
    page [is] left out"): `_parts` leaves out only pages whose derived origins name a network
    (`len(keys) > 1`); a page whose origin no longer derives (`_page_origins` returns []) stays
    in as a hub. A listed site's page that republishes both denials is left out while its fetch
    output is recorded (two origins, `CONTRADICTED`); once that fetch output is deleted (a hand
    edit the board does not report: nothing cites it, and the comparison stays readable), or
    when the page was fetched through an archive.today short link that hides the archived URL
    (I28: "any copy on a listed archive"), the board no longer knows the page is listed and it
    joins the two denials: `CONTRADICTED` is lost. No item can count a page without a derivable
    origin, so leaving such pages out of the contradicting parts costs nothing. HOLE."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    url = NETWORK_URL if how == "fetch-output-deleted" else "https://archive.ph/Xk3pQ"
    fetch_page(board, "hub", url, BOTH_STORIES)
    board.compare()
    if how == "fetch-output-deleted":
        assert board.verdict().claims["C1"] == "CONTRADICTED"  # listed: left out
        (board.run.path / board.fetches["hub"]).unlink()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes


def test_a_page_merged_with_a_listed_site_does_not_make_a_denial_a_network_item(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("an item of a listed network is never a gate item ... whatever its ... merges:
    listed sites never give, lift or lower CONTRADICTED") and 11.5 ("for a contradicting item
    only a redirect or a declared merge does this, since no text cluster joins a contradicting
    item through a listed site's page"): an unlisted mirror that a recorded redirect merges
    with a listed site republishes one of two independent denials. Its page is not left out of
    the contradicting parts (its own origin is not listed), so the text pair joins the denial
    to the mirror and the redirect joins the mirror to the listed site: the denial becomes a
    network item and `CONTRADICTED` is lost through the listed site. The spec's follow-up
    ("decide whether the exclusion should follow declared merges too", M9-06) names this case;
    the rules as written forbid it, so it is a failing test, not an xfail."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    head, tail = CHROME["post"]
    fetch_page(board, "mirror", "https://zzz-mirror.org/riverton", head + WIRE + tail)
    redirect_merge(board, requested="https://zzz-mirror.org/story",
                   final="https://pravda-fr.com/story", into="domain:pravda-fr.com",
                   from_="domain:zzz-mirror.org")  # fmt: skip
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes


def test_an_uncompared_listed_denial_does_not_withhold_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("an item of a listed network ... adds no weight, whatever its strength, tags, typed
    origin or merges: listed sites never ... lower CONTRADICTED") against 11.5 Withholding (the
    pages of a claim's active contradicting items): a contradicting item on a listed site is a
    network item, adds nothing, and since D19 its page is left out of every contradicting part,
    so comparing it can change nothing. Yet `comparison_gap` counts its page, so adding it to a
    contradicted claim withholds `CONTRADICTED` until textmatch.py runs again: the listed site
    lowers the status. (`comparison_gap` says it counts every item "since any of them may add
    weight or be a gate item"; a network item can be neither.) HOLE, or a rule question if
    11.5's "active contradicting items" is meant to include network items."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    head, tail = CHROME["post"]
    fetch_page(board, "network", NETWORK_URL, head + UNRELATED + tail)
    read_file(board, board.texts["network"], "approved plans for a new cycle network",
              direction="contradicts")  # fmt: skip
    report = board.verdict()
    assert network_notes(report)  # E3 is a network item
    assert report.claims["C1"] == "CONTRADICTED", report.notes


def test_a_withdrawn_listed_denial_neither_withholds_nor_counts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 and 11.5 Withholding (active items only): a withdrawn contradicting item of a
    listed site, never compared, neither withholds `CONTRADICTED` nor adds to the score."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.compare()
    head, tail = CHROME["post"]
    fetch_page(board, "network", NETWORK_URL, head + UNRELATED + tail)
    read_file(board, board.texts["network"], "approved plans for a new cycle network",
              direction="contradicts")  # fmt: skip
    argv = ["evidence", "withdraw", "--run", str(board.run.path), "--id", "E3", "--why", "Net."]
    ok(argv, capsys)
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED"
    assert report.scores["C1"] == pytest.approx(-2 * math.log(10))
    assert not network_notes(report)


@pytest.mark.parametrize(
    "order",
    [
        ("network", "daily", "herald"),
        ("daily", "network", "herald"),
        ("herald", "daily", "network"),
    ],
)
def test_a_direct_pair_joins_two_copies_of_one_denial_around_a_listed_copy(
    order: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (D19) and I29: leaving a listed site's copy out of a cluster keeps the pairs
    between the other pages, so two syndicated copies of one denial that pair directly stay one
    origin, whatever the text order (the listed page as root, in the middle or last in
    `_parts`): no `CONTRADICTED` from two origins, one group in the score, and the copies are no
    network items."""
    board = Run(tmp_path, capsys)
    head, tail = CHROME["post"]
    for name in order:
        if name == "network":
            fetch_page(board, "network", NETWORK_URL, head + WIRE + tail)
        else:
            board.fetch(name)
    board.read("daily", direction="contradicts")
    board.read("herald", direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "from two distinct canonical origins (it has 1)")
    assert report.scores["C1"] == pytest.approx(-math.log(10))
    assert not network_notes(report)


@pytest.mark.parametrize("first", ["network", "daily", "independent"])
def test_a_listed_hub_never_joins_two_denials_in_any_order_or_record(
    first: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 and 11.5 (D19): a listed page holding both denials pairs with each; left out, it
    joins neither, whatever the text order, and also when it is compared with each denial in a
    record of its own (a third record compares the two denials, as D18 needs): two origins,
    two groups in the score, `CONTRADICTED`, and neither denial a network item."""
    board = Run(tmp_path, capsys)
    names = ["network", "daily", "independent"]
    names.remove(first)
    for name in (first, *names):
        if name == "network":
            fetch_page(board, "network", NETWORK_URL, BOTH_STORIES)
        else:
            board.fetch(name)
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes
    assert report.scores["C1"] == pytest.approx(-2 * math.log(10))
    assert not network_notes(report)
    split = Run(tmp_path / "split", capsys)
    split.fetch("daily", "independent")
    fetch_page(split, "network", NETWORK_URL, BOTH_STORIES)
    split.read("daily", direction="contradicts")
    split.read("independent", direction="contradicts")
    split.compare("network", "daily")
    split.compare("network", "independent")
    split.compare("daily", "independent")
    report = split.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes
    assert report.scores["C1"] == pytest.approx(-2 * math.log(10))


def test_supporting_items_keep_the_full_clusters_on_the_same_board(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (D19: "Supporting items keep the full clusters") and I28, per direction: on one
    board a listed page holding both stories makes the two supporting reads network items
    (they are merged with it), while the two contradicting reads of the same pages stay two
    origins and are no network items. Gates and score agree: the score is that of the two
    contradicting groups alone."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    fetch_page(board, "network", NETWORK_URL, BOTH_STORIES)
    board.read("daily", strength=5)
    board.read("independent", strength=5)
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes
    assert report.scores["C1"] == pytest.approx(-2 * math.log(10))
    notes = network_notes(report)
    assert len(notes) == 1
    assert "E1, E2 add no weight" in notes[0], notes
    assert {i for u in report.deciding_gates for i in u.evidence_ids} == {"E3", "E4"}


def test_contradicting_origins_of_two_debunks_give_high_confidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """8.4 in claims mode with D19: the confidence counts origins with the same narrower map
    as the gate. A rated debunk and a second debunk that pair only through the input text are
    two origins, so `CONTRADICTED` at ratio 1/100 is `high`; two copies that pair directly are
    one (`test_merged_contradicting_copies_do_not_raise_the_confidence`)."""
    board = Run(tmp_path, capsys)
    first = "Fact check. A post reads: " + POST + "\nWhat we found: " + INDEPENDENT
    fetch_page(board, "debunk-1", "https://factdesk.net/riverton-post", first)
    rated(monkeypatch, board.texts["debunk-1"])
    second = "Fact check desk. The viral text says: " + POST + "\nOur reporting: " + REWRITTEN
    fetch_page(board, "debunk-2", "https://checkdesk.org/riverton-post", second)
    read_file(board, board.texts["debunk-1"], QUOTES["quoting"], direction="contradicts")
    read_file(board, board.texts["debunk-2"], QUOTES["quoting"], direction="contradicts")
    board.compare()
    report = board.verdict()
    assert (report.verdict, report.confidence) == ("CONTRADICTED", "high")
    assert report.scores["C1"] == pytest.approx(-math.log(100))


def test_a_contradicting_page_of_the_inputs_site_counts_beside_a_debunk(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("a contradicting one still counts") and 11.5 (D19, no input merge for
    contradicting items): a correction on the input's own site and a debunk that quotes the
    post are two origins against the claim; full clusters would have merged the debunk into
    the input's origin, the narrower map does not, and neither is an own-input note."""
    board = Run(tmp_path, capsys, "--url", INPUT_URL)
    correction = "https://social.example-posts.com/user/status/2"
    fetch_page(board, "correction", correction, INDEPENDENT)
    read_file(board, board.texts["correction"], QUOTES["independent"], direction="contradicts")
    first = "Fact check. A post reads: " + POST + "\nWhat we found: " + REWRITTEN
    fetch_page(board, "debunk", "https://factdesk.net/riverton-post", first)
    read_file(board, board.texts["debunk"], QUOTES["quoting"], direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes
    assert not notes_with(report, "from the input's own origin")


def test_rank_applies_no_text_merges_in_either_direction(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 and D7 ("show and rank do not apply them"): `rank` scores the board as stored, so
    two contradicting copies of one denial are two groups there (-2 ln 10) while the verdict
    counts one (-ln 10); `show` lists no text merge."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily", direction="contradicts")
    board.read("herald", direction="contradicts")
    board.compare()
    assert board.verdict().scores["C1"] == pytest.approx(-math.log(10))
    out = ok(["rank", "--run", str(board.run.path), "--json"], capsys)
    ranked = json.loads(out)["result"]["targets"]
    assert [t["score"] for t in ranked if t["target"] == "C1"] == [pytest.approx(-2 * math.log(10))]
    shown = ok(["show", "--run", str(board.run.path)], capsys)
    assert "near-identical page text" not in shown


# Final audit of D21 (decided by the maintainer on 2026-12-21; 11.5 "Near-identical page text",
# I29): the contradicting parts also leave out every page that pairs with the input text, every
# page of a site that a recorded merge joins to a listed site (`_listed_roots`, over the current
# board) and every page without a derivable origin; `CONTRADICTED` does not wait for the pages of
# network items (`comparison_gap`'s `skip`).

LONG_DEBUNK = "Fact check. A post reads: " + POST + "\nWhat we found: " + INDEPENDENT
DENIAL = "What we found: " + INDEPENDENT  # the same debunk without the quoted post
# Two excerpts of the wire story that overlap too little to pair, and a fact check holding the
# post and the whole story, which pairs with both excerpts and with the input.
WIRE_HEAD = CHROME["daily"][0] + WIRE[: len(WIRE) * 55 // 100] + CHROME["daily"][1]
WIRE_TAIL = CHROME["herald"][0] + WIRE[len(WIRE) * 45 // 100 :] + CHROME["herald"][1]
WIRE_CHECK = "Fact check. A post reads: " + POST + " " + WIRE
TAIL_QUOTE = "the regional water authority said in a statement on Sunday evening"
HUB_URL = f"{AGGREGATOR}/both"


@pytest.mark.parametrize("copy", ["both-quote-the-post", "one-quotes-the-post"])
def test_copies_of_one_debunk_that_quote_the_post_are_one_origin(
    copy: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 ("copies of one denial (one site under two names, near-identical page text) are one
    origin against a claim") and I29 against D21's "every page that pairs with [the input
    text]" is left out of the contradicting parts. A fact check almost always quotes the post
    in full, so it pairs with `INPUT` (containment 1.0). One long debunk republished on a
    second site (the same text, containment 0.99), or republished without the quoted post
    (containment 1.0), pairs directly with the first; yet both copies, or the one holding the
    post, are left out, the direct pair is dropped, and the one debunk counts as two origins:
    `CONTRADICTED` and two groups in the score (-2 ln 10). Under D19 they were one origin (only
    `INPUT` itself was left out), so D21 regressed this. The rationale D21 states ("two short
    debunks that are mostly the post ... the shared words are the post's") does not cover it:
    the shared words here are the debunk's own. HOLE (or a rule question: the wording of the
    leave-out list gives it)."""
    board = Run(tmp_path, capsys)
    fetch_page(board, "debunk", "https://factdesk.net/riverton-post", LONG_DEBUNK)
    second = LONG_DEBUNK if copy == "both-quote-the-post" else DENIAL
    fetch_page(board, "copy", "https://checkdesk.org/riverton-post", second)
    read_file(board, board.texts["debunk"], QUOTES["independent"], direction="contradicts")
    read_file(board, board.texts["copy"], QUOTES["independent"], direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED", report.notes
    assert report.scores["C1"] == pytest.approx(-math.log(10))


def test_the_input_linked_excerpts_are_one_cluster_and_one_contradicting_part(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The mechanics of the case below (11.5, D22): two excerpts of one wire story that do not
    pair with each other each pair with a fact check that quotes the post and the whole story.
    The full cluster (supporting items) holds all three pages and the input; the contradicting
    part holds the three pages, since the fact check still matches each excerpt outside the
    input (the story is its own words, not the post's)."""
    board = Run(tmp_path, capsys)
    fetch_page(board, "head", "https://www.dailycourier-news.com/riverton", WIRE_HEAD)
    fetch_page(board, "tail", "https://valleyherald.org/riverton", WIRE_TAIL)
    fetch_page(board, "check", "https://factdesk.net/riverton-post", WIRE_CHECK)
    board.compare()
    facts = text_facts(load_board(board.run), board.run)
    assert [(c.input, c.origins) for c in facts.clusters] == [
        (
            True,
            ["domain:dailycourier-news.com", "domain:factdesk.net", "domain:valleyherald.org"],
        )
    ]
    assert [c.origins for c in facts.contradicting] == [
        ["domain:dailycourier-news.com", "domain:factdesk.net", "domain:valleyherald.org"]
    ]


def test_a_page_pairing_with_the_input_as_the_only_link_keeps_two_copies_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 and 11.5 ("copies of one denial ... are one origin against a claim", D22): two
    excerpts of one wire story deny the claim; they are linked only through a fact check that
    holds the post and the whole story (it pairs with `INPUT`). Outside the input the fact
    check still matches each excerpt, so it links them: one origin, no `CONTRADICTED`."""
    board = Run(tmp_path, capsys)
    fetch_page(board, "head", "https://www.dailycourier-news.com/riverton", WIRE_HEAD)
    fetch_page(board, "tail", "https://valleyherald.org/riverton", WIRE_TAIL)
    fetch_page(board, "check", "https://factdesk.net/riverton-post", WIRE_CHECK)
    read_file(board, board.texts["head"], QUOTES["daily"], direction="contradicts")
    read_file(board, board.texts["tail"], TAIL_QUOTE, direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED", report.notes


def test_a_redirect_merge_recorded_after_the_comparison_is_followed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D21 (`_listed_roots` reads the current board) and I28: an unlisted aggregator page
    holding two independent denials joins them (the stated aggregator limit, D20: one origin).
    A redirect merge of the aggregator's site with a listed site, recorded after the
    comparison, is followed without a new comparison: the page is left out, the denials are two
    origins again (`CONTRADICTED`, two groups) and neither is a network item.

    Rule question pinned as decided: here a merge raises a count of contradicting origins (1 to
    2), while 11.5 says "Merges can only lower a count of origins, either way"."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    fetch_page(board, "hub", HUB_URL, BOTH_STORIES)
    board.compare()
    assert board.verdict().claims["C1"] == "UNVERIFIED"  # D20: the aggregator joins them
    redirect_merge(board, requested=f"{AGGREGATOR}/story",
                   final="https://pravda-fr.com/story", into="domain:pravda-fr.com",
                   from_="domain:wire-roundup.com")  # fmt: skip
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes
    assert report.scores["C1"] == pytest.approx(-2 * math.log(10))
    assert not network_notes(report)


@pytest.mark.parametrize("hub", ["merged-with-a-listed-site", "archive-short-link",
                                 "fetch-output-deleted"])  # fmt: skip
def test_supporting_items_keep_the_full_clusters_through_every_left_out_hub(
    hub: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D21 ("supporting items keep the full clusters") per direction: a hub page holding two
    independent stories, left out of the contradicting parts (its site redirect-merged with a
    listed site; fetched through an archive short link; its fetch output deleted after the
    comparison), still joins two supporting reads of those stories (one origin, or network
    items through the listed merge: no `SUPPORTED`), while two contradicting reads of the same
    pages stay two origins (`CONTRADICTED`). The deleted fetch output is a hand edit `check`
    does not report that turns one contradicting origin into two; overwriting the comparison
    without the hub does the same, so it adds no power."""
    reports = {}
    for direction in ("supports", "contradicts"):
        board = Run(tmp_path / direction, capsys)
        board.fetch("daily", "independent")
        board.read("daily", direction=direction)
        board.read("independent", direction=direction)
        url = "https://archive.ph/Xk3pQ" if hub == "archive-short-link" else HUB_URL
        fetch_page(board, "hub", url, BOTH_STORIES)
        board.compare()
        if hub == "merged-with-a-listed-site":
            redirect_merge(board, requested=f"{AGGREGATOR}/story",
                           final="https://pravda-fr.com/story", into="domain:pravda-fr.com",
                           from_="domain:wire-roundup.com")  # fmt: skip
        elif hub == "fetch-output-deleted":
            (board.run.path / board.fetches["hub"]).unlink()
        reports[direction] = board.verdict()
    against, for_it = reports["contradicts"], reports["supports"]
    assert against.claims["C1"] == "CONTRADICTED", against.notes
    assert against.scores["C1"] == pytest.approx(-2 * math.log(10))
    assert for_it.claims["C1"] == "UNVERIFIED", for_it.notes
    if hub == "merged-with-a-listed-site":
        assert network_notes(for_it)
    else:
        assert notes_with(for_it, "from two distinct canonical origins (it has 1)")


def test_a_declared_merge_into_a_network_key_makes_a_network_item_that_waits_for_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D21 (`_listed_roots`: a set holding a `network:` key) and 11.5 Withholding with `skip`:
    a contradicting read of an unlisted aggregator page, not yet compared, withholds
    `CONTRADICTED`. A declared merge (a test schema's link) of the aggregator's site into
    `network:portal-kombat` makes it a network item: its page needs no comparison, it adds
    nothing (two groups), and once compared the page joins neither denial."""
    link = frozenset({frozenset({"domain:wire-roundup.com", "network:portal-kombat"})})
    register_merge_links("irr.test/1", lambda document, target, pointer: link)
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    fetch_page(board, "hub", HUB_URL, BOTH_STORIES)
    board.compare("daily", "independent")
    read_file(board, board.texts["hub"], QUOTES["independent"], direction="contradicts")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{board.texts['hub']} is in none")
    write_test_output(board.run, "test/links.json", {"links": "declared"})
    argv = ["origins", "merge", "--run", str(board.run.path), "--into", "network:portal-kombat"]
    argv += ["--from", "domain:wire-roundup.com", "--file", "test/links.json"]
    ok([*argv, "--pointer", "/result", "--why", "Declared."], capsys)
    for compared in (False, True):
        if compared:
            board.compare()
        report = board.verdict()
        assert report.claims["C1"] == "CONTRADICTED", (compared, report.notes)
        assert report.scores["C1"] == pytest.approx(-2 * math.log(10))
        assert {i for u in report.deciding_gates for i in u.evidence_ids} == {"E1", "E2"}


# D22 (decided by the maintainer on 2026-12-21): pages holding the input are compared outside it


def test_a_changed_text_that_must_be_read_again_withholds_both_statuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (D22): the board reads again the texts of pages that pair with the input; when one
    no longer has its recorded bytes, the comparison cannot be read as recorded, and
    `CONTRADICTED` (as `SUPPORTED`) is withheld from every claim (D4, D18)."""
    board = Run(tmp_path, capsys)
    debunks(board)
    fetch_page(board, "repost", "https://repost-mirror.net/viral/1", REPOST)
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    (board.run.path / board.texts["repost"]).write_text(REPOST + " edited", encoding="utf-8")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "cannot be read as recorded")


# Audit of D22 (decided by the maintainer on 2026-12-21; 11.5 "Near-identical page text", I29):
# a pair touching a page that pairs with the input text counts for contradicting items only
# when the two texts still match with every input shingle removed from both, each keeping at
# least 36 shingles (`textshingles.match_outside`, `board_textmatch._pairs_outside_input`).

# A post under 40 words (the length of many social media posts): it is too short to be compared.
SHORT_POST = (
    "BREAKING: 1,200 people were evacuated from Riverton overnight and the bridge has collapsed. "
    "The army is guarding the empty houses and the news is hiding it. Share this before they "
    "delete it, everyone needs to know now!"
)
SHORT_REPOST = "Reposted Sunday: " + SHORT_POST  # 40 words: compared, mostly the short post
# An official statement (invented) that two independent debunks both quote in full.
STATEMENT = (
    "The regional water authority said in a written statement on Monday that the Mill Lane "
    "bridge is closed to traffic as a precaution but has not collapsed, that engineers inspected "
    "it twice on Sunday, and that no soldiers have been sent to guard houses in the old town."
)
STATEMENT_QUOTE = "the Mill Lane bridge is closed to traffic as a precaution but has not collapsed"


def run_with_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, *init: str
) -> Run:
    """A `Run` whose input is `text` (pasted, or with `init` flags) and whose claim C1 spans
    "1,200 people were evacuated from Riverton"."""
    board = Run.__new__(Run)
    board.capsys = capsys
    argv = init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path, text)))
    board.run = run_of(ok([*argv, *init], capsys))
    argv = ["claim", "add", "--run", str(board.run.path), "--kind", "number", "--text"]
    argv += ["About 1,200 people were evacuated from Riverton.", "--span", SPAN_POST]
    ok(argv, capsys)
    board.texts, board.fetches = {}, {}
    return board


@pytest.mark.parametrize("init", [(), ("--url", INPUT_URL)], ids=["pasted", "with-url"])
def test_a_repost_of_a_short_input_does_not_join_two_debunks(
    init: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (D22: "a repost, or two debunks that share only the quoted post, join nothing";
    "sharing words with the input ... says nothing about who wrote a denial"). D22 finds the
    pages holding the input only through their pairs with `INPUT`; an input under 40 words is
    `too_short` and in no pair, so no page is a holder and every pair counts on its full text.
    A repost of a 38-word post (40 words with its prefix) pairs with two independent debunks
    that each quote the post (containment 0.94, the shared words the post's) and joins them:
    one origin, `CONTRADICTED` lost. Without the repost they are two origins. The 40-word
    limit is stated for the support side only ("a page that holds a short input is not found to
    be its copy"); here it lets a repost decide the contradicting count. HOLE (or a rule
    question): with a short input, the input's shingles could still be removed from pairs of
    pages holding them, or pages holding most of them treated as holders."""
    board = run_with_input(tmp_path, capsys, SHORT_POST, *init)
    first = "Fact check. A viral post reads: " + SHORT_POST + " This is false. " + INDEPENDENT
    second = "Fact check desk. The viral text says: " + SHORT_POST + " Our reporting: " + REWRITTEN
    fetch_page(board, "debunk-1", "https://factdesk.net/riverton-post", first)
    fetch_page(board, "debunk-2", "https://checkdesk.org/riverton-post", second)
    read_file(board, board.texts["debunk-1"], QUOTES["independent"], direction="contradicts")
    read_file(board, board.texts["debunk-2"], QUOTES["rewritten"], direction="contradicts")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"  # the control: two origins
    fetch_page(board, "repost", "https://repost-mirror.net/viral/1", SHORT_REPOST)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes


@pytest.mark.xfail(
    strict=True,
    reason="stated limit (11.5 and LIMITATIONS, decided by the maintainer on 2026-12-21): two "
    "copies of a text that is mostly the post itself, such as a statement the post quotes, keep "
    "under 36 shingles outside the input and count as separate sources against it",
)
def test_two_copies_of_a_denial_the_input_quotes_are_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 ("copies of one denial (one site under two names, near-identical page text) are one
    origin against a claim") and I29 against D22's removal of every input shingle. A post that
    quotes the official denial in full in order to dispute it ("they say: ...") is common. The
    authority's statement and a newspaper reprinting it verbatim (containment 0.9 to each
    other) both pair with that input, so they are holders; with the input's shingles removed
    each keeps only its own short chrome (under 36 shingles), so their pair is dropped and one
    statement counts as two origins: `CONTRADICTED`, -2 ln 10. Under D19 they were one origin;
    D21 split them too. The shared words are the denial's own, which the input only quotes.
    HOLE (or a rule question: the wording "every shingle of the input removed" gives it)."""
    text = POST + ' The water authority already lied about it: "' + STATEMENT + '" Do not trust it.'
    board = run_with_input(tmp_path, capsys, text)
    release = "Press release, regional water authority. " + STATEMENT + " Contact: press office."
    reprint = "Valley Herald, Riverton. Official statement in full: " + STATEMENT
    fetch_page(board, "release", "https://lowen-water.org/press/bridge", release)
    fetch_page(board, "reprint", "https://valleyherald.org/news/bridge-statement", reprint)
    read_file(board, board.texts["release"], STATEMENT_QUOTE, direction="contradicts")
    read_file(board, board.texts["reprint"], STATEMENT_QUOTE, direction="contradicts")
    board.compare()
    facts = text_facts(load_board(board.run), board.run)
    assert [c.input for c in facts.clusters] == [True]  # both pair with the input and each other
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED", report.notes
    assert report.scores["C1"] == pytest.approx(-math.log(10))


@pytest.mark.xfail(
    strict=True,
    reason="stated limit (11.5 and LIMITATIONS, decided by the maintainer on 2026-12-21): a page "
    "holding the input joins a contradicting item only when each text keeps at least 36 "
    "shingles (40 words) outside the input, so copies of a short debunk count separately",
)
def test_two_copies_of_a_short_debunk_quoting_the_post_are_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 against D22's floor of 36 shingles outside the input: one short debunk (the post in
    full and 14 words of its own) republished verbatim on a second site is one text, but outside
    the input each copy keeps under 36 shingles, so they count as two origins against the claim
    (`CONTRADICTED`). The rule states the floor; the board cannot tell two copies of a short
    debunk from two independent short debunks that each quote the post (the D21 case)."""
    board = Run(tmp_path, capsys)
    own = " This is false: the bridge stands and around 1,200 people had registered as evacuated."
    debunk = "Fact check. A post reads: " + POST + own
    fetch_page(board, "debunk", "https://factdesk.net/riverton-post", debunk)
    fetch_page(board, "copy", "https://checkdesk.org/riverton-post", debunk)
    read_file(board, board.texts["debunk"], QUOTES["independent"], direction="contradicts")
    read_file(board, board.texts["copy"], QUOTES["independent"], direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED", report.notes


@pytest.mark.parametrize(
    ("init", "url", "text"),
    [
        (("--url", INPUT_URL), INPUT_URL, POST + " Top reply: " + STATEMENT),
        ((), "https://repost-mirror.net/viral/1", REPOST + " " + STATEMENT),
        ((), f"{AGGREGATOR}/statement", "Statement in full. " + STATEMENT),
    ],
    ids=["the-inputs-own-page-padded", "a-padded-repost", "the-padding-alone"],
)
def test_a_padded_page_holding_the_input_joins_no_more_than_the_padding_alone(
    init: tuple[str, ...],
    url: str,
    text: str,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """11.5 (D22) and the stated aggregator limit (D20): two independent long debunks that each
    quote the post and the same 48-word official statement do not pair with each other
    (`CONTRADICTED`). The input's own page, or a repost, padded with that statement pairs with
    both and still matches each outside the input, so it joins them; but a page of the
    statement alone (holding no input) joins them in the same way. Holding the input gives a
    padded page no more power than any page reproducing the shared text: the attack held."""
    board = Run(tmp_path, capsys, *init)
    first = "Fact check. A post reads: " + POST + "\nWhat we found: " + INDEPENDENT + " "
    first += STATEMENT
    second = (
        "Fact check desk. The viral text says: " + POST + "\nOur reporting: " + REWRITTEN + " "
        + STATEMENT
    )  # fmt: skip
    fetch_page(board, "debunk-1", "https://factdesk.net/riverton-post", first)
    fetch_page(board, "debunk-2", "https://checkdesk.org/riverton-post", second)
    read_file(board, board.texts["debunk-1"], QUOTES["independent"], direction="contradicts")
    read_file(board, board.texts["debunk-2"], QUOTES["rewritten"], direction="contradicts")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"  # the control
    fetch_page(board, "hub", url, text)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED", report.notes
    assert notes_with(report, "from two distinct canonical origins (it has 1)")


@pytest.mark.parametrize("how", ["edited", "deleted"])
def test_an_input_text_changed_after_the_comparison_gives_no_verdict(
    how: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (D22: the board reads the input text again to remove its shingles) with section 9:
    an input text edited to strip the quoted post (so two debunks would match outside it) or
    deleted is reported by `check` (`INPUT_CHANGED`), and `verdict` refuses: the re-read never
    runs on a changed input."""
    board = Run(tmp_path, capsys)
    debunks(board)
    fetch_page(board, "repost", "https://repost-mirror.net/viral/1", REPOST)
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"
    path = board.run.path / "input" / "text.txt"
    if how == "edited":
        path.chmod(0o644)  # the board stores the input read-only (as tests/test_board_claims.py)
        path.write_text("1,200 people were evacuated from Riverton.", encoding="utf-8")
    else:
        path.unlink()
    assert verdict_code(board.run, capsys) == CHECK_FAILED
    code, out, _ = cli(["check", "--run", str(board.run.path)], capsys)
    assert code != 0
    assert "INPUT_CHANGED" in out


def test_holder_pairs_are_read_the_same_whatever_the_fetch_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Determinism of D22: the contradicting parts do not depend on the order the pages were
    fetched or given to `textmatch.py` (text ids differ, the parts' origins do not), for one
    debunk's two copies that quote the post, a repost and an independent debunk."""
    found = []
    for order in (("a", "b", "r", "i"), ("i", "r", "b", "a")):
        board = Run(tmp_path / "".join(order), capsys)
        pages = {
            "a": ("https://factdesk.net/riverton-post", LONG_DEBUNK),
            "b": ("https://checkdesk.org/riverton-post", LONG_DEBUNK),
            "r": ("https://repost-mirror.net/viral/1", REPOST),
            "i": ("https://checkdesk2.org/other", "Fact check desk. The viral text says: "
                  + POST + "\nOur reporting: " + REWRITTEN),
        }  # fmt: skip
        for name in order:
            fetch_page(board, name, *pages[name])
        board.compare(*reversed(order))
        facts = text_facts(load_board(board.run), board.run)
        found.append(([c.origins for c in facts.contradicting], facts.errors))
    assert found[0] == found[1]
    assert found[0] == ([["domain:checkdesk.org", "domain:factdesk.net"]], [])


# Audit of D23 (decided by the maintainer on 2026-12-21; 11.5 "Near-identical page text", I29):
# a page holds the input text when it pairs with it or carries at least 0.6 of the input's own
# shingles (`textshingles.holds`), whatever the input's length; a pair touching a holder counts
# for contradicting items only through `textshingles.match_outside`.

# The first 24 words of the short post: 0.62 of its shingles, so a page quoting it is a holder.
SHORT_PART = " ".join(SHORT_POST.split()[:24])
# The short post as a user pasted it from another version (three words differ): the circulating
# version holds only 0.54 of its shingles, so a page holding that version is no holder.
SHORT_VARIANT = (
    SHORT_POST.replace("overnight", "last night")
    .replace("empty houses", "empty homes")
    .replace("delete it", "remove it")
)


def run_with_span(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str, span: str, *init: str
) -> Run:
    """A `Run` whose input is `text` and whose claim C1 spans `span` of it."""
    board = Run.__new__(Run)
    board.capsys = capsys
    argv = init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path, text)))
    board.run = run_of(ok([*argv, *init], capsys))
    argv = ["claim", "add", "--run", str(board.run.path), "--kind", "number", "--text"]
    argv += ["About 1,200 people were evacuated from Riverton.", "--span", span]
    ok(argv, capsys)
    board.texts, board.fetches = {}, {}
    return board


def shingles_of(text: str) -> frozenset[int]:
    from irr_common.textshingles import text_shingles

    return text_shingles(text)


def holds_input(page: str, input_text: str) -> bool:
    from irr_common.textshingles import holds

    return holds(shingles_of(page), shingles_of(input_text))


@pytest.mark.parametrize("init", [(), ("--url", INPUT_URL)], ids=["pasted", "with-url"])
def test_copies_of_a_long_debunk_quoting_most_of_a_short_post_stay_one_origin(
    init: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 and 11.5 (D23): a long debunk that quotes 24 of the short post's 38 words is a
    holder through `holds` alone (the post is never compared); two verbatim copies of it on two
    sites still match outside the input, so they stay one origin against the claim (no
    `CONTRADICTED` from one debunk). The attack held."""
    board = run_with_input(tmp_path, capsys, SHORT_POST, *init)
    debunk = "Fact check. A viral post reads: " + SHORT_PART + " This is false. " + INDEPENDENT
    assert holds_input(debunk, SHORT_POST)
    fetch_page(board, "debunk", "https://factdesk.net/riverton-post", debunk)
    fetch_page(board, "copy", "https://checkdesk.org/riverton-post", debunk)
    read_file(board, board.texts["debunk"], QUOTES["independent"], direction="contradicts")
    read_file(board, board.texts["copy"], QUOTES["independent"], direction="contradicts")
    board.compare()
    facts = text_facts(load_board(board.run), board.run)
    assert [c.origins for c in facts.contradicting] == [
        ["domain:checkdesk.org", "domain:factdesk.net"]
    ]
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED", report.notes
    assert notes_with(report, "from two distinct canonical origins (it has 1)")


@pytest.mark.parametrize("init", [(), ("--url", INPUT_URL)], ids=["pasted", "with-url"])
def test_two_short_debunks_sharing_a_partial_quote_of_a_short_post_join_nothing(
    init: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (D23: "two debunks that share only the quoted post join nothing"): two independent
    40-word debunks that share a boilerplate opening and quote the same 24 words of a short post
    pair with each other (containment 0.72) but are holders; outside the input they keep under
    36 shingles, so they are two origins (`CONTRADICTED`), as two debunks quoting the whole
    post. The broadened holder test joins no two denials. The attack held."""
    board = run_with_input(tmp_path, capsys, SHORT_POST, *init)
    first = "Fact check. A viral post reads: " + SHORT_PART + " False: around 1,200 people had "
    first += "registered as evacuated by noon."
    second = "Fact check. A viral post reads: " + SHORT_PART + " Wrong: the bridge stands and "
    second += "engineers checked it twice."
    assert holds_input(first, SHORT_POST)
    assert holds_input(second, SHORT_POST)
    fetch_page(board, "debunk-1", "https://factdesk.net/riverton-post", first)
    fetch_page(board, "debunk-2", "https://checkdesk.org/riverton-post", second)
    read_file(board, board.texts["debunk-1"], QUOTES["independent"], direction="contradicts")
    read_file(board, board.texts["debunk-2"], "the bridge stands", direction="contradicts")
    board.compare()
    facts = text_facts(load_board(board.run), board.run)
    assert [c.origins for c in facts.clusters] == [
        ["domain:checkdesk.org", "domain:factdesk.net"]
    ]  # they pair on the full text
    assert facts.contradicting == []
    assert board.verdict().claims["C1"] == "CONTRADICTED"


@pytest.mark.xfail(
    strict=True,
    reason="stated limit (11.5 and LIMITATIONS, decided by the maintainer on 2026-12-21): a copy "
    "of the post with a few words changed is not recognised as holding it, so a repost can keep "
    "two denials from counting as two sources (the claim stays UNVERIFIED)",
)
@pytest.mark.parametrize("init", [(), ("--url", INPUT_URL)], ids=["pasted", "with-url"])
def test_a_repost_of_another_version_of_a_short_input_does_not_join_two_debunks(
    init: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (D23, which fixed hole A: "a repost, or two debunks that share only the quoted post,
    join nothing"). The user pastes a version of the short post with three words changed
    ("last night", "homes", "remove it"; an edited post, another screenshot, OCR). The repost
    and both debunks quote the circulating version, which holds 0.54 (under 0.6) of the input's
    shingles, so none is a holder; the repost pairs with both debunks on the post's words and
    joins them: one origin, `CONTRADICTED` lost, exactly hole A. Without the repost they are two
    origins. HOLE (or a rule question): the holder test is exact over shingles, so a few changed
    words of a short post defeat it (a long input needs more changed words to miss its pair with
    a repost, the same near-miss under D22); the LIMITATIONS bullet states that a reworded copy is
    not found, not that a missed copy of the input joins two denials."""
    board = run_with_input(tmp_path, capsys, SHORT_VARIANT, *init)
    first = "Fact check. A viral post reads: " + SHORT_POST + " This is false. " + INDEPENDENT
    second = "Fact check desk. The viral text says: " + SHORT_POST + " Our reporting: " + REWRITTEN
    assert not holds_input(SHORT_REPOST, SHORT_VARIANT)
    assert not holds_input(first, SHORT_VARIANT)
    assert not holds_input(second, SHORT_VARIANT)
    fetch_page(board, "debunk-1", "https://factdesk.net/riverton-post", first)
    fetch_page(board, "debunk-2", "https://checkdesk.org/riverton-post", second)
    read_file(board, board.texts["debunk-1"], QUOTES["independent"], direction="contradicts")
    read_file(board, board.texts["debunk-2"], QUOTES["rewritten"], direction="contradicts")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"  # the control: two origins
    fetch_page(board, "repost", "https://repost-mirror.net/viral/1", SHORT_REPOST)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED", report.notes


TINY_INPUT = "Riverton: 1,200 evacuated"  # 4 words: no shingles, held by no page


@pytest.mark.parametrize("init", [(), ("--url", INPUT_URL)], ids=["pasted", "with-url"])
def test_an_input_under_five_words_keeps_copies_joined_and_debunks_apart(
    init: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (D23: "an input under 5 words has no shingles"): with a 4-word input no page is a
    holder and no pair is filtered; two copies of one long debunk that quotes the input are one
    origin, and adding an independent debunk gives two origins (`CONTRADICTED`). No crash, no
    unreadable comparison. The attack held."""
    board = run_with_span(tmp_path, capsys, TINY_INPUT, "1,200 evacuated", *init)
    debunk = "Fact check. A post claims: " + TINY_INPUT + ". This is false. " + INDEPENDENT
    assert not holds_input(debunk, TINY_INPUT)
    fetch_page(board, "debunk", "https://factdesk.net/riverton-post", debunk)
    fetch_page(board, "copy", "https://checkdesk.org/riverton-post", debunk)
    read_file(board, board.texts["debunk"], QUOTES["independent"], direction="contradicts")
    read_file(board, board.texts["copy"], QUOTES["independent"], direction="contradicts")
    board.compare()
    facts = text_facts(load_board(board.run), board.run)
    assert facts.errors == []
    assert [c.origins for c in facts.contradicting] == [
        ["domain:checkdesk.org", "domain:factdesk.net"]
    ]
    assert board.verdict().claims["C1"] == "UNVERIFIED"
    other = "Fact check desk. The text says: " + TINY_INPUT + ". Our reporting: " + REWRITTEN
    fetch_page(board, "other", "https://otherdesk.org/riverton", other)
    read_file(board, board.texts["other"], QUOTES["rewritten"], direction="contradicts")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"


FIVE_WORD_INPUT = "1,200 people were evacuated"  # 5 words: one shingle
# A 40-word denial (invented) that contains the input's five words, not as a quote of the post.
FORTY_WORD_DENIAL = (
    "Council update, Monday. Contrary to rumours online, about 1,200 people were evacuated "
    "only as a precaution and every resident has since returned home. The Mill Lane bridge is "
    "open, engineers inspected it twice, and no soldiers guard any houses."
)


@pytest.mark.xfail(
    strict=True,
    reason="stated floor (11.5, D22/D23): a pair touching a holder joins only when each text "
    "keeps at least 36 shingles outside the input, so two copies of a 40-word denial that "
    "contains a 5-word input count separately",
)
def test_two_copies_of_a_forty_word_denial_holding_a_five_word_input_are_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I29 against D23's holder test: with a 5-word input (one shingle) every page that uses
    those five words anywhere is a holder. A 40-word council denial (36 shingles) republished
    verbatim on a second site loses that one shingle and keeps 35, under the floor, so its two
    copies count as two origins: `CONTRADICTED` from one statement. Before D23 they were one.
    The text is not "mostly the post itself" (the wording of the LIMITATIONS bullet): it shares
    five words with it. Stated by the 36-shingle floor of 11.5, not by the limit's examples."""
    board = run_with_span(tmp_path, capsys, FIVE_WORD_INPUT, FIVE_WORD_INPUT)
    assert len(shingles_of(FIVE_WORD_INPUT)) == 1
    assert len(shingles_of(FORTY_WORD_DENIAL)) == 36
    assert holds_input(FORTY_WORD_DENIAL, FIVE_WORD_INPUT)
    fetch_page(board, "denial", "https://riverton-council.org/update", FORTY_WORD_DENIAL)
    fetch_page(board, "copy", "https://valleyherald.org/news/council-update", FORTY_WORD_DENIAL)
    quote = "every resident has since returned home"
    read_file(board, board.texts["denial"], quote, direction="contradicts")
    read_file(board, board.texts["copy"], quote, direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED", report.notes


@pytest.mark.parametrize("init", [(), ("--url", INPUT_URL)], ids=["pasted", "with-url"])
def test_holders_of_a_short_input_leave_supporting_clusters_whole(
    init: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 ("a text merge never raises a count of supporting origins"; supporting items keep
    the full clusters): D23's holders change contradicting parts only. Two copies of the wire
    story that each also quote the short post (holders) are one cluster and one origin for
    supporting items, so they give no `SUPPORTED`; the comparison is readable. The attack
    held."""
    board = run_with_input(tmp_path, capsys, SHORT_POST, *init)
    for name in ("daily", "herald"):
        url, text = PAGES[name]
        page = "Readers shared this post: " + SHORT_POST + " " + text
        assert holds_input(page, SHORT_POST)
        fetch_page(board, name, url, page)
        read_file(board, board.texts[name], WIRE_QUOTE)
    board.compare()
    facts = text_facts(load_board(board.run), board.run)
    assert facts.errors == []
    assert [c.origins for c in facts.clusters] == [
        ["domain:dailycourier-news.com", "domain:valleyherald.org"]
    ]
    report = board.verdict()
    assert report.claims["C1"] != "SUPPORTED", report.notes
    assert notes_with(report, "from two distinct canonical origins (it has 1)")
