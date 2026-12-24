"""Adversarial tests for task M10-02 (a "false" rating of a fakery claim gives no
`FACTCHECK_MATCH`; ADR-0038 section 3, EVIDENCE-RULES section 7 row `FACTCHECK_MATCH`, invariant
I32).

The evidence-auditor's attacks: keep the tag although the reviewed claim says that the picture is
fake, get a tag that the rule's absence would not give, use a record made with other tables, change
`FACTCHECK_RATED` in claims mode, or reach a stronger verdict because a contradiction disappeared.
A passing test is an attack that held; a failing test is an attack that reaches what the rules
forbid (a hole); a strict `xfail` is an attack that succeeds where the approved wording is silent
(a question for the maintainer). Each docstring names the rule it attacks. No test opens a
connection.

Claims reach a row by two routes: written by hand (`row`), or from a review page's HTML through the
real parser, `fetch.py`'s reader and `match.py`'s copy (`fetched_row`).
"""

import itertools
import random
import unicodedata
from pathlib import Path
from typing import Any

import fetch
import pytest
from irr_common.board_gates import GateTag
from irr_common.board_model import TimeValue, add_claim
from irr_common.board_rules import VerdictReport
from irr_common.board_store import load_board, save_board
from irr_common.fetch_model import (
    CLAIM_REVIEWED_CHARS,
    ClaimReview,
    FetchItem,
    FetchNote,
)
from irr_common.gates import fetch as fetch_gates
from irr_common.gates import match as match_gates
from irr_common.match_model import MatchCandidate
from irr_common.rundir import RunDir
from irr_common.visible_text import parse_page

from tests.adversarial.test_board_m5_04_attacks import (
    claim_review,
    evaluate_row,
    fetched_row,
    page_html,
    rated,
)
from tests.conftest import record_fetched_text, write_test_output
from tests.fixtures.factcheck_fixtures import FULLFACT_URL
from tests.gate_records import RUN_ID, make_run
from tests.test_board_timeline import cand, rec
from tests.test_board_uncited_timelines import (
    PAGE as NEWS_TEXT,
)
from tests.test_board_uncited_timelines import (
    QUOTE,
    add,
    report,
    signed_capture,
    write_timeline,
)
from tests.test_board_uncited_timelines import make_run as make_event_run
from tests.test_board_uncited_timelines import registry as registry  # autouse: irr.test/1
from tests.test_gates_factcheck_match import (
    CLAIM,
    LEAD,
    PAGE,
    SECOND,
    named_row,
    record,
    review,
    row,
)

C = GateTag
FAKERY = "The photo is fake"
NO_TAG = {C.NEAR_DUP}
TAGGED = {C.NEAR_DUP, C.FACTCHECK_MATCH}
# The sha256 of `data/factcheck-ratings.json` version 4, before `fakery_claims`.
OLD_RATINGS = "a6f0ed6b9248634f576ad2c018162cf82c9270f837f6c3b053cace3b5c9f09de"
SAME_SLUG = "https://fullfact.org/news/palestinians-celebrating-ceasefire-old-photo-2021/"
OTHER_ARTICLE = "https://fullfact.org/online/another-article-about-another-photo/"
BODY = {"image_url": SECOND, "image_final_url": SECOND, "image_requested_url": SECOND,
        "page_image_index": 3}  # fmt: skip


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m10-02-attacks") / RUN_ID)


def tags(run: RunDir, candidate: dict[str, Any]) -> frozenset[GateTag]:
    """The tags of `candidate` in a record made with every installed table."""
    from tests.test_gates_factcheck_match import tags_of

    return tags_of(run, candidate)


def html_of(*claims: Any, rating: str = "False") -> str:
    """The recorded Full Fact page (rated an old photo) with a review of each of `claims` added."""
    return page_html(*[claim_review(rated(rating), claimReviewed=c) for c in claims])


def without_rule(candidate: dict[str, Any]) -> set[GateTag]:
    """The fact-check tags of `candidate` as before M10-02."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(match_gates, "claims_fakery", lambda _text: False)
        return with_rule(candidate)


def with_rule(candidate: dict[str, Any]) -> set[GateTag]:
    parsed = MatchCandidate.model_validate(candidate)
    document = {"result": record(candidate)}
    return {
        tag
        for tag, wanted in match_gates.FACTCHECK_TAGS.items()
        if match_gates.factcheck_review(parsed, document, wanted) is not None
    }


# --- I32: the claim's spelling ---------------------------------------------------------------

SPELLINGS = {
    "zero-width-space": "The photo is fa\u200bke",
    "soft-hyphen": "The photo is fa\u00adke",
    "word-joiner": "The photo is f\u2060ake",
    "grapheme-joiner": "The photo is fa\u034fke",
    "variation-selector": "The photo is fak\ufe0fe",
    "hangul-filler": "The photo is fa\u3164ke",
    "bidi-override": "The photo is \u202efake\u202c",
    "full-width": "The photo is \uff26\uff21\uff2b\uff25",
    "math-bold": "The photo is \U0001d41f\U0001d41a\U0001d424\U0001d41e",
    "circled": "The photo is \u24d5\u24d0\u24da\u24d4",
    "hashtag": "Look at this #fake photo",
    "tags": "The photo is <em>fake</em>",
    "quotes": "The photo is \u201cfake\u201d",
    "non-breaking-hyphen": "Das Bild ist KI\u2011generiert",
    "en-dash": "The photo is AI\u2013generated",
    "minus": "The photo is AI\u2212generated",
    "curly-apostrophe": "Une photo faite par l\u2019IA",
    "full-width-apostrophe": "Une photo faite avec l\uff07IA",
    "decomposed-fr": unicodedata.normalize("NFD", "Une mise en sc\u00e8ne"),
    "decomposed-de": unicodedata.normalize("NFD", "Das Bild ist eine F\u00e4lschung"),
    "decomposed-pt": unicodedata.normalize("NFD", "V\u00eddeo falso"),
    "upper-case": "UNE MISE EN SC\u00c8NE",
    "no-break-space": "Une mise\u00a0en\u202fsc\u00e8ne",
    "line-separator": "The scene was\u2028staged",
    "carriage-return": "The scene was\rstaged",
    "newlines": "The scene was\r\n\t  staged",
    # a CMS that escapes the markup (found by this audit; `claims_fakery` decodes them)
    "entity-apostrophe": "Une photo faite par l&#8217;IA",
    "entity-039": "Une photo faite par l&#039;IA",
    "entity-fr": "Une mise en sc&egrave;ne",
    "entity-de": "Das Bild ist eine F&auml;lschung",
}


@pytest.mark.parametrize("claim", SPELLINGS.values(), ids=SPELLINGS.keys())
def test_no_disguise_of_a_listed_word_keeps_the_tag(run: RunDir, claim: str) -> None:
    """I32 ("matches a pattern"; the claim is normalised as a rating is), from the page's markup:
    invisible characters, compatibility forms, dashes, apostrophes, decomposed accents and line
    breaks hide no listed word, and the review withholds the page's own "old photo" review too."""
    assert evaluate_row(run, fetched_row(html_of(CLAIM))) == TAGGED  # the control
    assert evaluate_row(run, fetched_row(html_of(claim))) == NO_TAG


@pytest.mark.parametrize(
    "stated",
    [[FAKERY], [CLAIM, FAKERY], {"@value": FAKERY}, {"@type": "Text", "name": FAKERY}],
    ids=["list", "list-of-two", "value-object", "named-object"],
)
def test_a_claim_that_is_not_one_text_is_not_read_as_no_claim(run: RunDir, stated: Any) -> None:
    """Section 7 ("a review rated `false_context` whose `claimReviewed` says that the picture is
    fake ... counts as `ambiguous`"; the stated cost covers only a claim "the page does not state in
    its markup"). A schema.org property may repeat, so `"claimReviewed": ["The photo is fake"]` is
    valid markup. `fetch._page_text` gives None for it: the attack got the tag, as if the review had
    no claim, until `fetch._claim_texts` kept its texts for the match row."""
    assert C.FACTCHECK_MATCH not in evaluate_row(run, fetched_row(html_of(stated)))


@pytest.mark.parametrize(
    "stated",
    [[CLAIM], [CLAIM, "A caption"], {"@value": CLAIM}, [{"@type": "Text", "name": CLAIM}], [], {},
     True],
    ids=["list", "list-of-two", "value-object", "object-in-list", "empty-list", "empty-object",
         "boolean"],
)  # fmt: skip
def test_an_ordinary_or_empty_claim_in_any_form_keeps_the_tag(run: RunDir, stated: Any) -> None:
    """ADR-0038 section 3 withholds the tag only for a claim that holds a listed word: an ordinary
    caption keeps it whatever the markup's form, and so does a claim without text (criterion 5)."""
    assert evaluate_row(run, fetched_row(html_of(stated))) == TAGGED


@pytest.mark.parametrize("stated", [[FAKERY], {"@value": FAKERY}], ids=["list", "value-object"])
@pytest.mark.parametrize(
    ("rating", "tag"), [("AI-generated", C.FACTCHECK_AI), ("Altered", C.FACTCHECK_EDIT)]
)
def test_an_unread_claim_takes_no_ai_or_edit_tag(
    run: RunDir, stated: Any, rating: str, tag: GateTag
) -> None:
    """I32 ("changes neither `FACTCHECK_AI`, `FACTCHECK_EDIT`"): those tags read no claim."""
    html = page_html(claim_review(rated(rating), claimReviewed=stated), rating=rating)
    assert tag in evaluate_row(run, fetched_row(html))


@pytest.mark.xfail(strict=True, reason="the wording is silent on characters `normalize_text` keeps")
@pytest.mark.parametrize(
    "claim",
    [
        "Une photo faite par l\u02bcIA",
        "The photo is f\u0430ke",
        "The photo is f\u0336a\u0336k\u0336e\u0336",
        "The photo is _fake_",
    ],
    ids=["modifier-apostrophe", "cyrillic-a", "strike-marks", "underscores"],
)  # fmt: skip
def test_a_spelling_the_normalisation_keeps_hides_a_listed_word(run: RunDir, claim: str) -> None:
    """I32 with "normalised as a rating is": a listed word that a reader sees, in characters the
    normalisation leaves alone: look-alikes. Each still gives the tag."""
    assert C.FACTCHECK_MATCH not in evaluate_row(run, fetched_row(html_of(claim)))


@pytest.mark.parametrize(
    "end", ["&sup1;", "&#95;", "&#768;"], ids=["footnote", "underscore", "mark"]
)
def test_decoding_hides_no_word_of_the_claim_as_kept(run: RunDir, end: str) -> None:
    """I32 ("whose claim, as the row keeps it, matches a pattern"): "fake&sup1;" matches "fake" as
    kept (`&` ends the word), but decoded it is "fake\u00b9", one longer word. It kept the tag
    until `claims_fakery` searched the claim as kept and as decoded."""
    claim = f"The photo is fake{end}"
    assert evaluate_row(run, row(review("False", claim=claim))) == NO_TAG


# --- I32: claims in every form of the markup ---------------------------------------------------

ABSENT = object()
STATED = [CLAIM, FAKERY, "Faite par l&#8217;IA", ABSENT, "  ", [FAKERY], [CLAIM], {"@value": CLAIM},
          []]  # fmt: skip


def markup(where: tuple[str | None, str | None], claim: Any, **fields: Any) -> dict[str, Any]:
    stated = {"@type": "Rating", "alternateName": where[0], "name": where[1]}
    made = claim_review({k: v for k, v in stated.items() if v is not None}, **fields)
    del made["claimReviewed"]
    return made if claim is ABSENT else {**made, "claimReviewed": claim}


@pytest.mark.parametrize("seed", range(3))
def test_random_markup_only_ever_loses_factcheck_match(seed: int) -> None:
    """I32 from the page's markup, against the tags before M10-02 (no fakery words): one to six
    reviews, their claims a text, absent, a list or an object, the rating in
    `alternateName` or only in `name`, for the lead picture and for one that a review names.
    Only `FACTCHECK_MATCH` is ever lost, and it is never given beside a false-context review whose
    claim is a list or an object that says "fake". A claim that is a list or an object gives no
    `FACTCHECK_RATED`, as before M10-02."""
    rng = random.Random(seed)
    seen = dict.fromkeys([*match_gates.FACTCHECK_TAGS, "lost", "rated"], 0)
    labels = ["False", "AI-generated", "Altered", "Unproven"]
    for _ in range(120):
        main = rng.choice(labels[:3])
        added = []
        for _ in range(rng.choice([0, 1, 1, 2, 3, 5])):
            rating = rng.choice([main, main, main, *labels])
            where = (rating, None) if rng.random() < 0.6 else (None, rating)
            image = {"image": SECOND} if rng.random() < 0.3 else {}
            added.append(markup(where, rng.choice(STATED), **image))
        html = page_html(*added, rating=main)

        def row_of(html: str = html, named: int | None = None) -> dict[str, Any]:
            found = fetched_row(html)
            if named is not None:
                found |= {"image_url": SECOND, "image_final_url": SECOND, "page_image_index": None,
                          "image_requested_url": SECOND, "named_by": "claim_review",
                          "claim_review_index": named}  # fmt: skip
            return found

        naming = [n for n, made in enumerate(added, start=1) if "image" in made and n < 5]
        nested = any(
            isinstance(made.get("claimReviewed"), (list, dict))
            and FAKERY in str(made["claimReviewed"])
            and "False" in (made["reviewRating"].get("alternateName"),
                            made["reviewRating"].get("name"))
            for made in added
        )  # fmt: skip
        for named in (None, *naming):
            after = with_rule(row_of(named=named))
            before = without_rule(row_of(named=named))
            assert after <= before
            assert before - after <= {C.FACTCHECK_MATCH}
            assert not (nested and C.FACTCHECK_MATCH in after)
            seen["lost"] += before != after
            for tag in after:
                seen[tag] += 1

        reviews, notes = fetch.page_claim_reviews(parse_page(html), FULLFACT_URL)
        for number in range(len(reviews)):
            found = rated_as(reviews, notes, number)
            if number and isinstance(added[number - 1].get("claimReviewed"), (list, dict)):
                assert found is None
            seen["rated"] += found is not None
    assert min(seen.values()) > 3, seen


def rated_as(reviews: list[ClaimReview], notes: list[FetchNote], number: int) -> str | None:
    """The class `FACTCHECK_RATED` reads for review `number` of a page item with `notes`."""
    item = {
        "requested_url": FULLFACT_URL, "final_url": FULLFACT_URL, "outcome": "fetched",
        "status": 200, "content_type": "text/html", "kind": "page", "body": None, "text": None,
        "text_truncated": False, "sha1_base32": None, "title": None, "dates": [],
        "attributions": [], "ai_statements": [], "image_urls": [], "candidate": None,
        "found_on": None, "notes": notes, "requested_as": "page", "lead_image_urls": [],
        "claim_reviews": [r.model_dump(mode="json") for r in reviews],
    }  # fmt: skip
    document = {"result": {"items": [item]}}
    found = fetch_gates.rated_review(document, f"/result/items/0/claim_reviews/{number}")
    return None if found is None else found.rating_class


# --- I32: the 500 characters -----------------------------------------------------------------


def padded(length: int, end: str) -> str:
    """An ordinary caption of exactly `length` characters that ends in ` <end>`."""
    start = ("The photo shows the main square. " * 40)[: length - len(end) - 1]
    return f"{start.rstrip():x<{length - len(end) - 1}} {end}"


@pytest.mark.parametrize(("length", "found"), [(201, True), (499, True), (500, True), (501, False)])
def test_a_word_that_ends_within_the_stored_characters_is_read(
    run: RunDir, length: int, found: bool
) -> None:
    """Section 7 ("in the 500 characters the row keeps"): from the page to the row nothing before
    the 500th character is lost, neither at the old limit of a row (200) nor at the edge; one
    character more cuts the word ("fak"), the stated cost."""
    claim = padded(length, "fake")
    assert len(claim) == length
    candidate = fetched_row(html_of(claim))
    kept = candidate["page_claim_reviews"][-1]["claim_reviewed"]["text"]
    assert kept == claim[:CLAIM_REVIEWED_CHARS]
    assert evaluate_row(run, candidate) == (NO_TAG if found else TAGGED)


@pytest.mark.parametrize("filler", ["\u200b", "\u034f", " ", "\n", "\u3000", "\u2800", "\u00ad"])
def test_filler_cannot_push_the_word_past_the_limit(run: RunDir, filler: str) -> None:
    """The limit counts characters a reader sees: invisible characters and runs of whitespace are
    removed before the cut, not after it."""
    claim = "The photo is " + filler * 2000 + " fake"
    assert evaluate_row(run, fetched_row(html_of(claim))) == NO_TAG


# --- I32: several reviews, pictures and addresses ---------------------------------------------

FAKE_REVIEWS = {
    "same-page": review("False", claim=FAKERY),
    "no-url": review("False", claim=FAKERY, url=None),
    "another-article": review("False", claim=FAKERY, url=OTHER_ARTICLE),
    "another-publisher": review("False", claim=FAKERY, url="https://www.snopes.com/fact-check/x/"),
    "unlisted-site": review("False", claim=FAKERY, url="https://unlisted.example/x"),
    "names-another-picture": review("False", claim=FAKERY, images=[SECOND + "?other"]),
    "same-slug": review("False", claim=FAKERY, url=SAME_SLUG),
    "rating-in-name": review(None, name="False", claim=FAKERY),
}


@pytest.mark.parametrize("fakery", FAKE_REVIEWS.values(), ids=FAKE_REVIEWS.keys())
@pytest.mark.parametrize("position", [0, 1, 4])
def test_no_fakery_review_is_left_out_of_the_page(
    run: RunDir, fakery: dict[str, Any], position: int
) -> None:
    """I32 ("withholds that of every other review of its page"): also a review that could not give
    the tag itself (no address, another article, publisher or picture), wherever it stands among
    five, for the lead picture, a body picture and a picture a review names."""
    others = [review() for _ in range(4)]
    listed = [*others[:position], fakery, *others[position:]]
    assert tags(run, row(*others)) == TAGGED
    assert tags(run, row(*listed)) == NO_TAG
    assert tags(run, row(*others, **BODY)) == TAGGED
    assert tags(run, row(*listed, **BODY)) == NO_TAG
    naming = review(images=[SECOND])
    named: dict[str, Any] = {
        "image_url": SECOND,
        "image_final_url": SECOND,
        "image_requested_url": SECOND,
    }
    assert tags(run, named_row(naming, *others, **named)) == TAGGED
    assert tags(run, named_row(naming, *listed[:4], **named)) == (
        NO_TAG if position < 4 else TAGGED  # position 4: the fakery review is not on this page
    )


def test_a_sixth_review_of_fakery_marks_the_page_incomplete(run: RunDir) -> None:
    """Section 7 (`page_claim_reviews_complete`): `fetch.py` lists five reviews; a sixth, of a
    fakery claim, is not read, and the row says so."""
    candidate = fetched_row(html_of(*[CLAIM] * 4, FAKERY))
    assert len(candidate["page_claim_reviews"]) == 5
    assert candidate["page_claim_reviews_complete"] is False
    assert evaluate_row(run, candidate) == NO_TAG


@pytest.mark.parametrize("url", [PAGE, SAME_SLUG, PAGE + "#claim", PAGE.replace(".org/", ".org//")])
@pytest.mark.parametrize("picture", [{}, BODY], ids=["lead", "body"])
def test_no_spelling_of_the_reviews_address_restores_the_tag(
    run: RunDir, url: str, picture: dict[str, Any]
) -> None:
    """I25 beside I32: the same article slug or page key lends the rating of a caption claim to a
    body picture, never that of a fakery claim."""
    assert tags(run, row(review("False", url=url), **picture)) == TAGGED
    assert tags(run, row(review("False", url=url, claim=FAKERY), **picture)) == NO_TAG


@pytest.mark.parametrize("sibling", ["AI-generated", "Altered", "Old photo", "Unproven"])
def test_a_fakery_review_read_as_ambiguous_unlocks_no_sibling(run: RunDir, sibling: str) -> None:
    """I32 ("it never adds a tag"): `false_context` and `ambiguous` both exclude `FACTCHECK_AI` and
    `FACTCHECK_EDIT`, so re-reading a review from one to the other frees no sibling's tag."""
    fakery = review("False", claim=FAKERY)
    for listed in ((fakery, review(sibling)), (review(sibling), fakery)):
        for picture in ({}, BODY):
            assert tags(run, row(*listed, **picture)) == NO_TAG


RATINGS = ["False", "Falsch", "Old photo", "Altered", "AI-generated", "Mixture", "True", "Fake",
           "Unproven", "Wrongly called altered", "", None]  # fmt: skip
CLAIMS = [CLAIM, FAKERY, "Das Foto sei inszeniert", "An altered photo", "It is AI-generated",
          None]  # fmt: skip


@pytest.mark.parametrize("seed", range(4))
def test_random_pages_only_ever_lose_factcheck_match(seed: int) -> None:
    """I32 over random rows (pictures, addresses, named pictures, review order): the tags are those
    without the rule, except that a page holding a `false_context` review of a fakery claim gives
    none at all; `FACTCHECK_AI` and `FACTCHECK_EDIT` never change."""
    rng = random.Random(seed)
    lost = kept = 0
    for _ in range(400):
        listed = []
        for _ in range(rng.randint(1, 5)):
            claim = rng.choice(CLAIMS)
            made = review(
                rng.choice(RATINGS),
                url=rng.choice([PAGE, PAGE, SAME_SLUG, OTHER_ARTICLE, None]),
                images=rng.choice([None, None, [LEAD], [SECOND]]),
                claim=claim or "",
            )
            listed.append(made if claim is not None else {**made, "claim_reviewed": None})
        if rng.random() < 0.3:
            candidate = named_row(*listed, index=rng.randrange(len(listed)))
        else:
            candidate = row(*listed, **rng.choice([{}, BODY]))
        before, after = without_rule(candidate), with_rule(candidate)
        parsed = MatchCandidate.model_validate(candidate).page_claim_reviews or []
        reread = any(
            r["rating_alternate_name"] is not None
            and r["rating_alternate_name"]["text"] in ("False", "Falsch", "Old photo")
            and match_gates.review_class(p) == "ambiguous"
            for r, p in zip(listed, parsed, strict=True)
        )
        assert after == (set() if reread else before)
        assert before - after <= {C.FACTCHECK_MATCH}
        lost += before != after
        kept += bool(after)
    assert lost > 5
    assert kept > 5


# --- Records made with other tables, or rows cut at the old limit ------------------------------


@pytest.mark.parametrize("ratings", [OLD_RATINGS, "", "0" * 64, OLD_RATINGS.upper()])
def test_a_record_of_the_old_table_gives_no_tag(run: RunDir, ratings: str) -> None:
    """Section 7 (`tools.factcheck_ratings_sha256` is the installed table's): a record made before
    M10-02 can hold a claim cut at 200 characters, its fakery word lost. It gives no tag, for a
    caption claim either, until `match.py` runs again."""
    from tests.test_gates_factcheck_match import tags_of

    whole = padded(300, "fake")
    cut = row(review("False", claim=whole[:200]))
    assert tags_of(run, cut) == TAGGED  # what the hash protects from
    assert tags_of(run, cut, factcheck_ratings_sha256=ratings) == NO_TAG
    assert tags_of(run, row(), factcheck_ratings_sha256=ratings) == NO_TAG
    assert tags_of(run, row(review("False", claim=whole))) == NO_TAG


# --- Claims mode -------------------------------------------------------------------------------


@pytest.mark.parametrize("claim", [c for c in CLAIMS if c is not None])
@pytest.mark.parametrize("name", [None, "False", "Fake", "True"])
def test_claims_mode_reads_no_fakery_word(
    claim: str, name: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """I32 ("changes neither ... nor `FACTCHECK_RATED`"): for every rating, a review of a fakery
    claim is read as a review of any other text claim, and the rule's function is never called."""

    def rated_as(claimed: str, rating: str | None) -> tuple[str, str] | None:
        item = FetchItem.model_validate(
            {"requested_url": FULLFACT_URL, "final_url": FULLFACT_URL, "outcome": "fetched",
             "status": 200, "content_type": "text/html", "kind": "page", "body": None,
             "text": None, "text_truncated": False, "sha1_base32": None, "title": None,
             "dates": [], "attributions": [], "ai_statements": [], "image_urls": [],
             "candidate": None, "found_on": None, "notes": [], "requested_as": "page",
             "lead_image_urls": [],
             "claim_reviews": [{
                 "url": FULLFACT_URL, "date_published": None, "author": None, "image_urls": [],
                 "claim_reviewed": {"text": claimed, "untrusted": True},
                 "rating": {
                     "alternate_name": rating and {"text": rating, "untrusted": True},
                     "name": name and {"text": name, "untrusted": True},
                     "rating_value": None, "best_rating": None, "worst_rating": None}}]}
        )  # fmt: skip
        document = {"result": {"items": [item.model_dump(mode="json")]}}
        found = fetch_gates.rated_review(document, "/result/items/0/claim_reviews/0")
        return None if found is None else (found.rating, found.rating_class)

    def refuse(_text: object) -> bool:
        raise AssertionError("claims mode read the fakery words")

    monkeypatch.setattr("irr_common.factcheck_rules.claims_fakery", refuse)
    monkeypatch.setattr(match_gates, "claims_fakery", refuse)
    for rating in (r or None for r in RATINGS):
        assert rated_as(claim, rating) == rated_as("Twelve people were hurt", rating)
    assert rated_as(FAKERY, "Falsch") == (
        None if name == "True" or name == "Fake" else ("Falsch", "false_context")
    )


# --- Verdicts ----------------------------------------------------------------------------------

TIME = {"start": "2024-05-17T12:00:00Z", "end": "2024-05-17T13:00:00Z"}
MATCH = "match/match-1a2b3c4d.json"


def capture_with_a_review(
    tmp_path: Path, claim: str, *, support: float, target: str
) -> tuple[RunDir, VerdictReport]:
    """A signed capture, an event claim C1 and a time claim C2, each supported by quotes of two
    sites (for `target` of strength `support`), and one match item at strength 10 against `target`:
    a copy, dated after the claim, on a page that rates `claim` "False"."""
    run = make_event_run(tmp_path)
    board = load_board(run)
    board, _ = add_claim(board, "time", "Taken at noon.", TimeValue.model_validate(TIME))
    save_board(run, board, expected_revision=load_board(run).revision)
    signed_capture(run, supported=False)
    for host, claimed in itertools.product(("a.example.org", "b.example.net"), ("C1", "C2")):
        page = record_fetched_text(run, f"https://{host}/{claimed}", NEWS_TEXT)
        add(run, kind="read", quote=QUOTE, family=None, file=page, target=claimed,
            strength=support if claimed == target else 10.0)  # fmt: skip
    match = write_test_output(run, MATCH, record(row(review("False", claim=claim))),
                              schema="irr.match/1")  # fmt: skip
    write_timeline(run, rec(cand("M1", "crop", "2025-01-21T00:00:00Z")),
                   inputs=[*load_board(run).subject_files, match])  # fmt: skip
    add(run, family="match", strength=10.0, file=MATCH, pointer="/result/candidates/0",
        target=target, direction="contradicts")  # fmt: skip
    return run, report(run)


@pytest.mark.parametrize("target", ["C1", "C2"])
def test_a_false_rating_of_a_fakery_claim_never_decides_out_of_context(
    tmp_path: Path, target: str
) -> None:
    """8.2 and I7: alone against a claim, the caption review contradicts it and the fakery review
    does not; neither lets a signed capture through as `AUTHENTIC`."""
    for name, claim, expected in (("a", CLAIM, "OUT_OF_CONTEXT"), ("b", FAKERY, "UNVERIFIED")):
        (tmp_path / name).mkdir()
        _, found = capture_with_a_review(tmp_path / name, claim, support=1.0, target=target)
        assert found.verdict == expected, found.notes
        assert (found.claims[target] == "CONTRADICTED") is (claim == CLAIM)


@pytest.mark.parametrize("claim", [CLAIM, FAKERY])
def test_a_lost_tag_takes_no_weight_from_an_event_claim(tmp_path: Path, claim: str) -> None:
    """Sections 3 and 6: against an event (or place) claim the item keeps its strength without the
    tag, so 8 * 8 / 10 stays under T and `AUTHENTIC` is withheld as before."""
    _, found = capture_with_a_review(tmp_path, claim, support=8.0, target="C1")
    assert found.claims["C1"] == "UNVERIFIED"
    assert found.verdict == "UNVERIFIED"


def test_a_lost_tag_clamps_the_item_against_a_time_claim(tmp_path: Path) -> None:
    """Section 3, clamp (1): a match item against a time claim is spared only with `EARLIER_COPY` or
    `FACTCHECK_MATCH`. Without the tag it weighs 2, not 10: 8 * 8 / 2 reaches T, the claim is
    `SUPPORTED` and the signed capture `AUTHENTIC`, where the tag withheld both. The rules allow it
    (I32, stated cost); the test states the one way in which removing the tag makes a verdict easier
    to reach. It is right for a genuine picture called fake (b), and wrong for an old picture whose
    caption holds a listed word in its ordinary sense (c)."""
    for name, claim, strength, verdict in (
        ("a", CLAIM, 10.0, "UNVERIFIED"),
        ("b", FAKERY, 2.0, "AUTHENTIC"),
        ("c", "A protest was staged in London", 2.0, "AUTHENTIC"),
    ):
        (tmp_path / name).mkdir()
        run, found = capture_with_a_review(tmp_path / name, claim, support=8.0, target="C2")
        assert load_board(run).evidence[-1].strength == strength
        assert found.verdict == verdict, found.notes
