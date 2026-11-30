"""Adversarial tests for task M6-27 (ADR-0031 section 2: a review's own `url` names its page by
the same article slug; amending ADR-0030 section 11 (3); EVIDENCE-RULES section 7
`FACTCHECK_MATCH`, `FACTCHECK_AI`, `FACTCHECK_EDIT`; invariant I25).

The evidence-auditor's attacks on the M6-27 change. A passing test is an attack that held; a
failing test is an attack the amended rules forbid and the code allows (a bug); a strict
`xfail` is an attack that succeeds where the approved wording is silent or ambiguous (a
question for the maintainer). Each docstring names the rule or invariant it attacks.

Match rows are written by hand (`tests/test_m6_27_review_slug.py` helpers, the keyless R5 shape
of M6-12) and evaluated by the real `irr.match/1` predicate; verdicts come from `board.py` over
such records.
"""

import json
from typing import Any

import board
import pytest
from irr_common.board_gates import GateTag
from irr_common.factcheck_rules import generic_slugs, generic_slugs_sha256, is_article_slug
from irr_common.gates.match import same_article
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.gate_records import RUN_ID, SUBJECT, evaluate, make_run
from tests.test_board_verdict import registry  # noqa: F401 (registry: autouse)
from tests.test_gates_factcheck_match import POINTER, review
from tests.test_m6_27_review_slug import (
    BODY,
    FACTCHECK,
    OWN,
    PAGE,
    RATINGS,
    SCHEMA,
    SLUG,
    body,
    record,
    tags,
    tools,
)
from tests.test_match import cli

C = GateTag
AI = "H:ai_generated"
OWN_DIR = "https://leadstories.com/hoax-alert/2026/01/"
PAGE_DIR = "https://hoax-alert.leadstories.com/2026/02/"


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m6-27-attacks") / RUN_ID)


def pair(segment: str) -> tuple[str, str]:
    """A review `url` and a page final URL of two different articles (other directories) of
    Lead Stories that end in the same last segment `segment`."""
    return OWN_DIR + segment, PAGE_DIR + segment


def board_verdict(tmp_path: Any, capsys: Any, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """The verdict `board.py` derives from one match record holding `rows`, each row cited on
    `H:ai_generated` as a computed item."""
    run = make_run(tmp_path / RUN_ID)
    data = {"subject": SUBJECT.model_dump(), "candidates": rows, "thresholds": {},
            "tools": tools()}  # fmt: skip
    write_test_output(run, "match/m.json", data, schema=SCHEMA)
    for i in range(len(rows)):
        argv = ["evidence", "add", "--run", str(run.path), "--kind", "computed",
                "--family", "match", "--strength", "10", "--file", "match/m.json",
                "--pointer", f"/result/candidates/{i}", "--direction", "supports",
                "--target", AI, "--why", "A review page shows this picture."]  # fmt: skip
        code, _, err = cli(board.main, argv, capsys)
        assert code == 0, err
    code, _, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 0, err
    result: dict[str, Any] = json.loads((run.path / "report" / "verdict.json").read_text("utf-8"))[
        "result"
    ]
    return result


# --- Bugs: a generic segment slipping through by percent-encoding -----------------------------
#
# ADR-0031 section 2: "A generic last segment never counts as a slug"; EVIDENCE-RULES section 7:
# "not a generic segment of `data/factcheck-generic-slugs.json` (`index.html`, `amp`, ..., in
# any case)"; I25: "never a generic segment". `same_article` lower-cases the segment but never
# decodes it, and counts a percent-escape as three characters. `.` and every letter are
# unreserved characters: RFC 3986 section 6.2.2.2 makes `index%2Ehtml` the same URI path as
# `index.html`, and a four-letter generic word written fully escaped is 12 characters long, so
# it clears both the minimum and the generic list. M6-27 decision 3 calls "no percent-decoding"
# a narrowing on the safe side; for the generic check it is a widening.

ENCODED_GENERIC = [
    ("index%2Ehtml", "index.html"),
    ("INDEX%2eHTML", "index.html"),
    ("default%2Easpx", "default.aspx"),
    ("%6E%65%77%73", "news"),
    ("%66%65%65%64", "feed"),
    ("%68%6F%6D%65", "home"),
    ("%70%61%67%65", "page"),
]


@pytest.mark.parametrize(
    ("segment", "generic"), ENCODED_GENERIC, ids=[s for s, _ in ENCODED_GENERIC]
)
@pytest.mark.parametrize(("rating", "tag"), RATINGS, ids=["ai", "edit", "false-context"])
def test_a_percent_encoded_generic_segment_never_names_the_page(
    run: RunDir, segment: str, generic: str, rating: str, tag: GateTag
) -> None:
    """ADR-0031 section 2 / I25 (never a generic segment): a review of another Lead Stories
    page whose last segment is a generic one written with percent-escapes (`index%2Ehtml` for
    `index.html`, `%6E%65%77%73` for `news`) lends its rating to the body picture of a page
    ending in the same spelling (bug: the generic check reads the segment undecoded)."""
    assert generic in generic_slugs()[1]
    own, page = pair(segment)
    assert tags(run, body(rating, url=own, page=page)) == set(), f"{segment} is {generic}"


def test_an_encoded_index_page_never_decides_ai_generated(tmp_path: Any, capsys: Any) -> None:
    """8.1 step 2 with ADR-0031 section 2: the body picture of Lead Stories' index page
    (`/index%2Ehtml`), rated by a review whose own `url` is another index page, decides
    `AI_GENERATED` through `FACTCHECK_AI` (bug)."""
    own, page = pair("index%2Ehtml")
    result = board_verdict(tmp_path, capsys, [body("Made With AI", url=own, page=page)])
    assert result["verdict"] == "UNVERIFIED", result["deciding_gates"]


# --- Resolved questions: the minimum length and the generic table (M6-27 decision 8) ------------


@pytest.mark.parametrize(
    "segment",
    ["%E6%96%B0%E9%97%BB", "%66%61%6B%65", "%E0%A4%96%E0%A4%AC%E0%A4%B0"],
    ids=["cjk-news", "escaped-fake", "devanagari-news"],
)
def test_a_short_word_written_escaped_is_no_article_slug(run: RunDir, segment: str) -> None:
    """ADR-0031 section 2 (a minimum slug length that only narrows) / I25 (never one under 12
    characters): the Chinese word for "news" (two characters, 18 as escapes), the Hindi word
    for "news" (three characters, 27 as escapes) and "fake" written escaped (4 letters, 12 as
    escapes) named another article's page by the slug path while the minimum counted a
    percent-escape as three characters. Resolved by M6-27 decision 8: the minimum counts the
    decoded characters (a narrowing). The table lists generic names in Latin script only, so a
    longer section name of a non-Latin site is still not generic (stated in the decision)."""
    own, page = pair(segment)
    assert tags(run, body("Made With AI", url=own, page=page)) == set()


def test_held_the_same_short_word_written_raw_is_refused(run: RunDir) -> None:
    """The contrast of the question above: the two-character word written as raw Unicode is
    under the minimum and gives no tag."""
    own, page = pair("新闻")
    assert not same_article(own, page)
    assert tags(run, body("Made With AI", url=own, page=page)) == set()


@pytest.mark.parametrize(
    "segment",
    ["comment-page-1", "printer-friendly", "verification.html", "fact-checks.html"],
)
def test_a_rendition_or_section_name_not_in_the_table_is_no_article_slug(
    run: RunDir, segment: str
) -> None:
    """ADR-0031 section 2 (a generic last segment never counts): WordPress' comment pagination
    (`/<article>/comment-page-1/`), a printer rendition and a section name with an extension
    name no single article, yet two different articles ending in them counted as one page.
    Resolved by M6-27 decision 8: generic names also match with a page extension removed, the
    table lists printer renditions and the prefix `comment-page-` (narrowings)."""
    own, page = pair(segment)
    assert tags(run, body("Made With AI", url=own, page=page)) == set()


# --- Held: dot segments, authority and fragment spellings -------------------------------------


@pytest.mark.parametrize(
    "own",
    [
        f"https://leadstories.com/hoax-alert/{SLUG}/..",
        f"https://leadstories.com/hoax-alert/{SLUG}/../",
        f"https://leadstories.com/hoax-alert/{SLUG}/.",
        f"https://leadstories.com/hoax-alert/{SLUG}/%2e%2e",
        f"https://leadstories.com/hoax-alert/{SLUG}/.%2E/",
        f"https://leadstories.com/hoax-alert/{SLUG}/x/..",
    ],
    ids=["dot-dot", "dot-dot-slash", "dot", "encoded-dot-dot", "mixed-dot-dot", "child-dot-dot"],
)
def test_held_a_dot_segment_after_the_slug_never_names_the_page(run: RunDir, own: str) -> None:
    """ADR-0031 section 2 / I25: a review `url` that ends in the page's slug followed by a dot
    segment (resolving to the parent directory, another page) has the dot segment as its last
    non-empty segment, which is under the minimum: no tag."""
    assert not same_article(own, PAGE)
    for rating, _ in RATINGS:
        assert tags(run, body(rating, url=own)) == set()


@pytest.mark.parametrize(
    "own",
    [
        f"https://leadstories.com\\@evil.example/{SLUG}",
        f"https://evil.example\\@leadstories.com/{SLUG}",
        f"https://evil.example%40leadstories.com/{SLUG}",
        f"https://leadstories.com#/{SLUG}",
        f"https://leadstories.com?/{SLUG}",
        f"https://lead\tstories.com/{SLUG}",
        f"https:///leadstories.com/{SLUG}",
        f"https:/leadstories.com/{SLUG}",
        f"//leadstories.com/{SLUG}",
        f" https://leadstories.com/{SLUG}",
        f"https://web.archive.org/web/2026/https://leadstories.com/{SLUG}",
        f"https://archive.ph/https://leadstories.com/{SLUG}",
        f"https://leadstories.com.evil.example/{SLUG}",
    ],
    ids=["backslash-userinfo", "backslash-host", "encoded-at", "slug-in-fragment",
         "slug-in-query", "tab-in-host", "empty-authority", "one-slash", "scheme-relative",
         "leading-space", "wayback", "archive-today", "suffix-host"],
)  # fmt: skip
def test_held_an_authority_spelling_never_reaches_the_slug_path(run: RunDir, own: str) -> None:
    """ADR-0031 section 2 (both hosts under one table entry; a URL whose authority is not a
    plain lower-case host never names one by its slug) and ADR-0026 section 6 (an archived copy
    of a review page gives none): spellings whose host is another site, or that hide the slug in
    a fragment or query, give no tag."""
    assert not same_article(own, PAGE)
    assert tags(run, body("Made With AI", url=own)) == set()


@pytest.mark.parametrize(
    ("own", "page", "named"),
    [
        (OWN + "?p=1#x", PAGE + "?p=1", True),
        (OWN + "#?p=1", PAGE + "?p=1", False),
        (OWN + "?p=01", PAGE + "?p=1", False),
        (OWN + "?P=1", PAGE + "?p=1", False),
        (OWN + "?p=1&", PAGE + "?p=1", False),
        (OWN + "?p=1", PAGE + "?p=1#?p=2", True),
    ],
    ids=[
        "fragment-after-query",
        "query-in-fragment",
        "padded-value",
        "key-case",
        "trailing-ampersand",
        "page-fragment",
    ],
)
def test_held_the_query_is_exact_and_the_fragment_is_no_query(
    run: RunDir, own: str, page: str, named: bool
) -> None:
    """ADR-0031 section 2 (the query is exact): a fragment is dropped before the query is read,
    so a `?` inside a fragment is no query; any other difference in the query gives no tag."""
    assert same_article(own, page) is named
    expected = {C.FACTCHECK_AI} if named else set()
    assert tags(run, body("Made With AI", url=own, page=page)) == expected


@pytest.mark.parametrize(
    ("own", "page"),
    [
        (f"https://apnews.com/article/{SLUG}", f"https://ap.org/article/{SLUG}"),
        (f"https://poligrafo.sapo.pt/x/{SLUG}", f"https://other.sapo.pt/x/{SLUG}"),
        (f"https://other.sapo.pt/x/{SLUG}", f"https://poligrafo.sapo.pt/x/{SLUG}"),
        (f"https://leadstories.com/x/{SLUG}", f"https://fullfact.org/x/{SLUG}"),
    ],
    ids=[
        "one-publisher-two-entries",
        "shared-domain-neighbour-review",
        "shared-domain-page",
        "two-publishers",
    ],
)
def test_held_hosts_under_two_entries_or_none_never_share_a_slug(
    run: RunDir, own: str, page: str
) -> None:
    """ADR-0031 section 2 (both hosts under the same table entry): AP's two domains are two
    entries; a neighbour of an entry that is a host on a shared domain is under none."""
    assert not same_article(own, page)
    assert tags(run, body("Made With AI", url=own, page=page)) == set()


# --- Held: the record's slug-table hash -------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        generic_slugs_sha256().upper(),
        " " + generic_slugs_sha256(),
        "sha256:" + generic_slugs_sha256(),
        [generic_slugs_sha256()],
        {"sha256": generic_slugs_sha256()},
        True,
        "",
    ],
    ids=["upper-case", "padded", "prefixed", "list", "object", "true", "empty"],
)
def test_held_only_the_installed_hash_as_written_opens_the_slug_path(
    run: RunDir, value: Any
) -> None:
    """ADR-0031 section 2 (the slug path applies only to a record whose table hash equals the
    installed one): another spelling or type of the hash is another table."""
    data = record(body("Made With AI"))
    data["tools"]["factcheck_slugs_sha256"] = value
    found = evaluate(run, SCHEMA, data, pointer=POINTER)
    assert not (set(found.tags) & FACTCHECK)


def test_held_the_hash_outside_tools_opens_nothing(run: RunDir) -> None:
    """ADR-0031 section 2: the hash is read from `result.tools` only; one written beside it, or
    on the row, is no record made with the table."""
    data = record(body("Made With AI", factcheck_slugs_sha256=generic_slugs_sha256()), None)
    data["factcheck_slugs_sha256"] = generic_slugs_sha256()
    found = evaluate(run, SCHEMA, data, pointer=POINTER)
    assert not (set(found.tags) & FACTCHECK)


# --- Held: the slug path never leaks into the other branches ----------------------------------


def test_held_a_review_naming_other_pictures_lends_nothing_by_its_slug(run: RunDir) -> None:
    """ADR-0031 section 2 / M6-27 decision 4: a review that names pictures (`image`) rates only
    those, even when its own `url` names the page by the slug path."""
    other = "https://hoax-alert.leadstories.com/wp-content/uploads/2026/02/another.jpg"
    candidate = body("Made With AI")
    candidate["page_claim_reviews"] = [review("Made With AI", url=OWN, images=[other])]
    assert tags(run, candidate) == set()


def test_held_a_named_picture_takes_only_its_own_review_by_the_slug(run: RunDir) -> None:
    """ADR-0028 Q13 (5) with ADR-0031 section 2: a picture only the markup names never takes
    another review's rating, even one naming the page by its slug."""
    candidate = body("Made With AI", named_by="claim_review", claim_review_index=0,
                     page_image_index=None)  # fmt: skip
    candidate["page_claim_reviews"] = [
        review("Made With AI", url=OWN, images=["https://leadstories.com/x.jpg"]),
        review("Made With AI", url=OWN, claim="Another claim."),
    ]
    found = evaluate(run, SCHEMA, record(candidate), pointer=POINTER)
    assert not (set(found.tags) & FACTCHECK)


@pytest.mark.parametrize("rating", ["Unproven", "Satire", "Missing context", "True"])
def test_held_a_second_review_of_another_class_excludes_the_slug_path(
    run: RunDir, rating: str
) -> None:
    """ADR-0030 section 2 with ADR-0031 section 2: a page carrying a review of another class
    (or an unclassed one beside it) gives the body picture no rating by the slug path."""
    candidate = body("Made With AI")
    candidate["page_claim_reviews"].append(review(rating, url=OWN, claim="Another claim."))
    assert tags(run, candidate) == set()


def test_held_review_order_does_not_change_the_slug_path(run: RunDir) -> None:
    """A page with two reviews of one class, one of another article and one naming the page
    by its slug: the tag holds in both orders (one rating class, ADR-0030 section 2)."""
    other = review("Made With AI", url=OWN_DIR + "another-article-slug-here.html", claim="B.")
    mine = review("Made With AI", url=OWN)
    for order in ([other, mine], [mine, other]):
        candidate = body("Made With AI")
        candidate["page_claim_reviews"] = list(order)
        assert tags(run, candidate) == {C.FACTCHECK_AI}
    candidate = body("Made With AI")
    candidate["page_claim_reviews"] = [other]
    assert tags(run, candidate) == set()


@pytest.mark.parametrize(
    "fields",
    [
        {"page_final_url": OWN},
        {"page_url": OWN},
        {"page_claim_reviews_complete": None},
        {"page_origin_basis": None},
        {"class": "different"},
        {"near_threshold": True, "class": "crop"},
    ],
    ids=[
        "redirected-to-review-url",
        "requested-review-url",
        "complete-unknown",
        "no-basis",
        "different",
        "crop-near-limit",
    ],
)
def test_held_the_page_conditions_still_hold_on_the_slug_path(
    run: RunDir, fields: dict[str, Any]
) -> None:
    """EVIDENCE-RULES section 7 (the page fetched as requested, complete reviews, a listed or
    engine page basis, a `NEAR_DUP` class not near a limit): the slug path relaxes none."""
    candidate = body("Made With AI", **fields)
    found = evaluate(run, SCHEMA, record(candidate), pointer=POINTER)
    assert not (set(found.tags) & FACTCHECK)


def test_held_the_slug_path_never_rates_a_picture_from_another_page(run: RunDir) -> None:
    """ADR-0031 section 2: the body picture is the fetched page's; a row of the same picture
    reached from an image search (no page reviews) takes nothing from the review page."""
    candidate = body("Made With AI", page_claim_reviews=None)
    found = evaluate(run, SCHEMA, record(candidate), pointer=POINTER)
    assert not (set(found.tags) & FACTCHECK)


# --- Held: two host spellings of one review are one origin ------------------------------------


def test_held_one_review_under_two_host_spellings_is_one_origin(tmp_path: Any, capsys: Any) -> None:
    """ADR-0031 section 2 lets both spellings of one review page (`hoax-alert.leadstories.com`
    and `leadstories.com/hoax-alert`) give `FACTCHECK_AI`. Cited together they are one origin
    (the registrable domain), so the verdict stays at the one-origin confidence."""
    first = body("Made With AI")
    second = body("Made With AI", url=PAGE, page=OWN, id="M2",
                  image_url=BODY.replace("hoax-alert.", ""),
                  image_final_url=BODY.replace("hoax-alert.", ""),
                  image_requested_url=BODY.replace("hoax-alert.", ""))  # fmt: skip
    result = board_verdict(tmp_path, capsys, [first, second])
    assert (result["verdict"], result["confidence"]) == ("AI_GENERATED", "medium")


# --- Re-audit of the fix (M6-27 decision 8, `factcheck_rules.is_article_slug`) ----------------


def _escaped(word: str, at: int) -> str:
    """`word` with its character at `at` written as a percent-escape (upper-case hex)."""
    return word[:at] + "".join(f"%{b:02X}" for b in word[at].encode()) + word[at + 1 :]


def test_held_the_decode_step_never_makes_a_refused_segment_count() -> None:
    """ADR-0031 section 2 (the table and the minimum can only narrow the rule): every segment
    the rule before the fix refused (fewer than 12 characters as written, or a generic entry in
    any case) is still refused. Decoding never lengthens a segment, and no generic entry holds a
    `%`, so decoding cannot turn a generic spelling into a non-generic one."""
    minimum, generic = generic_slugs()
    assert not any("%" in g for g in generic)
    corpus = {"", "a", "%", "%%", "%2", "%ZZ", "%25", "%2525", "a" * (minimum - 1)}
    for word in generic:
        corpus |= {word, word.upper(), word.title(), word + ".html", word.upper() + ".HTM"}
        corpus |= {_escaped(word, i) for i in range(len(word))}
        corpus |= {"".join(f"%{b:02x}" for b in word.encode())}
    for segment in sorted(corpus):
        if len(segment) < minimum or segment.lower() in generic:
            assert not is_article_slug(segment), segment


@pytest.mark.parametrize(
    "segment",
    [
        "verification%2Ehtml", "verification%2EHTML", "%76erification.htm", "Verification.PHP",
        "comment-page-%32", "comment-page-1%2Ehtml", "Comment-Page-12.aspx",
        "index%C0%AEhtml", "verification%C0%AE", "%ED%A0%80" + "a" * 12, "%FF" + "a" * 12,
        "%C2%A0" + "verification", "verification%E2%80%A8", "verification%0A", "verification%00",
        "verification%7F", "verification%C2%85", "a%2Fverification", "a%5Cverification",
        "verification%09",
    ],
    ids=["escaped-dot-ext", "escaped-dot-upper-ext", "escaped-letter-htm", "upper-php",
         "escaped-digit", "numbered-escaped-ext", "numbered-upper-ext", "overlong-dot",
         "overlong-tail", "surrogate", "invalid-byte", "nbsp", "line-separator", "newline",
         "nul", "del", "c1-control", "escaped-slash", "escaped-backslash", "tab"],
)  # fmt: skip
def test_held_a_decoding_trick_is_no_article_slug(run: RunDir, segment: str) -> None:
    """M6-27 decision 8: an escaped dot inside an extension, an escaped digit of a numbered
    prefix, mixed case, overlong or invalid UTF-8, a surrogate, and an escape that decodes to a
    slash, backslash, whitespace or control character: no slug, no tag."""
    assert not is_article_slug(segment)
    own, page = pair(segment)
    assert tags(run, body("Made With AI", url=own, page=page)) == set()


def test_held_double_encoding_names_another_path() -> None:
    """RFC 3986 section 2.4: a URI is decoded once. `index%252Ehtml` is the path `index%2Ehtml`
    (a literal percent sign), not `index.html`; it decodes once to 12 characters and counts,
    as any other unknown name does. Pinned so that a second decode is a deliberate change."""
    assert is_article_slug("index%252Ehtml")
    assert not is_article_slug("index%2Ehtml")


@pytest.mark.parametrize(
    "segment",
    ["comment-page-\u0661", "comment-page-%D9%A1", "comment-page-\u00b2", "comment-page--1",
     "comment-page-+1"],
    ids=["arabic-indic-digit", "escaped-arabic-indic", "superscript-two", "negative", "plus"],
)  # fmt: skip
def test_held_a_numbered_prefix_takes_ascii_digits_only(segment: str) -> None:
    """M6-27 decision 8 (`comment-page-` followed by ASCII digits only): other digit characters
    or a sign leave the segment a slug, as every such segment was before the fix (no widening:
    the prefix rule only adds refusals)."""
    assert is_article_slug(segment)


@pytest.mark.parametrize(
    "segment",
    ["verification.html.html", "verification.php.html", "verification.html;jsessionid=ABC1",
     "comment-page-", "verification%E2%80%8B", "verifi%C2%ADcation"],
    ids=["stacked-extension", "two-extensions", "path-parameter", "empty-digit-run",
         "zero-width-space", "soft-hyphen"],
)  # fmt: skip
def test_a_generic_name_with_a_rendition_suffix_or_hidden_character_is_no_slug(
    run: RunDir, segment: str
) -> None:
    """ADR-0031 section 2 (a generic last segment never counts): `verification` with two
    extensions or a `;jsessionid=` parameter, the bare `comment-page-`, and `verification` with
    an invisible character name no single article, yet two pages ending in them were one.

    Resolved by M6-27 decision 9 (narrowings): listed extensions are removed one after another,
    a `;` path parameter is cut off, a numbered prefix with no digits is generic, and a decoded
    format, separator, private-use or unassigned character makes the segment no slug."""
    own, page = pair(segment)
    assert tags(run, body("Made With AI", url=own, page=page)) == set()
