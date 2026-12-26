"""The forms a URL takes in a record, stdlib only (moved from `http.py` and `fetch.py` in M9-04
so `board.py`, which does not load the HTTP client, applies the same rules).

- `SECRET_PARAMS`: query names whose values are secrets (case-insensitive); `http.record_url`
  and `http.redact_url` redact them, and a claims-mode input URL may not carry them.
- `carries_secret`: user info or a secret parameter in a URL (or a URL that does not parse).
- `ascii_host`: a host in the `xn--` form the HTTP client connects to, `\u00df` and `\u03c2` kept as
  letters of their own (also the name `origin.py` credits a page to, ADR-0038 section 4).
- `plain_host`: a URL whose host writes every capital sigma as `\u03c3`, the form the HTTP client
  requests and every reader of a host starts from.
- `web_host`: the host of an http(s) URL as the origin names it, for looking a site up in a
  bundled list (moved from `factcheck_rules.py` in M11-01).
- `ascii_url`: a URL percent-encoded down to visible ASCII, an IDN host in its `xn--` form (the
  one the HTTP client connects to, also for `ß` and `ς`): the
  form `fetch.py` records (`fetch.safe_url`, which also bounds its length).

A form says how a URL is written in a record, not what it points to or whether it works.
"""

import encodings.idna
import re
import unicodedata
from urllib.parse import parse_qsl, quote, urlsplit

__all__ = [
    "KEPT_LETTERS",
    "SECRET_PARAMS",
    "URL_SAFE",
    "ascii_host",
    "ascii_url",
    "carries_secret",
    "plain_host",
    "plain_sigmas",
    "web_host",
]

SECRET_PARAMS = frozenset({"key", "api_key", "apikey", "token", "access_token", "secret"})

# Characters `ascii_url` keeps as they are (reserved and unreserved characters of RFC 3986, and
# `%` so an already encoded URL is not encoded twice).
URL_SAFE = ":/?#[]@!$&'()*+,;=%~-._"


def carries_secret(url: str) -> bool:
    """Whether `url` carries user info (`user:pw@host`) or a query parameter named in
    SECRET_PARAMS; True for a URL that does not parse (its parts cannot be told)."""
    try:
        parts = urlsplit(url)
        names = [name for name, _ in parse_qsl(parts.query, keep_blank_values=True)]
    except ValueError:
        return True
    return "@" in parts.netloc or any(name.lower() in SECRET_PARAMS for name in names)


# The letters IDNA 2008, which the HTTP client connects by, keeps, and Python's `idna` codec
# (IDNA 2003) maps to others (`ß` to `ss`): the codec would name another host than the one asked.
KEPT_LETTERS = "\u00df\u03c2"
_DOTS = ".\u3002\uff0e\uff61"  # what IDNA reads as a dot
_MAX_LABEL = 63  # characters of a DNS label


def plain_sigmas(text: str) -> str:
    """`text` with every sigma but a written final one (`\u03c2`) as `\u03c3`, as browsers map a
    host: Python's `lower` writes a capital sigma at the end of a word as `\u03c2`, and NFKC the
    lunate and mathematical ones, which would name another site."""
    if text.isascii():
        return text
    return "".join(
        "\u03c3"
        if ch != "\u03c2" and unicodedata.normalize("NFKC", ch).casefold() == "\u03c3"
        else ch
        for ch in text
    )


def plain_host(url: str) -> str:
    """`url` with `plain_sigmas` applied to its host alone; unchanged when it does not parse. To be
    called before a host is lower-cased: the page requested, recorded and credited is then one."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    user, at, host = parts.netloc.rpartition("@")
    plain = plain_sigmas(host)
    return url if plain == host else parts._replace(netloc=f"{user}{at}{plain}").geturl()


def _prepared(label: str) -> str:
    """`label` as the `idna` codec prepares it (case, compatibility forms, characters that name
    nothing), the letters of `KEPT_LETTERS` left as they are."""
    pieces = re.split(f"([{KEPT_LETTERS}])", label)
    text = "".join(p if p in KEPT_LETTERS else encodings.idna.nameprep(p) for p in pieces)
    return unicodedata.normalize("NFKC", text)


def _kept_label(label: str) -> str:
    """The A-label of a label with a letter of `KEPT_LETTERS`. Raises UnicodeError when it has
    none."""
    prepared = _prepared(label)
    encoded = "xn--" + prepared.encode("punycode").decode("ascii")
    if (
        # The codec knows Unicode 3.2 only, so NFKC can write a letter it would still change: such
        # a label has no single A-label.
        _prepared(prepared) != prepared
        or prepared.startswith("xn--")
        or any(dot in prepared for dot in _DOTS)
        or len(encoded) > _MAX_LABEL
    ):
        raise UnicodeError(f"{label!r} has no xn-- form")
    return encoded


def ascii_host(host: str) -> str:
    """The lower-case `host` in its `xn--` form, label by label. A label with a letter of
    `KEPT_LETTERS` keeps it, as IDNA 2008 does, so a look-alike of a listed site
    (`le\u00dfurligneurs.eu`) never takes its name. Raises UnicodeError for a host with no such
    form."""
    if not any(letter in host for letter in KEPT_LETTERS):
        return host.encode("idna").decode("ascii")
    labels = re.split(f"[{_DOTS}]", host)
    if not all(labels[:-1]):  # as the codec: only a trailing dot may leave an empty label
        raise UnicodeError(f"{host!r} has an empty label")
    return ".".join(
        _kept_label(label)
        if any(letter in label for letter in KEPT_LETTERS)
        else label.encode("idna").decode("ascii")
        for label in labels
    )


_HOST_RE = re.compile(r"^[a-z0-9.-]+$")


def web_host(url: str) -> str | None:
    """The host of an absolute http or https `url` in lower-case ASCII, without user info, port or
    trailing dot, or None. For comparing a page's site with a bundled list of ASCII names."""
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
    # let another host pass for a listed one. The lists hold ASCII names only.
    return named if _HOST_RE.fullmatch(named) else None


def ascii_url(url: str) -> str | None:
    """`url` percent-encoded down to visible ASCII, an IDN host in its `xn--` form, or None when
    its host cannot be encoded. Encoding instead of removing keeps the URL pointing at the same
    resource while hidden or look-alike characters become visible (`%E2%80%AE`)."""
    try:
        url = plain_host(url)
        parts = urlsplit(url)
        host = parts.hostname or ""
        named = ascii_host(host) if host and not host.isascii() else host
    except ValueError, UnicodeError:
        return None
    if named != host:  # an IDN host in its `xn--` form names the same host
        netloc = named + (f":{parts.port}" if parts.port else "")
        url = parts._replace(netloc=netloc).geturl()
    return quote(url, safe=URL_SAFE)
