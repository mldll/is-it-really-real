"""Adversarial tests for task M10-01 (claims mode: one fact-checker entry is one origin; ADR-0038
section 1, EVIDENCE-RULES 11.5 "One publisher's domains", invariants I28, I29 and I31).

The evidence-auditor's attacks: count two domains of one publisher as two origins in either
direction, support a text from its publisher's other domain, use the publisher merge to reach a
status another rule of 11.5 withholds, make `verdict`, `rank` and the report disagree, or get an
untrue note. A passing test is an attack that held; a failing test is an attack that reaches what
the rules forbid (a hole). Each docstring names the rule it attacks. No test opens a connection.
"""

import json
import math
import random
from pathlib import Path

import pytest
from irr_common.board_model import Board, GateTag
from irr_common.board_rules import RunFacts, VerdictReport, derive_verdict
from irr_common.board_rules_claims import claims_counts
from irr_common.board_store import load_board
from irr_common.factcheck_rules import publisher_domains
from irr_common.rundir import RunDir
from irr_common.textmatch_model import TextCluster, TextFacts

from tests.adversarial.test_board_m9_06_attacks import (
    BOTH_STORIES,
    REPOST,
    fetch_page,
    network_notes,
    read_file,
    redirect_merge,
)
from tests.conftest import record_fetch
from tests.test_board_claims import (
    PAGE_TEXT,
    claim,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    gate_item,
    init_argv,
    input_set,
    ok,
    run_of,
    verdict,
)
from tests.test_board_claims_networks import read_page
from tests.test_board_claims_publishers import (
    AGENCY,
    AP,
    AP_NOTE,
    APNEWS,
    POOL,
    REUTERS,
    board_with,
    declare,
    random_board,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    starting,
)
from tests.test_board_claims_textmatch import QUOTES, Run
from tests.textmatch_fixtures import CHROME, PAGES, WIRE

Capsys = pytest.CaptureFixture[str]
PRAVDA = "domain:pravda-fr.com"  # a listed site (bundled list)
LISTED_STORY = "https://pravda-fr.com/story"
WIRE_COPY = CHROME["post"][0] + WIRE + CHROME["post"][1]


def merge_apnews_with_a_listed_site(board: Run) -> None:
    """The declared merge of a listed site with apnews.com: its address redirected there."""
    redirect_merge(board, requested=LISTED_STORY, final="https://apnews.com/story", into=APNEWS,
                   from_=PRAVDA)  # fmt: skip


def two_denials(board: Run) -> None:
    """Two independent denials on unlisted sites: E1 (the wire story) and E2, both read."""
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")


def target_scores(run: RunDir, capsys: Capsys) -> dict[str, float]:
    ranked = json.loads(ok(["rank", "--run", str(run.path), "--json"], capsys))["result"]
    return {t["target"]: t["score"] for t in ranked["targets"]}


# I28, I29: the publisher merge beside the parts for contradicting items


@pytest.mark.parametrize("site", ["apnews.com", "ap.org"])
def test_a_publishers_copy_does_not_make_an_unlisted_denial_a_network_item(
    site: str, tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 ("for a contradicting item only a redirect or a declared merge does this, since no
    text cluster joins a contradicting item through a listed site's page"; left out are the pages
    "of a site a recorded redirect or declared merge joins to a listed site") and I28 ("listed
    sites never ... lower CONTRADICTED"). A listed site's address redirects to apnews.com (a
    declared merge) and AP carries the story one outlet's denial repeats. An AP page on apnews.com
    is left out of the contradicting parts; the same page on ap.org is not, because `text_facts`
    reads the stored merges only, without the publisher's. The text pair then joins the outlet to
    ap.org, the publisher rule to apnews.com and the declared merge to the listed site: an outlet
    that is on no list and in no merge becomes a network item, and `CONTRADICTED` is lost."""
    board = Run(tmp_path, capsys)
    two_denials(board)
    merge_apnews_with_a_listed_site(board)
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"  # the control: AP's page is not there
    fetch_page(board, "ap", f"https://{site}/riverton", WIRE_COPY)
    board.compare()
    report = board.verdict()
    assert not network_notes(report), report.notes
    assert report.claims["C1"] == "CONTRADICTED"


@pytest.mark.parametrize("site", ["apnews.com", "ap.org"])
def test_a_publishers_copy_does_not_silence_a_denial_for_supported(
    site: str, tmp_path: Path, capsys: Capsys
) -> None:
    """The same hole in the direction that decides (I28 "listed sites never give, lift ...
    SUPPORTED"): two origins support the claim and one unlisted outlet's denial holds its score
    under T. Once a page of ap.org with the outlet's words is compared, no item citing it, the
    denial adds no weight and the claim is `SUPPORTED`."""
    board = Run(tmp_path, capsys)
    board.fetch("daily")
    board.read("daily", direction="contradicts")
    for origin in ("domain:a.org", "domain:b.org"):
        gate_item(board.run, capsys, ["SOURCE_QUOTED"], origin=origin, strength=9)
    merge_apnews_with_a_listed_site(board)
    board.compare()
    before = board.verdict()
    assert before.claims["C1"] == "UNVERIFIED"  # 9 * 9 / 10
    fetch_page(board, "ap", f"https://{site}/riverton", WIRE_COPY)
    board.compare()
    after = board.verdict()
    assert after.claims["C1"] == "UNVERIFIED", after.notes
    assert after.scores == before.scores


@pytest.mark.parametrize("site", ["apnews.com", "ap.org"])
def test_an_uncompared_page_of_the_publisher_hides_nothing_from_contradicted(
    site: str, tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 Withholding: a network item's page needs no comparison because "their pages join no
    contradicting part", so comparing it can change nothing. An item on ap.org is a network item
    through the publisher and the declared merge, yet its page does join the parts: `CONTRADICTED`
    is given while the page is uncompared, and lost when `textmatch.py` compares it."""
    board = Run(tmp_path, capsys)
    two_denials(board)
    merge_apnews_with_a_listed_site(board)
    board.compare()
    fetch_page(board, "ap", f"https://{site}/riverton", BOTH_STORIES)
    read_file(board, board.texts["ap"], QUOTES["independent"], direction="contradicts")
    uncompared = board.verdict()
    assert network_notes(uncompared)  # E3
    board.compare()
    compared = board.verdict()
    assert uncompared.claims == compared.claims, compared.notes
    assert uncompared.scores == compared.scores


def test_the_publishers_other_domain_follows_a_merge_with_a_listed_site(
    tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 ("every rule for merged origins applies: ... a listed network joined to one of them"):
    with a listed site merged into apnews.com, an item of ap.org is a network item in both
    directions, with one note: a denial of ap.org adds no weight then either."""
    run = board_with(tmp_path, capsys, AP, "domain:other.org")
    gate_item(run, capsys, ["FACTCHECK_RATED"], origin=AP, direction="contradicts")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"  # 20 * 20 / 20
    declare(run, capsys, "pravda-fr.com", "apnews.com")
    found = verdict(run, capsys)
    assert found.claims["C1"] == "UNVERIFIED"
    assert found.scores["C1"] == pytest.approx(math.log(20))  # other.org alone
    [note] = starting(found, "not counted:")
    assert "lists pravda-fr.com as part of" in note
    assert "E1, E3 add no weight" in note


# I31: "present", whatever way a domain reaches the board


@pytest.mark.parametrize(
    ("direction", "decided"), [("supports", "SUPPORTED"), ("contradicts", "CONTRADICTED")]
)
@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("https://www.ap.org/a", "https://APNEWS.com:443/b"),
        ("https://web.archive.org/web/20260503000000/https://ap.org/a", "https://apnews.com/b"),
        ("https://blog.ap.org/a", "https://apnews-com.translate.goog/b"),
        ("https://archive.ph/2026.05.03-000000/https://www.ap.org/a", "https://hosted.apnews.com"),
    ],
)
def test_fetched_pages_and_copies_of_both_domains_are_one_origin(
    first: str, second: str, direction: str, decided: str, tmp_path: Path, capsys: Capsys
) -> None:
    """I31 over origins the board derives itself: subdomains, case, a port, archive and proxy
    copies of the two domains, each with a text of its own and compared."""
    board = Run(tmp_path, capsys)
    fetch_page(board, "first", first, PAGES["daily"][1])
    fetch_page(board, "second", second, PAGES["independent"][1])
    read_file(board, board.texts["first"], QUOTES["daily"], direction=direction)
    read_file(board, board.texts["second"], QUOTES["independent"], direction=direction)
    board.compare()
    assert {e.origin for e in load_board(board.run).evidence} == {AP, APNEWS}
    assert board.verdict().claims["C1"] == "UNVERIFIED"
    fetch_page(board, "third", PAGES["rewritten"][0], PAGES["rewritten"][1])
    read_file(board, board.texts["third"], QUOTES["rewritten"], direction=direction)
    board.compare()
    assert board.verdict().claims["C1"] == decided  # the control


@pytest.mark.parametrize("typed", ["domain:WWW.AP.org", "domain:https://user@ap.org:8443/x?y=1"])
def test_a_typed_origin_in_another_spelling_is_the_publishers(
    typed: str, tmp_path: Path, capsys: Capsys
) -> None:
    """I31: an origin the agent types is normalised before the publisher's domains are looked up."""
    found = verdict(board_with(tmp_path, capsys, typed, APNEWS), capsys)
    assert found.claims["C1"] == "UNVERIFIED"
    assert starting(found, AP_NOTE)


@pytest.mark.parametrize(
    "url",
    [
        "https://REUTERS.com:443/world/flood",
        "http://mobile.reuters.com./world/flood",
        "https://web.archive.org/web/20260503000000id_/https://www.reuters.com/world/flood",
        "https://www-reuters-com.translate.goog/world/flood",
        "https://www-reuters-com.cdn.ampproject.org/c/s/www.reuters.com/world/flood",
    ],
)
def test_a_text_of_the_publisher_under_any_address_is_not_supported_by_it(
    url: str, tmp_path: Path, capsys: Capsys
) -> None:
    """I31 ("an item from one of them never supports a text that comes from another") for each
    form of the input's URL section 5 reads as the site."""
    found = verdict(
        board_with(tmp_path, capsys, AGENCY, "domain:other.org", init=("--url", url)), capsys
    )
    assert found.claims["C1"] == "UNVERIFIED"
    assert found.scores["C1"] == pytest.approx(math.log(20))


@pytest.mark.parametrize(
    ("asked", "final"),
    [
        ("https://www.reuters.com/a", "https://partner-site.net/a"),
        ("https://partner-site.net/a", "https://www.reuters.com/a"),
    ],
    ids=["left-the-publisher", "ended-at-the-publisher"],
)
def test_a_redirected_input_keeps_the_publisher_at_either_end(
    asked: str, final: str, tmp_path: Path, capsys: Capsys
) -> None:
    """11.5: the input's own origin is the final URL's domain and the domain of the URL as given;
    the publisher's other domain supports the text through neither."""
    run = run_of(ok(init_argv(tmp_path, "--mode", "claims", "--url", asked), capsys))
    _, fetched = record_fetch(run, final, PAGE_TEXT, requested_url=asked)
    ok(input_set(run, fetched), capsys)
    claim(run, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin=AGENCY)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:other.org")
    found = verdict(run, capsys)
    assert found.claims["C1"] == "UNVERIFIED"
    assert found.scores["C1"] == pytest.approx(math.log(20))


def test_a_repost_on_one_domain_makes_the_other_the_inputs_own(
    tmp_path: Path, capsys: Capsys
) -> None:
    """I31 and 11.5 ("an origin in a merge or in a text cluster"): a pasted text without a URL; the
    only page that holds it is on apnews.com, a cluster of one origin that is in no merge and that
    no item cites. Items of ap.org do not support the text."""
    board = Run(tmp_path, capsys)
    fetch_page(board, "repost", "https://apnews.com/post", REPOST)
    board.compare()
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], origin=AP)
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], origin="domain:other.org")
    found = board.verdict()
    assert found.claims["C1"] == "UNVERIFIED"
    assert found.scores["C1"] == pytest.approx(math.log(20))
    assert target_scores(board.run, capsys) == found.scores


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_withdrawn_item_neither_joins_nor_separates(
    direction: str, tmp_path: Path, capsys: Capsys
) -> None:
    """ADR-0030 section 8 with I31: withdrawing the item of one domain leaves one origin and no
    note about two sites, and the count never goes above what the active items give."""
    run = board_with(tmp_path, capsys, AP, APNEWS, direction=direction)
    ok(["evidence", "withdraw", "--run", str(run.path), "--id", "E1", "--why", "Wrong."], capsys)
    found = verdict(run, capsys)
    assert found.claims["C1"] == "UNVERIFIED"
    assert abs(found.scores["C1"]) == pytest.approx(math.log(20))
    assert starting(found, "one source:") == []


def test_a_rating_and_a_quote_of_one_publisher_are_not_high_confidence(
    tmp_path: Path, capsys: Capsys
) -> None:
    """8.4 and 11.6: `high` needs gate items of two canonical origins. A false rating on one
    domain decides alone; a quote from the other, under another method label, lifts the score over
    2T but not the confidence."""
    run = board_with(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], origin=AP, direction="contradicts")
    read_page(run, capsys, "https://apnews.com/a", direction="contradicts")
    found = verdict(run, capsys)
    assert found.scores["C1"] == pytest.approx(-math.log(100))  # one origin, two methods
    assert found.confidence != "high"


# I31, over random boards with merges, text clusters and withdrawn items


def random_case(
    rng: random.Random,
) -> tuple[Board, dict[str, frozenset[GateTag]], RunFacts]:
    """A random board of the publisher tests with some items withdrawn and random text clusters,
    their contradicting parts being subsets of them, as `text_facts` gives them."""
    board, tags = random_board(rng)
    doc = board.model_dump(mode="json", by_alias=True)
    for item in doc["evidence"]:
        if rng.random() < 0.2:
            item["withdrawn"] = {"why": "Wrong.", "at": "2026-05-03T00:00:00Z"}
    board = Board.model_validate(doc)
    clusters, parts = [], []
    for number in range(rng.randint(0, 2)):
        origins = sorted(rng.sample(POOL, rng.randint(1, 3)))
        made = {"file": "textmatch/t.json", "sha256": "a" * 64,
                "pointer": f"/result/clusters/{number}"}  # fmt: skip
        clusters.append(TextCluster(**made, origins=origins, input=rng.random() < 0.3))
        kept = [o for o in origins if o != PRAVDA and rng.random() < 0.8]
        if kept:
            parts.append(TextCluster(**made, origins=kept, input=False))
    return board, tags, RunFacts(texts=TextFacts(clusters=clusters, contradicting=parts))


def shuffled(board: Board, rng: random.Random) -> Board:
    return board.model_copy(
        update={
            "evidence": rng.sample(board.evidence, len(board.evidence)),
            "merges": rng.sample(board.merges, len(board.merges)),
        }
    )


@pytest.mark.parametrize("seed", range(4))
def test_random_boards_hold_the_invariant(seed: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """I31, I4 and I5: no claim's gate origins hold two domains of one entry, the rule never adds
    one, the order of items and merges changes nothing, `rank` and the verdict score alike, and an
    item has at most one origin note."""
    rng = random.Random(seed)
    cases = [random_case(rng) for _ in range(150)]
    entries = [{f"domain:{d}" for d in domains} for _, domains in publisher_domains()]
    counted = []
    for board, tags, facts in cases:
        counts = claims_counts(board, tags, facts)
        report: VerdictReport = derive_verdict(board, tags, frozenset(), facts)
        assert report.scores == {k: s.score for k, s in counts.scores.items()}
        assert derive_verdict(shuffled(board, rng), tags, frozenset(), facts) == report
        for origins in counts.origins.values():
            assert all(len(entry & set(origins)) <= 1 for entry in entries)
        noted = [u.item.id for u in counts.uncounted if u.reason in ("network", "input_origin")]
        assert len(noted) == len(set(noted))
        counted.append(counts.origins)
    monkeypatch.setattr("irr_common.board_rules_claims.publisher_domains", lambda: ())
    fewer = 0
    for (board, tags, facts), with_rule in zip(cases, counted, strict=True):
        for key, origins in claims_counts(board, tags, facts).origins.items():
            assert len(with_rule[key]) <= len(origins)
            fewer += len(with_rule[key]) < len(origins)
    assert fewer > 10  # the boards do meet the rule


def test_a_chain_through_two_publishers_is_one_origin(tmp_path: Path, capsys: Capsys) -> None:
    """Section 5 (merges are transitive): with apnews.com merged into reuters.com, the four domains
    of the two entries are one origin, and each publisher's note names its own domains only."""
    run = board_with(tmp_path, capsys, AP, AGENCY)
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"
    declare(run, capsys, "apnews.com", "reuters.com")
    found = verdict(run, capsys)
    assert found.claims["C1"] == "UNVERIFIED"
    assert found.scores["C1"] == pytest.approx(math.log(20))
    assert [n.split(", so")[0] for n in starting(found, "one source:")] == [
        AP_NOTE,
        "one source: Reuters publishes both reuters.com and reutersagency.com",
    ]
    assert REUTERS in {m.into for m in load_board(run).merges}
