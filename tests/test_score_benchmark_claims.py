"""Claims items in the benchmark (`bench_case.py`, `score_benchmark.py`; task M9-10, ADR-0036
section 9): the item model, and one call that scores claims runs and media runs of one set.

The runs are real: the regression cases `cases/claims-0001` (`CONTRADICTED`) and
`cases/claims-0002` (`SUPPORTED`, and `UNVERIFIED` in its variant) replayed offline, one of them
also as an open run with the agent's own label, and the media runs of
`tests/test_score_benchmark.py`.
"""

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import run_case
import score_benchmark
from bench_case import CLAIMS_KINDS, CLAIMS_KNOWN_LIMITS, BenchItem
from irr_common.board_input import clean_input_text
from pydantic import ValidationError
from score_benchmark import BenchmarkResult3

from tests.conftest import REPO_ROOT
from tests.test_score_benchmark import (
    RUN_ID,
    base_runs,  # noqa: F401 - module fixture
    build_set,
    cli,
    item,
    make_stale,
    place,
)
from tests.test_score_benchmark_modes import forged, labelled, normalised, rereport, staged

BENCH = REPO_ROOT / "tests" / "fixtures" / "bench"
EXAMPLE = BENCH / "example-claims-case.json"
GOLDEN_JSON = BENCH / "score-claims-golden.json"
GOLDEN_MD = BENCH / "score-claims-golden.md"
REPORT_JSON = "report/report.json"
SOURCE = {
    "url": "https://roads.example.org/riverton-bridge",
    "publisher": "Example Roads Office",
    "published": "2026-09-04",
}
OPEN_FLAGS = ["--verdict", "SUPPORTED", "--confidence", "medium",
              "--verdict-sentence", "Two independent reports give the day."]  # fmt: skip
Change = Callable[[dict[str, Any]], object]
CASES = REPO_ROOT / "cases"
# What the runs below checked: an item of such a run holds the same text.
TAP_WATER, BRIDGE = ((CASES / name / "post.txt").read_text("utf-8")
                     for name in ("claims-0001", "claims-0002"))  # fmt: skip


def claims_item(
    item_id: str = "bench-held-0101",
    expected: str = "CONTRADICTED",
    *,
    primary: bool = False,
    limits: list[str] | None = None,
    text: str | None = None,
) -> dict[str, Any]:
    """The example item; `text` (default: what a run of its expected verdict checked) is its
    post's text, and its prompt quotes it."""
    data: dict[str, Any] = copy.deepcopy(json.loads(EXAMPLE.read_text("utf-8")))
    data["id"] = item_id
    data["split"] = item_id.split("-")[1]
    data["expected"]["verdict"] = expected
    data["known_limits"] = limits or []
    if text is None:
        text = BRIDGE if expected == "SUPPORTED" else TAP_WATER
    data["post"]["text"] = text
    data["prompt"] = f'Is this true? It was posted on social.example.net on 2 June 2026: "{text}"'
    if primary:
        data.update(kind="primary_source", factchecks=[], sources=[SOURCE])
    return data


def changed(change: Change, base: dict[str, Any] | None = None) -> dict[str, Any]:
    data = claims_item() if base is None else base
    change(data)
    return data


# --- The item ----------------------------------------------------------------------------------


def test_the_example_claims_item_is_valid() -> None:
    found = BenchItem.model_validate(claims_item())
    assert (found.mode, found.kind, found.media) == ("claims", "fact_checked", [])
    assert BenchItem.model_validate(item("bench-held-0001", "OUT_OF_CONTEXT")).mode == "media"


def test_a_primary_source_stands_in_for_a_fact_check() -> None:
    found = BenchItem.model_validate(claims_item(expected="SUPPORTED", primary=True))
    assert (found.factchecks, found.sources[0].publisher) == ([], "Example Roads Office")


@pytest.mark.parametrize("limit", CLAIMS_KNOWN_LIMITS)
def test_every_claims_limit_is_accepted(limit: str) -> None:
    assert BenchItem.model_validate(claims_item(limits=[limit])).known_limits == [limit]


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda d: d["expected"].update(verdict="UNVERIFIED"), "expected.verdict"),
        (lambda d: d["expected"].update(verdict="OUT_OF_CONTEXT"), "not of a claims item"),
        (lambda d: d["expected"].update(also_correct=["SUPPORTED"]), "also_correct"),
        (lambda d: d.update(kind="genuine"), "not of a claims item"),
        (lambda d: d.update(known_limits=["video-no-clean-frame"]), "not of a claims item"),
        (lambda d: d.update(factchecks=[]), "at least one fact-check"),
        (lambda d: d.update(sources=[SOURCE]), "kind primary_source"),
        (lambda d: d.update(kind="primary_source"), "kind primary_source"),
        (lambda d: d.update(kind="primary_source", sources=[SOURCE]), "expects SUPPORTED"),
        (lambda d: d.update(media=item("bench-held-0001", "AUTHENTIC")["media"]), "has none"),
        (lambda d: d.update(media=[]), "has none"),
        (lambda d: d.update(sources=[]), "kind primary_source"),
        (lambda d: d.pop("mode"), "not of a media item"),
    ],
    ids=["unverified", "media-verdict", "also-correct", "media-kind", "media-limit",
         "no-factcheck", "source-of-a-review", "no-source", "false-from-a-source", "media",
         "empty-media", "empty-sources", "no-mode"],
)  # fmt: skip
def test_a_claims_item_takes_the_values_of_its_mode(change: Change, why: str) -> None:
    with pytest.raises(ValidationError, match=why):
        BenchItem.model_validate(changed(change))


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["expected"].update(verdict="CONTRADICTED"),
        lambda d: d["expected"].update(also_correct=["SUPPORTED"]),
        lambda d: d.update(kind="fact_checked"),
        lambda d: d.update(known_limits=["single-primary-source"]),
        lambda d: d.update(sources=[SOURCE]),
        lambda d: d.update(mode="claims"),
    ],
    ids=["verdict", "also-correct", "kind", "limit", "sources", "mode"],
)
def test_a_media_item_takes_no_claims_value(change: Change) -> None:
    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(change, item("bench-held-0001", "OUT_OF_CONTEXT")))


# --- 3. One call over claims and media runs ----------------------------------------------------


@pytest.fixture(scope="module")
def claims_runs(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """`contradicted`, `supported` and `unverified`: strict runs; `open`: the supported run made
    open, with the agent's verdict `SUPPORTED`; `draft`: its draft."""
    work = tmp_path_factory.mktemp("bench-claims")
    first, second = REPO_ROOT / "cases" / "claims-0001", REPO_ROOT / "cases" / "claims-0002"
    outcomes = run_case.run_case(first, work / "a") + run_case.run_case(second, work / "b")
    case = work / "open-case"
    shutil.copytree(second, case)
    data = json.loads((case / "case.json").read_text("utf-8"))
    data["settings"] = {"report": "agent", "judgement": "open"}
    del data["variants"]
    (case / "case.json").write_text(json.dumps(data), "utf-8")
    (case / run_case.DRAFT_FILE).write_text(
        "The agency story (E1) and a reporter (E3) agree.\n", "utf-8", newline="\n"
    )
    original = run_case.report_argv
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(run_case, "report_argv", lambda *a: [*original(*a), *OPEN_FLAGS])
        outcomes += run_case.run_case(case, work / "c")
    assert [o.problem for o in outcomes] == [None] * 4
    return {
        "contradicted": work / "a" / "main" / RUN_ID,
        "supported": work / "b" / "main" / RUN_ID,
        "unverified": work / "b" / "copies-only" / RUN_ID,
        "open": work / "c" / "main" / RUN_ID,
        "draft": case / run_case.DRAFT_FILE,
    }


@pytest.fixture
def pilot(
    tmp_path: Path,
    base_runs: dict[str, Path],  # noqa: F811 - module fixture
    claims_runs: dict[str, Path],
) -> tuple[Path, Path, Path]:
    """A set of claims and media items, and the runs of two models: `a` strict, `b` open."""
    set_path = build_set(tmp_path / "cases", [
        item("bench-held-0001", "OUT_OF_CONTEXT"),
        claims_item("bench-held-0101", "CONTRADICTED"),
        claims_item("bench-held-0102", "SUPPORTED", primary=True),
        claims_item("bench-held-0103", "SUPPORTED", primary=True, limits=["single-primary-source"]),
        claims_item("bench-held-0104", "CONTRADICTED", text=BRIDGE),
    ])  # fmt: skip
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    place(base_runs["ooc"], a, "bench-held-0001")
    place(claims_runs["contradicted"], a, "bench-held-0101")
    place(claims_runs["supported"], a, "bench-held-0102")
    place(claims_runs["unverified"], a, "bench-held-0103")
    place(claims_runs["supported"], a, "bench-held-0104")
    place(claims_runs["open"], b, "bench-held-0102")
    label = ["--verdict", "MISLEADING", "--nearest", "CONTRADICTED", "--why-new",
             "The date is right, and the message draws a false conclusion from it.",
             "--confidence", "low", "--verdict-sentence", "The conclusion is false."]  # fmt: skip
    staged(claims_runs["open"], b, "bench-held-0104", rereport(claims_runs["draft"], *label))
    return set_path, a, b


def v3(doc: score_benchmark.Scored) -> BenchmarkResult3:
    assert doc.schema_ == "irr.benchmark/3"
    assert isinstance(doc.result, BenchmarkResult3)
    return doc.result


@pytest.mark.slow
def test_a_claims_and_a_media_run_folder_are_scored_in_one_call(
    tmp_path: Path,
    base_runs: dict[str, Path],  # noqa: F811 - module fixture
    claims_runs: dict[str, Path],
) -> None:
    set_path = build_set(tmp_path / "cases", [
        item("bench-held-0001", "OUT_OF_CONTEXT"), claims_item("bench-held-0101")
    ])  # fmt: skip
    media, texts = tmp_path / "media", tmp_path / "texts"
    media.mkdir()
    texts.mkdir()
    place(base_runs["ooc"], media, "bench-held-0001")
    place(claims_runs["contradicted"], texts, "bench-held-0101")
    res = v3(labelled(set_path, ("media", media), ("texts", texts)))
    assert {(r.label, r.id, r.mode, r.outcome) for r in res.items} == {
        ("media", "bench-held-0001", "media", "pass"),
        ("media", "bench-held-0101", "claims", "not_run"),
        ("texts", "bench-held-0001", "media", "not_run"),
        ("texts", "bench-held-0101", "claims", "pass"),
    }
    assert res.modes == ["media", "claims"]
    assert res.totals["texts"]["claims"]["held"].rules.all.counts["pass"] == 1
    assert res.totals["texts"]["media"]["held"].rules.all.scored == 0


@pytest.mark.slow
def test_one_unlabelled_directory_of_strict_runs_keeps_the_modes_apart(
    tmp_path: Path,
    base_runs: dict[str, Path],  # noqa: F811 - module fixture
    claims_runs: dict[str, Path],
) -> None:
    """The plainest call: `/3` as well, never `/1` with both modes in one total."""
    set_path = build_set(tmp_path / "cases", [
        item("bench-held-0001", "OUT_OF_CONTEXT"), claims_item("bench-held-0101")
    ])  # fmt: skip
    runs = tmp_path / "runs"
    runs.mkdir()
    place(base_runs["ooc"], runs, "bench-held-0001")
    place(claims_runs["contradicted"], runs, "bench-held-0101")
    totals = v3(labelled(set_path, (None, runs))).totals["run"]
    assert {m: t["held"].rules.all.counts["pass"] for m, t in totals.items()} == {
        "media": 1, "claims": 1
    }  # fmt: skip


@pytest.mark.slow
def test_the_outcomes_of_claims_runs_by_the_rules_and_by_the_agent(
    pilot: tuple[Path, Path, Path],
) -> None:
    set_path, a, b = pilot
    res = v3(labelled(set_path, ("model-a", a), ("model-b", b)))
    rows = {(r.label, r.id[-4:]): r for r in res.items}
    assert [(i, rows["model-a", i].verdict, rows["model-a", i].outcome) for i in
            ("0101", "0102", "0103", "0104")] == [
        ("0101", "CONTRADICTED", "pass"),
        ("0102", "SUPPORTED", "pass"),
        ("0103", "UNVERIFIED", "miss"),
        ("0104", "SUPPORTED", "wrong"),
    ]  # fmt: skip
    assert all(rows["model-a", i].agent_outcome is None for i in ("0101", "0102", "0103", "0104"))
    assert rows["model-a", "0101"].deciding_gates == ["FACTCHECK_RATED"]
    assert rows["model-a", "0102"].sources[0].publisher == "Example Roads Office"
    agreed, own = rows["model-b", "0102"], rows["model-b", "0104"]
    assert (agreed.judgement, agreed.outcome, agreed.agent_outcome) == ("open", "pass", "pass")
    assert (own.agent_verdict, own.agent_nearest, own.agent_new_label) == (
        "MISLEADING", "CONTRADICTED", True
    )  # fmt: skip
    assert (own.outcome, own.agent_outcome, own.differs) == ("wrong", "pass", True)
    assert [(d.label, d.id, d.agent_verdict) for d in res.disagreements] == [
        ("model-b", "bench-held-0104", "MISLEADING")
    ]
    totals = res.totals["model-a"]
    assert (totals["claims"]["held"].rules.all.items, totals["media"]["held"].rules.all.items) == (
        4, 1
    )  # fmt: skip
    assert list(totals["claims"]["held"].rules.kinds) == list(CLAIMS_KINDS)
    assert res.misses_by_limit["model-a"]["claims"]["held"].rules == {
        "single-primary-source": ["bench-held-0103"]
    }
    spread = {row.id: row for row in res.spread}["bench-held-0104"]
    assert (spread.distinct, spread.values["model-b"].source) == (2, "agent")


@pytest.mark.slow
def test_a_scored_claims_pilot_matches_the_fixture(
    pilot: tuple[Path, Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_path, a, b = pilot
    doc = labelled(set_path, ("model-a", a), ("model-b", b))
    assert normalised(doc) == json.loads(GOLDEN_JSON.read_text("utf-8"))
    assert score_benchmark.render_markdown(doc) == GOLDEN_MD.read_text("utf-8")
    md = tmp_path / "p.md"
    code, out, _ = cli(capsys, "--set", str(set_path), "--runs", f"model-a={a}", "--runs",
                       f"model-b={b}", "--markdown", str(md))  # fmt: skip
    assert code == 0
    assert "benchmark: model-a claims held 4 items: rules 2 pass" in out
    assert md.read_text("utf-8") == GOLDEN_MD.read_text("utf-8")


@pytest.mark.slow
def test_a_run_of_the_other_mode_is_invalid(
    tmp_path: Path,
    base_runs: dict[str, Path],  # noqa: F811 - module fixture
    claims_runs: dict[str, Path],
) -> None:
    set_path = build_set(tmp_path / "cases", [
        item("bench-held-0001", "OUT_OF_CONTEXT"), claims_item("bench-held-0101")
    ])  # fmt: skip
    runs = tmp_path / "runs"
    runs.mkdir()
    place(claims_runs["open"], runs, "bench-held-0001")
    place(base_runs["ooc"], runs, "bench-held-0101")
    picture, text = v3(labelled(set_path, (None, runs))).items
    assert (picture.outcome, picture.agent_outcome, text.outcome) == ("invalid",) * 3
    assert picture.reason is not None
    assert "claims-mode run" in picture.reason
    assert text.reason is not None
    assert "media-mode run" in text.reason


# --- The run's text is its item's (M11-06) -----------------------------------------------------


@pytest.mark.slow
def test_a_run_of_another_text_is_an_error_of_its_item(
    tmp_path: Path, claims_runs: dict[str, Path]
) -> None:
    """The bridge message under the tap-water item, by the rules and as an open run: neither a
    `wrong` nor a `pass`."""
    set_path = build_set(tmp_path / "cases", [
        claims_item("bench-held-0101"), claims_item("bench-held-0102", text=TAP_WATER),
        claims_item("bench-held-0103"),
    ])  # fmt: skip
    runs = tmp_path / "runs"
    runs.mkdir()
    place(claims_runs["supported"], runs, "bench-held-0101")
    place(claims_runs["open"], runs, "bench-held-0102")
    place(claims_runs["contradicted"], runs, "bench-held-0103")
    res = v3(labelled(set_path, (None, runs)))
    other, own, right = res.items
    assert (other.outcome, own.outcome, own.agent_outcome) == ("invalid",) * 3
    assert other.reason == own.reason == "the run checked another text than the item's"
    assert (other.verdict, own.verdict, right.outcome) == (None, None, "pass")
    held = res.totals["run"]["claims"]["held"].rules.all
    assert (held.scored, held.counts["invalid"], held.counts["wrong"]) == (1, 2, 0)


POST_TEXT = (
    "[account] 🚨Report: the “old” bridge\nreopened — 1,410,905 cars, 3.7% more than in 2025."
)


def checks(text: str, post: str = POST_TEXT) -> bool:
    data = claims_item(text=post)
    data["prompt"] = f'Is this true? It was posted on X on 5 May 2026: "{post}"'
    return score_benchmark.checks_the_items_text(BenchItem.model_validate(data), text)


@pytest.mark.parametrize(
    "text",
    [
        POST_TEXT,
        POST_TEXT.replace("[account] ", ""),
        'Report: the "old" bridge reopened - 1,410,905 cars, 3.7% more than in 2025\n',
        f'"{POST_TEXT}"',
        f'It was posted on X on 5 May 2026: "{POST_TEXT}"',
        f'Is this true? It was posted on X on 5 May 2026: "{POST_TEXT}"',
    ],
    ids=["same", "no-placeholder", "plain-marks", "quoted", "with-the-date", "whole-prompt"],
)
def test_the_items_text_is_found_however_it_was_typed(text: str) -> None:
    assert checks(text)


@pytest.mark.parametrize(
    "text",
    [
        POST_TEXT.replace("reopened", "closed"),
        POST_TEXT.replace("3.7%", "37%"),
        POST_TEXT.replace(" more than in 2025", ""),
        POST_TEXT + " Share this!",
        f"A page about it. {POST_TEXT}",
        "Is this true? It was posted on X on 5 May 2026",
        TAP_WATER,
        "🚨",
    ],
    ids=["a-word", "a-figure", "cut-short", "longer", "a-page", "the-question", "other", "no-word"],
)
def test_another_text_is_not_the_items(text: str) -> None:
    assert not checks(text)


@pytest.mark.parametrize(
    ("post", "text"),
    [
        ("The fine was $5 million.", "The fine was €5 million."),
        ("Prices fell: -3.7% in May", "Prices fell: +3.7% in May"),
        ("Prices fell: -3.7% in May", "Prices fell: 3.7% in May"),
        ("Up 37% in May", "Up 37 in May"),
        ("It rose 3.7 points", "It rose 3-7 points"),
        ("राम की किताब", "राम का किताब"),
    ],
    ids=["currency", "sign", "no-sign", "per-cent", "decimal", "vowel-sign"],
)
def test_a_changed_sign_unit_or_vowel_is_another_text(post: str, text: str) -> None:
    assert not checks(text, post)


@pytest.mark.parametrize(
    ("post", "text"),
    [
        ("Acme™ opens 1\ufe0f\u20e3 shop", "Acme opens shop"),
        ("Prices fell \u22123.7 % in 2025\u20132026", "Prices fell -3.7% in 2025-2026"),
        ("It\u00b4s open", "It's open"),
    ],
    ids=["symbols", "dashes", "accent-as-apostrophe"],
)
def test_a_symbol_left_out_or_another_dash_is_the_same_text(post: str, text: str) -> None:
    assert checks(text, post)


@pytest.mark.parametrize(
    "post",
    ["این می\u200cشود", "impor\u00adtant news", "zero\u200bwidth", "a\u2028new line\tand a tab"],
    ids=["non-joiner", "soft-hyphen", "zero-width-space", "line-separator"],
)
def test_the_text_is_compared_as_the_board_cleans_it(post: str) -> None:
    """`board.py init` removes invisible characters from the input; the item keeps them."""
    prompt = f'Is this true? It was posted on X on 5 May 2026: "{post}"'
    for given in (post, prompt):
        cleaned = clean_input_text(given.encode("utf-8"), "text.txt").decode("utf-8")
        assert checks(cleaned, post)


CLAIMS_ITEMS = sorted(
    p for p in CASES.glob("bench-*/case.json") if '"mode": "claims"' in p.read_text("utf-8")
)


def test_the_published_claims_items_are_all_here() -> None:
    assert len(CLAIMS_ITEMS) >= 10


@pytest.mark.parametrize("path", CLAIMS_ITEMS, ids=lambda p: p.parent.name)
def test_every_published_claims_item_is_found_in_its_text_and_its_prompt(path: Path) -> None:
    """The runs of the published pilot started from these prompts: an input copied from one is
    still its item's text, so the check refuses none of them."""
    found = BenchItem.model_validate_json(path.read_bytes())
    for given in (found.post.text, found.prompt):
        cleaned = clean_input_text(given.encode("utf-8"), "text.txt").decode("utf-8")
        assert score_benchmark.checks_the_items_text(found, cleaned)


@pytest.mark.slow
def test_a_claims_report_that_does_not_count_leaves_the_rules_outcome(
    tmp_path: Path, claims_runs: dict[str, Path]
) -> None:
    ids = ["bench-held-0101", "bench-held-0102", "bench-held-0103"]
    set_path = build_set(
        tmp_path / "cases", [claims_item(i, "SUPPORTED", primary=True) for i in ids]
    )
    runs = tmp_path / "runs"
    runs.mkdir()
    (place(claims_runs["open"], runs, ids[0]) / REPORT_JSON).unlink()
    media_shape = forged(lambda result: result.pop("board_mode") and result.pop("input"))
    staged(claims_runs["open"], runs, ids[1], media_shape)
    make_stale(place(claims_runs["open"], runs, ids[2]))
    missing, other_shape, stale = v3(labelled(set_path, (None, runs))).items
    assert (missing.outcome, missing.agent_outcome) == ("pass", "invalid")
    assert (other_shape.outcome, other_shape.agent_outcome) == ("pass", "invalid")
    assert other_shape.agent_reason == "report/report.json cannot be read (ValidationError)"
    assert (stale.outcome, stale.agent_outcome) == ("invalid", "invalid")


def test_the_benchmark_page_states_the_claims_items() -> None:
    page = (REPO_ROOT / "docs" / "BENCHMARK.md").read_text("utf-8")
    assert "### Claims items" in page
    for name in (*CLAIMS_KNOWN_LIMITS, *CLAIMS_KINDS):
        assert f"`{name}`" in page, name
    assert "irr.benchmark/3" in page
