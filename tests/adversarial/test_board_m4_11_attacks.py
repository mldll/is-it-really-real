"""Adversarial tests for task M4-11 (ADR-0023 sections 1-2; EVIDENCE-RULES sections 4, 5, 7, 9,
10, invariants I14 and I14a).

Each test is an attack on the M4-11 rules: the requester's words echoed by a page (B-089), a
Wayback capture counted as the archived site (B-090), redirect hubs (B-091), predicate errors on
untraced envelopes (B-093), which page lends its origin to a picture (B-096, B-151), page-less
copies (B-112), one picture counting once (B-133, B-138 d) and links between frames and areas
(B-098).

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is one the rules as written allow but that defeats their stated
purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other test
is an attack that failed ("holds").

Boards are built through the library API (`add_evidence`, `add_merge`, `check_board`,
`derive_verdict`), as `board.py` does. Fetch outputs are recorded through `RunDir.write_output`
(`tests.conftest.record_fetch`), as `fetch.py` writes them; no ledger line is forged. Page texts
are written as `fetch.py` stores them: visible text with invisible characters removed
(`visible_text`, `untrusted.strip_invisible`). `irr.test/1` declares nothing; `irr.test/2`
stands in for `irr.intake/1` (declared origin `subject`). The test predicate returns the tags in
the cited object's `tags` field and raises on a `boom` field.
"""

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
from irr_common.cli import BadInputError
from irr_common.envelope import UntrustedText
from irr_common.fetch_model import CandidateRef, FetchItem, FetchResult
from irr_common.gates.match import copy_links
from irr_common.rundir import RunDir
from irr_common.untrusted import strip_invisible

from tests.conftest import record_fetch, record_fetched_text, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import write_plain_intake

RUN_ID = "20260304T050607Z-0123abcd"
TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"  # declared origin subject, like irr.intake/1
QUOTE = "the photo was taken on 1 March 2026"
PAGE = f"Local news. Residents said {QUOTE} near the bridge.\n"
AI_QUOTE = "this picture was made by an AI generator"
AI_PAGE = f"Fact check: {AI_QUOTE}, the agency said.\n"


def tags_or_boom(ctx: GateContext) -> frozenset[GateTag]:
    obj = ctx.target_object
    if "boom" in obj:
        raise KeyError("digital_source_type")
    return frozenset(GateTag(t) for t in obj.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_or_boom)
    register_gate(SUBJECT_SCHEMA, tags_or_boom)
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


def merge(run: RunDir, into: str, from_: str, file: str, pointer: str | None) -> None:
    current = load_board(run)
    updated, _ = add_merge(current, run, into=into, from_=from_, file=file, pointer=pointer,
                           why="one serves the other's page")  # fmt: skip
    save_board(run, updated, expected_revision=current.revision)


def verdict(run: RunDir) -> VerdictReport:
    board = load_board(run)
    result, tags = check_board(board, run)
    assert not result.violations, [i.message for i in result.violations]
    return derive_verdict(board, tags, result.predicate_errors, result.run_facts)


def meta_ai(run: RunDir, strength: float) -> None:
    """A `computed` reading of the subject's own metadata declaring AI (origin subject)."""
    write_test_output(run, "intake/intake.json", {"tags": ["META_AI"]}, schema=SUBJECT_SCHEMA)
    add(run, target="H:ai_generated", kind="computed", file="intake/intake.json", quote=None,
        strength=strength, family="metadata")  # fmt: skip


def visible(text: str) -> str:
    """The page text as `fetch.py` stores it: invisible characters removed."""
    return strip_invisible(text)


# --- Attacks that succeed: B-089 ------------------------------------------------------------


@pytest.mark.parametrize("invisible", ["%E2%80%8B", "%C2%AD", "%E2%81%A0"])  # ZWSP, SHY, WJ
def test_an_invisible_character_in_the_query_hides_the_echo(run: RunDir, invisible: str) -> None:
    """I14a / section 4 (B-089, ADR-0023 section 1.2): "a quote echoed from the fetch item's
    query or fragment is never `read` evidence"; 8.1 step 2 (`META_AI` needs an outside source).

    Attack (medium; a real gap): the agent puts an invisible character (a zero-width space, a
    soft hyphen or a word joiner, percent-encoded) inside a word of its search query. The search
    page echoes the query; `fetch.py` stores the visible text with invisible characters removed
    (`untrusted.strip_invisible`), so the page's `.txt` holds the plain words. The URL part is
    normalised "as quotes are", which keeps invisible characters, so the plain quote is neither
    in the query nor contains the (invisible-marked) value: the agent's own words are accepted
    as the site's and corroborate `META_AI`. Fix direction: drop invisible characters from the
    URL parts as `fetch.py` drops them from the page text.
    """
    meta_ai(run, 20.0)
    query = AI_QUOTE.replace("generator", f"gene{invisible}rator").replace(" ", "+")
    url = f"https://www.news-site.com/search?q={query}"
    echoed = AI_QUOTE.replace("generator", "gene​rator")
    rel = record_fetched_text(run, url, visible(f"Search. No results for “{echoed}”.\n"))
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)
    assert verdict(run).verdict != "AI_GENERATED"


@pytest.mark.parametrize(
    ("url", "text", "quote"),
    [
        pytest.param(
            "https://www.news-site.com/search?q=this+picture+was+made+by+an+AI+generator",
            "Search. No results for this picture was made by an AI generator in our archive.\n",
            "was made by an AI generator in our archive",
            id="quote-overlaps-the-echo",
        ),
        pytest.param(
            "https://www.news-site.com/search?lang=en;q=this+picture+was+made+by+an+AI+generator",
            "Search. No results for this picture was made by an AI generator in our archive.\n",
            "this picture was made by an AI generator in our archive",
            id="semicolon-separated-value",
        ),
    ],
)
def test_a_quote_around_a_partial_echo_corroborates_meta_ai(
    run: RunDir, url: str, text: str, quote: str
) -> None:
    """I14a / section 4 (B-089: "an echo quoted with the page's own words around it") and 8.1
    step 2.

    Attack (medium): the agent searches a news site for `this picture was made by an AI
    generator`; the page answers "No results for this picture was made by an AI generator in
    our archive". The quote "was made by an AI generator in our archive" is not inside the query
    and does not contain the whole value, so it is accepted; "made by an AI generator" is the
    agent's own words. Likewise a value behind `;` (a separator for many servers) is read as
    part of the previous value (`lang`), so even the whole echo plus page words passes.
    Closed by M5-06 (ADR-0025 section 3, B-159): a run of 4 words shared with a value, values
    split on `;` too.
    """
    meta_ai(run, 20.0)
    rel = record_fetched_text(run, url, text)
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=quote, strength=10.0)
    assert verdict(run).verdict != "AI_GENERATED"


@pytest.mark.parametrize(
    ("requested", "final"),
    [
        pytest.param(
            "https://www.news-site.com/search/this%20picture%20was%20made%20by%20an%20AI%20generator",
            None,
            id="search-route-in-path",
        ),
        pytest.param(
            "https://www.news-site.com/search;q=this+picture+was+made+by+an+AI+generator",
            None,
            id="path-parameter",
        ),
        pytest.param(
            "https://sho.rt/Ab3",  # -> news-site.com/search?q=... -> news-site.com/results/77
            "https://www.news-site.com/results/77",
            id="query-only-in-an-intermediate-redirect",
        ),
    ],
)
def test_a_search_echo_outside_the_recorded_query_corroborates_meta_ai(
    run: RunDir, requested: str, final: str | None
) -> None:
    """I14a / section 4 (B-089) and 8.1 step 2. The stated gap is a page that answers 200 for a
    missing path and repeats it; these are broader.

    Attack (medium): many sites route search through the path (`/search/<terms>`, `/tag/<x>`),
    accept `;` path parameters, or redirect a query to a result page without one. The page
    echoes the agent's words, and the quote is accepted with the site's origin. Closed by M5-06
    (ADR-0025 section 3, B-160): path segments after a search route, `;` path parameters and
    every recorded redirect hop (`irr.fetch/1` `redirects`) are read.
    """
    meta_ai(run, 20.0)
    text = f"Search. No results for “{AI_QUOTE}”.\n"
    hops = (
        [f"https://www.news-site.com/search?q={AI_QUOTE.replace(' ', '+')}", final]
        if final is not None
        else []
    )
    rel = record_fetched_text(run, final or requested, text, requested_url=requested,
                              redirects=hops)  # fmt: skip
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)
    assert verdict(run).verdict != "AI_GENERATED"


# --- Attacks that succeed: B-090 ------------------------------------------------------------


@pytest.mark.parametrize(
    "copy_url",
    [
        pytest.param(
            "https://web.archive.org/web/20260302000000/"
            "https://web.archive.org/web/20260301000000/https://www.a-news.com/2026/03/flood",
            id="nested-capture",
        ),
        pytest.param(
            "https://web.archive.org./web/20260302000000/https://www.a-news.com/2026/03/flood",
            id="trailing-dot-host",
        ),
        pytest.param(
            "https://anon@web.archive.org/web/20260302000000/https://www.a-news.com/2026/03/flood",
            id="userinfo",
        ),
    ],
)
def test_a_wayback_capture_spelled_otherwise_is_a_second_origin(run: RunDir, copy_url: str) -> None:
    """I14 / section 5 step 3 (B-090, ADR-0023 section 1.5): "A Wayback Machine capture is the
    archived URL's domain"; section 1 and 8.2 (`SUPPORTED` needs two distinct origins); one
    source, one spelling (`origin.py`: a trailing dot and user info are dropped elsewhere).

    Attack (medium): the agent quotes a news story from its site and from a Wayback capture
    whose URL `archived_url` does not recognise: a capture of a capture (the Wayback Machine
    serves `/web/<ts>/https://web.archive.org/web/<ts>/<URL>`), the host with a trailing dot,
    or user info before the host (httpx keeps both in the final URL). `_WAYBACK_RE` matches
    only the exact host `web.archive.org` and unwraps one level, so the copy carries
    `domain:archive.org` and one publisher's statement makes the claim `SUPPORTED`.
    """
    original = "https://www.a-news.com/2026/03/flood"
    add(run, file=record_fetched_text(run, original, PAGE), strength=10.0)
    copy = record_fetched_text(run, copy_url, "Wayback Machine. " + PAGE)
    assert add(run, file=copy, strength=10.0).origin == "domain:a-news.com"
    assert verdict(run).claims["C1"] != "SUPPORTED"


@pytest.mark.parametrize(
    ("copy_url", "origin"),
    [
        (
            "https://archive.ph/2026.03.02-000000/https://www.a-news.com/2026/03/flood",
            "domain:a-news.com",
        ),
        (
            "https://wayback.archive-it.org/1234/20260302000000/https://www.a-news.com/2026/03/flood",
            "domain:a-news.com",
        ),
        ("https://ghostarchive.org/archive/AbCdE", None),
    ],
)
def test_another_web_archive_copy_is_a_second_origin(
    run: RunDir, copy_url: str, origin: str | None
) -> None:
    """Section 1 / 8.2 and the reason of B-090 ("the archive recorded the publisher's page, it
    did not publish it"). Attack (medium): as the M3-09 Wayback attack, with another archive.
    Closed by M5-06 (ADR-0025 section 4, B-161): a form that carries the original URL is the
    archived site; one that hides it gives no origin (`ORIGIN_UNRESOLVED`)."""
    original = "https://www.a-news.com/2026/03/flood"
    add(run, file=record_fetched_text(run, original, PAGE), strength=10.0)
    copy = record_fetched_text(run, copy_url, "Archived page. " + PAGE)
    if origin is None:
        with pytest.raises(OriginRuleError) as caught:
            add(run, file=copy, strength=10.0)
        assert caught.value.violation == "ORIGIN_UNRESOLVED"
    else:
        assert add(run, file=copy, strength=10.0).origin == origin
    assert verdict(run).claims["C1"] != "SUPPORTED"


# --- Attacks that succeed: B-091 ------------------------------------------------------------


def test_one_open_redirect_merges_two_independent_sites(run: RunDir) -> None:
    """Section 5 (B-091: "a link shortener, an aggregator or an open redirect" merges nothing)
    and 8.1 step 4 (`AUTHENTIC_CAPTURE` needs `score(H:ai_generated) < T`).

    Attack (medium): the M3-09 hub case without the hub. a-site.com and b-site.com each say the
    picture is AI-made (ratio 16, verdict `UNVERIFIED`). The agent fetches a-site.com's open
    redirect to b-site.com once (`/out?url=...`): a-site.com redirects to one site only, so
    it is no hub, and the merge {a-site.com, b-site.com} is accepted; support falls to 4 and
    the verdict becomes `AUTHENTIC`. Closed by M5-06 (ADR-0025 section 5, B-162): the request
    names the target, so the merge is refused.
    """
    write_test_output(run, "intake/intake.json", {"tags": ["C2PA_CAPTURE"]}, schema=SUBJECT_SCHEMA)
    add(run, target="H:authentic", kind="computed", file="intake/intake.json", quote=None,
        strength=20.0, family="c2pa")  # fmt: skip
    for site in ("c-site.com", "d-site.com"):
        add(run, file=record_fetched_text(run, f"https://{site}/flood", PAGE), strength=10.0)
    for site in ("a-site.com", "b-site.com"):
        rel, _ = record_fetch(run, f"https://{site}/ai", AI_PAGE)
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=4.0)
    assert verdict(run).verdict == "UNVERIFIED"
    redirect = "https://a-site.com/out?url=https://b-site.com/ai"
    _, hop = record_fetch(run, "https://b-site.com/ai", "redirected\n", rel="pages/r.txt",
                          requested_url=redirect)  # fmt: skip
    with pytest.raises(MergeSourceError, match="open redirect"):
        merge(run, "domain:a-site.com", "domain:b-site.com", hop, "/result/items/0")
    assert verdict(run).verdict != "AUTHENTIC"


# --- Attacks that succeed: B-096 ------------------------------------------------------------

REV = "b" * 64
K1 = CandidateRef(revsearch_sha256=REV, id="K1")
OTHER_PICTURE = "https://upload.wikimedia.org/x/Unrelated_portrait.jpg"  # what the page shows


def fetch_item(**fields: Any) -> FetchItem:
    values: dict[str, Any] = {
        "requested_url": "", "final_url": None, "outcome": "fetched", "status": 200,
        "content_type": "image/jpeg", "kind": "image", "body": None, "text": None,
        "text_truncated": False, "sha1_base32": None, "title": None, "dates": [],
        "attributions": [], "ai_statements": [], "image_urls": [], "candidate": K1,
        "found_on": None, "notes": [], "requested_as": "image",
    }  # fmt: skip
    values.update(fields)
    values["final_url"] = values["final_url"] or values["requested_url"]
    return FetchItem.model_validate(values)


def credited_earliest(
    tmp_path: Path, media: MediaFixtures, page_url: str, picture_url: str, *, listed: bool
) -> tuple[RunDir, dict[str, Any]]:
    """The imported pairing (a page crediting a photographer; the subject's copy) through
    `fetch.page_origin_bases`, `match.py` and `firstseen.py`; returns the firstseen record."""
    from irr_common.gates.firstseen import installed_rules_sha256

    from tests.adversarial.test_board_m3_04_attacks import (
        CREDIT_A,
        FakeArchive,
        body_digest,
        image_item,
        make_run,
        page_item,
        ref,
        run_firstseen,
        run_match,
    )

    run = make_run(tmp_path, media.camera)
    page = page_item(ref(1), page_url, attributions=[CREDIT_A],
                     image_urls=[picture_url if listed else OTHER_PICTURE])  # fmt: skip
    picture = image_item(run, media.camera, "flood.jpg", ref(1), url=picture_url,
                         found_on=page_url, basis=None)  # fmt: skip
    requests = [fetch.Request(url=i.requested_url, candidate=ref(1), engine=False)
                for i in (page, picture)]  # fmt: skip
    items = fetch.page_origin_bases([page, picture], requests)
    result = FetchResult(items=items, rules_sha256=installed_rules_sha256(), user_agent="t")
    write_test_output(run, "pages/fetch-1.json", result.model_dump(mode="json"), inputs=[],
                      schema="irr.fetch/1")  # fmt: skip
    record = run_match(run, "pages/fetch-1.json")
    archive = FakeArchive(captures={
        picture_url: [("20200101000000", "200", body_digest(run, "flood.jpg"))],
    })  # fmt: skip
    _, doc = run_firstseen(run, record, archive)
    return run, doc


@pytest.mark.parametrize(
    ("page_url", "picture_url"),
    [
        pytest.param(
            "https://commons.wikimedia.org/wiki/File:Unrelated_portrait.jpg",
            "https://upload.wikimedia.org/wikipedia/commons/a/ab/Flood.jpg",
            id="wikimedia",
        ),
        pytest.param(
            "https://alice.github.io/about", "https://bob.github.io/flood.jpg", id="github-io"
        ),
        pytest.param(
            "https://alice.wordpress.com/2020/credits",
            "https://bob.files.wordpress.com/2026/03/flood.jpg",
            id="wordpress",
        ),
    ],
)
def test_an_unrelated_page_on_a_shared_host_lends_its_credit(
    tmp_path: Path, media: MediaFixtures, page_url: str, picture_url: str
) -> None:
    """Section 5 / section 7 `ORIGIN_TRACED` (B-096: a page lends its origin and credits only
    when it "may stand for the picture"; ADR-0023 section 2.1: "a page cannot lend its domain
    ... to a picture it does not show").

    Attack (medium): the agent imports one candidate pairing a page that credits a known
    photographer (another file on Wikimedia Commons, Alice's github.io site, Alice's
    wordpress.com blog) with the subject's copy hosted on the same registrable domain (Bob's
    upload). The page does not list the picture, and no engine paired them, but the picture
    gets the basis `same_domain`, so `firstseen.py` read the page's author as the earliest
    copy's credit and `ORIGIN_TRACED` was satisfied. Closed by M5-06 (ADR-0025 section 6,
    B-163): the basis stays `same_domain` (the page still lends its origin), but no credit is
    stored and no `ORIGIN_TRACED` follows. The same pairing with the picture listed on the page
    keeps both (control).
    """
    from tests.test_gates_firstseen import tags_at

    run, doc = credited_earliest(tmp_path / "a", media, page_url, picture_url, listed=False)
    earliest = doc["result"]["earliest"]
    assert earliest["page_origin_basis"] == "same_domain"
    assert earliest["attributions"] == []
    assert GateTag.ORIGIN_TRACED not in tags_at(run, doc["result"], "/result/earliest")

    run, doc = credited_earliest(tmp_path / "b", media, page_url, picture_url, listed=True)
    earliest = doc["result"]["earliest"]
    assert earliest["page_origin_basis"] == "listed"
    assert [s["excerpt"]["text"] for s in earliest["attributions"]] == ["Alice Photographer"]
    assert GateTag.ORIGIN_TRACED in tags_at(run, doc["result"], "/result/earliest")


# --- Attacks that fail (the rules hold) ------------------------------------------------------


def test_holds_the_echo_split_by_case_width_or_encoding_is_refused(run: RunDir) -> None:
    """I14a (B-089): the echo is found after percent-decoding, `+`, casefolding, NFKC (full-width
    letters) and with the page's words around a whole value; a fragment echo too. Holds."""
    cases = [
        "https://www.news-site.com/search?q=THIS%20picture+was+made+by+an+AI+generator",
        "https://www.news-site.com/search?q=\uff54\uff48\uff49\uff53+picture+was+made+by+an+AI+generator",
        "https://www.news-site.com/s?x=1&q=this+picture+was+made+by+an+AI+generator&y=2",
        "https://www.news-site.com/s#this picture was made by an AI generator",
    ]
    for i, url in enumerate(cases):
        rel = record_fetched_text(run, url, f"{i}. No results for {AI_QUOTE} in our archive.\n")
        for quote in (AI_QUOTE, f"No results for {AI_QUOTE} in our archive"):
            with pytest.raises(OriginRuleError, match="part of the URL"):
                add(run, target="H:ai_generated", file=rel, quote=quote, strength=10.0)


def test_holds_a_redirect_hub_is_found_across_spellings_and_archives(run: RunDir) -> None:
    """B-091: `t.co` and `WWW.T.CO.` are one requested domain, and a hub redirect through a
    Wayback capture counts too; the second merge is refused and the first fails `check`.
    Holds."""
    _, first = record_fetch(run, "https://a-site.com/ai", "a\n", rel="pages/r-a.txt",
                            requested_url="https://t.co/aaa")  # fmt: skip
    merge(run, "domain:t.co", "domain:a-site.com", first, "/result/items/0")
    _, second = record_fetch(
        run,
        "https://web.archive.org/web/2026/https://b-site.com/ai",
        "b\n",
        rel="pages/r-b.txt",
        requested_url="https://WWW.T.CO./bbb",
    )
    with pytest.raises(MergeSourceError, match="redirect hub"):
        merge(run, "domain:t.co", "domain:b-site.com", second, "/result/items/0")
    result, _ = check_board(load_board(run), run)
    assert [i.code for i in result.violations] == ["MERGE_UNSUPPORTED"]


def test_holds_an_inferred_item_on_any_record_is_the_agents(run: RunDir) -> None:
    """I14 (B-088): an `inferred` item citing a fetched page or a subject record carries
    `agent`; a typed site or `subject` is refused. Holds."""
    rel = record_fetched_text(run, "https://a-site.com/x", PAGE)
    write_test_output(run, "intake/intake.json", {"tags": []}, schema=SUBJECT_SCHEMA)
    for file in (rel, "intake/intake.json"):
        assert add(run, kind="inferred", file=file, quote=None, strength=2.0).origin == "agent"
        with pytest.raises(OriginRuleError):
            add(run, kind="inferred", file=file, quote=None, strength=2.0,
                origin="domain:a-site.com" if file == rel else "subject")  # fmt: skip


def test_holds_a_predicate_error_at_a_pointer_outside_the_result_gives_no_tags(
    run: RunDir,
) -> None:
    """B-093 / 8.3 step 0: an item at a pointer outside `/result` yields no tags whether or not
    the predicate would fail, so a quote is refused there (`/result` only) and the error at
    `/result` is reported. Holds."""
    write_test_output(run, "intake/ai.json", {"tags": ["C2PA_AI"]})
    add(run, target="H:ai_generated", kind="computed", file="intake/ai.json", quote=None,
        strength=20.0, family="c2pa", origin="subject")  # fmt: skip
    write_test_output(run, "pages/b.json", {"boom": True, "tags": ["C2PA_CAPTURE"], "n": QUOTE})
    with pytest.raises(BadInputError, match="must come from /result"):
        add(run, target="H:authentic", file="pages/b.json", quote=QUOTE, pointer="/params",
            origin="domain:example.com")  # fmt: skip
    add(run, target="H:authentic", file="pages/b.json", quote=QUOTE, origin="domain:example.com")
    assert verdict(run).verdict == "UNVERIFIED"  # the /result item's predicate error counts


def test_holds_crops_touching_missing_boxes_or_other_frames_are_not_linked() -> None:
    """B-098 (ADR-0023 section 1.8): two crops whose boxes only touch, a crop without a box,
    and near-duplicates of two keyframes link nothing; overlapping crops link. Holds."""

    def row(site: str, cls: str, box: list[int] | None, keyframe: int | None = None) -> Any:
        return {"class": cls, "keyframe": keyframe, "page_url": f"https://{site}/p",
                "page_origin_basis": "engine", "image_url": f"https://{site}/i.jpg",
                "alignment": None if box is None else {"overlap_box": box}}  # fmt: skip

    def links(*rows: Any) -> frozenset[frozenset[str]]:
        return copy_links({}, {"candidates": list(rows)}, "/result")

    assert (
        links(row("a.com", "crop", [0, 0, 50, 50]), row("b.com", "crop", [50, 0, 50, 50])) == set()
    )
    assert links(row("a.com", "crop", [0, 0, 50, 50]), row("b.com", "crop", None)) == set()
    assert links(row("a.com", "identical", None, 1), row("b.com", "identical", None, 2)) == set()
    assert links(row("a.com", "crop", [0, 0, 50, 50]), row("b.com", "crop", [49, 0, 50, 50])) == {
        frozenset({"domain:a.com", "domain:b.com"})
    }
