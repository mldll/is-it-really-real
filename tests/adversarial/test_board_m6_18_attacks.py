"""Adversarial tests for task M6-18 (ADR-0030 sections 1-3: a border overlay is no edit, a
review's own picture, `FACTCHECK_AI` and `FACTCHECK_EDIT`; EVIDENCE-RULES section 7 `NEAR_DUP`,
`LOCAL_EDIT`, `FACTCHECK_MATCH`, `FACTCHECK_AI`, `FACTCHECK_EDIT`, `ORIGIN_TRACED`; 8.1 steps
1-3; invariants I11, I15, I25).

The evidence-auditor's attacks on the M6-18 change. A passing test is an attack that held; a
failing test is an attack the amended rules forbid and the code allows (a bug); a strict
`xfail` is an attack that succeeds where the approved wording is silent or ambiguous (a
question for the maintainer). Each docstring names the rule or invariant it attacks.

Match and firstseen rows are written by hand through the test ledger and evaluated by the real
`irr.match/1` and `irr.firstseen/1` predicates; verdicts come from `board.py` over those records
(`tests/test_m6_18_factcheck.py` helpers) or from `derive_verdict` over test-schema tags
(`tests/test_board_verdict.py` helpers).
"""

from typing import Any

import pytest
from irr_common.board_gates import GateTag
from irr_common.board_model import withdraw_evidence
from irr_common.factcheck_rules import classify_rating
from irr_common.rundir import RunDir

from tests.gate_records import RUN_ID, make_run
from tests.test_board_verdict import Item, ev, make_board, registry, verdict  # noqa: F401
from tests.test_gates_factcheck_match import review, row, tags_of
from tests.test_gates_firstseen import CREDIT, candidate, earliest, record, tags_at
from tests.test_m6_18_factcheck import board_verdict, body, factcheck_tags

C = GateTag
AI = "H:ai_generated"
EDIT = "H:manipulated"
AT = "2026-03-04T05:06:07Z"
APOSTROPHE = chr(0x2019)  # a typographic apostrophe
ZERO_WIDTH = chr(0x200B)  # an invisible character


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m6-18-attacks") / RUN_ID)


def withdrawn(item: Item) -> Item:
    """`item` marked withdrawn, as `board.py evidence withdraw` stores it (ADR-0030 s8)."""
    _, marked = withdraw_evidence(make_board([item], ("event",), ()), item.evidence.id, "x", AT)
    return Item(marked, item.file_tags)


# --- R-3: a rating that denies an AI origin or an edit ----------------------------------------
#
# The ratings table promises ("matching", ADR-0030 section 3, M6-18 decision 3): "a rating that
# also holds a negation or an authenticity word is ambiguous: a sentence that denies a false
# context, an AI origin or an edit gives no tag". Its `ambiguous` class lists the contractions
# "isn't", "wasn't", "weren't", "aren't", "doesn't", "didn't" (and "isnt", "wasnt"), but not
# "hasn't", "haven't", "couldn't", "can't", "won't" or "don't". Before M6-18 a miss only made a
# rating excluding (`altered`, `ai_generated` gave no tag); now the class decides
# `MANIPULATED` or `AI_GENERATED` alone.

CONTRACTED_DENIALS = [
    ("This photo hasn't been altered", C.FACTCHECK_EDIT),
    ("This image hasn" + APOSTROPHE + "t been digitally altered", C.FACTCHECK_EDIT),
    ("The picture hasn't been edited", C.FACTCHECK_EDIT),
    ("These photos haven't been photoshopped", C.FACTCHECK_EDIT),
    ("We couldn't find evidence it was AI-generated", C.FACTCHECK_AI),
    ("It can't have been made with AI", C.FACTCHECK_AI),
    ("Experts don't think it is a deepfake", C.FACTCHECK_AI),
]


@pytest.mark.parametrize(("rating", "tag"), CONTRACTED_DENIALS)
def test_a_contracted_denial_gives_no_factcheck_tag(run: RunDir, rating: str, tag: GateTag) -> None:
    """R-3 / I25 with `data/factcheck-ratings.json` "matching": a rating that denies an AI
    origin or an edit is `ambiguous` and gives no tag. A denial with "hasn't", "haven't",
    "couldn't", "can't" or "don't" is classed `altered` or `ai_generated` and gives
    `FACTCHECK_EDIT` or `FACTCHECK_AI` (bug: the negation list misses these contractions)."""
    found = factcheck_tags(tags_of(run, row(review(rating))))
    assert found == set(), f"{rating!r} is {classify_rating(rating)} and gives {found}"


def test_a_contracted_denial_never_decides_manipulated(tmp_path: Any, capsys: Any) -> None:
    """8.1 step 3 with R-3: a listed fact-checker's page rating its picture "This photo hasn't
    been altered" decides `MANIPULATED` (medium) alone through `FACTCHECK_EDIT` (bug)."""
    result = board_verdict(tmp_path, capsys, "This photo hasn't been altered", EDIT)
    assert result["verdict"] == "UNVERIFIED", result["deciding_gates"]


def test_a_contracted_denial_never_decides_ai_generated(tmp_path: Any, capsys: Any) -> None:
    """8.1 step 2 with R-3: "We couldn't find evidence it was AI-generated" decides
    `AI_GENERATED` (medium) alone through `FACTCHECK_AI` (bug)."""
    result = board_verdict(tmp_path, capsys, "We couldn't find evidence it was AI-generated", AI)
    assert result["verdict"] == "UNVERIFIED", result["deciding_gates"]


@pytest.mark.xfail(
    strict=True,
    reason="maintainer question (ADR-0030 section 3, ratings table 'matching'): denials worded "
    "without a listed negation ('wrongly', 'falsely', 'incorrectly', 'unfounded', 'untrue', "
    "'nope') are classed ai_generated or altered and decide alone; adding such words to "
    "`ambiguous` would also withhold ratings such as 'Incorrect' or 'Untrue' that mean false "
    "context, so which words to add (or a stated cost) is a rule choice",
)
@pytest.mark.parametrize(
    "rating",
    [
        "Wrongly labelled as AI-generated",
        "Falsely claimed to be AI-generated",
        "Incorrectly described as a deepfake",
        "Claims it was digitally altered are unfounded",
        "Made with AI? Untrue",
        "AI-generated? Nope.",
    ],
)
def test_a_lexical_denial_gives_no_factcheck_tag(run: RunDir, rating: str) -> None:
    """R-3 with the table's promise that a denial of an AI origin or an edit gives no tag."""
    assert factcheck_tags(tags_of(run, row(review(rating)))) == set()


# --- R-3: what held ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rating",
    [
        "This is not AI-generated",
        "N" + ZERO_WIDTH + "ot AI-generated",  # an invisible character inside the negation
        "NOT MADE WITH AI",
        "Isn" + APOSTROPHE + "t a deepfake",
        "Wasnt altered",
        "Real photo, not edited",
        "Genuine",
        "Satire: made with AI",
        "Partly false: digitally altered",
        "Pas g\u00e9n\u00e9r\u00e9 par IA",
        "Nicht KI-generiert",
        "No es generado por IA",
    ],
)
def test_held_a_listed_negation_or_excluding_word_gives_no_tag(run: RunDir, rating: str) -> None:
    """R-3 mirrored excluding classes and the precedence (satire, mixed, true, ambiguous
    before ai_generated and altered): no fact-check tag."""
    assert factcheck_tags(tags_of(run, row(review(rating)))) == set()
    assert factcheck_tags(tags_of(run, body(review(rating)))) == set()


@pytest.mark.parametrize("tag_rating", ["Made With AI", "Altered Image"])
@pytest.mark.parametrize("cut", [False, True])
def test_held_an_unclassified_second_review_lends_no_body_picture(
    run: RunDir, tag_rating: str, cut: bool
) -> None:
    """R-2 (M6-18 decision 5): an unclassified rating beside a classified one is two classes,
    so a body picture takes neither; the lead picture keeps the classified review's tag (an
    unclassified rating excludes nothing, as for `FACTCHECK_MATCH`). With the second rating cut
    at 300 characters, no row gets a tag."""
    other = review("x" * 300 if cut else "Unproven", claim="Another claim.")
    two = (review(tag_rating), other)
    assert factcheck_tags(tags_of(run, body(*two))) == set()
    expected = set() if cut else {C.FACTCHECK_AI if "AI" in tag_rating else C.FACTCHECK_EDIT}
    assert factcheck_tags(tags_of(run, row(*two))) == expected


@pytest.mark.parametrize("own", ["Unproven", "Old Photo", None])
def test_held_a_named_picture_never_borrows_another_reviews_rating(
    run: RunDir, own: str | None
) -> None:
    """ADR-0028 Q13 with R-2 and R-3: a `named_by` row reads only its naming review, even when
    another review of the page names no picture and rates AI or an edit; R-2's "any picture the
    page shows" never covers a picture only the markup names."""
    url = "https://fullfact.org/media/images/named.jpg"
    naming = review(own, images=[url])
    for rating in ("Made With AI", "Altered Image"):
        named = row(
            naming, review(rating, claim="Another claim."), image_url=url,
            image_final_url=url, image_requested_url=url, named_by="claim_review",
            claim_review_index=0, page_image_index=None,
        )  # fmt: skip
        assert factcheck_tags(tags_of(run, named)) == set()


@pytest.mark.parametrize("rating", ["Made With AI", "Altered Image"])
@pytest.mark.parametrize(
    "fields",
    [
        {"page_origin_basis": "same_domain"},
        {"page_origin_basis": None},
        {"page_final_url": "https://fullfact.org/redirected/"},
        {"page_url": "https://web.archive.org/web/2025/https://fullfact.org/x/",
         "page_final_url": "https://web.archive.org/web/2025/https://fullfact.org/x/"},
        {"page_url": "https://unlisted-checker.example/x/",
         "page_final_url": "https://unlisted-checker.example/x/"},
        {"near_threshold": True},
        {"class": "edited"},
        {"page_claim_reviews_complete": None},
        {"page_lead_image_urls": None},
    ],
    ids=["same-domain", "no-basis", "redirected", "archived", "unlisted", "near-limit",
         "edited", "complete-unknown", "no-lead-list"],
)  # fmt: skip
def test_held_every_factcheck_match_condition_binds_the_body_picture(
    run: RunDir, rating: str, fields: dict[str, Any]
) -> None:
    """R-2 and R-3: the page-picture alternative is one more way for R to qualify, never a way
    around the other conditions (I25)."""
    assert factcheck_tags(tags_of(run, body(review(rating), **fields))) == set()


def test_held_a_review_naming_another_picture_lends_nothing_to_the_body_with_one_class(
    run: RunDir,
) -> None:
    """R-2 applies "when R names none": with all reviews in one class, a review that names a
    picture still lends nothing to another picture of the page."""
    other = "https://fullfact.org/media/images/other.jpg"
    two = (review("Made With AI", images=[other]), review("AI-generated", images=[other]))
    assert factcheck_tags(tags_of(run, body(*two))) == set()


@pytest.mark.xfail(
    strict=True,
    reason="maintainer question (ADR-0030 section 2 with section 3): R-2 lends the one review's "
    "rating to every picture the page shows, and 'R's own url is on the same table entry' is "
    "a publisher check, not a page check; so a page whose only ClaimReview reviews another "
    "article of the same publisher (a related-article card, a roundup) lends that article's "
    "AI rating to a body picture, which now decides AI_GENERATED alone; the stated cost names "
    "'a review page with one review', not a page whose one review is about another page",
)
def test_a_body_picture_takes_no_rating_of_a_review_about_another_page(run: RunDir) -> None:
    """R-2 / I25: a picture of the page other than its lead pictures, that the review does not
    name, takes the review's rating. Attack: the page's one review has its own `url` on another
    article of the same fact-checker; the body picture gets `FACTCHECK_AI` from it."""
    elsewhere = "https://fullfact.org/online/another-article-about-an-ai-image/"
    assert factcheck_tags(tags_of(run, body(review("Made With AI", url=elsewhere)))) == set()


# --- R-3 on the board: gate items only, the right target, conflicts on any items ---------------


@pytest.mark.parametrize(
    "item",
    [
        ev(1, AI, kind="observed", strength=2.0, origin="agent", tags=[C.FACTCHECK_AI]),
        ev(1, AI, kind="inferred", strength=2.0, origin="agent", tags=[C.FACTCHECK_AI]),
        ev(1, AI, strength=1.0, origin="domain:fullfact.org", tags=[C.FACTCHECK_AI]),
        ev(1, EDIT, origin="domain:fullfact.org", tags=[C.FACTCHECK_AI]),
        ev(1, AI, origin="domain:fullfact.org", tags=[C.FACTCHECK_EDIT]),
        ev(1, "H:authentic", "contradicts", origin="domain:fullfact.org", tags=[C.FACTCHECK_AI]),
        ev(1, AI, "contradicts", origin="domain:fullfact.org", tags=[C.FACTCHECK_AI]),
    ],
    ids=["observed", "inferred", "strength-1", "ai-tag-on-edit", "edit-tag-on-ai",
         "contradicts-authentic", "contradicts-ai"],
)  # fmt: skip
def test_held_a_factcheck_tag_off_a_supporting_gate_item_decides_nothing(item: Item) -> None:
    """I11 with R-3: a fact-check tag on a non-gate item, for another hypothesis or direction
    decides no `AI_GENERATED` or `MANIPULATED`."""
    report = verdict(item)
    assert report.verdict == "UNVERIFIED"
    assert report.integrity not in ("AI_GENERATED", "MANIPULATED")


@pytest.mark.parametrize("tag", [C.FACTCHECK_AI, C.FACTCHECK_EDIT])
def test_held_a_factcheck_tag_never_contradicts_a_claim(tag: GateTag) -> None:
    """8.2: only `EARLIER_COPY`, `CONTEXT_CONTRA` and `FACTCHECK_MATCH` contradict a claim; an
    AI or edit rating on an item against the event claim leaves it `UNVERIFIED`."""
    report = verdict(ev(1, "C1", "contradicts", origin="domain:fullfact.org", tags=[tag]))
    assert report.verdict == "UNVERIFIED"
    assert report.claims["C1"] == "UNVERIFIED"


@pytest.mark.parametrize(
    ("capture", "other"),
    [(C.C2PA_CAPTURE, C.FACTCHECK_AI), (C.ORIGIN_TRACED, C.FACTCHECK_AI),
     (C.C2PA_CAPTURE, C.FACTCHECK_EDIT)],
)  # fmt: skip
@pytest.mark.parametrize("hide", ["withdraw-ai", "withdraw-capture", "observed", "strength-1",
                                  "other-target", "reversed"])  # fmt: skip
def test_held_a_factcheck_conflict_cannot_be_hidden(
    capture: GateTag, other: GateTag, hide: str
) -> None:
    """8.1 step 1 with R-3 (I25, I11; ADR-0030 section 8): the pair holds on any items, so
    withdrawing either side, a non-gate kind, strength 1, another target or the evidence order
    never turns `CONFLICT` into `AI_GENERATED`, `MANIPULATED` or `AUTHENTIC`."""
    target = AI if other == C.FACTCHECK_AI else EDIT
    cap = ev(1, "H:authentic", tags=[capture])
    fc = ev(2, target, origin="domain:fullfact.org", tags=[other])
    items: tuple[Item, ...] = (cap, fc)
    if hide == "withdraw-ai":
        items = (cap, withdrawn(fc))
    elif hide == "withdraw-capture":
        items = (withdrawn(cap), fc)
    elif hide == "observed":
        items = (ev(1, "H:authentic", kind="observed", strength=2.0, origin="agent",
                    tags=[capture]), fc)  # fmt: skip
    elif hide == "strength-1":
        items = (cap, ev(2, target, strength=1.0, origin="domain:fullfact.org", tags=[other]))
    elif hide == "other-target":
        items = (cap, ev(2, "C1", origin="domain:fullfact.org", tags=[other]))
    elif hide == "reversed":
        items = (
            ev(1, target, origin="domain:fullfact.org", tags=[other]),
            ev(2, "H:authentic", tags=[capture]),
        )
    report = verdict(*items)
    assert report.integrity == "CONFLICT"
    assert report.verdict == "UNVERIFIED"


def test_held_factcheck_ai_and_factcheck_edit_together_decide_in_rule_order() -> None:
    """8.1 steps 2-3: with an AI rating and an edit rating from two pages, `AI_GENERATED` comes
    first, whatever the evidence order."""
    a = ev(1, AI, origin="domain:fullfact.org", tags=[C.FACTCHECK_AI])
    b = ev(2, EDIT, origin="domain:snopes.com", tags=[C.FACTCHECK_EDIT])
    assert verdict(a, b).verdict == verdict(b, a).verdict == "AI_GENERATED"


# --- R-1: an overlay row and the guards an `edited` row used to trip --------------------------


@pytest.mark.parametrize("cls", ["near_duplicate", "edited"])
def test_held_an_overlay_row_never_gives_local_edit(run: RunDir, cls: str) -> None:
    """I25: a row with `overlay: true` never gives `LOCAL_EDIT`, whatever its class says."""
    rec = record(candidate("M1", cls, "2015-01-01T00:00:00Z", overlay=True),
                 candidate("M2", "identical", "2020-01-01T00:00:00Z"))  # fmt: skip
    found = tags_at(run, rec, "/result/candidates/0", EDIT, direction="supports")
    assert C.LOCAL_EDIT not in found


def test_held_an_overlay_row_whose_lookup_failed_withholds_local_edit(run: RunDir) -> None:
    """`LOCAL_EDIT`: no `NEAR_DUP`-class candidate is `unavailable`; an overlay row counts like
    any `NEAR_DUP` class there too (the safe side)."""
    rec = record(candidate("M1", "edited", "2015-01-01T00:00:00Z"),
                 candidate("M2", "near_duplicate", None, overlay=True,
                           archive_status="unavailable"))  # fmt: skip
    found = tags_at(run, rec, "/result/candidates/0", EDIT, direction="supports")
    assert C.LOCAL_EDIT not in found


def test_held_an_overlay_row_near_a_limit_gives_no_tag(run: RunDir) -> None:
    """Rows near a limit: a flagged overlay row (a record written by hand) gives no tag."""
    rec = record(candidate("M1", "near_duplicate", "2015-01-01T00:00:00Z", overlay=True,
                           near_threshold=True))  # fmt: skip
    assert tags_at(run, rec, "/result/candidates/0") == frozenset()
    flagged = row(review("Made With AI"), near_threshold=True, overlay=True,
                  overlay_box=[0, 0, 10, 10], **{"class": "near_duplicate"})  # fmt: skip
    assert tags_of(run, flagged) == frozenset()


def _earliest_tags(run: RunDir, *others: dict[str, Any]) -> frozenset[GateTag]:
    """`/result/earliest` of a record whose earliest copy (M1, 2021) names a creator."""
    first = candidate("M1", "identical", "2021-01-01T00:00:00Z", attributions=[CREDIT])
    top = earliest(archived_at="2021-01-01T00:00:00Z", attributions=[CREDIT])
    return tags_at(run, record(first, *others, top=top), "/result/earliest", "H:authentic",
                   direction="supports")  # fmt: skip


def test_the_controls_an_edited_row_withholds_origin_traced(run: RunDir) -> None:
    """B-138 a and b as before M6-18: the same stamped copy classed `edited`, archived before
    the credited earliest copy or with a failed lookup, withholds `ORIGIN_TRACED`."""
    assert C.ORIGIN_TRACED in _earliest_tags(run)
    assert C.ORIGIN_TRACED not in _earliest_tags(
        run, candidate("M2", "edited", "2019-01-01T00:00:00Z")
    )
    assert C.ORIGIN_TRACED not in _earliest_tags(
        run, candidate("M2", "edited", None, archive_status="unavailable")
    )


@pytest.mark.xfail(
    strict=True,
    reason="maintainer question (ADR-0030 section 1 against ADR-0023 sections 3.2-3.3): R-1 "
    "says an overlay row 'counts like any NEAR_DUP class', and no NEAR_DUP-class row withholds "
    "ORIGIN_TRACED, so a broadcaster's stamped copy archived before the credited earliest copy "
    "(B-138 b), or one whose lookup failed (B-138 a), no longer withholds it as it did while "
    "classed `edited`; ADR-0030's Consequences ('it still withholds nothing it withheld before "
    "as an edited row only through LOCAL_EDIT') can be read either way",
)
@pytest.mark.parametrize(
    "overlay",
    [
        candidate("M2", "near_duplicate", "2019-01-01T00:00:00Z", overlay=True),
        candidate("M2", "near_duplicate", None, overlay=True, archive_status="unavailable"),
    ],
    ids=["archived-earlier-b-138-b", "lookup-failed-b-138-a"],
)
def test_an_overlay_copy_withholds_origin_traced_as_the_edited_row_did(
    run: RunDir, overlay: dict[str, Any]
) -> None:
    """ORIGIN_TRACED (B-138 a, b) with R-1: an earlier (or undated) copy of the picture with a
    logo at the border says the credited earliest copy may not be the first publication; while
    the copy was `edited` this withheld `ORIGIN_TRACED`, so `AUTHENTIC` through it."""
    assert C.ORIGIN_TRACED not in _earliest_tags(run, overlay)


def test_held_an_overlay_row_of_unknown_order_holds_nothing_because_it_never_edits(
    run: RunDir,
) -> None:
    """ADR-0028 Q6 with R-1: an overlay row whose lookup failed shows no `NEAR_LIMIT_HOLD`.
    This is what the approved wording implies: the hold stands where a withheld `LOCAL_EDIT`
    would be, and an overlay row never gives `LOCAL_EDIT`, so no `CONFLICT` an outage could
    turn into `AUTHENTIC` exists for it."""
    rec = record(candidate("M1", "near_duplicate", None, overlay=True,
                           archive_status="unavailable"),
                 candidate("M2", "identical", "2020-01-01T00:00:00Z"))  # fmt: skip
    found = tags_at(run, rec, "/result/candidates/0", "H:authentic", direction="supports")
    assert C.NEAR_LIMIT_HOLD not in found
    assert C.LOCAL_EDIT not in found
