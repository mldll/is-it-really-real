"""The fact-checker and rating tables (ADR-0026 section 6, M5-03): which sites are listed
fact-checkers, and which class a review's rating text falls in.

Three data files, each closed and dated: `data/factcheckers.json` (IFCN signatories with status
`Verified Signatory` or `In Renewal`, built by `scripts/dev/refresh_factcheckers.py`),
`data/factcheck-ratings.json` (rating classes over normalised text, several languages) and
`data/factcheck-generic-slugs.json` (the last path segments that never name one article, and the
minimum slug length, for the same-article rule of ADR-0031 section 2, M6-27).
`factcheck.py` uses them for display; the `FACTCHECK_MATCH` predicate of M5-04 and the
`FACTCHECK_AI` and `FACTCHECK_EDIT` predicates of M6-18 (ADR-0030 section 3) decide with them.

Meaning: a listed publisher is a signatory of the IFCN Code of Principles on the table's date;
it says nothing about whether one review is right. A rating class is a match of fixed patterns
in the publisher's own words; patterns cannot read a sentence, so the classes err towards no
class (an excluding or ambiguous word anywhere in the rating wins).
"""

import functools
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from irr_common.hashing import sha256_bytes
from irr_common.origin import extractor
from irr_common.textnorm import normalize_text
from irr_common.untrusted import strip_invisible

__all__ = [
    "AI_GENERATED",
    "ALTERED",
    "FACTCHECKERS_PATH",
    "FALSE_CONTEXT",
    "GENERIC_SLUGS_PATH",
    "RATINGS_PATH",
    "RATING_CLASSES",
    "SITES_PATH",
    "Publisher",
    "classify_rating",
    "factcheckers_sha256",
    "generic_slugs",
    "generic_slugs_sha256",
    "load_sites",
    "publisher_for",
    "ratings_sha256",
]

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
FACTCHECKERS_PATH = DATA_DIR / "factcheckers.json"
RATINGS_PATH = DATA_DIR / "factcheck-ratings.json"
SITES_PATH = DATA_DIR / "factcheck-sites.json"
GENERIC_SLUGS_PATH = DATA_DIR / "factcheck-generic-slugs.json"
FALSE_CONTEXT = "false_context"
AI_GENERATED = "ai_generated"  # FACTCHECK_AI (ADR-0030 section 3)
ALTERED = "altered"  # FACTCHECK_EDIT (ADR-0030 section 3)
# Every class of the table (ADR-0026 section 6, ADR-0030 section 3): a tag's excluding classes
# are all of them but its own.
RATING_CLASSES = frozenset(
    {FALSE_CONTEXT, ALTERED, AI_GENERATED, "satire", "mixed", "true", "ambiguous"}
)
LISTED_STATUSES = frozenset({"Verified Signatory", "In Renewal"})
MAX_RATING_CHARS = 2000  # a longer rating is not classified (None)
_HOST_RE = re.compile(r"^[a-z0-9.-]+$")


@dataclass(frozen=True)
class Publisher:
    """A listed fact-checker and the table entry (`domain`) that matched the URL."""

    name: str
    status: str
    domain: str


def _broken(path: Path, what: str) -> RuntimeError:
    return RuntimeError(f"broken skill install: {path} {what}")


@functools.cache
def _factcheckers() -> tuple[dict[str, Publisher], str]:
    blob = FACTCHECKERS_PATH.read_bytes()
    data: Any = json.loads(blob)
    table: dict[str, Publisher] = {}
    for entry in data["publishers"]:
        if entry["status"] not in LISTED_STATUSES:
            raise _broken(FACTCHECKERS_PATH, f"lists the status {entry['status']!r}")
        for domain in entry["domains"]:
            if not _HOST_RE.fullmatch(domain):
                raise _broken(FACTCHECKERS_PATH, f"holds the domain {domain!r}")
            # A domain two publishers share keeps the first (sorted by name in the file).
            table.setdefault(
                domain, Publisher(name=entry["name"], status=entry["status"], domain=domain)
            )
    return table, sha256_bytes(blob)


def factcheckers_sha256() -> str:
    """The sha256 of `data/factcheckers.json`: which publisher table a record was made with."""
    return _factcheckers()[1]


def _host(url: str) -> str | None:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").lower()
        if parts.scheme.lower() not in ("http", "https") or not host:
            return None
        ascii_host = host.encode("idna").decode("ascii").lower()
    except (ValueError, UnicodeError):
        return None
    # A-labels (`xn--...`) are compared as written, never decoded: a label such as
    # `xn--fullfact-` decodes to plain `fullfact` without being that name, so decoding would
    # let another host pass for a listed one. The table holds ASCII names only.
    return ascii_host if _HOST_RE.fullmatch(ascii_host) else None


def publisher_for(url: object) -> Publisher | None:
    """The listed fact-checker that publishes at `url` (an absolute http or https URL), or None.

    A table entry that is a registrable domain (`fullfact.org`) lists every host under it; an
    entry that is a host on a shared domain (`poligrafo.sapo.pt`) lists that host only (with or
    without `www.`), never its neighbours. Registrable domains come from the bundled Public
    Suffix List snapshot (ICANN section, `irr_common.origin`); no network access.

    A match says the site is a listed publisher's on the table's date. It does not say the page
    is a fact-check, that the page shows the picture, or that its rating is right; and a real
    fact-checker outside the list gives None.
    """
    if not isinstance(url, str):
        return None
    host = _host(url)
    if host is None:
        return None
    table = _factcheckers()[0]
    for exact in (host, host.removeprefix("www.")):
        found = table.get(exact)
        if found is not None:
            return found
    domain = extractor()(host).top_domain_under_public_suffix
    found = table.get(domain) if domain else None
    # An entry that is itself a host under a registrable domain is matched above, exactly.
    return found


def _compile(by_language: dict[str, Any]) -> re.Pattern[str]:
    """One whole-word alternation over every language's patterns (a trailing * a prefix)."""
    parts: list[str] = []
    if not by_language or not any(by_language.values()):
        raise _broken(RATINGS_PATH, "holds an empty pattern list")
    for patterns in by_language.values():
        for raw in patterns:
            prefix = raw.endswith("*")
            text = normalize_text(raw.removesuffix("*"))
            if not text or text != raw.removesuffix("*"):
                raise _broken(RATINGS_PATH, f"holds the pattern {raw!r}, not normalised")
            parts.append(re.escape(text) + (r"\w*" if prefix else ""))
    # Longest first, so the alternation is stable; whole words or phrases only.
    parts = sorted(set(parts), key=lambda p: (-len(p), p))
    return re.compile(r"(?<!\w)(?:" + "|".join(parts) + r")(?!\w)")


@functools.cache
def _ratings() -> tuple[tuple[str, ...], dict[str, re.Pattern[str]], re.Pattern[str], str]:
    blob = RATINGS_PATH.read_bytes()
    data: Any = json.loads(blob)
    excluding = tuple(data["excluding"])
    classes: dict[str, Any] = data["classes"]
    if set(classes) != {FALSE_CONTEXT, *excluding} or set(classes) != RATING_CLASSES:
        raise _broken(RATINGS_PATH, "names other classes than false_context and `excluding`")
    if not isinstance(data.get("denials"), dict):
        raise _broken(RATINGS_PATH, "has no `denials` patterns")
    compiled = {name: _compile(by_language) for name, by_language in classes.items()}
    return excluding, compiled, _compile(data["denials"]), sha256_bytes(blob)


def ratings_sha256() -> str:
    """The sha256 of `data/factcheck-ratings.json`."""
    return _ratings()[3]


def classify_rating(text: object) -> str | None:
    """The class of a review's rating text by `data/factcheck-ratings.json`, or None.

    `false_context` when a false-context pattern matches (false, misleading, out of context,
    miscaptioned, old photo, ...) and no excluding pattern does; else the first excluding class
    that matches, in the table's order (`satire`, `mixed`, `true`, `ambiguous`, `ai_generated`,
    `altered`: the classes that give no tag first, ADR-0030 section 3), so "False: AI-generated
    image" is `ai_generated`, "AI-Doctored" is `ai_generated`, "This is not an old photo" and
    "This is not AI-generated" are `ambiguous`. A rating whose class would be `ai_generated` or
    `altered` and that also holds a word of the table's `denials` ("wrongly", "mislabelled",
    "unfounded", ...) is `ambiguous` (ADR-0030 section 11): "Wrongly labelled as AI-generated"
    gives no tag, while "Unfounded claim: old photo" stays `false_context` (denials are never
    read for it). None
    for an empty, unknown or over-long rating, or a value that is not a string. The text is
    cleaned (invisible characters removed) and normalised as quotes are; patterns match whole
    words or phrases, in every language of the table at once.

    The class says which fixed words the rating holds. It does not say what the publisher
    meant, what claim was rated, or that the rating is about this picture.
    """
    if not isinstance(text, str) or len(text) > MAX_RATING_CHARS:
        return None
    clean = normalize_text(strip_invisible(text.replace("\n", " ").replace("\t", " ")))
    if not clean:
        return None
    excluding, compiled, denials, _ = _ratings()
    for name in excluding:
        if compiled[name].search(clean):
            if name in (AI_GENERATED, ALTERED) and denials.search(clean):
                return "ambiguous"  # ADR-0030 section 11: a denial of an AI origin or an edit
            return name
    return FALSE_CONTEXT if compiled[FALSE_CONTEXT].search(clean) else None


@functools.cache
def _generic_slugs() -> tuple[int, frozenset[str], str]:
    blob = GENERIC_SLUGS_PATH.read_bytes()
    minimum, generic = _parse_generic_slugs(json.loads(blob))
    return minimum, generic, sha256_bytes(blob)


def _parse_generic_slugs(data: Any) -> tuple[int, frozenset[str]]:
    """`(min_slug_chars, generic)` of a parsed `irr.factcheck-generic-slugs/1` table; raises a
    broken-install error for any other shape (a missing key, a minimum that is not a positive
    integer, a segment that is empty, not lower case, padded or holds a `/`)."""
    if not isinstance(data, dict) or data.get("schema") != "irr.factcheck-generic-slugs/1":
        raise _broken(GENERIC_SLUGS_PATH, "is not irr.factcheck-generic-slugs/1")
    minimum = data.get("min_slug_chars")
    if type(minimum) is not int or minimum < 1:
        raise _broken(GENERIC_SLUGS_PATH, f"holds the minimum {minimum!r}")
    generic = data.get("generic")
    if not isinstance(generic, list):
        raise _broken(GENERIC_SLUGS_PATH, "has no `generic` list")
    for segment in generic:
        if (
            not isinstance(segment, str)
            or not segment
            or segment != segment.lower()
            or "/" in segment
            or segment.strip() != segment
        ):
            raise _broken(GENERIC_SLUGS_PATH, f"holds the segment {segment!r}")
    return minimum, frozenset(generic)


def generic_slugs() -> tuple[int, frozenset[str]]:
    """`(min_slug_chars, generic)` of `data/factcheck-generic-slugs.json` (ADR-0031 section 2):
    a last path segment shorter than the minimum, or whose lower-cased form is generic, names
    no article. Both can only narrow the same-article rule; neither says that a longer,
    non-generic segment is unique on its site."""
    minimum, generic, _ = _generic_slugs()
    return minimum, generic


def generic_slugs_sha256() -> str:
    """The sha256 of `data/factcheck-generic-slugs.json`: which slug table a record was made
    with (`tools.factcheck_slugs_sha256` of `irr.match/1`)."""
    return _generic_slugs()[2]


@functools.cache
def load_sites() -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """`(name, domain, languages)` of each entry of `data/factcheck-sites.json`, in file order:
    the publishers `factcheck.py links` builds a `site:` search for."""
    data: Any = json.loads(SITES_PATH.read_text(encoding="utf-8"))
    return tuple(
        (str(site["name"]), str(site["domain"]), tuple(site["languages"])) for site in data["sites"]
    )
