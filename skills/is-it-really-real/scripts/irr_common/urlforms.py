"""The forms a URL takes in a record, stdlib only (moved from `http.py` and `fetch.py` in M9-04
so `board.py`, which does not load the HTTP client, applies the same rules).

- `SECRET_PARAMS`: query names whose values are secrets (case-insensitive); `http.record_url`
  and `http.redact_url` redact them, and a claims-mode input URL may not carry them.
- `carries_secret`: user info or a secret parameter in a URL (or a URL that does not parse).
- `ascii_url`: a URL percent-encoded down to visible ASCII, an IDN host in its `xn--` form (the
  one the HTTP client connects to, also for `ß` and `ς`): the
  form `fetch.py` records (`fetch.safe_url`, which also bounds its length).

A form says how a URL is written in a record, not what it points to or whether it works.
"""

import re
import unicodedata
from urllib.parse import parse_qsl, quote, urlsplit

__all__ = ["SECRET_PARAMS", "URL_SAFE", "ascii_url", "carries_secret"]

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
_DEVIATIONS = "\u00df\u03c2"


def _ascii_host(host: str) -> str:
    """The lower-case `host` in its `xn--` form, label by label. A label with a letter of
    `_DEVIATIONS` is encoded as it is (`xn--` and punycode), so a look-alike of a listed site
    (`le\u00dfurligneurs.eu`) never takes its name. Raises UnicodeError for a host with no such
    form."""
    if not any(letter in host for letter in _DEVIATIONS):
        return host.encode("idna").decode("ascii")
    labels = re.split("[.\u3002\uff0e\uff61]", host)
    return ".".join(
        "xn--" + unicodedata.normalize("NFKC", label).encode("punycode").decode("ascii")
        if any(letter in label for letter in _DEVIATIONS)
        else label.encode("idna").decode("ascii")
        for label in labels
    )


def ascii_url(url: str) -> str | None:
    """`url` percent-encoded down to visible ASCII, an IDN host in its `xn--` form, or None when
    its host cannot be encoded. Encoding instead of removing keeps the URL pointing at the same
    resource while hidden or look-alike characters become visible (`%E2%80%AE`)."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        ascii_host = _ascii_host(host) if host and not host.isascii() else host
    except ValueError, UnicodeError:
        return None
    if ascii_host != host:  # an IDN host in its `xn--` form names the same host
        netloc = ascii_host + (f":{parts.port}" if parts.port else "")
        url = parts._replace(netloc=netloc).geturl()
    return quote(url, safe=URL_SAFE)
