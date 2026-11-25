"""Withdrawn evidence items (task M6-15, ADR-0030 section 8, wording R-8) and the board's input
checks of M6-15 (G19 `--family`, G30 a wrong command, B-226 the init record).

EVIDENCE-RULES section 3, "Withdrawn items": a withdrawn item adds no score, satisfies no gate,
is no origin and no corroboration; its tags still count in the conflict check (8.1 step 1), and
a timeline it cites still withholds `AUTHENTIC` (8.3 step 5). It cannot be withdrawn again.
"""

import json
from pathlib import Path

import board
import pytest
from irr_common.board_model import Evidence, GateTag, withdraw_evidence
from irr_common.board_rules import VerdictReport, derive_verdict, rank_targets
from irr_common.board_store import INIT_FILE, INIT_SCHEMA, WITHDRAW_SCHEMA, load_board, save_board
from irr_common.cli import BadInputError, RefusedError
from irr_common.outputs import read_ledger
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import FakeArchive
from tests.adversarial.test_board_m3_06_attacks import (
    SITE_B,
    add,
    make_run,
    support_context,
    timeline,
)
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_board_timeline import START_2026, credited
from tests.test_board_verdict import Item, ev, make_board, tags_of
from tests.test_board_verdict import registry as verdict_registry  # noqa: F401 - autouse
from tests.test_report import (
    cli,
    computed,
    fixed_clock,  # noqa: F401 - autouse fixture
    new_run,
    ok,
)

C = GateTag
AI = "H:ai_generated"
AT = "2026-03-04T05:06:07Z"


def withdrawn(item: Item, why: str = "cited by mistake") -> Item:
    """`item` marked withdrawn (as `board.py evidence withdraw` stores it)."""
    board = make_board([item])
    _, marked = withdraw_evidence(board, item.evidence.id, why, AT)
    return Item(marked, item.file_tags)


def report_of(*items: Item, claims: tuple[str, ...] = ("event",)) -> VerdictReport:
    board = make_board(items, claims)
    return derive_verdict(board, tags_of(board, items))


# --- AC3: no score, no gate, no origin, no corroboration ---------------------------------------


def test_a_withdrawn_item_adds_no_score_and_satisfies_no_gate() -> None:
    item = ev(1, AI, tags=[C.C2PA_AI])
    assert report_of(item).verdict == "AI_GENERATED"
    report = report_of(withdrawn(item))
    assert report.verdict == "UNVERIFIED"
    assert report.integrity == "UNKNOWN"
    assert report.scores[AI] == 0.0
    assert report.deciding_gates == []


def test_rank_leaves_a_withdrawn_item_out() -> None:
    kept, gone = ev(1, AI, strength=5.0), ev(2, AI, strength=20.0, origin="domain:a.com")
    board = make_board([kept, withdrawn(gone)])
    [target] = [t for t in rank_targets(board).targets if t.target == AI]
    assert [g.evidence_ids for g in target.groups] == [["E1"]]


def test_a_withdrawn_item_is_no_origin_for_supported() -> None:
    one = ev(1, "C1", kind="read", strength=10.0, origin="domain:a.com")
    two = ev(2, "C1", kind="read", strength=10.0, origin="domain:b.org")
    assert report_of(one, two).claims["C1"] == "SUPPORTED"
    assert report_of(one, withdrawn(two)).claims["C1"] == "UNVERIFIED"


def test_a_withdrawn_item_corroborates_nothing() -> None:
    """META_AI of the file and a page's quote are two origins (ADR-0029); withdrawn, the quote
    is none."""
    meta = ev(1, AI, strength=10.0, origin="subject", family="metadata", tags=[C.META_AI])
    quote = ev(2, AI, kind="read", strength=3.0, origin="domain:gallery.net")
    assert report_of(meta, quote).verdict == "AI_GENERATED"
    report = report_of(meta, withdrawn(quote))
    assert (report.verdict, report.integrity) == ("UNVERIFIED", "UNKNOWN")


def test_a_withdrawn_contradiction_lowers_nothing() -> None:
    """Withdrawing takes weight away in both directions: a withdrawn contradicting item no
    longer lowers the score either (it is no evidence)."""
    support = ev(1, AI, tags=[C.C2PA_AI])
    against = ev(2, AI, "contradicts", strength=20.0, origin="domain:a.com")
    assert report_of(support, against).verdict == "UNVERIFIED"
    assert report_of(support, withdrawn(against)).verdict == "AI_GENERATED"


# --- AC3: tags still count in the conflict check -------------------------------------------------


@pytest.mark.parametrize("which", ["capture", "ai"])
def test_a_withdrawn_items_tags_still_count_in_the_conflict_check(which: str) -> None:
    capture = ev(1, "H:authentic", tags=[C.C2PA_CAPTURE])
    ai = ev(2, AI, kind="read", strength=10.0, origin="domain:a.com", tags=[C.C2PA_AI])
    items = (withdrawn(capture), ai) if which == "capture" else (capture, withdrawn(ai))
    report = report_of(*items)
    assert report.integrity == "CONFLICT"
    assert report.verdict == "UNVERIFIED"
    assert any(n.startswith("conflict: ") for n in report.notes)


def test_a_withdrawn_near_limit_hold_still_removes_its_origin() -> None:
    """An item carrying NEAR_LIMIT_HOLD supplies no origin (ADR-0029); withdrawing it does not
    give the origin back."""
    watermark = ev(1, AI, strength=10.0, origin="subject", family="watermark",
                   tags=[C.WATERMARK_AI])  # fmt: skip
    origin_ai = ev(2, AI, strength=10.0, origin="domain:gallery.net", family="firstseen",
                   tags=[C.ORIGIN_AI])  # fmt: skip
    hold = ev(3, "H:manipulated", kind="inferred", strength=2.0, origin="domain:gallery.net",
              tags=[C.NEAR_LIMIT_HOLD])  # fmt: skip
    assert report_of(watermark, origin_ai).verdict == "AI_GENERATED"
    assert report_of(watermark, origin_ai, hold).verdict == "UNVERIFIED"
    assert report_of(watermark, origin_ai, withdrawn(hold)).verdict == "UNVERIFIED"


def test_a_withdrawn_signed_ai_edit_still_withholds_authentic() -> None:
    capture = ev(1, "H:authentic", tags=[C.C2PA_CAPTURE])
    context = ev(2, "C1", tags=[C.C2PA_CAPTURE])
    edit = ev(3, "H:manipulated", kind="inferred", strength=2.0, tags=[C.C2PA_AI_EDIT])
    assert report_of(capture, context, claims=("time",)).verdict == "AUTHENTIC"
    report = report_of(capture, context, withdrawn(edit), claims=("time",))
    assert report.verdict == "UNVERIFIED"
    assert any("C2PA_AI_EDIT" in n for n in report.notes)


def test_a_timeline_a_withdrawn_item_cites_still_withholds_authentic(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """8.3 step 5 (B-100): the earlier copy of a timeline cited only by a withdrawn item still
    withholds AUTHENTIC: withdrawing never hides an earlier copy."""
    run = make_run(tmp_path, media.camera, [("time", START_2026), ("time", None)])
    _, rel, _ = timeline(run, [credited(media)], FakeArchive(), {"a.jpg": "20260301100000"})
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1", "C2")
    assert run_verdict(run).verdict == "AUTHENTIC"
    _, other, _ = timeline(run, [("b.jpg", media.resized, SITE_B, [])], FakeArchive(),
                           {"b.jpg": "20200101000000"})  # fmt: skip
    item = add(run, target="H:manipulated", kind="inferred", family=None, strength=2.0,
               file=other, pointer="/result/candidates/0")  # fmt: skip
    before = run_verdict(run)
    current = load_board(run)
    updated, _ = withdraw_evidence(current, item.id, "cited the wrong record", AT)
    save_board(run, updated, expected_revision=current.revision)
    after = run_verdict(run)
    assert before.verdict == after.verdict == "UNVERIFIED"
    assert any(other in n and "cite it against C1" in n for n in after.notes), after.notes


# --- AC3: refusals --------------------------------------------------------------------------------


def test_withdraw_refuses_an_unknown_id_a_second_withdrawal_and_an_empty_reason() -> None:
    board = make_board([ev(1, AI)])
    with pytest.raises(BadInputError, match="no evidence item E2"):
        withdraw_evidence(board, "E2", "wrong", AT)
    updated, item = withdraw_evidence(board, "E1", "wrong", AT)
    assert item.withdrawn is not None
    assert item.withdrawn.why == "wrong"
    assert item.model_dump(exclude={"withdrawn"}) == board.evidence[0].model_dump(
        exclude={"withdrawn"}
    )
    with pytest.raises(BadInputError, match="already withdrawn"):
        withdraw_evidence(updated, "E1", "again", AT)
    for blank in ("", "   ", "​"):
        with pytest.raises(BadInputError, match="--why"):
            withdraw_evidence(board, "E1", blank, AT)


def test_a_withdrawn_item_round_trips_through_the_model() -> None:
    _, item = withdraw_evidence(make_board([ev(1, AI)]), "E1", "wrong", AT)
    again = Evidence.model_validate(item.model_dump(mode="json"))
    assert again == item
    with pytest.raises(ValueError, match="at"):
        Evidence.model_validate(
            {**item.model_dump(mode="json"), "withdrawn": {"at": "x", "why": "w"}}
        )


# --- AC3 through the CLI: board.json, the ledger, show, re-verify ------------------------------


def withdraw(
    run: RunDir, capsys: pytest.CaptureFixture[str], eid: str, why: str
) -> tuple[int, str]:
    code, out, err = cli(board.main, ["evidence", "withdraw", "--run", str(run.path), "--id", eid,
                                      "--why", why], capsys)  # fmt: skip
    return code, out + err


def test_cli_withdraw_marks_the_item_records_it_and_re_verifies(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    first = json.loads(ok(board.main, ["verdict", "--run", str(run.path), "--json"], capsys))
    assert first["result"]["verdict"] == "OUT_OF_CONTEXT"
    code, out = withdraw(run, capsys, "E1", " ")
    assert code == 2
    assert "--why" in out
    code, out = withdraw(run, capsys, "E1", "The copy is of another picture.")
    assert code == 0, out
    assert "E1 withdrawn" in out
    stored = json.loads((run.path / "board.json").read_text("utf-8"))["result"]["evidence"][0]
    assert stored["withdrawn"] == {"at": "2026-03-04T05:06:07Z",
                                   "why": "The copy is of another picture."}  # fmt: skip
    [record] = [r for r in read_ledger(run) if r.schema_ == WITHDRAW_SCHEMA]
    assert record.path == "board/withdraw-E1.json"
    doc = json.loads((run.path / record.path).read_text("utf-8"))
    assert doc["result"]["evidence_id"] == "E1"
    assert doc["result"]["board_revision"] == load_board(run).revision
    shown = ok(board.main, ["show", "--run", str(run.path)], capsys)
    assert "E1 contradicts C1" in shown
    assert "WITHDRAWN 2026-03-04T05:06:07Z" in shown
    second = json.loads(ok(board.main, ["verdict", "--run", str(run.path), "--json"], capsys))
    assert second["result"]["verdict"] == "UNVERIFIED"
    third = json.loads(ok(board.main, ["verdict", "--run", str(run.path), "--json"], capsys))
    assert third["result"] == second["result"]  # a board with a withdrawn item re-verifies
    code, out = withdraw(run, capsys, "E1", "Again.")
    assert code == 2
    assert "already withdrawn" in out
    code, out = withdraw(run, capsys, "E9", "No such item.")
    assert code == 2
    assert "no evidence item E9" in out


# --- B-226: the init record --------------------------------------------------------------------


def test_init_records_the_settings_in_the_ledger(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "time", mode="noted")
    [record] = [r for r in read_ledger(run) if r.schema_ == INIT_SCHEMA]
    assert (record.path, record.tool) == (INIT_FILE, "board")
    doc = json.loads((run.path / INIT_FILE).read_text("utf-8"))
    assert doc["result"]["settings"]["report"] == {"source": "run", "value": "noted"}
    assert doc["result"]["mode"] == "media"


def test_no_other_script_writes_under_board(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:

    run = new_run(tmp_path, capsys, "time")
    with pytest.raises(RefusedError, match="under board/"):
        run.check_replace(run.path / "board" / "x.json", "irr.intake/1")


# --- AC1: G19 family, G30 command hints --------------------------------------------------------


@pytest.mark.parametrize("family", ["irr-runs/run/match", "factcheck", "exif"])
def test_an_unknown_family_is_refused_naming_the_known_ones(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], family: str
) -> None:
    run = new_run(tmp_path, capsys, "time")
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction",
            "supports", "--kind", "read", "--strength", "4", "--file", "pages/abc.txt",
            "--quote", "the photo was taken on 1 March 2026", "--origin", "domain:example.com",
            "--why", "The page dates it.", "--family", family]  # fmt: skip
    code, _, err = cli(board.main, argv, capsys)
    assert code == 2
    assert "family" in err
    if "/" not in family:  # a path fails the spelling rule before the list
        assert "known families: c2pa, copy-move" in err
        assert "ai-detector:<name>" in err
    assert load_board(run).evidence == []


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (["intake.py", "--file", "x"], "intake.py is a script of its own"),
        (["intake", "--help"], "intake.py is a script of its own"),
        (["revsearch.py"], "revsearch.py is a script of its own"),
        (["shwo", "--run", "x"], "did you mean board.py show?"),
        (["evidence", "withdrw", "--run", "x"], "did you mean board.py evidence withdraw?"),
        (["evidence", "remove", "--run", "x"], "board.py evidence takes add, withdraw"),
    ],
)
def test_a_wrong_command_is_refused_with_a_hint(
    capsys: pytest.CaptureFixture[str], argv: list[str], expected: str
) -> None:
    code, out, err = cli(board.main, argv, capsys)
    assert code == 2
    assert expected in err
    assert out == ""


def test_the_command_hint_names_how_to_run_the_script(capsys: pytest.CaptureFixture[str]) -> None:
    _, _, err = cli(board.main, ["intake.py"], capsys)
    assert "uv run ${CLAUDE_SKILL_DIR}/scripts/intake.py" in err
