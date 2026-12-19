"""The forms a URL takes in a record, stdlib only (moved from `http.py` and `fetch.py` in M9-04
so `board.py`, which does not load the HTTP client, applies the same rules).

- `SECRET_PARAMS`: query names whose values are secrets (case-insensitive); `http.record_url`
  and `http.redact_url` redact them, and a claims-mode input URL may not carry them.
- `carries_secret`: user info or a secret parameter in a URL (or a URL that does not parse).
- `ascii_url`: a URL percent-encoded down to visible ASCII, an IDN host in its `xn--` form: the
  form `fetch.py` records (`fetch.safe_url`, which also bounds its length).

A form says how a URL is written in a record, not what it points to or whether it works.
"""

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


def ascii_url(url: str) -> str | None:
    """`url` percent-encoded down to visible ASCII, an IDN host in its `xn--` form, or None when
    its host cannot be encoded. Encoding instead of removing keeps the URL pointing at the same
    resource while hidden or look-alike characters become visible (`%E2%80%AE`)."""
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        ascii_host = host.encode("idna").decode("ascii") if host and not host.isascii() else host
    except ValueError, UnicodeError:
        return None
    if ascii_host != host:  # an IDN host in its `xn--` form names the same host
        netloc = ascii_host + (f":{parts.port}" if parts.port else "")
        url = parts._replace(netloc=netloc).geturl()
    return quote(url, safe=URL_SAFE)
