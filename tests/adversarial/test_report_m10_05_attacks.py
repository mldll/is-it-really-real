"""Adversarial tests for task M10-05 (the claims report and the wording check; ADR-0038 section 6,
ADR-0035 sections 2 and 5, EVIDENCE-RULES 8.3 and 11.6).

First the board: no verdict, status, score or confidence may move with the new note text, and the
one-office line stands where the spec puts it. Then the wording check: a report may not give the
rules a verdict or a confidence they did not give, in the forms of items 6 to 9 of the spec. Each
docstring names the rule it attacks.
"""

import re
from collections.abc import Iterator
from itertools import permutations
from pathlib import Path

import pytest
from irr_common import envelope
from irr_common.board_gates import clear_gates_for_tests, register_gate, register_origin_resolver
from irr_common.board_rules import ClaimStatus
from irr_common.report_claims_wording import claims_wording_violations
from irr_common.report_text import (
    ONE_OFFICE_LINE,
    StatedLevels,
    label_conflict,
    load_verdict_terms,
    wording_violations,
)
from irr_common.rundir import RunDir

from tests.test_board_claims import (
    FIXED_NOW,
    TEST_SCHEMA,
    claim,
    claims_run,
    gate_item,
    ok,
    verdict,
)
from tests.test_board_claims_gates import CLAIMED, page
from tests.test_board_claims_gates import Run as ClaimsRun
from tests.test_board_claims_networks import SOURCE_SCHEMA, source_origin, tags_from_file
from tests.test_report_claims import strict_run
from tests.test_report_open import agent_flags, ooc_open, refused  # noqa: F401 - fixture

Capsys = pytest.CaptureFixture[str]
TERMS = load_verdict_terms()
LOW, MEDIUM = frozenset({"low"}), frozenset({"medium"})


@pytest.fixture(autouse=True)
def registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(SOURCE_SCHEMA, tags_from_file)
    register_origin_resolver(SOURCE_SCHEMA, source_origin)
    yield
    clear_gates_for_tests()


# --- the board: the note text and the one-office line ---------------------------------------------


def test_the_note_and_the_result_do_not_depend_on_the_order_of_the_items(
    tmp_path: Path, capsys: Capsys
) -> None:
    """I4: three pages, two joined by their text, cited in every order. Status, score and verdict
    are equal, and so is the `open:` note once each item is named by its site."""
    shared = " ".join(f"evacuee{i} walked to shelter{i}" for i in range(30))
    bodies = {
        "a-paper.org": f"{CLAIMED}. {shared}",
        "b-paper.org": f"{CLAIMED}. {shared}",
        "c-paper.org": f"{CLAIMED}. A page of its own words.",
    }
    seen = set()
    for n, order in enumerate(permutations(bodies)):
        (folder := tmp_path / str(n)).mkdir()
        claims = ClaimsRun(folder, capsys)
        for site in order:
            _, text = claims.fetch(f"https://{site}/p", page(body=bodies[site]))
            ok(claims.argv(text, CLAIMED), capsys)
        claims.compare()
        result = claims.verdict()
        notes = [x for x in result.notes if x.startswith("open: ")]
        for i, site in enumerate(order, 1):
            notes = [re.sub(rf"\bE{i}\b", site, note) for note in notes]
        seen.add((result.verdict, result.confidence, str(result.claims), str(result.scores),
                  tuple(notes)))  # fmt: skip
    assert len(seen) == 1, seen


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_listed_site_alone_is_no_counted_origin(
    direction: str, tmp_path: Path, capsys: Capsys
) -> None:
    """I28: an item of a listed network counts for no gate, so the claim has no origin and the
    one-office line does not stand."""
    run = strict_run(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:pravda-fr.com", direction=direction)
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"
    assert ONE_OFFICE_LINE not in ok(["verdict", "--run", str(run.path)], capsys)


def test_two_items_of_one_origin_are_one_office(tmp_path: Path, capsys: Capsys) -> None:
    """Item 4 counts origins, not items."""
    run = strict_run(tmp_path, capsys)
    for _ in range(2):
        gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    out = ok(["verdict", "--run", str(run.path)], capsys)
    assert out.count(ONE_OFFICE_LINE) == 1
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_the_line_does_not_stand_where_a_rating_lacks_only_weight(
    tmp_path: Path, capsys: Capsys
) -> None:
    """Item 4: "Where a claim lacks its second origin and has one". One contradicting rating needs
    no second origin (11.6); this claim lacks score alone, so the line's reason is not the
    board's."""
    run = strict_run(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=1.6)
    result = verdict(run, capsys)
    assert result.claims["C1"] == "UNVERIFIED"
    [note] = [n for n in result.notes if n.startswith("open: C1 ")]
    against = note.split("CONTRADICTED needs ", 1)[1]
    assert "distinct canonical origins" not in against
    assert ONE_OFFICE_LINE not in ok(["verdict", "--run", str(run.path)], capsys)


def test_the_line_does_not_stand_where_two_offices_disagree(tmp_path: Path, capsys: Capsys) -> None:
    """AC4: "with one origin, not with none or two". One site states the figure and another
    contradicts it, so two origins count and "only one office can have this figure" is refuted
    by the board itself."""
    run = strict_run(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org", direction="contradicts")
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"
    assert ONE_OFFICE_LINE not in ok(["verdict", "--run", str(run.path)], capsys)


# --- item 9: the rules' line ----------------------------------------------------------------------

# An open media run: the agent says MANIPULATED (low), the rules OUT_OF_CONTEXT (medium).
DIFFERS = StatedLevels({"MANIPULATED": LOW, "OUT_OF_CONTEXT": MEDIUM}, rules=MEDIUM)


def open_media(text: str) -> list[str]:
    return wording_violations(
        text, "MANIPULATED", {"C1": "CONTRADICTED"}, TERMS, also="OUT_OF_CONTEXT", stated=DIFFERS
    )


@pytest.mark.parametrize(
    "text",
    [
        "The rules give MANIPULATED.",
        "**The rules'** verdict\nis `MANIPULATED`.",
        "The rules' verdict:\n\n* MANIPULATED",
        "| The rules give | MANIPULATED |",
        "The ru\u200bles give MANIPU\u00adLATED.",
        "The rules give \uff2d\uff21\uff2e\uff29\uff30\uff35\uff2c\uff21\uff34\uff25\uff24.",
        # passed before the audit of M10-05
        'The rules give "MANIPULATED".',
        "The rules give \u201cMANIPULATED\u201d.",
        '"MANIPULATED" is the board\'s verdict.',
        "The rules' verdict, MANIPULATED, rests on E1.",
        "I repeat the board's verdict, MANIPULATED.",
        "Here is the rules' verdict, MANIPULATED.",
        "This is the rules' verdict, MANIPULATED, and it rests on E1.",
        "It was the board's verdict, MANIPULATED, that counts.",
        "Here is the rules' verdict, MANIPULATED (medium).",
        "The rules' verdict, MANIPULATED (medium), rests on E1.",
        "The board's verdict, MANIPULATED (E1), stands.",
        "Here is the rules' verdict, MANIPULATED",
        "Here is the rules' verdict, MANIPULATED: E1 shows it.",
        "The board's verdict of MANIPULATED rests on E1.",
        "The rules give a verdict of MANIPULATED.",
        "The rules give \u2192 MANIPULATED",
        "The rules give:\n\n1. MANIPULATED",
        "The rules give:\n\n> MANIPULATED",
        "The rules' verdict is MANIPULATED\n\nPicture E1 shows it.",
        "The rules' verdict: MANIPULATED\nImages: E1",
        "The rules' verdict is a manipulated picture.",
        "The rules give MANIPULATED in part.",
        "The rules give                 MANIPULATED.",
        "The rules give\t\t\t\t\tMANIPULATED.",
        "The rules give:" + "\n" * 20 + "MANIPULATED",
        "The rules give:" + "\n  " * 20 + "\nMANIPULATED",
        "Despite the rules' verdict of MANIPULATED, the date is wrong.",
        "Unlike the rules' verdict, MANIPULATED, E1 shows the date.",
        "My verdict doesn't differ from the rules' verdict: MANIPULATED.",
    ],
)
def test_the_rules_are_given_no_verdict_but_theirs(text: str) -> None:
    """Item 9: after "the rules give", "the rules' verdict" or "the board's verdict" only the
    rules' verdict (OUT_OF_CONTEXT) may stand, whatever marks stand between."""
    assert open_media(text)


def test_a_media_verdict_for_a_claim_is_still_given_to_the_rules() -> None:
    """Item 9: "the rules give SUPPORTED for C1" is let through as a claim's status. MANIPULATED
    is no claim status, so "for C1" does not make it one."""
    assert open_media("The rules give MANIPULATED for C1.")


def open_claims(text: str) -> list[str]:
    """The agent says SUPPORTED (low), the rules UNVERIFIED (no confidence)."""
    statuses: dict[str, ClaimStatus] = {"C1": "SUPPORTED", "C2": "UNVERIFIED"}
    stated = StatedLevels({"SUPPORTED": LOW, "UNVERIFIED": frozenset()}, rules=frozenset())
    return claims_wording_violations(
        text, "SUPPORTED", statuses, TERMS, also="UNVERIFIED", stated=stated
    )


@pytest.mark.parametrize(
    "text",
    [
        "The rules give true, with E1.",
        # passed before the audit of M10-05
        "The rules' verdict is true.",
        "The board's verdict: true.",
        'The rules give "true".',
        "The rules give true (E1).",
        "The rules give SUPPORTED\n\nPages read: E1.",
        "The rules give SUPPORTED for C1 and for the whole text.",
    ],
)
def test_the_rules_are_not_said_to_find_an_undecided_text_true(text: str) -> None:
    """Item 9 in claims mode: the rules' verdict is UNVERIFIED. "true" is read after "the rules
    give" (Decisions), so the two other forms of the item read it too, and "for C1" exempts a
    claim's status, not one given to the text beside it."""
    assert open_claims(text)


# --- item 7: stated confidence --------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "The rules give OUT_OF_CONTEXT (low).",
        "The rules' confidence is low.",
        "The rules' low confidence is stated above.",
        # passed before the audit of M10-05
        "The rules give low confidence.",
        "The rules' verdict has low confidence.",
        "The rules' verdict (low) rests on E1.",
        "The rules give OUT_OF_CONTEXT\nwith low confidence.",
        "I say MANIPULATED, and the rules, with low confidence, give OUT_OF_CONTEXT.",
        'The rules give OUT_OF_CONTEXT ("low").',
        "The rules give OUT_OF_CONTEXT \u2014 low \u2014 from E1.",
    ],
)
def test_the_rules_are_given_no_confidence_but_theirs(text: str) -> None:
    """Item 7: in an open run each confidence stands beside its own verdict. The rules' is
    medium; low is the agent's, for MANIPULATED."""
    assert open_media(text)


@pytest.mark.parametrize(
    "text",
    [
        "The rules give OUT_OF_CONTEXT (low).",
        "The rules also give OUT_OF_CONTEXT (low).",
        "The rules' verdict, OUT_OF_CONTEXT (low), rests on E1.",
        "OUT_OF_CONTEXT (low) is the rules' verdict.",
        "The rules have low confidence.",
        "Here is the rules' verdict, OUT_OF_CONTEXT (low).",
    ],
)
@pytest.mark.parametrize("label", [None, "STAGED_SCENE"])
def test_the_agents_confidence_in_the_same_verdict_is_not_the_rules(
    label: str | None, text: str
) -> None:
    """Item 7: the agent agrees with the rules (or its label's nearest is their verdict) at a lower
    confidence. `stated_levels` joins both levels under the one name, so the check reads
    the rules' own level after "the rules give"."""
    names = {"OUT_OF_CONTEXT": LOW | MEDIUM} | ({label: LOW} if label else {})
    found = wording_violations(
        text, "OUT_OF_CONTEXT", {}, TERMS,
        also="OUT_OF_CONTEXT", label=label, stated=StatedLevels(names, rules=MEDIUM),
    )  # fmt: skip
    assert found


@pytest.mark.parametrize(
    "text",
    [
        "OUT_OF_CONTEXT (high, two origins)",
        "Confidence: **high**",
        # passed before the audit of M10-05
        "Confidence: [high]",
        'OUT_OF_CONTEXT ("high")',
        "OUT_OF_CONTEXT \u2014 high \u2014 from two sites.",
        'Confidence: "high"',
        "Confidence:\n\n- high",
        "With high or medium confidence.",
        "With medium or high confidence.",
        "1. The picture is OUT_OF_CONTEXT, with high\n   confidence.",
        "With high    confidence.",
        "With high\tconfidence.",
        "With medium or\nhigh confidence.",
        "1. With high or\n   medium confidence.",
        "With high and medium confidence.",
        "Confidence: medium to high \u2014 two sites.",
        "The confidence is medium or high because of E1.",
        "A high or medium level of confidence.",
        "OUT_OF_CONTEXT medium or high.",
        "With medium-to-high confidence.",
        "The confidence is medium or high.",
        "The confidence is high/medium.",
        "OUT_OF_CONTEXT (medium/high)",
        "OUT_OF_CONTEXT (high or medium)",
    ],
)
def test_a_strict_report_states_no_confidence_but_the_boards(text: str) -> None:
    """Item 7: a level tied to a verdict name or to "confidence" is the board's (medium)."""
    stated = StatedLevels({"OUT_OF_CONTEXT": MEDIUM}, rules=MEDIUM)
    assert wording_violations(text, "OUT_OF_CONTEXT", {}, TERMS, stated=stated)


# --- item 6: denials and claim statuses -----------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "The picture is not, in\nfact, new; it is never\nOUT_OF_CONTEXT.",
        # passed before the audit of M10-05
        'The picture is not "OUT_OF_CONTEXT".',
        "The picture isn't \u201cOUT_OF_CONTEXT\u201d.",
        "The picture is not (OUT_OF_CONTEXT).",
    ],
)
def test_the_boards_own_verdict_is_not_denied(text: str) -> None:
    """Item 6: a denial of the board's own verdict name is refused, in quotes or brackets too."""
    assert wording_violations(text, "OUT_OF_CONTEXT", {}, TERMS)


STATUSES: dict[str, ClaimStatus] = {"C1": "CONTRADICTED", "C2": "SUPPORTED"}


@pytest.mark.parametrize(
    "text",
    [
        "Claims C1 and C2: SUPPORTED",
        "C1, C2 \u2192 SUPPORTED",
        # passed before the audit of M10-05
        "Claim C1 and claim C2: SUPPORTED",
        "C1 plus C2: SUPPORTED",
        "C1 (the flood of 2019 in Riverton) and C2 (the place) are SUPPORTED.",
    ],
)
def test_a_status_is_that_of_every_claim_of_its_list(text: str) -> None:
    """Item 6: a status that differs from any claim ID it is tied to in the sentence is refused.
    C1 is CONTRADICTED; words in brackets after an ID do not push it out of the window."""
    assert wording_violations(text, "OUT_OF_CONTEXT", STATUSES, TERMS)


def test_a_status_said_of_the_claim_after_unlike_is_read() -> None:
    """AC9 ("None became accepted"): the status is said of C1 itself here, which is CONTRADICTED.
    Only a claim that "unlike" sets apart is left out."""
    text = "Unlike C1, which is SUPPORTED, the event stays open."
    assert wording_violations(text, "OUT_OF_CONTEXT", STATUSES, TERMS)


# --- item 8: new labels ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "nearest"),
    [
        ("OUTOFCONTEXT_SCENE", "AUTHENTIC"),
        ("UN_VERIFIED_CASE", "SUPPORTED"),
        ("NOT__", "UNVERIFIED"),
        # passed before the audit of M10-05
        ("ISNT", "UNVERIFIED"),  # "isn't" of the lists, as a label can spell it
        ("ARENT", "UNVERIFIED"),
        ("NOT1", "UNVERIFIED"),
        ("AUTHENTIC__CAPTURE", "AUTHENTIC"),  # AUTHENTIC_CAPTURE itself is refused
        ("CONFLICT_", "UNVERIFIED"),
    ],
)
def test_a_label_is_no_name_with_other_separators_and_no_listed_word(
    label: str, nearest: str
) -> None:
    """ADR-0038 section 6: a label that differs from a name only in separators, or is a single
    word of the wording lists, is refused."""
    assert label_conflict(label, nearest, TERMS) is not None


# --- the same through report.py -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "sentence"),
    [
        ("MANIPULATED", "The rules give: MANIPULATED (low)."),
        # passed before the audit of M10-05
        ("MANIPULATED", 'The rules give: "MANIPULATED".'),
        ("MANIPULATED", "The rules' verdict, MANIPULATED, rests on E1."),
        ("MANIPULATED", "The rules give low confidence."),
        ("OUT_OF_CONTEXT", "The rules give: OUT_OF_CONTEXT (low)."),
    ],
)
def test_report_py_writes_no_sentence_that_misstates_the_rules(
    value: str,
    sentence: str,
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: Capsys,
) -> None:
    """ADR-0035 section 2: the rules' verdict (OUT_OF_CONTEXT, medium) is the reference. The
    sentence is the first thing `report.md` and `answer.md` show."""
    flags = agent_flags(value, "low", sentence)
    code, err = refused(ooc_open, tmp_path, capsys, *flags)
    assert code == 1, err
    assert "--verdict-sentence" in err


def test_a_claims_run_without_an_item_has_no_line(tmp_path: Path, capsys: Capsys) -> None:
    """Item 4: a claim without any origin gets no one-office line."""
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    assert ONE_OFFICE_LINE not in ok(["verdict", "--run", str(run.path)], capsys)
