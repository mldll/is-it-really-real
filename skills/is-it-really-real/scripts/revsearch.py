# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "httpcore>=1.0",
#     "httpx>=0.27",
#     "numpy>=1.26",
#     "pillow>=10.3",
#     "pydantic>=2.7",
#     "tldextract==5.4.0",
# ]
# ///
"""Reverse image search leads for a subject file, by hand or through an API (M3-01, M3-05;
ADR-0014).

`links` writes a copy of the subject re-encoded without any metadata (for a video, of its first
keyframe) and prints where to search with it: each engine's search-by-URL link when the subject
has a public URL (`--image-url`), else its upload page. `import` turns the result URLs that the
person, or an agent with its own browser tool, copied from an engine's page into an
`irr.revsearch/1` candidate list for `fetch.py --candidates`; `links` and `import` send nothing
and open no network connection. `api` searches TinEye or Google Cloud Vision through their
official APIs: only with `--allow-upload`, sending the metadata-free copy (or `--image-url`),
with the key from `IRR_TINEYE_API_KEY` or `IRR_GOOGLE_VISION_API_KEY`; its results are the
same candidate list, with TinEye's crawl dates.

Meaning: a candidate is a lead. It records that an engine (or a person) reported a similar
picture on a page; it is not evidence that the page shows the picture, nor of when it appeared
there. Candidates carry no gate tags and cannot be cited as `computed` evidence.

Example:
    uv run scripts/revsearch.py links --run irr-runs/20260101T000000Z-1a2b3c4d
    uv run scripts/revsearch.py import --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --engine google-lens --results lens-results.txt
    uv run scripts/revsearch.py api --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --engine tineye --allow-upload        # key in IRR_TINEYE_API_KEY
"""

import argparse
import json
import os
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING, Any, get_args
from urllib.parse import quote, urlsplit, urlunsplit

import irr_common
from irr_common import envelope
from irr_common.board_store import load_board, subject_file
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
from irr_common.envelope import Envelope, InputRef, NetworkLog, read_envelope
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.intake_model import KeyframesResult
from irr_common.jsonio import atomic_write_bytes
from irr_common.media import open_image, reencode_without_metadata, sniff_media_type
from irr_common.origin import normalize_origin
from irr_common.outputs import recorded_output
from irr_common.revsearch_model import (
    MAX_CANDIDATES,
    MAX_URL_CHARS,
    Candidate,
    Engine,
    RevsearchResult,
    SearchLink,
)
from irr_common.rundir import RunDir
from irr_common.untrusted import bounded_text

if TYPE_CHECKING:  # links and import load no HTTP client (only `api` imports them)
    from types import ModuleType

    from irr_common.engines import Hit
    from irr_common.http import HttpClient

SCHEMA = "irr.revsearch/1"
TOOL = "revsearch"
ENGINES: tuple[Engine, ...] = get_args(Engine)
IMPORT_ENGINES = (*ENGINES, "manual")
ENGINES_PATH = Path(__file__).resolve().parent.parent / "data" / "search-engines.json"
DEFAULT_OUT = "search/revsearch-{engine}-{sha8}.json"
UPLOAD_PATH = "search/upload/{sha8}.jpg"
IMPORTED_PATH = "search/imported/{sha256}.txt"
KEYFRAMES_PATH = "intake/keyframes/{sha8}/keyframes.json"
MAX_RESULTS_BYTES = 4 * 1024 * 1024
KEYFRAMES_SCHEMA = "irr.keyframes/1"
RESERVED_DIRS = ("search/upload/", "search/imported/")  # side files; --out may not point there
TITLE_CHARS = 300  # characters kept of an engine-reported page title (untrusted)


# --- Subject ---------------------------------------------------------------------------------


def choose_subject(run: RunDir, file: str | None) -> InputRef:
    """The subject file named by `--file`, or the board's only subject file (exit 2 if several)."""
    if file is not None:
        return subject_file(run, file)
    files = load_board(run).subject.files
    if len(files) != 1:
        raise BadInputError(
            f"the board has {len(files)} subject files; name one with --file",
            hint="see `board.py show` for the subject files",
        )
    return subject_file(run, files[0].path)


def _media_type(run: RunDir, ref: InputRef) -> str | None:
    with run.resolve_inside(ref.path).open("rb") as handle:
        return sniff_media_type(handle.read(64))


def first_keyframe(run: RunDir, ref: InputRef) -> tuple[Path, InputRef]:
    """The first keyframe of a video subject and the recorded `keyframes.json` that lists it.

    Raises BadInputError (exit 2) when `intake.py` has not extracted keyframes for this file,
    the envelope is not a recorded output for it, or the frame file no longer matches.
    """
    rel = KEYFRAMES_PATH.format(sha8=ref.sha256[:8])
    path = run.resolve_inside(rel)
    hint = "run intake.py first: it extracts the keyframes of a video subject"
    if not path.is_file():
        raise BadInputError(f"no keyframes for the video {ref.path}: {rel} is missing", hint=hint)
    sha = sha256_file(path)
    if recorded_output(run, rel, sha, KEYFRAMES_SCHEMA) is None:
        raise BadInputError(f"{rel} is not a recorded keyframes output of this run", hint=hint)
    doc = read_envelope(path, KeyframesResult)
    if ref not in doc.inputs or not doc.result.frames:
        raise BadInputError(f"{rel} lists no keyframes of {ref.path}", hint=hint)
    frame = doc.result.frames[0]
    frame_path = run.resolve_inside(frame.path)
    if not frame_path.is_file() or sha256_file(frame_path) != frame.sha256:
        raise BadInputError(f"keyframe {frame.path} is missing or changed", hint=hint)
    return frame_path, InputRef(path=rel, sha256=sha)


# --- links ---------------------------------------------------------------------------------


def load_engines() -> dict[str, dict[str, str]]:
    """The search-by-URL templates and upload pages of `data/search-engines.json`."""
    data: Any = json.loads(ENGINES_PATH.read_text(encoding="utf-8"))
    engines: dict[str, dict[str, str]] = data["engines"]
    if sorted(engines) != sorted(ENGINES):
        raise RuntimeError(f"broken skill install: {ENGINES_PATH} lists other engines")
    return engines


def search_links(image_url: str | None) -> list[SearchLink]:
    """One link per engine: search by `image_url` (URL-encoded) when given, else the upload page."""
    engines = load_engines()
    links: list[SearchLink] = []
    for name in ENGINES:
        if image_url is None:
            links.append(
                SearchLink(engine=name, url=engines[name]["upload_page"], mode="upload_page")
            )
        else:
            url = engines[name]["by_url"].replace("{url}", quote(image_url, safe=""))
            links.append(SearchLink(engine=name, url=url, mode="by_url"))
    return links


def write_upload(run: RunDir, ref: InputRef) -> tuple[InputRef, bytes, list[InputRef]]:
    """Write the metadata-free copy of the subject (for a video, of its first keyframe) to
    `search/upload/<sha8>.jpg`: re-encoded without EXIF, XMP, IPTC or C2PA (ADR-0014 decision 4).
    Returns its reference, its bytes and the inputs it adds (the keyframes record)."""
    extra: list[InputRef] = []
    media_type = _media_type(run, ref)
    if media_type is not None and media_type.startswith("video/"):
        source, kf_ref = first_keyframe(run, ref)
        extra.append(kf_ref)
    else:
        source = run.resolve_inside(ref.path)
    data = reencode_without_metadata(open_image(source))
    upload_path = run.output_path(UPLOAD_PATH.format(sha8=ref.sha256[:8]))
    upload_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(upload_path, data)
    return InputRef(path=run.relative(upload_path), sha256=sha256_bytes(data)), data, extra


def write_links(
    run: RunDir, ref: InputRef, *, image_url: str | None, out: str | None
) -> tuple[Envelope[RevsearchResult], Path]:
    """Write the metadata-free upload copy and an envelope with the engines' links."""
    if image_url is not None:
        image_url = normalise_url(image_url)
        if image_url is None:
            raise BadInputError("--image-url must be an http or https URL")
    out_path = _out_path(run, out or DEFAULT_OUT.format(engine="links", sha8=ref.sha256[:8]))
    upload, _, extra = write_upload(run, ref)
    inputs = [ref, *extra]
    result = RevsearchResult(
        subject=ref, upload=upload, links=search_links(image_url), candidates=[], engine=None
    )
    params: dict[str, Any] = {"command": "links", "image_url": image_url}
    return _write(run, out_path, inputs, params, [], result), out_path


# --- import --------------------------------------------------------------------------------


# Characters a URL copied from a browser never holds: controls (DEL included), format characters
# (right-to-left overrides, zero-width spaces), separators, private-use and unassigned code points.
_HIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cn", "Zl", "Zp", "Zs"})


def normalise_url(raw: str) -> str | None:
    """`raw` with scheme and host lowercased and the fragment removed; None if it is not an
    absolute http or https URL with a host, is longer than MAX_URL_CHARS, has a user part, or
    holds a hidden or space character (`_HIDDEN_CATEGORIES`): such a URL could show one address
    to a reader and lead to another."""
    if len(raw) > MAX_URL_CHARS or any(
        unicodedata.category(ch) in _HIDDEN_CATEGORIES for ch in raw
    ):
        return None
    try:
        parts = urlsplit(raw)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not host:
        return None
    host = f"[{host.lower()}]" if ":" in host else host.lower()  # IPv6 literals keep brackets
    netloc = host if port is None else f"{host}:{port}"
    if "@" in parts.netloc:
        return None  # a user part is never part of a result URL
    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))


def display_domain(url: str) -> str:
    """The registrable domain of `url` for people to read, or its host when there is none."""
    try:
        return normalize_origin(f"domain:{url}").removeprefix("domain:")
    except IrrError:
        return urlsplit(url).hostname or ""


def parse_results(text: str, engine: str) -> tuple[list[Candidate], list[str]]:
    """Candidates from the lines of an imported results file, and warnings for skipped lines.

    One result per line, `PAGE_URL` or `PAGE_URL<TAB>IMAGE_URL`, in the engine's order; blank
    lines and lines starting with `#` are ignored. At most MAX_CANDIDATES results are kept.
    """
    candidates: list[Candidate] = []
    warnings: list[str] = []
    extra = 0
    # Split on "\n" only, so line numbers match what an editor shows (`splitlines` also breaks
    # at form feeds, U+2028 and other separators).
    for number, line in enumerate(text.split("\n"), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        fields = stripped.split("\t")
        urls = [url for field in fields if (url := normalise_url(field.strip())) is not None]
        if len(fields) > 2 or len(urls) != len(fields):
            warnings.append(f"line {number}: not a URL or a URL<TAB>URL pair; skipped")
            continue
        if len(candidates) == MAX_CANDIDATES:
            extra += 1
            continue
        page_url = urls[0]
        image_url = urls[1] if len(urls) == 2 else None
        rank = len(candidates) + 1
        candidates.append(
            Candidate(
                id=f"K{rank}",
                engine=engine,
                rank=rank,
                page_url=page_url,
                image_url=image_url,
                page_domain=display_domain(page_url),
                title=None,
                crawl_date=None,
                imported=True,
            )
        )
    if extra:
        warnings.append(f"only the first {MAX_CANDIDATES} results were kept; {extra} more skipped")
    return candidates, warnings


def import_results(
    run: RunDir, ref: InputRef, *, engine: str, results: Path, out: str | None
) -> tuple[Envelope[RevsearchResult], Path]:
    """Copy the results file into the run and write its candidates as an envelope."""
    out_path = _out_path(run, out or DEFAULT_OUT.format(engine=engine, sha8=ref.sha256[:8]))
    if not results.is_file():
        raise BadInputError(f"results file not found or not a regular file: {results}")
    try:
        with results.open("rb") as handle:
            data = handle.read(MAX_RESULTS_BYTES + 1)
    except OSError as err:
        raise BadInputError(f"cannot read results file {results}: {err.strerror or err}") from err
    if len(data) > MAX_RESULTS_BYTES:
        raise BadInputError(f"results file over {MAX_RESULTS_BYTES} bytes: {results}")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as err:
        raise BadInputError(f"results file is not UTF-8 text: {results}") from err
    candidates, warnings = parse_results(text, engine)
    copy_path = run.output_path(IMPORTED_PATH.format(sha256=sha256_bytes(data)))
    copy_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(copy_path, data)
    copy = InputRef(path=run.relative(copy_path), sha256=sha256_bytes(data))
    result = RevsearchResult(
        subject=ref, upload=None, links=[], candidates=candidates, engine=engine
    )
    params: dict[str, Any] = {"command": "import", "engine": engine}
    return _write(run, out_path, [ref, copy], params, warnings, result), out_path


# --- api ---------------------------------------------------------------------------------


API_ENGINES = ("tineye", "vision")
DEFAULT_LIMIT = 50
MAX_LIMIT = 100


def _adapter(engine: str) -> "ModuleType":
    """The engine's adapter module, imported only for `api`."""
    from irr_common.engines import tineye, vision

    return {"tineye": tineye, "vision": vision}[engine]


def candidates_from_hits(
    hits: "list[Hit]", engine: str, limit: int
) -> tuple[list[Candidate], list[str]]:
    """Candidates from an engine's hits, in order: URLs normalised as for an import, hits
    without a usable URL skipped with a warning, a page-less image already listed skipped, at
    most `limit` kept."""
    candidates: list[Candidate] = []
    warnings: list[str] = []
    images: set[str] = set()
    for number, hit in enumerate(hits, start=1):
        page_url = normalise_url(hit.page_url) if hit.page_url else None
        image_url = normalise_url(hit.image_url) if hit.image_url else None
        if page_url is None and image_url is None:
            warnings.append(f"result {number}: no usable page or image URL; skipped")
            continue
        if page_url is None and image_url in images:
            continue  # an image already listed with its page (URLs equal once normalised)
        if image_url is not None:
            images.add(image_url)
        if len(candidates) == limit:
            warnings.append(f"only the first {limit} results were kept")
            break
        rank = len(candidates) + 1
        title = bounded_text(hit.title, TITLE_CHARS).text if hit.title else None
        candidates.append(
            Candidate(
                id=f"K{rank}",
                engine=engine,
                rank=rank,
                page_url=page_url,
                image_url=image_url,
                page_domain=display_domain(page_url or image_url or ""),
                title=title,
                crawl_date=hit.crawl_date,
                imported=False,
            )
        )
    return candidates, warnings


def api_search(
    run: RunDir,
    ref: InputRef,
    *,
    engine: str,
    allow_upload: bool,
    image_url: str | None,
    limit: int,
    out: str | None,
    client: "HttpClient | None" = None,
    offline: bool = False,
) -> tuple[Envelope[RevsearchResult], Path]:
    """Search one engine's API (ADR-0014 decisions 3-5). Refused (exit 4) without
    `allow_upload` before anything is written or sent; exit 3 without the key in the
    environment, for a refused key and for an engine that cannot be reached."""
    if not allow_upload:
        raise RefusedError(
            f"revsearch.py api sends the picture (or its URL) to {engine}: pass --allow-upload "
            "to consent",
            hint="without it, use `revsearch.py links` and `revsearch.py import` (nothing leaves "
            "the machine)",
        )
    adapter = _adapter(engine)
    key = os.environ.get(adapter.KEY_ENV, "").strip()
    if not key:
        raise UnavailableError(
            f"no API key: set {adapter.KEY_ENV} in the environment",
            hint="keys are read from the environment only, never from an argument",
        )
    if not 1 <= limit <= MAX_LIMIT:
        raise BadInputError(f"--limit must be between 1 and {MAX_LIMIT}")
    if image_url is not None:
        image_url = normalise_url(image_url)
        if image_url is None:
            raise BadInputError("--image-url must be an http or https URL")
    out_path = _out_path(run, out or DEFAULT_OUT.format(engine=engine, sha8=ref.sha256[:8]))
    inputs = [ref]
    upload: InputRef | None = None
    image: bytes | None = None
    if image_url is None:
        upload, image, extra = write_upload(run, ref)
        inputs += extra
    own = client is None
    from irr_common import http

    client = client or http.HttpClient(run.path.parent / ".irr-cache", offline=offline or None)
    try:
        hits = adapter.search(client, key, image=image, image_url=image_url, limit=limit)
    finally:
        log = client.log
        if own:
            client.close()
    candidates, warnings = candidates_from_hits(hits, engine, limit)
    result = RevsearchResult(
        subject=ref, upload=upload, links=[], candidates=candidates, engine=engine
    )
    params: dict[str, Any] = {
        "command": "api",
        "engine": engine,
        "limit": limit,
        "image_url": image_url,
        "offline": client.offline,
    }
    doc = _write(run, out_path, [*inputs, *([upload] if upload else [])], params, warnings,
                 result, network=log)  # fmt: skip
    return doc, out_path


def _out_path(run: RunDir, out: str) -> Path:
    """`RunDir.output_path`, also refusing (exit 4) the directories of the side files, so an
    envelope cannot replace an upload copy or an imported list."""
    path = run.output_path(out)
    rel = run.relative(path).casefold()
    if rel.startswith(RESERVED_DIRS):
        raise RefusedError(f"--out may not point into {', '.join(RESERVED_DIRS)}: {out}")
    return path


def _write(
    run: RunDir,
    out_path: Path,
    inputs: list[InputRef],
    params: dict[str, Any],
    warnings: list[str],
    result: RevsearchResult,
    *,
    network: NetworkLog | None = None,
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
        network=network or NetworkLog(),
    )
    run.write_output(out_path, doc)
    return doc


# --- CLI -------------------------------------------------------------------------------------


def summary_lines(doc: Envelope[RevsearchResult]) -> list[str]:
    result = doc.result
    lines = [f"subject: {result.subject.path}"]
    if result.upload is not None:
        lines.append(f"file to upload (no metadata): {result.upload.path}")
    for link in result.links:
        lines.append(f"{link.engine}: {link.url}")
    if result.engine is not None:
        verb = "reported" if doc.params.get("command") == "api" else "imported"
        lines.append(f"{verb}: {len(result.candidates)} candidates from {result.engine}")
        lines += doc.warnings[:5]
        if len(doc.warnings) > 5:
            lines.append(f"... {len(doc.warnings) - 5} more warnings in the envelope")
    lines.append("note: candidates are leads; fetch.py, match.py and firstseen.py check them")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="revsearch.py",
        description=(
            "Reverse image search. `links` writes a copy of the subject without any "
            "metadata and prints where to search with it (search-by-URL links with "
            "--image-url, else the engines' upload pages); `import` turns result URLs copied "
            "from an engine's page into an irr.revsearch/1 candidate list for fetch.py. "
            "`links` and `import` send nothing and open no network connection. `api` sends "
            "the metadata-free copy (or --image-url) to TinEye or Google Cloud Vision, only "
            "with --allow-upload and a key in the environment (see `revsearch.py api --help`)."
        ),
        epilog=(
            "A candidate is a lead: an engine's (or a person's) report that a similar picture "
            "appears on a page, not that it does, nor when. Candidates carry no gate tags and "
            "cannot be cited as computed evidence. Results file: one result per line, PAGE_URL "
            "or PAGE_URL<TAB>IMAGE_URL, in the engine's order; # comments and blank lines are "
            "ignored; at most 200 results. Exit codes: 2 bad arguments, a missing or ambiguous "
            "subject, an unreadable results file, a video without keyframes (run intake.py "
            "first); 3 (api) no key, a refused key, an engine that cannot be reached, an offline "
            "miss; 4 an image over the pixel limit, an --out path outside the rules, (api) no "
            "--allow-upload."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    links = commands.add_parser("links", help="write the upload copy and print search links")
    imports = commands.add_parser("import", help="import result URLs copied from an engine")
    api = commands.add_parser(
        "api",
        help="search TinEye or Google Cloud Vision through their APIs (uploads; costs)",
        description=(
            "Search one engine's official API: TinEye (POST api.tineye.com/rest/search/, prepaid, "
            "about USD 200 per 5,000 searches; results sorted by crawl date) or Google Cloud "
            "Vision WEB_DETECTION (first 1,000 a month free, then about USD 3.50 per 1,000; no "
            "dates). Uploads a copy of the subject re-encoded without any metadata (no EXIF, GPS, "
            "XMP or C2PA; written to search/upload/), never the subject file, or sends "
            "--image-url instead; either needs --allow-upload. The key is read from "
            "IRR_TINEYE_API_KEY or IRR_GOOGLE_VISION_API_KEY, never from an argument, and is "
            "never stored."
        ),
        epilog=(
            "Candidates are an engine's leads, not evidence: they record that the engine "
            "reported a similar picture on a page, not that the page shows it, nor when "
            "(TinEye's crawl date is when TinEye saw it). fetch.py, match.py and firstseen.py "
            "check them. Exit codes: 2 bad arguments; 3 no key, a refused key (HTTP 401/403), "
            "an engine that cannot be reached (also after retries on 429), an offline miss; 4 "
            "no --allow-upload (nothing is written or sent), an --out path outside the rules."
        ),
    )
    for sub in (links, imports, api):
        add_run_arguments(sub, out_default=None)
        sub.add_argument(
            "--file", metavar="input/NAME", help="subject file (default: the only one)"
        )
        sub.add_argument(
            "--offline",
            action="store_true",
            help="api: recorded or cached responses only (links and import fetch nothing)",
        )
    links.add_argument("--image-url", metavar="URL", help="public URL of the subject, if any")
    imports.add_argument("--engine", required=True, choices=IMPORT_ENGINES)
    api.add_argument("--engine", required=True, choices=API_ENGINES)
    api.add_argument(
        "--allow-upload", action="store_true", help="consent to send the picture or its URL"
    )
    api.add_argument("--image-url", metavar="URL", help="send this public URL instead of bytes")
    api.add_argument(
        "--limit", type=int, default=DEFAULT_LIMIT, help=f"results kept (1-{MAX_LIMIT})"
    )
    imports.add_argument(
        "--results", required=True, type=Path, metavar="PATH", help="UTF-8 results file"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    ref = choose_subject(run, args.file)
    if args.command == "links":
        doc, path = write_links(run, ref, image_url=args.image_url, out=args.out)
    elif args.command == "api":
        doc, path = api_search(
            run,
            ref,
            engine=args.engine,
            allow_upload=args.allow_upload,
            image_url=args.image_url,
            limit=args.limit,
            out=args.out,
            offline=args.offline,
        )
    else:
        doc, path = import_results(run, ref, engine=args.engine, results=args.results, out=args.out)
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
