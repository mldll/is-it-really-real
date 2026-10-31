"""Recorded TinEye and Cloud Vision answers for `revsearch.py api` tests (M3-05).

Written from the engines' documented response formats with synthetic URLs, through
`HttpClient`'s own recording path (`record_dir`) from an `httpx.MockTransport`, so they are in
exactly the replay format of `tests/fixtures/http/README.md`. The searches send a public image
URL (`--image-url`), so request bodies, hence cache keys, do not depend on an image encoder.
Real answers are recorded on a local machine with real keys (M3-08). The key used here,
`TEST_KEY`, must never appear in the recorded bytes (the Vision `key=` query is redacted;
headers are never stored).

Regenerate with `uv run python -m tests.fixtures.revsearch_fixtures`; `tests/test_revsearch_api.py`
checks the committed files are current.
"""

import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "is-it-really-real" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from irr_common.engines import tineye, vision  # noqa: E402
from irr_common.http import HttpClient  # noqa: E402

RECORDINGS = ROOT / "tests" / "fixtures" / "http" / "revsearch"
PUBLIC_IP = "93.184.216.34"
TEST_KEY = "test-key-0123456789abcdef"
IMAGE_URL = "https://photos.host-example.com/flood.jpg"
LIMIT = 50

TINEYE_ANSWER = {
    "code": 200,
    "messages": [],
    "stats": {"timestamp": "1700000000.00", "query_time": "0.80"},
    "results": {
        "total_results": 2,
        "total_backlinks": 3,
        "matches": [
            {
                "image_url": "https://img.tineye.com/result/abc",
                "domain": "site-b.org",
                "score": 90.5,
                "width": 1024,
                "height": 768,
                "backlinks": [
                    {"url": "https://img.site-b.org/b.jpg", "crawl_date": "2019-03-01",
                     "backlink": "https://site-b.org/post"},
                ],
            },
            {
                "image_url": "https://img.tineye.com/result/def",
                "domain": "site-a.com",
                "score": 88.0,
                "width": 512,
                "height": 384,
                "backlinks": [
                    {"url": "https://img.site-a.com/a.jpg", "crawl_date": "2015-07-04 10:20:30",
                     "backlink": "https://site-a.com/story"},
                    {"url": "https://img.site-a.com/a2.jpg", "crawl_date": "not a date",
                     "backlink": "https://site-a.com/other"},
                ],
            },
        ],
    },
}  # fmt: skip

VISION_ANSWER = {
    "responses": [
        {
            "webDetection": {
                "pagesWithMatchingImages": [
                    {"url": "https://news-c.net/item", "score": 0.9,
                     "pageTitle": "Flood <b>photo</b> &amp; more",
                     "fullMatchingImages": [{"url": "https://news-c.net/i.jpg"}]},
                    {"url": "https://blog-d.org/p", "pageTitle": "<i>Crop</i>",
                     "partialMatchingImages": [{"url": "https://blog-d.org/crop.jpg"}]},
                ],
                "fullMatchingImages": [
                    {"url": "https://news-c.net/i.jpg"},
                    {"url": "https://cdn-e.com/x.jpg"},
                ],
                "visuallySimilarImages": [{"url": "https://other-f.com/y.jpg"}],
                "bestGuessLabels": [{"label": "flood"}],
            }
        }
    ]
}  # fmt: skip


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.host == "api.tineye.com":
        return httpx.Response(200, content=json.dumps(TINEYE_ANSWER).encode(),
                              headers={"content-type": "application/json"})  # fmt: skip
    if request.url.host == "vision.googleapis.com":
        return httpx.Response(200, content=json.dumps(VISION_ANSWER).encode(),
                              headers={"content-type": "application/json"})  # fmt: skip
    return httpx.Response(404)


def make_recordings(directory: Path, cache: Path) -> None:
    client = HttpClient(cache, record_dir=directory, transport=httpx.MockTransport(handler),
                        resolver=lambda host: [PUBLIC_IP])  # fmt: skip
    with client:
        for adapter in (tineye, vision):
            adapter.search(client, TEST_KEY, image=None, image_url=IMAGE_URL, limit=LIMIT)


if __name__ == "__main__":
    import shutil
    import tempfile

    if RECORDINGS.exists():
        shutil.rmtree(RECORDINGS)
    with tempfile.TemporaryDirectory() as tmp:
        make_recordings(RECORDINGS, Path(tmp))
    print(f"recorded into {RECORDINGS}")
