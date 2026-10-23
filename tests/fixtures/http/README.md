# Recorded HTTP responses

`irr_common.http.HttpClient` replays the files in this directory when it runs offline
(`offline=True` or `IRR_OFFLINE=1`) with `fixtures_dir` (or `IRR_HTTP_FIXTURES`) pointing here.
Tests never touch the network; every response they need is recorded here or built in the test
with `httpx.MockTransport`.

## Format

One response is two files named by its **cache key**:

| File | Content |
|---|---|
| `<key>.body` | the response body, byte for byte |
| `<key>.json` | metadata (canonical JSON, see below) |

`<key>` = sha256 (hex) of `METHOD + "\n" + redacted URL with sorted query + "\n" + sha256(body)`,
where `body` is the request body (empty for GET; compact, key-sorted JSON for `post_json`).
`irr_common.http.cache_key(method, url, body)` computes it.

```json
{
  "bytes": 1234,
  "format": "irr.http-entry/1",
  "headers": {"content-type": "application/json", "date": "..."},
  "key": "<key>",
  "method": "GET",
  "recorded_at": "2026-01-01T12:00:00Z",
  "request_url": "https://api.example.org/v1/x?key=REDACTED&q=cats",
  "sha256": "<sha256 of the .body file>",
  "status": 200,
  "url": "https://api.example.org/v1/x?key=REDACTED&q=cats"
}
```

- `request_url` is the URL that was requested, `url` the final URL after redirects; both are
  redacted.
- `headers` keeps only `content-type`, `content-length`, `last-modified`, `date`, `etag`.
- An entry whose `.body` does not match `sha256` is ignored.
- The on-disk cache (`.irr-cache/`) uses the same format; offline replay ignores `recorded_at`.

## Secrets

Query parameters named `key`, `api_key`, `apikey`, `token`, `access_token` or `secret`
(case-insensitive) are stored as `REDACTED`, and request headers are never stored, so recordings
carry no credentials. Because redaction happens before the key is computed, a recording made
with a real key replays for any key.

## Recording

On a machine with network access (never in CI):

```python
from pathlib import Path
from irr_common.http import HttpClient

client = HttpClient(Path(".irr-cache"), record_dir=Path("tests/fixtures/http"))
client.get("https://archive.org/wayback/available", params={"url": "example.org"})
```

Then check the new files: no personal data, a plausible `recorded_at`, and a body small enough
to commit (trim large responses to what the test needs and re-record if necessary). Note the
service and recording date in the test that uses the fixture.
