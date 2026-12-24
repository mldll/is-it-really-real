"""The fact-checker and rating tables (ADR-0026 section 6, M5-03): which sites are listed
fact-checkers, and which class a review's rating text falls in.

Three data files, each closed and dated: `data/factcheckers.json` (IFCN signatories with status
`Verified Signatory` or `In Renewal`, built by `scripts/dev/refresh_factcheckers.py`),
`data/factcheck-ratings.json` (rating classes over normalised text, several languages) and
`data/factcheck-generic-slugs.json` (the last path segments that never name one article, and the
minimum slug length, for the same-article rule of ADR-0031 section 2, M6-27).
The rating table also lists the words that say a picture is fake, AI-made, edited or staged
(`fakery_claims`, M10-02), read on the claim a review checked, not on its rating.
`factcheck.py` uses them for display; the `FACTCHECK_MATCH` predicate of M5-04 and the
`FACTCHECK_AI` and `FACTCHECK_EDIT` predicates of M6-18 (ADR-0030 section 3) decide with them.

Meaning: a listed publisher is a signatory of the IFCN Code of Principles on the table's date;
it says nothing about whether one review is right. A rating class is a match of fixed patterns
in the publisher's own words; patterns cannot read a sentence, so the classes err towards no
class (an excluding or ambiguous word anywhere in the rating wins).
"""

import functools
import html
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

from irr_common.hashing import sha256_bytes
from irr_common.origin import domain_origin, extractor
from irr_common.textnorm import normalize_text
from irr_common.untrusted import strip_invisible
from irr_common.urlforms import ascii_host, plain_host

__all__ = [
    "AI_GENERATED",
    "ALTERED",
    "FACTCHECKERS_PATH",
    "FALSE_CONTEXT",
    "GENERIC_SLUGS_PATH",
    "RATINGS_PATH",
    "RATING_CLASSES",
    "SITES_PATH",
    "TRUE_RATINGS",
    "Publisher",
    "SlugTable",
    "claims_fakery",
    "classify_rating",
    "denies",
    "factcheckers_sha256",
    "generic_slugs",
    "generic_slugs_sha256",
    "is_article_slug",
    "load_sites",
    "publisher_domains",
    "publisher_for",
    "ratings_sha256",
    "states_true",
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
# The languages of the ratings table; `fakery_claims` names no other.
RATING_LANGUAGES = frozenset({"en", "es", "fr", "de", "pt", "uk"})
# The whole ratings that support a text claim (M9-07, `states_true`), as `normalize_text` writes
# them. "Correct attribution" is left out: it says who said something, not that it is true.
TRUE_RATINGS = frozenset(
    {
        *("true", "mostly true", "largely true", "correct", "mostly correct", "largely correct"),
        *("accurate", "mostly accurate", "largely accurate"),
        *("this is true", "this is correct", "the claim is true", "the claim is correct"),
        *("verdadero", "mayormente verdadero"),
        *("vrai", "plut\u00f4t vrai"),
        *("richtig", "gr\u00f6sstenteils richtig", "\u00fcberwiegend richtig"),
        *("verdadeiro", "majoritariamente verdadeiro"),
        "\u043f\u0440\u0430\u0432\u0434\u0430",
    }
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


@functools.cache
def publisher_domains() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """The listed fact-checkers with two or more registrable domains, as (name, domains), sorted:
    pages on these domains are one publisher's, so they are one origin in claims mode (ADR-0038
    section 1).

    An entry's host on a shared domain (`poligrafo.sapo.pt`) is left out: the origin of its pages
    names the shared domain, which is not the publisher's. A publisher that is missing here can
    still own several sites; the table lists only what the IFCN page names."""
    data: Any = json.loads(FACTCHECKERS_PATH.read_bytes())
    table = _factcheckers()[0]
    found: list[tuple[str, tuple[str, ...]]] = []
    for entry in data["publishers"]:
        own = {
            domain
            for domain in entry["domains"]
            if table[domain].name == entry["name"]  # a domain two entries share is the first's
            and domain_origin(f"https://{domain}/") == f"domain:{domain}"
        }
        if len(own) > 1:
            found.append((entry["name"], tuple(sorted(own))))
    return tuple(sorted(found))


def _host(url: str) -> str | None:
    try:
        parts = urlsplit(plain_host(url))
        host = (parts.hostname or "").rstrip(".").lower()
        if parts.scheme.lower() not in ("http", "https") or not host:
            return None
        # As the origin names the site: a look-alike with a sharp s is not the listed one (ADR-0038
        # section 4).
        named = ascii_host(host).lower()
    except ValueError, UnicodeError:
        return None
    # A-labels (`xn--...`) are compared as written, never decoded: a label such as
    # `xn--fullfact-` decodes to plain `fullfact` without being that name, so decoding would
    # let another host pass for a listed one. The table holds ASCII names only.
    return named if _HOST_RE.fullmatch(named) else None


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


@dataclass(frozen=True)
class RatingTable:
    """`data/factcheck-ratings.json` compiled: the excluding classes in the table's order, one
    pattern per class, the `denials` and `fakery_claims` patterns, and the file's sha256."""

    excluding: tuple[str, ...]
    classes: dict[str, re.Pattern[str]]
    denials: re.Pattern[str]
    fakery_claims: re.Pattern[str]
    sha256: str


def _fakery_patterns(found: object) -> dict[str, Any]:
    """The table's `fakery_claims`, checked: lists of patterns under the table's languages, none
    empty (`_compile` refuses an empty pattern)."""
    if not isinstance(found, dict):
        raise _broken(RATINGS_PATH, "has no `fakery_claims` patterns")
    for language, patterns in found.items():
        if language not in RATING_LANGUAGES:
            raise _broken(RATINGS_PATH, f"names the language {language!r} in `fakery_claims`")
        if not isinstance(patterns, list) or not patterns:
            raise _broken(RATINGS_PATH, f"has no `fakery_claims` list for {language!r}")
        if not all(isinstance(p, str) for p in patterns):
            raise _broken(RATINGS_PATH, f"holds a `fakery_claims` pattern of {language!r}, no text")
    return found


@functools.cache
def _ratings() -> RatingTable:
    blob = RATINGS_PATH.read_bytes()
    data: Any = json.loads(blob)
    excluding = tuple(data["excluding"])
    classes: dict[str, Any] = data["classes"]
    if set(classes) != {FALSE_CONTEXT, *excluding} or set(classes) != RATING_CLASSES:
        raise _broken(RATINGS_PATH, "names other classes than false_context and `excluding`")
    if not isinstance(data.get("denials"), dict):
        raise _broken(RATINGS_PATH, "has no `denials` patterns")
    return RatingTable(
        excluding=excluding,
        classes={name: _compile(by_language) for name, by_language in classes.items()},
        denials=_compile(data["denials"]),
        fakery_claims=_compile(_fakery_patterns(data.get("fakery_claims"))),
        sha256=sha256_bytes(blob),
    )


def ratings_sha256() -> str:
    """The sha256 of `data/factcheck-ratings.json`."""
    return _ratings().sha256


def _normal_rating(text: str) -> str:
    return normalize_text(strip_invisible(text.replace("\n", " ").replace("\t", " ")))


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
    clean = _normal_rating(text)
    if not clean:
        return None
    table = _ratings()
    for name in table.excluding:
        if table.classes[name].search(clean):
            if name in (AI_GENERATED, ALTERED) and table.denials.search(clean):
                return "ambiguous"  # ADR-0030 section 11: a denial of an AI origin or an edit
            return name
    return FALSE_CONTEXT if table.classes[FALSE_CONTEXT].search(clean) else None


def claims_fakery(text: object) -> bool:
    """Whether the claim a review checked (`claimReviewed`) says that something is fake, AI-made,
    edited or staged (ADR-0038 section 3): the text, normalised as a rating is, matches a pattern
    of the classes `ai_generated` or `altered`, or of the table's `fakery_claims`, in any of its
    languages, as written or with its HTML character references decoded (a site may escape its
    markup: "l&#8217;IA"). A "false" rating of such a claim says that the picture is genuine, not
    that its context is false.

    True says only that the claim holds one of the words: "The photo shows fake ballots" does
    too. False does not say that the claim is about a context: a fakery claim in other words
    ("filmed in front of a green screen") is not found. False for a value that is not text."""
    if not isinstance(text, str):
        return False
    spellings = {_normal_rating(text), _normal_rating(html.unescape(text))}
    table = _ratings()
    return any(
        pattern.search(clean) is not None
        for clean in spellings
        for pattern in (table.classes[AI_GENERATED], table.classes[ALTERED], table.fakery_claims)
    )


def states_true(text: object) -> bool:
    """Whether a rating says "true" and nothing else (M9-07): the whole text, normalised as
    quotes are and without its closing punctuation, is one of `TRUE_RATINGS`.
    `classify_rating` finds the words of its `true` class anywhere, so it also gives `true` to
    "Not true", "Half-true" and "The correct figure is 85": for a picture that class only
    withholds a tag, but for a text claim a true rating supports.

    False says only that the rating is not one of those texts, not that it is false.
    """
    if not isinstance(text, str) or len(text) > MAX_RATING_CHARS:
        return False
    return _normal_rating(text).rstrip(" .!") in TRUE_RATINGS


def denies(text: object) -> bool:
    """Whether a rating holds a word of the table's `denials` ("baseless", "wrongly", ...).
    `classify_rating` reads them for an AI origin and an edit only; a rating that counts against
    a text claim reads them for every false class (M9-07), so "Claims that this is false are
    baseless" gives no tag. The words are English, and other denials ("Nothing false here") are
    not found."""
    if not isinstance(text, str) or len(text) > MAX_RATING_CHARS:
        return False
    return _ratings().denials.search(_normal_rating(text)) is not None


@dataclass(frozen=True)
class SlugTable:
    """`data/factcheck-generic-slugs.json` (ADR-0031 section 2): the minimum length of an
    article slug, the generic last segments, the page extensions removed before comparing
    with them, and the prefixes that are generic when followed by digits only."""

    minimum: int
    generic: frozenset[str]
    extensions: tuple[str, ...]
    prefixes: tuple[str, ...]


@functools.cache
def _generic_slugs() -> tuple[SlugTable, str]:
    blob = GENERIC_SLUGS_PATH.read_bytes()
    return _parse_generic_slugs(json.loads(blob)), sha256_bytes(blob)


def _words(data: dict[str, Any], key: str) -> list[str]:
    """The list `data[key]` of non-empty, lower-case, unpadded strings without a `/`."""
    found = data.get(key)
    if not isinstance(found, list):
        raise _broken(GENERIC_SLUGS_PATH, f"has no `{key}` list")
    for word in found:
        if (
            not isinstance(word, str)
            or not word
            or word != word.lower()
            or "/" in word
            or word.strip() != word
        ):
            raise _broken(GENERIC_SLUGS_PATH, f"holds the {key} entry {word!r}")
    return found


def _parse_generic_slugs(data: Any) -> SlugTable:
    """The `SlugTable` of a parsed `irr.factcheck-generic-slugs/1` table; raises a
    broken-install error for any other shape (a missing key, a minimum that is not a positive
    integer, an entry that is empty, not lower case, padded or holds a `/`, an extension that
    does not start with a dot)."""
    if not isinstance(data, dict) or data.get("schema") != "irr.factcheck-generic-slugs/1":
        raise _broken(GENERIC_SLUGS_PATH, "is not irr.factcheck-generic-slugs/1")
    minimum = data.get("min_slug_chars")
    if type(minimum) is not int or minimum < 1:
        raise _broken(GENERIC_SLUGS_PATH, f"holds the minimum {minimum!r}")
    extensions = _words(data, "extensions")
    if any(not e.startswith(".") or len(e) < 2 for e in extensions):
        raise _broken(GENERIC_SLUGS_PATH, "holds an extension without a leading dot")
    return SlugTable(
        minimum=minimum,
        generic=frozenset(_words(data, "generic")),
        extensions=tuple(extensions),
        prefixes=tuple(_words(data, "numbered_prefixes")),
    )


def generic_slugs() -> tuple[int, frozenset[str]]:
    """`(min_slug_chars, generic)` of `data/factcheck-generic-slugs.json` (`is_article_slug`
    applies the whole table)."""
    table = _generic_slugs()[0]
    return table.minimum, table.generic


_UNSAFE_DECODED = re.compile(r"[/\\\s\x00-\x1f\x7f-\x9f]")
# Control, format (zero-width, soft hyphen), separator, surrogate, private-use and unassigned
# characters: a decoded segment holding one is no slug (M6-27 decision 9).
_UNSAFE_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Cn", "Zs", "Zl", "Zp"})


def _stems(folded: str, extensions: tuple[str, ...]) -> set[str]:
    """`folded`, its part before a `;` path parameter, and each of them with listed page
    extensions removed from the end one after another (`x.php.html`, `x.php`, `x`)."""
    found: set[str] = set()
    pending = [folded, folded.split(";", 1)[0]]
    while pending:
        stem = pending.pop()
        if stem in found:
            continue
        found.add(stem)
        pending.extend(stem.removesuffix(e) for e in extensions if stem.endswith(e))
    return found


def is_article_slug(segment: str) -> bool:
    """Whether a last path segment, as written in a URL, is an article slug by
    `data/factcheck-generic-slugs.json` (ADR-0031 section 2). The segment is percent-decoded
    (UTF-8) first: one that does not decode, or decodes to a slash, a backslash, whitespace, a
    control, format (zero-width, soft hyphen), separator, private-use or unassigned character,
    is none. The decoded form must be at least `min_slug_chars` characters long, and its
    lower-cased form neither a generic segment nor a numbered prefix followed by ASCII digits
    only or by nothing (`comment-page-2`, `comment-page-`), also with a `;` path parameter cut
    off and with listed page extensions removed from its end, one after another.

    True says only that the segment is not known to be generic and is long enough to name one
    article; it does not say the slug is unique on its site (the stated cost of ADR-0031
    section 2). Every check can only narrow the same-article rule."""
    try:
        decoded = unquote(segment, encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        return False
    if not decoded or _UNSAFE_DECODED.search(decoded):
        return False
    if any(unicodedata.category(c) in _UNSAFE_CATEGORIES for c in decoded):
        return False
    table = _generic_slugs()[0]
    if len(decoded) < table.minimum:
        return False
    folded = decoded.lower()
    stems = _stems(folded, table.extensions)
    if stems & table.generic:
        return False
    return not any(
        stem.startswith(prefix) and _digits_or_none(stem[len(prefix) :])
        for stem in stems
        for prefix in table.prefixes
    )


def _digits_or_none(rest: str) -> bool:
    """`rest` is empty or ASCII digits only (a numbered prefix's page number)."""
    return not rest or (rest.isascii() and rest.isdigit())


def generic_slugs_sha256() -> str:
    """The sha256 of `data/factcheck-generic-slugs.json`: which slug table a record was made
    with (`tools.factcheck_slugs_sha256` of `irr.match/1`)."""
    return _generic_slugs()[1]


@functools.cache
def load_sites() -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """`(name, domain, languages)` of each entry of `data/factcheck-sites.json`, in file order:
    the publishers `factcheck.py links` builds a `site:` search for."""
    data: Any = json.loads(SITES_PATH.read_text(encoding="utf-8"))
    return tuple(
        (str(site["name"]), str(site["domain"]), tuple(site["languages"])) for site in data["sites"]
    )
