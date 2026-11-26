"""A review's own picture and fact-check ratings of AI and edits (task M6-18, acceptance
criteria 3 and 4; ADR-0030 sections 2 and 3; EVIDENCE-RULES section 7 `FACTCHECK_MATCH`,
`FACTCHECK_AI`, `FACTCHECK_EDIT`, 8.1 steps 1-3, 8.4).

Match rows are written by hand (`tests/test_gates_factcheck_match.py` helpers) and evaluated by
the real `irr.match/1` predicate; the verdicts are derived by `board.py` from those records in a
run (`board.py evidence add`, `board.py verdict`), and the conflict pairs from test-schema tags
(`tests/test_board_verdict.py` helpers). M6-05's shapes: R3 (the subject in the review's body,
a stamped lead picture), R4 and R5 ("Made With AI", "AI Plane Fire"), R6 ("Altered Image").
"""

import json
from typing import Any

import board
import pytest
from irr_common import report_build
from irr_common.board_gates import GateTag
from irr_common.factcheck_rules import classify_rating
from irr_common.gates import match as match_gates
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.gate_records import RUN_ID, make_run
from tests.test_board_verdict import ev, registry, verdict  # noqa: F401 (registry: autouse)
from tests.test_gates_factcheck_match import LEAD, PAGE, SECOND, record, review, row, tags_of
from tests.test_match import cli

C = GateTag
FACTCHECK = (C.FACTCHECK_MATCH, C.FACTCHECK_AI, C.FACTCHECK_EDIT)
BODY = "https://fullfact.org/media/images/subject-in-the-body.jpg"


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m6-18-factcheck") / RUN_ID)


def body(*reviews: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """A row of a picture the review page shows in its body: listed by the page (a page
    picture), neither a lead picture nor named by any review (the R3 shape)."""
    values: dict[str, Any] = {
        "image_url": BODY, "image_final_url": BODY, "image_requested_url": BODY,
        "page_image_index": 4,
    }  # fmt: skip
    values.update(fields)
    return row(*reviews, **values)


def factcheck_tags(found: frozenset[GateTag]) -> set[GateTag]:
    return {t for t in found if t in FACTCHECK}


# --- AC3 (R3): the review's own picture shown in its body -------------------------------------


def test_r3_one_review_naming_no_picture_tags_the_body_picture(run: RunDir) -> None:
    """One ClaimReview naming no picture, a stamped `og:image` (the lead), the subject in the
    body: `FACTCHECK_MATCH` on the body picture's row."""
    assert LEAD != BODY
    assert tags_of(run, body()) == {C.NEAR_DUP, C.FACTCHECK_MATCH}


def test_r3_two_reviews_in_different_rating_classes_tag_no_body_picture(run: RunDir) -> None:
    """A second review whose rating has another class (none here; an excluding class would
    withhold every picture anyway): the body picture gets none, the lead picture still does."""
    two = (review(), review("Unproven", claim="Another claim."))
    assert tags_of(run, body(*two)) == {C.NEAR_DUP}
    assert tags_of(run, row(*two)) == {C.NEAR_DUP, C.FACTCHECK_MATCH}


def test_r3_two_reviews_of_one_rating_class_tag_the_body_picture(run: RunDir) -> None:
    two = (review(), review("Missing context", claim="Another claim."))
    assert tags_of(run, body(*two)) == {C.NEAR_DUP, C.FACTCHECK_MATCH}


def test_r3_a_review_that_names_a_picture_keeps_its_own(run: RunDir) -> None:
    """The alternative is for a review naming no picture only: a review that names another
    picture never lends its rating to the body picture."""
    assert tags_of(run, body(review(images=[SECOND]))) == {C.NEAR_DUP}


def test_r3_a_picture_only_markup_names_is_not_one_the_page_shows(run: RunDir) -> None:
    """A `named_by` row is a picture the page does not show (ADR-0028 Q13): its own review
    must name it, as before."""
    named = body(review(), named_by="claim_review", claim_review_index=0, page_image_index=None)
    assert tags_of(run, named) == {C.NEAR_DUP}


@pytest.mark.parametrize(
    "fields",
    [
        {"page_origin_basis": "same_domain"},
        {"near_threshold": True},
        {"class": "edited"},
        {"page_claim_reviews_complete": False},
    ],
    ids=["same-domain", "near-a-limit", "edited", "incomplete"],
)
def test_r3_every_other_condition_still_holds(run: RunDir, fields: dict[str, Any]) -> None:
    assert not factcheck_tags(tags_of(run, body(**fields)))


# --- AC4 (R4, R5, R6): ratings of AI and of edits ---------------------------------------------


@pytest.mark.parametrize(
    ("rating", "expected"),
    [
        ("Made With AI", "ai_generated"),
        ("AI Plane Fire", "ai_generated"),
        ("AI-Doctored", "ai_generated"),
        ("Altered Image", "altered"),
        ("Old Photo", "false_context"),
        ("False: AI-generated image", "ai_generated"),
        ("This is not AI-generated", "ambiguous"),  # a negation never gives FACTCHECK_AI
        ("Not altered", "ambiguous"),
        ("Real photo, digitally altered", "ambiguous"),
        ("Satire: made with AI", "satire"),
        ("Altered and AI-generated", "ai_generated"),
        ("Half true", "mixed"),
        # Negations the M6-18 review met: a denial of an edit or an AI origin gives no tag.
        ("This photo hasn't been altered", "ambiguous"),
        ("We couldn't find evidence it was AI-generated", "ambiguous"),
        ("It can't have been made with AI", "ambiguous"),
        ("It cannot have been made with AI", "ambiguous"),
        ("Experts don't think it is a deepfake", "ambiguous"),
        ("This photo hasnt been taken out of context", "ambiguous"),
    ],
)
def test_the_labels_met_in_m6_05_and_the_precedence(rating: str, expected: str) -> None:
    assert classify_rating(rating) == expected


@pytest.mark.parametrize(
    ("rating", "tag"),
    [
        ("Made With AI", C.FACTCHECK_AI),  # R4
        ("AI Plane Fire", C.FACTCHECK_AI),  # R5
        ("AI-Doctored", C.FACTCHECK_AI),
        ("Altered Image", C.FACTCHECK_EDIT),  # R6
        ("Old Photo", C.FACTCHECK_MATCH),
    ],
)
def test_a_listed_reviews_rating_gives_its_tag(run: RunDir, rating: str, tag: GateTag) -> None:
    assert tags_of(run, row(review(rating))) == {C.NEAR_DUP, tag}
    assert tags_of(run, body(review(rating))) == {C.NEAR_DUP, tag}  # with ADR-0030 section 2


@pytest.mark.parametrize("tag_rating", ["Made With AI", "Altered Image"])
@pytest.mark.parametrize(
    "other",
    ["Old Photo", "Altered photo", "AI-generated", "Satire", "Mixture", "True", "It is not real"],
)
def test_mirrored_excluding_classes(run: RunDir, tag_rating: str, other: str) -> None:
    """Each tag's excluding classes are every other class: a page that also rates the picture
    otherwise gives none of the three, whichever review comes first."""
    if classify_rating(other) == classify_rating(tag_rating):
        pytest.skip("same class")
    for pair in ((review(tag_rating), review(other)), (review(other), review(tag_rating))):
        assert not factcheck_tags(tags_of(run, row(*pair)))


@pytest.mark.parametrize("rating", ["Made With AI", "Altered Image"])
@pytest.mark.parametrize(
    "fields",
    [
        {"page_origin_basis": "same_domain"},
        {"near_threshold": True},
        {"class": "different"},
        {"page_claim_reviews_complete": False},
        {"page_final_url": "https://fullfact.org/another/"},
    ],
)
def test_every_factcheck_match_condition_holds_for_the_new_tags(
    run: RunDir, rating: str, fields: dict[str, Any]
) -> None:
    assert not factcheck_tags(tags_of(run, row(review(rating), **fields)))


@pytest.mark.parametrize("rating", ["Made With AI", "Altered Image"])
def test_the_review_url_and_the_table_hashes_still_count(run: RunDir, rating: str) -> None:
    assert not factcheck_tags(tags_of(run, row(review(rating, url=None))))
    other = "https://www.snopes.com/fact-check/x/"
    assert not factcheck_tags(tags_of(run, row(review(rating, url=other))))
    assert not factcheck_tags(tags_of(run, row(review(rating)), factcheck_ratings_sha256="0" * 64))


def test_the_three_tags_never_meet_on_one_row(run: RunDir) -> None:
    for ratings in (("Old Photo", "Made With AI"), ("Made With AI", "Altered Image")):
        found = tags_of(run, row(*(review(r) for r in ratings)))
        assert len(factcheck_tags(found)) <= 1


def test_the_notes_of_the_new_tags(run: RunDir) -> None:
    from irr_common.board_gates import GateContext

    document = {"result": record(row(review("Made With AI")))}
    ctx = GateContext(schema="irr.match/1", document=document,
                      target_object=document["result"]["candidates"][0],
                      pointer="/result/candidates/0", target="H:ai_generated",
                      claim_value=None)  # fmt: skip
    note = match_gates.factcheck_ai_note(ctx)
    assert note.startswith('Full Fact rates "A photo shows')
    assert note.endswith(f'as "Made With AI" on a page that shows this picture ({PAGE})')
    document = {"result": record(row(review("Altered Image")))}
    ctx = GateContext(schema="irr.match/1", document=document,
                      target_object=document["result"]["candidates"][0],
                      pointer="/result/candidates/0", target="H:manipulated",
                      claim_value=None)  # fmt: skip
    assert 'as "Altered Image" on a page that shows this picture' in (
        match_gates.factcheck_edit_note(ctx)
    )


# --- AC4: the verdicts through board.py --------------------------------------------------------


def board_verdict(
    tmp_path: Any, capsys: Any, rating: str, target: str, n: int = 1
) -> dict[str, Any]:
    """A run whose only evidence is `n` computed items (strength 10 each, one per listed site)
    citing a match row of a review rating `rating`, supporting `target`."""
    run = make_run(tmp_path / RUN_ID)
    sites = [("fullfact.org", PAGE), ("www.snopes.com", "https://www.snopes.com/fact-check/x/")]
    for number, (domain, page) in enumerate(sites[:n]):
        lead = f"https://{domain}/lead.jpg"
        candidate = row(review(rating, url=page), page_url=page, page_final_url=page,
                        page_lead_image_urls=[lead], image_url=lead, image_final_url=lead,
                        image_requested_url=lead)  # fmt: skip
        rel = f"match/m{number}.json"
        write_test_output(run, rel, record(candidate), schema="irr.match/1")
        argv = ["evidence", "add", "--run", str(run.path), "--kind", "computed", "--family",
                "match", "--strength", "10", "--file", rel, "--pointer",
                "/result/candidates/0", "--direction", "supports", "--target", target,
                "--why", "A listed fact-checker's review rates this picture."]  # fmt: skip
        code, _, err = cli(board.main, argv, capsys)
        assert code == 0, err
    code, _, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code in (0, 1), err
    data = json.loads((run.path / "report" / "verdict.json").read_text("utf-8"))
    result: dict[str, Any] = data["result"]
    return result


@pytest.mark.parametrize(
    ("rating", "target", "verdict_name", "tag"),
    [
        ("Made With AI", "H:ai_generated", "AI_GENERATED", "FACTCHECK_AI"),
        ("AI Plane Fire", "H:ai_generated", "AI_GENERATED", "FACTCHECK_AI"),
        ("Altered Image", "H:manipulated", "MANIPULATED", "FACTCHECK_EDIT"),
    ],
    ids=["R4", "R5", "R6"],
)
def test_one_review_decides_at_medium_confidence_alone(
    tmp_path: Any, capsys: Any, rating: str, target: str, verdict_name: str, tag: str
) -> None:
    result = board_verdict(tmp_path, capsys, rating, target)
    assert (result["verdict"], result["confidence"]) == (verdict_name, "medium")
    assert [(g["target"], g["tag"]) for g in result["deciding_gates"]] == [(target, tag)]
    [note] = [n for n in result["notes"] if n.startswith(f"{tag} (E1): ")]
    assert f'as "{rating}" on a page that shows this picture' in note


@pytest.mark.parametrize(
    ("rating", "target", "verdict_name"),
    [("Made With AI", "H:ai_generated", "AI_GENERATED"),
     ("Altered Image", "H:manipulated", "MANIPULATED")],
)  # fmt: skip
def test_a_second_origins_review_gives_high_confidence(
    tmp_path: Any, capsys: Any, rating: str, target: str, verdict_name: str
) -> None:
    result = board_verdict(tmp_path, capsys, rating, target, n=2)
    assert (result["verdict"], result["confidence"]) == (verdict_name, "high")


def test_the_new_tags_count_only_for_their_hypothesis(tmp_path: Any, capsys: Any) -> None:
    """`FACTCHECK_AI` supports `H:ai_generated` only: on an item for another target it is listed
    as not counted, and decides nothing."""
    result = board_verdict(tmp_path, capsys, "Made With AI", "H:manipulated")
    assert result["verdict"] == "UNVERIFIED"
    assert any(
        n.startswith("not counted:") and "FACTCHECK_AI for H:manipulated" in n
        for n in result["notes"]
    )


def test_the_report_reads_the_new_note_kinds() -> None:
    assert report_build.note_kind("FACTCHECK_AI (E1): x") == "factcheck_ai"
    assert report_build.note_kind("FACTCHECK_EDIT (E2): x") == "factcheck_edit"


# --- AC4: the conflict pairs (8.1 step 1) -------------------------------------------------------


@pytest.mark.parametrize(
    ("capture", "other", "conflict"),
    [
        (C.C2PA_CAPTURE, C.FACTCHECK_AI, True),
        (C.ORIGIN_TRACED, C.FACTCHECK_AI, True),
        (C.C2PA_CAPTURE, C.FACTCHECK_EDIT, True),
        (C.ORIGIN_TRACED, C.FACTCHECK_EDIT, False),  # as ORIGIN_TRACED with LOCAL_EDIT
    ],
)
@pytest.mark.parametrize("kind", ["computed", "observed"])
def test_the_new_tags_conflict_as_the_tags_they_stand_beside(
    capture: GateTag, other: GateTag, conflict: bool, kind: str
) -> None:
    target = "H:ai_generated" if other == C.FACTCHECK_AI else "H:manipulated"
    report = verdict(
        ev(1, "H:authentic", tags=[capture]),
        ev(2, target, kind=kind, strength=2.0 if kind == "observed" else 20.0,
           origin="domain:fullfact.org" if kind == "computed" else "agent", tags=[other]),
    )  # fmt: skip
    assert (report.integrity == "CONFLICT") is conflict
    if conflict:
        [note] = [n for n in report.notes if n.startswith("conflict:")]
        assert f"{capture} (E1) and {other} (E2)" in note


def test_factcheck_ai_alone_decides_and_needs_no_second_origin() -> None:
    report = verdict(ev(1, "H:ai_generated", origin="domain:fullfact.org", tags=[C.FACTCHECK_AI]))
    assert (report.verdict, report.confidence) == ("AI_GENERATED", "medium")
    report = verdict(
        ev(1, "H:ai_generated", strength=10.0, origin="domain:fullfact.org",
           tags=[C.FACTCHECK_AI]),
        ev(2, "H:ai_generated", strength=10.0, origin="domain:snopes.com",
           tags=[C.FACTCHECK_AI]),
    )  # fmt: skip
    assert (report.verdict, report.confidence) == ("AI_GENERATED", "high")


def test_factcheck_edit_alone_decides_manipulated() -> None:
    report = verdict(ev(1, "H:manipulated", origin="domain:fullfact.org",
                        tags=[C.FACTCHECK_EDIT]))  # fmt: skip
    assert (report.verdict, report.confidence) == ("MANIPULATED", "medium")
    assert [(g.target, g.tag) for g in report.deciding_gates] == [
        ("H:manipulated", C.FACTCHECK_EDIT)
    ]
