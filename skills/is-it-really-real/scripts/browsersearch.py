# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "numpy>=2.3.2",
#     "pillow>=12.0",
#     "playwright==1.64.0",
#     "pydantic>=2.12.2",
#     "tldextract==5.4.0",
# ]
# ///
"""Reverse image search in a local browser: Bing Visual Search or Google Lens (ADR-0019, M3-15).

Uploads the subject's metadata-free copy (`search/upload/<sha8>.jpg`, written anew; for a video
its first keyframe) on the engine's own upload page in a Chromium-based browser on this machine
(installed Chrome, else Edge, else Playwright's Chromium), only with `--allow-upload`. Reads the
results of the engine's default view (ADR-0019 as amended in M3-17: each result names the
picture's own address and its page; visually similar pictures are among them and `match.py`
decides which are copies), saves the page and a screenshot in `search/browser/`, and writes
the results as an `irr.revsearch/1` candidate list for `fetch.py --candidates`. Each search
runs in a new temporary browser profile, deleted when the browser closes, and asks the engine's
page for English. `--from-page` parses a saved result page instead, without a browser. A rendered
page whose cleaned copy (without footer and session tokens) gives fewer candidates is saved
with the warning `RESULT_PAGE_CLEAN_LOST` and the count (B-260).

When Bing answers an upload with images for a text query of its own label for the picture
instead of visual matches (`text_search`, M8-08), the call closes the browser and searches
again with the same upload copy in a new temporary profile, at most MAX_SEARCHES searches in
all, with a warning for each repeat; after any other outcome it never searches again. The page
and screenshot kept are the last search's.

Meaning: results are leads, not evidence: they record that the engine showed a similar
picture on a page, not that it is the same picture, that the page shows it, nor when.
`no_results` is not evidence that no copy exists; `blocked`, `consent`, `timeout`,
`parse_failed`, `unavailable` and `text_search` say nothing about the picture. Saved pages,
screenshots and titles are untrusted third-party content.

Example:
    uv run scripts/browsersearch.py --run irr-runs/20260101T000000Z-1a2b3c4d --engine bing \\
        --allow-upload
    uv run scripts/browsersearch.py --run irr-runs/20260101T000000Z-1a2b3c4d --engine bing \\
        --from-page search/browser/bing-1a2b3c4d.html
"""

import argparse
import json
import os
import sys
import time
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from types import ModuleType
from typing import Any, Literal

import irr_common
from irr_common import browser as browser_layer
from irr_common import envelope, result_page
from irr_common.browser_find import INSTALL_HINT, BrowserChoice, find_browsers
from irr_common.cli import (
    BadInputError,
    ExitCode,
    RefusedError,
    UnavailableError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.engines import bing_web, lens_web
from irr_common.envelope import Envelope, InputRef, NetworkLog, NetworkRequest
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.jsonio import atomic_write_bytes
from irr_common.revsearch_common import candidates_from_hits, choose_subject, write_upload
from irr_common.revsearch_model import (
    MAX_BROWSER_SEARCHES,
    MAX_URL_CHARS,
    BrowserOutcome,
    BrowserSearch,
    RevsearchResult,
)
from irr_common.rundir import RunDir
from irr_common.untrusted import strip_invisible

SCHEMA = "irr.revsearch/1"
TOOL = "browsersearch"
ADAPTERS: dict[str, ModuleType] = {"bing": bing_web, "google-lens": lens_web}
DEFAULT_OUT = "search/browsersearch-{engine}-{sha8}.json"
PAGE_PATH = "search/browser/{engine}-{sha8}.html"
SHOT_PATH = "search/browser/{engine}-{sha8}.png"
RESERVED_DIRS = ("search/browser/", "search/upload/", "search/imported/")
DEFAULT_LIMIT = 25
MAX_LIMIT = 25  # one fetch.py call takes 50 URLs; each result gives two
MAX_PAGE_BYTES = 10 * 1024 * 1024  # a Lens results page with inline thumbnails is about 4 MB
SCREENSHOT_MAX_HEIGHT = 20_000
WAIT_S = 45.0  # ADR-0019 section 4: each wait is at most 45 s
POLL_S = 0.5
SETTLE_S = 5.0  # pause after the upload page loaded, before the file is set (M3-17)
VERIFY_WAIT_S = 120.0  # with a window, time for a person to solve a verification page (M3-17)
STABLE_S = 3.0  # results count as complete once their number held this long (M3-17)
OK_OUTCOMES = ("ok", "no_results")
MAX_SEARCHES = MAX_BROWSER_SEARCHES  # searches one call makes at most, only after text_search
REPEAT_WARNING = (
    "search {n} of {m}: Bing answered with a text search for its label, not visual matches; "
    "searched again in a new profile"
)
CLEAN_LOST = "RESULT_PAGE_CLEAN_LOST"  # B-260
OFFLINE_HINT = (
    "browser mode needs the network; parse a saved result page with --from-page PATH instead"
)
MEANING = (
    "results are leads, not evidence, and may show a similar picture rather than a copy; "
    "`no_results` is not evidence that no copy exists; "
    "`blocked`, `consent`, `timeout`, `parse_failed` and `text_search` say nothing about the "
    "picture"
)

# Replaced in tests to shorten the waits.
clock: Callable[[], float] = time.monotonic
sleep: Callable[[float], None] = time.sleep

PageState = Literal["results", "no_results", "blocked", "consent", "text_search", "unknown"]
STATE_OUTCOME: dict[str, BrowserOutcome] = {
    "results": "ok",
    "no_results": "no_results",
    "blocked": "blocked",
    "consent": "consent",
    "text_search": "text_search",
    "unknown": "parse_failed",
}


# --- Choices ---------------------------------------------------------------------------------


def default_headless(platform: str | None = None, env: Mapping[str, str] | None = None) -> bool:
    """Headless only on Linux without a display (`DISPLAY`, `WAYLAND_DISPLAY`); a window
    elsewhere, so the person can watch what is uploaded and searched."""
    platform = platform or sys.platform
    env = os.environ if env is None else env
    return (
        platform.startswith("linux") and not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY")
    )


def choose_browser(found: list[BrowserChoice]) -> BrowserChoice:
    """The first of chrome, msedge, chromium among `found`; exit 3 with the hint when none."""
    for channel in ("chrome", "msedge", "chromium"):
        for choice in found:
            if choice.channel == channel:
                return choice
    raise UnavailableError("no Chromium-based browser found", hint=INSTALL_HINT)


def out_path(run: RunDir, out: str) -> Path:
    """`RunDir.output_path`, also refusing (exit 4) the side-file directories (saved pages,
    upload copies, imported lists)."""
    path = run.output_path(out)
    if run.relative(path).casefold().startswith(RESERVED_DIRS):
        raise RefusedError(f"--out may not point into {', '.join(RESERVED_DIRS)}: {out}")
    return path


# --- The search flow (ADR-0019 section 4) ----------------------------------------------------


def _state(adapter: ModuleType, session: browser_layer.BrowserSession) -> PageState:
    state: PageState = adapter.page_state(session.content())
    return state


def _settle_results(
    session: browser_layer.BrowserSession, adapter: ModuleType, deadline: float
) -> None:
    """Wait until the number of results the parser reads has held for STABLE_S, or reaches
    MAX_LIMIT, or `deadline` passes (45 s, or the 120 s of a verification page): Lens draws its
    tiles in steps after the page loaded, and the first readable state held only some of them
    (M3-17)."""
    count = -1
    since = clock()
    while clock() < deadline:
        found = len(adapter.parse(session.content(), MAX_LIMIT))
        if found >= MAX_LIMIT:
            return
        if found != count:
            count, since = found, clock()
        elif clock() - since >= STABLE_S:
            return
        sleep(POLL_S)


def run_search(
    session: browser_layer.BrowserSession, adapter: ModuleType, upload: Path, *, headless: bool
) -> BrowserOutcome:
    """Upload on the engine's page and wait for a page whose state is known.

    The consent dialog is clicked at most once (the adapter's "Reject all" labels); the engine's
    default view is read, so nothing else is clicked (ADR-0019 as amended in M3-17). Once the
    page shows results, the flow waits for them to finish drawing (`_settle_results`). A
    verification page ends a headless search at once; with a window it is waited on for up to
    VERIFY_WAIT_S from when it first shows, so the person can solve it. A text-search answer
    (`text_search`, M8-08) ends the search at once.
    BrowserNetworkError propagates (outcome `unavailable`).
    """
    consent_clicked = False
    session.goto(adapter.UPLOAD_URL)
    # The upload page must have loaded and settled first: both engines' upload addresses
    # redirect, and Bing's page wires its file input up only after `load`; a file set earlier
    # is lost without an error (M3-17).
    if not session.wait_loaded(WAIT_S):
        return "timeout"
    sleep(SETTLE_S)
    session.set_file(upload, adapter.FILE_INPUT)
    if not session.wait_loaded(WAIT_S):
        return "timeout"
    deadline = clock() + WAIT_S
    verify_extended = False
    while True:
        state = _state(adapter, session)
        if state == "consent" and not consent_clicked:
            consent_clicked = True
            if session.click_label(adapter.CONSENT_LABELS):
                session.wait_loaded(max(0.0, deadline - clock()))
                continue
        elif state == "results":
            _settle_results(session, adapter, deadline)
            return "ok"
        elif state == "no_results":
            return "no_results"
        elif state == "text_search":
            # Ends on the first poll that reads it, with no extra poll to wait for a late visual
            # answer: the M8-06 re-check saw no `text_search` read early (24 saved `ok` pages, 6
            # first-search `ok` calls), so the maintainer kept it so on 2026-12-17.
            return "text_search"
        elif state == "blocked" and headless:
            return "blocked"
        elif state == "blocked" and not verify_extended:
            # A picture puzzle takes a person longer than the 45 s a page gets (M3-17).
            verify_extended = True
            deadline = max(deadline, clock() + VERIFY_WAIT_S)
        if clock() >= deadline:
            return STATE_OUTCOME[state]
        sleep(POLL_S)


# --- Outputs ---------------------------------------------------------------------------------


def _bounded_url(url: str) -> str:
    return strip_invisible(url)[:MAX_URL_CHARS]


def network_log(
    navigations: list[browser_layer.Navigation], page_bytes: int, upload_bytes: int
) -> NetworkLog:
    """One entry per top-level page of one search: GETs with 0 bytes except the last (the saved
    HTML's size; 0 for a search whose page was replaced by a later search's, M8-08), the first
    POST (the upload) with the upload copy's size, later POSTs (a verification page the person
    solved, M3-17) with 0 (ADR-0019 section 6)."""
    last_get = max((i for i, n in enumerate(navigations) if n.method == "GET"), default=-1)
    upload = next((i for i, n in enumerate(navigations) if n.method == "POST"), -1)
    requests = [
        NetworkRequest(
            method=n.method,
            url=_bounded_url(n.url),
            status=n.status,
            from_cache=False,
            bytes=upload_bytes if i == upload else (page_bytes if i == last_get else 0),
            sha256=None,
        )
        for i, n in enumerate(navigations)
        if n.method in ("GET", "POST")
    ]
    return NetworkLog(used=True, requests=requests)


def searches_log(
    logs: list[list[browser_layer.Navigation]], page_bytes: int, upload_bytes: int
) -> NetworkLog:
    """The navigations of every search of a call, in order (`network_log` for each): each
    search's upload POST with the upload copy's size, the saved page's size on the last GET of
    the last search only (M8-08)."""
    requests: list[NetworkRequest] = []
    for index, navigations in enumerate(logs):
        last = index == len(logs) - 1
        requests += network_log(navigations, page_bytes if last else 0, upload_bytes).requests
    return NetworkLog(used=True, requests=requests)


def save_page(
    run: RunDir, session: browser_layer.BrowserSession, engine: str, sha8: str
) -> tuple[InputRef | None, InputRef | None, int, str | None]:
    """Save the rendered HTML (not above MAX_PAGE_BYTES) and a screenshot, as far as the
    browser gives them; their references, the saved HTML's size (0 when not saved) and the
    rendered HTML as the browser gave it (None when it gave none). The HTML is saved without
    its footer containers and known session-token attributes (`result_page.clean`, B-115:
    Google's footer names the person's approximate location); the parsers are expected to read
    the same results from it, and `clean_lost` checks that they do (B-260). The screenshot is
    kept as the browser took it."""
    page = shot = None
    size = 0
    try:
        raw: str | None = session.content()
    except browser_layer.BrowserNetworkError:
        raw = None
    html = result_page.clean(raw).encode("utf-8", "replace") if raw is not None else None
    path = run.output_path(PAGE_PATH.format(engine=engine, sha8=sha8))
    if html is not None and len(html) <= MAX_PAGE_BYTES:
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(path, html)
        page = InputRef(path=run.relative(path), sha256=sha256_bytes(html))
        size = len(html)
    else:
        path.unlink(missing_ok=True)  # an earlier search's page of this call (M8-08)
    shot_path = run.output_path(SHOT_PATH.format(engine=engine, sha8=sha8))
    shot_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        session.screenshot(shot_path, SCREENSHOT_MAX_HEIGHT)
    except browser_layer.BrowserNetworkError:
        shot_path.unlink(missing_ok=True)
    if shot_path.is_file():
        shot = InputRef(path=run.relative(shot_path), sha256=sha256_bytes(shot_path.read_bytes()))
    return page, shot, size, raw


def clean_lost(adapter: ModuleType, engine: str, raw: str, limit: int) -> int:
    """How many candidates read from the rendered page `raw` are not read from its cleaned
    copy (B-260): results that sat inside a container `result_page.clean` removes. Candidates
    compare by everything but their ID and rank, among the first `limit` of each page (a result
    lost beyond the limit is not counted). 0 means cleaning lost no result the parser reads; it
    does not mean the parser read every result the engine showed."""

    def read(html: str) -> Counter[str]:
        candidates, _ = candidates_from_hits(adapter.parse(html, limit), engine, limit)
        return Counter(
            json.dumps(c.model_dump(mode="json", exclude={"id", "rank"}), sort_keys=True)
            for c in candidates
        )

    return sum((read(raw) - read(result_page.clean(raw))).values())


def clean_lost_warning(lost: int) -> str:
    return (
        f"{CLEAN_LOST}: {lost} candidate(s) of the rendered page are not on the saved page, "
        "whose footer and session tokens were removed; the candidates are those of the saved "
        "page"
    )


def results_of(
    adapter: ModuleType, engine: str, outcome: BrowserOutcome, html: str | None, limit: int
) -> tuple[BrowserOutcome, list[Any], list[str]]:
    """Candidates of an `ok` page; a results page the parser reads nothing from is
    `parse_failed` (never `ok` with no candidates)."""
    if outcome != "ok" or html is None:
        return outcome, [], []
    candidates, warnings = candidates_from_hits(adapter.parse(html, limit), engine, limit)
    if not candidates:
        return "parse_failed", [], [*warnings, "the page shows results but the parser read none"]
    return outcome, candidates, warnings


def write_result(
    run: RunDir,
    path: Path,
    *,
    inputs: list[InputRef],
    params: dict[str, Any],
    warnings: list[str],
    result: RevsearchResult,
    network: NetworkLog,
) -> Envelope[RevsearchResult]:
    doc = Envelope[RevsearchResult](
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
    return doc


def browser_search(
    run: RunDir,
    ref: InputRef,
    *,
    engine: str,
    allow_upload: bool,
    limit: int,
    headless: bool | None,
    offline: bool,
    out: str | None,
) -> tuple[Envelope[RevsearchResult], Path]:
    """One browser search (ADR-0019 sections 3-7), repeated in a new profile after a
    `text_search` answer, at most MAX_SEARCHES in all (M8-08); the envelope is written for
    every outcome."""
    if not allow_upload:
        raise RefusedError(
            f"browsersearch.py uploads a copy of the picture to {engine}: pass --allow-upload "
            "to consent",
            hint="without it, search by hand: `revsearch.py links`, then `revsearch.py import`",
        )
    if offline or os.environ.get("IRR_OFFLINE") == "1":
        raise UnavailableError("browser mode does not run offline", hint=OFFLINE_HINT)
    adapter = ADAPTERS[engine]
    path = out_path(run, out or DEFAULT_OUT.format(engine=engine, sha8=ref.sha256[:8]))
    choice = choose_browser(find_browsers())
    upload, data, extra = write_upload(run, ref)
    windowless = default_headless() if headless is None else headless
    page = shot = None
    size = 0
    html: str | None = None
    raw: str | None = None
    outcome: BrowserOutcome = "unavailable"
    searches = 0
    logs: list[list[browser_layer.Navigation]] = []
    repeats: list[str] = []
    while True:
        try:
            # A new temporary profile for every search (M3-17): a profile reused after one Bing
            # upload sent the next upload to Bing's Images home page, and a fresh one lets no
            # engine link the person's searches to each other.
            session = browser_layer.launch(choice, headless=windowless, profile_dir=None)
        except browser_layer.BrowserStartError as err:
            if not searches:
                raise UnavailableError(
                    f"{choice.channel} did not start: {err}", hint=INSTALL_HINT
                ) from err
            repeats.append(
                f"search {searches + 1}: {choice.channel} did not start again ({err}); the "
                f"record is search {searches}'s"
            )
            break
        if searches:
            repeats.append(REPEAT_WARNING.format(n=searches, m=MAX_SEARCHES))
        searches += 1
        try:
            try:
                outcome = run_search(
                    session, adapter, run.resolve_inside(upload.path), headless=windowless
                )
            except browser_layer.BrowserNetworkError:
                outcome = "unavailable"
            # Each search's page replaces the one before: the page kept is the last search's.
            page, shot, size, raw = save_page(run, session, engine, ref.sha256[:8])
            logs.append(session.navigations())
        finally:
            session.close()
        if outcome != "text_search" or searches >= MAX_SEARCHES:
            break
    if page is None and outcome in OK_OUTCOMES:
        outcome = "parse_failed"  # the page was not saved (over MAX_PAGE_BYTES)
    if page is not None:
        html = run.resolve_inside(page.path).read_text(encoding="utf-8")
    # The browser's own outcome: a cleaned page that lost every result is `parse_failed` below,
    # and the loss is still reported.
    lost = clean_lost(adapter, engine, raw, limit) if outcome == "ok" and raw is not None else 0
    outcome, candidates, warnings = results_of(adapter, engine, outcome, html, limit)
    if lost:
        warnings = [clean_lost_warning(lost), *warnings]
    warnings = [*repeats, *warnings]
    result = RevsearchResult(
        subject=ref,
        upload=upload,
        links=[],
        candidates=candidates,
        engine=engine,
        mode="browser",
        browser=BrowserSearch(
            parser=adapter.PARSER,
            browser=choice.channel,
            browser_version=choice.version,
            headless=windowless,
            outcome=outcome,
            page=page,
            screenshot=shot,
            searches=searches,
        ),
    )
    params = {
        "engine": engine,
        "limit": limit,
        "headless": windowless,
        "from_page": None,
    }
    doc = write_result(
        run,
        path,
        inputs=[ref, upload, *extra],
        params=params,
        warnings=warnings,
        result=result,
        network=searches_log(logs, size, len(data)),
    )
    return doc, path


def from_page(
    run: RunDir, ref: InputRef, *, engine: str, page_file: str, limit: int, out: str | None
) -> tuple[Envelope[RevsearchResult], Path]:
    """Parse a saved result page inside the run with the engine's parser (no browser)."""
    adapter = ADAPTERS[engine]
    path = out_path(run, out or DEFAULT_OUT.format(engine=engine, sha8=ref.sha256[:8]))
    source = run.resolve_inside(page_file)  # outside the run: exit 4
    if not source.is_file():
        raise BadInputError(f"--from-page file not found: {page_file}")
    try:
        size = source.stat().st_size
        page = InputRef(path=run.relative(source), sha256=sha256_file(source))
        data = source.read_bytes() if size <= MAX_PAGE_BYTES else None
    except OSError as err:
        raise BadInputError(f"cannot read --from-page file {page_file}: {err}") from err
    if data is None or len(data) > MAX_PAGE_BYTES:
        outcome: BrowserOutcome = "parse_failed"
        html = None
    else:
        html = data.decode("utf-8", "replace")
        outcome = STATE_OUTCOME[adapter.page_state(html)]
    outcome, candidates, warnings = results_of(adapter, engine, outcome, html, limit)
    result = RevsearchResult(
        subject=ref,
        upload=None,
        links=[],
        candidates=candidates,
        engine=engine,
        mode="browser",
        browser=BrowserSearch(
            parser=adapter.PARSER,
            browser=None,
            browser_version=None,
            headless=None,
            outcome=outcome,
            page=page,
            screenshot=None,
        ),
    )
    params = {
        "engine": engine,
        "limit": limit,
        "headless": None,
        "from_page": page.path,
    }
    doc = write_result(
        run,
        path,
        inputs=[ref, page],
        params=params,
        warnings=warnings,
        result=result,
        network=NetworkLog(),
    )
    return doc, path


# --- CLI -------------------------------------------------------------------------------------


def summary_lines(doc: Envelope[RevsearchResult]) -> list[str]:
    result = doc.result
    search = result.browser
    lines = [f"engine: {result.engine}"]
    if search is not None:
        lines.append(f"outcome: {search.outcome}")
        if search.searches is not None and search.searches > 1:
            lines.append(f"searches: {search.searches} (each in a new profile)")
    lines.append(f"candidates: {len(result.candidates)}")
    if search is not None and search.page is not None:
        lines.append(f"saved page: {search.page.path}")
    if search is not None and search.screenshot is not None:
        lines.append(f"screenshot: {search.screenshot.path}")
    lines += doc.warnings[:5]
    lines.append("note: results are leads; fetch.py, match.py and firstseen.py check them")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="browsersearch.py",
        description=(
            "Reverse image search in a local Chromium-based browser (installed Chrome, else "
            "Edge, else Playwright's Chromium): uploads the subject's metadata-free copy "
            "(search/upload/<sha8>.jpg; for a video its first keyframe) on Bing Visual Search "
            "or Google Lens, only with --allow-upload, reads the results of the engine's "
            "default view (each with the picture's own address and its page; match.py decides "
            "which are copies), saves the page and a screenshot in search/browser/ and writes "
            "an irr.revsearch/1 candidate list for fetch.py --candidates. --from-page parses a "
            "saved result page inside the run instead (no browser, no upload). A window opens "
            "where a display exists; the browser keeps its own identity and runs each search "
            "in a new temporary profile; the engine's page is asked for English."
        ),
        epilog=(
            f"Meaning: {MEANING}. Saved pages, screenshots and titles are untrusted. Exit codes: "
            "0 ok or no_results; 2 bad arguments, --from-page with --allow-upload or "
            "--headless, a video without keyframes, an unreadable --from-page file; 3 "
            "no browser, browser mode offline, or the outcome blocked, consent, timeout, "
            "parse_failed, unavailable or text_search (the envelope is still written; after "
            f"text_search the call has searched up to {MAX_SEARCHES} times: do not call it "
            "again for the same picture and engine); 4 no --allow-upload in browser mode, a "
            "--from-page or --out path outside the rules. After a text_search answer (Bing's "
            "images for a text query of its own label, not visual matches) the call searches "
            "again with the same upload copy in a new temporary profile, at most "
            f"{MAX_SEARCHES} searches."
        ),
    )
    add_run_arguments(parser, out_default=None)
    parser.add_argument("--engine", required=True, choices=sorted(ADAPTERS))
    parser.add_argument(
        "--allow-upload",
        action="store_true",
        help="consent to upload the metadata-free copy to the engine",
    )
    parser.add_argument(
        "--from-page", metavar="PATH", help="parse a saved result page inside the run (no browser)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"results kept by rank (1-{MAX_LIMIT}, default {DEFAULT_LIMIT})",
    )
    parser.add_argument("--headless", action="store_true", help="no browser window")
    parser.add_argument("--file", metavar="input/NAME", help="subject file (default: the only one)")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="refuse browser mode (exit 3); --from-page works offline",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not 1 <= args.limit <= MAX_LIMIT:
        raise BadInputError(f"--limit must be between 1 and {MAX_LIMIT}")
    if args.from_page is not None and (args.allow_upload or args.headless):
        raise BadInputError("--from-page cannot be combined with --allow-upload or --headless")
    run = RunDir.open(args.run)
    ref = choose_subject(run, args.file)
    if args.from_page is not None:
        doc, path = from_page(
            run, ref, engine=args.engine, page_file=args.from_page, limit=args.limit, out=args.out
        )
    else:
        doc, path = browser_search(
            run,
            ref,
            engine=args.engine,
            allow_upload=args.allow_upload,
            limit=args.limit,
            headless=True if args.headless else None,
            offline=args.offline,
            out=args.out,
        )
    print_summary(summary_lines(doc), path)
    search = doc.result.browser
    if search is not None and search.outcome not in OK_OUTCOMES:
        print(f"error: outcome {search.outcome}: {MEANING}", file=sys.stderr)
        return int(ExitCode.UNAVAILABLE)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
