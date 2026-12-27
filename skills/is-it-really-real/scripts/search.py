# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "numpy>=2.3.2",
#     "pillow>=12.0",
#     "pydantic>=2.12.2",
#     "tldextract==5.4.0",
# ]
# ///
"""Record where a claim's text was searched for and which pages were found (M9-07; ADR-0036
section 6). Claims runs only; no key, and no network connection is ever opened.

`links` records one web search link per text engine of `data/search-engines.json` for a query, the
EUvsDisinfo database search, and one `site:` search link per listed fact-checker of
`data/factcheck-sites.json` (those publishing in `--language`, when given), for a person or an
agent with its own browser to open.

`import` records the result addresses of the agent's own web search, one per line of a results
file (blank lines and `#` lines skipped, repeated addresses once, order kept), as candidates
`S1`, `S2`, ... for `fetch.py --candidates`. A file with a line that is not one http(s) address of
at most 2,048 characters, with more than 50 addresses, or with none is refused as a whole.

The query is the agent's neutral wording of the claim, not the input's words.

Meaning: a record is discovery only. A link is a place to look; a candidate is an address the
agent typed. Neither says that a page exists, is about the claim, or is right, and a short list
does not mean nothing else exists. A record gives no gate tag and cannot be quoted: fetch the
pages and quote what they state.

Example:
    uv run scripts/search.py links --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --query "Riverton flood number of people evacuated" --language en
    uv run scripts/search.py import --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --results results.txt --query "Riverton flood number of people evacuated"
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import quote

import irr_common
from irr_common import envelope
from irr_common.board_store import load_board
from irr_common.cli import (
    BadInputError,
    ExitCode,
    RefusedError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.envelope import Envelope, InputRef, UntrustedText
from irr_common.factcheck_model import QUERY_CHARS
from irr_common.factcheck_rules import load_sites
from irr_common.hashing import sha256_bytes
from irr_common.jsonio import atomic_write_bytes
from irr_common.revsearch_common import normalise_url
from irr_common.revsearch_model import MAX_URL_CHARS
from irr_common.rundir import RunDir
from irr_common.search_inputs import check_language, clean_query, read_text_file
from irr_common.search_model import (
    ENGINE_RE,
    MAX_CANDIDATES,
    SearchCandidate,
    SearchLink,
    SearchResult,
)
from irr_common.untrusted import strip_invisible

SCHEMA = "irr.search/1"
TOOL = "search"
ENGINES_PATH = Path(__file__).resolve().parent.parent / "data" / "search-engines.json"
TEXT_ENGINES = ("google", "bing", "duckduckgo")
DATABASES = ("euvsdisinfo",)
SITE_ENGINE = "bing"  # the engine of the `site:` searches, as in `factcheck.py links`
DEFAULT_OUT = "search/search-{sha8}.json"
IMPORTED_PATH = "search/imported/{sha256}.txt"
RESERVED_DIRS = ("search/upload/", "search/imported/", "search/browser/")  # side files: not --out
MAX_RESULTS_BYTES = 1024 * 1024
SUMMARY_SITE_LINKS = 15
SUMMARY_CANDIDATES = 12


# --- Inputs ----------------------------------------------------------------------------------


def check_claims_run(run: RunDir) -> None:
    """Raise BadInputError (exit 2) unless the run's board checks a text."""
    if load_board(run).mode != "claims":
        raise BadInputError(
            "search.py records text searches of a claims run; this run checks a picture",
            hint="use factcheck.py links or import for a picture's fact-checks",
        )


def check_query(value: str) -> str:
    """The query as recorded: one line, invisible characters removed. Refused (exit 2) when
    empty or over QUERY_CHARS characters: it is never cut, so the record holds what was
    searched."""
    text = clean_query(value)
    if len(" ".join(strip_invisible(value, multiline=True).split())) > QUERY_CHARS:
        raise BadInputError(f"the query is over {QUERY_CHARS} characters: search a shorter one")
    return text


def candidates_from_text(text: str) -> list[SearchCandidate]:
    """The result addresses of a results file as candidates `S<n>`, in order, each once (after
    `normalise_url`: scheme and host lowercased, fragment dropped). Raises BadInputError (exit 2)
    for a line that is not one http(s) address of at most MAX_URL_CHARS characters, for more than
    MAX_CANDIDATES addresses, and for none."""
    urls: dict[str, None] = {}
    for number, raw in enumerate(text.removeprefix("\ufeff").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        url = normalise_url(line) if len(line.split()) == 1 else None
        if url is None or len(url) > MAX_URL_CHARS:
            raise BadInputError(
                f"line {number} of the results file is not one http(s) address of at most "
                f"{MAX_URL_CHARS} characters",
                hint="one address per line; start a comment line with #",
            )
        urls.setdefault(url)
    if not urls:
        raise BadInputError("the results file holds no address")
    if len(urls) > MAX_CANDIDATES:
        raise BadInputError(
            f"the results file holds {len(urls)} addresses; at most {MAX_CANDIDATES} are recorded",
            hint="keep the results that look most relevant to the claim",
        )
    return [SearchCandidate(id=f"S{n}", url=url) for n, url in enumerate(urls, start=1)]


# --- links -----------------------------------------------------------------------------------


def load_text_engines() -> dict[str, str]:
    """The search-by-text templates of `data/search-engines.json` (engines, then databases), by
    name; each holds `{query}`."""
    data: Any = json.loads(ENGINES_PATH.read_text(encoding="utf-8"))
    engines, databases = data["text_engines"], data["text_databases"]
    if sorted(engines) != sorted(TEXT_ENGINES) or sorted(databases) != sorted(DATABASES):
        raise RuntimeError(f"broken skill install: {ENGINES_PATH} lists other text engines")
    found = {name: engines[name] for name in TEXT_ENGINES}
    return found | {name: databases[name] for name in DATABASES}


def search_links(query: str, language: str | None) -> list[SearchLink]:
    """The text engines' links for `query`, the database searches, then one `site:` search per
    entry of `data/factcheck-sites.json` whose languages include `language`'s primary subtag
    (every entry without a language), in file order."""
    templates = load_text_engines()

    def url(name: str, text: str) -> str:
        return templates[name].replace("{query}", quote(text, safe=""))

    links = [SearchLink(engine=name, url=url(name, query)) for name in templates]
    primary = language.split("-", 1)[0].lower() if language else None
    links += [
        SearchLink(engine=f"site:{domain}", url=url(SITE_ENGINE, f"site:{domain} {query}"))
        for _, domain, languages in load_sites()
        if primary is None or primary in languages
    ]
    return links


def write_links(
    run: RunDir, *, query: str, language: str | None, out: str | None
) -> tuple[Envelope[SearchResult], Path]:
    """Build the search links and write the record. Nothing is sent or fetched."""
    check_claims_run(run)
    text, language = check_query(query), check_language(language)
    params = {"command": "links", "query": text, "language": language}
    result = SearchResult(
        query=UntrustedText(text=text),
        language=language,
        engine=None,
        links=search_links(text, language),
        candidates=[],
    )
    return _write(run, _out_path(run, out, params), [], params, result)


# --- import ----------------------------------------------------------------------------------


def import_results(
    run: RunDir, *, results: Path, query: str, engine: str | None, out: str | None
) -> tuple[Envelope[SearchResult], Path]:
    """Record the result addresses of a results file (see the module docstring). Exit 2 for a
    refused file or argument, 4 for a refused `--out`; the file's copy under `search/imported/`
    is written only after both checks."""
    check_claims_run(run)
    text = check_query(query)
    if engine is not None and not re.fullmatch(ENGINE_RE, engine):
        raise BadInputError(
            "--engine is a short name: at most 40 letters, digits, spaces, dots, - or _"
        )
    data = read_text_file(results, MAX_RESULTS_BYTES)
    candidates = candidates_from_text(data.decode("utf-8"))
    sha = sha256_bytes(data)
    copy_path = run.output_path(IMPORTED_PATH.format(sha256=sha))
    params = {
        "command": "import",
        "results": run.relative(copy_path),
        "query": text,
        "engine": engine,
    }
    out_path = _out_path(run, out, params)
    copy_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(copy_path, data)
    result = SearchResult(
        query=UntrustedText(text=text),
        language=None,
        engine=engine,
        links=[],
        candidates=candidates,
    )
    copy = InputRef(path=run.relative(copy_path), sha256=sha)
    return _write(run, out_path, [copy], params, result)


# --- Output ----------------------------------------------------------------------------------


def _out_path(run: RunDir, out: str | None, request: dict[str, Any]) -> Path:
    """`--out`, else `search/search-<sha8>.json` by the request. A path inside a side-file folder
    of `search/` is refused (RefusedError, exit 4); `RunDir.write_output` refuses `board.json` and
    another schema's recorded output."""
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    sha8 = sha256_bytes(canonical.encode("utf-8"))[:8]
    path = run.output_path(out or DEFAULT_OUT.format(sha8=sha8))
    folded = run.relative(path).casefold()
    if folded.startswith(RESERVED_DIRS) or f"{folded}/" in RESERVED_DIRS:
        raise RefusedError(
            f"--out may not point into {', '.join(RESERVED_DIRS)}: {out}",
            hint="choose another --out path inside the run, e.g. under search/",
        )
    return path


def _write(
    run: RunDir, path: Path, inputs: list[InputRef], params: dict[str, Any], result: SearchResult
) -> tuple[Envelope[SearchResult], Path]:
    doc = Envelope[SearchResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=inputs,
        params=params,
        result=result,
    )
    run.write_output(path, doc)
    return doc, path


# --- CLI -------------------------------------------------------------------------------------


def summary_lines(doc: Envelope[SearchResult], record: str) -> list[str]:
    result = doc.result
    lines = [f"query (untrusted text): {result.query.text}"]
    if result.candidates:
        lines.append(f"result pages recorded: {len(result.candidates)}")
        lines += [f"{c.id} {c.url}" for c in result.candidates[:SUMMARY_CANDIDATES]]
        if len(result.candidates) > SUMMARY_CANDIDATES:
            more = len(result.candidates) - SUMMARY_CANDIDATES
            lines.append(f"... {more} more in the record")
        lines.append(
            f"next: fetch.py --run <run> --candidates {record} --top {len(result.candidates)}; "
            "only a quote of a fetched page is evidence"
        )
        return lines
    sites = [link for link in result.links if link.engine.startswith("site:")]
    lines += [f"{link.engine}: {link.url}" for link in result.links if link not in sites]
    lines += [f"{link.engine} {link.url}" for link in sites[:SUMMARY_SITE_LINKS]]
    if len(sites) > SUMMARY_SITE_LINKS:
        more = len(sites) - SUMMARY_SITE_LINKS
        lines.append(f"... {more} more site links in the record (narrow with --language)")
    lines.append("note: links are places to look, not findings; nothing was sent or fetched")
    return lines


def build_parser() -> argparse.ArgumentParser:
    meaning = (
        "Meaning: a record is discovery only. A link is a place to look and a candidate an "
        "address the agent typed; neither says that a page exists, is about the claim or is "
        "right, and a short list does not mean nothing else exists. A record gives no gate tag "
        "and cannot be quoted: fetch the pages (fetch.py --candidates <record>) and quote what "
        "they state. Exit codes: 2 a media run, an empty or over-long query, a bad --language or "
        "--engine, or a results file that is missing, not UTF-8 text, empty, holds a line that "
        "is not one http(s) address, or more than 50 addresses; 4 an --out path outside the "
        "run, in a side-file folder of search/, on board.json or on another script's output."
    )
    parser = argparse.ArgumentParser(
        prog="search.py",
        description=(
            "Record the text searches of a claims run, without any key or network. `links` builds "
            "search links for a query (Google, Bing, DuckDuckGo, the EUvsDisinfo database and "
            "site: searches of listed fact-checkers); `import` records the result addresses of "
            "your own web search as candidates for fetch.py."
        ),
        epilog=meaning,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    links = commands.add_parser(
        "links",
        help="record search links for a query",
        description=(
            "Record one link per text engine, the EUvsDisinfo database search and one site: "
            "search per listed fact-checker. Example: search.py links --run irr-runs/<run> "
            '--query "Riverton flood number of people evacuated" --language en'
        ),
        epilog=meaning,
    )
    imported = commands.add_parser(
        "import",
        help="record the result addresses of your own web search",
        description=(
            "Record the addresses of a results file, one per line (# comments and blank lines "
            "skipped), as candidates S1, S2, ... Example: search.py import --run irr-runs/<run> "
            '--results results.txt --query "Riverton flood number of people evacuated"'
        ),
        epilog=meaning,
    )
    for command in (links, imported):
        add_run_arguments(command, out_default=None)
        command.add_argument(
            "--query",
            required=True,
            metavar="TEXT",
            help=f"the claim in neutral words, at most {QUERY_CHARS} characters",
        )
    links.add_argument(
        "--language", metavar="CODE", help="only fact-checkers publishing in it, e.g. uk"
    )
    imported.add_argument(
        "--results", type=Path, required=True, metavar="FILE", help="one address per line (UTF-8)"
    )
    imported.add_argument("--engine", metavar="NAME", help="the search engine used, for the record")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    if args.command == "links":
        doc, path = write_links(run, query=args.query, language=args.language, out=args.out)
    else:
        doc, path = import_results(
            run, results=args.results, query=args.query, engine=args.engine, out=args.out
        )
    print_summary(summary_lines(doc, run.relative(path)), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
