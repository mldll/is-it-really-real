"""Adversarial tests for task M5-03 (ADR-0026 sections 6-7; EVIDENCE-RULES sections 4, 5 and 8,
invariants I1, I3, I13 and I14): the discovery record `irr.factcheck/1`.

Each test is an attack on the rule that a factcheck record is discovery only: it gives no gate
tag, is never `computed`, `read` or `detector` evidence, lends no origin but `agent`, links no
origins and adds no weight beyond what an `irr.fetch/1` item of the same group gave before.
The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; every other test is an attack that failed ("Holds").

Offline: the record is the one `factcheck.py api --offline` writes from the written recordings
in `tests/fixtures/http/factcheck/`. No test calls `factchecktools.googleapis.com`.
"""

import json
from pathlib import Path
from typing import Any

import board as board_cli
import factcheck
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence, add_merge
from irr_common.board_model import Board
from irr_common.board_rules import derive_verdict, score_targets
from irr_common.board_store import load_board
from irr_common.cli import BadInputError, RefusedError, run_main
from irr_common.outputs import uncovered_fetch_outputs
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, record_test_file, write_test_output
from tests.fixtures.factcheck_fixtures import FULLFACT_URL, QUERY, RECORDINGS, TEST_KEY
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import write_plain_intake

WHY = "A fact-check says the photo is old."
REVIEW = "/result/reviews/0"  # fullfact.org
POINTERS = [None, "", "/result", "/result/reviews", REVIEW, "/result/reviews/1",
            "/result/reviews/0/url", "/result/query", "/params"]  # fmt: skip
KINDS: list[dict[str, Any]] = [
    {"kind": "read", "quote": "fullfact.org/online"},
    {"kind": "computed", "family": "factcheck"},
    {"kind": "computed", "family": "match"},
    {"kind": "detector", "family": "factcheck"},
    {"kind": "detector", "family": "weather"},
    {"kind": "observed"},
    {"kind": "inferred"},
]
ORIGINS = [None, "domain:fullfact.org", "domain:snopes.com", "service:factchecktools", "agent"]
TARGETS = [("C1", "contradicts"), ("C1", "supports"), ("H:authentic", "contradicts"),
           ("H:ai_generated", "supports"), ("H:manipulated", "supports")]  # fmt: skip


def cli(main: Any, argv: list[str], capsys: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    assert isinstance(exc.value.code, int)
    return exc.value.code, out, err


@pytest.fixture
def run(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    """A run with the event claim C1."""
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    argv = ["init", "--run", str(target), "--subject", str(media.camera),
            "--context", "A photo of the flood in X."]  # fmt: skip
    assert cli(board_cli.main, argv, capsys)[0] == 0
    argv = ["claim", "add", "--run", str(target), "--kind", "event", "--text",
            "The photo shows the flood in X."]  # fmt: skip
    assert cli(board_cli.main, argv, capsys)[0] == 0
    made = RunDir.open(target)
    write_plain_intake(made, "intake/plain.json")  # every subject file is measured (M6-09)
    return made


@pytest.fixture
def record(run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> str:
    """The recorded `api` record of the run (five reviews), by its run-relative path."""
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    argv = ["api", "--run", str(run.path), "--query", QUERY, "--language", "en", "--offline"]
    code, _, err = cli(factcheck.main, argv, capsys)
    assert code == 0, err
    (path,) = (run.path / "factcheck").glob("factcheck-*.json")
    return run.relative(path)


def variants(run: RunDir, record: str, capsys: Any) -> dict[str, str]:
    """The record and what an agent can make of it: copies, edits, a crafted recorded record,
    a `links` record, a copy of another run."""
    data = (run.path / record).read_bytes()
    doc = json.loads(data)
    files = {"recorded": record}
    for name, body in (
        ("notes/copy.json", data),
        ("notes/bom.json", b"\xef\xbb\xbf" + data),
        ("notes/copy.txt", data),
        ("notes/copy", data),
        ("notes/edited.json", data.replace(b"fullfact.org", b"evil-site.org")),
    ):
        (run.path / name).parent.mkdir(exist_ok=True)
        (run.path / name).write_bytes(body)
        files[name] = name
    crafted = json.loads(data.replace(b"fullfact.org", b"agent-chosen.org"))
    record_test_file(run, "notes/crafted.json", json.dumps(crafted).encode())  # in the ledger
    files["crafted"] = "notes/crafted.json"
    other = dict(doc, run_id="20250101T000000Z-0000000b")
    record_test_file(run, "notes/other-run.json", json.dumps(other).encode())
    files["other-run"] = "notes/other-run.json"
    assert cli(factcheck.main, ["links", "--run", str(run.path), "--out",
                                "factcheck/links.json"], capsys)[0] == 0  # fmt: skip
    files["links"] = "factcheck/links.json"
    return files


def try_add(board: Board, run: RunDir, **fields: Any) -> Board | None:
    spec = EvidenceSpec(**{"strength": 20.0, "why": WHY, **fields})
    try:
        return add_evidence(board, run, spec)[0]
    except (BadInputError, RefusedError):
        return None


def test_no_item_citing_a_record_is_more_than_the_agents_own_note(
    run: RunDir, record: str, capsys: Any
) -> None:
    """ADR-0026 section 7, I13, I14, section 7 (no tags). Holds: whatever the kind, family,
    pointer, typed origin, target and copy of a factcheck record, an accepted item is
    `observed` or `inferred` with origin `agent` and no gate tag; `read`, `computed` and
    `detector` are refused; and a board of such items is `UNVERIFIED`."""
    empty = load_board(run)
    accepted = 0
    for label, rel in variants(run, record, capsys).items():
        pointers = [None] if not rel.endswith(".json") else POINTERS
        for pointer in pointers:
            for kind in KINDS:
                for origin in ORIGINS:
                    for target, direction in TARGETS:
                        got = try_add(empty, run, target=target, direction=direction, file=rel,
                                      pointer=pointer, origin=origin, **kind)  # fmt: skip
                        if got is None:
                            continue
                        where = (label, pointer, kind, origin, target)
                        item = got.evidence[-1]
                        assert item.kind in ("observed", "inferred"), where
                        assert item.origin == "agent", where
                        assert not item.gate_tags, where
                        assert item.strength <= 3, where
                        result, tags = check_board(got, run)
                        assert not any(tags.values()), where
                        report = derive_verdict(got, tags, result.predicate_errors)
                        assert report.verdict == "UNVERIFIED", where
                        accepted += 1
    assert accepted  # the agent's own notes are accepted


def test_a_review_adds_no_origin_and_no_weight_to_its_fetched_page(
    run: RunDir, record: str
) -> None:
    """Section 5 (grouping, `irr.match/1` group), 8.2, I3. Holds: a claim supported by one
    quoted review page does not become `SUPPORTED` through notes on the index rows of that
    review or of another site's, and a note on a row counts in the group of a note on the
    fetch item (no new group of the agent's)."""
    txt, fetch_rel = record_fetch(run, FULLFACT_URL, "The photo is from 2021, Full Fact found.")
    base = try_add(load_board(run), run, target="C1", direction="supports", kind="read",
                   file=txt, quote="The photo is from 2021", strength=10.0)  # fmt: skip
    assert base is not None
    assert base.evidence[-1].origin == "domain:fullfact.org"
    board = base
    # An observed item cites a picture (ADR-0028 Q1): the agent's notes on records are inferred.
    assert try_add(board, run, target="C1", direction="supports", kind="observed",
                   file=fetch_rel, pointer="/result/items/0") is None  # fmt: skip
    got = try_add(board, run, target="C1", direction="supports", kind="inferred",
                  file=fetch_rel, pointer="/result/items/0")  # fmt: skip
    assert got is not None
    board = got
    before = score_targets(board)["C1"].score
    for kind in ("inferred",):
        for pointer in (REVIEW, "/result/reviews/1", "/result/reviews/4"):
            for origin in (None, "domain:snopes.com"):
                got = try_add(board, run, target="C1", direction="supports", kind=kind,
                              file=record, pointer=pointer, origin=origin)  # fmt: skip
                assert (got is None) == (origin is not None)
                board = got or board
    assert score_targets(board)["C1"].score == before
    result, tags = check_board(board, run)
    report = derive_verdict(board, tags, result.predicate_errors)
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.verdict == "UNVERIFIED"


def test_a_record_links_no_origins(run: RunDir, record: str) -> None:
    """Section 5 (merge links). Holds: no object of a factcheck record merges two origins,
    so a record cannot fold a contradicting site into a supporting one or the reverse."""
    for pointer in (None, "/result", REVIEW, "/result/reviews/1"):
        for pair in (("domain:fullfact.org", "domain:snopes.com"),
                     ("domain:fullfact.org", "service:factchecktools")):  # fmt: skip
            with pytest.raises(BadInputError):
                add_merge(load_board(run), run, into=pair[0], from_=pair[1], file=record,
                          pointer=pointer, why="The index lists both.")  # fmt: skip


def fetch_with_picture(run: RunDir) -> str:
    """A recorded fetch output holding one fetched picture (what a timeline must cover)."""
    body = b"\xff\xd8 picture bytes"
    ref = record_test_file(run, "pages/images/a.jpg", body)
    item = {
        "requested_url": "https://old-site.org/a.jpg", "final_url": "https://old-site.org/a.jpg",
        "outcome": "fetched", "status": 200, "content_type": "image/jpeg", "kind": "image",
        "body": {"path": ref.path, "sha256": ref.sha256, "bytes": len(body)}, "text": None,
        "text_truncated": False, "sha1_base32": None, "title": None, "dates": [],
        "attributions": [], "ai_statements": [], "image_urls": [], "candidate": None,
        "found_on": None, "notes": [],
    }  # fmt: skip
    rel = "pages/fetch-0000aaaa.json"
    result = {"items": [item], "rules_sha256": "0" * 64, "user_agent": "test"}
    write_test_output(run, rel, result, inputs=[], schema="irr.fetch/1")
    return rel


def test_a_factcheck_record_cannot_replace_a_recorded_fetch_output(
    run: RunDir, capsys: Any
) -> None:
    """8.0 "A timeline covers the run" and I14b (ADR-0023 amendment 1: what an earlier call
    fetched stays required). `factcheck.py links --out <a recorded fetch output>` needs no
    key, no network and no claim; it replaces the output's ledger line with an
    `irr.factcheck/1` one, so a fetched picture that no timeline compared stops being
    required and `ORIGIN_TRACED`, `ORIGIN_AI` and `LOCAL_EDIT` of a partial timeline count
    again. Not new in kind: `context.py`, `match.py` and `revsearch.py` take `--out` there
    too (only `fetch.py` refuses)."""
    rel = fetch_with_picture(run)
    assert uncovered_fetch_outputs(run, []) == [rel]
    code, _, _ = cli(factcheck.main, ["links", "--run", str(run.path), "--out", rel], capsys)
    assert code == 4, "factcheck.py replaced a recorded fetch output"
    assert uncovered_fetch_outputs(run, []) == [rel]


def test_a_factcheck_record_cannot_replace_the_board(run: RunDir, capsys: Any) -> None:
    """Section 4 (the board's own outputs) and `context.py`'s rule for the same case: a record
    written over `board.json` destroys the board (no verdict is gained; the run is lost)."""
    before = (run.path / "board.json").read_bytes()
    argv = ["links", "--run", str(run.path), "--out", "board.json"]
    code, _, _ = cli(factcheck.main, argv, capsys)
    assert (run.path / "board.json").read_bytes() == before
    assert code == 4
