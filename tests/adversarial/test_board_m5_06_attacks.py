"""Adversarial tests for task M5-06 (ADR-0025 sections 3-6; EVIDENCE-RULES sections 4, 5, 7, 9,
10, invariants I14 and I14a).

Each test is an attack on the M5-06 rules: one echo rule for the requester's search words over
every URL part and redirect hop (B-159, B-160), other web archives counted as the archived site
(B-161), open redirects that merge nothing (B-162) and credits only with an `engine` or `listed`
page origin basis (B-163).

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is one the rules as written allow but that defeats their stated
purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other test
is an attack that failed ("holds").

Boards are built through the library API (`add_evidence`, `add_merge`, `check_board`,
`derive_verdict`), as `board.py` does. Fetch outputs are recorded through `RunDir.write_output`
(`tests.conftest.record_fetch`), with every URL written as `fetch.py` writes it (`recorded`:
`http.redact_url`, then `fetch.safe_url`); no ledger line is forged. Page texts are what
`fetch.py` stores: the visible text of the served HTML (`visible_text.visible_text`).
`irr.test/2` stands in for `irr.intake/1` (declared origin `subject`); its predicate returns the
tags in the cited object's `tags` field.
"""

import base64
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import fetch
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    EvidenceSpec,
    MergeSourceError,
    OriginRuleError,
    add_evidence,
    add_merge,
)
from irr_common.board_gates import (
    GateContext,
    clear_gates_for_tests,
    register_gate,
    register_origin,
)
from irr_common.board_model import Board, Evidence, GateTag, Subject, add_claim
from irr_common.board_rules import VerdictReport, derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.envelope import UntrustedText
from irr_common.http import redact_url
from irr_common.origin import domain_origin
from irr_common.rundir import RunDir
from irr_common.visible_text import visible_text

from tests.conftest import record_fetch, record_fetched_text, write_test_output
from tests.test_gates_intake import write_plain_intake

RUN_ID = "20260304T050607Z-0123abcd"
SUBJECT_SCHEMA = "irr.test/2"  # declared origin subject, like irr.intake/1
QUOTE = "the photo was taken on 1 March 2026"
PAGE = f"Local news. Residents said {QUOTE} near the bridge.\n"
AI_QUOTE = "this picture was made by an AI generator"
AI_PAGE = f"Fact check: {AI_QUOTE}, the agency said.\n"
ORIGINAL = "https://www.a-news.com/2026/03/flood"


def tags_of(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(SUBJECT_SCHEMA, tags_of)
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    subject = tmp_path / "subject.jpg"
    subject.write_bytes(b"fake jpeg bytes")
    run = RunDir.create(tmp_path / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[run.copy_input(subject)], claimed_context=UntrustedText(text="X")),
    )
    board, _ = add_claim(board, "event", "A flood in X.", None)
    save_board(run, board, expected_revision=0)
    write_plain_intake(run, "intake/plain.json")  # every subject file is measured (M6-09)
    return run


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1",
        "direction": "supports",
        "kind": "read",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "quote": QUOTE,
        "origin": None,
        "why": "The page says so.",
        **fields,
    }
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def try_add(run: RunDir, **fields: Any) -> OriginRuleError | None:
    """`add`, returning the refusal instead of raising it (None when the item was added)."""
    try:
        add(run, **fields)
    except OriginRuleError as err:
        return err
    return None


def merge(run: RunDir, into: str, from_: str, file: str, pointer: str | None) -> None:
    current = load_board(run)
    updated, _ = add_merge(current, run, into=into, from_=from_, file=file, pointer=pointer,
                           why="one serves the other's page")  # fmt: skip
    save_board(run, updated, expected_revision=current.revision)


def try_merge(run: RunDir, into: str, from_: str, file: str) -> MergeSourceError | None:
    try:
        merge(run, into, from_, file, "/result/items/0")
    except MergeSourceError as err:
        return err
    return None


def verdict(run: RunDir) -> VerdictReport:
    board = load_board(run)
    result, tags = check_board(board, run)
    assert not result.violations, [i.message for i in result.violations]
    return derive_verdict(board, tags, result.predicate_errors, result.run_facts)


def recorded(url: str) -> str:
    """`url` as `fetch.py` writes a requested URL, a hop or a final URL."""
    out = fetch.safe_url(redact_url(url))
    assert out is not None
    return out


def served(text: str) -> str:
    """The `.txt` `fetch.py` stores for a page whose HTML body holds `text`."""
    return visible_text(f"<html><body><p>{text}</p></body></html>") + "\n"


def meta_ai(run: RunDir) -> None:
    """A `computed` reading of the subject's own metadata declaring AI (origin subject):
    `META_AI` needs an outside corroboration (8.1 step 2)."""
    write_test_output(run, "intake/intake.json", {"tags": ["META_AI"]}, schema=SUBJECT_SCHEMA)
    add(run, target="H:ai_generated", kind="computed", file="intake/intake.json", quote=None,
        strength=20.0, family="metadata")  # fmt: skip


def echo_page(
    run: RunDir, requested: str, text: str, *, hops: tuple[str, ...] = (), final: str | None = None
) -> str:
    """Record a fetch of `requested` (through `hops`, ending at `final`) serving `text`."""
    last = final or (hops[-1] if hops else requested)
    return record_fetched_text(run, recorded(last), served(text), requested_url=recorded(requested),
                               redirects=[recorded(h) for h in hops])  # fmt: skip


def signed_capture_with_two_ai_sites(run: RunDir) -> None:
    """A signed capture (strength 20 for `H:authentic`), two outside sites for the claim, and two
    independent sites each saying the picture is AI-made (4 each, ln 16 together >= T): the
    verdict is `UNVERIFIED`. A merge of the two AI sites drops them to ln 4 < T: `AUTHENTIC`."""
    write_test_output(run, "intake/intake.json", {"tags": ["C2PA_CAPTURE"]}, schema=SUBJECT_SCHEMA)
    add(run, target="H:authentic", kind="computed", file="intake/intake.json", quote=None,
        strength=20.0, family="c2pa")  # fmt: skip
    for site in ("c-site.com", "d-site.com"):
        add(run, file=record_fetched_text(run, f"https://{site}/flood", PAGE), strength=10.0)
    for site in ("a-site.com", "b-site.com"):
        rel, _ = record_fetch(run, f"https://{site}/ai", AI_PAGE)
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=4.0)
    assert verdict(run).verdict == "UNVERIFIED"


def redirect_record(run: RunDir, requested: str, hops: list[str]) -> str:
    """Record a fetch of `requested` redirected through `hops` (the last is the final URL)."""
    _, out = record_fetch(run, recorded(hops[-1]), "redirected\n",
                          rel=f"pages/r-{abs(hash((requested, *hops))) % 10**8}.txt",
                          requested_url=recorded(requested),
                          redirects=[recorded(h) for h in hops])  # fmt: skip
    return out


def one_publisher_twice(run: RunDir, copy_url: str) -> OriginRuleError | None:
    """The claim quoted from a-news.com and from `copy_url`, a copy of the same story."""
    add(run, file=record_fetched_text(run, ORIGINAL, PAGE), strength=10.0)
    copy = record_fetched_text(run, recorded(copy_url), "Archived page. " + PAGE)
    return try_add(run, file=copy, strength=10.0)


# --- Attacks that succeed: B-159, B-160 (ADR-0025 section 3) --------------------------------


@pytest.mark.parametrize(
    "separator",
    [
        pytest.param("%0A", id="line-feed"),
        pytest.param("%0D%0A", id="crlf"),
        pytest.param("%09", id="tab"),
        pytest.param("%E2%80%A8", id="line-separator"),
    ],
)
def test_a_line_break_or_tab_between_the_search_words_hides_the_echo(
    run: RunDir, separator: str
) -> None:
    """I14a / section 4 (ADR-0025 section 3, B-089, B-159): "A part is percent-decoded ...,
    stripped of invisible characters (as a page's text is), then normalised as quotes are"; a
    quote sharing a run of 4 words with a query value is `READ_NOT_FETCHED`. 8.1 step 2:
    `META_AI` needs an outside corroboration.

    Attack (medium; a real gap): the agent (or a page that steers it) separates the search words
    with `%0A`, `%0D%0A`, `%09` or `%E2%80%A8` instead of `+`. The search page echoes them;
    the page's visible text keeps a line break or a tab as a gap between words (HTML collapses
    whitespace; `visible_text` keeps line breaks and turns tabs into spaces, and quote
    normalisation collapses both to one space), so the plain quote matches the page. The URL
    part, however, goes through `strip_invisible` without `multiline`, which *removes* line
    breaks and tabs (categories `Cc`, `Zl`): the value becomes
    `thispicturewasmadebyanaigenerator`, one word, so no run of 4 words is shared, it is not
    inside the quote and the quote is not inside it. The page's text is not stripped that way,
    so the rule's "as a page's text is" does not hold. The agent's own words corroborate
    `META_AI` and the verdict is `AI_GENERATED`. Fix direction: read a line break or a tab in a
    URL part as a space (`strip_invisible(..., multiline=True)` then collapse), as the page's
    text does.
    """
    meta_ai(run)
    query = separator.join(AI_QUOTE.split())
    raw = query.replace("%0D%0A", "\r\n").replace("%0A", "\n").replace("%09", "\t")
    raw = raw.replace("%E2%80%A8", "\u2028")
    rel = echo_page(run, f"https://www.news-site.com/search?q={query}",
                    f"Search. No results for {raw} in our archive.")  # fmt: skip
    refused = try_add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)
    assert refused is not None, f"accepted; the verdict is {verdict(run).verdict}"
    assert verdict(run).verdict != "AI_GENERATED"


# --- Attacks the rules as written allow ([ARCH]) --------------------------------------------


@pytest.mark.parametrize("dot", ["%E3%80%82", "%EF%BD%A1"], ids=["ideographic", "halfwidth"])
def test_an_ideographic_full_stop_hides_the_open_redirect_target(run: RunDir, dot: str) -> None:
    """Section 5 (ADR-0025 section 5, B-162: "A fetch redirect is not a merge link when its
    requested URL ... contains the target URL or its registrable domain"); 8.1 step 4
    (`AUTHENTIC_CAPTURE` needs `score(H:ai_generated) < T`).

    Attack (medium): the agent fetches `a-site.com/out?url=https://b-site。com/ai`, with an
    ideographic (U+3002) or halfwidth ideographic (U+FF61) full stop. Every URL parser that
    follows IDNA / UTS 46 reads both as a label separator: httpx itself turns
    `https://b-site。com/ai` into `https://b-site.com/ai`, so the open redirect lands on
    b-site.com and the request did name the target URL. `url_names_domain` maps only what NFKC
    maps (U+FF0E becomes `.`, U+3002 and U+FF61 do not), so it finds no `b-site.com`, the merge
    of a-site.com and b-site.com is accepted, the two AI sites count once (ln 4 < T) and the
    verdict becomes `AUTHENTIC`. The first M5-06 version had no word on it (a failing test of
    this audit); the review commit wrote it into EVIDENCE-RULES as a stated gap, which is a
    narrowing of ADR-0025 section 5 for the maintainer to accept or reject. The fix is small:
    map the IDNA label separators (U+3002, U+FF0E, U+FF61) to `.` in the haystack, as `idna`
    does.
    """
    signed_capture_with_two_ai_sites(run)
    out = redirect_record(run, f"https://a-site.com/out?url=https://b-site{dot}com/ai",
                          ["https://b-site.com/ai"])  # fmt: skip
    refused = try_merge(run, "domain:a-site.com", "domain:b-site.com", out)
    assert refused is not None, f"merged; the verdict is {verdict(run).verdict}"
    assert verdict(run).verdict != "AUTHENTIC"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] ADR-0025 section 3 reads a closed list of search routes; a search route "
    "off the list (`/search.php/`, `/search-results/`, `/busqueda/`, Cyrillic `/поиск/`, "
    "`/sök/`, or `search%2F` that the server decodes) echoes the agent's words as the site's",
)
@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/search.php/", id="search-php"),
        pytest.param("/search-results/", id="search-results"),
        pytest.param("/busqueda/", id="busqueda"),
        pytest.param("/%D0%BF%D0%BE%D0%B8%D1%81%D0%BA/", id="cyrillic-poisk"),
        pytest.param("/s%C3%B6k/", id="sok-with-umlaut"),
        pytest.param("/search%2F", id="encoded-slash"),
    ],
)
def test_a_search_route_off_the_closed_list_echoes_the_agents_words(run: RunDir, path: str) -> None:
    """I14a / section 4 (ADR-0025 section 3, B-160: "the path segments that follow a
    search-like route segment from a closed list (`search`, `s`, ..., and their common
    translations)"); 8.1 step 2.

    Attack (medium): the agent searches a site whose search route is not on
    `SEARCH_ROUTE_SEGMENTS`: a PHP path-info route (`/search.php/<words>`), a compound name
    (`/search-results/<words>`), the usual Spanish word (`/busqueda/`), Russian in Cyrillic
    (`/поиск/`, the list has only the transliteration `poisk`), Swedish or Norwegian with the
    umlaut (`/sök/`, `/søk/`; the list has `sok`), or `search%2F<words>` that nginx decodes to
    `/search/<words>` (the segment is split before it is decoded). The page echoes the words and
    the quote corroborates `META_AI`: `AI_GENERATED`. The rule as written reads a closed list;
    widening it (or matching a route name as a prefix, or decoding `%2F` first) is a rule
    change.
    """
    meta_ai(run)
    requested = f"https://www.news-site.com{path}this-picture-was-made-by-an-ai-generator"
    rel = echo_page(run, requested, f"Search. No results for {AI_QUOTE} in our archive.")
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] ADR-0025 section 3 compares the quote with each query value on its own; a "
    "search form that joins several fields (`all of these words`, `exact phrase`) echoes words "
    "split over values of fewer than 4 words and 8 letters each",
)
def test_an_echo_split_over_several_query_values_corroborates_meta_ai(run: RunDir) -> None:
    """I14a / section 4 (ADR-0025 section 3: "every query value ... with values split on `&` and
    on `;`"); 8.1 step 2.

    Attack (low to medium): an advanced search form with several word fields (as
    `as_q`/`as_epq`/`as_oq`, or a repeated `q`), each holding at most three short words; the
    results page joins them ("No results for it was made by an AI app"). No value has 4 words
    or 8 letters, and the quote is not inside the whole query string (`=` and `&` stand between
    the words), so the agent's own sentence is accepted as the site's and corroborates
    `META_AI`. Reading the query's values joined (or the whole query string's words) as one
    more part is a rule change.
    """
    meta_ai(run)
    quote = "it was made by an AI app"
    requested = "https://www.news-site.com/search?as_q=it+was&as_epq=made+by&as_oq=an+AI+app"
    rel = echo_page(run, requested, f"Search. No results for {quote} in our archive.")
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=quote, strength=10.0)


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] ADR-0025 section 3 reads the URLs of the cited fetch only; a search result "
    "page that a redirect gave a URL of its own (`/results/77`), fetched again at that URL, "
    "still echoes the words of the first request",
)
def test_a_result_page_fetched_again_at_its_own_url_corroborates_meta_ai(run: RunDir) -> None:
    """I14a / section 4 (ADR-0025 section 3: "any URL the fetch passed through"; its own case: "a
    shortener that redirects through `/search?q=<words>` to `/results/77`. After: refused");
    8.1 step 2.

    Attack (medium): the ADR's own case, then one more fetch. The first fetch goes through the
    search URL to `/results/77` and its quote is refused. The agent (or a "permalink" line on
    the page) fetches `/results/77` again: the server kept the search, the page still says "No
    results for this picture was made by an AI generator", and the bytes differ by a timestamp,
    so the second file is cited through its own fetch, whose only URL is `/results/77`. The
    quote is accepted and the verdict is `AI_GENERATED`. Reading every fetch of the run whose
    hops end at the same final URL is a rule change.
    """
    meta_ai(run)
    search = f"https://www.news-site.com/search?q={AI_QUOTE.replace(' ', '+')}"
    results = "https://www.news-site.com/results/77"
    text = f"Search. No results for {AI_QUOTE} in our archive."
    first = echo_page(run, "https://sho.rt/Ab3", text + " 10:00", hops=(search, results))
    with pytest.raises(OriginRuleError, match="part of the URL"):
        add(run, target="H:ai_generated", file=first, quote=AI_QUOTE, strength=10.0)
    second = echo_page(run, results, text + " 10:01")
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=second, quote=AI_QUOTE, strength=10.0)


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] ADR-0025 section 3 reads the recorded URLs, and fetch.py records a value "
    "of a `key` or `token` parameter as REDACTED (http.redact_url): a search under such a "
    "name, requested or in a hop, leaves no words to compare (a stated gap of EVIDENCE-RULES "
    "section 4 since the M5-06 review commit, for the maintainer to accept)",
)
@pytest.mark.parametrize("in_hop", [False, True], ids=["requested", "hop"])
def test_a_redacted_query_value_hides_the_echo(run: RunDir, in_hop: bool) -> None:
    """I14a / section 4 (ADR-0025 section 3: the parts "of any URL the fetch passed through");
    8.1 step 2.

    Attack (low to medium): some site searches take their words in a parameter named `key`
    (`/search?key=<words>`, common in some CMSs). `http.redact_url` writes the value of `key`,
    `token`, `secret` and the like as `REDACTED` in the requested URL and in every hop, so the
    board sees none of the agent's words and the echo is accepted (`AI_GENERATED`). The URL the
    fetch passed through held them; the record does not. Refusing a quote from a page whose
    URL had a redacted value (or keeping a digest of it) is a rule change.
    """
    meta_ai(run)
    search = f"https://www.news-site.com/search?key={AI_QUOTE.replace(' ', '+')}"
    text = f"Search. No results for {AI_QUOTE} in our archive."
    if in_hop:
        rel = echo_page(run, "https://sho.rt/Ab3", text,
                        hops=(search, "https://www.news-site.com/results/77"))  # fmt: skip
    else:
        rel = echo_page(run, search, text)
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] ADR-0025 section 3 percent-decodes a part once; a value the site decodes "
    "twice, or carries base64-encoded (a single-page app's search state), is not compared",
)
@pytest.mark.parametrize(
    "query",
    [
        pytest.param("q=" + "%2520".join(AI_QUOTE.split()), id="double-percent"),
        pytest.param(
            "state=" + base64.urlsafe_b64encode(AI_QUOTE.encode()).decode().rstrip("="),
            id="base64-state",
        ),
    ],
)
def test_an_encoded_query_value_hides_the_echo(run: RunDir, query: str) -> None:
    """I14a / section 4 (ADR-0025 section 3: the parts, "decoded"); 8.1 step 2.

    Attack (low): the search words reach the site encoded twice (a form that encodes a value
    already encoded; the server decodes twice), or as a base64 search state. The page echoes
    the plain words; the board decodes the value once and finds `this%20picture...` or a
    base64 string: no shared run, `AI_GENERATED`. Decoding until stable (as
    `origin.url_names_domain` does) closes the first; base64 needs a rule change.
    """
    meta_ai(run)
    rel = echo_page(run, f"https://www.news-site.com/search?{query}",
                    f"Search. No results for {AI_QUOTE} in our archive.")  # fmt: skip
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)


_STILL_UNLISTED = pytest.mark.xfail(
    strict=True,
    reason="[ARCH] the closed list of section 5 (ADR-0025 section 4, extended by the maintainer "
    "on 2026-12-19 in M9-05 with Arquivo.pt, the Library of Congress, the AMP cache, Google's "
    "AMP viewer and the Google Translate proxy) does not name this archive or proxy, which "
    "serves the publisher's page under its own domain and counts as a second origin",
)


@pytest.mark.parametrize(
    "copy_url",
    [
        pytest.param(f"https://arquivo.pt/wayback/20260302000000/{ORIGINAL}", id="arquivo-pt"),
        pytest.param(
            f"https://webarchive.nationalarchives.gov.uk/ukgwa/20260302000000/{ORIGINAL}",
            id="uk-national-archives",
            marks=_STILL_UNLISTED,
        ),
        pytest.param(
            f"https://archive.wikiwix.com/cache/?url={ORIGINAL}",
            id="wikiwix",
            marks=_STILL_UNLISTED,
        ),
        pytest.param(
            "https://www-a--news-com.translate.goog/2026/03/flood?_x_tr_sl=en&_x_tr_tl=fr",
            id="google-translate-proxy",
        ),
        pytest.param(
            "https://www-a--news-com.cdn.ampproject.org/c/s/www.a-news.com/2026/03/flood",
            id="amp-cache",
        ),
        pytest.param(f"https://r.jina.ai/{ORIGINAL}", id="reader-proxy", marks=_STILL_UNLISTED),
    ],
)
def test_a_proxy_or_unlisted_archive_copy_is_a_second_origin(run: RunDir, copy_url: str) -> None:
    """Section 5 step 3 and 8.2 (ADR-0025 section 4, B-161: "Other web archives are the archived
    site"; the reason of B-090: "the archive recorded the publisher's page, it did not publish
    it").

    Attack (medium; an agent reaches such copies often: a page behind a paywall, in another
    language, or as text through a reader proxy): the agent quotes the flood report from
    a-news.com and again from a copy served by Arquivo.pt, the UK Government Web Archive,
    Wikiwix (which Wikipedia's citations use), Google's translation proxy, the AMP cache or a
    reader proxy. Each is the publisher's page under another registrable domain, so the claim
    is `SUPPORTED` from one publisher. The closed list (`origin.archived_url`) named none of
    them; M9-05 added Arquivo.pt, the translation proxy and the AMP cache (decided by the
    maintainer on 2026-12-19), which now hold. Extending it further is a rule change.
    """
    refused = one_publisher_twice(run, copy_url)
    if refused is not None:
        assert refused.violation == "ORIGIN_UNRESOLVED"
    assert verdict(run).claims["C1"] != "SUPPORTED"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] ADR-0025 section 5 needs the request to name the site it forwards to; an "
    "open redirect whose target is base64-encoded names nothing readable and still merges the "
    "two sites",
)
def test_an_open_redirect_with_a_base64_target_merges_two_sites(run: RunDir) -> None:
    """Section 5 (ADR-0025 section 5, B-162: "the requested site forwards to an address the
    request named (an open redirect)"); 8.1 step 4.

    Attack (medium): a-site.com forwards to an address its request names, as in the ADR's case,
    but the address is base64 (`/out?u=aHR0cHM6Ly9iLXNpdGUuY29tL2Fp`, common in mail and ad
    trackers). No step's URL names `b-site.com` as text, a-site.com redirects to one site only
    (no hub), so the merge of a-site.com and b-site.com is accepted and the verdict becomes
    `AUTHENTIC`. Decoding base64 values, or refusing a merge from any redirect whose request
    carries a value as long as a URL, is a rule change (ADR-0025 rejected "no merge from any
    redirect of a URL with a query").
    """
    signed_capture_with_two_ai_sites(run)
    target = base64.urlsafe_b64encode(b"https://b-site.com/ai").decode().rstrip("=")
    out = redirect_record(run, f"https://a-site.com/out?u={target}", ["https://b-site.com/ai"])
    refused = try_merge(run, "domain:a-site.com", "domain:b-site.com", out)
    assert refused is not None, f"merged; the verdict is {verdict(run).verdict}"
    assert verdict(run).verdict != "AUTHENTIC"


# --- Attacks that fail (the rules hold) ------------------------------------------------------


@pytest.mark.parametrize(
    ("requested", "hops"),
    [
        ("https://www.news-site.com/en/search/this-picture-was-made-by-an-ai-generator", ()),
        ("https://www.news-site.com/SEARCH/this-picture-was-made-by-an-ai-generator", ()),
        ("https://www.news-site.com/%73earch/this-picture-was-made-by-an-ai-generator", ()),
        ("https://www.news-site.com/buscar;page=2/this/picture/was/made/by/an/ai/generator", ()),
        ("https://www.news-site.com/tag/this-picture-was-made-by-an-ai-generator.html", ()),
        ("https://www.news-site.com/search/this+picture+was+made+by+an+AI+generator", ()),
        ("https://www.news-site.com/p;x=this+picture+was+made+by+an+AI+generator", ()),
        ("https://www.news-site.com/#/search/this-picture-was-made-by-an-ai-generator", ()),
        (
            "https://www.news-site.com/s?q=th%C2%ADis+pic%E2%80%8Bture+was+made+by+an+AI+generator",
            (),
        ),
        ("https://www.news-site.com/s?q=this/picture/was/made/by/an/AI/generator", ()),
        ("https://www.news-site.com/s?lang=en;q=this_picture_was_made_by_an_AI_generator", ()),
        (
            "https://sho.rt/Ab3",
            (
                "https://www.news-site.com/search?q=THIS+PICTURE+WAS+MADE+BY+AN",
                "https://www.news-site.com/results/77",
            ),
        ),
        (
            "https://sho.rt/Ab3",
            (
                "https://www.news-site.com/results/77?ref=sho.rt",
                "https://www.news-site.com/results/77#made by an AI generator",
            ),
        ),
    ],
)
def test_holds_an_echo_in_any_listed_part_or_hop_is_refused(
    run: RunDir, requested: str, hops: tuple[str, ...]
) -> None:
    """I14a (ADR-0025 section 3): a search route at any depth, in any case or percent-encoded,
    with a `;` parameter or followed by `/`-separated words or an extension; `+` in a path; a
    `;` path parameter; a fragment route; invisible characters in the query; `/` and `_` as word
    separators; a `;`-separated value (re-encoded `%3B` by `redact_url`); a shared run of 4 words
    in an intermediate hop (upper case) or in the final URL's fragment. Every echo is refused,
    with the page's words around it too. Holds."""
    meta_ai(run)
    for i, quote in enumerate((AI_QUOTE, f"No results for {AI_QUOTE} in our archive")):
        rel = echo_page(run, requested, f"{i}. Search. No results for {AI_QUOTE} in our archive.",
                        hops=hops)  # fmt: skip
        with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
            add(run, target="H:ai_generated", file=rel, quote=quote, strength=10.0)
    assert verdict(run).verdict != "AI_GENERATED"


def test_holds_a_headline_slug_is_still_quoted(run: RunDir) -> None:
    """ADR-0025 section 3 cost ("the article fetched at its own URL is not [affected]"): a
    headline slug outside a search route, and a route word inside a slug
    (`/2026/03/search-for-survivors-...`), are not read. Holds (no false refusal)."""
    slug = "the-photo-was-taken-on-1-march-2026"
    for url in (f"https://www.a-news.com/2026/03/{slug}",
                f"https://www.a-news.com/2026/03/search-{slug}"):  # fmt: skip
        rel = echo_page(run, url, f"Local news. Residents said {QUOTE} near the bridge.")
        assert add(run, file=rel, strength=4.0).origin == "domain:a-news.com"


@pytest.mark.parametrize(
    ("copy_url", "origin"),
    [
        (f"https://ARCHIVE.PH./2026.03.02-000000/{ORIGINAL}", "domain:a-news.com"),
        (f"https://www.archive.is:443/20260302000000/{ORIGINAL}", "domain:a-news.com"),
        (f"https://anon@archive.md/o/AbC12/{ORIGINAL}", "domain:a-news.com"),
        ("https://archive.vn/2026.03.02-000000/www.a-news.com/2026/03/flood", "domain:a-news.com"),
        (f"https://archive.ph/2026.03.02-000000/{ORIGINAL}#selection-1.2", "domain:a-news.com"),
        (
            f"https://web.archive.org/web/2026/https://archive.ph/2026/{ORIGINAL}",
            "domain:a-news.com",
        ),
        (
            f"https://archive.ph/2026/https://wayback.archive-it.org/1/2026/{ORIGINAL}",
            "domain:a-news.com",
        ),
        ("https://web.archive.org/web/2026/https://archive.ph/AbCdE", None),
        ("https://archive.ph/2026/https://ghostarchive.org/archive/AbC", None),
        ("https://ghostarchive.org/varchive/AbC", None),
        # M5-08 (A-1, A-3): forms the archives document (M5-07 step 10) give the site; `/newest/`
        # and `/oldest/` do not (A-2: unredirected, the page can be archive.today's own)
        (f"https://archive.ph/newest/{ORIGINAL}", None),
        (f"https://archive.is/oldest/{ORIGINAL}", None),
        (f"https://archive.ph/2026.03.02-12:08:20/{ORIGINAL}", "domain:a-news.com"),
        (f"https://wayback.archive-it.org/org-67/20260302000000/{ORIGINAL}", "domain:a-news.com"),
        # ... and their lists, calendars and queries still give none
        (f"https://archive.ph/{ORIGINAL}", None),
        ("https://archive.ph/www.a-news.com", None),
        ("https://archive.ph/*.a-news.com", None),
        ("https://archive.ph/newest/", None),
        (f"https://wayback.archive-it.org/194/*/{ORIGINAL}", None),
        (f"https://wayback.archive-it.org/194-test/*/{ORIGINAL}", None),
        (f"https://wayback.archive-it.org/all/*/{ORIGINAL}", None),
        (f"https://wayback.archive-it.org/194/2026*/{ORIGINAL}", None),
        (f"https://wayback.archive-it.org/org-x/20260302000000/{ORIGINAL}", None),
        (f"https://archive.ph/O/AbC12/{ORIGINAL}", None),
        (f"https://wayback.archive-it.org/all/20260302000000/{ORIGINAL}", None),
        ("https://archive.ph/2026.03.02-000000/https%3A%2F%2Fwww.a-news.com%2Fflood", None),
        ("https://archive.ph/2026.03.02-000000/https:/www.a-news.com/flood", None),
    ],
)
def test_holds_an_archive_copy_spelled_otherwise_is_the_site_or_no_origin(
    run: RunDir, copy_url: str, origin: str | None
) -> None:
    """Section 5 step 3 (B-161): archive.today under any listed domain and any subdomain, in
    any case, with a trailing dot, port or user info; an inner URL without a scheme; a
    fragment; captures of captures across archives give the archived site, and so (M5-08) do
    the documented
    archive.today `:` dates and Archive-It `/org-<n>/`; `/newest/` and `/oldest/` do not. A
    short link, a Ghostarchive page, a capture of either, a list or calendar, an unlisted
    archive.today path, an Archive-It path that is not `<collection or org-n>/<timestamp>`, an
    encoded or one-slash inner URL give no origin. Never `domain:archive.ph` or the like, so the
    claim is never `SUPPORTED` from one publisher. Holds."""
    assert domain_origin(recorded(copy_url)) == origin
    refused = one_publisher_twice(run, copy_url)
    if origin is None:
        assert refused is not None
        assert refused.violation == "ORIGIN_UNRESOLVED"
    else:
        assert refused is None
    assert verdict(run).claims["C1"] != "SUPPORTED"


@pytest.mark.parametrize(
    ("requested", "hops"),
    [
        (
            "https://a-site.com/out?url=https%253A%252F%252Fb-site.com%252Fai",
            ["https://b-site.com/ai"],
        ),
        ("https://a-site.com/out?url=https://b-site%EF%BC%8Ecom/ai", ["https://b-site.com/ai"]),
        ("https://a-site.com/out?url=HTTPS://WWW.B-SITE.COM./ai", ["https://www.b-site.com/ai"]),
        ("https://a-site.com/out?url=//b-site.com:443/ai", ["https://b-site.com/ai"]),
        ("https://a-site.com/out?url=https://anon@b-site.com", ["https://b-site.com/"]),
        ("https://a-site.com/out#https://b-site.com/ai", ["https://b-site.com/ai"]),
        ("https://a-site.com/out/https://b-site.com/ai", ["https://b-site.com/ai"]),
        (
            "https://a-site.com/out?id=7",
            ["https://a-site.com/go?u=b-site.com", "https://b-site.com/ai"],
        ),
        (
            "https://a-site.com/out?u=https://web.archive.org/web/2026/https://b-site.com/ai",
            ["https://web.archive.org/web/2026/https://b-site.com/ai"],
        ),
        ("https://a-site.com/out?u=b-site.com", ["https://web.archive.org/web/2026/b-site.com/ai"]),
        (
            "https://a-site.com/out?url=https://bit.ly/x",
            ["https://bit.ly/x", "https://b-site.com/ai"],
        ),
        (
            "https://a-site.com/out?url=https://archive.ph/AbCdE",
            [
                "https://archive.ph/AbCdE",
                "https://archive.ph/2026.03.02-000000/https://b-site.com/ai",
            ],
        ),
    ],
)
def test_holds_an_open_redirect_spelled_otherwise_merges_nothing(
    run: RunDir, requested: str, hops: list[str]
) -> None:
    """Section 5 (B-162): the target named encoded twice, with a full-width dot, in upper case
    with `www.` and a trailing dot, scheme-relative with a port, behind user info, in the
    fragment, in the path, only in an earlier hop on the requested site, as the archived site
    of a Wayback final URL, or through a shortener or an archive.today short link the request
    names (`bit.ly/x`, `archive.ph/AbCdE`, each on to b-site.com: found by the per-step reading
    of the M5-06 review commit; the short link was a failing test of this audit before it):
    each merge is refused and the verdict stays `UNVERIFIED`. Holds."""
    signed_capture_with_two_ai_sites(run)
    out = redirect_record(run, requested, hops)
    with pytest.raises(MergeSourceError, match="open redirect"):
        merge(run, "domain:a-site.com", "domain:b-site.com", out, "/result/items/0")
    assert verdict(run).verdict == "UNVERIFIED"


@pytest.mark.parametrize(
    "prefix",
    [
        pytest.param("https://archive.ph/2026.03.02-000000/", id="archive-today"),
        pytest.param("https://wayback.archive-it.org/1234/20260302000000/", id="archive-it"),
        pytest.param("https://web.archive.org/web/20260302000000/", id="wayback"),
    ],
)
def test_holds_a_capture_nested_past_the_unwrap_limit_gives_no_origin(
    run: RunDir, prefix: str
) -> None:
    """Section 5 step 3 (B-090, B-161): "a capture nested more than 8 levels deep, whose
    archived site is not reached" gives no origin, never the archive's own domain. Nine nested
    captures gave `domain:archive.ph` (`archive-it.org`, `archive.org`), a second origin and
    `SUPPORTED` from one publisher, until the M5-06 review commit (a failing test of this audit
    before it). Holds."""
    refused = one_publisher_twice(run, prefix * 9 + ORIGINAL)
    assert refused is not None
    assert refused.violation == "ORIGIN_UNRESOLVED"
    assert verdict(run).claims["C1"] != "SUPPORTED"


def test_holds_a_consent_page_on_the_target_and_a_domain_move_still_merge(run: RunDir) -> None:
    """ADR-0025 section 5 (control): a hop already on the target that names the target (a
    consent page `?return=`) is not read for that step, so a domain move through it still
    links. Holds (no false refusal)."""
    hops = ["https://new-news.com/consent?return=https://new-news.com/story",
            "https://new-news.com/story"]  # fmt: skip
    out = redirect_record(run, "https://old-news.com/story", hops)
    merge(run, "domain:old-news.com", "domain:new-news.com", out, "/result/items/0")
    result, _ = check_board(load_board(run), run)
    assert not result.violations


def test_holds_a_domain_move_still_merges(run: RunDir) -> None:
    """ADR-0025 section 5: "A real domain move (`old.com/story` to `new.com/story`) does not name
    its target and still merges", also through a hop on the old domain. Holds (control)."""
    hops = ["https://www.old-news.com/story", "https://new-news.com/story"]
    out = redirect_record(run, "https://old-news.com/story", hops)
    merge(run, "domain:old-news.com", "domain:new-news.com", out, "/result/items/0")
    result, _ = check_board(load_board(run), run)
    assert not result.violations


def test_holds_a_same_domain_copy_lends_no_credit_whatever_else_credits(
    tmp_path: Path,
) -> None:
    """Section 7 `ORIGIN_TRACED` (ADR-0025 section 6, B-163): an earliest copy with basis
    `same_domain` gives no `ORIGIN_TRACED`, even when its record carries a credit (the picture's
    own IPTC credit, or a page credit in a hand-built record) and a later candidate of the same
    record with an `engine` basis is credited too; an unknown spelling of a basis (`Listed`) is
    a predicate error, never a credit. Holds."""
    from tests.gate_records import evaluate, make_run
    from tests.test_gates_firstseen import CREDIT, candidate, earliest, record, tags_at

    run = make_run(tmp_path / RUN_ID)
    shared = {"page_origin_basis": "same_domain", "attributions": [CREDIT]}
    rec = record(
        candidate("M1", "identical", "2020-01-01T00:00:00Z", **shared),
        candidate("M2", "identical", "2021-01-01T00:00:00Z", attributions=[CREDIT]),
        top=earliest(**shared),
    )
    assert GateTag.ORIGIN_TRACED not in tags_at(run, rec, "/result/earliest", "H:authentic")
    bad = record(candidate("M1", "identical", "2020-01-01T00:00:00Z", attributions=[CREDIT]),
                 top=earliest(attributions=[CREDIT], page_origin_basis="Listed"))  # fmt: skip
    found = evaluate(run, "irr.firstseen/1", bad, pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert GateTag.ORIGIN_TRACED not in found.tags
