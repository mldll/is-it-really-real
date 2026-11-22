"""Adversarial tests for task M5-08 (EVIDENCE-RULES sections 4 and 5, invariants I14 and I14a;
ADR-0025 sections 3-5 and amendment A6).

Each test attacks one of the three M5-08 changes that touch what the board accepts:

- N-3: `fetch.py` records a request's `requested_url` as requested (`http.record_url`) when it
  carries no secret, instead of the sorted, re-encoded `http.redact_url` form; hops and the
  final URL keep the HTTP layer's redacted form;
- N-7: `envelope.parse_json_bytes` refuses JSON nested deeper than `MAX_JSON_DEPTH`;
- A-1 and A-3: `origin.archived_url` reads archive.today dates with `:` and Archive-It
  `/org-<n>/<timestamp>/<URL>`. A-2 (`/newest/<URL>`, `/oldest/<URL>`) was withdrawn in the
  M5-08 review: both give no origin, as before M5-08.

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is one the rules as written allow but that defeats their stated
purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other test
is an attack that failed ("holds").

Boards are built through the library API (`add_evidence`, `add_merge`, `check_board`,
`derive_verdict`), as `board.py` does. Fetch outputs are recorded through `RunDir.write_output`
(`tests.conftest.record_fetch`), with each URL written as `fetch.py` writes it since M5-08: the
requested URL by `requested` (`fetch.safe_url(http.record_url(url))`), hops and the final URL
by `hop` (`fetch.safe_url(http.redact_url(url))`). Page texts are what `fetch.py` stores: the
visible text of the served HTML (`visible_text.visible_text`). `irr.test/2` stands in for
`irr.intake/1` (declared origin `subject`); its predicate returns the cited object's `tags`.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import fetch
import pytest
from irr_common import outputs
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
from irr_common.envelope import MAX_JSON_DEPTH, UntrustedText
from irr_common.hashing import sha256_file
from irr_common.http import record_url, redact_url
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
ORIGINAL = "https://www.a-news.com/2026/03/flood"
RESULTS = "https://www.news-site.com/results/77"
ARCHIVE_IT_ORG = "https://wayback.archive-it.org/org-67/20260302000000/"
COLON_DATE = "https://archive.ph/2026.03.02-12:08:20/"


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


def merge(run: RunDir, into: str, from_: str, file: str) -> None:
    current = load_board(run)
    updated, _ = add_merge(
        current,
        run,
        into=into,
        from_=from_,
        file=file,
        pointer="/result/items/0",
        why="one serves the other's page",
    )
    save_board(run, updated, expected_revision=current.revision)


def verdict(run: RunDir) -> VerdictReport:
    board = load_board(run)
    result, tags = check_board(board, run)
    assert not result.violations, [i.message for i in result.violations]
    return derive_verdict(board, tags, result.predicate_errors, result.run_facts)


def requested(url: str) -> str:
    """`url` as `fetch.py` writes a requested URL since M5-08 (`Fetcher._item`); a URL over
    `MAX_URL_CHARS` is written `(URL too long)`."""
    return fetch.safe_url(record_url(url)) or "(URL too long)"


def hop(url: str) -> str:
    """`url` as `fetch.py` writes a redirect hop or a final URL (the HTTP layer's redacted,
    sorted form, then `safe_url`)."""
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
    add(
        run,
        target="H:ai_generated",
        kind="computed",
        file="intake/intake.json",
        quote=None,
        strength=20.0,
        family="metadata",
    )


def page(run: RunDir, url: str, text: str, *, hops: tuple[str, ...] = ()) -> str:
    """Record a fetch of `url` (through `hops`, the last the final URL) serving `text`, with
    every URL written as `fetch.py` writes it since M5-08."""
    last = hops[-1] if hops else url
    return record_fetched_text(
        run,
        hop(last),
        served(text),
        requested_url=requested(url),
        redirects=[hop(h) for h in hops],
    )


def redirect_record(run: RunDir, url: str, hops: list[str]) -> str:
    """Record a fetch of `url` redirected through `hops` (the last is the final URL)."""
    _, out = record_fetch(
        run,
        hop(hops[-1]),
        "redirected\n",
        rel=f"pages/r-{abs(hash((url, *hops))) % 10**8}.txt",
        requested_url=requested(url),
        redirects=[hop(h) for h in hops],
    )
    return out


def signed_capture_with_two_ai_sites(run: RunDir) -> None:
    """A signed capture (strength 20 for `H:authentic`), two outside sites for the claim, and two
    independent sites each saying the picture is AI-made: `UNVERIFIED`. A merge of the two AI
    sites gives `AUTHENTIC` (as in test_board_m5_06_attacks)."""
    write_test_output(run, "intake/intake.json", {"tags": ["C2PA_CAPTURE"]}, schema=SUBJECT_SCHEMA)
    add(
        run,
        target="H:authentic",
        kind="computed",
        file="intake/intake.json",
        quote=None,
        strength=20.0,
        family="c2pa",
    )
    for site in ("c-site.com", "d-site.com"):
        add(run, file=record_fetched_text(run, f"https://{site}/flood", PAGE), strength=10.0)
    for site in ("a-site.com", "b-site.com"):
        rel, _ = record_fetch(run, f"https://{site}/ai", f"Fact check: {AI_QUOTE}.\n")
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=4.0)
    assert verdict(run).verdict == "UNVERIFIED"


def no_capture_page(url: str) -> str:
    """The visible text of the page archive.today serves for `/newest/<url>` when it holds no
    capture of `url`: its own page, naming the URL, at the requested address (no redirect)."""
    return f"archive.today webpage capture. No results for {url}. Archive this URL?"


# --- Attacks that succeed -----------------------------------------------------------------------


@pytest.mark.parametrize("in_hop", [False, True], ids=["requested", "hop"])
def test_a_url_too_long_to_record_hides_the_echo(run: RunDir, in_hop: bool) -> None:
    """I14a / section 4 ("Every URL the fetch passed through is read"); 8.1 step 2.

    Attack (low): the agent adds a 2,100-character dummy parameter to its search URL
    (`&pad=aaaa...`), so `fetch.safe_url` gives None and the record says `(URL too long)`. The
    site redirects to `/results/77` and shows "No results for this picture was made by an AI
    generator". No recorded URL holds the words: the quote is accepted and corroborates
    `META_AI` (`AI_GENERATED`). The same holds for a long hop behind a shortener. The stated
    gaps of section 4 name redacted secret values, not unrecorded URLs.
    """
    meta_ai(run)
    search = f"https://www.news-site.com/search?q={AI_QUOTE.replace(' ', '+')}&pad={'a' * 2100}"
    assert requested(search) == "(URL too long)"
    text = f"Search. No results for {AI_QUOTE} in our archive."
    if in_hop:  # the hop as fetch.py records it: `safe_url(hop) or "(URL too long)"`
        first, hops = requested("https://sho.rt/Ab3"), ["(URL too long)", hop(RESULTS)]
    else:
        first, hops = requested(search), [hop(RESULTS)]
    rel = record_fetched_text(run, hop(RESULTS), served(text), requested_url=first, redirects=hops)
    # Fixed in M6-06 (ADR-0028 Q7): READ_URL_UNRECORDED; a strict xfail of B-199 before.
    with pytest.raises(OriginRuleError, match="too long to record") as refused:
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)
    assert refused.value.violation == "READ_URL_UNRECORDED"
    assert ("hop 1" if in_hop else "requested URL") in refused.value.message


# --- Attacks that fail (the rules hold) ---------------------------------------------------------


def test_holds_a_semicolon_in_the_search_words_is_refused_behind_a_redirect(run: RunDir) -> None:
    """I14a / section 4 ("Every URL the fetch passed through is read: the requested URL, each
    redirect hop ... and the final URL"; "a shared run of 4 words suffices"); 8.1 step 2.

    Attack (low to medium): the agent searches `?q=it+is+an;AI+fake`. The site reads one value
    (`;` is no separator for it), shows "Search results for it is an AI fake" and answers
    through a redirect to a result URL without the query (`/results/77`). Until M5-08 the
    requested URL was recorded by `redact_url`, which re-encodes the `;` as `%3B`. With the
    raw form of N-3 the board split the value at `;` into "it is an" and "AI fake" (3 and 2
    words, under 8 letters each), the hops did not carry the query, and the agent's sentence
    corroborated `META_AI` (`AI_GENERATED`): a failing test of this audit until the M5-08
    review commit, which also reads each `&` value whole (`textnorm._url_parts`). Holds.
    """
    meta_ai(run)
    quote = "it is an AI fake"
    url = "https://www.news-site.com/s?q=it+is+an;AI+fake"
    rel = page(run, url, f"Search results for {quote}: no articles.", hops=(RESULTS,))
    refused = try_add(run, target="H:ai_generated", file=rel, quote=quote, strength=10.0)
    assert refused is not None, f"accepted; the verdict is {verdict(run).verdict}"
    assert "part of the URL that was requested" in str(refused)
    assert verdict(run).verdict != "AI_GENERATED"


def test_holds_a_semicolon_echo_without_a_redirect_is_refused(run: RunDir) -> None:
    """I14a (control): without a redirect the same echo is refused, and the verdict stays below
    `AI_GENERATED`. Holds."""
    meta_ai(run)
    quote = "it is an AI fake"
    url = "https://www.news-site.com/s?q=it+is+an;AI+fake"
    rel = page(run, url, f"Search results for {quote}: no articles.")
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=quote, strength=10.0)
    assert verdict(run).verdict != "AI_GENERATED"


@pytest.mark.parametrize(
    "url",
    [
        "https://www.news-site.com/s?this+picture+was+made+by+an+AI+generator",  # a bare key
        "https://www.news-site.com/s?z=1&q=this%20picture%20was%20made+by+an+AI+generator",
        "https://www.news-site.com/s?q=this+picture+was+made+by+an+AI+generator&a",
        "https://www.news-site.com/s?q=this%2Bpicture%2Bwas%2Bmade%2Bby%2Ban%2BAI%2Bgenerator",
        "https://www.news-site.com/s?q=this+pic%C2%ADture+was+made+by+an+AI+gen%E2%80%8Berator",
        "https://www.news-site.com/s?lang=en;q=this_picture_was_made_by_an_AI_generator",
        "https://www.news-site.com/s?q=this+picture;was+made;by+an;AI+generator",
        "https://www.news-site.com/s?q=this;picture;was;made;by;an;AI;generator",
    ],
)
def test_holds_a_raw_requested_url_still_echoes_behind_a_redirect(run: RunDir, url: str) -> None:
    """I14a (ADR-0025 section 3) over the M5-08 raw form of the requested URL, behind a
    redirect whose hop has no query (so only the requested URL holds the words): a bare query
    key (which `redact_url` turned into an empty value, so the raw form reads more than
    before), an unsorted query, `%20` and `+` mixed, `%2B` between the words, invisible
    characters inside words, a `;`-separated parameter with `_` between the words, and `;`
    inside one value between short word groups. Each quote is refused. Holds."""
    meta_ai(run)
    rel = page(run, url, f"Search. No results for {AI_QUOTE} in our archive.", hops=(RESULTS,))
    with pytest.raises(OriginRuleError, match="part of the URL that was requested"):
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)


@pytest.mark.parametrize(
    "url",
    [
        "https://a-site.com/out?https://b-site.com/ai",  # a bare key names the target
        "https://a-site.com/out?z=1&u=b-site.com",  # unsorted
        "https://a-site.com/out?u=b-site.com;x=1",  # `;` after the target
        "https://a-site.com/out?u=https%3A%2F%2Fb-site.com%2Fai&a",
        "https://a-site.com/out?u=b-site%2Ecom",
        f"https://a-site.com/out?u={COLON_DATE}https://b-site.com/ai",
    ],
)
def test_holds_a_raw_requested_url_naming_its_target_merges_nothing(run: RunDir, url: str) -> None:
    """Section 5 (B-162) over the M5-08 raw form of the requested URL: a target named by a bare
    query key, in an unsorted query, before a `;`, percent-encoded, with an encoded dot, or
    through an archive.today capture with a `:` date (A-1): the open redirect merges nothing
    and the verdict stays `UNVERIFIED`. The requested domain is the same in the raw and the
    redacted form. Holds."""
    signed_capture_with_two_ai_sites(run)
    out = redirect_record(run, url, ["https://b-site.com/ai"])
    assert domain_origin(requested(url)) == domain_origin(hop(url)) == "domain:a-site.com"
    with pytest.raises(MergeSourceError, match="open redirect"):
        merge(run, "domain:a-site.com", "domain:b-site.com", out)
    assert verdict(run).verdict == "UNVERIFIED"


@pytest.mark.parametrize("form", ["newest", "oldest"])
def test_holds_a_newest_url_without_a_capture_mints_no_origin(run: RunDir, form: str) -> None:
    """Section 5 step 3 ("A web-archive copy is the archived URL's domain: the archive recorded
    the publisher's page, it did not publish it"), I14; 8.2 (independent origins). M5-08
    acceptance criterion 7: "a `/newest/` or `/oldest/` URL with no capture ... is never read as
    the archived site's words".

    Attack (low): the agent fetches `archive.ph/newest/https://www.b-site.com/<slug>` and
    `.../https://www.c-site.com/<slug>` for two sites that never published the story.
    archive.today holds no capture of either and answers 200 with its own page, which names
    the URL, at the `/newest/` address. With A-2 as first written each quote was given
    `domain:b-site.com` and `domain:c-site.com`, two publishers minted by the agent, and `C1`
    was `SUPPORTED` with no publisher at all (a failing test of this audit). Since the M5-08
    review commit both forms give no origin (`ORIGIN_UNRESOLVED`), as before M5-08. Holds."""
    slug = "the-photo-was-taken-on-1-march-2026"
    for site in ("www.b-site.com", "www.c-site.com"):
        target = f"https://{site}/2026/03/{slug}"
        url = f"https://archive.ph/{form}/{target}"
        rel = page(run, url, no_capture_page(target))
        refused = try_add(run, file=rel, quote=slug, strength=10.0)
        assert refused is not None, f"archive.today's own page read as {domain_origin(hop(url))}"
        assert refused.violation == "ORIGIN_UNRESOLVED"
    assert verdict(run).claims["C1"] != "SUPPORTED"


@pytest.mark.parametrize(
    ("copy_url", "origin"),
    [
        (f"{COLON_DATE}{ARCHIVE_IT_ORG}{ORIGINAL}", "domain:a-news.com"),
        (f"{ARCHIVE_IT_ORG}{COLON_DATE}{ORIGINAL}", "domain:a-news.com"),
        (f"https://web.archive.org/web/2026/{COLON_DATE}{ORIGINAL}", "domain:a-news.com"),
        (f"https://archive.is/2026:03:02/{ORIGINAL}", "domain:a-news.com"),
        (f"https://archive.ph/newest/https://archive.ph/2026/{ORIGINAL}", None),
        (f"https://archive.ph/oldest/https://web.archive.org/web/2026/{ORIGINAL}", None),
        (f"{COLON_DATE}https://archive.is/newest/{ORIGINAL}", None),
        (f"{ARCHIVE_IT_ORG}https://archive.ph/oldest/{ORIGINAL}", None),
        (f"{COLON_DATE}https://archive.ph/AbCdE", None),  # a short link inside
        (f"{COLON_DATE}https://archive.ph/{ORIGINAL}", None),  # a list inside
        (f"{ARCHIVE_IT_ORG}https://archive.ph/", None),  # the archive's own page
        (f"{COLON_DATE}?url=https://www.a-news.com/", None),
        (f"https://archive.ph/newest/{ORIGINAL}", None),
        (f"https://archive.ph/oldest/{ORIGINAL}", None),
        (f"https://wayback.archive-it.org/org-67/*/{ORIGINAL}", None),
        (f"https://wayback.archive-it.org/org-/2026/{ORIGINAL}", None),
        (f"https://wayback.archive-it.org/org-67-test/2026/{ORIGINAL}", None),
        (COLON_DATE * 9 + ORIGINAL, None),
        (ARCHIVE_IT_ORG * 9 + ORIGINAL, None),
    ],
)
def test_holds_a_new_archive_form_is_the_site_once_or_no_origin(
    run: RunDir, copy_url: str, origin: str | None
) -> None:
    """Section 5 step 3 (ADR-0025 section 4, amendment A6): the M5-08 forms (a `:` date,
    Archive-It `/org-<n>/`) nested in and around other captures give the archived site, the
    same origin as the site's own copy; `/newest/` and `/oldest/` alone or inside them, a short
    link, a list or the archive's own page inside them, a query in place of the URL, an
    Archive-It calendar or a malformed organisation, and a nesting past 8 levels give no
    origin. Never the archive's domain, so `C1` is never `SUPPORTED` from one publisher.
    Holds."""
    assert domain_origin(hop(copy_url)) == origin
    add(run, file=record_fetched_text(run, ORIGINAL, PAGE), strength=10.0)
    copy = record_fetched_text(run, hop(copy_url), "Archived page. " + PAGE)
    refused = try_add(run, file=copy, strength=10.0)
    if origin is None:
        assert refused is not None
        assert refused.violation == "ORIGIN_UNRESOLVED"
    else:
        assert refused is None
    assert verdict(run).claims["C1"] != "SUPPORTED"


def deep_tags_output(run: RunDir, rel: str, depth: int) -> None:
    """A traced `irr.test/2` envelope giving `META_AI`, whose whole file is nested `depth` levels
    (the envelope and `result` are two of them), recorded in the output ledger with these bytes
    under its schema, as a script whose output a hostile input made deep would record it."""
    write_test_output(run, rel, {"tags": ["META_AI"], "deep": "@@"}, schema=SUBJECT_SCHEMA)
    path = run.path / rel
    inner = depth - 2
    text = path.read_text(encoding="utf-8").replace('"@@"', "[" * inner + "1" + "]" * inner)
    path.write_text(text, encoding="utf-8")
    record = {
        "path": rel,
        "sha256": sha256_file(path),
        "schema": SUBJECT_SCHEMA,
        "tool": "test",
        "tool_version": "0",
    }
    outputs.append_record(run, outputs.OutputRecord.model_validate(record))


@pytest.mark.parametrize("depth", [MAX_JSON_DEPTH, MAX_JSON_DEPTH + 1, 990, 2000])
def test_holds_a_deep_recorded_output_is_an_envelope_by_the_limit_alone(
    run: RunDir, depth: int
) -> None:
    """Section 4 ("computed": a recorded envelope of this run tracing to the subject) and N-7
    (`MAX_JSON_DEPTH`): a recorded output giving `META_AI`, nested to the limit, is an envelope
    and its `computed` item is accepted (`META_AI` still needs an outside corroboration); one
    level past the limit, or at 990 levels (which `json.loads` alone parses on CPython 3.11)
    or 2,000 (which it does not), it is no envelope: no `computed` item cites it and an
    `observed` item citing it carries `agent`. The verdict is never `AI_GENERATED`, and the
    outcome is decided by the limit alone, the same on 3.11 and 3.14. Holds."""
    deep_tags_output(run, "intake/deep.json", depth)
    computed = {
        "target": "H:ai_generated",
        "kind": "computed",
        "file": "intake/deep.json",
        "quote": None,
        "strength": 20.0,
        "family": "metadata",
    }
    if depth <= MAX_JSON_DEPTH:
        item = add(run, **computed)
        assert item.cited_schema == SUBJECT_SCHEMA
        _, tags = check_board(load_board(run), run)
        assert GateTag.META_AI in tags[item.id]
    else:
        with pytest.raises(BadInputError):  # no envelope: not computed, no derived origin
            add(run, **computed)
        item = add(
            run,
            target="H:ai_generated",
            kind="inferred",
            file="intake/deep.json",
            quote=None,
            strength=3.0,
        )
        assert item.origin == "agent"
        assert item.cited_schema is None
    assert verdict(run).verdict != "AI_GENERATED"


def test_holds_search_words_in_a_parameter_name_are_refused(run: RunDir) -> None:
    """ADR-0028 Q8 (B-200), I14a: a page fetched from `?<the search words>=1` that repeats them
    cannot be quoted; before M6-06 only values were read. Holds."""
    meta_ai(run)
    quote = "this picture was made by an AI generator"
    url = "https://www.news-site.com/s?" + quote.replace(" ", "+") + "=1"
    rel = page(run, url, f"Search results for {quote}: no articles.", hops=(RESULTS,))
    refused = try_add(run, target="H:ai_generated", file=rel, quote=quote, strength=10.0)
    assert refused is not None, f"accepted; the verdict is {verdict(run).verdict}"
    assert "part of the URL that was requested" in str(refused)
