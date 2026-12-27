"""Origin keys of evidence and origin merges (EVIDENCE-RULES section 5).

An origin says where an item's information comes from; items sharing an origin are not
independent. Each source must have exactly one spelling, otherwise one source under two
spellings would count twice. `normalize_origin` defines that canonical form and the board
refuses (at add time and at load) any origin that is not in it.

Registrable domains come from tldextract's bundled Public Suffix List snapshot, ICANN section
only, with no network fetch and no cache on disk. Hosts under a private suffix (`github.io`,
`blogspot.com`) therefore collapse to that suffix's owner domain: separate sites there count as
one origin, which can understate independence but never overstates it. Internationalised
names (and `xn--` A-labels, decoded first) are converted with Python's IDNA 2003 codec, which
gives one source one key. The letters `\u00df` and `\u03c2`, which that codec maps to `ss` and
`\u03c3`, are kept as IDNA 2008 and browsers keep them (`urlforms.ascii_host`): `fa\u00df.de` and
`xn--fa-hia.de` are both `xn--fa-hia.de`, another site than `fass.de` (ADR-0038 section 4), so one
owner who holds both names counts as two origins. tldextract is pinned exactly (`pyproject.toml`
and every script header that needs it): a newer suffix list can change the canonical form of a
rare domain, and a board whose stored origins are no longer canonical does not load. The list
therefore changes only with a skill release that bumps the pin.
"""

import contextlib
import functools
import ipaddress
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qsl, unquote, unquote_plus, urlsplit

import tldextract
from pydantic import ValidationError

from irr_common.cli import BadInputError
from irr_common.networks_model import Citation, InfluenceNetworks, Network, NetworkSource
from irr_common.urlforms import KEPT_LETTERS, ascii_host, plain_host, plain_sigmas, web_host

__all__ = [
    "ARCHIVE_TODAY_DOMAINS",
    "HIDDEN_ARCHIVE_DOMAINS",
    "NETWORKS_PATH",
    "NETWORK_PREFIX",
    "ORIGIN_FORMS",
    "NetworkMatch",
    "archived_url",
    "check_origin",
    "domain_origin",
    "extractor",
    "hidden_copy_url",
    "hidden_service",
    "hides_archived_url",
    "host_domain",
    "named_site",
    "network_of_domain",
    "network_of_url",
    "network_origin",
    "normalize_origin",
    "url_names_domain",
]

ORIGIN_FORMS = (
    "subject",
    "agent",
    "domain:<registrable domain>",
    "account:<platform>/<handle>",
    "service:<name>",
    "network:<id>",
)
NETWORK_PREFIX = "network:"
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


def _unpunycoded(host: str) -> str:
    """`host` with its `xn--` labels decoded. Raises UnicodeError for a broken one."""
    return ".".join(
        label[4:].encode("ascii").decode("punycode") if label.startswith("xn--") else label
        for label in host.split(".")
    )


def _registrable_domain(value: str) -> str:
    """Return the registrable domain (ASCII, lowercase) of a host or URL, or raise ValueError."""
    value = plain_sigmas(value)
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
        host = _unpunycoded(host)
        folded = plain_sigmas(host).lower()  # a capital sharp s becomes the letter
        kept = any(letter in folded for letter in KEPT_LETTERS)
        host = ascii_host(folded if kept else host).lower()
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
        # From `raw` again: the lower-casing above can write a final sigma that was not there.
        named = unicodedata.normalize("NFKC", plain_sigmas(raw)).partition(":")[2]
        key = f"domain:{_registrable_domain(named.strip())}"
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
    elif prefix == "network":
        if not _NAME_RE.fullmatch(rest):
            raise ValueError(
                f"network {rest!r} is not a valid id ({_NAME_RULE}; e.g. portal-kombat)"
            )
        key = f"network:{rest}"
    else:
        raise ValueError(f"unknown origin prefix {prefix!r}")
    if len(key) > _ORIGIN_MAX:
        raise ValueError(f"origin is longer than {_ORIGIN_MAX} characters")
    return key


def normalize_origin(raw: str) -> str:
    """Return the canonical origin key for `raw` (EVIDENCE-RULES section 5).

    Forms: `subject`, `agent`, `domain:<registrable domain>`, `account:<platform>/<handle>`,
    `service:<name>`, `network:<id>` (a listed influence network, derived by the board in
    claims mode, ADR-0036 section 4). The result is lowercase; surrounding whitespace is
    dropped. A domain value may be a host or a URL: scheme, user, port, path, query and
    subdomains are dropped, internationalised names are converted to ASCII (`xn--`; a name with
    `\u00df` or `\u03c2` is its own, never its `ss` or `\u03c3` spelling's), and IP
    addresses, local names and bare public suffixes are refused. Leading `@` of an account
    handle are dropped. Platform, service and network names are words of `[a-z0-9]` joined by
    single hyphens (`x`, `open-meteo`), never domains (`x.com`) or underscore variants
    (`open_meteo`); aliases such as `twitter` for `x` are not resolved (an alias table is
    parked as ideas). No network access happens. Raises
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
# ADR-0025 section 4 (B-161): the other web archives, a closed list. archive.today serves one
# archive under several domains (any host under them); its forms that carry the original URL
# are /<timestamp>/<URL> (a timestamp such as 2026.03.02-000000, 20260302000000 or 2026) and
# /o/<id>/<URL>. Archive-It serves captures on one host: /<collection>/<timestamp>/<URL>.
ARCHIVE_TODAY_DOMAINS = frozenset(
    {
        "archive.ph",
        "archive.is",
        "archive.li",
        "archive.today",
        "archive.vn",
        "archive.md",
        "archive.fo",
    }
)
# M5-08 (A-1): the FAQ (archive.ph/faq, checked in M5-07) also separates the date parts with
# `:`. Its `/newest/<URL>` and `/oldest/<URL>` stay out (A-2, M5-08 review): fetched, they lead
# to a capture whose own address is read; not redirected, the page may be archive.today's own
# "no capture" page, whose words are not the archived site's.
_ARCHIVE_TODAY_PATH_RE = re.compile(
    r"^/(?:[0-9]{4}[0-9.:-]{0,16}|o/[A-Za-z0-9]{1,32})/(?P<archived>.+)$"
)
_ARCHIVE_IT_HOST = "wayback.archive-it.org"
# M5-08 (A-3): Archive-It's "About Wayback URLs" also names an organisation in place of the
# collection (`/org-<number>/<timestamp>/<URL>`).
_ARCHIVE_IT_PATH_RE = re.compile(
    r"^/(?:[0-9]{1,10}|org-[0-9]{1,10})/[0-9]{1,14}[a-z_]*/(?P<archived>.+)$", re.IGNORECASE
)
# Archives whose capture URLs hide the original URL (ghostarchive.org/archive/<id>): no origin.
HIDDEN_ARCHIVE_DOMAINS = frozenset({"ghostarchive.org"})
# M9-05 (decided by the maintainer on 2026-12-19): two more web archives and three proxies that
# serve a site's page under their own host. Arquivo.pt: /wayback/<timestamp>[suffix]/<URL> and
# /noFrame/replay/<timestamp>[suffix]/<URL>. The Library of Congress web archive:
# /<collection>/<timestamp>[suffix]/<URL> (`all`, `legacy`, `lcwaNNNN`). The AMP cache
# (<encoded host>.cdn.ampproject.org) /c|v|i|r/[s/]<host>/<path>; Google's AMP viewer
# (google.com) /amp/[s/]<host>/<path>; the Google Translate proxy, whose one-label host under
# translate.goog encodes the site's host (`-` for `.`, `--` for `-`). M10-03: the viewer's `/amp/`
# and `/s/` are read in any letter case, the cache's path as written; the Translate proxy's
# parameters are read as Google documents them (`_translated_host`).
_ARQUIVO_HOSTS = frozenset({"arquivo.pt", "www.arquivo.pt"})
_ARQUIVO_PATH_RE = re.compile(
    r"^/(?:wayback|noFrame/replay)/[0-9]{1,14}[a-z_]*/(?P<archived>.+)$", re.IGNORECASE
)
_LOC_HOST = "webarchive.loc.gov"
_LOC_PATH_RE = re.compile(r"^/[a-z0-9_-]{1,32}/[0-9]{1,14}[a-z_]*/(?P<archived>.+)$", re.IGNORECASE)
_AMP_CACHE_DOMAIN = "cdn.ampproject.org"
_AMP_CACHE_PATH_RE = re.compile(r"^/[cvir]/(?:s/)?(?P<archived>[^/?#]+.*)$")
_GOOGLE_AMP_HOSTS = frozenset({"google.com", "www.google.com"})
_GOOGLE_AMP_PATH_RE = re.compile(r"^/amp/(?:s/)?(?P<archived>[^/?#]+.*)$", re.IGNORECASE | re.ASCII)
_TRANSLATE_DOMAIN = "translate.goog"
_TRANSLATE_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")
# M11-03 (ADR-0039 section 3): the UK Government Web Archive's captures
# (/ukgwa/<14 digits>[suffix]/<URL>), Arquivo.pt's extracted text (/textextracted?m=<URL>/<14
# digits>, read by `_extracted_text_url`), Jina Reader (r.jina.ai/<URL>) and Wikiwix's cache, whose
# address form is not documented, so it names no site. `_archive_host` finds these forms however
# the path is spelled (`_path_spellings`), and only a plain address inside one is read
# (`_PLAIN_ADDRESS_RE`, `_plainly_read`): any other gives no origin. On the hosts' other paths (Jina
# Reader has none) the page is the service's own.
_UKGWA_HOST = "webarchive.nationalarchives.gov.uk"
_UKGWA_FORM_RE = re.compile(r"^/+ukgwa/+[0-9]{14}[a-z_]*/", re.IGNORECASE | re.ASCII)
_UKGWA_PATH_RE = re.compile(
    r"^/+ukgwa/+[0-9]{14}[a-z_]*/(?P<archived>.+)$", re.IGNORECASE | re.ASCII
)
_ARQUIVO_TEXT_FORM_RE = re.compile(r"^/+textextracted(?![\w.-])", re.IGNORECASE | re.ASCII)
_ARQUIVO_TEXT_RE = re.compile(r"(?P<archived>.+)/[0-9]{14}")
_JINA_HOST = "r.jina.ai"
_JINA_PATH_RE = re.compile(r"^/(?P<archived>[^/?#]+.*)$")
_WIKIWIX_HOST = "archive.wikiwix.com"
_WIKIWIX_FORM_RE = re.compile(r"^/+cache(?![\w.-])", re.IGNORECASE | re.ASCII)
# An address as it is written plainly: `http` or `https` or no scheme, a dotted host without user
# info, `\\` or percent-encoding, a port. Whoever serves the copy reads any other as it likes.
_PLAIN_ADDRESS_RE = re.compile(
    r"(?:https?://)?(?=[^\s/?#\\@%:\[\].]+\.)[^\s/?#\\@%:\[\]]++(?::[0-9]{1,5})?(?:[/?#].*)?",
    re.IGNORECASE | re.DOTALL,
)
_DOT_SEGMENT_RE = re.compile(r"(?:^|[/\\])\.{1,2}(?:[/\\]|$)")
# The listed services with pages of their own, by host: an address there may be a copy or not.
_COPY_HOSTS = (
    _ARQUIVO_HOSTS | _GOOGLE_AMP_HOSTS | {_WAYBACK_HOST, _LOC_HOST, _UKGWA_HOST, _WIKIWIX_HOST}
)
_M11_FORMS = frozenset({"ukgwa", "arquivo-text", "jina", "wikiwix"})
# The forms whose other paths name no site (no origin); on the other archives' and Google's
# other paths the page is the archive's or Google's own.
_HIDING = _M11_FORMS | {"archive-today", "archive-it", "hidden", "amp-cache", "translate"}
_MAX_NESTING = 8
_SCHEME_RE = re.compile(r"^[a-z][a-z0-9+.-]*://", re.IGNORECASE)


def _unquoted(text: str) -> str:
    """`text` percent-decoded until it no longer changes (at most `_MAX_DECODES` times)."""
    for _ in range(_MAX_DECODES):
        text = unquote(text)
    return text


def _resolved(path: str) -> str:
    """`path` without its `.` and `..` segments, as the HTTP client requests it."""
    kept: list[str] = []
    for segment in path.split("/"):
        if segment == "..":
            kept = kept[:-1] or [""]
        elif segment != ".":
            kept.append(segment)
    return "/".join(kept)


def _path_spellings(path: str) -> tuple[str, ...]:
    """The paths a server may read in `path`, which the record keeps as typed: decoded by the
    server as typed or as the client sends it (dot segments resolved), and with the dot segments
    resolved that were percent-encoded until then."""
    typed, sent = unquote(path), unquote(_resolved(path))
    return typed, _resolved(typed), sent, _resolved(sent)


def _has_form(form: re.Pattern[str], path: str) -> bool:
    return any(form.match(spelling) for spelling in _path_spellings(path))


def _archive_host(url: str) -> tuple[str, str, str] | None:
    """(archive or proxy name, host, path with query) of an http(s) URL on a listed archive or
    proxy, else None. The host is lower-cased without user info, port or trailing dot."""
    try:
        parts = urlsplit(plain_host(url if "://" in url else f"https://{url}"))
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return None
    if not host.isascii():  # as `fetch.py` records it: `google\u3002com` is google.com
        with contextlib.suppress(UnicodeError):
            host = ascii_host(host).rstrip(".")
    if parts.scheme.lower() not in ("http", "https") or not host:
        return None
    rest = parts.path + (f"?{parts.query}" if parts.query else "")
    if host == _WAYBACK_HOST:
        return "wayback", host, rest
    if host == _ARCHIVE_IT_HOST:
        return "archive-it", host, rest
    if host in _ARQUIVO_HOSTS:
        text = _has_form(_ARQUIVO_TEXT_FORM_RE, parts.path)
        return "arquivo-text" if text else "arquivo", host, rest
    if host == _UKGWA_HOST and _has_form(_UKGWA_FORM_RE, parts.path):
        return "ukgwa", host, rest
    if host == _JINA_HOST:
        return "jina", host, rest
    if host == _WIKIWIX_HOST and _has_form(_WIKIWIX_FORM_RE, parts.path):
        return "wikiwix", host, rest
    if host == _LOC_HOST:
        return "loc", host, rest
    if host in _GOOGLE_AMP_HOSTS and parts.path.lower().startswith("/amp/"):
        return "google-amp", host, rest
    labels = host.split(".")
    tail = ".".join(labels[-2:])
    if tail in ARCHIVE_TODAY_DOMAINS:
        return "archive-today", host, rest
    if tail in HIDDEN_ARCHIVE_DOMAINS:
        return "hidden", host, rest
    if host == _AMP_CACHE_DOMAIN or host.endswith(f".{_AMP_CACHE_DOMAIN}"):
        return "amp-cache", host, rest
    if host.endswith(f".{_TRANSLATE_DOMAIN}"):
        return "translate", host, rest
    return None


def _decoded_label(label: str) -> str | None:
    """The host a translate.goog label spells by itself (`-` for `.`, `--` for `-`), or None when
    it spells no dotted name."""
    if "." in label or not _TRANSLATE_LABEL_RE.fullmatch(label) or "---" in label:
        return None
    decoded = "-".join(piece.replace("-", ".") for piece in label.split("--"))
    parts = decoded.split(".")
    if len(parts) < 2 or not all(parts) or any(p.startswith("xn-") for p in parts):
        return None  # not how the proxy spells an IDN label (`xn--`): not read (M9-05 review)
    return decoded


def _translated_host(host: str, rest: str) -> str | None:
    """The site's host that a translate.goog host encodes (`www-example--site-org` is
    `www.example-site.org`), or None when the copy names no site it can be read as: the host is
    not one label under translate.goog, or the label does not decode to a dotted name.

    Google documents the encoding
    (<https://developers.google.com/search/docs/appearance/ad-network-and-translation>, read
    2026-12-24). Two of its forms are not decoded (ADR-0038 section 5): a name too long for one
    label, whose start stands in the parameter `_x_tr_hp`, which whoever writes the address can
    set; and an internationalised name (flag `0` in `_x_tr_enc`, host prefix `0-`, or `1-0-`).
    The prefix `1-` is removed when `_x_tr_enc` holds the flag `1`. The parameters are read from
    `rest`, the address after the host: its query, and a query whose `?` is percent-encoded, as an
    address inside another one can carry it. Every occurrence counts, so a repeated parameter
    cannot hide another."""
    path, _, query = rest.partition("?")
    params = parse_qsl(query, keep_blank_values=True)
    params += parse_qsl(unquote(path).partition("?")[2], keep_blank_values=True)
    flags = {flag for name, value in params if name == "_x_tr_enc" for flag in value.split(",")}
    label = host.removesuffix(f".{_TRANSLATE_DOMAIN}")
    if any(name == "_x_tr_hp" for name, _ in params):
        return None
    if "0" in flags or label.startswith(("0-", "1-0-")):
        return None
    if "1" in flags:
        label = label.removeprefix("1-")
    return _decoded_label(label)


def _extracted_text_url(rest: str) -> str | None:
    """The archived URL that an Arquivo.pt `/textextracted` address names in its parameter `m`
    (`<URL>/<14 digits>`, plain or percent-encoded once), or None when it names none, or more than
    one: a repeated `m`, in any letter case, could show one site and serve another."""
    query = rest.partition("?")[2]
    named = [
        value for name, value in parse_qsl(query, keep_blank_values=True) if name in ("m", "M")
    ]
    match = _ARQUIVO_TEXT_RE.fullmatch(named[0]) if len(named) == 1 else None
    # A decoded space belongs to the path or the query; in the host it still names no site.
    return None if match is None else match.group("archived").replace(" ", "%20")


_PATH_FORMS = {
    "wayback": _WAYBACK_PATH_RE,
    "archive-it": _ARCHIVE_IT_PATH_RE,
    "archive-today": _ARCHIVE_TODAY_PATH_RE,
    "arquivo": _ARQUIVO_PATH_RE,
    "loc": _LOC_PATH_RE,
    "amp-cache": _AMP_CACHE_PATH_RE,
    "google-amp": _GOOGLE_AMP_PATH_RE,
    "ukgwa": _UKGWA_PATH_RE,
    "jina": _JINA_PATH_RE,
}


def _capture(url: str) -> str | None:
    """The archived URL of one capture URL of a listed archive or proxy (any user info, port or
    trailing dot on the host), or None."""
    found = _archive_host(url)
    if found is None:
        return None
    archive, host, rest = found
    if archive == "translate":
        site = _translated_host(host, rest)
        return None if site is None else f"https://{site}{urlsplit(url).path or '/'}"
    if archive == "arquivo-text":
        archived = _extracted_text_url(rest)
    else:
        pattern = _PATH_FORMS.get(archive)
        match = pattern.match(rest) if pattern is not None else None
        archived = None if match is None else match.group("archived")
    if archive in _M11_FORMS and (
        archived is None
        or not _PLAIN_ADDRESS_RE.fullmatch(archived)
        # The page asked for is not the one the address shows.
        or _DOT_SEGMENT_RE.search(_unquoted(rest.partition("?")[0]))
    ):
        return None
    # A `\` in the archived URL is read as `/`, as the URL Standard reads it in an http(s) URL
    # (and ADR-0025 section 5 in a request): `https://a.com\@b.org/x` is a.com's page, never
    # b.org's (M9-05 audit).
    return None if archived is None else archived.replace("\\", "/")


def archived_url(url: str) -> str | None:
    """The original URL of a capture URL of a listed web archive or proxy (ADR-0023 section 1.5,
    ADR-0025 section 4; M9-05), or None for any other URL, the archives' own pages (help,
    search, calendars) and forms that hide the original URL included. Listed: the Wayback
    Machine (`web.archive.org/web/<timestamp>[suffix]/<URL>`), archive.today under every domain
    in `ARCHIVE_TODAY_DOMAINS` (`/<timestamp>/<URL>` with `.`, `-` or `:` in the date,
    `/o/<id>/<URL>`), Archive-It
    (`wayback.archive-it.org/<collection or org-n>/<timestamp>/<URL>`), Arquivo.pt
    (`arquivo.pt/wayback/<timestamp>/<URL>`, `/noFrame/replay/<timestamp>/<URL>`, and the text it
    extracted, `/textextracted?m=<URL>/<timestamp>`), the Library of
    Congress (`webarchive.loc.gov/<collection>/<timestamp>/<URL>`), the UK Government Web Archive
    (`webarchive.nationalarchives.gov.uk/ukgwa/<14 digits>/<URL>`), and the proxies that serve a
    site's page under their own host: the AMP cache (`<x>.cdn.ampproject.org/c/s/<host>/...`,
    also `/v/`, `/i/`, `/r/`), Google's AMP viewer (`google.com/amp/s/<host>/...`, in any letter
    case), Jina Reader (`r.jina.ai/<URL>`) and the Google Translate proxy
    (`<encoded host>.translate.goog/<path>`, read as `https://<host>/<path>`; not a copy whose
    parameters say that its host is not the whole name, `_translated_host`). A capture of a
    capture, on the same archive or another, is unwrapped; the archived URL may lack its scheme.
    """
    if "://" not in url:
        return None
    found = None
    for _ in range(_MAX_NESTING):
        inner = _capture(url)
        if inner is None:
            break
        found = url = inner if _SCHEME_RE.match(inner) else f"https://{inner}"
    return found


def _too_deep(url: str) -> bool:
    """True when `url` is a capture nested deeper than `_MAX_NESTING` levels: what is left after
    unwrapping is still a capture, so the archived site is unknown."""
    archived = archived_url(url)
    return archived is not None and _capture(archived) is not None


def hides_archived_url(url: str) -> bool:
    """True for a URL of a listed archive or proxy that matches none of its forms carrying the
    original URL (ADR-0025 section 4; M9-05): a Ghostarchive page, an archive.today short link
    (`/<id>`) or any other archive.today or Archive-It path, any other AMP cache path, a Wikiwix
    cache page, an address of Jina Reader, of Arquivo.pt's extracted text or of a UK Government Web
    Archive capture that holds no plainly written address (M11-03), and a
    translate.goog copy whose site its host does not give. Such a copy names no original site, so it
    gets no origin (`ORIGIN_UNRESOLVED`); the archive or proxy did not publish it either. The other
    pages of the Wayback Machine, Arquivo.pt, the Library of Congress, the UK Government Web Archive
    and Wikiwix stay their own (`domain:archive.org`, `domain:arquivo.pt`, `domain:loc.gov`,
    `domain:nationalarchives.gov.uk`, `domain:wikiwix.com`), and Google's other pages
    `domain:google.com`."""
    found = _archive_host(url)
    return found is not None and found[0] in _HIDING and _capture(url) is None


def _reads_one_way(url: str) -> bool:
    """False when the path of `url` holds a dot segment, or when `url` is a copy whose site stands
    in its parameters (Arquivo.pt's extracted text, translate.goog) and percent-decoding it, once
    or more, gives another site or none: an encoded `&m=` or `&_x_tr_hp=` is no parameter as
    written."""
    try:
        path = _unquoted(urlsplit(url).path)
    except ValueError:
        return False  # a character of the host that reads as a delimiter once normalised (U+FF0F)
    if _DOT_SEGMENT_RE.search(re.sub(r"[\t\r\n]", "", path)):  # a URL parser drops these three
        return False
    found, inner = _archive_host(url), _capture(url)
    if found is None or inner is None or found[0] not in ("arquivo-text", "translate"):
        return True
    for _ in range(_MAX_DECODES):
        url = unquote(url)
        decoded = _capture(url)
        if decoded is None or _site_part(decoded) != _site_part(inner):
            return False
    return True


def _site_part(address: str) -> str:
    """The host of an address inside a copy, which may lack its scheme."""
    return web_host(address if _SCHEME_RE.match(address) else f"https://{address}") or ""


def _plainly_read(url: str) -> bool:
    """False when `url` is a copy on one of the readable services of M11-03 and an address inside
    it, at any depth, is not plainly written, or the innermost one is on a listed service
    (`_COPY_HOSTS`) without being a copy this module reads. The service gets the whole address as
    text and may decode or clean it, so such an address may well be a copy of some site's page
    there (`web.archive.org/web%2F2026%2Fhttps://...`)."""
    inside = False
    for _ in range(_MAX_NESTING + 1):
        found, inner = _archive_host(url), _capture(url)
        if inside and not (_PLAIN_ADDRESS_RE.fullmatch(url) and _reads_one_way(url)):
            return False
        if found is None or inner is None:
            return not (inside and web_host(url) in _COPY_HOSTS)
        inside = inside or found[0] in _M11_FORMS
        url = inner if _SCHEME_RE.match(inner) else f"https://{inner}"
    return True


def domain_origin(url: object) -> str | None:
    """The origin `domain:<registrable domain>` of a recorded URL, or None when `url` is not a
    string or has no registrable domain (an IP address, a local name, a bare public suffix).

    Used for origins the board derives from recorded final URLs (ADR-0015 section 3). The key
    names the site that published a copy, not the original author: a capture of a listed web
    archive or proxy (`archived_url`: the Wayback Machine, archive.today and others) is the archived
    URL's domain, since the archive recorded the publisher's page and did not publish it (B-090,
    ADR-0023 section 1.5; B-161, ADR-0025 section 4); the Wayback Machine's own pages stay
    `domain:archive.org`; a listed archive's URL that hides the original URL
    (`hides_archived_url`) gives None. Two accounts on one platform are one origin.
    """
    if not isinstance(url, str) or not url:
        return None
    archived = archived_url(url)
    source = archived if archived is not None else url
    if hides_archived_url(source) or _too_deep(url) or not _plainly_read(url):
        return None  # no archived site is named: never the archive's own domain
    try:
        return f"domain:{_registrable_domain(source)}"
    except ValueError:
        return None


def hidden_copy_url(url: object) -> str | None:
    """For a translate.goog copy that gives no origin because its parameters or prefix say that
    its host is not the whole name (`_translated_host`): the address its host spells by itself,
    without the query. None for every other URL.

    It is not the copy's own address: the name can be incomplete (`named_site` says where it may be
    used)."""
    if not isinstance(url, str) or domain_origin(url) is not None:
        return None
    source = archived_url(url) or url
    found = _archive_host(source)
    if found is None or found[0] != "translate":
        return None
    site = _decoded_label(found[1].removesuffix(f".{_TRANSLATE_DOMAIN}"))
    return None if site is None else f"https://{site}{found[2].partition('?')[0] or '/'}"


def hidden_service(url: object) -> str | None:
    """`domain:` of the service whose copy `url` is, when the copy has no origin and is on one of
    the forms of M11-03 (an older archive's copy of it too; of two such services the outer one):
    the origin it had before. None for every other URL. Only for the checks that refuse a merge."""
    if not isinstance(url, str) or domain_origin(url) is not None:
        return None
    for _ in range(_MAX_NESTING + 1):
        found = _archive_host(url)
        if found is not None and found[0] in _M11_FORMS:
            return f"domain:{_registrable_domain(found[1])}"
        inner = _capture(url)
        if inner is None:
            return None
        url = inner if _SCHEME_RE.match(inner) else f"https://{inner}"
    return None


def named_site(url: object) -> str | None:
    """The site a step of a redirect chain is on: its `domain_origin`, or for a translated copy
    without one the site its host spells (`hidden_copy_url`, at every level of a copy of a copy),
    so that a copy which lost its origin (ADR-0038 section 5) still counts against a merge. A copy
    without an origin on a service added in M11-03 counts as that service's own site, as before.

    Only for the checks that refuse a merge (an open redirect, a redirect hub), where a site named
    too often is the safe side. Never an item's origin."""
    for _ in range(_MAX_NESTING + 1):
        site = domain_origin(url)
        if site is not None:
            return site
        inner = hidden_copy_url(url)
        if inner is None:
            return hidden_service(url)
        url = inner
    return None


def host_domain(url: object) -> str | None:
    """The registrable domain of `url`'s own host (an archive's, not the archived site's), or
    None when `url` is not a string or its host has none. Used where the server that answered
    matters, not the site whose copy it served (ADR-0025 section 5)."""
    if not isinstance(url, str) or not url:
        return None
    try:
        return _registrable_domain(url)
    except ValueError:
        return None


# ADR-0025 section 5: what bounds a host label sequence in a URL part. `:` (a port), `@` (user
# info) and `\\` (read as `/` by browsers) bound a host as `/` does (M5-06 decision).
_HOST_BOUNDARY = "./?#=&;:@\\"
_MAX_DECODES = 4


def _decoded(text: str) -> str:
    """`text` percent-decoded until it no longer changes (at most `_MAX_DECODES` times, so a
    value encoded twice is read too), `+` read as a space, NFKC and casefolded."""
    for _ in range(_MAX_DECODES):
        decoded = unquote_plus(text)
        if decoded == text:
            break
        text = decoded
    # NFKC maps the full-width stop U+FF0E; IDNA (UTS 46) reads U+3002 and U+FF61 as dots too.
    return (
        unicodedata.normalize("NFKC", text).replace("\u3002", ".").replace("\uff61", ".").casefold()
    )


def _names(haystack: str, domain: str) -> bool:
    start = haystack.find(domain)
    while start != -1:
        end = start + len(domain)
        before = start == 0 or haystack[start - 1] in _HOST_BOUNDARY
        after = end == len(haystack) or haystack[end] in _HOST_BOUNDARY
        if before and after:
            return True
        start = haystack.find(domain, start + 1)
    return False


def url_names_domain(url: str, domain: str) -> bool:
    """True when the registrable `domain` (as in a `domain:` key, ASCII) occurs as a whole host
    label sequence in the path, query or fragment of `url` (ADR-0025 section 5): bounded by `.`,
    `/`, `?`, `#`, `=`, `&`, `;`, `:`, `@`, `\\` or the part's ends, after percent-decoding
    (repeated, so a value encoded twice is read), NFKC and casefolding; the domain's Unicode
    form is looked for too. The host of `url` itself is not read. True says the request named
    that site, as an open redirect's target is named, not that it was sent there."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    needles = {domain.casefold()}
    with contextlib.suppress(UnicodeError):
        # Not the `idna` codec: it refuses a name with a sharp s or a final sigma.
        needles.add(_unpunycoded(domain).casefold())
    haystacks = [_decoded(part) for part in (parts.path, parts.query, parts.fragment) if part]
    return any(_names(h, n) for h in haystacks for n in needles if n)


# ADR-0036 section 4 rule 1 (M9-05): the bundled influence-network lists.
NETWORKS_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "influence-networks.json"


@dataclass(frozen=True)
class NetworkMatch:
    """A listed domain and its network: `domain` is the table entry that matched (a registrable
    domain), `lists` the names of the lists that name it (in the file's
    order), `cited` the reports of a project-written entry."""

    network: str
    network_name: str
    domain: str
    lists: tuple[str, ...]
    cited: tuple[Citation, ...]

    @property
    def origin(self) -> str:
        """The origin key of the network, `network:<id>`."""
        return f"{NETWORK_PREFIX}{self.network}"

    def source(self, evidence: str) -> NetworkSource:
        """What the verdict reports about evidence item `evidence` on this listed domain."""
        return NetworkSource(
            evidence=evidence,
            domain=self.domain,
            network=self.network,
            network_name=self.network_name,
            lists=list(self.lists),
            cited=list(self.cited),
        )


def _broken(what: str) -> RuntimeError:
    return RuntimeError(f"broken skill install: {NETWORKS_PATH} {what}")


def _networks() -> InfluenceNetworks:
    try:
        return InfluenceNetworks.model_validate(json.loads(NETWORKS_PATH.read_bytes()))
    except (OSError, ValueError, ValidationError) as err:
        raise _broken(f"cannot be read: {err}") from err


def listed_network(network: str) -> Network | None:
    """The bundled network of the id `network` with its source lists, or None when no bundled list
    holds one. For attribution and credits (the report, M9-08)."""
    return next((n for n in _networks().networks if n.id == network), None)


@functools.cache
def _network_table() -> dict[str, NetworkMatch]:
    """The listed domains by registrable domain. An entry that is not a registrable domain (an
    exact host on a shared host) is refused as a broken install: a host below a registrable
    domain could only be matched where a page's URL is known, never through an origin key or a
    merge (decided by the maintainer on 2026-12-19, M9-05)."""
    data = _networks()
    table: dict[str, NetworkMatch] = {}
    for network in data.networks:
        names = {entry.id: entry.name for entry in network.lists}
        for entry in network.domains:
            try:
                domain = _registrable_domain(entry.domain)
            except ValueError as err:
                raise _broken(f"holds {entry.domain!r}: {err}") from err
            if domain != entry.domain:
                raise _broken(
                    f"holds {entry.domain!r}, which is not a registrable domain ({domain} is): "
                    "exact-host entries are not supported"
                )
            table[domain] = NetworkMatch(
                network=network.id,
                network_name=network.name,
                domain=entry.domain,
                lists=tuple(names[i] for i in entry.lists),
                cited=tuple(entry.cited),
            )
    return table


def network_of_domain(domain: str) -> NetworkMatch | None:
    """The listed influence network of a host or registrable domain, or None: a listed
    registrable domain lists every host under it (`france.news-pravda.com` under
    `news-pravda.com`).

    Listed means a bundled list (`data/influence-networks.json`) names the site as part of the
    network on the list's date. It says nothing about one page, and None says only that no
    bundled list names the site: the lists are as current as their sources."""
    try:
        registrable = _registrable_domain(domain)
    except ValueError:
        return None
    return _network_table().get(registrable)


def network_of_url(url: object) -> NetworkMatch | None:
    """The listed influence network of the site `url` is on (its `domain_origin`: a capture of a
    listed web archive or proxy is read as the archived URL), or None."""
    return network_origin(domain_origin(url))


def network_origin(origin: str | None) -> NetworkMatch | None:
    """The listed network of a `domain:` origin (ADR-0036 section 4 rule 1), or None; origins of
    other forms give None."""
    if origin is None or not origin.startswith("domain:"):
        return None
    return network_of_domain(origin.removeprefix("domain:"))
