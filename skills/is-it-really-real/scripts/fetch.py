# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "httpcore>=1.0.8",
#     "httpx>=0.28",
#     "numpy>=2.3.2",
#     "pillow>=12.0",
#     "pydantic>=2.12.2",
#     "pypdfium2==5.16.1",
#     "tldextract==5.4.0",
# ]
# ///
"""Fetch web pages and images into the run with what they state (M3-02; ADR-0014, ADR-0015).

For each URL (given with `--url`, or the page and image URLs of the top candidates of an
`irr.revsearch/1` output, the review pages of an `irr.factcheck/1` output, or the result pages
of an `irr.search/1` output, M9-07) the script asks
`robots.txt`, fetches the URL through
`irr_common.http` (cache, offline replay, private addresses refused, size limits, one request per
second per host), and records the outcome in one `irr.fetch/1` envelope:

- a page: the raw HTML (`pages/<sha256>-<url8>.html`), its visible text (`.txt`, hidden
  elements and invisible characters removed: the file a `read` quote cites), the title, the
  dates the page and the server state, credits, AI statements found by the rules of
  `data/ai-statements.json` and `data/attribution-rules.json`, and the image URLs it names
  (`og:image`, `twitter:image`, `<img src>`, then `srcset` and `data-src`; not those a script
  loads), the ClaimReview objects of its JSON-LD (`claim_reviews`: the review's address, date,
  the claim reviewed, the rating, the author and the pictures the review names) and its lead
  pictures (`lead_image_urls`: `og:image`, then `twitter:image`), M5-03;
- a PDF, in a claims run only (M11-02): the file (`pages/<sha256>-<url8>.pdf`), its visible text
  (`.txt`; `irr_common.pdf_text` says what is dropped) and its metadata title, and nothing else
  of what it states; in a media run, or without a board, a PDF is an `unsupported_type`;
- an image (`pages/images/<sha256>-<url8>.<ext>`): its SHA-1 in the Wayback CDX digest form,
  and the creator, credit and AI declarations of its own metadata.

For a candidate that names a page and no picture (`--candidates`), a second phase fetches up to
`--page-pictures K` (default 4) of the pictures its page names, in their order (ADR-0020): at
most 2K requests per page and 200 per call (200 MiB), in rounds across pages, `.svg` and `.ico`
skipped, a picture under 100x200 px recorded as `too_small` without a body. Each is an item of
the candidate with `found_on` the page's final URL and `page_image_index` its position. Within
the same K (at most K - 1 of them, after the page's own pictures), the pictures the page's
ClaimReview markup names and the page does not list are fetched too, with `named_by:
claim_review` and the naming review's `claim_review_index` (ADR-0028 Q13).

Meaning: a fetched page states things; nothing here checks them. The final URL says where this
copy came from, not who made the picture; a date is what the page claims; a rule match is text
that is there, not its meaning. An item that was not fetched (robots, errors, limits) is not
evidence that the page does not exist. `robots_disallowed` is a rule of the site that was read;
`robots_unreadable` says that the site's `robots.txt` gave no usable answer (the site is down, slow
or answered with an error), so the page was not requested: not that the site refuses (M11-09). A
page picture is a picture the page names; it says this page carries the file, not that it is the
picture the engine matched, nor that it shows the subject (`match.py` decides that by pixels).

A recorded fetch output is never replaced: a call repeated with the same URL list writes
`pages/fetch-<sha8>-2.json` (then `-3`, ...), so what an earlier call fetched stays in the run for
`match.py` and the board (ADR-0023 section 3.1 as amended in M4-13).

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
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urljoin, urlsplit

import irr_common
from irr_common import envelope, metadata
from irr_common.board_store import is_claims_run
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
from irr_common.factcheck_model import FactcheckResult
from irr_common.fetch_model import (
    CLAIM_REVIEWED_CHARS,
    DATE_RAW_CHARS,
    EXCERPT_CHARS,
    MAX_CLAIM_REVIEWS,
    MAX_DATES,
    MAX_IMAGE_URLS,
    MAX_REVIEW_IMAGE_URLS,
    MAX_STATEMENTS,
    MAX_TEXT_CHARS,
    RATING_CHARS,
    RATING_VALUE_CHARS,
    REVIEW_DATE_RE,
    TITLE_CHARS,
    CandidateRef,
    ClaimReview,
    DateSource,
    FetchedFile,
    FetchItem,
    FetchNote,
    FetchResult,
    PageDate,
    PageOriginBasis,
    RequestedAs,
    ReviewAuthor,
    ReviewRating,
    Statement,
)
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.http import (
    HttpClient,
    HttpResponse,
    OfflineMissError,
    ResponseTooLargeError,
    Throttle,
    record_url,
    redact_url,
)
from irr_common.jsonio import atomic_write_bytes, atomic_write_text
from irr_common.media import MAX_IMAGE_PIXELS, sniff_media_type
from irr_common.origin import domain_origin
from irr_common.outputs import FETCH_SCHEMA, UNRECORDED_URL, latest_records, recorded_output
from irr_common.pdf_text import MARKER_WINDOW, MAX_PAGES, PDF_MARKER, read_pdf
from irr_common.revsearch_model import MAX_URL_CHARS, RevsearchResult
from irr_common.robots import RobotsChecker
from irr_common.rundir import RunDir
from irr_common.search_model import SearchResult
from irr_common.untrusted import bounded_text, strip_invisible
from irr_common.urlforms import ascii_url
from irr_common.visible_text import PageFacts, claim_review_scan, parse_page
from PIL import Image

SCHEMA = "irr.fetch/1"
TOOL = "fetch"
REVSEARCH_SCHEMA = "irr.revsearch/1"
FACTCHECK_SCHEMA = "irr.factcheck/1"
SEARCH_SCHEMA = "irr.search/1"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RULE_FILES = ("ai-statements.json", "attribution-rules.json")
DEFAULT_OUT = "pages/fetch-{sha8}.json"
MAX_URLS = 50
DEFAULT_TOP = 20
# Page pictures of page-only candidates (ADR-0020 section 1).
DEFAULT_PAGE_PICTURES = 4
MAX_PAGE_PICTURES = 8
PAGE_PICTURE_REQUESTS_PER_PAGE = 2  # times K: requests (items) per page at most
MAX_PAGE_PICTURE_REQUESTS = 200  # page-picture items per call at most
MAX_PAGE_PICTURE_BYTES = 200 * 1024 * 1024  # bodies downloaded for page pictures per call
MIN_PICTURE_SHORT_PX = 100
MIN_PICTURE_LONG_PX = 200
SKIPPED_PICTURE_SUFFIXES = (".svg", ".ico")
# M5-08 (N-5): analytics beacons a page names as pictures are never requested (M5-07 met
# CORRECTIV's Matomo pixel). Closed lists: the last path segment, a host or its subdomains, and a
# host with a path prefix. Matching says the URL is a known tracker, not that others are not.
TRACKER_PATH_NAMES = frozenset({"matomo.php", "piwik.php", "pixel.gif", "__utm.gif"})
TRACKER_HOSTS = frozenset(
    {"google-analytics.com", "stats.g.doubleclick.net", "pixel.wp.com", "sb.scorecardresearch.com"}
)
TRACKER_HOST_PATHS = frozenset({("www.facebook.com", "/tr")})
TRACKER_NOTE: FetchNote = "page pictures skipped: analytics beacons are not requested"
BUDGET_NOTE = "page pictures not requested: the call's budget is spent"
MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 25 * 1024 * 1024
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
TEXT_CUT_NOTE: FetchNote = "visible text cut at 1,000,000 characters"
# Any markup before a `%PDF-` says the bytes are a web page that only mentions the marker.
_MARKUP = re.compile(rb"<[!a-z]", re.I)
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
    except TypeError, ValueError, IndexError:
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
        except ValueError, RecursionError:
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
    """Credits the page states: `meta author`, JSON-LD people fields, then the credit rules.

    The rules read the page's text without its chrome (`PageFacts.content_text`: navigation,
    and footers and sidebars outside an article, M6-16; on a page whose visible text was cut,
    the cut text, so credits are never read past what the AI rules read), so an archive list or
    a footer's copyright line is no credit; a credit inside chrome so marked is not found
    either. Each rule keeps its statement, so two rules can give the same excerpt
    (`firstseen.py` lists an excerpt once per candidate). An empty list means no rule
    matched, not that the page names no author.
    """
    found: list[Statement] = []
    for key, value in facts.metas:
        if key == "author" and value.strip():
            found.append(_statement("meta:author", value))
    for node in _walk_jsonld(facts.jsonld):
        for key in JSONLD_PEOPLE:
            found += [_statement(f"jsonld:{key}", name) for name in _names(node.get(key))]
    found += match_rules(facts.content_text, rules)
    unique = {(s.rule, s.excerpt.text): s for s in found if s.excerpt.text}
    return [unique[key] for key in sorted(unique)]


def _statement(rule: str, value: str) -> Statement:
    excerpt = " ".join(strip_invisible(value).split())[:EXCERPT_CHARS]
    return Statement(rule=rule, excerpt=bounded_text(excerpt, EXCERPT_CHARS).text)


def page_image_urls(facts: PageFacts, base: str) -> tuple[list[str], bool]:
    """Absolute http(s) image URLs the page names, in order, and whether more than the cap.

    Order: `og:image`, `twitter:image`, `<img src>`, the largest `srcset` candidates, then
    `data-src`, `data-lazy-src` and `data-original` (`irr_common.visible_text`). Each value is
    resolved against `base` (the response's final URL; `<base>` is not read), its fragment
    dropped; non-http(s) URLs (`javascript:`, `data:`) are dropped and a repeated URL keeps its
    first position; at most MAX_IMAGE_URLS are kept. A URL here is one the page names, not a
    picture it shows.
    """
    metas = [v for k, v in facts.metas if k in ("og:image", "twitter:image")]
    raw = metas + facts.images + facts.srcset_images + facts.lazy_images
    seen: list[str] = []
    for value in raw:
        url = safe_url(urljoin(base, value.strip()).split("#", 1)[0])
        if url is None:
            continue
        parts = urlsplit(url)
        if parts.scheme in ("http", "https") and parts.netloc and url not in seen:
            seen.append(url)
    return seen[:MAX_IMAGE_URLS], len(seen) > MAX_IMAGE_URLS


def _resolved(value: Any, base: str) -> str | None:
    """`value` as an absolute http(s) URL resolved against `base`, fragment dropped, percent-
    encoded (`safe_url`); None for anything else (not a string, `javascript:`, `data:`)."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        url = safe_url(urljoin(base, value.strip()).split("#", 1)[0])
    except ValueError:
        return None
    if url is None:
        return None
    parts = urlsplit(url)
    return url if parts.scheme in ("http", "https") and parts.netloc else None


def page_lead_image_urls(facts: PageFacts, base: str) -> list[str]:
    """The page's lead pictures: its `og:image` URLs, then its `twitter:image` URLs, resolved
    as `page_image_urls` resolves them, without repeats, at most MAX_REVIEW_IMAGE_URLS. They
    are the pictures the page presents as its own, not proof of what it shows."""
    seen: list[str] = []
    for key in ("og:image", "twitter:image"):
        for name, value in facts.metas:
            url = _resolved(value, base) if name == key else None
            if url is not None and url not in seen:
                seen.append(url)
    return seen[:MAX_REVIEW_IMAGE_URLS]


def _page_text(value: Any, max_chars: int) -> UntrustedText | None:
    """A markup value as bounded untrusted text, cleaned as other page text (invisible
    characters removed, whitespace collapsed); numbers are kept as written; None otherwise."""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        return None
    text = " ".join(strip_invisible(str(value), multiline=True).split())[:max_chars]
    return bounded_text(text, max_chars).text if text else None


def _image_values(value: Any, *, objects_only: bool) -> list[Any]:
    """The URL values of a JSON-LD image property: a string, an `ImageObject` (its
    `contentUrl`, else `url`) or a list of these. With `objects_only`, only `ImageObject`s."""
    if isinstance(value, list):
        return [u for entry in value[:20] for u in _image_values(entry, objects_only=objects_only)]
    if isinstance(value, str):
        return [] if objects_only else [value]
    if isinstance(value, dict):
        kind = value.get("@type")
        is_image = kind == "ImageObject" or (isinstance(kind, list) and "ImageObject" in kind)
        if objects_only and not is_image:
            return []
        return [value.get("contentUrl") or value.get("url")]
    return []


def _review_date(value: Any) -> str | None:
    """A `datePublished` as written when it is an ISO 8601 date or date-time (the model's own
    pattern, and a real date); None otherwise, so an odd date never drops its review."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if len(raw) > DATE_RAW_CHARS or not re.fullmatch(REVIEW_DATE_RE.strip("^$"), raw):
        return None
    try:
        datetime.fromisoformat(raw)
    except ValueError:
        return None
    return raw


def _nested_texts(value: Any, depth: int = 0) -> list[str]:
    """The texts of a JSON-LD value: itself, those of a list's first 20 entries, or an object's
    `@value`, `name` and `text`, three levels deep; nothing for any other value."""
    if depth > 3:
        return []
    if isinstance(value, list):
        return [text for entry in value[:20] for text in _nested_texts(entry, depth + 1)]
    if isinstance(value, dict):
        named = [value.get(key) for key in ("@value", "name", "text")]
        return [text for entry in named for text in _nested_texts(entry, depth + 1)]
    text = _page_text(value, CLAIM_REVIEWED_CHARS)
    return [] if text is None else [text.text]


def _claim_texts(value: Any) -> UntrustedText | None:
    """The texts of a `claimReviewed` that is a list or an object (M10-02), joined and cut; None
    for a plain claim, which `claim_reviewed` holds, and when there is no text."""
    if not isinstance(value, (list, dict)):
        return None
    return _page_text(" | ".join(_nested_texts(value)), CLAIM_REVIEWED_CHARS)


def _claim_review(node: dict[str, Any], base: str) -> ClaimReview | None:
    """One ClaimReview object as its model, or None when a value breaks the model's limits."""
    rating_node = node.get("reviewRating")
    rating = None
    if isinstance(rating_node, dict):
        rating = ReviewRating(
            alternate_name=_page_text(rating_node.get("alternateName"), RATING_CHARS),
            name=_page_text(rating_node.get("name"), RATING_CHARS),
            rating_value=_page_text(rating_node.get("ratingValue"), RATING_VALUE_CHARS),
            best_rating=_page_text(rating_node.get("bestRating"), RATING_VALUE_CHARS),
            worst_rating=_page_text(rating_node.get("worstRating"), RATING_VALUE_CHARS),
        )
    author_node = node.get("author")
    if isinstance(author_node, list):
        author_node = author_node[0] if author_node else None
    author = None
    if isinstance(author_node, str):
        author = ReviewAuthor(name=_page_text(author_node, EXCERPT_CHARS), url=None)
    elif isinstance(author_node, dict):
        author = ReviewAuthor(
            name=_page_text(author_node.get("name"), EXCERPT_CHARS),
            url=_resolved(author_node.get("url"), base),
        )
    values = _image_values(node.get("image"), objects_only=False)
    reviewed = node.get("itemReviewed")
    for item in reviewed if isinstance(reviewed, list) else [reviewed]:
        if isinstance(item, dict):
            values += _image_values(item.get("appearance"), objects_only=True)
    images: list[str] = []
    for value in values:
        url = _resolved(value, base)
        if url is not None and url not in images:
            images.append(url)
    try:
        return ClaimReview(
            url=_resolved(node.get("url"), base),
            date_published=_review_date(node.get("datePublished")),
            claim_reviewed=_page_text(node.get("claimReviewed"), CLAIM_REVIEWED_CHARS),
            claim_texts=_claim_texts(node.get("claimReviewed")),
            rating=rating,
            author=author,
            image_urls=images[:MAX_REVIEW_IMAGE_URLS],
        )
    except ValueError:
        return None


def _rating_unread(node: dict[str, Any]) -> bool:
    """Whether the review states a rating this reader drops (M5-04): a `reviewRating` that is
    not one object, or an `alternateName` or `name` that is neither text nor a number (a list,
    an object). A rule that reads every rating of the page cannot hold then."""
    rating = node.get("reviewRating")
    if rating is None:
        return False
    if not isinstance(rating, dict):
        return True
    for key in ("alternateName", "name"):
        value = rating.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if _page_text(value, RATING_CHARS) is None:
            return True
    return False


def page_claim_reviews(facts: PageFacts, base: str) -> tuple[list[ClaimReview], list[FetchNote]]:
    """The ClaimReview objects of the page's JSON-LD (`visible_text.claim_review_nodes`), at
    most MAX_CLAIM_REVIEWS in document order, and the notes: a block that is not JSON was
    ignored; the page holds more reviews than are listed. What the markup states, unchecked."""
    nodes, malformed, cut = claim_review_scan(facts.jsonld)
    notes: list[FetchNote] = []
    if malformed:
        notes.append("malformed JSON-LD block ignored")
    if cut:
        notes.append("JSON-LD read in part: too many or too deeply nested objects")
    read = [_claim_review(node, base) for node in nodes]
    reviews = [review for review in read if review is not None]
    if len(reviews) < len(read):
        notes.append("ClaimReview object not read: a value breaks its limits")
    if any(_rating_unread(node) for node in nodes):
        notes.append("ClaimReview rating not read: not a single object of text")
    if len(reviews) > MAX_CLAIM_REVIEWS:
        notes.append("more ClaimReview objects on the page than are listed")
    return reviews[:MAX_CLAIM_REVIEWS], notes


# Characters a URL keeps as they are; everything else (non-ASCII, spaces, controls, invisible
# characters) is percent-encoded, so a URL in the envelope shows every byte it carries.
def safe_url(url: str | None) -> str | None:
    """`url` percent-encoded down to visible ASCII (`urlforms.ascii_url`), or None when it cannot
    be encoded or is longer than MAX_URL_CHARS."""
    if url is None:
        return None
    encoded = ascii_url(url)
    return encoded if encoded is not None and len(encoded) <= MAX_URL_CHARS else None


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
        except LookupError, UnicodeError, ValueError, TypeError:
            continue
    try:
        return body.decode("utf-8"), False
    except UnicodeDecodeError:
        return body.decode("utf-8", "replace"), True


def is_pdf(content: bytes) -> bool:
    """Whether the bytes are a PDF, whatever the server calls them: `%PDF-` within the first 1024
    bytes, with no markup before it. It says how the file starts, not that it can be
    read."""
    before, marker, _ = content[:MARKER_WINDOW].partition(PDF_MARKER)
    return bool(marker) and _MARKUP.search(before) is None


# --- Fetching --------------------------------------------------------------------------------


@dataclass(frozen=True)
class Request:
    """One URL to fetch, and the candidate (if any) it belongs to."""

    url: str
    candidate: CandidateRef | None = None
    found_on: str | None = None
    page_image_index: int | None = None  # a page picture: its position in the page's image_urls
    # ADR-0028 Q13: a picture the page's ClaimReview `claim_review_index` names, not listed
    named_by: Literal["claim_review"] | None = None
    claim_review_index: int | None = None
    image: bool = False  # requested as the candidate's own image URL (candidate_requests)
    requested_as: RequestedAs | None = None  # page, image (B-151); None for --url
    engine: bool = False  # the candidate comes from a search engine (B-096 basis `engine`)


@dataclass
class Fetcher:
    """Fetches URLs into one run and builds their items (see the module docstring)."""

    run: RunDir
    client: HttpClient
    throttle: Throttle
    ai_rules: list[TextRule]
    credit_rules: list[TextRule]
    exiftool: str | None
    pdfs: bool = False  # whether PDFs are read: in a claims run (ADR-0039 section 2)

    def __post_init__(self) -> None:
        self.robots = RobotsChecker(self.client)
        self.offline_misses = 0
        self.sizes: dict[str, tuple[int, int]] = {}  # decoded size of each fetched image, by URL
        self.downloaded: dict[str, int] = {}  # body bytes of each URL fetched, by URL

    def _item(self, request: Request, outcome: str, **fields: Any) -> FetchItem:
        values: dict[str, Any] = {
            "requested_url": safe_url(record_url(request.url)) or UNRECORDED_URL,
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
            "claim_reviews": [],
            "lead_image_urls": [],
            "candidate": request.candidate,
            "found_on": safe_url(request.found_on),
            "notes": [],
            "page_image_index": request.page_image_index,
            "requested_as": request.requested_as,
            "named_by": request.named_by,
            "claim_review_index": request.claim_review_index,
        }
        values.update(fields)
        return FetchItem.model_validate(values)

    def fetch(self, url: str) -> tuple[str, dict[str, Any]]:
        """Fetch `url` once; the outcome and the item fields every request for it shares."""
        try:
            if not self.robots.known(url):
                self.throttle.wait(url)  # the robots.txt request counts for the host too
            if not self.robots.allowed(url):
                unreadable = self.robots.rules_for(url).unreadable
                return ("robots_unreadable" if unreadable else "robots_disallowed"), {}
            self.throttle.wait(url)
            response = self.client.get(url)
        except OfflineMissError:
            self.offline_misses += 1
            return "unavailable", {}
        except ResponseTooLargeError:
            # A body without a declared length was read up to the limit before it was refused.
            self.downloaded[url] = self.client.max_bytes
            return "too_large", {}
        except UnavailableError:
            return "unavailable", {}
        except RefusedError, BadInputError:
            return "refused", {}
        common: dict[str, Any] = {
            "final_url": safe_url(response.url),
            # M5-06 (ADR-0025 section 3): every hop, redacted and encoded as the final URL is
            "redirects": [safe_url(hop) or UNRECORDED_URL for hop in response.redirects],
            "status": response.status,
            "content_type": safe_header(response.headers.get("content-type")),
        }
        self.downloaded[url] = len(response.content)  # error bodies count for the budget too
        if response.status >= 400:
            return "http_error", common
        media_type = sniff_media_type(response.content[:64])
        if media_type in IMAGE_EXTENSIONS:
            fields = self._image(response, media_type)
            size = fields.pop("_size", None)
            if size is not None:
                self.sizes[url] = size
            return "fetched", common | fields
        if is_pdf(response.content):
            if not self.pdfs:
                return "unsupported_type", common
            return "fetched", common | self._pdf(response)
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

    def _store_text(self, rel: str, text: str) -> FetchedFile:
        path = self.run.output_path(rel)
        atomic_write_text(path, text + "\n" if text else "")
        return FetchedFile(
            path=self.run.relative(path), sha256=sha256_file(path), bytes=path.stat().st_size
        )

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
            notes.append(TEXT_CUT_NOTE)
        body = self._store(f"pages/{sha}-{url8}.html", response.content)
        text_file = self._store_text(f"pages/{sha}-{url8}.txt", text)
        images, more = page_image_urls(facts, response.url)
        if more:
            notes.append("more image URLs on the page than are listed")
        claim_reviews, review_notes = page_claim_reviews(facts, response.url)
        notes += review_notes
        facts.text = text  # the AI rules read the (possibly cut) visible text
        if truncated:
            # Credits are never read where the AI rules did not read (an ORIGIN_TRACED without
            # the ORIGIN_AI a statement past the cut would give): a cut page's credit rules read
            # the cut visible text, chrome included (M6-16 audit).
            facts.content_text = text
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
            "claim_reviews": claim_reviews,
            "lead_image_urls": page_lead_image_urls(facts, response.url),
            "notes": notes,
        }

    def _pdf(self, response: HttpResponse) -> dict[str, Any]:
        """The item fields of a PDF: its visible text and metadata title. No statement, credit,
        picture or review is read from it, and the only date is the server's `Last-Modified`."""
        sha, url8 = self._names(response)
        body = self._store(f"pages/{sha}-{url8}.pdf", response.content)
        fields: dict[str, Any] = {
            "kind": "page",
            "body": body,
            "sha1_base32": _sha1_base32(response.content),
            "dates": page_dates(PageFacts(), response.headers),
        }
        read = read_pdf(self.run.resolve_inside(body.path), max_chars=MAX_TEXT_CHARS)
        if read is None:
            return fields | {"notes": ["pdf_unreadable"]}
        notes: list[FetchNote] = []
        if read.pages > MAX_PAGES:
            notes.append("pdf_page_limit")
        if read.cut:
            notes.append(TEXT_CUT_NOTE)
        if read.unread_pages:
            notes.append("pdf_letters_unknown")
        elif not read.text:
            notes.append("pdf_no_visible_text")
        title = " ".join(strip_invisible(read.title or "", multiline=True).split())
        return fields | {
            "text": self._store_text(f"pages/{sha}-{url8}.txt", read.text) if read.text else None,
            "text_truncated": read.cut or read.pages > MAX_PAGES,
            "title": bounded_text(title, TITLE_CHARS).text if title else None,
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
        except Image.DecompressionBombError, Image.DecompressionBombWarning:
            return fields | {"notes": ["image over the pixel limit: metadata not read"]}
        except Exception:
            return fields | {"notes": ["image header unreadable: metadata not read"]}
        fields["_size"] = (width, height)  # popped by fetch(): never part of the item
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


Shared = dict[str, tuple[str, dict[str, Any]]]


def _item_order(item: FetchItem) -> tuple[str, str, int, int]:
    return (
        item.requested_url,
        item.candidate.id if item.candidate else "",
        -1 if item.page_image_index is None else item.page_image_index,
        -1 if item.claim_review_index is None else item.claim_review_index,
    )


def fetch_one(fetcher: Fetcher, request: Request, shared: Shared) -> tuple[FetchItem, bool]:
    """`request`'s item, through `shared` (a URL is fetched once per call); True when this
    request fetched it. A page picture under the size floor becomes `too_small` here, on its
    own item only (another request of the same URL keeps its body)."""
    new = request.url not in shared
    if new:
        shared[request.url] = fetcher.fetch(request.url)
    outcome, fields = shared[request.url]
    item = fetcher._item(request, outcome, **fields)
    size = fetcher.sizes.get(request.url)
    if (
        (request.page_image_index is not None or request.named_by is not None)
        and item.outcome == "fetched"
        and item.kind == "image"
        and size is not None
        and (min(size) < MIN_PICTURE_SHORT_PX or max(size) < MIN_PICTURE_LONG_PX)
    ):
        item = item.model_copy(
            update={"outcome": "too_small", "body": None, "sha1_base32": None,
                    "attributions": [], "ai_statements": [], "notes": []}
        )  # fmt: skip
    return item, new


def fetch_all(
    fetcher: Fetcher, requests: list[Request], shared: Shared | None = None
) -> list[FetchItem]:
    """Every request's item, sorted by requested URL and candidate; a URL listed by several
    requests is fetched once."""
    shared = {} if shared is None else shared
    items = [fetch_one(fetcher, request, shared)[0] for request in requests]
    return sorted(items, key=_item_order)


def _skipped(url: str) -> bool:
    return urlsplit(url).path.lower().endswith(SKIPPED_PICTURE_SUFFIXES)


def is_tracker_picture(url: str) -> bool:
    """Whether `url` is an analytics beacon of the closed tracker lists (M5-08, N-5): its last
    path segment is in TRACKER_PATH_NAMES, its host (or a parent domain) is in TRACKER_HOSTS, or
    its host and path prefix are in TRACKER_HOST_PATHS. False says only that the URL is not a
    listed tracker."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    path = parts.path.lower()
    if path.rsplit("/", 1)[-1] in TRACKER_PATH_NAMES:
        return True
    if any(host == h or host.endswith("." + h) for h in TRACKER_HOSTS):
        return True
    return any(host == h and (path == p or path.startswith(p + "/")) for h, p in TRACKER_HOST_PATHS)


def _page_only_pages(
    items: list[FetchItem], requests: list[Request]
) -> list[tuple[CandidateRef, FetchItem]]:
    """The page-only candidates in candidate order, each with its fetched page item."""
    order: list[CandidateRef] = []
    with_image: set[CandidateRef] = set()
    for request in requests:
        if request.candidate is None:
            continue
        if (
            request.image
            or request.found_on is not None
            or request.page_image_index is not None
            or request.named_by is not None
        ):
            with_image.add(request.candidate)
        elif request.candidate not in order:
            order.append(request.candidate)
    pages = {
        item.candidate: item
        for item in items
        if item.candidate is not None
        and item.requested_as == "page"  # B-151: an image URL answering HTML is not the page
        and item.kind == "page"
        and item.outcome == "fetched"
    }
    return [(ref, pages[ref]) for ref in order if ref not in with_image and ref in pages]


def page_picture_plan(
    items: list[FetchItem], requests: list[Request], k: int
) -> list[list[Request]]:
    """One queue of page-picture requests per page-only candidate, in candidate order.

    A candidate is page-only when its first-phase requests hold its page URL and no image URL,
    and its page item is a fetched page (`kind` page, `found_on` null). Its queue is the page's
    `image_urls` without `.svg` and `.ico` paths and listed trackers (`is_tracker_picture`),
    each a request with `found_on` set to the
    page's final URL and `page_image_index` its position in `image_urls`; then (ADR-0028 Q13)
    the pictures the page's ClaimReviews name that `image_urls` does not hold, in review order,
    each with `named_by` `claim_review` and `claim_review_index` the naming review (a picture
    two reviews name, once, for the first), at most `k - 1` of them. The queue holds at most
    `2k` entries: the named pictures keep their slots at its end, the page's own pictures fill
    the rest (a real review page lists a dozen pictures of its own, M6-06).
    """
    if k <= 0:
        return []
    queues: list[list[Request]] = []
    for ref, page in _page_only_pages(items, requests):
        queue = [
            Request(
                url=url,
                candidate=ref,
                found_on=page.final_url,
                page_image_index=index,
                requested_as="image",
            )
            for index, url in enumerate(page.image_urls)
            if not _skipped(url) and not is_tracker_picture(url)
        ]
        named: list[Request] = []
        seen = set(page.image_urls)
        for number, review in enumerate(page.claim_reviews):
            for url in review.image_urls:
                if url in seen or _skipped(url) or is_tracker_picture(url):
                    continue
                seen.add(url)
                named.append(
                    Request(
                        url=url,
                        candidate=ref,
                        found_on=page.final_url,
                        requested_as="image",
                        named_by="claim_review",
                        claim_review_index=number,
                    )
                )
        # ADR-0028 Q13: inside the page's K pictures, after its own (K - 1 at most, so K = 1
        # keeps the page's own picture), with their request slots kept at the queue's end
        named = named[: max(k - 1, 0)]
        queues.append([*queue[: PAGE_PICTURE_REQUESTS_PER_PAGE * k - len(named)], *named])
    return queues


def with_tracker_notes(items: list[FetchItem], requests: list[Request], k: int) -> list[FetchItem]:
    """The items with TRACKER_NOTE on each page-only candidate's page item whose `image_urls`
    hold a listed tracker that `page_picture_plan` left out (a fixed note: no page text)."""
    if k <= 0:
        return items
    noted = {
        id(page)
        for _, page in _page_only_pages(items, requests)
        if any(is_tracker_picture(url) for url in page.image_urls)
    }
    return [
        item.model_copy(update={"notes": [*item.notes, TRACKER_NOTE]})
        if id(item) in noted and TRACKER_NOTE not in item.notes
        else item
        for item in items
    ]


def fetch_page_pictures(
    fetcher: Fetcher, items: list[FetchItem], requests: list[Request], k: int, shared: Shared
) -> tuple[list[FetchItem], list[FetchItem]]:
    """The second phase (ADR-0020 section 1): page-picture items in rounds, one entry per queue
    per round; and the first-phase items with the budget note on pages whose queue still held
    entries when the call's budget ran out. A page keeps at most `k` pictures: once it has
    `k` minus the number of pictures its ClaimReviews name, its remaining own pictures are
    skipped and only the named ones are still requested (ADR-0028 Q13), within the page's `2k`
    requests and the call's limits."""
    queues = page_picture_plan(items, requests, k)
    items = with_tracker_notes(items, requests, k)
    positions = [0] * len(queues)
    kept = [0] * len(queues)
    reserved = [sum(1 for r in queue if r.named_by is not None) for queue in queues]
    active = [i for i, queue in enumerate(queues) if queue]
    pictures: list[FetchItem] = []
    downloaded = 0
    spent = False
    while active and not spent:
        for i in list(active):
            if len(pictures) >= MAX_PAGE_PICTURE_REQUESTS or downloaded >= MAX_PAGE_PICTURE_BYTES:
                spent = True
                break
            request = queues[i][positions[i]]
            positions[i] += 1
            item, new = fetch_one(fetcher, request, shared)
            if new:
                downloaded += fetcher.downloaded.get(request.url, 0)
            pictures.append(item)
            if item.outcome == "fetched" and item.kind == "image":
                kept[i] += 1
            if kept[i] >= k:
                active.remove(i)
                continue
            # the own pictures' share is spent: only those the page's ClaimReviews name remain
            if kept[i] >= k - reserved[i]:
                while positions[i] < len(queues[i]) and queues[i][positions[i]].named_by is None:
                    positions[i] += 1
            if positions[i] >= len(queues[i]):
                active.remove(i)
    starved = {queues[i][0].candidate for i in active} if spent else set()
    if starved:
        items = [
            item.model_copy(update={"notes": [*item.notes, BUDGET_NOTE]})
            if item.candidate in starved and item.kind == "page" and item.found_on is None
            and item.page_image_index is None and BUDGET_NOTE not in item.notes
            else item
            for item in items
        ]  # fmt: skip
    return pictures, items


# --- Inputs ----------------------------------------------------------------------------------


def review_requests(path: Path, sha: str) -> list[Request]:
    """The review pages of the reviews of an `irr.factcheck/1` record (M5-03): each a page-only
    candidate `K<n>` in the record's order, so its page pictures are fetched (ADR-0020). Not an
    engine's candidate: a review picture gets its page's origin only when the page lists it
    (`page_origin_basis` `listed` or `same_domain`)."""
    doc = read_envelope(path, FactcheckResult)
    return [
        Request(
            url=review.url,
            candidate=CandidateRef(revsearch_sha256=sha, id=f"K{number}"),
            requested_as="page",
            engine=False,
        )
        for number, review in enumerate(doc.result.reviews, start=1)
    ]


def search_requests(path: Path, sha: str) -> list[Request]:
    """The pages of the candidates `S<n>` of an `irr.search/1` record (M9-07), in the record's
    order. They are addresses the agent recorded, never an engine's candidates."""
    doc = read_envelope(path, SearchResult)
    return [
        Request(
            url=candidate.url,
            candidate=CandidateRef(revsearch_sha256=sha, id=candidate.id),
            requested_as="page",
            engine=False,
        )
        for candidate in doc.result.candidates
    ]


def candidate_requests(run: RunDir, rel: str, top: int) -> tuple[list[Request], InputRef]:
    """The requests of the first `top` candidates of the record at `rel`
    (`candidate_groups`)."""
    groups, ref = candidate_groups(run, rel)
    return [request for group in groups[:top] for request in group], ref


def _call_urls(groups: list[list[Request]]) -> int:
    """How many URLs a call for these candidates counts against MAX_URLS (`run_fetch`)."""
    return len({redact_url(request.url) for group in groups for request in group})


def left_out(groups: list[list[Request]], top: int) -> str | None:
    """The warning for the candidates after the first `top`, or None when none is left out.

    A candidate with the same page and picture as an earlier one (an index reports a page once per
    claim it reviews) is counted once, at its first row. One that pairs addresses fetched for
    others is counted: it can give its picture a page (`page_origin_basis`), or a page alone its
    page pictures. The `--top` named is the smallest that leaves none out: the number of
    candidates, or more when repeated rows come before the last new one. A call takes at most
    MAX_URLS URLs: when that `--top` would be refused, the largest that is not is named, if it
    fetches more than this call.
    """
    first: dict[tuple[tuple[str, bool], ...], int] = {}
    for row, group in enumerate(groups, start=1):
        if group:
            first.setdefault(tuple((r.url, r.image) for r in group), row)
    missing = [row for row in first.values() if row > top]
    if not missing:
        return None
    told = f"{len(missing)} of {len(first)} candidates not fetched (--top {top}): "
    fits = [row for row in missing if row <= MAX_URLS and _call_urls(groups[:row]) <= MAX_URLS]
    if len(fits) == len(missing):
        return f"{told}run again with --top {fits[-1]}"
    limit = f"a call takes at most {MAX_URLS} URLs; "
    if fits:
        return f"{told}{limit}run again with --top {fits[-1]} and fetch the rest with --url"
    return f"{told}{limit}fetch the rest with --url"


def candidate_groups(run: RunDir, rel: str) -> tuple[list[list[Request]], InputRef]:
    """Every candidate's requests, in the record's order: the page and image URLs of a recorded
    revsearch output's candidates by rank (none for a candidate without either), the review pages
    of a recorded factcheck output (`review_requests`), or the result pages of a recorded search
    output (`search_requests`)."""
    path = run.resolve_inside(rel)
    if not path.is_file():
        raise BadInputError(f"candidates file not found: {rel}")
    sha = sha256_file(path)
    rel = run.relative(path)
    if recorded_output(run, rel, sha, FACTCHECK_SCHEMA) is not None:
        return [[r] for r in review_requests(path, sha)], InputRef(path=rel, sha256=sha)
    if recorded_output(run, rel, sha, SEARCH_SCHEMA) is not None:
        found = search_requests(path, sha)
        if not found:
            raise BadInputError(
                f"{rel} holds no candidates: it is a record of search links",
                hint="record result pages with search.py import",
            )
        return [[r] for r in found], InputRef(path=rel, sha256=sha)
    if recorded_output(run, rel, sha, REVSEARCH_SCHEMA) is None:
        raise BadInputError(
            f"not a recorded {REVSEARCH_SCHEMA}, {FACTCHECK_SCHEMA} or {SEARCH_SCHEMA} output of "
            f"this run: {rel}",
            hint="pass a file written by revsearch.py, browsersearch.py, factcheck.py or "
            "search.py in this run",
        )
    doc = read_envelope(path, RevsearchResult)
    engine = from_engine(doc)
    groups: list[list[Request]] = []
    for candidate in sorted(doc.result.candidates, key=lambda c: c.rank):
        requests: list[Request] = []
        ref = CandidateRef(revsearch_sha256=sha, id=candidate.id)
        if candidate.page_url:
            requests.append(
                Request(url=candidate.page_url, candidate=ref, requested_as="page", engine=engine)
            )
        if candidate.image_url:
            requests.append(
                Request(
                    url=candidate.image_url,
                    candidate=ref,
                    found_on=candidate.page_url,
                    image=True,
                    requested_as="image",
                    engine=engine,
                )
            )
        groups.append(requests)
    return groups, InputRef(path=rel, sha256=sha)


def from_engine(doc: Envelope[RevsearchResult]) -> bool:
    """Whether a revsearch record's candidates come from a search engine (ADR-0023 section
    2.1): API mode, or browser mode from a live search (a browser ran and no `--from-page`). A
    record parsed from a saved page, which any file in the run can feed, counts as an import."""
    result = doc.result
    if result.mode == "api":
        return True
    return (
        result.mode == "browser"
        and result.browser is not None
        and result.browser.browser is not None
        and doc.params.get("from_page") is None
    )


def page_origin_bases(items: list[FetchItem], requests: list[Request]) -> list[FetchItem]:
    """`items` with `page_origin_basis` on each fetched image item of a candidate whose page was
    fetched (ADR-0023 section 2.1, B-096), checked in order: `engine`, `listed` (the page's
    `image_urls` holds the picture's requested or final URL), `same_domain` (the picture's final
    URL has the page's registrable domain); null when none applies."""
    engines = {r.candidate for r in requests if r.candidate is not None and r.engine}
    pages = {
        item.candidate: item
        for item in items
        if item.candidate is not None
        and item.requested_as == "page"
        and item.kind == "page"
        and item.outcome == "fetched"
        and item.final_url is not None
    }
    out: list[FetchItem] = []
    for item in items:
        page = pages.get(item.candidate) if item.candidate is not None else None
        basis: PageOriginBasis | None = None
        if page is not None and item.kind == "image" and item.requested_as == "image":
            listed = {item.requested_url, item.final_url} & set(page.image_urls)
            if item.claim_review_index is not None and item.claim_review_index < len(
                page.claim_reviews
            ):  # ADR-0028 Q13: the page's own markup names the picture
                named = page.claim_reviews[item.claim_review_index].image_urls
                listed |= {item.requested_url, item.final_url} & set(named)
            if item.candidate in engines:
                basis = "engine"
            elif listed:
                basis = "listed"
            elif (host := domain_origin(item.final_url)) is not None and host == domain_origin(
                page.final_url
            ):
                basis = "same_domain"
        out.append(item.model_copy(update={"page_origin_basis": basis}) if basis else item)
    return out


def make_client(run: RunDir, offline: bool) -> HttpClient:
    """The HTTP client for one call: cache next to the run (`.irr-cache/`), no body over the
    image limit."""
    cache = run.path.parent / ".irr-cache"
    return HttpClient(cache, offline=offline or None, max_bytes=MAX_IMAGE_BYTES)


def fetch_out_path(run: RunDir, out: str | None, sha8: str) -> Path:
    """Where this call writes its envelope; a recorded `irr.fetch/1` output is never replaced
    (ADR-0023 section 3.1 as amended in M4-13). A retry with the same URL list would otherwise
    overwrite the earlier output, and an older copy fetched then (now answering 404, say) would
    drop out of every timeline while its picture stays in the run.

    Default: `pages/fetch-<sha8>.json`, else the first of `pages/fetch-<sha8>-2.json`, `-3`, ...
    that is neither a file nor a path in the output ledger. An `--out` naming a path the ledger
    records as an `irr.fetch/1` output (existing or deleted) is refused (RefusedError, exit 4).
    """
    latest = latest_records(run)
    if out is not None:
        path = run.output_path(out)
        record = latest.get(run.relative(path))
        if record is not None and record.schema_ == FETCH_SCHEMA:
            raise RefusedError(
                f"refusing to replace the recorded fetch output {run.relative(path)}",
                hint="write it to a new --out path, or leave --out out for a fresh default name",
            )
        return path
    number = 1
    while True:
        name = DEFAULT_OUT.format(sha8=sha8)
        if number > 1:
            name = name.removesuffix(".json") + f"-{number}.json"
        path = run.output_path(name)
        if not path.exists() and run.relative(path) not in latest:
            return path
        number += 1


def run_fetch(
    run: RunDir,
    requests: list[Request],
    *,
    client: HttpClient,
    inputs: list[InputRef],
    params: dict[str, Any],
    out: str | None,
    throttle: Throttle | None = None,
    page_pictures: int | None = None,
    warnings: Sequence[str] = (),
) -> tuple[Envelope[FetchResult], Path]:
    """Fetch `requests` and write the `irr.fetch/1` envelope (default `--out` by URL list).

    `page_pictures` is K of ADR-0020 for a `--candidates` call (None: no second phase, as for
    `--url`); its value is part of the default output name. `warnings` go into the envelope.
    """
    if not requests:
        raise BadInputError(
            "nothing to fetch: no --url given and no candidate has a URL (a factcheck record "
            "of `links` mode lists no reviews)"
        )
    urls = sorted({redact_url(r.url) for r in requests})
    if len(urls) > MAX_URLS:
        raise BadInputError(f"at most {MAX_URLS} URLs per call, got {len(urls)}")
    lines = [*urls, *([f"page-pictures={page_pictures}"] if page_pictures is not None else [])]
    sha8 = sha256_bytes("\n".join(lines).encode("utf-8"))[:8]
    out_path = fetch_out_path(run, out, sha8)
    ai_rules, credit_rules, rules_sha = load_rules()
    fetcher = Fetcher(
        run=run,
        client=client,
        throttle=throttle or Throttle(enabled=not client.offline),
        ai_rules=ai_rules,
        credit_rules=credit_rules,
        exiftool=shutil.which("exiftool"),
        pdfs=is_claims_run(run),
    )
    shared: Shared = {}
    items = fetch_all(fetcher, requests, shared)
    unique_urls = len({r.url for r in requests})
    if client.offline and fetcher.offline_misses == unique_urls:
        raise UnavailableError(
            "offline: no recorded response for any requested URL",
            hint="record them on a machine with network access or unset IRR_OFFLINE",
        )
    if page_pictures:
        pictures, items = fetch_page_pictures(fetcher, items, requests, page_pictures, shared)
        items = sorted([*items, *pictures], key=_item_order)
    items = page_origin_bases(items, requests)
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
        warnings=list(warnings),
        result=result,
    )
    run.write_output(out_path, doc)
    return doc, out_path


# --- CLI -------------------------------------------------------------------------------------


PDF_TOLD: dict[FetchNote, str] = {
    "pdf_page_limit": f"first {MAX_PAGES} pages only",
    "pdf_no_visible_text": "no visible text (a scan?)",
    "pdf_unreadable": "PDF not readable",
}
# `pdf_letters_unknown`, without and with text left:
LETTERS_TOLD = "letters not readable (its fonts do not name them)"
PAGES_LEFT_OUT_TOLD = "some pages left out: letters not readable"


ROBOTS_UNREAD_TOLD = "robots.txt could not be read: page not requested"


def page_gave(item: FetchItem) -> str:
    """What an item's summary line adds. For a fetched page: the path of its visible text, as
    `board.py evidence add --file` takes it, its number of ClaimReviews, and why a PDF gave no text
    or not all of it (nothing for a web page without visible text: a page of pictures, or one a
    script would fill). For a page not requested because `robots.txt` could not be read: that
    reason. Empty for any other item."""
    if item.outcome == "robots_unreadable":
        return f" {ROBOTS_UNREAD_TOLD}"
    if item.outcome != "fetched" or item.kind != "page":
        return ""
    gave = [f"text {item.text.path}"] if item.text is not None and item.text.bytes else []
    gave += [told for note, told in PDF_TOLD.items() if note in item.notes]
    if "pdf_letters_unknown" in item.notes:
        gave.append(LETTERS_TOLD if item.text is None else PAGES_LEFT_OUT_TOLD)
    if count := len(item.claim_reviews):
        gave.append(f"{count} review{'s' if count > 1 else ''}")
    return f" {', '.join(gave)}" if gave else ""


def summary_lines(doc: Envelope[FetchResult], record: str) -> list[str]:
    """The summary of the record at run-relative `record`."""
    counts: dict[str, int] = {}
    for item in doc.result.items:
        counts[item.outcome] = counts.get(item.outcome, 0) + 1
    lines = [
        f"items: {len(doc.result.items)} ("
        + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        + ")",
        *doc.warnings,
    ]
    for item in doc.result.items[:15]:
        kind = item.kind or "-"
        url = item.final_url or item.requested_url
        lines.append(f"{item.outcome:<17} {kind:<5} {url}{page_gave(item)}")
    if len(doc.result.items) > 15:
        lines.append(f"... {len(doc.result.items) - 15} more items in {record}")
    pictures = [
        i for i in doc.result.items if i.page_image_index is not None or i.named_by is not None
    ]
    pages = {i.candidate for i in pictures} | {
        i.candidate for i in doc.result.items if BUDGET_NOTE in i.notes
    }
    if pages:
        fetched = sum(1 for i in pictures if i.outcome == "fetched" and i.kind == "image")
        small = sum(1 for i in pictures if i.outcome == "too_small")
        lines.append(
            f"page pictures: {fetched} fetched, {small} too small, "
            f"{len(pictures) - fetched - small} not fetched, for {len(pages)} page-only candidates"
        )
        named = sum(1 for i in pictures if i.named_by is not None)
        if named:
            lines.append(f"of them named only by a page's ClaimReview markup: {named}")
    lines.append("note: pages state things; fetching does not check them (text is untrusted)")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fetch.py",
        description=(
            "Fetch web pages and images into the run (robots.txt obeyed, one request per second "
            "per host, private addresses refused, size limits) and record what each states: "
            "for a page its visible text (.txt, the file read evidence quotes), dates, credits "
            "and AI statements, and the ClaimReview markup and lead pictures it states; for a PDF, "
            "in a claims run only, its visible text and title; for an "
            "image its SHA-1 and the credits and AI declarations of "
            "its metadata. Pass URLs with --url or the top candidates of a revsearch output."
        ),
        epilog=(
            "A fetched page states things; nothing here checks them: the final URL names where "
            "this copy came from, not who made the picture; a date is what the page claims; a "
            "rule match is text that is there, not its meaning. An item that was not fetched is "
            "not evidence that the page does not exist. A page picture is a picture the page "
            "names; it says this page carries the file, not that it is the picture the engine "
            "matched. A picture named only by a page's ClaimReview markup (named_by "
            "claim_review) is one the page may not show: the markup names the file, which says "
            "nothing about whether the review is about the subject. A PDF without visible "
            "text is often a scan, whose words are not read; letters that its fonts do not name "
            "are stored as U+FFFD, and a page made mostly of them is left out. Exit codes: 2 bad "
            "arguments, --page-pictures outside 0-8, or a "
            "candidates file that is not a recorded irr.revsearch/1, irr.factcheck/1 or "
            "irr.search/1 output, or is a search record of links only; 3 "
            "offline with no "
            "recorded response for any URL; 4 an --out path outside the rules or naming a "
            "recorded fetch output (a recorded fetch output is never replaced: a repeated call "
            "writes pages/fetch-<sha8>-2.json, -3, ...)."
        ),
    )
    add_run_arguments(parser, out_default=None)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--url", action="append", metavar="URL", help="URL to fetch (repeatable)")
    source.add_argument(
        "--candidates",
        metavar="PATH",
        help="an irr.revsearch/1 output of this run, an irr.factcheck/1 output (its reviews) or "
        "an irr.search/1 output (its result pages, without page pictures)",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=DEFAULT_TOP,
        help=f"candidates to fetch, by rank (default {DEFAULT_TOP}, at most {MAX_URLS}); the "
        "summary and the record's warnings say how many were left out",
    )
    parser.add_argument(
        "--page-pictures",
        type=int,
        default=DEFAULT_PAGE_PICTURES,
        metavar="K",
        help=(
            "--candidates: for a candidate with a page and no picture, fetch up to K of the "
            "pictures its page names, those its ClaimReview markup names last (default "
            f"{DEFAULT_PAGE_PICTURES}, 0 to "
            f"{MAX_PAGE_PICTURES}; 0 turns this off)"
        ),
    )
    parser.add_argument("--offline", action="store_true", help="replay recorded responses only")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    if not 1 <= args.top <= MAX_URLS:
        raise BadInputError(f"--top must be 1 to {MAX_URLS}, got {args.top}")
    if args.candidates and not 0 <= args.page_pictures <= MAX_PAGE_PICTURES:
        raise BadInputError(
            f"--page-pictures must be 0 to {MAX_PAGE_PICTURES}, got {args.page_pictures}"
        )
    page_pictures: int | None = None
    inputs: list[InputRef] = []
    params: dict[str, Any] = {}
    warnings: list[str] = []
    if args.candidates:
        groups, ref = candidate_groups(run, args.candidates)
        requests = [request for group in groups[: args.top] for request in group]
        if (warning := left_out(groups, args.top)) is not None:
            warnings.append(warning)
        inputs.append(ref)
        # A text search's pages are read for their words: no page pictures (M9-07).
        searched = recorded_output(run, ref.path, ref.sha256, SEARCH_SCHEMA) is not None
        page_pictures = 0 if searched else args.page_pictures
        params = {"candidates": ref.path, "top": args.top, "page_pictures": page_pictures}
    else:
        requests = [Request(url=url) for url in args.url]
        params = {"urls": sorted(redact_url(url) for url in args.url)}
    with make_client(run, args.offline) as client:
        doc, path = run_fetch(
            run,
            requests,
            client=client,
            inputs=inputs,
            params=params,
            out=args.out,
            page_pictures=page_pictures,
            warnings=warnings,
        )
    print_summary(summary_lines(doc, run.relative(path)), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
