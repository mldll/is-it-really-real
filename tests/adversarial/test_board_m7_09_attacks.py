"""Adversarial tests for task M7-09 (the Lead Stories labels "Nothing New", "Predates It",
"AI Made It", "AI Clip" in `data/factcheck-ratings.json` version 4; EVIDENCE-RULES section 7
`FACTCHECK_MATCH`, `FACTCHECK_AI`; ADR-0030 section 3 and section 11 (denials); invariant I25).

The evidence-auditor's attacks on the M7-09 change. A passing test is an attack that held; a
failing test is an attack the table's own promise forbids and the new patterns allow (a hole); a
strict `xfail` is an attack that succeeds where the rules are silent (a question for the
maintainer). Each docstring names the rule it attacks and says whether the hole is new.

The table's promise read here is its `matching` text (ADR-0030 section 3, M6-18): "a rating that
also holds a negation or an authenticity word is ambiguous: a sentence that denies a false
context, an AI origin or an edit gives no tag".

Rows are written by hand in the documented `irr.match/1` format (the helpers of
`tests/test_gates_factcheck_match.py`) and evaluated by the real predicate; verdicts come from
`board.py` (`tests/test_m6_18_factcheck.py` helpers).
"""

from typing import Any

import pytest
from irr_common.board_gates import GateTag
from irr_common.factcheck_rules import classify_rating
from irr_common.rundir import RunDir

from tests.gate_records import RUN_ID, make_run
from tests.test_gates_factcheck_match import review, row, tags_of
from tests.test_m6_18_factcheck import board_verdict, factcheck_tags

C = GateTag
FULLWIDTH_NOT = "".join(chr(0xFEE0 + ord(c)) for c in "Not")  # NFKC gives "Not"


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m7-09-attacks") / RUN_ID)


# --- A1: "nothing new" is itself a negation ------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="stated cost (ADR-0030 section 11 as amended on 2026-12-09): an edit denied with "
    "'nothing new'",
)
@pytest.mark.parametrize(
    "rating",
    [
        "Unaltered: nothing new added",
        "Unedited; nothing new was added",
    ],
)
def test_a_denial_of_an_edit_worded_with_nothing_new_gives_no_tag(run: RunDir, rating: str) -> None:
    """Table `matching` promise (ADR-0030 section 3) / I25: "a sentence that denies ... an edit
    gives no tag". "Nothing new" carries its own negation ("nothing"); in a rating that says the
    picture was not edited ("nothing new added") it is read as the Lead Stories label and the
    row gets `FACTCHECK_MATCH` (supports `H:false_context` for an unedited picture). Found in
    the M7-09 audit (unclassed under table version 3). The maintainer kept it as a stated cost
    on 2026-12-09: "unaltered" and "unedited" in `ambiguous` would take the tag from ratings
    such as "Unedited video shared out of context" (option (b) of ADR-0030 section 11, rejected
    there), and `denials` is not read for `false_context`."""
    found = factcheck_tags(tags_of(run, row(review(rating))))
    assert found == set(), f"{rating!r} is {classify_rating(rating)} and gives {found}"


@pytest.mark.xfail(
    strict=True,
    reason="stated cost (table `checked`, M7-09): 'nothing new' as 'no new findings'",
)
@pytest.mark.parametrize(
    "rating", ["Unverified: nothing new found", "Unproven: nothing new", "Nothing new to report"]
)
def test_nothing_new_meaning_no_findings_gives_no_tag(run: RunDir, rating: str) -> None:
    """ADR-0030 section 3 ("the ratings table classifies the labels met") and the module
    docstring of `factcheck_rules` ("the classes err towards no class"). "Nothing new" has a
    second common sense, "no new information": an unverified or unproven rating that uses it
    now gives `FACTCHECK_MATCH`. NEW in M7-09 (unclassed before). No written rule forbids it
    (the rating holds no listed negation): a question, not a bug."""
    assert not factcheck_tags(tags_of(run, row(review(rating))))


# --- A2: "ai made it" is a clause, not only a label ----------------------------------------------


def test_ai_made_it_up_is_no_ai_verdict(tmp_path: Any, capsys: Any) -> None:
    """EVIDENCE-RULES section 7 `FACTCHECK_AI` (R's rating states an AI origin) and 8.1 step 2.
    "AI made it" matches as the start of a longer clause: "AI made it up" (a chatbot invented
    the caption of a real photo, a common fact-check subject) is `ai_generated`, and one such
    review would decide `AI_GENERATED` at medium confidence alone. Found in the M7-09 audit;
    closed in M7-09 by "made it up" in `denials` (the maintainer, 2026-12-09). "AI made it
    sharper" stays `ai_generated` (an AI-enhanced picture, as "AI-Doctored"): a stated cost in
    the table's `checked`."""
    result = board_verdict(tmp_path, capsys, "AI made it up", "H:ai_generated")
    assert result["verdict"] != "AI_GENERATED", result["deciding_gates"]


# --- A3: negations without an apostrophe (pre-existing, closed) --------------------------------


@pytest.mark.parametrize(
    ("rating", "tag"),
    [
        ("AI clip? Doesnt seem so", C.FACTCHECK_AI),
        ("AI made it? Didnt happen", C.FACTCHECK_AI),
        ("AI-generated? Doesnt seem so", C.FACTCHECK_AI),  # the same hole before M7-09
        ("Doctored? Didnt happen", C.FACTCHECK_EDIT),  # the same hole before M7-09
    ],
)
def test_a_negation_written_without_its_apostrophe_gives_no_tag(
    run: RunDir, rating: str, tag: GateTag
) -> None:
    """Table `matching` promise / I25: a rating that holds a negation is ambiguous. The table
    lists 14 contractions also without the apostrophe ("isnt", "wasnt", "hasnt", "dont", ...)
    but "doesn't", "didn't", "aren't", "weren't" only with it, so "Doesnt"/"Didnt" deny nothing.
    PRE-EXISTING (the AI-generated and doctored rows failed on table version 3 too); closed in
    M7-09 by "doesnt", "didnt", "arent", "werent" in `ambiguous`."""
    found = factcheck_tags(tags_of(run, row(review(rating))))
    assert tag not in found, f"{rating!r} is {classify_rating(rating)} and gives {found}"


# --- What held ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rating",
    [
        "Not an AI clip",
        "No AI clip",
        "AI clip? Nope",
        "Genuine, mislabelled AI clip",
        "Mis-labelled AI clip",
        "AI made it? Untrue",
        "AI clip - baseless claim",
        "Human, not AI, made it",
        "Real footage, AI clip claim false",
        "Nothing new to report, the photo is authentic",
        "It predates it by decades and is authentic",
        "Not predates it",
        "Nothing new: no evidence",
        "AI clip, kein",
        "AI clip? Pas vraiment",
        "N​ot an AI clip",  # an invisible character inside the negation is removed
        FULLWIDTH_NOT + " AI clip",  # NFKC
    ],
)
def test_negated_and_denied_new_labels_give_no_tag(run: RunDir, rating: str) -> None:
    """Holds: negations, authenticity words and denial words win over the new labels (the
    table's order; ADR-0030 section 11 for the AI labels)."""
    assert not factcheck_tags(tags_of(run, row(review(rating))))


@pytest.mark.parametrize(
    "rating",
    [
        "Nothing-new",
        "Nothing" + chr(0x2011) + "New",  # a non-breaking hyphen
        "Nothing_New",
        "NothingNew",
        "Nothing​New",  # an invisible character joins the words
        "Predates-it",
        "AI-clip",
        "AI" + chr(0x2010) + "clip",  # a Unicode hyphen
        "AI​Clip",
        "A.I. made it",
        "Aİ clip",  # Turkish dotted capital I
        "AI clips",
        "AI clipped",
        "Nothing newer",
        "Nothing newsworthy",
    ],
)
def test_spelling_tricks_only_lose_the_class(rating: str) -> None:
    """Holds: hyphens, underscores, invisible characters and lookalike letters inside a new
    label make it unclassed (no tag), never a class it does not state."""
    assert classify_rating(rating) is None


@pytest.mark.parametrize(
    ("rating", "expected"),
    [
        ("AI clip parody", "satire"),
        ("AI clip, partly true", "mixed"),
        ("True: the photo predates it", "true"),
        ("Photo predates it; caption accurate", "true"),
        ("Nothing new; edited", "altered"),
        ("AI clip, nothing new", "ai_generated"),
    ],
)
def test_the_excluding_order_holds_for_the_new_labels(rating: str, expected: str) -> None:
    """Holds: the order of `excluding` puts satire, mixed, true and ambiguous before the AI
    class and the AI and edit classes before false_context, for the new labels too."""
    assert classify_rating(rating) == expected


def test_a_page_with_a_new_label_and_another_class_gives_no_tag(run: RunDir) -> None:
    """Holds: a page whose reviews fall in two classes (a new label and an old one) gives none
    of the three tags (each tag's excluding classes are all the others)."""
    for first, second in (("Nothing New", "AI Clip"), ("AI Made It", "Altered image")):
        candidate = row(review(first), review(second, claim="Another claim."))
        assert not factcheck_tags(tags_of(run, candidate)), (first, second)
