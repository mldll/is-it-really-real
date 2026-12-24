# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "httpcore>=1.0",
#     "httpx>=0.27",
#     "numpy>=1.26",
#     "pillow>=10.3",
#     "pydantic>=2.7",
#     "tldextract==5.4.0",
# ]
# ///
"""Find existing fact-checks of a claim or of a picture already found online (M5-03; ADR-0026
section 7).

`links` needs no key and opens no network connection: it prints and records the Google Fact
Check Explorer link for a query (by default the first 12 words of the subject's claimed
context) and one `site:` web search link per listed fact-checker of
`data/factcheck-sites.json` (those publishing in `--language`, when given), for a person or an
agent with its own browser to open.

`api` asks Google's Fact Check Tools API (the ClaimReview index) with the key in
`IRR_FACTCHECK_API_KEY`: by text (`--query`), or by the public URL of a copy of the picture
that this run already found and matched (`--image-url`). It sends the text or that URL, the
language and paging; never the subject file, and never a URL that could be a private link to
it (exit 4).

`import` (M8-07) records review page URLs found by text (an agent's own web search, a person's
link), one per line of a results file, as reviews to fetch. It sends nothing. Such a record is
neither an index's answer nor a reverse search; its review pages count as the API's do, through
the pictures their fetched pages show.

Meaning: a record is discovery only. A link is a place to look. A review row is what the index
holds, and any site owner can publish such markup: it is not evidence that a fact-check
exists, that it is about this picture, or that its rating is right. Fetch the review pages
(`fetch.py --candidates <record>`) and compare their pictures (`match.py`): a review counts
only when its page shows the picture (ADR-0026). A record gives no gate tag and cannot be
quoted; no result says no fact-check exists.

In a claims run (a text, no picture) a review counts by its rating instead: fetch the review
pages without pictures (`--page-pictures 0`), quote the review and compare the page texts
(`textmatch.py`). `api` and `import` print the next step of the run's mode.

Example:
    uv run scripts/factcheck.py links --run irr-runs/20260101T000000Z-1a2b3c4d --language es
    uv run scripts/factcheck.py api --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --query "flooded speedway photo"        # key in IRR_FACTCHECK_API_KEY
    uv run scripts/factcheck.py import --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --results reviews.txt --query "flooded speedway photo"
"""

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import irr_common
from irr_common import envelope
from irr_common.board_model import BOARD_FILE, media_subject
from irr_common.board_store import load_board
from irr_common.cli import (
    BadInputError,
    ExitCode,
    IrrError,
    RefusedError,
    UnavailableError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.envelope import Envelope, InputRef, NetworkLog, UntrustedText, read_envelope
from irr_common.factcheck_model import (
    MAX_REVIEWS,
    SHORT_CHARS,
    TEXT_CHARS,
    FactcheckLink,
    FactcheckResult,
    Review,
)
from irr_common.factcheck_rules import factcheckers_sha256, load_sites, publisher_for
from irr_common.fetch_model import CandidateRef
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.jsonio import atomic_write_bytes
from irr_common.match_model import NEAR_DUP_CLASSES, MatchResult
from irr_common.outputs import latest_records, recorded_output
from irr_common.revsearch_common import normalise_url
from irr_common.revsearch_model import RevsearchResult
from irr_common.rundir import RunDir
from irr_common.search_inputs import (
    check_language,
    clean_query,
    clean_text,
    is_language,
    read_text_file,
)
from irr_common.untrusted import strip_invisible

if TYPE_CHECKING:  # links loads no HTTP client (only `api` imports it)
    from irr_common.engines.factchecktools import ReviewRow
    from irr_common.http import HttpClient

SCHEMA = "irr.factcheck/1"
TOOL = "factcheck"
MATCH_SCHEMA = "irr.match/1"
REVSEARCH_SCHEMA = "irr.revsearch/1"
KEY_ENV = "IRR_FACTCHECK_API_KEY"
DEFAULT_OUT = "factcheck/factcheck-{sha8}.json"
IMPORTED_PATH = "factcheck/imported/{sha256}.txt"
RESERVED_DIRS = ("factcheck/imported/",)  # copies of imported results files: never an --out
MAX_RESULTS_BYTES = 4 * 1024 * 1024
IMPORT_PAGE_PICTURES = 8
EXPLORER_URL = "https://toolbox.google.com/factcheck/explorer/search/{query}"
SITE_SEARCH_URL = "https://www.bing.com/search?q={query}"
CONTEXT_WORDS = 12
DEFAULT_LIMIT = 20
MAX_LIMIT = MAX_REVIEWS
MAX_AGE_DAYS = 36500
SUMMARY_SITE_LINKS = 18
SUMMARY_REVIEWS = 10
NEXT_STEP = (
    "Fetch the review pages (fetch.py --candidates <this file>) and compare their pictures\n"
    "(match.py): a review counts only when its page shows the picture (ADR-0026)."
)
# Both next steps, for the help texts; `api` and `import` print the one of the run's mode.
NEXT_STEP_BY_MODE = (
    "Next, in a media run: fetch.py --candidates <record> --top <n> --page-pictures "
    f"{IMPORT_PAGE_PICTURES}, then match.py (a review counts only when its page shows the "
    "picture). In a claims run: fetch.py --candidates <record> --top <n> --page-pictures 0, then "
    "quote the review (board.py evidence add --kind read --quote) and run textmatch.py (a review "
    "counts by its rating, and no picture is fetched)."
)


# --- Cleaning ------------------------------------------------------------------------------


def context_query(run: RunDir) -> str:
    """The first CONTEXT_WORDS words of the subject's claimed context (untrusted text,
    cleaned). Raises BadInputError (exit 2) when the board has no claimed context."""
    context = media_subject(load_board(run), "factcheck.py without --query").claimed_context.text
    words = " ".join(strip_invisible(context, multiline=True).split()).split(" ")
    query = " ".join(words[:CONTEXT_WORDS]).strip()
    if not query:
        raise BadInputError(
            "the board has no claimed context to search for", hint="give the text with --query"
        )
    return clean_query(query)


def api_time(raw: str | None) -> str | None:
    """An API timestamp as RFC 3339 UTC (seconds), or None when it does not parse with a zone."""
    if not raw:
        return None
    try:
        value = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    if value.tzinfo is None:
        return None
    try:
        return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    except OverflowError, ValueError:
        return None


# --- links -----------------------------------------------------------------------------------


def search_links(query: str, language: str | None) -> list[FactcheckLink]:
    """The Explorer link for `query`, then one `site:` search link per entry of
    `data/factcheck-sites.json` whose languages include `language`'s primary subtag (every
    entry without a language), in file order."""
    explorer = EXPLORER_URL.format(query=quote(query, safe=""))
    if language is not None:
        explorer += f";hl={quote(language, safe='')}"
    links = [FactcheckLink(kind="explorer", publisher=None, domain=None, url=explorer)]
    primary = language.split("-", 1)[0].lower() if language else None
    for name, domain, languages in load_sites():
        if primary is not None and primary not in languages:
            continue
        url = SITE_SEARCH_URL.format(query=quote(f"site:{domain} {query}", safe=""))
        links.append(FactcheckLink(kind="site", publisher=name, domain=domain, url=url))
    return links


def write_links(
    run: RunDir, *, query: str | None, language: str | None, out: str | None
) -> tuple[Envelope[FactcheckResult], Path]:
    """Build the search links and write the record. No network, no key."""
    language = check_language(language)
    text = clean_query(query) if query is not None else context_query(run)
    request = {"command": "links", "query": text, "language": language}
    result = FactcheckResult(
        mode="links",
        query=UntrustedText(text=text),
        image_url=None,
        language=language,
        links=search_links(text, language),
        reviews=[],
        tools={"factcheckers_sha256": factcheckers_sha256()},
    )
    params: dict[str, Any] = {**request, "from_context": query is None}
    return _write(run, out, request, [], params, [], result, NetworkLog())


# --- api -------------------------------------------------------------------------------------


def public_image_url(run: RunDir, raw: str) -> tuple[str, InputRef]:
    """The URL to send for `--image-url`, and the match record that makes it public.

    Allowed (ADR-0026 section 7): the image URL (requested or final) of a row of a recorded
    `irr.match/1` output of this run whose class is a `NEAR_DUP` class, that is not near a
    limit, and whose picture an engine found (`page_origin_basis` `engine`) or a fetched page
    lists (`listed`) **and** whose candidate an index reported (`reported_by_an_index`): a
    search engine's result or a Fact Check Tools review, never an imported list. Anything else
    raises RefusedError (exit 4): a URL typed by hand, an imported candidate's page or picture
    (an unlisted share page names its picture too, and both can be secret links), a
    `fetch.py --url` item or the subject's path could be a private or signed link to the
    subject itself, which only `revsearch.py --allow-upload` may send.
    """
    refusal = RefusedError(
        "refusing to send this --image-url: it is not the picture URL of a near-duplicate row "
        "of a recorded match output of this run that a search engine found, or that the "
        "fetched page of an engine's or an index's result lists",
        hint="such a URL could be a private link to the subject; search by text with --query, "
        "or run revsearch.py, fetch.py and match.py first and pass a matched copy's image URL",
    )
    target = normalise_url(raw)
    if target is None:
        raise refusal
    for rel, record in sorted(latest_records(run).items()):
        if record.schema_ != MATCH_SCHEMA:
            continue
        try:
            path = run.resolve_inside(rel)
            if not path.is_file():
                continue
            sha = sha256_file(path)
            if recorded_output(run, rel, sha, MATCH_SCHEMA) is None:
                continue
            doc = read_envelope(path, MatchResult)
        except IrrError, OSError:
            continue
        if doc.run_id != run.run_id:
            continue
        for row in doc.result.candidates:
            if row.cls not in NEAR_DUP_CLASSES or row.near_threshold:
                continue
            urls = {normalise_url(url) for url in (row.image_url, row.image_final_url) if url}
            if target not in urls:
                continue
            if row.page_origin_basis == "engine" or (
                row.page_origin_basis == "listed" and reported_by_an_index(run, row.candidate)
            ):
                return target, InputRef(path=rel, sha256=sha)
    raise refusal


def reported_by_an_index(run: RunDir, candidate: CandidateRef | None) -> bool:
    """Whether a candidate's address came from an index and not from a person: its record
    (`candidate.revsearch_sha256`) is a recorded output of this run, unchanged, that is an
    `irr.revsearch/1` record of a search engine (mode `api`, or `browser` from a live search:
    a browser ran and no `--from-page`, as `fetch.py` reads it) or an `irr.factcheck/1` record
    of mode `api`. An imported list, a record parsed from a saved page, a `links` record and a
    record that is missing, edited or of another run give False: their addresses are typed or
    fed by hand and may be private links."""
    if candidate is None:
        return False
    for rel, record in sorted(latest_records(run).items()):
        if record.sha256 != candidate.revsearch_sha256:
            continue
        try:
            path = run.resolve_inside(rel)
            if not path.is_file() or sha256_file(path) != record.sha256:
                continue
            if recorded_output(run, rel, record.sha256, record.schema_) is None:
                continue
            if record.schema_ == SCHEMA:
                found = read_envelope(path, FactcheckResult)
                if found.run_id == run.run_id and found.result.mode == "api":
                    return True
            elif record.schema_ == REVSEARCH_SCHEMA:
                doc = read_envelope(path, RevsearchResult)
                result = doc.result
                live_browser = (
                    result.mode == "browser"
                    and result.browser is not None
                    and result.browser.browser is not None
                    and doc.params.get("from_page") is None
                )
                if doc.run_id == run.run_id and (result.mode == "api" or live_browser):
                    return True
        except IrrError, OSError:
            continue
    return False


def reviews_from_rows(rows: list[ReviewRow], limit: int) -> tuple[list[Review], list[str]]:
    """The API's rows as `Review`s, in order: texts cleaned and cut, dates parsed, the review
    URL normalised (a row without a usable URL is skipped with a warning)."""
    reviews: list[Review] = []
    warnings: list[str] = []
    for number, row in enumerate(rows, start=1):
        url = normalise_url(row.url) if row.url else None
        if url is None:
            warnings.append(f"result {number}: no usable review URL; skipped")
            continue
        if len(reviews) == limit:
            break
        listed = publisher_for(url)
        language = row.language if row.language and is_language(row.language) else None
        reviews.append(
            Review(
                id=f"K{len(reviews) + 1}",
                claim_text=clean_text(row.claim_text, TEXT_CHARS),
                claimant=clean_text(row.claimant, SHORT_CHARS),
                claim_date=api_time(row.claim_date),
                publisher_name=clean_text(row.publisher_name, SHORT_CHARS),
                publisher_site=clean_text(row.publisher_site, SHORT_CHARS),
                url=url,
                title=clean_text(row.title, TEXT_CHARS),
                textual_rating=clean_text(row.textual_rating, SHORT_CHARS),
                review_date=api_time(row.review_date),
                language=language,
                listed_publisher=listed.name if listed is not None else None,
            )
        )
    return reviews, warnings


def api_search(
    run: RunDir,
    *,
    query: str | None,
    image_url: str | None,
    language: str | None,
    max_age_days: int | None,
    limit: int,
    out: str | None,
    client: HttpClient | None = None,
    offline: bool = False,
) -> tuple[Envelope[FactcheckResult], Path]:
    """Ask the Fact Check Tools API (see the module docstring). Exit 2 for bad arguments, 4
    for an `--image-url` the policy refuses (before the key is read or anything is sent), 3
    without the key, for a refused key, an unreachable service or an offline miss."""
    language = check_language(language)
    if (query is None) == (image_url is None):
        raise BadInputError("give exactly one of --query and --image-url")
    if not 1 <= limit <= MAX_LIMIT:
        raise BadInputError(f"--limit must be between 1 and {MAX_LIMIT}")
    if max_age_days is not None:
        if image_url is not None:
            raise BadInputError("--max-age-days applies to --query only (not to --image-url)")
        if not 1 <= max_age_days <= MAX_AGE_DAYS:
            raise BadInputError(f"--max-age-days must be between 1 and {MAX_AGE_DAYS}")
    inputs: list[InputRef] = []
    text: str | None = None
    if image_url is not None:
        image_url, match_ref = public_image_url(run, image_url)
        inputs.append(match_ref)
    else:
        text = clean_query(query or "")
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise UnavailableError(
            f"no API key: set {KEY_ENV} in the environment",
            hint="the key is read from the environment only; without one, use "
            "`factcheck.py links` (search links, no key, no network)",
        )
    request = {
        "command": "api",
        "query": text,
        "image_url": image_url,
        "language": language,
        "max_age_days": max_age_days,
        "limit": limit,
    }
    out_path = _out_path(run, out, request)
    from irr_common import http
    from irr_common.engines import factchecktools

    own = client is None
    client = client or http.HttpClient(run.path.parent / ".irr-cache", offline=offline or None)
    try:
        rows = factchecktools.search(
            client,
            key,
            query=text,
            image_url=image_url,
            language=language,
            max_age_days=max_age_days,
            limit=limit,
        )
    finally:
        log = client.log
        if own:
            client.close()
    reviews, warnings = reviews_from_rows(rows, limit)
    result = FactcheckResult(
        mode="api",
        query=UntrustedText(text=text) if text is not None else None,
        image_url=image_url,
        language=language,
        links=[],
        reviews=reviews,
        tools={"factcheckers_sha256": factcheckers_sha256()},
    )
    params: dict[str, Any] = {**request, "offline": client.offline}
    return _write(run, out, request, inputs, params, warnings, result, log, out_path=out_path)


# --- import ----------------------------------------------------------------------------------


def read_results(results: Path) -> bytes:
    """The bytes of a results file of at most MAX_RESULTS_BYTES (`search_inputs.read_text_file`)."""
    return read_text_file(results, MAX_RESULTS_BYTES)


def reviews_from_text(text: str) -> tuple[list[Review], list[str]]:
    """The review page URLs of a results file as `Review`s `K<n>`, in order, every index field
    null: blank lines and `#` lines ignored; a line that is not one http(s) URL, or that repeats
    a kept URL (after `normalise_url`), skipped with a warning naming its line; at most
    MAX_REVIEWS kept, with one warning for the rest."""
    reviews: list[Review] = []
    warnings: list[str] = []
    seen: dict[str, int] = {}
    over = 0
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        url = normalise_url(line) if len(line.split()) == 1 else None
        if url is None:
            warnings.append(f"line {number}: not one http(s) URL; skipped")
            continue
        if url in seen:
            warnings.append(f"line {number}: already listed on line {seen[url]}; skipped")
            continue
        if len(reviews) == MAX_REVIEWS:
            over += 1
            continue
        seen[url] = number
        listed = publisher_for(url)
        reviews.append(
            Review(
                id=f"K{len(reviews) + 1}",
                claim_text=None,
                claimant=None,
                claim_date=None,
                publisher_name=None,
                publisher_site=None,
                url=url,
                title=None,
                textual_rating=None,
                review_date=None,
                language=None,
                listed_publisher=listed.name if listed is not None else None,
            )
        )
    if over:
        warnings.append(f"at most {MAX_REVIEWS} reviews are kept: {over} more skipped")
    if not reviews:
        warnings.append("no review page URL kept")
    return reviews, warnings


def import_reviews(
    run: RunDir, *, results: Path, query: str | None, language: str | None, out: str | None
) -> tuple[Envelope[FactcheckResult], Path]:
    """Record the review page URLs of a results file (see the module docstring). No network.
    Exit 2 for a refused file or argument, 4 for a refused `--out`; the copy is written only
    after both checks."""
    language = check_language(language)
    text = clean_query(query) if query is not None else None
    data = read_results(results)
    sha = sha256_bytes(data)
    request = {"command": "import", "results_sha256": sha, "query": text, "language": language}
    out_path = _out_path(run, out, request)
    reviews, warnings = reviews_from_text(data.decode("utf-8"))
    copy_path = run.output_path(IMPORTED_PATH.format(sha256=sha))
    copy_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(copy_path, data)
    copy = InputRef(path=run.relative(copy_path), sha256=sha)
    result = FactcheckResult(
        mode="import",
        query=UntrustedText(text=text) if text is not None else None,
        image_url=None,
        language=language,
        links=[],
        reviews=reviews,
        tools={"factcheckers_sha256": factcheckers_sha256()},
    )
    params: dict[str, Any] = {
        "command": "import",
        "results": copy.path,
        "query": text,
        "language": language,
    }
    return _write(
        run, out, request, [copy], params, warnings, result, NetworkLog(), out_path=out_path
    )


# --- Output ----------------------------------------------------------------------------------


def _out_path(run: RunDir, out: str | None, request: dict[str, Any]) -> Path:
    """`--out`, else `factcheck/factcheck-<sha8>.json` by the request (which never holds the
    key). An `--out` that names `board.json`, a path inside `factcheck/imported/` (the copies of
    imported results files, M8-07), or a path the output ledger records as another schema's
    output (a fetch output, a match record), is refused (RefusedError, exit 4): a discovery
    record must not replace the board, an input or a record the board's rules read (a recorded
    fetch output must stay in the run, ADR-0023 section 3.1)."""
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    sha8 = sha256_bytes(canonical.encode("utf-8"))[:8]
    path = run.output_path(out or DEFAULT_OUT.format(sha8=sha8))
    rel = run.relative(path)
    folded = rel.casefold()
    if folded.startswith(RESERVED_DIRS) or f"{folded}/" in RESERVED_DIRS:
        raise RefusedError(
            f"--out may not point into {', '.join(RESERVED_DIRS)}: {out}",
            hint="that folder holds the copies of imported results files; choose another "
            "--out path inside the run, e.g. under factcheck/",
        )
    if rel.casefold() == BOARD_FILE.casefold():
        raise RefusedError(
            "refusing to write the record over board.json",
            hint="choose another --out path inside the run, e.g. under factcheck/",
        )
    recorded = {key.casefold(): record for key, record in latest_records(run).items()}
    previous = recorded.get(rel.casefold())
    if previous is not None and previous.schema_ != SCHEMA:
        raise RefusedError(
            f"refusing to replace the recorded {previous.schema_} output {rel}",
            hint="choose another --out path inside the run, e.g. under factcheck/",
        )
    return path


def _write(
    run: RunDir,
    out: str | None,
    request: dict[str, Any],
    inputs: list[InputRef],
    params: dict[str, Any],
    warnings: list[str],
    result: FactcheckResult,
    network: NetworkLog,
    *,
    out_path: Path | None = None,
) -> tuple[Envelope[FactcheckResult], Path]:
    path = out_path or _out_path(run, out, request)
    doc = Envelope[FactcheckResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=inputs,
        params=params,
        warnings=warnings,
        result=result,
        network=network,
    )
    run.write_output(path, doc)
    return doc, path


# --- CLI -------------------------------------------------------------------------------------


def is_claims_run(run: RunDir) -> bool:
    """Whether the run checks a text. False also when the board cannot be read: the record is
    written by then, and its next step is printed as in a media run."""
    try:
        return load_board(run).mode == "claims"
    except IrrError:
        return False


def claims_next_step(count: int, record: str | None) -> list[str]:
    """What to do with `count` reviews in a claims run: fetch them all without pictures, quote,
    compare the texts (`references/claims-method.md`, steps 3 to 6). Nothing without a review."""
    if not count:
        return []
    return [
        f"next: fetch.py --run <run> --candidates {record or '<this file>'} --top {count} "
        "--page-pictures 0, then quote the review (board.py evidence add --kind read --quote) and "
        "run textmatch.py with every fetch output: a review counts by its rating"
    ]


def import_summary(
    doc: Envelope[FactcheckResult], record: str | None, *, claims: bool = False
) -> list[str]:
    """The reviews of an import record, and the commands that fetch and compare their pages
    (`--top` the number kept, so `fetch.py`'s default of 20 leaves none out)."""
    reviews = doc.result.reviews
    listed = sum(1 for review in reviews if review.listed_publisher is not None)
    lines = [f"reviews imported: {len(reviews)} ({listed} listed) (review pages to fetch)"]
    for review in reviews[:SUMMARY_REVIEWS]:
        lines.append(f"{review.id} {review.listed_publisher or 'not listed'} | {review.url}")
    if len(reviews) > SUMMARY_REVIEWS:
        lines.append(f"... {len(reviews) - SUMMARY_REVIEWS} more reviews in the record")
    lines += doc.warnings[:3]
    if claims:
        lines += claims_next_step(len(reviews), record)
    elif reviews:
        lines.append(
            f"next: fetch.py --run <run> --candidates {record or '<this file>'} "
            f"--top {len(reviews)} --page-pictures {IMPORT_PAGE_PICTURES}, then match.py: "
            "a review counts only when its page shows the picture (ADR-0026)"
        )
    return lines


def summary_lines(
    doc: Envelope[FactcheckResult], record: str | None = None, *, claims: bool = False
) -> list[str]:
    """The summary of a record at run-relative `record`; `claims`: the next step of a claims run
    instead of a media run's."""
    result = doc.result
    lines: list[str] = []
    if result.query is not None:
        lines.append(f"query (untrusted text): {result.query.text}")
    if result.image_url is not None:
        lines.append(f"picture URL sent: {result.image_url}")
    if result.mode == "links":
        sites = [link for link in result.links if link.kind == "site"]
        lines += [
            f"Fact Check Explorer: {link.url}" for link in result.links if link.kind != "site"
        ]
        lines += [f"{link.publisher}: {link.url}" for link in sites[:SUMMARY_SITE_LINKS]]
        if len(sites) > SUMMARY_SITE_LINKS:
            more = len(sites) - SUMMARY_SITE_LINKS
            lines.append(f"... {more} more site links in the record (narrow with --language)")
        lines.append("note: links are places to look, not findings; nothing was sent or fetched")
        return lines
    if result.mode == "import":
        return lines + import_summary(doc, record, claims=claims)
    lines.append(f"reviews reported: {len(result.reviews)} (leads from the index, untrusted)")
    for review in result.reviews[:SUMMARY_REVIEWS]:
        publisher = review.listed_publisher or (
            f"{review.publisher_name.text} (not listed)" if review.publisher_name else "unknown"
        )
        rating = review.textual_rating.text if review.textual_rating else "-"
        date = (review.review_date or "-")[:10]
        lines.append(f"{review.id} {publisher} | {rating[:60]} | {date} | {review.url}")
    if len(result.reviews) > SUMMARY_REVIEWS:
        lines.append(f"... {len(result.reviews) - SUMMARY_REVIEWS} more reviews in the record")
    lines += doc.warnings[:2]
    lines += claims_next_step(len(result.reviews), record) if claims else [NEXT_STEP]
    return lines


def build_parser() -> argparse.ArgumentParser:
    meaning = (
        "A record is discovery only: a link is a place to look, and a review row is what "
        "Google's ClaimReview index holds (any site owner can publish such markup). Neither is "
        "evidence that a fact-check exists, that it is about this picture, or that its rating is "
        "right, and no result does not mean no fact-check exists. A record gives no gate tag and "
        "cannot be quoted: fetch the review pages. " + NEXT_STEP_BY_MODE
    )
    parser = argparse.ArgumentParser(
        prog="factcheck.py",
        description=(
            "Find existing fact-checks. `links` prints search links (the Fact Check Explorer "
            "and site: searches of listed fact-checkers) without any key or network; `api` asks "
            "Google's Fact Check Tools API with a key from the environment (see `factcheck.py "
            "api --help`); `import` records review page URLs found by text, without any network."
        ),
        epilog=meaning,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    links = commands.add_parser(
        "links",
        help="print and record search links (no key, no network)",
        description=(
            "Print and record the Google Fact Check Explorer link for the query and one site: "
            "web search link per listed fact-checker of data/factcheck-sites.json. The query "
            "defaults to the first 12 words of the subject's claimed context. Sends nothing "
            "and opens no network connection."
        ),
        epilog=meaning + " Exit codes: 2 bad arguments or an empty query; 4 an --out path "
        "outside the rules, over board.json or over another script's recorded output.",
    )
    api = commands.add_parser(
        "api",
        help="ask the Fact Check Tools API (key in IRR_FACTCHECK_API_KEY)",
        description=(
            "Ask Google's Fact Check Tools API (claims:search by --query, claims:imageSearch "
            "by --image-url). The key is read from IRR_FACTCHECK_API_KEY only, sent in a "
            "request header and never stored; the value `proxy` sends no key header (a cloud "
            "environment's network secret adds it). What is sent: the query text or the "
            "picture URL, the language, the age limit and paging; never the subject file. "
            "--image-url must be the image URL of a near-duplicate row of a recorded match "
            "output of this run that a search engine found, or that the fetched page of an "
            "engine's or an index's result lists; any other URL (typed, imported, a fetch.py "
            "--url item) could be a private link to the subject and is refused (exit 4)."
        ),
        epilog=meaning + " Exit codes: 2 bad arguments; 3 no key, a refused key (HTTP 403, or "
        "400 API_KEY_INVALID), a service that cannot be reached (also after retries on 429), an "
        "offline miss; 4 an --image-url the policy refuses (nothing is sent), an --out path "
        "outside the rules, over board.json or over another script's recorded output.",
    )
    imported = commands.add_parser(
        "import",
        help="record review page URLs found by text (no key, no network)",
        description=(
            "Record the review page URLs of a results file (one http(s) URL per line; blank "
            "lines and lines starting with # are ignored) as reviews to fetch, in the file's "
            f"order, at most {MAX_REVIEWS}. For review pages found by text: an agent's own web "
            "search or a person's link. The file is copied into the run (factcheck/imported/). "
            "Sends nothing. The record is neither an index's answer nor a reverse search."
        ),
        epilog=meaning + " Exit codes: 2 a missing, unreadable, oversized or non-UTF-8 results "
        "file, a bad --language or an empty --query; 4 an --out path outside the rules, inside "
        "factcheck/imported/, over board.json or over another script's recorded output.",
    )
    for sub in (links, api, imported):
        add_run_arguments(sub, out_default=None)
        sub.add_argument("--language", metavar="CODE", help="language code, e.g. en, es, pt-BR")
    links.add_argument("--query", metavar="TEXT", help="search text (default: claimed context)")
    imported.add_argument(
        "--results", type=Path, required=True, metavar="PATH", help="file of review page URLs"
    )
    imported.add_argument("--query", metavar="TEXT", help="the text the reviews were found with")
    source = api.add_mutually_exclusive_group(required=True)
    source.add_argument("--query", metavar="TEXT", help="search the index by text")
    source.add_argument(
        "--image-url", metavar="URL", help="search by a matched copy's public image URL"
    )
    api.add_argument(
        "--max-age-days", type=int, metavar="N", help="--query: reviews of the last N days only"
    )
    api.add_argument(
        "--limit", type=int, default=DEFAULT_LIMIT, help=f"reviews kept (1-{MAX_LIMIT})"
    )
    api.add_argument("--offline", action="store_true", help="recorded or cached answers only")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    if args.command == "links":
        doc, path = write_links(run, query=args.query, language=args.language, out=args.out)
    elif args.command == "import":
        doc, path = import_reviews(
            run, results=args.results, query=args.query, language=args.language, out=args.out
        )
    else:
        doc, path = api_search(
            run,
            query=args.query,
            image_url=args.image_url,
            language=args.language,
            max_age_days=args.max_age_days,
            limit=args.limit,
            out=args.out,
            offline=args.offline,
        )
    print_summary(summary_lines(doc, run.relative(path), claims=is_claims_run(run)), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
