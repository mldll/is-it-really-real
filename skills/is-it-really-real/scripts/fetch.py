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
"""Fetch web pages and images into the run with what they state (M3-02; ADR-0014, ADR-0015).

For each URL (given with `--url`, or the page and image URLs of the top candidates of an
`irr.revsearch/1` output) the script asks `robots.txt`, fetches the URL through
`irr_common.http` (cache, offline replay, private addresses refused, size limits, one request per
second per host), and records the outcome in one `irr.fetch/1` envelope:

- a page: the raw HTML (`pages/<sha256>-<url8>.html`), its visible text (`.txt`, hidden
  elements and invisible characters removed: the file a `read` quote cites), the title, the
  dates the page and the server state, credits, AI statements found by the rules of
  `data/ai-statements.json` and `data/attribution-rules.json`, and the image URLs it shows;
- an image (`pages/images/<sha256>-<url8>.<ext>`): its SHA-1 in the Wayback CDX digest form,
  and the creator, credit and AI declarations of its own metadata.

Meaning: a fetched page states things; nothing here checks them. The final URL says where this
copy came from, not who made the picture; a date is what the page claims; a rule match is text
that is there, not its meaning. An item that was not fetched (robots, errors, limits) is not
evidence that the page does not exist.

Example:
    uv run scripts/fetch.py --run irr-runs/20260101T000000Z-1a2b3c4d \\
        --candidates search/revsearch-google-lens-1a2b3c4d.json --top 10
"""

import argparse
import base64
import codecs
import hashlib
import json
import re
import shutil
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urljoin, urlsplit

import irr_common
from irr_common import envelope, metadata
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
from irr_common.envelope import Envelope, InputRef, UntrustedText, read_envelope
from irr_common.fetch_model import (
    DATE_RAW_CHARS,
    EXCERPT_CHARS,
    MAX_DATES,
    MAX_IMAGE_URLS,
    MAX_STATEMENTS,
    MAX_TEXT_CHARS,
    TITLE_CHARS,
    CandidateRef,
    DateSource,
    FetchedFile,
    FetchItem,
    FetchNote,
    FetchResult,
    PageDate,
    Statement,
)
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.http import (
    HttpClient,
    HttpResponse,
    OfflineMissError,
    ResponseTooLargeError,
    redact_url,
)
from irr_common.jsonio import atomic_write_bytes, atomic_write_text
from irr_common.media import MAX_IMAGE_PIXELS, sniff_media_type
from irr_common.outputs import recorded_output
from irr_common.revsearch_model import MAX_URL_CHARS, RevsearchResult
from irr_common.robots import RobotsChecker
from irr_common.rundir import RunDir
from irr_common.untrusted import bounded_text, strip_invisible
from irr_common.visible_text import PageFacts, parse_page
from PIL import Image

SCHEMA = "irr.fetch/1"
TOOL = "fetch"
REVSEARCH_SCHEMA = "irr.revsearch/1"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RULE_FILES = ("ai-statements.json", "attribution-rules.json")
DEFAULT_OUT = "pages/fetch-{sha8}.json"
MAX_URLS = 50
DEFAULT_TOP = 20
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 25 * 1024 * 1024
HOST_INTERVAL_S = 1.0
NEGATION_WINDOW = 40
IMAGE_EXTENSIONS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/tiff": "tif",
    "image/avif": "avif",
    "image/heic": "heic",
}
HTML_TYPES = ("text/html", "application/xhtml+xml")
# Metadata fields read as credits of a fetched image (exiftool group names, Pillow alike).
CREDIT_FIELDS = (
    "XMP-dc:Creator",
    "XMP-photoshop:Credit",
    "XMP-dc:Rights",
    "IPTC:By-line",
    "IPTC:Credit",
    "IFD0:Artist",
    "IFD0:Copyright",
)
JSONLD_PEOPLE = ("author", "creator", "copyrightHolder")
_META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_.:-]+)""", re.I)


# --- Rules -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class TextRule:
    id: str
    pattern: re.Pattern[str]
    negations: tuple[re.Pattern[str], ...]


def load_rules() -> tuple[list[TextRule], list[TextRule], str]:
    """The AI-statement and credit rules, and the sha256 of both files (in RULE_FILES order)."""
    blobs = [(DATA_DIR / name).read_bytes() for name in RULE_FILES]
    parsed = []
    for blob in blobs:
        data: Any = json.loads(blob)
        parsed.append(
            [
                TextRule(
                    id=rule["id"],
                    # Whole words: a match may not start inside a word; patterns end their own.
                    pattern=re.compile(r"(?<!\w)(?:" + rule["pattern"] + ")", re.IGNORECASE),
                    negations=tuple(re.compile(n, re.IGNORECASE) for n in rule["negations"]),
                )
                for rule in data["rules"]
            ]
        )
    return parsed[0], parsed[1], sha256_bytes(b"".join(blobs))


def _excerpt(text: str, start: int, end: int) -> str:
    half = (EXCERPT_CHARS - (end - start)) // 2
    piece = text[max(0, start - max(half, 0)) : end + max(half, 0)]
    return " ".join(strip_invisible(piece).split())[:EXCERPT_CHARS]


def match_rules(text: str, rules: list[TextRule]) -> list[Statement]:
    """The first match of each rule in `text` that no negation precedes (within 40 characters)."""
    found: list[Statement] = []
    for rule in rules:
        for match in rule.pattern.finditer(text):
            before = text[max(0, match.start() - NEGATION_WINDOW) : match.start()]
            if any(neg.search(before) for neg in rule.negations):
                continue
            excerpt = _excerpt(text, match.start(), match.end())
            found.append(Statement(rule=rule.id, excerpt=bounded_text(excerpt, EXCERPT_CHARS).text))
            break
    return found


# --- Page facts ------------------------------------------------------------------------------


def parse_time(raw: str) -> str | None:
    """`raw` as RFC 3339 UTC (seconds) when it parses as ISO 8601 with a time zone, else None."""
    try:
        value = datetime.fromisoformat(raw.strip())
    except ValueError:
        return None
    if value.tzinfo is None:
        return None
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _http_date(raw: str) -> str | None:
    try:
        value = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return None
    if value.tzinfo is None:
        return None
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _walk_jsonld(blocks: list[str]) -> Iterator[dict[str, Any]]:
    """Every JSON object in the page's JSON-LD blocks (bounded depth and count)."""
    count = 0
    stack: list[tuple[Any, int]] = []
    for block in blocks:
        try:
            stack.append((json.loads(block), 0))
        except (ValueError, RecursionError):
            continue
    while stack and count < 1000:
        node, depth = stack.pop()
        if depth > 8:
            continue
        if isinstance(node, dict):
            count += 1
            yield node
            stack.extend((value, depth + 1) for value in node.values())
        elif isinstance(node, list):
            stack.extend((value, depth + 1) for value in node)


def _names(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict) and isinstance(value.get("name"), str):
        return [value["name"]]
    if isinstance(value, list):
        return [name for item in value[:10] for name in _names(item)]
    return []


def page_dates(facts: PageFacts, headers: dict[str, str]) -> list[PageDate]:
    """Every date the page states, and the server's Last-Modified, deduplicated and sorted."""
    found: list[tuple[DateSource, str]] = []
    for node in _walk_jsonld(facts.jsonld):
        for key, source in (
            ("datePublished", "jsonld_date_published"),
            ("dateModified", "jsonld_date_modified"),
        ):
            if isinstance(node.get(key), str):
                found.append((source, node[key]))  # type: ignore[arg-type]  # literal from the tuple
    for key, value in facts.metas:
        if key == "article:published_time":
            found.append(("og_published_time", value))
        elif key == "article:modified_time":
            found.append(("og_modified_time", value))
    found += [("time_element", value) for value in facts.times]
    dates: dict[tuple[str, str], PageDate] = {}
    for source, raw in found:
        clean = " ".join(strip_invisible(raw).split())[:DATE_RAW_CHARS]
        dates.setdefault(
            (source, clean),
            PageDate(source=source, value=parse_time(clean), raw=bounded_text(clean, 100).text),
        )
    if "last-modified" in headers:
        raw = headers["last-modified"][:DATE_RAW_CHARS]
        dates.setdefault(
            ("http_last_modified", raw),
            PageDate(
                source="http_last_modified",
                value=_http_date(raw),
                raw=bounded_text(raw, 100).text,
            ),
        )
    return [dates[key] for key in sorted(dates)][:MAX_DATES]


def page_attributions(facts: PageFacts, rules: list[TextRule]) -> list[Statement]:
    """Credits the page states: `meta author`, JSON-LD people fields, then the credit rules."""
    found: list[Statement] = []
    for key, value in facts.metas:
        if key == "author" and value.strip():
            found.append(_statement("meta:author", value))
    for node in _walk_jsonld(facts.jsonld):
        for key in JSONLD_PEOPLE:
            found += [_statement(f"jsonld:{key}", name) for name in _names(node.get(key))]
    found += match_rules(facts.text, rules)
    unique = {(s.rule, s.excerpt.text): s for s in found if s.excerpt.text}
    return [unique[key] for key in sorted(unique)]


def _statement(rule: str, value: str) -> Statement:
    excerpt = " ".join(strip_invisible(value).split())[:EXCERPT_CHARS]
    return Statement(rule=rule, excerpt=bounded_text(excerpt, EXCERPT_CHARS).text)


def page_image_urls(facts: PageFacts, base: str) -> tuple[list[str], bool]:
    """Absolute http(s) image URLs the page names (og:image, twitter:image, img src), in order."""
    raw = [v for k, v in facts.metas if k in ("og:image", "twitter:image")] + facts.images
    seen: list[str] = []
    for value in raw:
        url = safe_url(urljoin(base, value.strip()).split("#", 1)[0])
        if url is None:
            continue
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.netloc and url not in seen:
            seen.append(url)
    return seen[:MAX_IMAGE_URLS], len(seen) > MAX_IMAGE_URLS


# Characters a URL keeps as they are; everything else (non-ASCII, spaces, controls, invisible
# characters) is percent-encoded, so a URL in the envelope shows every byte it carries.
_URL_SAFE = ":/?#[]@!$&'()*+,;=%~-._"


def safe_url(url: str | None) -> str | None:
    """`url` percent-encoded down to visible ASCII, or None when longer than MAX_URL_CHARS.

    Encoding instead of removing keeps the URL pointing at the same resource while hidden or
    look-alike characters become visible (`%E2%80%AE`).
    """
    if url is None:
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        ascii_host = host.encode("idna").decode("ascii") if host and not host.isascii() else host
    except (ValueError, UnicodeError):
        return None
    if ascii_host != host:  # an IDN host in its `xn--` form names the same host
        netloc = ascii_host + (f":{parts.port}" if parts.port else "")
        url = parts._replace(netloc=netloc).geturl()
    encoded = quote(url, safe=_URL_SAFE)
    return encoded if len(encoded) <= MAX_URL_CHARS else None


def safe_header(value: str | None) -> str | None:
    """A server header for the envelope: invisible characters removed, at most 200 characters."""
    if value is None:
        return None
    return " ".join(strip_invisible(value).split())[:200] or None


def decode_page(body: bytes, content_type: str | None) -> tuple[str, bool]:
    """The page text: the header charset, else a `<meta charset>`, else UTF-8 with replacements
    (then the second value is True)."""
    candidates = []
    if content_type:
        match = re.search(r"charset\s*=\s*\"?([A-Za-z0-9_.:-]+)", content_type, re.I)
        if match:
            candidates.append(match.group(1))
    meta = _META_CHARSET.search(body[:4096])
    if meta:
        name = meta.group(1).decode("ascii", "replace")
        # A `<meta>` that names UTF-16 or UTF-32 is read as UTF-8 (HTML: the declaration could
        # only be read because the page is ASCII-compatible).
        candidates.append("utf-8" if re.match(r"(?i)utf-?(16|32)", name) else name)
    for name in candidates:
        try:
            info = codecs.lookup(name)
            # Only text encodings (not `idna`, `rot13` or the bytes codecs a page could name).
            if getattr(info, "_is_text_encoding", True):
                return body.decode(info.name, "replace"), False
        except (LookupError, UnicodeError, ValueError, TypeError):
            continue
    try:
        return body.decode("utf-8"), False
    except UnicodeDecodeError:
        return body.decode("utf-8", "replace"), True


# --- Fetching --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    """One URL to fetch, and the candidate (if any) it belongs to."""

    url: str
    candidate: CandidateRef | None = None
    found_on: str | None = None


class Throttle:
    """At most one request per HOST_INTERVAL_S per host (skipped offline: nothing is sent)."""

    def __init__(
        self,
        *,
        enabled: bool,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._enabled = enabled
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}

    def wait(self, url: str) -> None:
        if not self._enabled:
            return
        host = (urlsplit(url).hostname or "").lower()
        last = self._last.get(host)
        now = self._clock()
        if last is not None and now - last < HOST_INTERVAL_S:
            self._sleep(HOST_INTERVAL_S - (now - last))
        self._last[host] = self._clock()


@dataclass
class Fetcher:
    """Fetches URLs into one run and builds their items (see the module docstring)."""

    run: RunDir
    client: HttpClient
    throttle: Throttle
    ai_rules: list[TextRule]
    credit_rules: list[TextRule]
    exiftool: str | None

    def __post_init__(self) -> None:
        self.robots = RobotsChecker(self.client)
        self.offline_misses = 0

    def _item(self, request: Request, outcome: str, **fields: Any) -> FetchItem:
        values: dict[str, Any] = {
            "requested_url": safe_url(redact_url(request.url)) or "(URL too long)",
            "final_url": None,
            "outcome": outcome,
            "status": None,
            "content_type": None,
            "kind": None,
            "body": None,
            "text": None,
            "text_truncated": False,
            "sha1_base32": None,
            "title": None,
            "dates": [],
            "attributions": [],
            "ai_statements": [],
            "image_urls": [],
            "candidate": request.candidate,
            "found_on": safe_url(request.found_on),
            "notes": [],
        }
        values.update(fields)
        return FetchItem.model_validate(values)

    def fetch(self, url: str) -> tuple[str, dict[str, Any]]:
        """Fetch `url` once; the outcome and the item fields every request for it shares."""
        try:
            if not self.robots.known(url):
                self.throttle.wait(url)  # the robots.txt request counts for the host too
            if not self.robots.allowed(url):
                return "robots_disallowed", {}
            self.throttle.wait(url)
            response = self.client.get(url)
        except OfflineMissError:
            self.offline_misses += 1
            return "unavailable", {}
        except ResponseTooLargeError:
            return "too_large", {}
        except UnavailableError:
            return "unavailable", {}
        except (RefusedError, BadInputError):
            return "refused", {}
        common: dict[str, Any] = {
            "final_url": safe_url(response.url),
            "status": response.status,
            "content_type": safe_header(response.headers.get("content-type")),
        }
        if response.status >= 400:
            return "http_error", common
        media_type = sniff_media_type(response.content[:64])
        if media_type in IMAGE_EXTENSIONS:
            return "fetched", common | self._image(response, media_type)
        content_type = (common["content_type"] or "").split(";", 1)[0].strip().lower()
        head = response.content[:512].lstrip().lower()
        if content_type in HTML_TYPES or head.startswith((b"<!doctype html", b"<html")):
            if len(response.content) > MAX_PAGE_BYTES:
                return "too_large", common
            return "fetched", common | self._page(response)
        return "unsupported_type", common

    def _store(self, rel: str, data: bytes) -> FetchedFile:
        path = self.run.output_path(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(path, data)
        return FetchedFile(path=self.run.relative(path), sha256=sha256_bytes(data), bytes=len(data))

    def _names(self, response: HttpResponse) -> tuple[str, str]:
        return response.sha256, hashlib.sha256(response.url.encode("utf-8")).hexdigest()[:8]

    def _page(self, response: HttpResponse) -> dict[str, Any]:
        sha, url8 = self._names(response)
        html, guessed = decode_page(response.content, response.headers.get("content-type"))
        facts = parse_page(html)
        notes: list[FetchNote] = []
        if guessed:
            notes.append("page charset unknown: decoded as UTF-8 with replacements")
        text = facts.text
        truncated = len(text) > MAX_TEXT_CHARS
        if truncated:
            text = text[:MAX_TEXT_CHARS]
            notes.append("visible text cut at 1,000,000 characters")
        body = self._store(f"pages/{sha}-{url8}.html", response.content)
        text_path = self.run.output_path(f"pages/{sha}-{url8}.txt")
        atomic_write_text(text_path, text + "\n" if text else "")
        text_file = FetchedFile(
            path=self.run.relative(text_path),
            sha256=sha256_file(text_path),
            bytes=text_path.stat().st_size,
        )
        images, more = page_image_urls(facts, response.url)
        if more:
            notes.append("more image URLs on the page than are listed")
        facts.text = text  # both rule sets read the same (possibly cut) text
        attributions = page_attributions(facts, self.credit_rules)
        ai = match_rules(text, self.ai_rules)
        if len(attributions) > MAX_STATEMENTS:
            notes.append("more statements on the page than are listed")
        title = bounded_text(facts.title, TITLE_CHARS).text if facts.title else None
        return {
            "kind": "page",
            "body": body,
            "text": text_file,
            "text_truncated": truncated,
            "sha1_base32": _sha1_base32(response.content),
            "title": title,
            "dates": page_dates(facts, response.headers),
            "attributions": attributions[:MAX_STATEMENTS],
            "ai_statements": ai[:MAX_STATEMENTS],
            "image_urls": images,
            "notes": notes,
        }

    def _image(self, response: HttpResponse, media_type: str) -> dict[str, Any]:
        sha, url8 = self._names(response)
        body = self._store(
            f"pages/images/{sha}-{url8}.{IMAGE_EXTENSIONS[media_type]}", response.content
        )
        fields: dict[str, Any] = {
            "kind": "image",
            "body": body,
            "sha1_base32": _sha1_base32(response.content),
        }
        path = self.run.resolve_inside(body.path)
        try:
            with Image.open(path) as img:
                width, height = img.size
        except (Image.DecompressionBombError, Image.DecompressionBombWarning):
            return fields | {"notes": ["image over the pixel limit: metadata not read"]}
        except Exception:
            return fields | {"notes": ["image header unreadable: metadata not read"]}
        if width * height > MAX_IMAGE_PIXELS:
            return fields | {"notes": ["image over the pixel limit: metadata not read"]}
        try:
            meta = metadata.read_metadata(path, exiftool=self.exiftool)
        except IrrError:
            return fields | {"notes": ["image header unreadable: metadata not read"]}
        credits = []
        for name in CREDIT_FIELDS:
            value = meta.tags.get(name)
            if isinstance(value, UntrustedText) and value.text.strip():
                credits.append(_statement(name, value.text))
        ai = [
            Statement(rule=f"metadata:{decl.rule}", excerpt=decl.value)
            for decl in meta.ai_declarations
        ]
        return fields | {
            "attributions": credits[:MAX_STATEMENTS],
            "ai_statements": ai[:MAX_STATEMENTS],
        }


def _sha1_base32(data: bytes) -> str:
    """The SHA-1 of `data` in base 32, the form of the Wayback CDX `digest` field."""
    return base64.b32encode(hashlib.sha1(data).digest()).decode("ascii")  # noqa: S324 - CDX format


def fetch_all(fetcher: Fetcher, requests: list[Request]) -> list[FetchItem]:
    """Every request's item; a URL listed by several requests is fetched once."""
    shared: dict[str, tuple[str, dict[str, Any]]] = {}
    items = []
    for request in requests:
        if request.url not in shared:
            shared[request.url] = fetcher.fetch(request.url)
        outcome, fields = shared[request.url]
        items.append(fetcher._item(request, outcome, **fields))
    return sorted(items, key=lambda i: (i.requested_url, i.candidate.id if i.candidate else ""))


# --- Inputs ----------------------------------------------------------------------------------


def candidate_requests(run: RunDir, rel: str, top: int) -> tuple[list[Request], InputRef]:
    """The page and image URLs of the first `top` candidates of a recorded revsearch output."""
    path = run.resolve_inside(rel)
    if not path.is_file():
        raise BadInputError(f"candidates file not found: {rel}")
    sha = sha256_file(path)
    rel = run.relative(path)
    if recorded_output(run, rel, sha, REVSEARCH_SCHEMA) is None:
        raise BadInputError(
            f"not a recorded {REVSEARCH_SCHEMA} output of this run: {rel}",
            hint="pass a file written by revsearch.py in this run",
        )
    doc = read_envelope(path, RevsearchResult)
    requests: list[Request] = []
    for candidate in sorted(doc.result.candidates, key=lambda c: c.rank)[:top]:
        ref = CandidateRef(revsearch_sha256=sha, id=candidate.id)
        if candidate.page_url:
            requests.append(Request(url=candidate.page_url, candidate=ref))
        if candidate.image_url:
            requests.append(
                Request(url=candidate.image_url, candidate=ref, found_on=candidate.page_url)
            )
    return requests, InputRef(path=rel, sha256=sha)


def make_client(run: RunDir, offline: bool) -> HttpClient:
    """The HTTP client for one call: cache next to the run (`.irr-cache/`), no body over the
    image limit."""
    cache = run.path.parent / ".irr-cache"
    return HttpClient(cache, offline=offline or None, max_bytes=MAX_IMAGE_BYTES)


def run_fetch(
    run: RunDir,
    requests: list[Request],
    *,
    client: HttpClient,
    inputs: list[InputRef],
    params: dict[str, Any],
    out: str | None,
    throttle: Throttle | None = None,
) -> tuple[Envelope[FetchResult], Path]:
    """Fetch `requests` and write the `irr.fetch/1` envelope (default `--out` by URL list)."""
    if not requests:
        raise BadInputError("nothing to fetch: no --url given and no candidate has a URL")
    urls = sorted({redact_url(r.url) for r in requests})
    if len(urls) > MAX_URLS:
        raise BadInputError(f"at most {MAX_URLS} URLs per call, got {len(urls)}")
    sha8 = sha256_bytes("\n".join(urls).encode("utf-8"))[:8]
    out_path = run.output_path(out or DEFAULT_OUT.format(sha8=sha8))
    ai_rules, credit_rules, rules_sha = load_rules()
    fetcher = Fetcher(
        run=run,
        client=client,
        throttle=throttle or Throttle(enabled=not client.offline),
        ai_rules=ai_rules,
        credit_rules=credit_rules,
        exiftool=shutil.which("exiftool"),
    )
    items = fetch_all(fetcher, requests)
    unique_urls = len({r.url for r in requests})
    if client.offline and fetcher.offline_misses == unique_urls:
        raise UnavailableError(
            "offline: no recorded response for any requested URL",
            hint="record them on a machine with network access or unset IRR_OFFLINE",
        )
    result = FetchResult(items=items, rules_sha256=rules_sha, user_agent=client.user_agent)
    doc = Envelope[FetchResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=inputs,
        params=params,
        network=client.log,
        warnings=[],
        result=result,
    )
    run.write_output(out_path, doc)
    return doc, out_path


# --- CLI -------------------------------------------------------------------------------------


def summary_lines(doc: Envelope[FetchResult]) -> list[str]:
    counts: dict[str, int] = {}
    for item in doc.result.items:
        counts[item.outcome] = counts.get(item.outcome, 0) + 1
    lines = [
        f"items: {len(doc.result.items)} ("
        + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        + ")"
    ]
    for item in doc.result.items[:15]:
        kind = item.kind or "-"
        lines.append(f"{item.outcome:<17} {kind:<5} {item.final_url or item.requested_url}")
    if len(doc.result.items) > 15:
        lines.append(f"... {len(doc.result.items) - 15} more items in the envelope")
    lines.append("note: pages state things; fetching does not check them (text is untrusted)")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fetch.py",
        description=(
            "Fetch web pages and images into the run (robots.txt obeyed, one request per second "
            "per host, private addresses refused, size limits) and record what each states: "
            "for a page its visible text (.txt, the file read evidence quotes), dates, credits "
            "and AI statements; for an image its SHA-1 and the credits and AI declarations of "
            "its metadata. Pass URLs with --url or the top candidates of a revsearch output."
        ),
        epilog=(
            "A fetched page states things; nothing here checks them: the final URL names where "
            "this copy came from, not who made the picture; a date is what the page claims; a "
            "rule match is text that is there, not its meaning. An item that was not fetched is "
            "not evidence that the page does not exist. Exit codes: 2 bad arguments or a "
            "candidates file that is not a recorded irr.revsearch/1 output; 3 offline with no "
            "recorded response for any URL; 4 an --out path outside the rules."
        ),
    )
    add_run_arguments(parser, out_default=None)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", action="append", metavar="URL", help="URL to fetch (repeatable)")
    source.add_argument(
        "--candidates", metavar="PATH", help="an irr.revsearch/1 output of this run"
    )
    parser.add_argument(
        "--top",
        type=int,
        default=DEFAULT_TOP,
        help=f"candidates to fetch, by rank (default {DEFAULT_TOP}, at most {MAX_URLS})",
    )
    parser.add_argument("--offline", action="store_true", help="replay recorded responses only")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    if not 1 <= args.top <= MAX_URLS:
        raise BadInputError(f"--top must be 1 to {MAX_URLS}, got {args.top}")
    inputs: list[InputRef] = []
    params: dict[str, Any] = {}
    if args.candidates:
        requests, ref = candidate_requests(run, args.candidates, args.top)
        inputs.append(ref)
        params = {"candidates": ref.path, "top": args.top}
    else:
        requests = [Request(url=url) for url in args.url]
        params = {"urls": sorted(redact_url(url) for url in args.url)}
    with make_client(run, args.offline) as client:
        doc, path = run_fetch(
            run, requests, client=client, inputs=inputs, params=params, out=args.out
        )
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
