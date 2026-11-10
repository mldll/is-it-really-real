"""Origin keys of evidence and origin merges (EVIDENCE-RULES section 5).

An origin says where an item's information comes from; items sharing an origin are not
independent. Each source must have exactly one spelling, otherwise one source under two
spellings would count twice. `normalize_origin` defines that canonical form and the board
refuses (at add time and at load) any origin that is not in it.

Registrable domains come from tldextract's bundled Public Suffix List snapshot, ICANN section
only, with no network fetch and no cache on disk. Hosts under a private suffix (`github.io`,
`blogspot.com`) therefore collapse to that suffix's owner domain: separate sites there count as
one origin, which can understate independence but never overstates it. Internationalised
names (and `xn--` A-labels, decoded first) are converted with Python's IDNA 2003 codec
(`fa\u00df.de` and `xn--fa-hia.de` both become `fass.de`, unlike browsers), which can merge
distinct sources but gives one source one key. tldextract is pinned exactly (`pyproject.toml`
and every script header that needs it): a newer suffix list can change the canonical form of a
rare domain, and a board whose stored origins are no longer canonical does not load. The list
therefore changes only with a skill release that bumps the pin.
"""

import functools
import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

import tldextract

from irr_common.cli import BadInputError

__all__ = [
    "ORIGIN_FORMS",
    "archived_url",
    "check_origin",
    "domain_origin",
    "extractor",
    "normalize_origin",
]

ORIGIN_FORMS = (
    "subject",
    "agent",
    "domain:<registrable domain>",
    "account:<platform>/<handle>",
    "service:<name>",
)
_ORIGIN_MAX = 200
# Platform and service names: words of [a-z0-9] joined by single hyphens. No dots or
# underscores, so `x.com`, `open_meteo` and `open-meteo.com` are refused rather than becoming
# second spellings of `x` and `open-meteo`. Aliases (`twitter` vs `x`) are not resolved.
_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_NAME_RULE = "words of a-z and 0-9 joined by single hyphens, no dots or underscores"
_HANDLE_RE = re.compile(r"^[\w.@-]+$")  # Unicode letters/digits, `_`, `.`, `@`, `-`
_HOST_RE = re.compile(r"^[a-z0-9.-]+$")


@functools.cache
def extractor() -> tldextract.TLDExtract:
    """The shared offline extractor: bundled suffix list, no fetch, no cache directory."""
    return tldextract.TLDExtract(
        cache_dir=None,
        suffix_list_urls=(),
        fallback_to_snapshot=True,
        include_psl_private_domains=False,
    )


def _registrable_domain(value: str) -> str:
    """Return the registrable domain (ASCII, lowercase) of a host or URL, or raise ValueError."""
    if any(ch.isspace() for ch in value):
        raise ValueError("a domain must not contain whitespace")
    try:
        host = urlsplit(value if "://" in value else f"//{value}").hostname or ""
    except ValueError as err:  # malformed IPv6 brackets, invalid port
        raise ValueError(f"no host in {value!r}") from err
    host = host.rstrip(".")
    if not host:
        raise ValueError(f"no host in {value!r}")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError(f"{host} is an IP address, not a registrable domain")
    try:
        # A-labels (`xn--...`) are decoded first, so a name and its A-label get one key.
        labels = [
            label[4:].encode("ascii").decode("punycode") if label.startswith("xn--") else label
            for label in host.split(".")
        ]
        host = ".".join(labels).encode("idna").decode("ascii").lower()
    except UnicodeError as err:
        raise ValueError(f"{host!r} is not a valid domain name") from err
    if not _HOST_RE.fullmatch(host):
        raise ValueError(f"{host!r} is not a valid domain name")
    domain = extractor()(host).top_domain_under_public_suffix
    if not domain:
        raise ValueError(f"{host} has no registrable domain (a public suffix or a local name)")
    return domain


def _normalize(raw: str) -> str:
    """Return the canonical origin key for `raw`; raise ValueError with the reason if invalid."""
    # NFKC again after lower-casing, so that normalising a canonical key changes nothing.
    text = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", raw).lower()).strip()
    if not text:
        raise ValueError("origin is empty")
    prefix, sep, rest = text.partition(":")
    if not sep:
        if prefix in ("subject", "agent"):
            return prefix
        raise ValueError(f"unknown origin {text!r}")
    rest = rest.strip()
    if prefix == "domain":
        key = f"domain:{_registrable_domain(rest)}"
    elif prefix == "account":
        platform, slash, handle = rest.partition("/")
        handle = handle.lstrip("@")
        if not slash or not _HANDLE_RE.fullmatch(handle):
            raise ValueError("an account origin is account:<platform>/<handle>")
        if not _NAME_RE.fullmatch(platform):
            raise ValueError(
                f"platform {platform!r} is not a valid name ({_NAME_RULE}; a name, not a "
                "domain: e.g. x, youtube, or mastodon with handle user@instance)"
            )
        key = f"account:{platform}/{handle}"
    elif prefix == "service":
        if not _NAME_RE.fullmatch(rest):
            raise ValueError(
                f"service {rest!r} is not a valid name ({_NAME_RULE}; e.g. open-meteo)"
            )
        key = f"service:{rest}"
    else:
        raise ValueError(f"unknown origin prefix {prefix!r}")
    if len(key) > _ORIGIN_MAX:
        raise ValueError(f"origin is longer than {_ORIGIN_MAX} characters")
    return key


def normalize_origin(raw: str) -> str:
    """Return the canonical origin key for `raw` (EVIDENCE-RULES section 5).

    Forms: `subject`, `agent`, `domain:<registrable domain>`, `account:<platform>/<handle>`,
    `service:<name>`. The result is lowercase; surrounding whitespace is dropped. A domain
    value may be a host or a URL: scheme, user, port, path, query and subdomains are dropped,
    internationalised names are converted to ASCII (`xn--`), and IP addresses, local names and
    bare public suffixes are refused. Leading `@` of an account handle are dropped. Platform and
    service names are words of `[a-z0-9]` joined by single hyphens (`x`, `open-meteo`), never
    domains (`x.com`) or underscore variants (`open_meteo`); aliases such as `twitter` for `x`
    are not resolved (docs/dev/IDEAS.md, I-001). No network access happens. Raises
    BadInputError (exit 2) naming the problem.

    The key identifies a source, not its reliability: two keys can still be copies of each
    other (declared with an origin merge).
    """
    try:
        return _normalize(raw)
    except ValueError as err:
        raise BadInputError(
            f"invalid origin {raw!r}: {err}", hint=f"use one of: {', '.join(ORIGIN_FORMS)}"
        ) from err


def check_origin(value: str) -> str:
    """Pydantic validator: return `value` if it is already canonical, else raise ValueError.

    Used when a board is loaded, so a hand-edited origin cannot form a second spelling.
    """
    canonical = _normalize(value)
    if canonical != value:
        raise ValueError(f"origin {value!r} is not normalised (expected {canonical!r})")
    return value


# A Wayback Machine capture path: /web/<timestamp of 1-14 digits><suffix such as id_>/<URL>.
_WAYBACK_PATH_RE = re.compile(r"^/web/[0-9]{1,14}[a-z_]*/(?P<archived>.+)$", re.IGNORECASE)
_WAYBACK_HOST = "web.archive.org"
_MAX_NESTING = 8


def _capture(url: str) -> str | None:
    """The archived URL of one capture URL (any user info, port or trailing dot on the host;
    an archived URL without a scheme is read as https), or None."""
    try:
        parts = urlsplit(url if "://" in url else f"https://{url}")
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or host != _WAYBACK_HOST:
        return None
    rest = parts.path + (f"?{parts.query}" if parts.query else "")
    found = _WAYBACK_PATH_RE.match(rest)
    return None if found is None else found.group("archived")


def archived_url(url: str) -> str | None:
    """The original URL of a Wayback Machine capture URL, or None for any other URL, the
    archive's own pages (help, search, calendars) included. A capture of a capture is unwrapped;
    the archived URL may lack its scheme."""
    if "://" not in url:
        return None
    found = None
    for _ in range(_MAX_NESTING):
        inner = _capture(url)
        if inner is None:
            break
        found = url = inner
    return found


def domain_origin(url: object) -> str | None:
    """The origin `domain:<registrable domain>` of a recorded URL, or None when `url` is not a
    string or has no registrable domain (an IP address, a local name, a bare public suffix).

    Used for origins the board derives from recorded final URLs (ADR-0015 section 3). The key
    names the site that published a copy, not the original author: a Wayback Machine capture
    (`https://web.archive.org/web/<timestamp>[suffix]/<URL>`) is the archived URL's domain, since
    the archive recorded the publisher's page and did not publish it (B-090, ADR-0023 section
    1.5); the archive's own pages stay `domain:archive.org`. Two accounts on one platform are one
    origin.
    """
    if not isinstance(url, str) or not url:
        return None
    archived = archived_url(url)
    try:
        return f"domain:{_registrable_domain(archived if archived is not None else url)}"
    except ValueError:
        return None
