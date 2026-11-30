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
from irr_common.gates.match import page_key
from irr_common.rundir import RunDir

from tests.gate_records import RUN_ID, make_run
from tests.test_board_verdict import Item, ev, make_board, registry, verdict  # noqa: F401
from tests.test_gates_factcheck_match import PAGE, review, row, tags_of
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


@pytest.mark.parametrize(
    "rating",
    [
        "Wrongly labelled as AI-generated",
        "Falsely claimed to be AI-generated",
        "Incorrectly described as a deepfake",
        "Falsely labeled as digitally altered",
        "Claims it was digitally altered are unfounded",
        "AI-generated? Nope.",
        "Made with AI? Untrue",
    ],
)
def test_a_lexical_denial_gives_no_factcheck_tag(run: RunDir, rating: str) -> None:
    """R-3 with the table's promise that a denial of an AI origin or an edit gives no tag
    (ADR-0030 section 11 (2), decided by the maintainer on 2026-11-26: a rating of class
    `ai_generated` or `altered` that holds a word of the table's `denials` is `ambiguous`)."""
    assert factcheck_tags(tags_of(run, row(review(rating)))) == set()


@pytest.mark.parametrize(
    ("rating", "cls"),
    [
        ("Falsely attributed: old photo", "false_context"),
        ("Miscaptioned", "false_context"),
        ("Incorrect", None),
        ("Old photo wrongly dated", "false_context"),
        ("Old photo falsely described as recent", "false_context"),
        ("Unfounded claim: old photo", "false_context"),
        ("Wrongly labelled as a 2024 photo: old photo", "false_context"),
        ("Made With AI", "ai_generated"),
        ("Altered Image", "altered"),
        ("False: AI-generated image", "ai_generated"),
        ("Claims it was AI-generated are false", "ai_generated"),
        ("Incorrect: the image is AI-generated", "ambiguous"),
    ],
)
def test_the_denial_phrases_leave_other_ratings_their_class(rating: str, cls: str | None) -> None:
    """ADR-0030 section 11 (2): the `denials` words are read only for a rating whose class would
    be `ai_generated` or `altered`, so a false-context rating with the same words keeps its
    class and `FACTCHECK_MATCH`. "false" is no denial word ("False: AI-generated image" is an AI
    rating), so "Claims it was AI-generated are false" still gives `FACTCHECK_AI` (stated cost),
    and a real AI rating that holds a denial word gives no tag (stated cost, the safe side)."""
    assert classify_rating(rating) == cls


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


def test_a_body_picture_takes_no_rating_of_a_review_about_another_page(run: RunDir) -> None:
    """R-2 / I25 with ADR-0030 section 11 (3), decided by the maintainer on 2026-11-26: a
    picture of the page other than its lead pictures takes the review's rating only when the
    review's own `url` is the page's final URL. Attack: the page's one review has its own `url`
    on another article of the same fact-checker."""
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
    """ORIGIN_TRACED (B-138 a, b) with R-1 and ADR-0030 section 11 (1), decided by the
    maintainer on 2026-11-26: an earlier (or undated) copy of the picture with a logo at the
    border says the credited earliest copy may not be the first publication; it withholds
    `ORIGIN_TRACED` as it did while classed `edited`."""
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


@pytest.mark.parametrize("rating", ["Made With AI", "Altered Image"])
def test_held_the_review_of_the_page_itself_still_lends_its_rating(
    run: RunDir, rating: str
) -> None:
    """ADR-0030 section 11 (3): the review's `url` and the page's final URL are compared after
    `tie_url`, so the page's own review spelled with `http` still lends its rating to a body
    picture, and a review of another page still tags the lead picture (R-2 changes only the
    body-picture alternative)."""
    own = "http://" + PAGE.removeprefix("https://")
    assert factcheck_tags(tags_of(run, body(review(rating, url=own)))) != set()
    elsewhere = "https://fullfact.org/online/another-article-about-an-ai-image/"
    assert factcheck_tags(tags_of(run, row(review(rating, url=elsewhere)))) != set()


# --- ADR-0030 section 11: attacks on the follow-up change -------------------------------------

HYPHENS = ["-", chr(0x2010), chr(0x2011)]  # hyphen-minus, hyphen, non-breaking hyphen


@pytest.mark.parametrize("hyphen", HYPHENS, ids=["hyphen-minus", "hyphen", "nb-hyphen"])
@pytest.mark.parametrize(
    ("rating", "tag"),
    [
        ("Wrongly{}labelled as AI-generated", C.FACTCHECK_AI),
        ("Falsely{}labeled as AI-generated", C.FACTCHECK_AI),
        ("Incorrectly{}described as a deepfake", C.FACTCHECK_AI),
        ("Wrongly{}labelled as digitally altered", C.FACTCHECK_EDIT),
    ],
    ids=["wrongly-labelled-ai", "falsely-labeled-ai", "incorrectly-described-ai",
         "wrongly-labelled-edit"],
)  # fmt: skip
def test_a_hyphenated_denial_phrase_gives_no_factcheck_tag(
    run: RunDir, rating: str, tag: GateTag, hyphen: str
) -> None:
    """ADR-0030 section 11 (2) with R-3 / I25: a denial written as a hyphenated compound
    ("Wrongly-labelled as AI-generated", a common spelling) gives no tag either (the evidence
    auditor found that phrases with a space missed it; the denial words match at a hyphen)."""
    text = rating.format(hyphen)
    found = factcheck_tags(tags_of(run, row(review(text))))
    assert found == set(), f"{text!r} is {classify_rating(text)} and gives {found}"


def test_a_hyphenated_denial_phrase_never_decides_ai_generated(tmp_path: Any, capsys: Any) -> None:
    """8.1 step 2 with ADR-0030 section 11 (2): a listed fact-checker's page rating its picture
    "Wrongly-labelled as AI-generated" never decides `AI_GENERATED`, the use case section 11 (2)
    was decided to close."""
    result = board_verdict(tmp_path, capsys, "Wrongly-labelled as AI-generated", AI)
    assert result["verdict"] == "UNVERIFIED", result["deciding_gates"]


@pytest.mark.parametrize(
    "rating",
    [
        "Mislabelled as AI-generated",
        "Mislabeled as AI-generated",
        "Erroneously labelled as AI-generated",
        "Mistakenly labelled as AI-generated",
        "Wrongly identified as AI-generated",
        "Wrongly flagged as AI-generated",
        "Labelled AI-generated wrongly",
        "Claims it was digitally altered are baseless",
    ],
)
def test_a_denial_outside_the_decided_phrases_gives_no_factcheck_tag(
    run: RunDir, rating: str
) -> None:
    """R-3 with ADR-0030 section 11 (2) as decided on 2026-11-26 (option (a), after the
    evidence-auditor's question): denial words rather than phrases, so these wordings give no
    tag either."""
    assert factcheck_tags(tags_of(run, row(review(rating)))) == set()


@pytest.mark.parametrize(
    "url",
    [
        PAGE + "?amp=1",
        PAGE.replace("fullfact.org", "FullFact.org"),
        "https://fullfact.org/online/",
        "https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021-x/",
    ],
    ids=["query", "host-case", "parent", "longer-path"],
)
@pytest.mark.parametrize("rating", ["Made With AI", "Altered Image", "Old Photo"])
def test_held_a_review_url_that_differs_after_tie_url_lends_nothing_to_a_body_picture(
    run: RunDir, url: str, rating: str
) -> None:
    """ADR-0030 section 11 (3) / I25: R's `url` is compared with the page's final URL as
    `page_key` spells them (`tie_url`, no fragment, repeated and trailing slashes merged); a
    URL that still differs (a query, the host's case, another path) is another page: the body
    picture takes no rating (fail closed), and the lead picture still takes it."""
    assert factcheck_tags(tags_of(run, body(review(rating, url=url)))) == set()
    assert factcheck_tags(tags_of(run, row(review(rating, url=url)))) != set()


@pytest.mark.parametrize(
    "url",
    [
        PAGE + "#review",
        PAGE.removesuffix("/"),
        PAGE.replace("/online/", "//online/"),
        PAGE + "/",
        "http://" + PAGE.removeprefix("https://") + "#x",
    ],
    ids=["fragment", "no-slash", "double-slash", "two-trailing", "http-and-fragment"],
)
@pytest.mark.parametrize("rating", ["Made With AI", "Altered Image", "Old Photo"])
def test_a_review_url_spelled_otherwise_is_the_page_own(run: RunDir, url: str, rating: str) -> None:
    """ADR-0030 section 11 (3), decided on 2026-11-26 (option (a)): a fragment, repeated
    slashes (Snopes writes `//fact-check/`) and a trailing slash do not make R's `url` another
    page, so the body picture takes the rating."""
    assert factcheck_tags(tags_of(run, body(review(rating, url=url)))) != set()


def test_page_key() -> None:
    """`page_key` merges only what section 11 (3) names; the host and the query stay."""
    assert (
        page_key("https://www.snopes.com//fact-check/x/") == "https://www.snopes.com/fact-check/x"
    )
    assert page_key("http://a.org:80/x//y/#c") == "https://a.org/x/y"
    assert page_key("https://a.org/") == page_key("https://a.org") == "https://a.org"
    assert page_key("https://a.org/?p=1") == "https://a.org?p=1" != page_key("https://a.org/?p=2")
    assert page_key("https://A.org/x") != page_key("https://a.org/x")
    assert page_key(None) is None


def test_held_two_reviews_of_one_class_lend_the_body_picture_only_through_the_page_own(
    run: RunDir,
) -> None:
    """ADR-0030 sections 2 and 11 (3): with two reviews of one class, the body picture takes
    the rating only when one of them is the page's own review; two reviews of other articles
    lend it nothing, whatever their order."""
    elsewhere = "https://fullfact.org/online/another-article-about-an-ai-image/"
    other = review("AI-generated", url=elsewhere, claim="Another claim.")
    own = review("Made With AI")
    assert factcheck_tags(tags_of(run, body(other, own))) == {C.FACTCHECK_AI}
    assert factcheck_tags(tags_of(run, body(own, other))) == {C.FACTCHECK_AI}
    both = (other, review("Made With AI", url=elsewhere + "x/"))
    assert factcheck_tags(tags_of(run, body(*both))) == set()


@pytest.mark.parametrize(
    "overlay",
    [
        candidate("M2", "near_duplicate", "2021-01-01T00:00:00Z", overlay=True),
        candidate("M2", "different", "2019-01-01T00:00:00Z", overlay=True),
        candidate("M2", "crop", None, overlay=True, covers_subject=False,
                  archive_status="unavailable"),
        candidate("M2", "near_duplicate", "2019-01-01T00:00:00Z", overlay=True,
                  near_threshold=True),
    ],
    ids=["same-second", "other-class-earlier", "partial-crop-unavailable", "flagged-earlier"],
)  # fmt: skip
def test_held_any_overlay_row_no_later_or_undated_withholds_origin_traced(
    run: RunDir, overlay: dict[str, Any]
) -> None:
    """ADR-0030 section 11 (1) / I14b: an overlay row archived in the same second as the
    earliest copy, an overlay row whatever class a hand-written record gives it, and one near a
    limit (which still withholds what it would withhold) all withhold `ORIGIN_TRACED`."""
    assert C.ORIGIN_TRACED not in _earliest_tags(run, overlay)


@pytest.mark.parametrize(
    "later",
    [
        candidate("M2", "near_duplicate", "2022-01-01T00:00:00Z", overlay=True),
        candidate("M2", "near_duplicate", None, overlay=True),  # lookup found no capture
        candidate("M2", "near_duplicate", "2019-01-01T00:00:00Z", overlay=False),
        candidate("M2", "near_duplicate", "2019-01-01T00:00:00Z"),  # written before M6-18
    ],
    ids=["overlay-later", "overlay-none", "not-overlay-earlier", "overlay-null-earlier"],
)
def test_held_origin_traced_stands_where_no_overlay_or_edited_row_withholds_it(
    run: RunDir, later: dict[str, Any]
) -> None:
    """Regression check on ADR-0030 section 11 (1): the change withholds `ORIGIN_TRACED` only
    where an `edited` row would. An overlay row archived after the earliest copy, or whose
    lookup found no capture (`none`), and a `near_duplicate` row that is not an overlay row,
    leave the tag."""
    assert C.ORIGIN_TRACED in _earliest_tags(run, later)


# --- ADR-0030 section 11, second round: spelling tricks and page_key ---------------------------

# Default-ignorable combining marks that `strip_invisible` keeps (category Mn): the combining
# grapheme joiner and two Mongolian and Khmer marks. Each renders as nothing, so the word
# reads whole; `irr_common.textnorm._word_char` already names the joiner an invisible joiner.
INVISIBLE_MARKS = [chr(0x034F), chr(0x180B), chr(0x17B4)]


@pytest.mark.parametrize("mark", INVISIBLE_MARKS, ids=["cgj", "mongolian-fvs1", "khmer-aq"])
@pytest.mark.parametrize(
    ("rating", "tag"),
    [
        ("Wrong{}ly labelled as AI-generated", C.FACTCHECK_AI),
        ("Mis{}labelled as AI-generated", C.FACTCHECK_AI),
        ("Claims it was digitally altered are base{}less", C.FACTCHECK_EDIT),
        ("This photo has{}n't been altered", C.FACTCHECK_EDIT),
    ],
    ids=["wrongly", "mislabelled", "baseless", "hasnt"],
)
def test_an_invisible_mark_inside_a_denial_word_gives_no_factcheck_tag(
    run: RunDir, rating: str, tag: GateTag, mark: str
) -> None:
    """ADR-0030 section 11 (2) and R-3 / I25 with `data/factcheck-ratings.json` "matching" ("A
    rating is cleaned (invisible characters removed)"): a denial word with an invisible
    combining mark inside it reads as the denial, yet the mark survives the cleaning, the
    denial or negation pattern misses, and the rating gives `FACTCHECK_AI` or `FACTCHECK_EDIT`
    (bug: `strip_invisible` keeps default-ignorable marks of category Mn)."""
    text = rating.format(mark)
    found = factcheck_tags(tags_of(run, row(review(text))))
    assert found == set(), f"{text!r} is {classify_rating(text)} and gives {found}"


def test_an_invisible_mark_inside_a_denial_word_never_decides_ai_generated(
    tmp_path: Any, capsys: Any
) -> None:
    """8.1 step 2 with ADR-0030 section 11 (2): "Wrong<CGJ>ly labelled as AI-generated", which
    shows as "Wrongly labelled as AI-generated", decides `AI_GENERATED` alone (bug)."""
    rating = "Wrong" + chr(0x034F) + "ly labelled as AI-generated"
    result = board_verdict(tmp_path, capsys, rating, AI)
    assert result["verdict"] == "UNVERIFIED", result["deciding_gates"]


@pytest.mark.parametrize(
    "rating",
    ["Mis-labelled as AI-generated", "Mis" + chr(0x2010) + "labelled as AI-generated",
     "Mis labelled as AI-generated", "Mis-labeled as digitally altered"],
    ids=["hyphen-minus", "hyphen", "space", "edit"],
)  # fmt: skip
def test_a_split_spelling_of_mislabelled_gives_no_factcheck_tag(run: RunDir, rating: str) -> None:
    """ADR-0030 section 11 (2) / I25: "Mis-labelled as AI-generated" is a common spelling of
    the listed denial `mislabel*`; the table lists the split spellings `mis-label*` and
    `mis label*` too (the same word, from the evidence-auditor's attack)."""
    assert factcheck_tags(tags_of(run, row(review(rating)))) == set()


@pytest.mark.parametrize(
    "rating",
    [
        "Faussement présenté comme généré par IA",
        "Fälschlicherweise als KI-generiert bezeichnet",
        "Falsamente etiquetado como generado por IA",
        "Erroneamente descrito como gerado por IA",
    ],
    ids=["fr", "de", "es", "pt"],
)
def test_a_denial_in_another_language_still_gives_factcheck_ai(run: RunDir, rating: str) -> None:
    """ADR-0030 section 11 (2), stated cost (accepted by the maintainer on 2026-11-26): the
    `ai_generated` class reads French, German, Spanish and Portuguese, but `denials` holds
    English words only, so a French "Faussement présenté comme généré par IA" (wrongly
    presented as AI-generated) still gives `FACTCHECK_AI`. Adding the other languages' denial
    words flips this test."""
    assert factcheck_tags(tags_of(run, row(review(rating)))) == {C.FACTCHECK_AI}


@pytest.mark.parametrize(
    "rating",
    ["Old photo falsely described as recent", "Unfounded claim: old photo",
     "Old photo wrongly dated", "Miscaptioned: incorrectly dated", "Nope: old photo"],
)  # fmt: skip
def test_held_a_false_context_rating_with_a_denial_word_keeps_factcheck_match(
    run: RunDir, rating: str
) -> None:
    """ADR-0030 section 11 (2): `denials` is never read for `false_context`, so such a rating
    still gives `FACTCHECK_MATCH` to the lead and the body picture."""
    assert factcheck_tags(tags_of(run, row(review(rating)))) == {C.FACTCHECK_MATCH}
    assert factcheck_tags(tags_of(run, body(review(rating)))) == {C.FACTCHECK_MATCH}


@pytest.mark.parametrize(
    "url",
    [
        PAGE.removesuffix("/") + "%2F",
        PAGE.replace("/online/", "%2Fonline/"),
        PAGE + "%23review",
        PAGE + "?",
        PAGE + "?#x",
        PAGE.replace("fullfact.org", "fullfact.org:8443"),
        PAGE.replace("fullfact.org", "fullfact.org:"),
        PAGE.replace("fullfact.org", "fullfact.org:0443"),
        PAGE.replace("https://", "https://user@"),
        PAGE.replace("https://", "https://fullfact.org:443@"),
        PAGE.replace("https://fullfact.org", "http://fullfact.org:443"),
        PAGE.replace("/", "\\").replace("https:\\\\", "https://"),
        PAGE.replace("fullfact.org", "fullfact.org."),
        PAGE + ";x",
        PAGE + " ",
        "https:" + PAGE.removeprefix("https://"),
    ],
    ids=["encoded-trailing-slash", "encoded-slash", "encoded-hash",
         "empty-query", "empty-query-fragment", "port", "empty-port", "padded-port",
         "userinfo", "userinfo-port", "http-on-443", "backslashes", "trailing-dot-host",
         "path-parameter", "trailing-space", "no-authority"],
)  # fmt: skip
def test_held_page_key_never_merges_what_section_11_does_not_name(run: RunDir, url: str) -> None:
    """ADR-0030 section 11 (3) / I25: `page_key` merges only the scheme spelling and default
    port (`tie_url`), the fragment and repeated or trailing slashes. A review `url` that
    differs in anything else (percent-encoding, an empty query, a port, userinfo, backslashes,
    a trailing dot) is another page, and none of these names the page by its slug either
    (ADR-0031 section 2, M6-27): the body picture takes no rating."""
    assert page_key(url) != page_key(PAGE)
    for rating in ("Made With AI", "Altered Image", "Old Photo"):
        assert factcheck_tags(tags_of(run, body(review(rating, url=url)))) == set()


@pytest.mark.parametrize(
    "url",
    [PAGE.replace("/online/", "/online/./"), PAGE.replace("/online/", "/x/../online/")],
    ids=["dot-segment", "dot-dot"],
)
def test_a_dot_segment_spelling_names_the_page_by_its_slug(run: RunDir, url: str) -> None:
    """ADR-0031 section 2 (M6-27), amending ADR-0030 section 11 (3): `page_key` still keeps dot
    segments, but the review's `url` ends in the page's own article slug, on the same table
    entry with the same (no) query, so the body picture takes the rating by the slug path."""
    assert page_key(url) != page_key(PAGE)
    for rating in ("Made With AI", "Altered Image", "Old Photo"):
        assert factcheck_tags(tags_of(run, body(review(rating, url=url)))) != set()


def test_held_a_review_url_without_a_page_url_lends_nothing() -> None:
    """ADR-0030 section 11 (3): `page_key(None)` is None, but `factcheck_review` refuses a row
    without a final page URL and skips a review without a `url` before comparing keys, so two
    missing URLs are never one page."""
    assert page_key(None) is None
