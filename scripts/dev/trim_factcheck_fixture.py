"""Trim recorded fact-check answers into committable fixtures, and check fixtures for leaks
(M5-09, for the recordings M5-10 commits).

Usage (from the repository root):
    uv run python scripts/dev/trim_factcheck_fixture.py page ENTRY.json --out DIR
    uv run python scripts/dev/trim_factcheck_fixture.py api ENTRY.json --out DIR
    uv run python scripts/dev/trim_factcheck_fixture.py check PATH [PATH ...]
    uv run python scripts/dev/trim_factcheck_fixture.py scan-key PATH [PATH ...]

- `page`: a recorded review page (an HTTP cache entry, `<key>.json` + `<key>.body`,
  `tests/fixtures/http/README.md`) rebuilt from an allowlist (`PAGE_METAS`, `JSONLD_KEYS` and
  the node rules below) into a new pair in DIR: the `<head>` values the fact-check code reads,
  the JSON-LD reduced to the keys it reads, and the pictures the page names as bare `<img src>`
  elements. Every person becomes `{"@type": "Person", "name": "Person <n>"}`, every link on a
  social platform or post host (`SOCIAL_HOSTS`) `https://example.invalid/post/<n>`, except the
  `sameAs` profiles of the page's publisher organisation. Analytics beacons (`fetch.py`'s
  tracker lists) and inline `data:` pictures are dropped.
- `api`: the same for a Fact Check Tools API answer: the documented fields only, each
  `claimant` as `Claimant <n>`. The claim `text` and review `title` are kept (the code reads
  them): they are free text, so the person committing the fixture reads them.
- Both keep the stored headers `content-type` and `date` only, recompute `bytes` and `sha256`,
  and, when the entry's URL loses a tracking parameter (`TRACKING_PARAMS`), its `key` and file
  name. The output depends only on the input bytes; a second run gives the same bytes.
- `check`: the privacy checks (`check_fixture`) over files and folders. `tests/
  test_factcheck_fixture_privacy.py` runs the same code over every committed fact-check fixture.
- `scan-key`: whether the value of `IRR_FACTCHECK_API_KEY` occurs in any of the files (yes or
  no). It exits 2 without scanning when the variable is unset, empty or `proxy`, so a "no"
  always comes from a real scan. Run it in the maintainer's own terminal, never in a session
  that an assistant can read (M5-10).

Every command refuses to write when a check fails on its output (exit 1). Reports name the
kind, count, file and the location (a JSON path of known key names, an element or a line) of
each replacement, drop or finding, and never a removed or matched value.

A developer aid: nothing in `skills/` imports it. Passing its checks does not mean a fixture is
free of personal data: free text (claims, titles, headlines) is read by eye before a commit.
"""

import argparse
import contextlib
import getpass
import html
import json
import os
import re
import subprocess
import sys
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit, urlunsplit

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "skills" / "is-it-really-real" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from fetch import (  # noqa: E402 - needs the sys.path insert
    TRACKER_HOST_PATHS,
    TRACKER_HOSTS,
    TRACKER_PATH_NAMES,
    is_tracker_picture,
)
from irr_common.hashing import sha256_bytes  # noqa: E402 - needs the sys.path insert
from irr_common.http import SECRET_PARAMS, cache_key  # noqa: E402 - needs the sys.path insert
from irr_common.jsonio import canonical_dumps  # noqa: E402 - needs the sys.path insert
from irr_common.media import sniff_media_type  # noqa: E402 - needs the sys.path insert
from irr_common.origin import (  # noqa: E402 - needs the sys.path insert
    archived_url,
    host_domain,
)
from irr_common.visible_text import parse_page  # noqa: E402 - needs the sys.path insert

__all__ = [
    "SOCIAL_HOSTS",
    "TRACKER_HOSTS",
    "TRACKER_HOST_PATHS",
    "TRACKER_PATH_NAMES",
    "Finding",
    "check_fixture",
    "main",
    "trim_api",
    "trim_page",
]

Json = Any
KEY_ENV = "IRR_FACTCHECK_API_KEY"
ENTRY_FORMAT = "irr.http-entry/1"

# --- The closed lists ---------------------------------------------------------------------------

# Social platforms and post hosts, and any subdomain of them (deliverable 4).
SOCIAL_HOSTS = frozenset(
    {
        "twitter.com", "x.com", "t.co", "facebook.com", "fb.com", "fb.watch", "instagram.com",
        "threads.net", "tiktok.com", "youtube.com", "youtu.be",
        "t.me", "telegram.me", "wa.me", "whatsapp.com", "vk.com", "ok.ru", "reddit.com",
        "linkedin.com", "pinterest.com", "snapchat.com", "bsky.app", "weibo.com",
        "truthsocial.com",
    }
)  # fmt: skip
# `<meta>` names or properties a trimmed page keeps (and every `og:image:*`).
PAGE_METAS = frozenset(
    {
        "description", "og:title", "og:description", "og:url", "og:type", "og:site_name",
        "og:image", "twitter:card", "twitter:title", "twitter:description", "twitter:image",
    }
)  # fmt: skip
# JSON-LD keys a node keeps; the keys below have their own rules.
JSONLD_KEYS = frozenset(
    {
        "@context", "@type", "@graph", "url", "name", "headline", "datePublished",
        "dateModified", "claimReviewed", "reviewRating", "itemReviewed", "author", "publisher",
        "image",
    }
)  # fmt: skip
RATING_KEYS = ("@type", "ratingValue", "bestRating", "worstRating", "alternateName", "name")
ITEM_REVIEWED_KEYS = ("@type", "datePublished", "appearance", "author")
ORGANIZATION_KEYS = ("@context", "@type", "name", "url", "logo", "sameAs")
IMAGE_OBJECT_KEYS = ("@type", "url", "contentUrl", "width", "height")
APPEARANCE_KEYS = ("@type", "url", "contentUrl")
PERSON_ROLES = frozenset({"author", "editor", "creator"})
# Further keys whose value names a person; never kept, and the check reads them as roles.
OTHER_PERSON_ROLES = frozenset(
    {"contributor", "reviewedBy", "accountablePerson", "copyrightHolder", "translator",
     "sponsor", "funder", "producer", "provider", "illustrator", "character", "actor",
     "director", "maintainer", "sdPublisher"}
)  # fmt: skip
UNTYPED_KEYS = frozenset({"@context", "@graph"})
# The Fact Check Tools API's documented fields (discovery document v1alpha1).
API_TOP_KEYS = ("claims", "results", "nextPageToken", "error")
API_CLAIM_KEYS = ("text", "claimant", "claimDate", "claimReview")
API_REVIEW_KEYS = ("publisher", "url", "title", "reviewDate", "textualRating", "languageCode")
API_PUBLISHER_KEYS = ("name", "site")
API_ERROR_KEYS = ("code", "message", "status", "details")
API_DETAIL_KEYS = ("@type", "reason", "domain", "metadata")
API_METADATA_KEYS = ("service",)
ENTRY_KEYS = frozenset(
    {"format", "key", "method", "request_url", "url", "status", "headers", "bytes", "sha256",
     "recorded_at", "redirects"}
)  # fmt: skip
KEPT_HEADERS = ("content-type", "date")
BODY_TYPES = ("text/html", "application/json")
TRACKING_PARAMS = frozenset({"fbclid", "gclid", "igshid", "mc_cid", "mc_eid", "_ga", "_gl"})
# A key name whose value is a secret, compared without case, `-` and `_` (`apiKey`, `api_key`,
# `x-api-key`, `youtubeApiKey`, `accessToken`, `clientSecret`, `password` ...).
SECRET_KEY_ENDINGS = ("apikey", "token", "secret", "password", "passwd")
SECRET_KEYS_EXEMPT = frozenset({"nextpagetoken", "pagetoken"})  # the API's documented paging
GENERIC_NAMES = frozenset(
    {"user", "admin", "administrator", "root", "runner", "ubuntu", "vscode", "codespace",
     "guest", "dev", "test"}
)  # fmt: skip
# Every key name a report may print in a location; others are printed as `?` (a key name is
# the page's text).
KNOWN_KEYS = (
    JSONLD_KEYS | ENTRY_KEYS | set(RATING_KEYS) | set(ITEM_REVIEWED_KEYS) | set(ORGANIZATION_KEYS)
    | set(IMAGE_OBJECT_KEYS) | set(API_TOP_KEYS) | set(API_CLAIM_KEYS) | set(API_REVIEW_KEYS)
    | set(API_PUBLISHER_KEYS) | set(API_ERROR_KEYS) | set(API_DETAIL_KEYS) | PERSON_ROLES
    | {"appearance", "claim", "contentUrl", "organizations", "organization_owner", "website",
       "languages", "signatory_status", "articleBody", "comment", "@id", "description",
       "keywords", "reviewBody", "metadata"}
)  # fmt: skip

PERSON_NAME_RE = re.compile(r"Person [0-9]+")
CLAIMANT_NAME_RE = re.compile(r"Claimant [0-9]+")
POST_PLACEHOLDER = "https://example.invalid/post/{n}"
POST_PLACEHOLDER_RE = re.compile(r"https://example\.invalid/post/[0-9]+")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.([A-Za-z]{2,})")
FILE_SUFFIXES = frozenset({"png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "ico", "bmp"})
GOOGLE_KEY_RE = re.compile(r"AIza[0-9A-Za-z_-]{35}")
BASE64_RUN_RE = re.compile(r"[A-Za-z0-9+/_-]{32,}={0,2}")
# `key` as a word or a name part (`key`, `api_key`, `apiKey`, `KEY`), not inside another word
# (`turkey`, `hockey`, `keynote`, `keywords`).
KEY_WORD_RE = re.compile(
    r"(?<![A-Za-z])[Kk]ey(?![a-z])|(?<=[a-z0-9])Key(?![a-z])|KEY"
    r"|(?i:(?:api|site|access|secret|private|public|client|app|license|subscription|auth)key)"
)
KEY_NEAR_CHARS = 40
HEX_RE = re.compile(r"[0-9a-fA-F]+")
PROJECT_RE = re.compile(r"projects/[0-9]{5,}|project (?:number )?[0-9]{6,}", re.I)
INLINE_CONFIG = ("__NEXT_DATA__", "firebaseConfig", "window.__")
TRACKING_CALLS = ("gtag(", "fbq(")
TRACKING_ID_RES = (
    re.compile(r"(?<![A-Za-z0-9])UA-[0-9]{4,10}-[0-9]{1,4}(?![0-9])"),
    re.compile(r"(?<![A-Za-z0-9-])G-[A-Z0-9]{10}(?![A-Za-z0-9])"),
    re.compile(r"(?<![A-Za-z0-9-])GTM-[A-Z0-9]{4,10}(?![A-Za-z0-9])"),
    re.compile(r"ca-pub-[0-9]{6,}"),
)
LOCAL_PATH_RE = re.compile(r"[A-Za-z]:[\\/]{1,2}Users[\\/]|(?<![\w.:/%-])/(?:home|Users)/", re.I)
# A query parameter in any URL, relative ones included: `key=` with any value, the other
# secret names (`irr_common.http.SECRET_PARAMS`) with a value other than REDACTED.
QUERY_KEY_RE = re.compile(r"[?&;]key=", re.I)
QUERY_SECRET_RE = re.compile(
    r"[?&;](?:"
    + "|".join(sorted(p for p in SECRET_PARAMS if p != "key"))
    + r")=(?!REDACTED)[^&\s\"'<>]",
    re.I,
)
URL_RE = re.compile(r"""(?:https?:)?//[^\s"'<>()\\]+""", re.I)
SCRIPT_RE = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
TYPE_ATTR_RE = re.compile(r"""(?<![\w-])type\s*=\s*["']?([^"'\s>]+)""", re.I)
UNICODE_ESCAPE_RE = re.compile(r"\\u([0-9a-fA-F]{4})")
INLINE_MEDIA_RE = re.compile(r"data:(?:image|video|audio)/", re.I)
TRACKER_NAME_RE = re.compile(
    r"(?<![\w.-])(?:" + "|".join(re.escape(n) for n in sorted(TRACKER_PATH_NAMES)) + r")(?![\w-])",
    re.I,
)
BODY_KEY_RE = re.compile(r"""["'](articleBody|comment)["']\s*:""")
RAW_PERSON_RE = re.compile(r""""@type"\s*:\s*\[?\s*"[^"]*person"|"person"\s*\]""", re.I)
# `<meta>` names that name a person or an account (never kept; the check refuses them).
PERSON_METAS = frozenset(
    {"author", "article:author", "book:author", "twitter:creator", "twitter:creator:id",
     "twitter:site:id", "dc.creator", "parsely-author", "sailthru.author"}
)  # fmt: skip


# --- Findings -----------------------------------------------------------------------------------


@dataclass(frozen=True, order=True)
class Finding:
    """One leak the privacy check found: its kind, the file and where in it (a JSON path of
    known key names, an element or a line). It never holds the matched value."""

    kind: str
    file: str
    location: str


class CheckError(Exception):
    """The output of a trim fails a check, or the input is not what the command reads."""


ELEMENT_RE = re.compile(r"<(?:script [0-9]+|img|link|meta)>")


def _pointer(path: Sequence[str | int]) -> str:
    """`path` as a JSON path; a key name that is not a known schema key (it is the page's text)
    is printed as `?`."""
    parts = [
        str(p) if isinstance(p, int) or p in KNOWN_KEYS or ELEMENT_RE.fullmatch(p) else "?"
        for p in path
    ]
    return "/" + "/".join(parts)


TYPE_SPLIT_RE = re.compile(r"[/:#]")


def _type_name(value: object) -> str | None:
    """A `@type` value as its bare lowercase name: the last segment of an IRI or prefixed name
    (`http://schema.org/Person`, `schema.org/Person/`, `schema:Person`, `foaf:Person`,
    `http://xmlns.com/foaf/0.1/Person` and `person` all give `person`); an object's `@id` is
    read too."""
    if isinstance(value, dict):
        value = value.get("@id")
    if not isinstance(value, str):
        return None
    return TYPE_SPLIT_RE.split(value.strip().rstrip("/#"))[-1].lower() or None


def _types(node: dict[str, Any]) -> list[str]:
    kind = node.get("@type")
    values = kind if isinstance(kind, list) else [kind]
    return [t for t in (_type_name(v) for v in values) if t is not None]


def _odd_type(node: dict[str, Any]) -> bool:
    """Whether `@type` is there but not text (or a list of text)."""
    kind = node.get("@type")
    if kind is None or isinstance(kind, str):
        return False
    return not (isinstance(kind, list) and all(isinstance(k, str) for k in kind))


def _is_person(node: dict[str, Any]) -> bool:
    return "person" in _types(node)


def _is_organization(node: dict[str, Any]) -> bool:
    return any(k.endswith("organization") for k in _types(node))


def _host(url: str) -> str:
    text = url.strip()
    if text.startswith("//"):
        text = "http:" + text
    elif "://" not in text:
        text = "http://" + text
    try:
        return (urlsplit(text).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""


def _on(host: str, hosts: Iterable[str]) -> bool:
    return any(host == h or host.endswith("." + h) for h in hosts)


def _bare(host: str) -> str:
    return host.removeprefix("www.")


def is_social_url(url: str) -> bool:
    """Whether `url` is on a social platform or post host (`SOCIAL_HOSTS`, subdomains
    included), directly or as a web-archive capture of one (`origin.archived_url`)."""
    if _on(_host(url), SOCIAL_HOSTS):
        return True
    inner = archived_url(url) if "://" in url else None
    return inner is not None and _on(_host(inner), SOCIAL_HOSTS)


def _decoded(text: str) -> str:
    """`text` with JSON, HTML and percent escapes undone (twice), for the text scans."""
    out = text.replace("\\/", "/")
    out = UNICODE_ESCAPE_RE.sub(lambda m: chr(int(m.group(1), 16)), out)
    for _ in range(2):
        out = unquote(html.unescape(out))
    return out


SOCIAL_BARE_RE = re.compile(
    r"(?<![\w.@-])(?:[\w-]+\.)*(?:"
    + "|".join(re.escape(h) for h in sorted(SOCIAL_HOSTS))
    + r")/[^\s\"'<>]",
    re.I,
)


def _social_urls_in(text: str) -> int:
    """How many links on a social host `text` holds: each `//` counted (a link inside a link,
    a percent-encoded one included), and each host written without a scheme (`x.com/a`)."""
    decoded = _decoded(text)
    count = 0
    for match in re.finditer(r"//", decoded):
        rest = URL_RE.match(decoded, match.start())
        if rest is not None and is_social_url("https:" + rest.group(0)):
            count += 1
    return count + sum(1 for _ in SOCIAL_BARE_RE.finditer(decoded))


def _is_social_string(value: str) -> bool:
    """Whether a kept string is a link on a social host (with or without a scheme)."""
    text = value.strip()
    if not text or any(ch.isspace() for ch in text) or POST_PLACEHOLDER_RE.fullmatch(text):
        return False
    return is_social_url(text) or _social_urls_in(text) > 0


# --- The publisher ------------------------------------------------------------------------------


@dataclass
class Publisher:
    """Who published the page: its host and the names its own organisation nodes give."""

    host: str = ""
    names: set[str] = field(default_factory=set)

    def owns(self, url: object) -> bool:
        """Whether `url`'s host is the page's host (`www.` aside), or one of the two is a
        subdomain of the other and the shorter one is a registrable domain itself
        (`origin.host_domain`): `afp.com` owns `factuel.afp.com`; a public suffix (`co.uk`) or
        a sibling on a shared portal (`jane.sapo.pt` for `poligrafo.sapo.pt`) does not."""
        if not isinstance(url, str) or not self.host:
            return False
        host = _bare(_host(url))
        if not host:
            return False
        if host == self.host:
            return True
        short, long = sorted((host, self.host), key=len)
        return long.endswith("." + short) and host_domain(f"https://{short}/") == short

    def is_org(self, node: dict[str, Any]) -> bool:
        """Whether `node` is the publisher's organisation: an `Organization` whose `url` is on
        the page's host or whose `name` is one the publisher's organisation nodes give."""
        if not _is_organization(node):
            return False
        name = node.get("name")
        return self.owns(node.get("url")) or (isinstance(name, str) and name in self.names)


def _nodes(value: Any, depth: int = 0) -> Iterator[dict[str, Any]]:
    if depth > 32:
        return
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _nodes(child, depth + 1)
    elif isinstance(value, list):
        for child in value:
            yield from _nodes(child, depth + 1)


def page_publisher(
    page_url: str | None, metas: Sequence[tuple[str, str]], blocks: list[Any]
) -> Publisher:
    """The page's publisher: the host of `page_url` (else `og:url`, else the canonical link)
    and `og:site_name`, then the names of the organisation nodes on that host."""
    url = page_url or next((v for k, v in metas if k in ("og:url", "canonical")), None)
    publisher = Publisher(host=_bare(_host(url)) if url else "")
    publisher.names |= {v for k, v in metas if k == "og:site_name" and v.strip()}
    for block in blocks:
        for node in _nodes(block):
            name = node.get("name")
            if _is_organization(node) and publisher.owns(node.get("url")) and isinstance(name, str):
                publisher.names.add(name)
    return publisher


# --- Trimming a page ----------------------------------------------------------------------------


class _Numbers:
    """`<label> <n>` for each distinct value, numbered from 1 in order of first appearance."""

    def __init__(self) -> None:
        self._seen: dict[str, int] = {}

    def __call__(self, value: str) -> int:
        return self._seen.setdefault(value, len(self._seen) + 1)


@dataclass
class Report:
    """What a trim replaced and dropped: `(kind, location)` counts, never a value."""

    lines: Counter[tuple[str, str]] = field(default_factory=Counter)

    def add(self, kind: str, location: str) -> None:
        self.lines[(kind, location)] += 1

    def render(self, file: str) -> list[str]:
        return [f"{kind} x{n} {file} {where}" for (kind, where), n in sorted(self.lines.items())]


@dataclass
class _PageTrim:
    publisher: Publisher
    report: Report
    persons: _Numbers = field(default_factory=_Numbers)
    posts: _Numbers = field(default_factory=_Numbers)

    def person(self, name: object, path: Sequence[str | int]) -> dict[str, Any]:
        key = name if isinstance(name, str) else f"(unnamed {_pointer(path)})"
        self.report.add("replaced person", _pointer(path))
        return {"@type": "Person", "name": f"Person {self.persons(key)}"}

    def url(self, value: str, path: Sequence[str | int]) -> str:
        if _is_social_string(value):
            self.report.add("replaced post link", _pointer(path))
            return POST_PLACEHOLDER.format(n=self.posts(value))
        return value

    def scalar(self, value: Any, path: Sequence[str | int]) -> Any:
        """A kept value: a number or a string (a `data:` URL dropped, a link on a social host
        replaced), or a list of those."""
        if len(path) > MAX_TRIM_DEPTH:
            raise CheckError("the markup is nested too deeply to trim")
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, (int, float)):
            return value
        if isinstance(value, str):
            if value.strip().lower().startswith("data:"):
                self.report.add("dropped inline picture", _pointer(path))
                return _DROP
            return self.url(value, path)
        if isinstance(value, list):
            kept = [self.scalar(v, [*path, i]) for i, v in enumerate(value)]
            return [v for v in kept if v is not _DROP]
        return _DROP

    def image(self, value: Any, path: Sequence[str | int]) -> Any:
        if isinstance(value, str):
            return self.scalar(value, path)
        if isinstance(value, list):
            kept = [self.image(v, [*path, i]) for i, v in enumerate(value)]
            return [v for v in kept if v is not _DROP]
        if isinstance(value, dict):
            return self.keep(value, IMAGE_OBJECT_KEYS, path, self.scalar)
        return _DROP

    def appearance(self, value: Any, path: Sequence[str | int]) -> Any:
        if isinstance(value, list):
            kept = [self.appearance(v, [*path, i]) for i, v in enumerate(value)]
            return [v for v in kept if v is not _DROP]
        if isinstance(value, str):
            return self.scalar(value, path)
        if isinstance(value, dict):
            return self.keep(value, APPEARANCE_KEYS, path, self.scalar)
        return _DROP

    def keep(
        self,
        node: dict[str, Any],
        keys: Sequence[str],
        path: Sequence[str | int],
        rule: Any,
    ) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key not in keys:
                self.report.add("dropped key", _pointer(path))
                continue
            kept = rule(value, [*path, key])
            if kept is not _DROP:
                out[key] = kept
        return out

    def party(self, value: Any, path: Sequence[str | int], role: bool) -> Any:
        """An `author` or `publisher` value: the publisher's organisation as itself, a person
        (by `@type`, or by `role` for anyone but the publisher) as `Person <n>`."""
        if isinstance(value, list):
            kept = [self.party(v, [*path, i], role) for i, v in enumerate(value)]
            return [v for v in kept if v is not _DROP]
        if isinstance(value, str):
            if value in self.publisher.names:
                return value
            return self.person(value, path)
        if not isinstance(value, dict):
            return _DROP
        if not role and not _types(value) and "name" not in value:
            # a bare reference (Yoast's `{"@id": "...#organization"}`): it names no one
            self.report.add("dropped reference", _pointer(path))
            return _DROP
        if _is_person(value) or (not self.publisher.is_org(value) and (role or not _types(value))):
            return self.person(value.get("name"), path)
        return self.organization(value, path)

    def organization(self, node: dict[str, Any], path: Sequence[str | int]) -> dict[str, Any]:
        own = self.publisher.is_org(node)
        out: dict[str, Any] = {}
        for key, value in node.items():
            where = [*path, key]
            if key not in ORGANIZATION_KEYS or (key == "sameAs" and not own):
                self.report.add("dropped key", _pointer(path))
                continue
            if key == "logo":
                logo = value
                if isinstance(logo, dict):
                    logo = logo.get("contentUrl") or logo.get("url")
                kept_logo = self.scalar(logo, where) if isinstance(logo, str) else _DROP
                if kept_logo is not _DROP:
                    out[key] = kept_logo
            elif key == "sameAs":  # the publisher's own profiles: kept as written
                profiles = value if isinstance(value, list) else [value]
                links = [
                    v
                    for v in profiles
                    if isinstance(v, str) and not v.strip().lower().startswith("data:")
                ]
                if links:
                    out[key] = links if isinstance(value, list) else links[0]
            else:
                kept = self.scalar(value, where)
                if kept is not _DROP:
                    out[key] = kept
        return out

    def node(self, value: Any, path: Sequence[str | int]) -> Any:
        """A JSON-LD node (or a list of them) reduced to `JSONLD_KEYS` and the rules below."""
        if len(path) > MAX_TRIM_DEPTH:
            raise CheckError("the markup is nested too deeply to trim")
        if isinstance(value, list):
            nodes = [self.node(v, [*path, i]) for i, v in enumerate(value)]
            return [v for v in nodes if v is not _DROP]
        if not isinstance(value, dict):
            return _DROP
        if _is_person(value):
            return self.person(value.get("name"), path)
        if _is_organization(value):
            return self.organization(value, path)
        # A node without a readable type keeps only its context and graph: its name could be
        # anyone's (a person given by `@id` and `name` alone).
        keys = JSONLD_KEYS if _types(value) else UNTYPED_KEYS
        out: dict[str, Any] = {}
        kept: Any
        for key, child in value.items():
            where = [*path, key]
            if key not in keys:
                self.report.add("dropped key", _pointer(path))
                continue
            if key == "@graph":
                kept = self.node(child, where)
            elif key == "reviewRating":
                kept = (
                    self.keep(child, RATING_KEYS, where, self.scalar)
                    if isinstance(child, dict)
                    else _DROP
                )
            elif key == "itemReviewed":
                kept = self.item_reviewed(child, where)
            elif key in ("author", "publisher"):
                kept = self.party(child, where, role=key == "author")
            elif key == "image":
                kept = self.image(child, where)
            elif key == "@context":
                kept = (
                    child
                    if isinstance(child, str)
                    or (isinstance(child, list) and all(isinstance(c, str) for c in child))
                    else _DROP
                )
            else:
                kept = self.scalar(child, where)
            if kept is not _DROP:
                out[key] = kept
        return out

    def item_reviewed(self, value: Any, path: Sequence[str | int]) -> Any:
        if isinstance(value, list):
            kept = [self.item_reviewed(v, [*path, i]) for i, v in enumerate(value)]
            return [v for v in kept if v is not _DROP]
        if not isinstance(value, dict):
            return _DROP
        out: dict[str, Any] = {}
        for key, child in value.items():
            where = [*path, key]
            if key not in ITEM_REVIEWED_KEYS:
                self.report.add("dropped key", _pointer(path))
                continue
            if key == "appearance":
                kept = self.appearance(child, where)
            elif key == "author":
                kept = self.party(child, where, role=True)
            else:
                kept = self.scalar(child, where)
            if kept is not _DROP:
                out[key] = kept
        return out


class _Drop:
    def __repr__(self) -> str:
        return "_DROP"


_DROP: Any = _Drop()
_MALFORMED: Any = _Drop()
MAX_TRIM_DEPTH = 40
MALFORMED_BLOCK = '{"not JSON": }'


class _HeadParser(HTMLParser):
    """The `<html lang>`, `<title>`, `<meta>` and canonical link of a page, as written."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.lang: str | None = None
        self.title: str | None = None
        self.metas: list[tuple[str, str, str]] = []  # (attribute, lowercase name, content)
        self.canonical: str | None = None
        self._in_title = False
        self._title_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): value for name, value in attrs}
        if tag == "html" and self.lang is None:
            self.lang = values.get("lang")
        elif tag == "title" and self.title is None:
            self._in_title = True
        elif tag == "meta":
            attribute = "property" if values.get("property") else "name"
            name = (values.get(attribute) or "").strip().lower()
            content = values.get("content")
            if name and content is not None:
                self.metas.append((attribute, name, content))
        elif tag == "link" and self.canonical is None:
            rel = (values.get("rel") or "").lower().split()
            if "canonical" in rel and values.get("href"):
                self.canonical = values["href"]

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._in_title:
            self._in_title = False
            self.title = "".join(self._title_parts)

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)


def _attr(value: str) -> str:
    return html.escape(value, quote=True)


def _keep_meta(name: str) -> bool:
    return name in PAGE_METAS or name.startswith("og:image:")


def trim_page(body: bytes, page_url: str | None, file: str = "page") -> tuple[bytes, list[str]]:
    """The page rebuilt from the allowlist (module docstring), and the report lines.

    Raises CheckError when the result fails `check_text` (nothing should be written then)."""
    text = body.decode("utf-8", errors="replace")
    head = _HeadParser()
    head.feed(text)
    head.close()
    facts = parse_page(text)
    blocks: list[Any] = []
    report = Report()
    for i, block in enumerate(facts.jsonld):
        try:
            blocks.append(json.loads(block))
        except (ValueError, RecursionError):
            # kept as a block that is not JSON, with none of its text: the reader's
            # "malformed block" note stays as on the page
            report.add("replaced JSON-LD block that is not JSON", f"<script {i + 1}>")
            blocks.append(_MALFORMED)
    metas = [(name, content) for _, name, content in head.metas]
    if head.canonical:
        metas.append(("canonical", head.canonical))
    parsed = [b for b in blocks if b is not _MALFORMED]
    trim = _PageTrim(page_publisher(page_url, metas, parsed), report)
    out = ["<!doctype html>", f'<html lang="{_attr(head.lang)}">' if head.lang else "<html>"]
    out += ["<head>", '<meta charset="utf-8">']
    if head.title is not None:
        out.append(f"<title>{html.escape(head.title, quote=False)}</title>")
    for attribute, name, content in head.metas:
        if not _keep_meta(name):
            report.add("dropped meta", "<head>")
            continue
        value = content
        if name.endswith("image") or name.endswith(":url") or name == "og:url":
            if content.strip().lower().startswith("data:"):
                report.add("dropped inline picture", "<meta>")
                continue
            value = trim.url(content, ["<meta>"])
        out.append(f'<meta {attribute}="{_attr(name)}" content="{_attr(value)}">')
    if head.canonical:
        out.append(f'<link rel="canonical" href="{_attr(trim.url(head.canonical, ["<link>"]))}">')
    for i, block in enumerate(blocks):
        if block is _MALFORMED:
            out.append(f'<script type="application/ld+json">{MALFORMED_BLOCK}</script>')
            continue
        reduced = trim.node(block, [f"<script {i + 1}>"])
        if reduced is _DROP:
            report.add("dropped JSON-LD block (no node)", f"<script {i + 1}>")
            continue
        dumped = json.dumps(reduced, ensure_ascii=False, indent=1).replace("</", "<\\/")
        out.append(f'<script type="application/ld+json">{dumped}</script>')
    out += ["</head>", "<body>"]
    seen: set[str] = set()
    for src in [*facts.images, *facts.srcset_images, *facts.lazy_images]:
        if src.strip().lower().startswith("data:"):
            report.add("dropped inline picture", "<img>")
            continue
        if is_tracker_picture(_absolute(src, page_url)):
            report.add("dropped analytics beacon", "<img>")
            continue
        if "gravatar.com" in _decoded(src).lower():
            report.add("dropped avatar picture", "<img>")
            continue
        value = trim.url(src, ["<img>"])
        if value not in seen:
            seen.add(value)
            out.append(f'<img src="{_attr(value)}">')
    out += ["</body>", "</html>", ""]
    try:
        trimmed = "\n".join(out).encode("utf-8")
    except UnicodeEncodeError as exc:  # a lone surrogate from a `\ud800` escape
        raise CheckError("the markup holds text that is not valid Unicode") from exc
    findings = check_text(trimmed.decode("utf-8"), "html", file, page_url or None)
    if findings:
        raise CheckError(_render_findings(findings))
    return trimmed, report.render(file)


def _absolute(src: str, base: str | None) -> str:
    return urljoin(base or "https://page.invalid/", src.strip())


# --- Trimming an API answer ---------------------------------------------------------------------


def trim_api(body: bytes, file: str = "answer") -> tuple[bytes, list[str]]:
    """The API answer reduced to its documented fields, each `claimant` as `Claimant <n>`, and
    the report lines. Raises CheckError when the result fails `check_text`, or when the body is
    not a JSON object."""
    try:
        data = json.loads(body)
    except (ValueError, RecursionError) as exc:
        raise CheckError("the answer is not JSON") from exc
    if not isinstance(data, dict):
        raise CheckError("the answer is not a JSON object")
    report = Report()
    claimants = _Numbers()
    posts = _Numbers()

    def url(value: Any, path: Sequence[str | int]) -> Any:
        if isinstance(value, str) and is_social_url(value):
            report.add("replaced post link", _pointer(path))
            return POST_PLACEHOLDER.format(n=posts(value))
        return value

    def keep(node: Any, keys: Sequence[str], path: Sequence[str | int]) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if not isinstance(node, dict):
            return out
        for key, value in node.items():
            if key not in keys:
                report.add("dropped key", _pointer(path))
                continue
            out[key] = value
        return out

    def claim(node: Any, path: Sequence[str | int]) -> dict[str, Any]:
        out = keep(node, API_CLAIM_KEYS, path)
        if "claimant" in out:
            report.add("replaced claimant", _pointer([*path, "claimant"]))
            out["claimant"] = f"Claimant {claimants(str(out['claimant']))}"
        reviews = out.get("claimReview")
        if isinstance(reviews, list):
            out["claimReview"] = [
                review(r, [*path, "claimReview", i]) for i, r in enumerate(reviews)
            ]
        return out

    def review(node: Any, path: Sequence[str | int]) -> dict[str, Any]:
        out = keep(node, API_REVIEW_KEYS, path)
        if "publisher" in out:
            out["publisher"] = keep(out["publisher"], API_PUBLISHER_KEYS, [*path, "publisher"])
        if "url" in out:
            out["url"] = url(out["url"], [*path, "url"])
        return out

    out = keep(data, API_TOP_KEYS, [])
    if isinstance(out.get("claims"), list):
        out["claims"] = [claim(c, ["claims", i]) for i, c in enumerate(out["claims"])]
    if isinstance(out.get("results"), list):
        results = []
        for i, result in enumerate(out["results"]):
            kept = keep(result, ("claim",), ["results", i])
            if "claim" in kept:
                kept["claim"] = claim(kept["claim"], ["results", i, "claim"])
            results.append(kept)
        out["results"] = results
    if "error" in out:
        error = keep(out["error"], API_ERROR_KEYS, ["error"])
        if isinstance(error.get("details"), list):
            details = []
            for i, detail in enumerate(error["details"]):
                kept = keep(detail, API_DETAIL_KEYS, ["error", "details", i])
                if "metadata" in kept:
                    kept["metadata"] = keep(
                        kept["metadata"], API_METADATA_KEYS, ["error", "details", i, "metadata"]
                    )
                details.append(kept)
            error["details"] = details
        out["error"] = error
    trimmed = json.dumps(out, ensure_ascii=False).encode("utf-8")
    findings = check_text(trimmed.decode("utf-8"), "json", file)
    if findings:
        raise CheckError(_render_findings(findings))
    return trimmed, report.render(file)


# --- Trimming an entry --------------------------------------------------------------------------


def clean_url(url: str) -> str:
    """`url` without tracking parameters (`utm_*`, `TRACKING_PARAMS`); unchanged otherwise."""
    try:
        parts = urlsplit(url)
        query = parse_qsl(parts.query, keep_blank_values=True)
    except ValueError:
        return url
    kept = [
        (k, v)
        for k, v in query
        if not (k.lower().startswith("utm_") or k.lower() in TRACKING_PARAMS)
    ]
    if len(kept) == len(query):
        return url
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(kept), parts.fragment))


def trim_entry(meta_path: Path, kind: str) -> tuple[str, bytes, bytes, list[str]]:
    """The trimmed entry of `meta_path` (`<key>.json` beside `<key>.body`): its key, metadata
    bytes, body bytes and report lines. Raises CheckError when it cannot be trimmed."""
    try:
        entry = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise CheckError(f"{meta_path.name}: not a readable cache entry") from exc
    if not isinstance(entry, dict) or entry.get("format") != ENTRY_FORMAT:
        raise CheckError(f"{meta_path.name}: not an {ENTRY_FORMAT} entry")
    body_path = meta_path.with_suffix(".body")
    if not body_path.is_file():
        raise CheckError(f"{meta_path.name}: no .body beside it")
    method = str(entry.get("method", "GET")).upper()
    if method != "GET":
        raise CheckError(f"{meta_path.name}: only GET entries are trimmed")
    body = body_path.read_bytes()
    file = meta_path.stem[:12]
    raw_headers = entry.get("headers")
    headers: dict[str, Any] = raw_headers if isinstance(raw_headers, dict) else {}
    content_type = str(headers.get("content-type", "")).lower()
    if kind == "page":
        if not content_type.startswith("text/html"):
            raise CheckError(f"{meta_path.name}: the body is not text/html")
        trimmed, lines = trim_page(body, str(entry.get("url") or ""), file)
    else:
        if not content_type.startswith("application/json"):
            raise CheckError(f"{meta_path.name}: the body is not application/json")
        trimmed, lines = trim_api(body, file)
    request_url = clean_url(str(entry.get("request_url", "")))
    final_url = clean_url(str(entry.get("url", "")))
    key = cache_key(method, request_url, b"")
    if key != entry.get("key"):
        lines.append(f"recomputed key x1 {file} /key")
    out = {k: v for k, v in entry.items() if k in ENTRY_KEYS}
    dropped = sorted(k for k in entry if k not in ENTRY_KEYS)
    if dropped:
        lines.append(f"dropped key x{len(dropped)} {file} /")
    kept_headers = {k: str(v) for k, v in headers.items() if k.lower() in KEPT_HEADERS}
    if len(kept_headers) != len(headers):
        lines.append(f"dropped header x{len(headers) - len(kept_headers)} {file} /headers")
    if isinstance(out.get("redirects"), list):
        out["redirects"] = [clean_url(str(hop)) for hop in out["redirects"]]
    out.update(
        headers=kept_headers,
        request_url=request_url,
        url=final_url,
        key=key,
        bytes=len(trimmed),
        sha256=sha256_bytes(trimmed),
    )
    metadata = canonical_dumps(out).encode("utf-8")
    findings = check_text(metadata.decode("utf-8"), "entry", file)
    if findings:
        raise CheckError(_render_findings(findings))
    return key, metadata, trimmed, lines


# --- The privacy check --------------------------------------------------------------------------


def _secret_key(key: str) -> bool:
    norm = key.lower().replace("-", "").replace("_", "")
    return norm not in SECRET_KEYS_EXEMPT and norm.endswith(SECRET_KEY_ENDINGS)


def _json_findings(
    data: Any,
    file: str,
    publisher: Publisher,
    prefix: Sequence[str | int],
    *,
    jsonld: bool = False,
) -> list[Finding]:
    """The structural checks over parsed JSON: persons, claimants, owners, forbidden keys,
    secret keys and links to posts (the publisher's own `sameAs` excepted). With `jsonld`,
    also a `@type` that is not text and a node without a type that has a name."""
    found: list[Finding] = []

    def walk(
        value: Any,
        path: list[str | int],
        role: str | None,
        in_same_as: bool,
        depth: int,
        parent: str | None = None,
    ) -> None:
        if depth > 64:
            found.append(Finding("nested too deeply to check", file, _pointer(path)))
            return
        if isinstance(value, str):
            if (
                role is not None
                and value not in publisher.names
                and not PERSON_NAME_RE.fullmatch(value)
            ):
                found.append(Finding("person by role", file, _pointer(path)))
            if not in_same_as and _social_urls_in(value):
                found.append(Finding("link on a social host", file, _pointer(path)))
            if INLINE_MEDIA_RE.search(_decoded(value)):
                found.append(Finding("inline media", file, _pointer(path)))
            return
        if isinstance(value, list):
            for i, child in enumerate(value):
                walk(child, [*path, i], role, in_same_as, depth + 1, parent)
            return
        if not isinstance(value, dict):
            return
        if jsonld and _odd_type(value):
            found.append(Finding("@type that is not text", file, _pointer(path)))
        if jsonld and parent in (None, "@graph") and not _types(value) and "name" in value:
            found.append(Finding("node without a type that has a name", file, _pointer(path)))
        person = _is_person(value)
        by_role = role is not None and (role != "publisher" or not _types(value))
        if person or (by_role and not publisher.is_org(value)):
            name = value.get("name")
            if not (isinstance(name, str) and PERSON_NAME_RE.fullmatch(name)):
                found.append(Finding("person name", file, _pointer(path)))
            if not person:
                found.append(Finding("person by role", file, _pointer(path)))
            if set(value) - {"@type", "name"}:
                found.append(Finding("person with more than a name", file, _pointer(path)))
            return
        own_org = publisher.is_org(value)
        for key, child in value.items():
            where = [*path, key]
            if key in ("articleBody", "comment"):
                found.append(Finding(f"key {key}", file, _pointer(where)))
                continue
            if _secret_key(key) and child not in (None, "", [], {}):
                found.append(Finding("secret-named key with a value", file, _pointer(where)))
                continue
            if key == "claimant":
                if not (isinstance(child, str) and CLAIMANT_NAME_RE.fullmatch(child)):
                    found.append(Finding("claimant name", file, _pointer(where)))
                continue
            if key == "organization_owner" and isinstance(child, dict):
                name = child.get("name")
                if name is not None and not (
                    isinstance(name, str) and PERSON_NAME_RE.fullmatch(name)
                ):
                    found.append(Finding("person name", file, _pointer([*where, "name"])))
            # `publisher` is a role in markup only: the API's documented `publisher` is a
            # fact-checker's `{name, site}`
            roles = PERSON_ROLES | OTHER_PERSON_ROLES | ({"publisher"} if jsonld else set())
            child_role = key if key in roles else None
            same_as = in_same_as or (key == "sameAs" and own_org)
            walk(child, where, child_role, same_as, depth + 1, key)

    walk(data, list(prefix), None, False, 0)
    return found


def _line(text: str, pos: int) -> str:
    return f"line {text.count(chr(10), 0, pos) + 1}"


@lru_cache(maxsize=1)
def _identity() -> tuple[tuple[str, str], ...]:
    """The local OS user name and the git `user.email`, when they are not generic: checked in
    local runs only (not under CI)."""
    if os.environ.get("CI"):
        return ()
    values: list[tuple[str, str]] = []
    # getuser raises OSError (3.13+), or KeyError or ImportError before, when no name is set
    with contextlib.suppress(OSError, KeyError, ImportError):
        values.append(("local user name", getpass.getuser()))
    for name, kind in (("user.email", "git user.email"),):
        try:
            result = subprocess.run(  # noqa: S603 - fixed arguments, no shell
                ["git", "config", "--get", name],  # noqa: S607 - git on PATH
                capture_output=True, text=True, timeout=10, check=False,
            )  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0 and result.stdout.strip():
            values.append((kind, result.stdout.strip()))
    return tuple((k, v) for k, v in values if len(v) >= 4 and v.lower() not in GENERIC_NAMES)


def _text_findings(text: str, file: str, *, metadata: bool) -> list[Finding]:
    """The text scans: e-mail, gravatar, person ids, keys, configs, tracking, local paths."""
    scanned = text
    if metadata:  # the cache metadata's own digests are exempt
        scanned = re.sub(r'"(key|sha256)":\s*"[0-9a-f]{64}"', '"\\1": ""', scanned)
    decoded = _decoded(scanned)
    found: list[Finding] = []
    for source in (scanned, decoded):
        for match in EMAIL_RE.finditer(source):
            if match.group(1).lower() not in FILE_SUFFIXES:
                found.append(Finding("e-mail address", file, _line(source, match.start())))
        lowered = source.lower()
        for needle, kind in (("gravatar.com", "gravatar URL"), ("/schema/person/", "person id")):
            pos = lowered.find(needle)
            if pos >= 0:
                found.append(Finding(kind, file, _line(source, pos)))
        for match in GOOGLE_KEY_RE.finditer(source):
            found.append(Finding("Google API key", file, _line(source, match.start())))
        for match in BASE64_RUN_RE.finditer(source):
            run = match.group(0).rstrip("=")
            if HEX_RE.fullmatch(run):
                continue
            near = source[max(0, match.start() - KEY_NEAR_CHARS) : match.end() + KEY_NEAR_CHARS]
            if KEY_WORD_RE.search(near):
                found.append(
                    Finding("key-shaped string near 'key'", file, _line(source, match.start()))
                )
        for match in PROJECT_RE.finditer(source):
            found.append(Finding("cloud project number", file, _line(source, match.start())))
        for needle in INLINE_CONFIG:
            pos = source.find(needle)
            if pos >= 0:
                found.append(Finding(f"inline app config {needle}", file, _line(source, pos)))
        for needle in TRACKING_CALLS:
            pos = source.find(needle)
            if pos >= 0:
                found.append(Finding(f"tracking call {needle}", file, _line(source, pos)))
        for pattern in TRACKING_ID_RES:
            for match in pattern.finditer(source):
                found.append(Finding("tracking id", file, _line(source, match.start())))
        for match in LOCAL_PATH_RE.finditer(source):
            found.append(Finding("local path", file, _line(source, match.start())))
        for match in URL_RE.finditer(source):
            url = match.group(0)
            full = url if not url.startswith("//") else "https:" + url
            if is_tracker_picture(full):
                found.append(Finding("analytics beacon URL", file, _line(source, match.start())))
        for match in TRACKER_NAME_RE.finditer(source):  # relative beacons (`/matomo.php`)
            found.append(Finding("analytics beacon URL", file, _line(source, match.start())))
        for match in INLINE_MEDIA_RE.finditer(source):
            found.append(Finding("inline media", file, _line(source, match.start())))
        for match in BODY_KEY_RE.finditer(source):
            found.append(Finding(f"key {match.group(1)}", file, _line(source, match.start())))
        for match in QUERY_KEY_RE.finditer(source):
            found.append(Finding("key query parameter", file, _line(source, match.start())))
        for match in QUERY_SECRET_RE.finditer(source):
            found.append(Finding("secret query parameter", file, _line(source, match.start())))
        for kind, value in _identity():
            if re.search(r"(?<![A-Za-z0-9])" + re.escape(value) + r"(?![A-Za-z0-9])", source, re.I):
                found.append(Finding(f"{kind} found: yes", file, "anywhere"))
    return found


def _html_findings(text: str, file: str, page_url: str | None) -> list[Finding]:
    found: list[Finding] = []
    head = _HeadParser()
    head.feed(text)
    head.close()
    metas = [(name, content) for _, name, content in head.metas]
    if head.canonical:
        metas.append(("canonical", head.canonical))
    for _, name, _ in head.metas:
        if name in PERSON_METAS or name.startswith(("fb:", "profile:")):
            found.append(Finding("meta naming a person or an account", file, "<meta>"))
    parsed: list[tuple[int, Any]] = []
    rest = text
    for i, match in enumerate(SCRIPT_RE.finditer(text)):
        type_match = TYPE_ATTR_RE.search(match.group(1))
        kind = type_match.group(1).lower() if type_match else ""
        if kind != "application/ld+json":
            found.append(Finding("script other than JSON-LD", file, f"<script {i + 1}>"))
            continue
        try:
            parsed.append((i, json.loads(match.group(2))))
        except (ValueError, RecursionError):
            # a block that is not JSON is read as text: a person in it is refused
            if RAW_PERSON_RE.search(_decoded(match.group(2))):
                found.append(
                    Finding("person in a block that is not JSON", file, f"<script {i + 1}>")
                )
            continue
        rest = rest.replace(match.group(2), "", 1)
    publisher = page_publisher(page_url, metas, [data for _, data in parsed])
    for i, data in parsed:
        found += _json_findings(data, file, publisher, [f"<script {i + 1}>"], jsonld=True)
    if _social_urls_in(rest):
        found.append(Finding("link on a social host", file, "outside JSON-LD"))
    return found


def check_text(text: str, kind: str, file: str, page_url: str | None = None) -> list[Finding]:
    """The privacy findings of one file's text; `kind` is `html`, `json` or `entry` (cache
    metadata). An empty list means no listed leak was found, not that the file is free of
    personal data (free text is read by eye)."""
    found = _text_findings(text, file, metadata=kind == "entry")
    if kind == "html":
        found += _html_findings(text, file, page_url)
    else:
        try:
            data = json.loads(text)
        except (ValueError, RecursionError):
            found.append(Finding("JSON file that does not parse", file, "/"))
            data = None
        if data is not None:
            found += _json_findings(data, file, Publisher(), [])
        if kind == "entry" and isinstance(data, dict):
            found += _entry_findings(data, file)
    return sorted(set(found))


def _entry_findings(entry: dict[str, Any], file: str) -> list[Finding]:
    found: list[Finding] = []
    headers = entry.get("headers")
    if isinstance(headers, dict):
        for name in headers:
            if name.lower() in ("set-cookie", "cookie"):
                found.append(Finding("cookie header", file, "/headers"))
            elif name.lower() not in KEPT_HEADERS:
                found.append(Finding("header other than content-type and date", file, "/headers"))
        content_type = str(headers.get("content-type", "")).lower()
        if not content_type.startswith(BODY_TYPES):
            found.append(
                Finding("body that is not text/html or application/json", file, "/headers")
            )
    for key in entry:
        if key not in ENTRY_KEYS:
            found.append(Finding("unknown entry field", file, "/?"))
    return found


def check_fixture(path: Path) -> list[Finding]:
    """The privacy findings of one fixture file: a page (`.html`), a cache entry's metadata
    (`.json` of format `irr.http-entry/1`) or body (`.body`, typed by the metadata beside it),
    or another JSON file. Any other file is a finding (no media without a recorded licence).
    Never holds a value; an empty list is not proof of no personal data."""
    file = path.name
    data = path.read_bytes()
    found: list[Finding] = []
    if sniff_media_type(data[:64]) is not None:
        return [Finding("media body", file, "/")]
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return [Finding("file that is not UTF-8 text", file, "/")]
    suffix = path.suffix.lower()
    if suffix == ".html":
        return check_text(text, "html", file)
    if suffix == ".md":
        return _text_only(text, file)
    if suffix == ".json":
        try:
            parsed = json.loads(text)
        except (ValueError, RecursionError):
            parsed = None
        kind = (
            "entry" if isinstance(parsed, dict) and parsed.get("format") == ENTRY_FORMAT else "json"
        )
        return check_text(text, kind, file)
    if suffix == ".body":
        meta = path.with_suffix(".json")
        content_type = ""
        page_url = None
        if meta.is_file():
            try:
                entry = json.loads(meta.read_text(encoding="utf-8"))
                content_type = str(entry.get("headers", {}).get("content-type", "")).lower()
                page_url = entry.get("url")
            except (OSError, UnicodeDecodeError, ValueError, AttributeError):
                pass
        if content_type.startswith("text/html"):
            return check_text(text, "html", file, page_url if isinstance(page_url, str) else None)
        if content_type.startswith("application/json"):
            return check_text(text, "json", file)
        found.append(Finding("body that is not text/html or application/json", file, "/"))
        return found
    return [Finding("file type not checked", file, "/")]


def _text_only(text: str, file: str) -> list[Finding]:
    """A document beside the fixtures (`README.md`): the text scans only."""
    return sorted(set(_text_findings(text, file, metadata=False)))


def _render_findings(findings: Sequence[Finding]) -> str:
    counts = Counter(findings)
    return "\n".join(
        f"REFUSED {f.kind} x{n} {f.file} {f.location}" for f, n in sorted(counts.items())
    )


def _files(paths: Sequence[Path]) -> list[Path]:
    out: list[Path] = []
    for path in paths:
        if path.is_dir():
            out += sorted(p for p in path.rglob("*") if p.is_file())
        elif path.is_file():
            out.append(path)
        else:
            raise FileNotFoundError(str(path))
    return out


# --- scan-key -----------------------------------------------------------------------------------


def scan_key(paths: Sequence[Path]) -> tuple[int, str]:
    """Exit code and the one line `scan-key` prints: whether the value of
    `IRR_FACTCHECK_API_KEY` occurs in any of the files (2 when no scan could run)."""
    secret = os.environ.get(KEY_ENV, "").strip()
    if not secret or secret.lower() == "proxy":
        return (
            2,
            f"no scan: {KEY_ENV} is unset, empty or 'proxy'; set it to the key that made the calls",
        )
    files = _files(paths)
    needles = {secret.encode("utf-8")}
    needles.add(json.dumps(secret)[1:-1].encode("utf-8"))
    needles.add(urlencode({"k": secret})[2:].encode("utf-8"))
    hit = any(any(n in f.read_bytes() for n in needles) for f in files)
    return (1 if hit else 0), f"key found: {'yes' if hit else 'no'} ({len(files)} files scanned)"


# --- CLI ----------------------------------------------------------------------------------------


def _write(out: Path, key: str, metadata: bytes, body: bytes) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for path, data in ((out / f"{key}.body", body), (out / f"{key}.json", metadata)):
        path.write_bytes(data)
        written.append(path)
    return written


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("page", "api"):
        p = sub.add_parser(name)
        p.add_argument("entry", type=Path)
        p.add_argument("--out", type=Path, required=True)
    for name in ("check", "scan-key"):
        p = sub.add_parser(name)
        p.add_argument("paths", type=Path, nargs="+")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code not in (0, None) else 0
    try:
        if args.command in ("page", "api"):
            if args.out.resolve() == args.entry.resolve().parent:
                print("error: --out may not be the entry's own folder", file=sys.stderr)
                return 2
            key, metadata, body, lines = trim_entry(args.entry, args.command)
            written = _write(args.out, key, metadata, body)
            print("\n".join(lines) if lines else "nothing replaced or dropped")
            print(f"wrote {written[0].name} and {written[1].name} ({len(body)} B)")
            return 0
        if args.command == "check":
            files = _files(args.paths)
            findings = [f for path in files for f in check_fixture(path)]
            if findings:
                print(_render_findings(findings))
                print(f"{len(findings)} finding(s) in {len(files)} files")
                return 1
            print(f"no finding in {len(files)} files (free text still needs reading by eye)")
            return 0
        code, line = scan_key(args.paths)
        print(line)
        return code
    except CheckError as exc:
        print(str(exc))
        print("nothing written")
        return 1
    except FileNotFoundError as exc:
        print(f"error: no such file or folder: {Path(str(exc)).name}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
