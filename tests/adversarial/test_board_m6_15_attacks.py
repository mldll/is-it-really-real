"""Adversarial tests for task M6-15: `board.py evidence withdraw` (ADR-0030 section 8, wording
R-8, EVIDENCE-RULES section 3 "Withdrawn items") and `report.py`'s record checks (B-226).

The rules under attack:

- A withdrawn item adds no score, satisfies no gate, is no origin and no corroboration.
- Its tags still count in the conflict check (8.1 step 1), and a timeline it cites still
  withholds `AUTHENTIC` (8.3 step 5): withdrawing never hides a conflict or an earlier copy.
  The task's decisions extend "only withholds or lowers" to `NEAR_LIMIT_HOLD`, a shown
  `C2PA_AI_EDIT` and a predicate error on a withdrawn item.
- A withdrawn item cannot be withdrawn again or superseded: a withdrawal is final.
- `report.py` refuses (exit 1) a board whose settings differ from `board/init.json`, or whose
  withdrawals differ from the recorded `board/withdraw-E<n>.json` (the task's decisions: "a
  hand edit that un-withdraws an item, changes the reason or withdraws by hand is exit 1").

A failing test is an attack the rules forbid but the code allows; every other test is an
attack that failed ("Holds.").
"""

import json
import random
from pathlib import Path

import board
import pytest
import report
from irr_common.board_gates import register_gate
from irr_common.board_model import GateTag
from irr_common.board_rules import RunFacts, UncitedTag, derive_verdict
from irr_common.board_store import WITHDRAW_SCHEMA, load_board
from irr_common.envelope import read_envelope
from irr_common.outputs import read_ledger
from irr_common.report_model import ReportResult
from irr_common.rundir import RunDir

from tests.test_board_verdict import ev, make_board, tags_of
from tests.test_board_verdict import registry as verdict_registry  # noqa: F401 - autouse
from tests.test_board_withdraw import withdrawn
from tests.test_report import (
    REPORT_JSON,
    TEST_SCHEMA,
    cli,
    computed,
    fixed_clock,  # noqa: F401 - autouse fixture
    make_report,
    new_run,
    raises_on_meta_ai,
    verdict,
)

C = GateTag
AI = "H:ai_generated"


def withdraw_cli(run: RunDir, capsys: pytest.CaptureFixture[str], eid: str, why: str) -> int:
    code, _, _ = cli(board.main, ["evidence", "withdraw", "--run", str(run.path), "--id", eid,
                                  "--why", why], capsys)  # fmt: skip
    return code


def report_code(run: RunDir, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code, _, err = cli(report.main, ["--run", str(run.path), "--search-skipped", "declined"],
                       capsys)  # fmt: skip
    return code, err


def edit_board(run: RunDir, eid: str, withdrawn_value: object) -> None:
    """Hand-edit board.json: set item `eid`'s `withdrawn` field."""
    path = run.path / "board.json"
    doc = json.loads(path.read_text("utf-8"))
    [item] = [e for e in doc["result"]["evidence"] if e["id"] == eid]
    item["withdrawn"] = withdrawn_value
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", "utf-8")


# --- Broken: a withdrawal replaced through a hand edit and the CLI ------------------------------


def test_a_withdrawal_cannot_be_replaced_by_un_withdrawing_by_hand_and_withdrawing_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """EVIDENCE-RULES section 3: "A withdrawn item cannot be withdrawn again or superseded";
    the task's decisions: a hand edit that changes a withdrawal's reason makes `report.py` exit
    1. Attack: withdraw E2, delete its `withdrawn` field by hand, run `board.py evidence
    withdraw` on E2 again with another reason. `withdraw_evidence` only reads board.json, so the
    second withdrawal passes and overwrites `board/withdraw-E2.json`; `check_board_records`
    compares only the latest ledger line of each path, so the report renders E2 with the new
    reason although the ledger shows two withdrawals of one item. Either the second withdrawal
    (an earlier record for E2 is in the ledger) or the report must refuse."""
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    computed(run, capsys, ["EARLIER_COPY"], strength=10, origin="domain:b-site.org")
    assert withdraw_cli(run, capsys, "E2", "Cited the wrong copy.") == 0
    edit_board(run, "E2", None)
    second = withdraw_cli(run, capsys, "E2", "A reason written later.")
    records = [r for r in read_ledger(run) if r.schema_ == WITHDRAW_SCHEMA]
    if second != 0:
        return  # the CLI refused the repeated withdrawal: the attack failed
    assert len(records) == 2  # the ledger holds both withdrawals of E2
    verdict(run, capsys)
    code, err = report_code(run, capsys)
    assert code == 1, (
        "report.py rendered E2 with a replaced withdrawal reason; the ledger records "
        f"{len(records)} withdrawals of E2"
    )
    assert "E2" in err


# --- Broken: the report misstates what a withdrawn item's tags still do ---------------------------


def test_the_report_does_not_say_a_withdrawn_ai_edit_counts_for_the_conflict_check_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0030 section 8 as the task implements it: a shown `C2PA_AI_EDIT` on a withdrawn item
    still withholds `AUTHENTIC` (ADR-0028 Q3 (b) 3), and the verdict's `missing:` note says so.
    `report.py` repeats what the board says and adds nothing (its module docstring). Attack:
    a withdrawn item whose cited file shows `C2PA_AI_EDIT` (no conflict tag at all). Section 6
    of the report marks that tag "the item is withdrawn; its tags count for the conflict check
    only" (`report_text.WITHDRAWN_TAG`), while the verdict above it rests on that very tag:
    the report contradicts the board's own note about the item."""
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["C2PA_CAPTURE"], target="H:authentic", direction="supports")
    computed(run, capsys, ["C2PA_CAPTURE"], target="C1", direction="supports")
    computed(run, capsys, ["C2PA_AI_EDIT"], target="H:manipulated", direction="supports",
             strength=2)  # fmt: skip
    assert withdraw_cli(run, capsys, "E3", "Cited the wrong record.") == 0
    result = verdict(run, capsys)
    assert result["verdict"] == "UNVERIFIED"  # the withdrawn edit still withholds AUTHENTIC
    assert any("C2PA_AI_EDIT" in n and "E3" in n for n in result["notes"])
    make_report(run, capsys)
    doc = read_envelope(run.path / REPORT_JSON, ReportResult)
    [row] = [e for e in doc.result.evidence if e.id == "E3"]
    [tag] = [t for t in row.tags if t.tag == "C2PA_AI_EDIT"]
    assert tag.reason is not None
    assert "conflict check only" not in tag.reason, (
        f"the report says {tag.reason!r} for a tag that withholds AUTHENTIC and is no conflict tag"
    )


# --- Holds: withdrawing never hides a conflict -------------------------------------------------


def test_a_conflict_pair_of_two_withdrawn_items_still_conflicts() -> None:
    """Holds. Both sides of a conflict pair withdrawn: the conflict check reads every item."""
    capture = ev(1, "H:authentic", tags=[C.C2PA_CAPTURE])
    ai = ev(2, AI, kind="read", strength=10.0, origin="domain:a.com", tags=[C.META_AI])
    traced = ev(3, "C1", tags=[C.C2PA_CAPTURE])
    items = (withdrawn(capture), withdrawn(ai), traced)
    board_ = make_board(items, ("time",))
    out = derive_verdict(board_, tags_of(board_, items))
    assert (out.verdict, out.integrity) == ("UNVERIFIED", "CONFLICT")


def test_a_withdrawn_capture_still_pairs_with_an_uncited_ai_tag() -> None:
    """Holds. ADR-0025 section 7: an uncited `ORIGIN_AI` of a latest timeline pairs with a
    capture-side tag shown by a withdrawn item."""
    capture = ev(1, "H:authentic", tags=[C.C2PA_CAPTURE])
    context = ev(2, "C1", tags=[C.C2PA_CAPTURE])
    items = (withdrawn(capture), context)
    board_ = make_board(items, ("time",))
    facts = RunFacts(
        uncited_tags=(UncitedTag(file="out/t.json", pointer="/result/earliest", tag=C.ORIGIN_AI),)
    )
    out = derive_verdict(board_, tags_of(board_, items), facts=facts)
    assert out.integrity == "CONFLICT"
    assert out.verdict == "UNVERIFIED"


def test_withdrawing_a_capture_that_conflicts_leaves_the_verdict_unverified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds (CLI). A capture item E1 against an AI item E2: withdrawing either keeps the
    conflict; withdrawing E1 does not turn E2's AI tag into a decided verdict."""
    run = new_run(tmp_path, capsys, "event")
    computed(run, capsys, ["C2PA_CAPTURE"], target="H:authentic", direction="supports")
    computed(run, capsys, ["C2PA_AI"], target=AI, direction="supports")
    assert verdict(run, capsys)["integrity"] == "CONFLICT"
    assert withdraw_cli(run, capsys, "E1", "Cited the wrong file.") == 0
    after = verdict(run, capsys)
    assert (after["verdict"], after["integrity"]) == ("UNVERIFIED", "CONFLICT")


# --- Holds: a predicate error or a check violation on a withdrawn item -----------------------


def test_a_predicate_error_on_a_withdrawn_item_still_holds_the_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. 8.3 step 0: E2's tags are unknown (its predicate raises); withdrawing E2 does not
    release the AI_GENERATED that E1 alone would give: an unknown tag of a withdrawn item could
    still be a conflict tag."""
    run = new_run(tmp_path, capsys, "event")
    computed(run, capsys, ["C2PA_AI"], target=AI, direction="supports")
    assert verdict(run, capsys)["verdict"] == "AI_GENERATED"
    register_gate(TEST_SCHEMA, raises_on_meta_ai)
    computed(run, capsys, ["META_AI"], target=AI, direction="supports", strength=5)
    assert verdict(run, capsys)["verdict"] == "UNVERIFIED"
    assert withdraw_cli(run, capsys, "E2", "Its record is broken.") == 0
    after = verdict(run, capsys)
    assert (after["verdict"], after["confidence"]) == ("UNVERIFIED", "none")
    assert any(n.startswith("predicate error: E2") for n in after["notes"])


def test_withdrawing_an_item_does_not_hide_its_changed_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. A withdrawn item is still checked: its cited file changed since it was added is a
    violation, and `board.py verdict` writes nothing (exit 1)."""
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    computed(run, capsys, ["C2PA_CAPTURE"], target="H:authentic", direction="supports")
    assert withdraw_cli(run, capsys, "E2", "Not this record.") == 0
    target = run.path / "out" / "e2.json"
    target.chmod(0o644)
    target.write_text(target.read_text("utf-8").replace("C2PA_CAPTURE", "C2PA_AI"), "utf-8")
    code, _, _ = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 1


# --- Holds: no origin, no corroboration, no confidence ----------------------------------------


def test_a_withdrawn_second_origin_gives_no_high_confidence() -> None:
    """Holds. 8.4: `high` needs two canonical origins among the deciding items and a ratio of at
    least 100; a withdrawn item supplies neither."""
    one = ev(1, "C1", "contradicts", tags=[C.EARLIER_COPY], origin="domain:a-site.com")
    two = ev(2, "C1", "contradicts", strength=10.0, tags=[C.EARLIER_COPY],
             origin="domain:b-site.org")  # fmt: skip
    board_ = make_board((one, two), ("time",))
    assert derive_verdict(board_, tags_of(board_, (one, two))).confidence == "high"
    items = (one, withdrawn(two))
    board_ = make_board(items, ("time",))
    out = derive_verdict(board_, tags_of(board_, items))
    assert (out.verdict, out.confidence) == ("OUT_OF_CONTEXT", "medium")


def test_a_withdrawn_items_origin_does_not_corroborate_through_a_merge() -> None:
    """Holds. A withdrawn outside item merged with nothing, and an active `subject` item with
    `META_AI`: the withdrawn origin is no second origin, also when a merge names it."""
    meta = ev(1, AI, strength=10.0, origin="subject", family="metadata", tags=[C.META_AI])
    quote = ev(2, AI, kind="read", strength=3.0, origin="domain:gallery.net")
    mirror = ev(3, AI, kind="read", strength=3.0, origin="domain:mirror.org")
    items = (meta, withdrawn(quote), mirror)
    board_ = make_board(items, merges=[("domain:gallery.net", "domain:mirror.org")])
    out = derive_verdict(board_, tags_of(board_, items))
    # The mirror's canonical origin is gallery.net (merged): still one outside origin, which
    # with `subject` is two; the withdrawn quote adds nothing beyond it.
    assert out.verdict == "AI_GENERATED"
    items = (meta, withdrawn(quote), withdrawn(mirror))
    board_ = make_board(items, merges=[("domain:gallery.net", "domain:mirror.org")])
    out = derive_verdict(board_, tags_of(board_, items))
    assert (out.verdict, out.integrity) == ("UNVERIFIED", "UNKNOWN")


def test_a_withdrawn_near_limit_hold_of_a_merged_origin_still_removes_it() -> None:
    """Holds. 8.1 step 2: a withdrawn `NEAR_LIMIT_HOLD` item whose origin is merged into the
    `ORIGIN_AI` item's origin still removes that canonical origin."""
    watermark = ev(1, AI, strength=10.0, origin="subject", family="watermark",
                   tags=[C.WATERMARK_AI])  # fmt: skip
    origin_ai = ev(2, AI, strength=10.0, origin="domain:gallery.net", family="firstseen",
                   tags=[C.ORIGIN_AI])  # fmt: skip
    hold = ev(3, "H:manipulated", kind="inferred", strength=2.0, origin="domain:mirror.org",
              tags=[C.NEAR_LIMIT_HOLD])  # fmt: skip
    items = (watermark, origin_ai, withdrawn(hold))
    board_ = make_board(items, merges=[("domain:gallery.net", "domain:mirror.org")])
    assert derive_verdict(board_, tags_of(board_, items)).verdict == "UNVERIFIED"


# --- Holds: order, re-verification and the current-verdict check ------------------------------


def test_the_verdict_of_a_board_with_withdrawn_items_does_not_depend_on_order() -> None:
    """Holds. The same board with its evidence list shuffled gives the same report."""
    items = [
        ev(1, "H:authentic", tags=[C.ORIGIN_TRACED], origin="domain:agency.com"),
        withdrawn(ev(2, AI, kind="read", strength=10.0, origin="domain:a.com", tags=[C.META_AI])),
        ev(3, "C1", kind="read", strength=10.0, origin="domain:b.org"),
        withdrawn(ev(4, "C1", kind="read", strength=10.0, origin="domain:c.net")),
        ev(5, "C1", "contradicts", strength=3.0, origin="domain:d.info"),
    ]
    first = make_board(items, ("time",))
    expected = derive_verdict(first, tags_of(first, items))
    rng = random.Random(15)
    for _ in range(5):
        shuffled = items[:]
        rng.shuffle(shuffled)
        board_ = make_board(shuffled, ("time",))
        assert derive_verdict(board_, tags_of(board_, shuffled)) == expected


def test_report_refuses_a_verdict_older_than_the_withdrawal_and_renders_after_re_verify(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. A withdrawal raises the revision: the verdict written before it is stale (exit 1,
    nothing written); after `board.py verdict` the board re-verifies to the same verdict and
    the report renders it."""
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    computed(run, capsys, ["EARLIER_COPY"], strength=10, origin="domain:b-site.org")
    assert verdict(run, capsys)["confidence"] == "high"
    assert withdraw_cli(run, capsys, "E2", "Cited the wrong copy.") == 0
    code, err = report_code(run, capsys)
    assert code == 1
    assert "run board.py verdict first" in err
    assert not (run.path / REPORT_JSON).exists()
    first = verdict(run, capsys)
    again = verdict(run, capsys)
    assert first == again
    assert (first["verdict"], first["confidence"]) == ("OUT_OF_CONTEXT", "medium")
    doc, _, _ = make_report(run, capsys)
    assert (doc.result.verdict.verdict, doc.result.verdict.confidence) == (
        "OUT_OF_CONTEXT",
        "medium",
    )


def test_a_withdrawal_record_of_another_item_does_not_vouch_for_a_hand_withdrawal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. E1 withdrawn through the CLI; E2 withdrawn by hand with E1's exact time and
    reason: no record names E2, so `verdict` refuses (`WITHDRAWAL_UNRECORDED`, ADR-0032 Q11)
    and the report refuses."""
    run = new_run(tmp_path, capsys, "time")
    computed(run, capsys, ["EARLIER_COPY"], origin="domain:a-site.com")
    computed(run, capsys, ["EARLIER_COPY"], strength=10, origin="domain:b-site.org")
    assert withdraw_cli(run, capsys, "E1", "Cited the wrong copy.") == 0
    stored = load_board(run).evidence[0].withdrawn
    assert stored is not None
    edit_board(run, "E2", stored.model_dump(mode="json"))
    code, out, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 1
    assert "WITHDRAWAL_UNRECORDED" in out + err
    assert "E2" in out + err
    code, err = report_code(run, capsys)
    assert code == 1


def test_init_cannot_re_record_the_settings_of_an_existing_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Holds. B-226: `board.py init` refuses a run directory that is not empty, so the init
    record of a run cannot be rewritten to match hand-edited settings."""
    run = new_run(tmp_path, capsys, "time", mode="strict")
    (run.path / "board.json").rename(tmp_path / "saved-board.json")
    subject = tmp_path / "src" / "subject.jpg"
    code, _, err = cli(board.main, ["init", "--run", str(run.path), "--subject", str(subject),
                                    "--context", "Flood", "--report", "agent"], capsys)  # fmt: skip
    assert code == 2
    assert "not empty" in err
