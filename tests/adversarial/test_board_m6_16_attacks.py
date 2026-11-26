"""Attacks on task M6-16's board inputs (evidence-auditor, M6-16).

The offset a time claim was written in must be display only (`Claim.offset`; a first version
kept it as `TimeValue.offset`, which these attacks broke, so it moved to the claim). The context
records (`irr.weather/1`, `irr.context/1`) and their item rules compare the claim's value with
the value the record was made for as JSON (`gates.context._weather_time_matches`,
`_sun_time_matches`), and `context.py weather` builds its interval from the claim's JSON dump.
Both models are `extra="forbid"` and know no `offset`, so a claim written in its own offset
(the case M6-16 adds the field for) is treated as another value than the same UTC interval.

The credit rules read `PageFacts.content_text` since M6-16, cut on its own at
`MAX_TEXT_CHARS`, while the AI rules read the full visible text cut at the same length: on a
page whose chrome fills the cut, credits are read where AI statements are not.
"""

import json
from pathlib import Path
from typing import Any

import fetch
import pytest
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_model import TimeValue
from irr_common.board_store import load_board, save_board
from irr_common.context_model import WeatherResult
from irr_common.fetch_model import MAX_TEXT_CHARS
from irr_common.gates import context as context_gates
from irr_common.rundir import RunDir

from tests.context_fixtures import (
    KYIV_PLACE,
    RECORDINGS,
    VALENCIA_PLACE,
    make_crop,
    make_run,
    record_path,
    sun_cli,
    sun_record_path,
    weather_cli,
)
from tests.test_fetch import Site, do_fetch, html, item_for
from tests.test_fetch import run as fetch_run  # noqa: F401  (fixture)

# The fixtures' UTC intervals written in the place's own offset: the same instants.
VALENCIA_LOCAL = {"start": "2024-10-29T01:00+01:00", "end": "2024-10-30T00:00+01:00"}
KYIV_NIGHT_LOCAL = {"start": "2025-07-15T23:30+03:00", "end": "2025-07-15T23:30+03:00"}


def _add(run: RunDir, **fields: Any) -> None:
    current = load_board(run)
    updated, _ = add_evidence(current, run, EvidenceSpec(**fields))
    save_board(run, updated, expected_revision=current.revision)


def test_weather_runs_for_a_time_claim_written_in_its_own_offset(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Invariant: the claim's offset is display only; no rule or check reads it (M6-16,
    EVIDENCE-RULES section 2). The same UTC interval written as `+01:00` must give the same
    weather record as when written in UTC; `context.py weather` instead fails validating
    `WeatherInterval` (extra `offset`), so a claim written as a person states it can never be
    checked against the weather."""
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    run = make_run(tmp_path, capsys, VALENCIA_LOCAL, VALENCIA_PLACE)
    code, _, err = weather_cli(run, capsys, "--offline")
    assert code == 0, err


def test_a_sun_record_for_a_claim_in_its_own_offset_can_contradict_it(
    tmp_path: Path, capsys: Any
) -> None:
    """Invariant: the claim's offset is display only, and claim matching compares the interval
    in UTC (M6-16). The Kyiv night claim written at `+03:00` (the same instant as the UTC
    fixture) gets a sun record made for exactly that interval, yet the sun item rule compares
    the claim's JSON dump (with `offset`) to the record's (without) and refuses the item as
    "made for another value of time claim C1". The mismatch evidence and its `CONTEXT_CONTRA`
    tag (8.2 `CONTRADICTED`) are lost for every claim not written in UTC."""
    run = make_run(tmp_path, capsys, KYIV_NIGHT_LOCAL, KYIV_PLACE)
    make_crop(run)
    code, _, err = sun_cli(run, capsys, shows=("direct-sunlight", "night-sky"))
    assert code == 0, err
    for target in ("C1", "C2"):
        _add(
            run,
            target=target,
            direction="contradicts",
            kind="computed",
            strength=8.0,
            file=sun_record_path(run),
            origin=None,
            family="sun",
            why="The sun was below the horizon; the crop shows hard shadows.",
            pointer="/result/rules/0",
        )
    items = load_board(run).evidence
    assert [i.gate_tags for i in items] == [["CONTEXT_CONTRA"], ["CONTEXT_CONTRA"]]


def test_a_weather_record_made_in_utc_matches_the_same_interval_given_in_an_offset(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Invariant: the claim's offset is display only (M6-16). The weather item rule compares
    the claim's value with the record's interval as JSON; with `offset` in the claim's dump the
    two never compare equal, so the item would be refused even for the record's own interval.
    Checked on the rule's helper directly (the CLI already fails, test above)."""
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    run = make_run(tmp_path, capsys)  # the Valencia claim in UTC
    code, _, err = weather_cli(run, capsys, "--offline")
    assert code == 0, err
    doc = json.loads((run.path / record_path(run)).read_text(encoding="utf-8"))
    record = WeatherResult.model_validate(doc["result"])
    local = TimeValue.model_validate(VALENCIA_LOCAL)
    assert (local.start, local.end) == (
        TimeValue.model_validate(doc["result"]["interval"]).start,
        TimeValue.model_validate(doc["result"]["interval"]).end,
    )
    assert context_gates._weather_time_matches(record, local)


# --- credits read further than the AI statements -----------------------------------------------


def test_credits_are_never_read_where_the_ai_rules_did_not_read(
    fetch_run: RunDir,  # noqa: F811
    tmp_path: Path,
) -> None:
    """Invariant: `ORIGIN_TRACED` only when no `ORIGIN_AI` rule matched on the earliest copy
    (EVIDENCE-RULES section 7); `fetch.py` "both rule sets read the same (possibly cut) text".
    Since M6-16 the credit rules read `content_text` cut at `MAX_TEXT_CHARS` on its own, while
    the AI rules read the full visible text cut at the same length. A page whose navigation
    fills the first 1,000,000 characters has its article beyond the AI rules' cut but inside
    the credit rules' cut: the sentence "Photo: Jane Doe. This picture is AI-generated." gives
    a credit (so `ORIGIN_TRACED` for an earliest copy) and no AI statement (no `ORIGIN_AI`,
    no conflict). Before M6-16 both rule sets read the same cut text and neither matched; fixed:
    a cut page's credit rules read the cut visible text."""
    menu = "<nav>" + "x " * (MAX_TEXT_CHARS // 2 + 1000) + "</nav>"
    body = menu + "<article><p>Photo: Jane Doe. This picture is AI-generated.</p></article>"
    site = Site({"https://example.org/long": html(body)})
    client = site.client(tmp_path, max_bytes=fetch.MAX_PAGE_BYTES)
    result, _ = do_fetch(fetch_run, client, ["https://example.org/long"])
    item = item_for(result, "https://example.org/long")
    assert item.text_truncated
    credited = [s.rule for s in item.attributions if s.rule == "photo-credit"]
    ai = [s.rule for s in item.ai_statements]
    assert not (credited and not ai), (credited, ai)
