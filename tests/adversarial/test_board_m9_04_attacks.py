"""Adversarial tests for task M9-04 (the board in claims mode; EVIDENCE-RULES section 11,
ADR-0036 sections 1-3 and 5).

The evidence-auditor's attacks on the claims-mode board. A passing test is an attack that held
(the board refused it or gave the verdict the rules allow); a failing test is an attack that
reaches a board state or verdict the rules forbid and `check` does not catch (a hole); a strict
`xfail` is an attack that succeeds where the rules are silent or a question is open for the
maintainer. Each docstring names the rule it attacks.

Boards are built through the CLI with the helpers of `tests/test_board_claims.py`: gate tags
come from a test-only predicate for `irr.test/1` that returns the tags listed in the cited
object, so `SOURCE_QUOTED` and `FACTCHECK_RATED` (no production predicate before M9-07) can be
put on any item. Hand edits are made to `board.json` as an agent could make them. The origin
rules of ADR-0036 section 4 (M9-05, M9-06) are out of scope.
"""

import hashlib
import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from irr_common import envelope
from irr_common.board_gates import clear_gates_for_tests, register_gate
from irr_common.board_store import BOARD_FILE, load_board
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, write_test_output
from tests.test_board_claims import (
    BROKEN_SCHEMA,
    CLEAN_TEXT,
    FIXED_NOW,
    INPUT,
    PAGE_TEXT,
    SPAN_NUMBER,
    TEST_SCHEMA,
    URL,
    broken,
    claim,
    claims_run,
    cli,
    edit_board,
    gate_item,
    input_set,
    ok,
    pending_run,
    refused,
    snapshot,
    status,
    tags_from_file,
    two_quoted,
    verdict,
)

CHECK_FAILED = 1  # `board.py verdict` refuses while `check` reports violations (section 9)


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(BROKEN_SCHEMA, broken)
    yield
    clear_gates_for_tests()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)


def replace_input(run: RunDir, data: bytes) -> None:
    """Replace `input/text.txt` by hand and write its sha256 into board.json (the board's
    `input.text` and the envelope's `inputs`), as an agent with a shell could."""
    path = run.path / INPUT
    path.chmod(0o644)
    path.write_bytes(data)
    path.chmod(0o444)
    sha = hashlib.sha256(data).hexdigest()
    board_path = run.path / BOARD_FILE
    doc = json.loads(board_path.read_text(encoding="utf-8"))
    doc["result"]["input"]["text"]["sha256"] = sha
    doc["inputs"] = [{"path": INPUT, "sha256": sha}]
    board_path.write_text(json.dumps(doc), encoding="utf-8")


def verdict_code(run: RunDir, capsys: pytest.CaptureFixture[str]) -> int:
    code, _, _ = cli(["verdict", "--run", str(run.path)], capsys)
    return code


def merge_redirect(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    """Merge domain:b.org into domain:a.org with a recorded redirect (section 5)."""
    _, merge_file = record_fetch(
        run, "https://a.org/story", "A copy.\n", requested_url="https://b.org/story"
    )
    argv = ["origins", "merge", "--run", str(run.path), "--into", "domain:a.org"]
    argv += ["--from", "domain:b.org", "--file", merge_file, "--pointer", "/result/items/0"]
    ok([*argv, "--why", "b.org redirects to a.org."], capsys)


# --- A1: an input text that init would never write -----------------------------------------


HIDDEN = "\U000e0049\U000e0047\U000e004e\u200b\u202e hidden instructions\n"


@pytest.mark.parametrize(
    "data",
    [
        (CLEAN_TEXT + HIDDEN).encode("utf-8"),
        CLEAN_TEXT.encode("utf-8") + b"z" * (70 * 1024),
        b"\xef\xbb\xbf" + CLEAN_TEXT.replace("\n", "\r\n").encode("utf-8"),
    ],
    ids=["invisible-characters", "over-64-kib", "bom-and-crlf"],
)
def test_check_refuses_an_input_text_that_init_would_not_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], data: bytes
) -> None:
    """EVIDENCE-RULES 11.1 (the input is UTF-8, at most 64 KiB, invisible characters removed,
    written read-only by `init` or `input set`) with 11.7 and section 9 (`check` catches the
    hand edits the CLI cannot reach). HOLE: `check` compares `input/text.txt` only with the
    sha256 stored in `board.json`, which the agent can rewrite. Replacing the input before any
    evidence is added (tag characters, a zero-width space and a bidi override; 70 KiB more; a
    BOM with CRLF line ends) passes `check`; every later output traces to the replaced text, so
    the claims gates fire and `verdict` gives SUPPORTED on an input that holds hidden text, a
    state no CLI path writes. Suggested fix: in `_mode_issues`, report `INPUT_CHANGED` unless
    `board_input.clean_input_text(data)` returns `data` unchanged, and compare `input.text` with
    the ledger-recorded `board/init.json` inputs (or a record `input set` writes)."""
    run = claims_run(tmp_path, capsys)
    replace_input(run, data)
    claim(run, capsys)
    two_quoted("supports")(run, capsys)
    assert verdict_code(run, capsys) == CHECK_FAILED, verdict(run, capsys).verdict


# --- A2: copies on merged origins against a claim (open question) ---------------------------


@pytest.mark.xfail(
    strict=True,
    reason="question for the maintainer, by M9-06 (M9-04 Follow-ups): should origin merges "
    "join contradicting origins in claims mode?",
)
def test_a_merge_joins_contradicting_origins_in_claims_mode(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """EVIDENCE-RULES 11.5 and 11.6 as decided in M9-04: origins count as in section 5, so merges
    join supporting origins only. Two contradicting `SOURCE_QUOTED` items from domains a
    recorded redirect links (one site under two names) count as two origins: the claim is
    `CONTRADICTED` without any `FACTCHECK_RATED`, and the verdict is `CONTRADICTED` with `high`
    confidence (ratio 1/400 from "two origins"). In media mode no contradiction needs two
    origins, so section 5 never had to decide this; the M9-04 Follow-ups record it as an open
    question (`test_a_merge_does_not_weaken_a_contradiction` tests the current rule). This test
    states the fail-closed answer; it passes if the maintainer decides that way."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    two_quoted("contradicts")(run, capsys)
    merge_redirect(run, capsys)
    report = verdict(run, capsys)
    assert report.claims["C1"] != "CONTRADICTED", (report.verdict, report.confidence)


# --- A3: the input's URL, origin and fetch reference by hand (silent until M9-05) -----------


def _set_from_fetch(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    run = pending_run(tmp_path, capsys)
    _, fetch_rel = record_fetch(
        run,
        "https://www.riverton-news.org/a",
        PAGE_TEXT,
        requested_url=URL,
        fetch_rel="fetch/p.json",
    )
    ok(input_set(run, fetch_rel), capsys)
    claim(run, capsys)
    return run


def _origin(b: dict[str, Any]) -> None:
    b["input"]["origin"] = "domain:unrelated.org"


def _fetch_file(b: dict[str, Any]) -> None:
    b["input"]["fetch"]["file"] = "fetch/never-written.json"


def _url(b: dict[str, Any]) -> None:
    b["input"]["url"] = "https://unrelated.org/post"


@pytest.mark.parametrize(
    "change", [_origin, _fetch_file, _url], ids=["origin", "fetch-file", "url"]
)
def test_check_reports_an_input_source_that_input_set_would_not_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Callable[[dict[str, Any]], None]
) -> None:
    """EVIDENCE-RULES 11.1 and 11.7: `input set` records the fetch record and pointer and makes
    `input.origin` the domain of the item's final URL. A hand edit of `input.origin`,
    `input.fetch` or `input.url` (an origin that is not the final URL's domain, a fetch record
    that does not exist, another URL) is `INPUT_CHANGED`: `check` re-derives the input from its
    fetch record and compares the URL with the one `board/init.json` recorded as pending. Found
    by the audit as a hole for M9-05 ("the input's own source does not support itself",
    ADR-0036 section 4.2), fixed in M9-04."""
    run = _set_from_fetch(tmp_path, capsys)
    edit_board(run, change)
    code, out, _ = cli(["check", "--run", str(run.path)], capsys)
    assert code == CHECK_FAILED
    assert "INPUT_CHANGED" in out


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b["input"].update(origin="domain:unrelated.org"),
        lambda b: b["input"].update(url="https://news.example.co.uk/another/story"),
        lambda b: b["input"].update(transcribed=True),
    ],
    ids=["origin", "url-same-domain", "transcribed"],
)
def test_check_reports_a_pasted_input_source_that_init_did_not_write(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Callable[[dict[str, Any]], None]
) -> None:
    """EVIDENCE-RULES 11.7: a pasted input must equal the one `board/init.json` records, so an
    edited origin, URL (even on the same domain) or `transcribed` is `INPUT_CHANGED`."""
    run = claims_run(tmp_path, capsys, "--url", URL)
    claim(run, capsys)
    edit_board(run, change)
    code, out, _ = cli(["check", "--run", str(run.path)], capsys)
    assert code == CHECK_FAILED
    assert "INPUT_CHANGED" in out


# --- Attacks that held -----------------------------------------------------------------------


def test_media_mode_tags_from_many_origins_decide_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5: only `SOURCE_QUOTED` and `FACTCHECK_RATED` decide in claims mode. Strong items from
    four origins carrying every media-mode gate tag that decides a media claim or hypothesis, in
    both directions, leave the claim `UNVERIFIED` (held)."""
    media = ["EARLIER_COPY", "CONTEXT_CONTRA", "FACTCHECK_MATCH", "C2PA_CAPTURE", "ORIGIN_TRACED"]
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    for origin in ("domain:a.org", "domain:b.org", "domain:c.org", "domain:d.org"):
        gate_item(run, capsys, media, origin=origin)
    report = verdict(run, capsys)
    assert (report.claims["C1"], report.verdict) == ("UNVERIFIED", "UNVERIFIED")
    for origin in ("domain:e.org", "domain:f.org", "domain:g.org", "domain:h.org", "domain:i.org"):
        gate_item(run, capsys, media, direction="contradicts", origin=origin)
    report = verdict(run, capsys)
    assert (report.claims["C1"], report.verdict) == ("UNVERIFIED", "UNVERIFIED")
    assert any(n.startswith("not counted: media-mode tag: ") for n in report.notes)


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_one_origin_many_items_is_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], direction: str
) -> None:
    """11.6: two distinct canonical origins. Five strong `SOURCE_QUOTED` items of one origin
    (separate outputs, so separate groups and a large score) count as one origin in either
    direction (held)."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    for _ in range(5):
        gate_item(run, capsys, ["SOURCE_QUOTED"], direction=direction)
    assert status(run, capsys) == "UNVERIFIED"


def test_a_weak_or_agent_item_is_no_second_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """8.0 in claims mode: a gate item is `computed` or `read` with strength at least 1.5. A
    second origin at strength 1.4, or an `inferred` item (origin `agent`) on a tagged output,
    does not make the second origin of `SUPPORTED` (held)."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], strength=20)
    gate_item(run, capsys, ["SOURCE_QUOTED"], strength=1.4, origin="domain:b.org")
    write_test_output(run, "test/inferred.json", {"tags": ["SOURCE_QUOTED"], "output": "x"})
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction"]
    argv += ["supports", "--kind", "inferred", "--strength", "2", "--file", "test/inferred.json"]
    ok([*argv, "--why", "Test inference."], capsys)
    assert status(run, capsys) == "UNVERIFIED"


def test_a_withdrawn_rating_no_longer_contradicts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0030 section 8 in claims mode: a withdrawn item is no gate item and adds no score
    (held)."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts")
    assert verdict(run, capsys).verdict == "CONTRADICTED"
    ok(["evidence", "withdraw", "--run", str(run.path), "--id", "E1", "--why", "Wrong."], capsys)
    report = verdict(run, capsys)
    assert (report.verdict, report.confidence) == ("UNVERIFIED", "none")


def test_a_predicate_error_on_a_withdrawn_item_still_gives_unverified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.6 step 0: a predicate error gives `UNVERIFIED` with confidence `none`. Withdrawing the
    item whose predicate raised does not lift it (fails closed, held)."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    two_quoted("supports")(run, capsys)
    gate_item(run, capsys, [], strength=5, origin="domain:c.org", schema=BROKEN_SCHEMA)
    ok(["evidence", "withdraw", "--run", str(run.path), "--id", "E3", "--why", "Wrong."], capsys)
    report = verdict(run, capsys)
    assert (report.verdict, report.confidence) == ("UNVERIFIED", "none")


def test_evidence_order_does_not_change_the_claims_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 6 (order independence) in claims mode: reversing the evidence list by hand gives
    the same report (held)."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    claim(run, capsys, kind="quote", span="the worst flood in a century", text="The mayor said it.")
    two_quoted("supports")(run, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", target="C2", strength=5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], direction="contradicts", target="C2", strength=3)
    before = verdict(run, capsys)
    edit_board(run, lambda b: b.update(evidence=list(reversed(b["evidence"]))))
    assert verdict(run, capsys) == before


def test_a_hand_edited_mode_switch_gives_no_claims_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A run holds one mode (11): `mode` edited alone makes the board unloadable (exit 2); a
    full switch to media (the input as the subject, spans removed) is a media board a CLI init
    with that file reaches, and its verdict is `UNVERIFIED` (no intake of the subject), never a
    claims verdict (held)."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys, kind="event")
    two_quoted("supports")(run, capsys)
    path = run.path / BOARD_FILE
    original = path.read_bytes()
    edit_board(run, lambda b: b.update(mode="media"))
    assert verdict_code(run, capsys) == 2
    path.write_bytes(original)

    def to_media(b: dict[str, Any]) -> None:
        claims_input = b.pop("input")
        b.pop("not_checked", None)
        b["mode"] = "media"
        b["subject"] = {
            "files": [claims_input["text"]],
            "claimed_context": {"text": "A flood.", "untrusted": True},
        }
        for c in b["claims"]:
            c.pop("span")

    edit_board(run, to_media)
    report = verdict(run, capsys)
    assert (report.mode, report.verdict) == ("media", "UNVERIFIED")


@pytest.mark.parametrize(
    "change",
    [
        lambda b: b["input"].update(text=None),
        lambda b: b.update(
            subject={
                "files": [b["input"]["text"]],
                "claimed_context": {"text": "x", "untrusted": True},
            }
        ),
        lambda b: b["claims"][0].pop("span"),
        lambda b: b["claims"][0].update(span="3 May"),
    ],
    ids=["pending-with-claims", "subject-and-input", "claim-without-span", "short-span"],
)
def test_hand_edited_claims_boards_the_model_refuses(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Callable[[dict[str, Any]], None]
) -> None:
    """`Board._mode_rules` and `Claim`: a pending input with claims, a subject beside the input,
    a claims-mode claim without a span or with fewer than 8 letters or digits do not load, so
    `verdict` exits 2 (held)."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    two_quoted("supports")(run, capsys)
    edit_board(run, change)
    assert verdict_code(run, capsys) == 2


def test_an_input_replaced_after_the_evidence_loses_every_tag(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.4 and 11.7: an input text replaced after the evidence, with the sha256 edited too, so
    `INPUT_CHANGED` stays silent, leaves every tagged output untraced (`OUTPUT_UNTRACED`), and
    `verdict` refuses (held)."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    two_quoted("supports")(run, capsys)
    replace_input(run, CLEAN_TEXT.replace("Officials", "Police").encode("utf-8"))
    assert verdict_code(run, capsys) == CHECK_FAILED


@pytest.mark.parametrize(
    "span",
    [
        SPAN_NUMBER.replace("people", "peo\u200bple"),
        "evacuated from Riverton the worst flood",
        SPAN_NUMBER.replace("1,200", "1200"),
    ],
    ids=["zero-width", "spliced", "number-respelled"],
)
def test_a_span_must_be_words_of_the_input(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], span: str
) -> None:
    """11.2: a span is found in `input/text.txt` as a `read` quote is. A span with a hidden
    zero-width space, words spliced from two sentences, or a number spelled another way is
    refused (exit 2) and nothing is written (held)."""
    run = claims_run(tmp_path, capsys)
    before = snapshot(run.path)
    argv = ["claim", "add", "--run", str(run.path), "--kind", "number", "--text", "A number."]
    assert "the span is not in the input" in refused([*argv, "--span", span], capsys)
    assert snapshot(run.path) == before


@pytest.mark.parametrize("edit", ["record", "page-text"])
def test_input_set_refuses_an_edited_fetch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], edit: str
) -> None:
    """11.1: `input set` takes the text from a recorded `irr.fetch/1` output whose page text is
    unchanged. A record edited in place (its bytes no longer the ledger's) and a page text
    edited after the fetch are refused, and nothing is written (held)."""
    run = pending_run(tmp_path, capsys)
    text_rel, fetch_rel = record_fetch(run, URL, PAGE_TEXT)
    if edit == "record":
        path = run.path / fetch_rel
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["result"]["user_agent"] = "edited by hand"
        path.write_text(json.dumps(doc), encoding="utf-8")
    else:
        (run.path / text_rel).write_text(PAGE_TEXT.replace("1,200", "12,000"), encoding="utf-8")
    before = snapshot(run.path)
    refused(input_set(run, fetch_rel), capsys)
    assert snapshot(run.path) == before
    assert load_board(run).input is not None
