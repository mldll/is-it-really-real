"""A synthetic Wayback scenario for `firstseen.py` tests, and its recorded responses (M3-04).

The responses follow the CDX server README (`output=json`, the first row names the fields) and
the availability API's documented shape, with synthetic URLs; they are written through
`HttpClient`'s own recording path (`record_dir`) from an `httpx.MockTransport`, so they are in
exactly the replay format of `tests/fixtures/http/README.md`. Real recordings come from a local
machine in M3-08 (cloud sessions cannot reach `web.archive.org`, B-009).

Regenerate with `uv run python -m tests.fixtures.wayback_fixtures` (then commit the changed
files); `tests/test_firstseen.py` checks that the committed files are current.
"""

import base64
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "is-it-really-real" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from irr_common.http import HttpClient  # noqa: E402
from irr_common.wayback import (  # noqa: E402
    availability_query_url,
    cdx_query_url,
    pagespeed_original,
)

RECORDINGS = ROOT / "tests" / "fixtures" / "http" / "wayback"
PUBLIC_IP = "93.184.216.34"
CDX_HEADER = ["timestamp", "statuscode", "digest"]


@dataclass(frozen=True)
class Copy:
    """One candidate of the scenario: its match class, URLs, bytes and what the archive holds."""

    id: str
    cls: str
    image_url: str
    page_url: str | None
    image_rows: tuple[tuple[str, str], ...]  # (timestamp, "same" | "other") of the image URL
    page_rows: tuple[str, ...]  # timestamps of the page URL
    covers_subject: bool = True
    recorded: bool = True  # False: no response recorded for its URLs (offline miss)
    declared: str | None = None  # the page's datePublished
    # (timestamp, "same" | "other") of the original name a mod_pagespeed name is derived from
    original_rows: tuple[tuple[str, str], ...] = ()

    @property
    def data(self) -> bytes:
        return f"synthetic image bytes of {self.id}".encode()

    @property
    def digest(self) -> str:
        return base64.b32encode(hashlib.sha1(self.data).digest()).decode("ascii")  # noqa: S324


COPIES = (
    Copy("M1", "recompressed", "https://img.site-a.com/a.jpg", "https://site-a.com/story",
         (("20190501120000", "same"), ("20210101000000", "same")), ("20190430080000",)),
    Copy("M2", "resized", "https://img.site-b.org/b.jpg", "https://site-b.org/post",
         (("20180101000000", "other"),), (), declared="2015-06-01T10:00:00Z"),
    Copy("M3", "crop", "https://c-site.net/c.jpg", "https://c-site.net/gallery",
         (("20150101000000", "same"),), ("20150101000000",), covers_subject=False),
    Copy("M4", "near_duplicate", "https://d-site.net/d.jpg", "https://d-site.net/x",
         (("20140101000000", "same"),), ()),
    Copy("M5", "edited", "https://e-site.net/e.jpg", "https://e-site.net/y",
         (("20160101000000", "same"),), ()),
    Copy("M6", "recompressed", "https://img.f-site.net/f.jpg", None, (), ()),
    Copy("M7", "different", "https://g-site.net/g.jpg", "https://g-site.net/z", (), ()),
    Copy("M8", "recompressed", "https://img.unrecorded.net/h.jpg", "https://unrecorded.net/p",
         (), (), recorded=False),
)  # fmt: skip

# M6-14 (G25, the keyed R5 shape): a review's copy served under its mod_pagespeed name. The
# archive holds other bytes under that name; under the original name it holds the same bytes
# (M21) or, where mod_pagespeed re-encoded the picture, other bytes (M22).
PAGESPEED_DIR = "https://img.review-site.org/wp-content/uploads/2024/03"
PAGESPEED_COPIES = (
    Copy("M21", "identical",
         f"{PAGESPEED_DIR}/xAI,P20Plane,P20on,P20fire-thumb-300x200.jpg.pagespeed.ic.Ab12Cd34Ef.jpg",
         "https://review-site.org/fact-check/plane",
         (("20240310000000", "other"),), ("20240305000000",),
         original_rows=(("20240301120000", "same"), ("20240302000000", "same"))),
    Copy("M22", "identical",
         f"{PAGESPEED_DIR}/xAI,P20Ship,P20on,P20fire.jpg.pagespeed.ic.Zz98Yy76Xx.jpg",
         "https://review-site.org/fact-check/ship",
         (("20240310000000", "other"),), (),
         original_rows=(("20240301120000", "other"),)),
)  # fmt: skip
SCENARIO = COPIES + PAGESPEED_COPIES


def _rows(rows: list[list[str]]) -> bytes:
    return json.dumps([CDX_HEADER, *rows] if rows else []).encode()


def cdx_body(url: str, digest: str | None) -> bytes:
    """The CDX answer for the earliest 200 capture of `url` (of one digest, when given)."""
    for copy in SCENARIO:
        original = pagespeed_original(copy.image_url)
        if url in (copy.image_url, original):
            rows = [
                [ts, "200", copy.digest if which == "same" else "A" * 32]
                for ts, which in (copy.image_rows if url == copy.image_url else copy.original_rows)
            ]
            if digest is not None:
                rows = [r for r in rows if r[2] == digest]
            return _rows(rows[:1])
        if url == copy.page_url:
            return _rows([[ts, "200", "B" * 32] for ts in copy.page_rows][:1])
    return _rows([])


def handler(request: httpx.Request) -> httpx.Response:
    """The synthetic archive: CDX on web.archive.org, availability on archive.org."""
    query = parse_qs(urlsplit(str(request.url)).query)
    if request.url.host == "web.archive.org":
        digests = [f[len("digest:") :] for f in query.get("filter", []) if f.startswith("digest:")]
        body = cdx_body(query["url"][0], digests[0] if digests else None)
        return httpx.Response(200, content=body, headers={"content-type": "text/plain"})
    if request.url.host == "archive.org":
        url = query["url"][0]
        copy = next((c for c in SCENARIO if c.page_url == url and c.page_rows), None)
        snapshots = (
            {
                "closest": {
                    "available": True,
                    "url": f"http://web.archive.org/web/{copy.page_rows[0]}/{url}",
                    "timestamp": copy.page_rows[0],
                    "status": "200",
                }
            }
            if copy is not None
            else {}
        )
        return httpx.Response(200, json={"url": url, "archived_snapshots": snapshots})
    return httpx.Response(404)


def make_recordings(directory: Path, cache: Path) -> list[str]:
    """Record every CDX query `firstseen.py` makes for the scenario into `directory`."""
    client = HttpClient(
        cache,
        record_dir=directory,
        transport=httpx.MockTransport(handler),
        resolver=lambda host: [PUBLIC_IP],
    )
    urls: list[str] = []
    for copy in SCENARIO:
        if not copy.recorded or copy.cls in ("different", "undecodable"):
            continue
        names = [copy.image_url]
        original = pagespeed_original(copy.image_url)
        if original is not None:
            names.append(original)
        for name in names:
            urls.append(cdx_query_url(name, digest=copy.digest))
            urls.append(cdx_query_url(name, digest=None))
        if copy.page_url is not None:
            urls.append(cdx_query_url(copy.page_url, digest=None))
            urls.append(availability_query_url(copy.page_url))
    with client:
        for url in urls:
            client.get(url)
    return urls


if __name__ == "__main__":
    import shutil
    import tempfile

    if RECORDINGS.exists():
        shutil.rmtree(RECORDINGS)
    with tempfile.TemporaryDirectory() as tmp:
        make_recordings(RECORDINGS, Path(tmp))
    print(f"recorded into {RECORDINGS}")
