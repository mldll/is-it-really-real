"""End to end through the real scripts: one verdict per provenance tag (task M3-06, AC8).

`board.py init` → `intake.py` → `revsearch.py import` → `fetch.py` (pages and images from an
`httpx.MockTransport`) → `match.py` (OpenCV on the synthetic fixtures) → `firstseen.py` (a fake
Wayback CDX server) → `board.py evidence add` → `board.py verdict`. Offline: no socket opens.
"""

import base64
import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import board
import fetch
import firstseen
import httpx
import intake
import match
import pytest
import revsearch
from irr_common.board_store import load_board
from irr_common.cli import run_main
from irr_common.http import HttpClient, Throttle
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_fetch import PUBLIC_IP, Site, html

TIME = '{"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"}'
PLACE = '{"name": "Lausanne"}'
CDX_HEADER = ["timestamp", "statuscode", "digest"]


def cli(
    main: Callable[[list[str] | None], int], argv: list[str], capsys: Any
) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def ok(main: Callable[[list[str] | None], int], argv: list[str], capsys: Any) -> str:
    code, out, err = cli(main, argv, capsys)
    assert code == 0, err
    return out


@dataclass(frozen=True)
class Copy:
    """A copy of the picture on the web: its page, its image and the archive's first capture."""

    page_url: str
    image_url: str
    image: Path
    page_head: str = ""
    page_body: str = "A photo of the flood."
    archived: str | None = None  # Wayback timestamp of the image bytes
    page_only: bool = False  # the result names only the page; its og:image is the picture (M3-20)
    inline: tuple[str, Path] | None = None  # a second copy the page shows as <img> (M3-20)


def archive(copies: Sequence[Copy], run: RunDir) -> Callable[[httpx.Request], httpx.Response]:
    """A CDX server holding a capture of each archived image with the fetched bytes' digest."""
    digests: dict[str, tuple[str, str]] = {}
    for copy in copies:
        if copy.archived is not None:
            data = copy.image.read_bytes()
            digest = base64.b32encode(hashlib.sha1(data).digest()).decode()  # noqa: S324
            digests[copy.image_url] = (copy.archived, digest)

    def handler(request: httpx.Request) -> httpx.Response:
        query = parse_qs(urlsplit(str(request.url)).query)
        if request.url.host != "web.archive.org":
            return httpx.Response(200, json={"archived_snapshots": {}})
        url = query["url"][0]
        rows = []
        if url in digests:
            timestamp, digest = digests[url]
            wanted = [f[7:] for f in query.get("filter", []) if f.startswith("digest:")]
            if not wanted or wanted[0] == digest:
                rows = [[timestamp, "200", digest]]
        return httpx.Response(200, json=[CDX_HEADER, *rows] if rows else [])

    return handler


def pipeline(
    tmp_path: Path,
    capsys: Any,
    media: MediaFixtures,
    copies: Sequence[Copy],
    claims: Sequence[tuple[str, str | None]] = (),
) -> tuple[RunDir, str]:
    """Run every script for `copies`; return the run and the firstseen record's path."""
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    ok(board.main, ["init", "--run", str(target), "--subject", str(media.camera),
                    "--context", "Flood in Lausanne on 17 May 2024"], capsys)  # fmt: skip
    run = RunDir.open(target)
    for kind, value in claims:
        argv = ["claim", "add", "--run", str(run.path), "--kind", kind, "--text", f"A {kind}."]
        ok(board.main, [*argv, *(["--value", value] if value else [])], capsys)
    ok(intake.main, ["--run", str(run.path)], capsys)
    results = tmp_path / "results.txt"
    results.write_text(
        "".join(
            f"{c.page_url}\n" if c.page_only else f"{c.page_url}\t{c.image_url}\n" for c in copies
        ),
        "utf-8",
    )
    subject = load_board(run).subject_files[0]
    _, rev_path = revsearch.import_results(run, subject, engine="manual", results=results, out=None)
    requests, rev_ref = fetch.candidate_requests(run, run.relative(rev_path), 10)
    routes: dict[str, Any] = {}
    for copy in copies:
        head, body = copy.page_head, copy.page_body
        if copy.page_only:
            head += f'<meta property="og:image" content="{copy.image_url}">'
        if copy.inline is not None:
            body += f'<img src="{copy.inline[0]}">'
            routes[copy.inline[0]] = httpx.Response(
                200, content=copy.inline[1].read_bytes(), headers={"content-type": "image/jpeg"}
            )
        routes[copy.page_url] = html(body, head)
        routes[copy.image_url] = httpx.Response(
            200, content=copy.image.read_bytes(), headers={"content-type": "image/jpeg"}
        )
    site = Site(routes)
    with site.client(tmp_path) as client:
        _, fetch_path = fetch.run_fetch(run, requests, client=client, inputs=[rev_ref],
                                        params={}, out=None, throttle=Throttle(enabled=False),
                                        page_pictures=4 if any(c.page_only for c in copies)
                                        else None)  # fmt: skip
    _, match_path = match.run_match(run, fetches=[run.relative(fetch_path)], file=None, out=None)
    archive_client = HttpClient(
        tmp_path / "wayback-cache",
        transport=httpx.MockTransport(archive(copies, run)),
        resolver=lambda host: [PUBLIC_IP],
        sleep=lambda s: None,
    )
    with archive_client:
        _, fs_path = firstseen.run_firstseen(run, match=run.relative(match_path), out=None,
                                             client=archive_client,
                                             throttle=Throttle(enabled=False))  # fmt: skip
    return run, run.relative(fs_path)


def add(run: RunDir, capsys: Any, **fields: str) -> str:
    argv = ["evidence", "add", "--run", str(run.path), "--why", "The record shows it."]
    for key, value in fields.items():
        argv += [f"--{key.replace('_', '-')}", value]
    return ok(board.main, argv, capsys)


def verdict(run: RunDir, capsys: Any) -> dict[str, Any]:
    ok(board.main, ["check", "--run", str(run.path)], capsys)
    out = ok(board.main, ["verdict", "--run", str(run.path), "--json"], capsys)
    report: dict[str, Any] = json.loads(out)["result"]
    return report


def candidate_index(run: RunDir, record: str, cls: str) -> int:
    doc = json.loads((run.path / record).read_text(encoding="utf-8"))
    return next(i for i, c in enumerate(doc["result"]["candidates"]) if c["class"] == cls)


def test_an_earlier_archived_copy_is_out_of_context(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    copy = Copy("https://old-news.com/2015/flood", "https://img.old-news.com/f.jpg",
                media.recompressed, archived="20150301120000")  # fmt: skip
    run, record = pipeline(tmp_path, capsys, media, [copy], [("time", TIME)])
    i = candidate_index(run, record, "recompressed")
    add(run, capsys, target="C1", direction="contradicts", kind="computed", strength="20",
        family="firstseen", file=record, pointer=f"/result/candidates/{i}")  # fmt: skip
    report = verdict(run, capsys)
    assert (report["verdict"], report["confidence"]) == ("OUT_OF_CONTEXT", "medium")
    assert report["deciding_gates"][0]["tag"] == "EARLIER_COPY"
    assert report["deciding_gates"][0]["origins"] == ["domain:old-news.com"]


def test_an_archived_edited_original_makes_the_subject_manipulated(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    copy = Copy("https://orig-site.com/photo", "https://orig-site.com/p.jpg", media.edited,
                archived="20150301120000")  # fmt: skip
    run, record = pipeline(tmp_path, capsys, media, [copy])
    i = candidate_index(run, record, "edited")
    pointer = f"/result/candidates/{i}"
    add(run, capsys, target="H:manipulated", direction="supports", kind="computed",
        strength="20", family="firstseen", file=record, pointer=pointer)  # fmt: skip
    report = verdict(run, capsys)
    assert (report["verdict"], report["confidence"]) == ("MANIPULATED", "medium")
    assert report["deciding_gates"][0]["tag"] == "LOCAL_EDIT"


def test_an_attributed_earliest_copy_with_supported_context_is_authentic(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    copy = Copy("https://agency-photos.com/flood", "https://agency-photos.com/f.jpg",
                media.recompressed, page_head='<meta name="author" content="Jane Example">',
                page_body='<img src="https://agency-photos.com/f.jpg">',
                archived="20240517140000")  # fmt: skip
    # The page shows the picture (basis `listed`): a page that only shares the picture's domain
    # lends no credit (ADR-0025 section 6, B-163).
    run, record = pipeline(tmp_path, capsys, media, [copy], [("time", TIME), ("place", PLACE)])
    add(run, capsys, target="H:authentic", direction="supports", kind="computed",
        strength="20", family="firstseen", file=record, pointer="/result/earliest")  # fmt: skip
    for site in ("news-one.com", "news-two.org"):
        page = record_fetched_text(
            run, f"https://{site}/story",
            "The photo was taken on 17 May 2024 at noon in Lausanne by Jane Example.\n",
        )  # fmt: skip
        for claim in ("C1", "C2"):
            add(run, capsys, target=claim, direction="supports", kind="read", strength="4",
                file=page, quote="taken on 17 May 2024 at noon in Lausanne")  # fmt: skip
    report = verdict(run, capsys)
    assert report["integrity"] == "AUTHENTIC_CAPTURE"
    assert report["claims"] == {"C1": "SUPPORTED", "C2": "SUPPORTED"}
    assert (report["verdict"], report["confidence"]) == ("AUTHENTIC", "medium")
    assert "ORIGIN_TRACED" in [g["tag"] for g in report["deciding_gates"]]


@pytest.mark.parametrize("corroborated", [True, False])
def test_an_earliest_copy_labelled_ai_needs_corroboration(
    tmp_path: Path, capsys: Any, media: MediaFixtures, corroborated: bool
) -> None:
    copy = Copy("https://gallery-site.com/art", "https://gallery-site.com/a.jpg",
                media.recompressed, page_body="This image is AI-generated by the artist.",
                archived="20230101000000")  # fmt: skip
    run, record = pipeline(tmp_path, capsys, media, [copy])
    add(run, capsys, target="H:ai_generated", direction="supports", kind="computed",
        strength="20", family="firstseen", file=record, pointer="/result/earliest")  # fmt: skip
    if corroborated:
        page = record_fetched_text(
            run, "https://factcheck-site.org/a", "Our analysis: the flood photo was made by AI.\n"
        )
        add(run, capsys, target="H:ai_generated", direction="supports", kind="read",
            strength="5", file=page, quote="the flood photo was made by AI")  # fmt: skip
    report = verdict(run, capsys)
    if corroborated:
        assert report["verdict"] == "AI_GENERATED"
        assert report["deciding_gates"][0]["tag"] == "ORIGIN_AI"
    else:
        assert report["verdict"] == "UNVERIFIED"
        assert report["integrity"] == "UNKNOWN"


# --- M3-20 (ADR-0020): a candidate that names only a page --------------------------------------


def test_a_page_only_candidate_is_dated_through_its_page_picture(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """AC13: the result names only the page; fetch.py downloads the page's og:image, match.py
    classes it, firstseen.py dates it, and the board gives EARLIER_COPY."""
    copy = Copy("https://old-news.com/2015/flood", "https://img.old-news.com/f.jpg",
                media.recompressed, archived="20150301120000", page_only=True)  # fmt: skip
    run, record = pipeline(tmp_path, capsys, media, [copy], [("time", TIME)])
    revsearch_doc = next((run.path / "search").glob("revsearch-manual-*.json"))
    candidates = json.loads(revsearch_doc.read_text("utf-8"))["result"]["candidates"]
    assert [c["image_url"] for c in candidates] == [None]
    i = candidate_index(run, record, "recompressed")
    add(run, capsys, target="C1", direction="contradicts", kind="computed", strength="20",
        family="firstseen", file=record, pointer=f"/result/candidates/{i}")  # fmt: skip
    report = verdict(run, capsys)
    assert (report["verdict"], report["confidence"]) == ("OUT_OF_CONTEXT", "medium")
    assert report["deciding_gates"][0]["tag"] == "EARLIER_COPY"
    assert report["deciding_gates"][0]["origins"] == ["domain:old-news.com"]


def test_two_page_pictures_of_one_page_keep_its_origin_and_count_once(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """AC7 and AC8: the og:image and an inline copy of the subject are two NEAR_DUP rows of one
    candidate; both rows and their fetch items resolve to the page's origin, and two items
    citing the two rows form one group."""
    from irr_common.board_gates import resolve_origin

    copy = Copy("https://old-news.com/2015/flood", "https://img.old-news.com/f.jpg",
                media.recompressed, archived="20150301120000", page_only=True,
                inline=("https://img.old-news.com/small.jpg", media.resized))  # fmt: skip
    run, _ = pipeline(tmp_path, capsys, media, [copy], [("time", TIME)])
    match_path = next((run.path / "match").glob("match-*.json"))
    match_doc = json.loads(match_path.read_text("utf-8"))
    rows = match_doc["result"]["candidates"]
    assert sorted((r["page_image_index"], r["class"]) for r in rows) == [
        (0, "recompressed"),
        (1, "resized"),
    ]
    assert {r["candidate"]["id"] for r in rows} == {"K1"}
    for n in range(len(rows)):
        pointer = f"/result/candidates/{n}"
        assert resolve_origin("irr.match/1", match_doc, pointer) == "domain:old-news.com"
    fetch_path = next((run.path / "pages").glob("fetch-*.json"))
    fetch_doc = json.loads(fetch_path.read_text("utf-8"))
    for n, item in enumerate(fetch_doc["result"]["items"]):
        if item["page_image_index"] is not None:
            origin = resolve_origin("irr.fetch/1", fetch_doc, f"/result/items/{n}")
            assert origin == "domain:old-news.com"
    match_rel = run.relative(match_path)
    for n in range(len(rows)):
        add(run, capsys, target="C1", direction="contradicts", kind="computed", strength="5",
            family="match", file=match_rel, pointer=f"/result/candidates/{n}")  # fmt: skip
    ranked = json.loads(ok(board.main, ["rank", "--run", str(run.path), "--json"], capsys))
    (c1,) = [t for t in ranked["result"]["targets"] if t["target"] == "C1"]
    groups = c1["groups"]  # the irr.match/1 group (ADR-0018): one picture counts once
    assert len(groups) == 1
    assert groups[0]["evidence_ids"] == ["E1", "E2"]
    assert (groups[0]["family_or_kind"], groups[0]["origin"]) == (
        "schema:irr.match/1",
        "domain:old-news.com",
    )
