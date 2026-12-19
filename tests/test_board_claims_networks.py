"""Tests for the claims-mode origin rules of task M9-05 (ADR-0036 section 4 rules 1-2,
EVIDENCE-RULES 11.5), by acceptance criterion (3 to 6; 1 and 2 are in `test_networks.py`).
Invariant I28 of EVIDENCE-RULES section 10 is held by these tests and the evidence-auditor's
attacks in `tests/adversarial/test_board_m9_05_attacks.py`.

Boards are built through the CLI, as in `test_board_claims.py`. Items citing fetched pages are
`read` items, whose origin the board derives from the page's final URL. Gate tags come from
test-only predicates: `irr.test/1` gives the tags listed in the cited object (origins typed by
the agent), and `irr.test/7` does the same with an origin resolver that derives `domain:` of
the object's `url` (a recorded source, as `irr.fetch/1` items are), so `SOURCE_QUOTED` and
`FACTCHECK_RATED`, which no production predicate gives before M9-07, can sit on items whose
origin the board derives.
"""

import json
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    register_gate,
    register_origin_resolver,
)
from irr_common.board_rules import VerdictReport
from irr_common.board_store import load_board
from irr_common.origin import domain_origin
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, write_test_output
from tests.test_board_claims import (
    SPAN_NUMBER,
    claim,
    claims_run,
    cli,
    edit_board,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    gate_item,
    issue_codes,
    media_run,
    ok,
    refused,
    verdict,
)

SOURCE_SCHEMA = "irr.test/7"
NETWORK = "network:portal-kombat"
VIGINUM = "VIGINUM (SGDSN)"
PK = "Portal Kombat (the Pravda network)"
PAGE = f"News.\nOfficials said {SPAN_NUMBER} on 3 May 2026.\n"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


def source_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    return domain_origin(target.get("url")) if isinstance(target, Mapping) else None


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate("irr.test/1", tags_from_file)
    register_gate(SOURCE_SCHEMA, tags_from_file)
    register_origin_resolver(SOURCE_SCHEMA, source_origin)
    yield
    clear_gates_for_tests()


def read_page(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    url: str,
    *,
    origin: str | None = None,
    direction: str = "supports",
) -> str:
    """A `read` item for C1 quoting a page fetched from `url`; returns its stored origin."""
    rel, _ = record_fetch(run, url, PAGE)
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", direction]
    argv += ["--kind", "read", "--strength", "5", "--file", rel, "--quote", SPAN_NUMBER]
    argv += ["--why", "The page states it."]
    if origin is not None:
        argv += ["--origin", origin]
    ok(argv, capsys)
    return load_board(run).evidence[-1].origin


def sourced_item(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    url: str,
    tags: list[str],
    *,
    direction: str = "supports",
    strength: float = 20,
) -> None:
    """A `computed` item for C1 citing a recorded source object on `url` that carries `tags`;
    the board derives its origin from the URL."""
    rel = f"test/source-{len(load_board(run).evidence) + 1}.json"
    write_test_output(run, rel, {"items": [{"url": url, "tags": tags}]}, schema=SOURCE_SCHEMA)
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", direction]
    argv += ["--kind", "computed", "--strength", f"{strength:g}", "--file", rel]
    argv += ["--pointer", "/result/items/0", "--family", "test", "--why", "Test evidence."]
    ok(argv, capsys)


def claims_run_with_claim(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], *extra: str
) -> RunDir:
    run = claims_run(tmp_path, capsys, *extra)
    claim(run, capsys)
    return run


# AC3: a page of a listed domain gets network:portal-kombat; a typed domain: is refused


@pytest.mark.parametrize(
    "url",
    [
        "https://pravda-fr.com/a",
        "https://www.pravda-fr.com/a",  # a subdomain of a VIGINUM domain
        "https://france.news-pravda.com/x",  # a subdomain of the project-written domain
        "https://news-pravda.com/x",
        "https://web.archive.org/web/20240301000000/https://pravda-fr.com/a",  # a Wayback copy
        "https://web.archive.org/web/20250101000000/https://france.news-pravda.com/x",
    ],
)
def test_a_page_of_a_listed_domain_has_the_network_origin(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    assert read_page(run, capsys, url) == NETWORK
    assert issue_codes(run, capsys) == {}


def test_two_listed_domains_are_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    assert read_page(run, capsys, "https://pravda-fr.com/a") == NETWORK
    assert read_page(run, capsys, "https://france.news-pravda.com/b") == NETWORK
    assert read_page(run, capsys, "https://example.org/c") == "domain:example.org"


def test_a_typed_domain_origin_for_a_listed_page_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    rel, _ = record_fetch(run, "https://pravda-fr.com/a", PAGE)
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction"]
    argv += ["supports", "--kind", "read", "--strength", "5", "--file", rel, "--quote"]
    argv += [SPAN_NUMBER, "--origin", "domain:pravda-fr.com", "--why", "The page states it."]
    err = refused(argv, capsys)
    assert f"must carry origin {NETWORK}, not domain:pravda-fr.com" in err
    assert read_page(run, capsys, "https://pravda-fr.com/a", origin=NETWORK) == NETWORK


def test_check_reports_a_hand_edited_domain_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    read_page(run, capsys, "https://pravda-fr.com/a")

    def as_domain(board: dict[str, Any]) -> None:
        board["evidence"][0]["origin"] = "domain:pravda-fr.com"

    edit_board(run, as_domain)
    assert "ORIGIN_MISMATCH" in issue_codes(run, capsys)


def test_a_source_object_of_a_listed_domain_has_the_network_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Step 2 of section 5 (an origin resolver) is mapped too, not only fetched files."""
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys, "https://pravda-de.com/a", ["SOURCE_QUOTED"])
    assert load_board(run).evidence[0].origin == NETWORK


# AC4: listed-domain pages never decide a claim, and the verdict says who listed them


def two_listed(direction: str, strength: float, tag: str) -> Any:
    def build(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
        sourced_item(run, capsys, "https://pravda-fr.com/a", [tag], direction=direction,
                      strength=strength)  # fmt: skip
        sourced_item(run, capsys, "https://france.news-pravda.com/b", [tag],
                     direction=direction, strength=strength)  # fmt: skip

    return build


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
@pytest.mark.parametrize("tag", ["SOURCE_QUOTED", "FACTCHECK_RATED"])
@pytest.mark.parametrize("strength", [1.5, 20, 100])
def test_two_listed_pages_never_decide_a_claim(
    direction: str,
    tag: str,
    strength: float,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    two_listed(direction, strength, tag)(run, capsys)
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.verdict == "UNVERIFIED"
    assert report.deciding_gates == []


def test_the_verdict_attributes_listed_pages_to_their_lists(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    two_listed("supports", 20, "SOURCE_QUOTED")(run, capsys)
    sourced_item(run, capsys, "https://pravda-en.com/c", ["SOURCE_QUOTED"])
    report = verdict(run, capsys)
    assert (
        f"not counted: {VIGINUM} lists pravda-fr.com as part of {PK}: E1 adds no weight and "
        "counts for no gate"
    ) in report.notes
    assert (
        f"not counted: is-it-really-real, from public reports lists news-pravda.com as part of "
        f'{PK} (from DFRLab, "Pravda in the pipeline", 2026-04-08): E2 adds no weight and '
        "counts for no gate"
    ) in report.notes
    sources = [s.model_dump() for s in report.network_sources]
    assert [(s["evidence"], s["domain"], s["lists"]) for s in sources] == [
        ("E1", "pravda-fr.com", [VIGINUM]),
        ("E2", "news-pravda.com", ["is-it-really-real, from public reports"]),
        ("E3", "pravda-en.com", [VIGINUM]),
    ]
    assert {s["network"] for s in sources} == {"portal-kombat"}
    assert sources[1]["cited"][0]["publisher"] == "DFRLab"
    out = ok(["verdict", "--run", str(run.path), "--json"], capsys)
    assert json.loads(out)["result"]["network_sources"] == sources


def test_listed_pages_do_not_make_a_second_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One independent site and any number of listed ones: one origin, no SUPPORTED."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    two_listed("supports", 20, "SOURCE_QUOTED")(run, capsys)
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert any("from two distinct canonical origins (it has 1)" in n for n in report.notes)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"


def test_a_listed_rating_does_not_contradict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["FACTCHECK_RATED"],
                 direction="contradicts")  # fmt: skip
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "CONTRADICTED"


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_typed_listed_domain_counts_as_the_network(
    direction: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Where the board derives no origin and the agent types a listed site's domain, the item
    is the network's all the same: it cannot pose as an independent gate."""
    run = claims_run_with_claim(tmp_path, capsys)
    tag = "SOURCE_QUOTED" if direction == "supports" else "FACTCHECK_RATED"
    gate_item(run, capsys, [tag], direction=direction, origin="domain:pravda-fr.com")
    gate_item(run, capsys, [tag], direction=direction, origin="domain:pravda-en.com")
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert (
        f"not counted: {VIGINUM} lists pravda-fr.com as part of {PK}: E1 adds no weight and "
        "counts for no gate"
    ) in report.notes
    assert [s.evidence for s in report.network_sources] == ["E1", "E2"]


def test_a_merge_with_a_listed_domain_makes_the_copy_a_network_item(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A supporting item whose canonical origin is a listed site's is the network's too."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b-copy.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:c.org")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"
    _, merge_file = record_fetch(
        run, "https://pravda-fr.com/story", "A copy.\n", requested_url="https://b-copy.org/story"
    )
    merge = ["origins", "merge", "--run", str(run.path), "--into", "domain:pravda-fr.com"]
    merge += ["--from", "domain:b-copy.org", "--file", merge_file, "--pointer", "/result/items/0"]
    ok([*merge, "--why", "b-copy.org redirects to pravda-fr.com."], capsys)
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert [s.evidence for s in report.network_sources] == ["E1"]


def test_a_network_origin_without_a_traced_domain_is_still_no_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An item the agent typed as `network:<id>` (where the board derives no origin) counts for
    no gate, and the note names the network's origin."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin=NETWORK)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="network:another-net")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert (
        f"not counted: E1 carries origin {NETWORK}, a listed influence network, and adds no "
        "weight and counts for no gate"
    ) in report.notes
    assert report.network_sources == []


# AC5: the input's own origin does not support its claims; it still counts against them


URL_INPUT = "https://www.riverton-news.org/flood"


def test_the_inputs_own_origin_does_not_support(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys, "--url", URL_INPUT)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:riverton-news.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert (
        "not counted: E1 comes from the input's own origin domain:riverton-news.org, which does "
        "not support its own claims: it adds no weight and counts for no gate (an item of it that "
        "contradicts a claim still counts)"
    ) in report.notes
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"


def test_a_fetched_page_of_the_input_site_does_not_support(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys, "--url", URL_INPUT)
    assert read_page(run, capsys, "https://riverton-news.org/other") == "domain:riverton-news.org"
    notes = verdict(run, capsys).notes
    assert any("E1 comes from the input's own origin domain:riverton-news.org" in n for n in notes)


def test_the_inputs_own_origin_still_contradicts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys, "--url", URL_INPUT)
    gate_item(
        run, capsys, ["SOURCE_QUOTED"], direction="contradicts", origin="domain:riverton-news.org"
    )
    gate_item(run, capsys, ["SOURCE_QUOTED"], direction="contradicts", origin="domain:a.org")
    report = verdict(run, capsys)
    assert report.claims["C1"] == "CONTRADICTED"
    assert not any("input's own origin" in n for n in report.notes)


def test_a_rating_from_the_inputs_site_still_contradicts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys, "--url", URL_INPUT)
    gate_item(
        run, capsys, ["FACTCHECK_RATED"], direction="contradicts", origin="domain:riverton-news.org"
    )
    assert verdict(run, capsys).claims["C1"] == "CONTRADICTED"


def test_an_origin_merged_with_the_inputs_is_the_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys, "--url", URL_INPUT)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"
    _, merge_file = record_fetch(
        run, "https://riverton-news.org/story", "A copy.\n", requested_url="https://b.org/story"
    )
    merge = ["origins", "merge", "--run", str(run.path), "--into", "domain:riverton-news.org"]
    merge += ["--from", "domain:b.org", "--file", merge_file, "--pointer", "/result/items/0"]
    ok([*merge, "--why", "b.org redirects to the input's site."], capsys)
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert any("E2 comes from the input's own origin domain:b.org" in n for n in report.notes)


def test_with_a_listed_input_domain_the_whole_network_is_the_inputs_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys, "--url", "https://pravda-fr.com/post")
    sourced_item(run, capsys, "https://pravda-en.com/a", ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    report = verdict(run, capsys)
    assert report.claims["C1"] == "SUPPORTED"  # a.org and b.org; E1 counts for nothing
    assert any(
        f"E1 comes from the input's own origin {NETWORK}, which does not support" in n
        for n in report.notes
    )
    assert any(n.startswith(f"not counted: {VIGINUM} lists pravda-en.com") for n in report.notes)


def test_a_pasted_text_has_no_origin_of_its_own(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    report = verdict(run, capsys)
    assert report.claims["C1"] == "SUPPORTED"
    assert not any("input's own origin" in n for n in report.notes)


# AC6: media mode is unchanged


def test_media_mode_keeps_the_domain_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    assert read_page(run, capsys, "https://pravda-fr.com/a") == "domain:pravda-fr.com"
    sourced_item(run, capsys, "https://pravda-en.com/b", ["SOURCE_QUOTED"])
    assert load_board(run).evidence[-1].origin == "domain:pravda-en.com"
    _, out, _ = cli(["verdict", "--run", str(run.path), "--json"], capsys)
    report = VerdictReport.model_validate(json.loads(out)["result"])
    assert report.network_sources == []
    assert not any("as part of" in n for n in report.notes)
    # A typed network origin is still checked against the derived domain origin.
    rel, _ = record_fetch(run, "https://pravda-de.com/c", PAGE)
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction"]
    argv += ["supports", "--kind", "read", "--strength", "5", "--file", rel, "--quote"]
    argv += [SPAN_NUMBER, "--origin", NETWORK, "--why", "The page states it."]
    assert "must carry origin domain:pravda-de.com" in refused(argv, capsys)
