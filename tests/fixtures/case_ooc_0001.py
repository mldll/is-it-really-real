"""Recorded HTTP answers of the regression case `cases/ooc-0001` (task M3-07).

Everything is synthetic: the subject is `camera.jpg` of `tests/fixtures/make_fixtures.py`, the
earlier copy is its quality-60 re-encoding (`recompressed.jpg`) on a page of `example.org`
written for the case, the second result an unrelated picture (`different.jpg`) on
`example.net` (RFC 2606 reserved domains). The Wayback CDX server holds one capture of the
earlier copy's image URL, dated `CAPTURE`, whose digest is the base-32 SHA-1 of the recorded
image bytes; every other lookup finds nothing. Licence: the project's (MIT).

The answers are recorded by running the case's pipeline in this process with an
`HttpClient(record_dir=...)` over an `httpx.MockTransport`, so they are exactly the requests
the scripts make and in the replay format of `tests/fixtures/http/README.md`.
`scripts/dev/run_case.py` replays them with `IRR_OFFLINE=1`.

Regenerate (after a change to what fetch.py or firstseen.py requests):
    uv run python -m tests.fixtures.case_ooc_0001
"""

import base64
import hashlib
import json
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "is-it-really-real" / "scripts"
for path in (SCRIPTS, ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import board  # noqa: E402
import fetch  # noqa: E402
import firstseen  # noqa: E402
import intake  # noqa: E402
import match  # noqa: E402
import revsearch  # noqa: E402
from irr_common.board_store import load_board  # noqa: E402
from irr_common.cli import run_main  # noqa: E402
from irr_common.http import HttpClient, Throttle  # noqa: E402
from irr_common.rundir import RunDir  # noqa: E402

from tests.fixtures.make_fixtures import MediaFixtures, make_all  # noqa: E402

CASE = ROOT / "cases" / "ooc-0001"
RECORDED = CASE / "recorded"
PUBLIC_IP = "93.184.216.34"
EARLIER_PAGE = "https://www.example.org/2015/03/flood"
EARLIER_IMAGE = "https://images.example.org/2015/flood.jpg"
OTHER_PAGE = "https://example.net/gallery/rivers"
OTHER_IMAGE = "https://example.net/img/river.jpg"
CAPTURE = "20150301120000"  # Wayback timestamp of the earlier copy's image bytes
CDX_HEADER = ["timestamp", "statuscode", "digest"]


def page(title: str, body: str, published: str | None) -> httpx.Response:
    meta = f'<meta property="article:published_time" content="{published}">' if published else ""
    html = (
        f"<!doctype html><html><head><title>{title}</title>{meta}</head>"
        f"<body><h1>{title}</h1><p>{body}</p></body></html>"
    )
    return httpx.Response(200, content=html.encode("utf-8"),
                          headers={"content-type": "text/html; charset=utf-8"})  # fmt: skip


def sha1_base32(data: bytes) -> str:
    return base64.b32encode(hashlib.sha1(data).digest()).decode()  # noqa: S324 - Wayback digest


def handler(media: MediaFixtures) -> Callable[[httpx.Request], httpx.Response]:
    earlier = media.recompressed.read_bytes()
    routes = {
        EARLIER_PAGE: page(
            "River floods the old town",
            "Water reached the market square on Sunday morning.",
            "2015-03-01T09:00:00Z",
        ),
        OTHER_PAGE: page("Rivers of the region", "A gallery of river pictures.", None),
        EARLIER_IMAGE: httpx.Response(200, content=earlier, headers={"content-type": "image/jpeg"}),
        OTHER_IMAGE: httpx.Response(
            200, content=media.different.read_bytes(), headers={"content-type": "image/jpeg"}
        ),
    }
    captures = {EARLIER_IMAGE: (CAPTURE, sha1_base32(earlier))}

    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.url.host == "web.archive.org":
            query = parse_qs(urlsplit(url).query)
            rows = []
            if query["url"][0] in captures:
                timestamp, digest = captures[query["url"][0]]
                wanted = [f[7:] for f in query.get("filter", []) if f.startswith("digest:")]
                if not wanted or wanted[0] == digest:
                    rows = [[timestamp, "200", digest]]
            return httpx.Response(200, json=[CDX_HEADER, *rows] if rows else [])
        if request.url.host == "archive.org":
            return httpx.Response(200, json={"archived_snapshots": {}})
        if url in routes:
            return routes[url]
        if url.endswith("/robots.txt"):
            return httpx.Response(404, content=b"not found")
        raise AssertionError(f"unexpected request: {url}")

    return answer


def ok(main: Callable[[list[str] | None], int], argv: list[str]) -> None:
    try:
        run_main(main, argv)
    except SystemExit as exc:
        if exc.code != 0:
            raise RuntimeError(f"{argv[:2]} exited {exc.code}") from exc


def record(directory: Path, work: Path) -> None:
    """Run the case's main pipeline in `work`, recording every HTTP answer into `directory`."""
    case = json.loads((CASE / "case.json").read_text("utf-8"))
    media = make_all(work / "media")
    target = work / "runs" / "20260101T000000Z-0000000a"
    ok(board.main, ["init", "--run", str(target), "--subject", str(media.camera),
                    "--context", case["claimed_context"]])  # fmt: skip
    run = RunDir.open(target)
    ok(intake.main, ["--run", str(run.path)])
    subject = load_board(run).subject.files[0]
    _, rev = revsearch.import_results(run, subject, engine="manual",
                                      results=RECORDED / "results.txt", out=None)  # fmt: skip
    requests, rev_ref = fetch.candidate_requests(run, run.relative(rev), fetch.DEFAULT_TOP)

    def client() -> HttpClient:
        return HttpClient(work / "cache", record_dir=directory, offline=False,
                          transport=httpx.MockTransport(handler(media)),
                          resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None,
                          max_bytes=fetch.MAX_IMAGE_BYTES)  # fmt: skip

    with client() as c:
        _, fetched = fetch.run_fetch(run, requests, client=c, inputs=[rev_ref], params={},
                                     out=None, throttle=Throttle(enabled=False))  # fmt: skip
    _, matched = match.run_match(run, fetches=[run.relative(fetched)], file=None, out=None)
    with client() as c:
        firstseen.run_firstseen(run, match=run.relative(matched), out=None, client=c,
                                throttle=Throttle(enabled=False))  # fmt: skip


def main() -> int:
    for old in RECORDED.iterdir():
        if old.suffix in (".json", ".body"):
            old.unlink()
    with tempfile.TemporaryDirectory() as tmp:
        record(RECORDED, Path(tmp))
    count = len(list(RECORDED.glob("*.json")))
    print(f"recorded {count} answers into {RECORDED.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
