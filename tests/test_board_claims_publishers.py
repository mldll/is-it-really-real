"""One entry of `data/factcheckers.json` is one origin in claims mode (task M10-01, ADR-0038
section 1, EVIDENCE-RULES 11.5), by acceptance criterion. Invariant I31 is held by these tests
and the evidence-auditor's attacks in `tests/adversarial/test_board_m10_01_attacks.py`.
"""

import json
import math
import random
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
import report
from irr_common import factcheck_rules
from irr_common.board_gates import clear_gates_for_tests, register_gate, register_origin_resolver
from irr_common.board_model import Board, GateTag
from irr_common.board_rules import RunFacts, VerdictReport, derive_verdict
from irr_common.board_rules_claims import claims_counts
from irr_common.board_store import load_board
from irr_common.factcheck_rules import publisher_domains
from irr_common.origin import domain_origin
from irr_common.rundir import RunDir

from tests.conftest import record_fetch
from tests.test_board_claims import (
    SPAN_NUMBER,
    TEST_SCHEMA,
    claim,
    claims_run,
    cli,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    gate_item,
    media_run,
    ok,
    verdict,
)
from tests.test_board_claims_networks import SOURCE_SCHEMA, source_origin, tags_from_file
from tests.test_board_claims_textmatch import Run
from tests.test_report_claims import undecided
from tests.textmatch_fixtures import PAGES

Capsys = pytest.CaptureFixture[str]
AP, APNEWS = "domain:ap.org", "domain:apnews.com"
REUTERS, AGENCY = "domain:reuters.com", "domain:reutersagency.com"
AP_NOTE = "one source: AP Fact Check publishes both ap.org and apnews.com"
REUTERS_NOTE = "one source: Reuters publishes both reuters.com and reutersagency.com"


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(SOURCE_SCHEMA, tags_from_file)
    register_origin_resolver(SOURCE_SCHEMA, source_origin)
    yield
    clear_gates_for_tests()


def board_with(
    tmp_path: Path,
    capsys: Capsys,
    *origins: str,
    direction: str = "supports",
    strength: float = 20,
    init: tuple[str, ...] = (),
) -> RunDir:
    """A claims run with one claim and one `SOURCE_QUOTED` item per origin."""
    run = claims_run(tmp_path, capsys, *init)
    claim(run, capsys)
    for origin in origins:
        gate_item(run, capsys, ["SOURCE_QUOTED"], origin=origin, direction=direction,
                  strength=strength)  # fmt: skip
    return run


def starting(report: VerdictReport, prefix: str) -> list[str]:
    return [n for n in report.notes if n.startswith(prefix)]


# --- the accessor --------------------------------------------------------------------------------


def test_the_publishers_with_several_domains() -> None:
    assert publisher_domains() == (
        ("AP Fact Check", ("ap.org", "apnews.com")),
        ("Reuters", ("reuters.com", "reutersagency.com")),
    )


def test_a_host_on_a_shared_domain_is_no_domain_of_a_publisher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC7: `poligrafo.sapo.pt` is the publisher's host, `sapo.pt` is not its domain, so nothing
    is joined through it, also when the entry lists a second domain."""
    entry = {"name": "Poligrafo", "status": "Verified Signatory"}
    table = {"publishers": [{**entry, "domains": ["poligrafo.sapo.pt", "poligrafo.pt"]}]}
    path = tmp_path / "factcheckers.json"
    path.write_text(json.dumps(table), encoding="utf-8")
    monkeypatch.setattr(factcheck_rules, "FACTCHECKERS_PATH", path)
    caches = (factcheck_rules._factcheckers, factcheck_rules.publisher_domains)
    for cached in caches:
        cached.cache_clear()
    try:
        assert publisher_domains() == ()
    finally:
        monkeypatch.undo()
        for cached in caches:
            cached.cache_clear()
    installed = json.loads(factcheck_rules.FACTCHECKERS_PATH.read_text(encoding="utf-8"))
    assert any("poligrafo.sapo.pt" in p["domains"] for p in installed["publishers"])


# --- AC1, AC2: the verdict -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("direction", "decided"), [("supports", "SUPPORTED"), ("contradicts", "CONTRADICTED")]
)
@pytest.mark.parametrize("pair", [(AP, APNEWS), (REUTERS, AGENCY)])
def test_two_domains_of_one_publisher_are_one_origin(
    pair: tuple[str, str], direction: str, decided: str, tmp_path: Path, capsys: Capsys
) -> None:
    run = board_with(tmp_path, capsys, *pair, direction=direction)
    found = verdict(run, capsys)
    assert found.claims["C1"] == found.verdict == "UNVERIFIED"
    assert any("two distinct canonical origins (it has 1)" in n for n in found.notes)
    assert abs(found.scores["C1"]) == pytest.approx(math.log(20))  # one group's weight
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:other.org", direction=direction)
    assert verdict(run, capsys).claims["C1"] == decided


def test_two_publishers_stay_two_origins(tmp_path: Path, capsys: Capsys) -> None:
    found = verdict(board_with(tmp_path, capsys, REUTERS, APNEWS), capsys)
    assert found.claims["C1"] == "SUPPORTED"
    assert starting(found, "one source:") == []


def test_a_second_domain_changes_neither_score_nor_confidence(
    tmp_path: Path, capsys: Capsys
) -> None:
    one = verdict(board_with(tmp_path / "one", capsys, AP, "domain:other.org"), capsys)
    both = verdict(board_with(tmp_path / "two", capsys, AP, APNEWS, "domain:other.org"), capsys)
    assert (both.verdict, both.confidence) == (one.verdict, one.confidence) == ("SUPPORTED", "high")
    assert both.scores == one.scores


def test_one_domain_on_each_side_is_not_said_to_be_joined(tmp_path: Path, capsys: Capsys) -> None:
    run = board_with(tmp_path, capsys, AP)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin=APNEWS, direction="contradicts")
    [note] = starting(verdict(run, capsys), "one source:")
    assert note == f"{AP_NOTE}, so they count as one origin"


def test_the_note_keeps_the_two_sides_apart(tmp_path: Path, capsys: Capsys) -> None:
    run = board_with(tmp_path, capsys, AP, APNEWS)
    for origin in (AP, APNEWS):
        gate_item(run, capsys, ["SOURCE_QUOTED"], origin=origin, direction="contradicts")
    [note] = starting(verdict(run, capsys), "one source:")
    assert note == f"{AP_NOTE}, so E1, E2 and E3, E4 each count as one origin"


def test_two_denials_of_one_publisher_weigh_once(tmp_path: Path, capsys: Capsys) -> None:
    """The stated cost (ADR-0038 section 1, kept by the maintainer on 2026-12-24): the rule holds
    against a claim too, so two AP denials weigh as one and the other side can decide."""
    run = board_with(tmp_path, capsys, "domain:a.org", "domain:b.org")
    for origin in (AP, APNEWS):
        gate_item(run, capsys, ["SOURCE_QUOTED"], origin=origin, direction="contradicts")
    found = verdict(run, capsys)
    assert found.scores["C1"] == pytest.approx(math.log(20))
    assert (found.claims["C1"], found.confidence) == ("SUPPORTED", "medium")


def test_one_false_rating_still_decides_alone(tmp_path: Path, capsys: Capsys) -> None:
    """AC4: the rule joins origins; a listed fact-checker's rating needs no second one."""
    run = board_with(tmp_path, capsys)
    for origin in (AP, APNEWS):
        gate_item(run, capsys, ["FACTCHECK_RATED"], origin=origin, direction="contradicts")
    assert verdict(run, capsys).claims["C1"] == "CONTRADICTED"


# --- AC3: the input's own origin -----------------------------------------------------------------


def test_a_text_of_one_domain_is_not_supported_by_the_other(tmp_path: Path, capsys: Capsys) -> None:
    init = ("--url", "https://www.reuters.com/world/flood")
    run = board_with(tmp_path, capsys, AGENCY, "domain:other.org", init=init)
    found = verdict(run, capsys)
    assert found.claims["C1"] == "UNVERIFIED"
    assert found.scores["C1"] == pytest.approx(math.log(20))  # other.org alone
    [note] = starting(found, "not counted:")
    assert "E1 comes from the input's own origin domain:reuters.com" in note
    [why] = starting(found, "one source:")
    assert why.startswith(REUTERS_NOTE)


def test_a_contradiction_from_the_other_domain_still_counts(tmp_path: Path, capsys: Capsys) -> None:
    init = ("--url", "https://www.reuters.com/world/flood")
    run = board_with(
        tmp_path, capsys, AGENCY, "domain:other.org", direction="contradicts", init=init
    )
    assert verdict(run, capsys).claims["C1"] == "CONTRADICTED"


# --- AC5, AC6: nothing else changes --------------------------------------------------------------


def outputs(run: RunDir, capsys: Capsys) -> list[str]:
    where = ["--run", str(run.path)]
    shown = [ok([*command, *where], capsys) for command in (["verdict"], ["rank"], ["show"])]
    code, _, err = cli(where, capsys, main=report.main)
    assert code == 0, err
    names = ("report/report.md", "report/report.json", "report/verdict.json", "report/answer.md")
    return shown + [(run.path / n).read_text("utf-8") for n in names]


@pytest.mark.parametrize("origins", [(AP, REUTERS), (APNEWS, "domain:other.org")])
def test_a_board_with_one_domain_per_publisher_is_unchanged(
    origins: tuple[str, ...], tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    init = ("--judgement", "strict", "--report", "strict")
    run = board_with(tmp_path, capsys, *origins, init=init)
    with_rule = outputs(run, capsys)
    monkeypatch.setattr("irr_common.board_rules_claims.publisher_domains", lambda: ())
    assert outputs(run, capsys) == with_rule


def test_two_sites_on_one_shared_domain_are_as_before(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC7: Poligrafo's page and another `sapo.pt` page share the origin `domain:sapo.pt`, by the
    domain and not by this rule."""
    run = claims_run(tmp_path, capsys, "--url", "https://poligrafo.sapo.pt/x")
    claim(run, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:sapo.pt")
    found = verdict(run, capsys)
    assert starting(found, "one source:") == []
    monkeypatch.setattr("irr_common.board_rules_claims.publisher_domains", lambda: ())
    assert verdict(run, capsys) == found


def test_media_mode_keeps_two_origins(tmp_path: Path, capsys: Capsys) -> None:
    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    for origin in (AP, APNEWS):
        gate_item(run, capsys, [], origin=origin)
    ranked = json.loads(ok(["rank", "--run", str(run.path), "--json"], capsys))["result"]
    [groups] = [t["groups"] for t in ranked["targets"] if t["target"] == "C1"]
    assert sorted(g["origin"] for g in groups) == [AP, APNEWS]


def test_nothing_is_stored_and_every_command_agrees(tmp_path: Path, capsys: Capsys) -> None:
    run = board_with(tmp_path, capsys, AP, APNEWS)
    before = (run.path / "board.json").read_bytes()
    found = verdict(run, capsys)
    ranked = json.loads(ok(["rank", "--run", str(run.path), "--json"], capsys))["result"]
    assert {t["target"]: t["score"] for t in ranked["targets"]} == found.scores
    [target] = ranked["targets"]
    assert [g["evidence_ids"] for g in target["groups"]] == [["E1", "E2"]]
    ok(["show", "--run", str(run.path)], capsys)
    assert (run.path / "board.json").read_bytes() == before
    assert load_board(run).merges == []


# --- merges that meet the rule -------------------------------------------------------------------


def declare(run: RunDir, capsys: Capsys, copy: str, source: str) -> None:
    """A declared merge: `copy` redirects to `source`."""
    _, file = record_fetch(
        run, f"https://{source}/s", "A copy.\n", requested_url=f"https://{copy}/s"
    )
    argv = ["origins", "merge", "--run", str(run.path), "--into", f"domain:{source}"]
    argv += ["--from", f"domain:{copy}", "--file", file, "--pointer", "/result/items/0"]
    ok([*argv, "--why", f"{copy} redirects to {source}."], capsys)


def test_a_copy_of_one_domain_is_a_copy_of_the_publisher(tmp_path: Path, capsys: Capsys) -> None:
    """The rule is transitive with the declared merges: x.org copies apnews.com, which cites
    nothing itself, and ap.org is the same publisher."""
    run = board_with(tmp_path, capsys, AP, "domain:x.org")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"
    declare(run, capsys, "x.org", "apnews.com")
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_a_publisher_joined_to_a_listed_site_takes_no_other_denial_with_it(
    tmp_path: Path, capsys: Capsys
) -> None:
    """11.5: only a redirect or a declared merge makes a contradicting item a network item. With
    apnews.com redirected to a listed site, the ap.org page is the network's too, so its text is
    left out of the contradicting clusters: x-herald.org, which shares its wording, still counts."""
    b = Run(tmp_path, capsys)
    for name, url in (("daily", "https://www.ap.org/a"), ("herald", "https://x-herald.org/a")):
        b.texts[name], b.fetches[name] = record_fetch(b.run, url, PAGES[name][1])
        b.read(name, direction="contradicts", strength=20)
    gate_item(b.run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org", strength=10)
    gate_item(b.run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org", strength=5)
    declare(b.run, capsys, "apnews.com", "pravda-fr.com")
    b.compare()
    found = b.verdict()
    [note] = starting(found, "not counted:")
    assert "lists pravda-fr.com" in note
    assert "E1 adds no weight" in note
    assert found.claims["C1"] == "UNVERIFIED"
    assert found.scores["C1"] == pytest.approx(
        math.log(10 * 5 / 10)
    )  # E2 (cap 10) counts against it
    markdown = written_report(b.run, capsys, *undecided(tmp_path))
    lines = [x for x in markdown.splitlines() if "one source with a page of" in x]
    assert len(lines) == 2  # the item's reason and the section on network lists
    for line in lines:
        assert "AP Fact Check publishes both ap.org and apnews.com" in line


# --- AC8: the report -----------------------------------------------------------------------------


def written_report(run: RunDir, capsys: Capsys, *extra: str) -> str:
    ok(["verdict", "--run", str(run.path)], capsys)
    code, _, err = cli(["--run", str(run.path), *extra], capsys, main=report.main)
    assert code == 0, err
    return re.sub(r"\\(.)", r"\1", (run.path / "report/report.md").read_text("utf-8"))


def test_the_report_names_the_publisher(tmp_path: Path, capsys: Capsys) -> None:
    init = ("--judgement", "strict", "--report", "strict")
    markdown = written_report(board_with(tmp_path, capsys, AP, APNEWS, init=init), capsys)
    assert f"{AP_NOTE}, so E1, E2 count as one origin" in markdown
    assert "1 for (domain:ap.org)" in markdown
    assert "near-identical texts" not in markdown
    assert "recorded merge" not in markdown


def test_the_report_names_the_publisher_of_the_checked_text(tmp_path: Path, capsys: Capsys) -> None:
    init = ("--judgement", "strict", "--report", "strict", "--url", "https://www.reuters.com/a")
    markdown = written_report(board_with(tmp_path, capsys, AGENCY, init=init), capsys)
    line = next(x for x in markdown.splitlines() if "E1 was not counted" in x)
    assert "Reuters publishes both reuters.com and reutersagency.com" in line
    assert "near-identical texts" not in markdown
    assert "recorded merge" not in markdown


def test_the_report_names_both_reasons_when_a_merge_is_needed_too(
    tmp_path: Path, capsys: Capsys
) -> None:
    init = ("--judgement", "strict", "--report", "strict", "--url", "https://www.reuters.com/a")
    run = board_with(tmp_path, capsys, "domain:x.org", init=init)
    declare(run, capsys, "x.org", "reutersagency.com")
    line = next(x for x in written_report(run, capsys).splitlines() if "E1 was not counted" in x)
    assert "recorded merge" in line
    assert "Reuters publishes both" in line


# --- AC9: one note for an item that is both ------------------------------------------------------


def test_a_network_item_of_the_inputs_network_has_one_note(tmp_path: Path, capsys: Capsys) -> None:
    run = board_with(tmp_path, capsys, init=("--url", "https://pravda-fr.com/post"))
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:pravda-en.com")
    found = verdict(run, capsys)
    [note] = starting(found, "not counted:")
    assert "lists pravda-en.com as part of" in note
    assert found.scores["C1"] == 0


# --- AC10: never more origins --------------------------------------------------------------------

POOL = (AP, APNEWS, REUTERS, AGENCY, "domain:a.org", "domain:b.org", "domain:pravda-fr.com")


def random_board(rng: random.Random) -> tuple[Board, dict[str, frozenset[GateTag]]]:
    evidence = [
        {"id": f"E{n}", "target": rng.choice(("C1", "C2")),
         "direction": rng.choice(("supports", "contradicts")), "kind": "computed",
         "strength": rng.choice((1.0, 2.0, 5.0, 20.0)), "file": f"test/{n}.json",
         "file_sha256": f"{n:064x}", "cited_schema": "irr.test/1", "family": "test",
         "origin": rng.choice(POOL), "why": "w"}
        for n in range(1, rng.randint(3, 9))
    ]  # fmt: skip
    merges = []
    if rng.random() < 0.4:
        into, from_ = rng.sample(POOL, 2)
        merges = [{"into": into, "from": from_, "file": "test/1.json", "file_sha256": f"{1:064x}",
                   "pointer": "/result", "why": "w"}]  # fmt: skip
    url = f"https://{rng.choice(POOL).removeprefix('domain:')}/a"
    board = Board.model_validate(
        {"mode": "claims", "run_id": "20260304T050607Z-c500f9e5", "revision": 1,
         "input": {"text": {"path": "input/text.txt", "sha256": "0" * 64}, "url": url,
                   "origin": domain_origin(url)},
         "claims": [{"id": c, "kind": "event", "text": "t", "span": SPAN_NUMBER}
                    for c in ("C1", "C2")],
         "evidence": evidence, "merges": merges}
    )  # fmt: skip
    return board, {str(e["id"]): frozenset({GateTag.SOURCE_QUOTED}) for e in evidence}


def test_the_rule_never_adds_an_origin(monkeypatch: pytest.MonkeyPatch) -> None:
    rng = random.Random(20261224)
    boards = [random_board(rng) for _ in range(400)]
    counted = [claims_counts(b, t, RunFacts()) for b, t in boards]
    for (b, t), counts in zip(boards, counted, strict=True):
        assert derive_verdict(b, t, frozenset(), RunFacts()).scores == {
            k: s.score for k, s in counts.scores.items()
        }
    monkeypatch.setattr("irr_common.board_rules_claims.publisher_domains", lambda: ())
    fewer = 0
    for (b, t), counts in zip(boards, counted, strict=True):
        without = claims_counts(b, t, RunFacts())
        for key, origins in counts.origins.items():
            assert len(origins) <= len(without.origins[key])
            fewer += len(origins) < len(without.origins[key])
    assert fewer > 50  # the boards do meet the rule
