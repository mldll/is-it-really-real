"""A review page named by its article slug (task M6-27; ADR-0031 section 2, amending ADR-0030
section 11 (3); EVIDENCE-RULES section 7 `FACTCHECK_MATCH`, `FACTCHECK_AI`, `FACTCHECK_EDIT`,
invariant I25).

A review's own `url` and its page's final URL name one page when their `page_key`s are equal
(as before), or by the slug path: both hosts under one fact-checker table entry, the query
exact, and the same last non-empty path segment, an article slug (not generic, at least
`min_slug_chars` long). The slug path applies only to a match record whose
`tools.factcheck_slugs_sha256` is the installed table's.

Match rows are written by hand (`tests/test_gates_factcheck_match.py` helpers) and evaluated by
the real `irr.match/1` predicate; the verdict is derived by `board.py` from such a record.
"""

import json
from typing import Any

import board
import pytest
from irr_common.board_gates import GateTag
from irr_common.factcheck_rules import (
    GENERIC_SLUGS_PATH,
    SlugTable,
    _parse_generic_slugs,
    factcheckers_sha256,
    generic_slugs,
    generic_slugs_sha256,
    is_article_slug,
    ratings_sha256,
)
from irr_common.gates.match import page_key, same_article
from irr_common.hashing import sha256_bytes
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.gate_records import RUN_ID, SUBJECT, evaluate, make_run
from tests.test_board_verdict import registry  # noqa: F401 (registry: autouse)
from tests.test_gates_factcheck_match import POINTER, review, row
from tests.test_match import cli

C = GateTag
FACTCHECK = {C.FACTCHECK_MATCH, C.FACTCHECK_AI, C.FACTCHECK_EDIT}
SCHEMA = "irr.match/1"

# Keyless R5 of M6-12 tier A (F3): the page reached under Lead Stories' label host, the
# review's own `url` under the registrable domain with the label as the first path segment.
SLUG = "fact-check-photo-does-not-show-a-plane-on-fire-it-is-ai-generated.html"
PAGE = f"https://hoax-alert.leadstories.com/2026/02/{SLUG}"
OWN = f"https://leadstories.com/hoax-alert/2026/02/{SLUG}"
LEAD = "https://hoax-alert.leadstories.com/wp-content/uploads/2026/02/stamped-lead.jpg"
BODY = "https://hoax-alert.leadstories.com/wp-content/uploads/2026/02/the-subject.jpg"

RATINGS = [
    ("Made With AI", C.FACTCHECK_AI),
    ("Altered Image", C.FACTCHECK_EDIT),
    ("Old Photo", C.FACTCHECK_MATCH),
]


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m6-27") / RUN_ID)


def tools(*, slugs: str | None = "installed") -> dict[str, str]:
    """The record's `tools`: the installed tables, with the slug table's hash as given
    (`installed`, None for a record made before M6-27, or another hash)."""
    found = {"factcheck_ratings_sha256": ratings_sha256(),
             "factcheckers_sha256": factcheckers_sha256()}  # fmt: skip
    if slugs is not None:
        found["factcheck_slugs_sha256"] = generic_slugs_sha256() if slugs == "installed" else slugs
    return found


def body(rating: str, url: str | None = OWN, page: str = PAGE, **fields: Any) -> dict[str, Any]:
    """A row of the page's identical body copy of the subject: listed by the page, neither its
    lead picture nor named by the one review (the keyless R5 shape)."""
    values: dict[str, Any] = {
        "class": "identical", "page_url": page, "page_final_url": page,
        "page_lead_image_urls": [LEAD], "image_url": BODY, "image_final_url": BODY,
        "image_requested_url": BODY, "page_image_index": 3,
    }  # fmt: skip
    values.update(fields)
    return row(review(rating, url=url), **values)


def record(candidate: dict[str, Any], slugs: str | None = "installed") -> dict[str, Any]:
    """An `irr.match/1` result holding the one row `candidate`."""
    return {"subject": SUBJECT.model_dump(), "candidates": [candidate], "thresholds": {},
            "tools": tools(slugs=slugs)}  # fmt: skip


def tags(run: RunDir, candidate: dict[str, Any], slugs: str | None = "installed") -> set[GateTag]:
    found = evaluate(run, SCHEMA, record(candidate, slugs), pointer=POINTER)
    assert found.warnings == ()
    assert C.NEAR_DUP in found.tags
    return {t for t in found.tags if t in FACTCHECK}


# --- AC1: the Lead Stories pair ---------------------------------------------------------------


def test_the_keyless_r5_urls_differ_by_page_key_and_name_one_article() -> None:
    assert page_key(OWN) != page_key(PAGE)
    assert same_article(OWN, PAGE)
    assert same_article(PAGE, OWN)


@pytest.mark.parametrize(("rating", "tag"), RATINGS, ids=["ai", "edit", "false-context"])
def test_the_page_identical_copy_takes_its_review_rating_by_the_slug(
    run: RunDir, rating: str, tag: GateTag
) -> None:
    """AC1: the review at `leadstories.com/hoax-alert/...` lends its rating to the body copy of
    the page fetched at `hoax-alert.leadstories.com/...`, for each of the three rating classes
    (and in the other direction of the spelling as well)."""
    assert tags(run, body(rating)) == {tag}
    assert tags(run, body(rating, url=PAGE, page=OWN)) == {tag}


def test_keyless_r5_decides_ai_generated_by_factcheck_ai(tmp_path: Any, capsys: Any) -> None:
    """AC1 / the task's goal: the review copy alone, cited on `H:ai_generated`, decides
    `AI_GENERATED` through `FACTCHECK_AI` (medium: one origin; in keyless R5 the earliest copy
    is the same row, so its `ORIGIN_AI` adds no second origin)."""
    run = make_run(tmp_path / RUN_ID)
    write_test_output(run, "match/m.json", record(body("Made With AI")), schema=SCHEMA)
    argv = ["evidence", "add", "--run", str(run.path), "--kind", "computed", "--family", "match",
            "--strength", "10", "--file", "match/m.json", "--pointer", "/result/candidates/0",
            "--direction", "supports", "--target", "H:ai_generated",
            "--why", "Lead Stories' review page shows this picture."]  # fmt: skip
    code, _, err = cli(board.main, argv, capsys)
    assert code == 0, err
    code, _, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 0, err
    data = json.loads((run.path / "report" / "verdict.json").read_text("utf-8"))["result"]
    assert (data["verdict"], data["confidence"]) == ("AI_GENERATED", "medium")
    assert [(g["target"], g["tag"]) for g in data["deciding_gates"]] == [
        ("H:ai_generated", "FACTCHECK_AI")
    ]


# --- AC2: what never counts -------------------------------------------------------------------

SHORT = "a" * (generic_slugs()[0] - 1)
LONGEST_SHORT = f"https://leadstories.com/hoax-alert/2026/02/{SHORT}"


@pytest.mark.parametrize(
    ("own", "page"),
    [
        ("https://leadstories.com/hoax-alert/index.html", "https://hoax-alert.leadstories.com/index.html"),
        ("https://leadstories.com/x/amp", "https://hoax-alert.leadstories.com/y/amp/"),
        ("https://leadstories.com/x/default.aspx", "https://hoax-alert.leadstories.com/default.aspx"),
        ("https://leadstories.com/x/Verification", "https://hoax-alert.leadstories.com/verification"),
        ("https://leadstories.com/x/Verification", "https://hoax-alert.leadstories.com/Verification"),
        ("https://leadstories.com/", "https://hoax-alert.leadstories.com/"),
        ("https://leadstories.com", "https://hoax-alert.leadstories.com"),
        ("https://leadstories.com//", "https://hoax-alert.leadstories.com"),
        (LONGEST_SHORT, f"https://hoax-alert.leadstories.com/2026/02/{SHORT}"),
        (OWN + "?amp=1", PAGE),
        (OWN + "?", PAGE),
        (OWN + "?p=1", PAGE + "?p=2"),
        (OWN.replace(".html", "-2.html"), PAGE),
        (OWN.removesuffix(".html"), PAGE),
        (OWN.replace(SLUG, SLUG.upper()), PAGE),
        (OWN.replace(SLUG, SLUG + "/amp"), PAGE + "/amp"),
        (OWN.replace("leadstories.com", "fullfact.org"), PAGE),
        (OWN.replace("leadstories.com", "leadstories.org"), PAGE),
        (OWN.replace("https://", "ftp://"), PAGE),
    ],
    ids=["index", "amp", "default-aspx", "generic-case", "generic-both-cased", "root", "no-path",
         "only-slashes", "short", "query-added", "empty-query", "other-query", "other-slug",
         "no-extension", "slug-case", "amp-rendition", "other-entry", "unlisted", "ftp"],
)  # fmt: skip
@pytest.mark.parametrize(("rating", "tag"), RATINGS, ids=["ai", "edit", "false-context"])
def test_no_slug_path_without_the_same_article_slug(
    run: RunDir, own: str, page: str, rating: str, tag: GateTag
) -> None:
    """AC2: a generic last segment (`index.html`, `amp`, a listed one in any case, an empty
    path), a segment under the minimum length, a different query (an empty one included),
    another or a differently cased slug, hosts under two table entries or none: the body
    picture takes no rating, as before M6-27."""
    assert not same_article(own, page)
    assert tags(run, body(rating, url=own, page=page)) == set()


def test_the_minimum_length_is_the_first_that_counts(run: RunDir) -> None:
    """The minimum slug length (12, `data/factcheck-generic-slugs.json`): a slug of exactly
    that many characters counts, one fewer does not."""
    minimum, _ = generic_slugs()
    assert minimum == 12
    exact = "b" * minimum
    own = f"https://leadstories.com/hoax-alert/2026/02/{exact}"
    assert tags(run, body("Made With AI", url=own, page=PAGE.replace(SLUG, exact))) == {
        C.FACTCHECK_AI
    }
    assert (
        tags(run, body("Made With AI", url=LONGEST_SHORT, page=PAGE.replace(SLUG, SHORT))) == set()
    )


def test_every_generic_segment_is_refused_whatever_its_length(run: RunDir) -> None:
    """Every entry of the generic table names no article, also those at or over the minimum
    length (`default.aspx`, `verification`, `index.amp.html`, ...)."""
    _, generic = generic_slugs()
    assert {s for s in generic if len(s) >= generic_slugs()[0]}  # the table narrows the length
    for segment in sorted(generic):
        own = f"https://leadstories.com/hoax-alert/{segment}"
        assert not same_article(own, f"https://hoax-alert.leadstories.com/{segment}"), segment


@pytest.mark.parametrize(
    "own",
    [
        OWN.replace("leadstories.com", "leadstories.com:8443"),
        OWN.replace("leadstories.com", "leadstories.com:"),
        OWN.replace("https://", "https://user@"),
        OWN.replace("leadstories.com", "LeadStories.com"),
        OWN.replace("leadstories.com", "leadstories.com."),
        OWN.replace("https://", "https:"),
        OWN.replace("/", "\\").replace("https:\\\\", "https://"),
        OWN.replace(SLUG, SLUG + "%2F"),
        OWN.replace(SLUG, SLUG + ";x"),
        OWN + " ",
    ],
    ids=["port", "empty-port", "userinfo", "host-case", "trailing-dot", "no-authority",
         "backslashes", "encoded-slash", "path-parameter", "trailing-space"],
)  # fmt: skip
def test_an_unusual_authority_or_segment_spelling_never_takes_the_slug_path(
    run: RunDir, own: str
) -> None:
    """Decision 3 of M6-27 (the safe side): the slug path reads a host only when the URL's
    authority is a plain lower-case host name (no port, userinfo, upper case or trailing dot,
    after `tie_url`), and compares the last segment exactly as written."""
    assert not same_article(own, PAGE)
    assert tags(run, body("Made With AI", url=own)) == set()


@pytest.mark.parametrize(
    "own",
    [
        "http://leadstories.com/hoax-alert/2026/02/" + SLUG,
        "https://leadstories.com:443/hoax-alert/2026/02/" + SLUG,
        "https://www.leadstories.com/hoax-alert/2026/02/" + SLUG,
        OWN + "#comments",
        OWN + "/",
        OWN.replace("/2026/", "//2026/"),
    ],
    ids=["http", "default-port", "www", "fragment", "trailing-slash", "double-slash"],
)
def test_what_tie_url_and_page_key_merge_is_merged_on_the_slug_path_too(
    run: RunDir, own: str
) -> None:
    """The slug path compares after `tie_url` with the fragment dropped (scheme and default
    port merged); an empty segment is skipped, so a trailing or doubled slash keeps the slug."""
    assert same_article(own, PAGE)
    assert tags(run, body("Made With AI", url=own)) == {C.FACTCHECK_AI}


# --- AC3: the stated cost ---------------------------------------------------------------------


def test_stated_cost_one_slug_under_two_paths_of_one_entry_is_one_page(run: RunDir) -> None:
    """AC3, the stated cost of ADR-0031 section 2: two articles of one fact-checker with the
    same slug under different paths (`/2025/<slug>` and `/2026/<slug>`) count as one page, so
    the review of one lends its rating to the other page's body picture."""
    own = f"https://leadstories.com/2025/{SLUG}"
    page = f"https://leadstories.com/2026/{SLUG}"
    assert same_article(own, page)
    assert tags(run, body("Made With AI", url=own, page=page)) == {C.FACTCHECK_AI}


# --- AC4: a review of another article, the class and denial rules ----------------------------


def test_a_review_of_another_article_lends_only_to_the_lead_or_named_picture(run: RunDir) -> None:
    """AC4: a review of another article (a different slug) of the same fact-checker lends its
    rating to no body picture; it still rates the page's lead picture and the pictures it
    names."""
    other = f"https://leadstories.com/hoax-alert/2026/02/another-{SLUG}"
    assert tags(run, body("Made With AI", url=other)) == set()
    lead = {"image_url": LEAD, "image_final_url": LEAD, "image_requested_url": LEAD}
    assert tags(run, body("Made With AI", url=other, **lead)) == {C.FACTCHECK_AI}
    named = row(review("Made With AI", url=other, images=[BODY]), **{
        k: v for k, v in body("x").items() if k != "page_claim_reviews"})  # fmt: skip
    assert tags(run, named) == {C.FACTCHECK_AI}


@pytest.mark.parametrize(
    "rating",
    ["Wrongly labelled as AI-generated", "This is not AI-generated", "Satire: made with AI"],
)
def test_the_class_and_denial_rules_hold_on_the_slug_path(run: RunDir, rating: str) -> None:
    """AC4: a denial, a negation or an excluding class gives no tag by the slug path either."""
    assert tags(run, body(rating)) == set()


@pytest.mark.parametrize(
    "fields",
    [{"page_origin_basis": "same_domain"}, {"near_threshold": True}, {"class": "edited"},
     {"page_claim_reviews_complete": False}, {"named_by": "claim_review",
      "claim_review_index": 0, "page_image_index": None}],
    ids=["same-domain", "near-a-limit", "edited", "incomplete", "named-by-markup"],
)  # fmt: skip
def test_every_other_condition_holds_on_the_slug_path(run: RunDir, fields: dict[str, Any]) -> None:
    candidate = body("Made With AI", **fields)
    found = evaluate(run, SCHEMA, record(candidate), pointer=POINTER)
    assert not (set(found.tags) & FACTCHECK)


def test_two_reviews_of_two_classes_still_lend_nothing_to_a_body_picture(run: RunDir) -> None:
    """ADR-0030 section 2 unchanged: with reviews of two rating classes, the body picture takes
    no rating, even when one of them names the page by its slug."""
    candidate = body("Made With AI")
    candidate["page_claim_reviews"].append(review("Unproven", url=OWN, claim="Another claim."))
    assert tags(run, candidate) == set()


# --- AC5: records without the slug table, or with another one ---------------------------------


@pytest.mark.parametrize("slugs", [None, "0" * 64, sha256_bytes(b"another slug table")])
@pytest.mark.parametrize(("rating", "tag"), RATINGS, ids=["ai", "edit", "false-context"])
def test_a_record_with_another_or_no_slug_table_gets_no_slug_path(
    run: RunDir, slugs: str | None, rating: str, tag: GateTag
) -> None:
    """AC5: a match record made before M6-27 (no `factcheck_slugs_sha256`), or with another
    slug table, gets no tag through the slug path."""
    assert tags(run, body(rating), slugs=slugs) == set()


# Synthetic records of the shapes of the tier-A records made at `f4250cf` (M6-12): no slug
# table's hash; each review's own `url` is its page's final URL as `page_key` spells it.
FULLFACT = "https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/"
TIER_A = [
    # id, class, rating, page's final URL, review's own url, a lead picture, the tag
    ("R3-body", "identical", "Old Photo", FULLFACT, FULLFACT, False, C.FACTCHECK_MATCH),
    ("R3-keyed-body", "recompressed", "Old Photo", FULLFACT, FULLFACT + "#x", False,
     C.FACTCHECK_MATCH),
    ("R4-lead", "recompressed", "Made With AI", FULLFACT, FULLFACT, True, C.FACTCHECK_AI),
    ("R4-body", "recompressed", "Made With AI", FULLFACT, FULLFACT, False, C.FACTCHECK_AI),
    ("R5-keyed-M42", "identical", "Made With AI", OWN, OWN, False, C.FACTCHECK_AI),
    ("R6-body", "identical", "Altered Image", FULLFACT, FULLFACT.removesuffix("/"), False,
     C.FACTCHECK_EDIT),
    ("R6-keyed-lead", "resized", "Altered Image", FULLFACT, FULLFACT, True, C.FACTCHECK_EDIT),
]  # fmt: skip


@pytest.mark.parametrize(
    ("cls", "rating", "page", "own", "lead", "tag"),
    [t[1:] for t in TIER_A],
    ids=[t[0] for t in TIER_A],
)
@pytest.mark.parametrize(
    "slugs", [None, "0" * 64, "installed"], ids=["f4250cf", "another-table", "now"]
)
def test_the_tier_a_records_keep_their_factcheck_tags(
    run: RunDir, cls: str, rating: str, page: str, own: str, lead: bool, tag: GateTag,
    slugs: str | None,
) -> None:  # fmt: skip
    """AC5: the tier-A records made at `f4250cf` (R3, keyless R4, R6, keyed R5's M42) keep
    their `FACTCHECK_*` tags through the exact `page_key` comparison, without the slug table's
    hash, with another one, or with the installed one: a foreign slug hash takes only the slug
    path, never a tag the exact comparison gives."""
    picture = {"image_url": LEAD, "image_final_url": LEAD, "image_requested_url": LEAD}
    candidate = body(rating, url=own, page=page, **{"class": cls}, **(picture if lead else {}))
    assert tags(run, candidate, slugs=slugs) == {tag}


# --- The slug table ---------------------------------------------------------------------------


def test_the_slug_table_is_sorted_lower_case_and_hashed() -> None:
    data = json.loads(GENERIC_SLUGS_PATH.read_text("utf-8"))
    assert data["schema"] == "irr.factcheck-generic-slugs/1"
    assert data["generic"] == sorted(set(data["generic"]))
    assert all(s == s.lower() and "/" not in s for s in data["generic"])
    assert {"index.html", "amp"} <= set(data["generic"])
    assert generic_slugs_sha256() == sha256_bytes(GENERIC_SLUGS_PATH.read_bytes())


def _table(**fields: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"schema": "irr.factcheck-generic-slugs/1", "min_slug_chars": 12,
                            "generic": ["amp", "index.html"], "extensions": [".html"],
                            "numbered_prefixes": ["comment-page-"]}  # fmt: skip
    base.update(fields)
    return {k: v for k, v in base.items() if v is not ...}


def test_the_loader_reads_a_well_formed_table() -> None:
    assert _parse_generic_slugs(_table()) == SlugTable(
        minimum=12, generic=frozenset({"amp", "index.html"}), extensions=(".html",),
        prefixes=("comment-page-",),
    )  # fmt: skip


@pytest.mark.parametrize(
    "fields",
    [{"schema": "irr.other/1"}, {"min_slug_chars": ...}, {"min_slug_chars": 0},
     {"min_slug_chars": -3}, {"min_slug_chars": 12.0}, {"min_slug_chars": True},
     {"min_slug_chars": "12"}, {"generic": ...}, {"generic": "amp"}, {"generic": ["AMP"]},
     {"generic": ["a/b"]}, {"generic": [" amp"]}, {"generic": [""]}, {"generic": [3]},
     {"extensions": ...}, {"extensions": ["html"]}, {"extensions": ["."]},
     {"numbered_prefixes": ...}, {"numbered_prefixes": ["Comment-"]}],
    ids=["schema", "no-minimum", "zero", "negative", "float", "bool", "string", "no-generic",
         "generic-string", "upper-case", "slash", "padded", "empty", "not-a-string",
         "no-extensions", "extension-without-dot", "bare-dot", "no-prefixes", "prefix-case"],
)  # fmt: skip
def test_the_loader_refuses_a_broken_table(fields: dict[str, Any]) -> None:
    """Decision 1: a broken slug table is a broken install, never a silently wider rule."""
    with pytest.raises(RuntimeError, match="broken skill install"):
        _parse_generic_slugs(_table(**fields))


@pytest.mark.parametrize(
    ("segment", "slug"),
    [("index%2Ehtml", False), ("%6E%65%77%73", False), ("verification.html", False),
     ("Fact-Checks.PHP", False), ("comment-page-12", False), ("comment-page-3.html", False),
     ("printer-friendly", False),
     ("%E6%96%B0%E9%97%BB", False), ("%FF%FE-not-utf-8-at-all", False),
     ("an-article%2Fslug-here", False), ("an-article%20slug-here", False),
     ("an-article%09slug-here", False), ("a" * 11 + "%41", True), (SLUG, True),
     ("hurricane-milton-from-space", True), ("comment-page-on-a-fake-photo", True),
     ("%E6%96%B0%E9%97%BB-" + "a" * 9, True)],
    ids=["encoded-index", "encoded-news", "extension", "extension-case", "comment-page",
         "comment-page-ext",
         "printer", "short-cjk", "not-utf8", "encoded-slash", "encoded-space", "encoded-tab",
         "decoded-twelve", "lead-stories", "snopes", "not-a-prefix-match", "cjk-long-enough"],
)  # fmt: skip
def test_is_article_slug_reads_the_decoded_segment(segment: str, slug: bool) -> None:
    """Decision 8: the generic and length checks read the percent-decoded segment; one that
    does not decode as UTF-8, or decodes to a slash or whitespace, is no slug."""
    assert is_article_slug(segment) is slug


def test_match_py_records_the_slug_table() -> None:
    import match

    assert match.tools()["factcheck_slugs_sha256"] == generic_slugs_sha256()
