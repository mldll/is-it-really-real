"""The rating labels met in the M7-06 benchmark runs give their fact-check tags (task M7-09,
acceptance criterion 3; ADR-0030 section 3 and Wording R-3; EVIDENCE-RULES section 7
`FACTCHECK_MATCH`, `FACTCHECK_AI`).

The rows are written by hand in the documented `irr.match/1` format (the helpers of
`tests/test_gates_factcheck_match.py`), in the shape the M7-06 runbook records for the two misses:
a Lead Stories review page whose own lead picture matched the subject as `resized` (0001) or
`recompressed` (0003), with ClaimReview markup rated "Nothing New" or "Predates It", and the
record's `tools.factcheck_ratings_sha256` of the current table. No M7-06 run is read (they stay
on the maintainer's machine); the URLs below are placeholders on the publisher's domain.
"""

from typing import Any

import pytest
from irr_common.board_gates import GateTag
from irr_common.factcheck_rules import publisher_for
from irr_common.rundir import RunDir

from tests.gate_records import RUN_ID, make_run
from tests.test_gates_factcheck_match import review, row, tags_of

C = GateTag
FACTCHECK = {C.FACTCHECK_MATCH, C.FACTCHECK_AI, C.FACTCHECK_EDIT}
PAGE = "https://leadstories.com/hoax-alert/2026/04/fact-check-placeholder-review.html"
LEAD = "https://leadstories.com/assets_c/2026/04/placeholder-thumb-900xauto.jpg"
CLAIM = "A photo shows the event described in the post."


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m7-09-ratings") / RUN_ID)


def lead_stories_row(rating: str, cls: str, **fields: Any) -> dict[str, Any]:
    """The lead picture of a Lead Stories review page carrying one ClaimReview rated `rating`."""
    values: dict[str, Any] = {
        "page_url": PAGE, "page_final_url": PAGE, "image_url": LEAD, "image_final_url": LEAD,
        "image_requested_url": LEAD, "page_lead_image_urls": [LEAD], "class": cls,
        "phash_distance": 0, "dhash_distance": 1,
    }  # fmt: skip
    values.update(fields)
    return row(review(rating, url=PAGE, claim=CLAIM), **values)


def test_lead_stories_is_a_listed_publisher() -> None:
    assert publisher_for(PAGE) is not None


@pytest.mark.parametrize(
    ("rating", "cls", "tag"),
    [
        ("Nothing New", "resized", C.FACTCHECK_MATCH),  # bench-held-0001
        ("Predates It", "recompressed", C.FACTCHECK_MATCH),  # bench-held-0003
        ("Predates It", "resized", C.FACTCHECK_MATCH),
        ("AI Made It", "resized", C.FACTCHECK_AI),  # bench-held-0006's label
        ("AI Clip", "recompressed", C.FACTCHECK_AI),  # bench-dev-0009's label (B-259)
    ],
)
def test_the_misses_rows_now_carry_the_tag(
    run: RunDir, rating: str, cls: str, tag: GateTag
) -> None:
    assert tags_of(run, lead_stories_row(rating, cls)) == {C.NEAR_DUP, tag}


@pytest.mark.parametrize("rating", ["Nothing New", "Predates It", "AI Made It", "AI Clip"])
@pytest.mark.parametrize(
    "fields",
    [
        {"class": "different"},  # bench-dev-0009's rows: the review's picture is marked up
        {"near_threshold": True},
        {"page_claim_reviews_complete": False},
        {"page_origin_basis": "same_domain"},
        {"page_final_url": "https://leadstories.com/another-page.html"},
    ],
    ids=["different", "near-a-limit", "incomplete", "same-domain", "another-page"],
)
def test_the_existing_conditions_still_hold(
    run: RunDir, rating: str, fields: dict[str, Any]
) -> None:
    assert not tags_of(run, lead_stories_row(rating, "resized", **fields)) & FACTCHECK


@pytest.mark.parametrize("rating", ["Nothing New", "AI Clip"])
def test_a_record_of_the_previous_table_gives_no_tag(run: RunDir, rating: str) -> None:
    """A record written under another ratings table (as the M7-06 runs were) is not re-read
    with the new one: its hash differs, so the gate gives none of the three tags."""
    found = tags_of(run, lead_stories_row(rating, "resized"), factcheck_ratings_sha256="0" * 64)
    assert not found & FACTCHECK


@pytest.mark.parametrize(
    ("rating", "other"),
    [("Nothing New", "AI Clip"), ("Predates It", "AI Made It"), ("AI Clip", "Not AI Clip")],
)
def test_two_reviews_of_different_classes_give_no_tag(run: RunDir, rating: str, other: str) -> None:
    candidate = lead_stories_row(rating, "resized")
    candidate["page_claim_reviews"].append(review(other, url=PAGE, claim="Another claim."))
    assert not tags_of(run, candidate) & FACTCHECK
