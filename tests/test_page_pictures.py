"""Page pictures of page-only candidates (task M3-20, ADR-0020), by acceptance criterion.

`fetch.py` downloads up to K pictures a page-only candidate's page names (second phase), and
`match.py` compares each and lists the page-only candidates it could not compare. Every server
is an `httpx.MockTransport` (`tests.test_fetch.Site`); no socket opens.
"""

import io
import json
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, get_args

import board
import fetch
import httpx
import intake
import match
import numpy as np
import pytest
import revsearch
from irr_common import fetch_model, match_model
from irr_common.cli import ExitCode, run_main
from irr_common.fetch_model import CandidateRef, FetchItem, FetchResult
from irr_common.http import HttpClient, Throttle
from irr_common.rundir import RunDir
from PIL import Image

from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_fetch import Route, Site, html

PAGE = "https://news.example.org/story"


def cli(
    main: Callable[[list[str] | None], int], argv: list[str], capsys: Any
) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    assert isinstance(exc.value.code, int)
    return exc.value.code, out, err


@pytest.fixture
def run(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    argv = ["init", "--run", str(target), "--context", "a picture", "--subject", str(media.camera)]
    code, _, err = cli(board.main, argv, capsys)
    assert code == 0, err
    return RunDir.open(target)


def png(width: int, height: int, seed: int = 0, noise: bool = False) -> bytes:
    """A PNG of `width` x `height`: a flat colour from `seed`, or incompressible noise."""
    if noise:
        pixels = np.random.default_rng(seed).integers(0, 256, (height, width, 3), dtype=np.uint8)
        image = Image.fromarray(pixels, "RGB")
    else:
        image = Image.new(
            "RGB", (width, height), ((seed * 37) % 256, (seed * 91) % 256, seed % 256)
        )
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def picture(data: bytes) -> Route:
    return httpx.Response(200, content=data, headers={"content-type": "image/png"})


def page_with(og: str | None, imgs: Sequence[str]) -> Route:
    head = f'<meta property="og:image" content="{og}">' if og else ""
    return html("".join(f'<img src="{src}">' for src in imgs) + "<p>A story.</p>", head)


def import_lines(run: RunDir, tmp_path: Path, lines: Sequence[str], capsys: Any) -> str:
    """An `irr.revsearch/1` output of `lines` (PAGE or PAGE<TAB>IMAGE), as its run path."""
    results = tmp_path / f"results-{len(list(tmp_path.glob('results-*')))}.txt"
    results.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
    argv = ["import", "--run", str(run.path), "--engine", "bing", "--results", str(results),
            "--out", f"search/{results.stem}.json"]  # fmt: skip
    code, _, err = cli(revsearch.main, argv, capsys)
    assert code == 0, err
    return f"search/{results.stem}.json"


def run_candidates(
    run: RunDir, client: HttpClient, rev: str, k: int | None, top: int = 50, out: str | None = None
) -> FetchResult:
    requests, ref = fetch.candidate_requests(run, rev, top)
    doc, _ = fetch.run_fetch(run, requests, client=client, inputs=[ref], params={}, out=out,
                             throttle=Throttle(enabled=False), page_pictures=k)  # fmt: skip
    return doc.result


def pictures_of(result: FetchResult, candidate: str = "K1") -> list[FetchItem]:
    found = [
        i
        for i in result.items
        if i.candidate and i.candidate.id == candidate and i.page_image_index is not None
    ]
    return sorted(found, key=lambda i: i.page_image_index or 0)


def image_requests(site: Site) -> list[str]:
    return [u for u in site.requests if not u.endswith("/robots.txt") and "/img" in u]


# --- AC1: page pictures fetched --------------------------------------------------------------


def ac1_site() -> Site:
    imgs = ["https://cdn.example.org/icon.png", "https://cdn.example.org/logo.SVG",
            *(f"https://cdn.example.org/img{i}.png" for i in range(3, 7))]  # fmt: skip
    routes: dict[str, Route] = {
        PAGE: page_with("https://cdn.example.org/og.png", imgs),
        "https://cdn.example.org/og.png": picture(png(800, 600, 1)),
        "https://cdn.example.org/icon.png": picture(png(32, 32, 2)),
    }
    for i in range(3, 7):
        routes[f"https://cdn.example.org/img{i}.png"] = picture(png(640, 480, i))
    return Site(routes)


def test_page_pictures_of_a_page_only_candidate(run: RunDir, tmp_path: Path, capsys: Any) -> None:
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    site = ac1_site()
    result = run_candidates(run, site.client(tmp_path), rev, k=4)
    items = pictures_of(result)
    assert [i.page_image_index for i in items] == [0, 1, 3, 4, 5]
    by_index = {i.page_image_index: i for i in items}
    assert by_index[1].outcome == "too_small"
    assert (by_index[1].kind, by_index[1].body, by_index[1].sha1_base32) == ("image", None, None)
    assert {by_index[n].outcome for n in (0, 3, 4, 5)} == {"fetched"}
    assert all(by_index[n].body is not None for n in (0, 3, 4, 5))
    assert not any("logo" in u.lower() for u in site.requests)  # the SVG is never requested
    assert "https://cdn.example.org/img6.png" not in site.requests  # K = 4 reached
    assert {i.found_on for i in items} == {PAGE}
    page = next(i for i in result.items if i.kind == "page")
    assert page.page_image_index is None
    assert page.found_on is None


# --- AC2: only page-only candidates ----------------------------------------------------------


@pytest.mark.parametrize("failure", ["http_error", "robots_disallowed"])
def test_a_candidate_with_an_image_url_gets_no_page_pictures(
    run: RunDir, tmp_path: Path, capsys: Any, failure: str
) -> None:
    typed = "https://cdn.example.org/typed.png"
    rev = import_lines(run, tmp_path, [f"{PAGE}\t{typed}"], capsys)
    site = ac1_site()
    if failure == "http_error":
        site.routes[typed] = httpx.Response(404)
    else:
        site.routes["https://cdn.example.org/robots.txt"] = httpx.Response(
            200, content=b"User-agent: *\nDisallow: /typed.png\n"
        )
    result = run_candidates(run, site.client(tmp_path), rev, k=4)
    assert next(i for i in result.items if i.requested_url == typed).outcome == failure
    assert pictures_of(result) == []


def test_a_candidate_whose_page_was_not_fetched_gets_none(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    site = ac1_site()
    site.routes[PAGE] = httpx.Response(500)
    result = run_candidates(run, site.client(tmp_path), rev, k=4)
    assert pictures_of(result) == []


def test_url_calls_get_no_page_pictures(run: RunDir, tmp_path: Path, capsys: Any) -> None:
    site = ac1_site()
    doc, _ = fetch.run_fetch(
        run,
        [fetch.Request(url=PAGE)],
        client=site.client(tmp_path),
        inputs=[],
        params={},
        out=None,
        throttle=Throttle(enabled=False),
    )
    assert [i.requested_url for i in doc.result.items] == [PAGE]
    monkey_site(site)
    code, _, err = cli(fetch.main, ["--run", str(run.path), "--url", PAGE, "--out",
                                    "pages/url.json"], capsys)  # fmt: skip
    assert code == 0, err
    data = json.loads((run.path / "pages/url.json").read_text("utf-8"))
    assert len(data["result"]["items"]) == 1
    assert "page_pictures" not in data["params"]


_CLIENTS: list[Site] = []


def monkey_site(site: Site) -> None:
    _CLIENTS[:] = [site]


@pytest.fixture(autouse=True)
def cli_uses_the_site(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def make_client(run: RunDir, offline: bool) -> HttpClient:
        assert _CLIENTS, "call monkey_site first"
        return _CLIENTS[0].client(tmp_path / "cli", offline=offline)

    monkeypatch.setattr(fetch, "make_client", make_client)
    monkeypatch.setattr(fetch, "Throttle", lambda enabled: Throttle(enabled=False))


def test_page_pictures_0_gives_todays_items(run: RunDir, tmp_path: Path, capsys: Any) -> None:
    rev = import_lines(
        run, tmp_path, [PAGE, "https://other.example.net/p\thttps://cdn.example.org/og.png"], capsys
    )
    site = ac1_site()
    site.routes["https://other.example.net/p"] = html("<p>other</p>")
    off = run_candidates(run, site.client(tmp_path / "a"), rev, k=0, out="pages/k0.json")
    none = run_candidates(run, site.client(tmp_path / "b"), rev, k=None, out="pages/none.json")
    assert off.model_dump() == none.model_dump()
    assert all(i.page_image_index is None for i in off.items)


# --- AC3: limits and order -------------------------------------------------------------------


def many_pages(
    count: int, pictures: int, shared: bool = False, size: tuple[int, int] = (300, 200)
) -> tuple[list[str], Site]:
    routes: dict[str, Route] = {}
    pages = []
    for p in range(count):
        page = f"https://site{p}.example.org/a"
        pages.append(page)
        urls = [f"https://img{'' if shared else p}.example.net/img{j}.png" for j in range(pictures)]
        routes[page] = page_with(None, urls)
        for j, url in enumerate(urls):
            routes[url] = picture(png(*size, seed=(0 if shared else p) * 100 + j))
    return pages, Site(routes)


@pytest.mark.slow
def test_200_requests_at_most_in_rounds_with_the_budget_note(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    pages, site = many_pages(30, 16)
    rev = import_lines(run, tmp_path, pages, capsys)
    result = run_candidates(run, site.client(tmp_path), rev, k=8)
    second = [i for i in result.items if i.page_image_index is not None]
    assert len(second) == fetch.MAX_PAGE_PICTURE_REQUESTS == 200
    order = image_requests(site)
    assert len(order) == 200
    first_round = order[:30]
    assert [u.rsplit("/", 1)[1] for u in first_round] == ["img0.png"] * 30
    assert [u.split(".")[0].removeprefix("https://img") for u in first_round] == [
        str(p) for p in range(30)
    ]
    noted = [i for i in result.items if fetch.BUDGET_NOTE in i.notes]
    assert len(noted) == 30
    assert all(i.kind == "page" for i in noted)
    FetchResult.model_validate(result.model_dump())
    assert len(result.items) <= fetch_model.MAX_ITEMS


@pytest.mark.parametrize("k", ["9", "-1"])
def test_page_pictures_out_of_range_is_exit_2(
    run: RunDir, tmp_path: Path, capsys: Any, k: str
) -> None:
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    monkey_site(ac1_site())
    code, _, err = cli(fetch.main, ["--run", str(run.path), "--candidates", rev,
                                    "--page-pictures", k], capsys)  # fmt: skip
    assert code == ExitCode.BAD_INPUT
    assert "--page-pictures" in err


# --- AC4: per-page cap, reuse, budget --------------------------------------------------------


def test_a_page_of_icons_gets_exactly_2k_items(run: RunDir, tmp_path: Path, capsys: Any) -> None:
    pages, site = many_pages(1, 20, size=(48, 48))
    rev = import_lines(run, tmp_path, pages, capsys)
    result = run_candidates(run, site.client(tmp_path), rev, k=4)
    items = pictures_of(result)
    assert len(items) == 8
    assert {i.outcome for i in items} == {"too_small"}


def test_fifty_pages_of_one_sites_pictures_reuse_and_count(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    pages, site = many_pages(50, 16, shared=True)
    rev = import_lines(run, tmp_path, pages, capsys)
    result = run_candidates(run, site.client(tmp_path), rev, k=8)
    second = [i for i in result.items if i.page_image_index is not None]
    assert len(second) == 200
    FetchResult.model_validate(result.model_dump())
    requested = image_requests(site)
    assert len(requested) == len(set(requested))  # each picture over the network once


def test_a_small_typed_image_keeps_its_body_and_the_page_picture_is_too_small(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    small = "https://cdn.example.org/icon.png"
    rev = import_lines(run, tmp_path, [PAGE, f"https://other.example.net/p\t{small}"], capsys)
    site = ac1_site()
    site.routes["https://other.example.net/p"] = html("<p>other</p>")
    result = run_candidates(run, site.client(tmp_path), rev, k=4)
    typed = next(i for i in result.items if i.requested_url == small and i.page_image_index is None)
    assert (typed.outcome, typed.body is not None) == ("fetched", True)
    assert (run.path / typed.body.path).is_file()  # type: ignore[union-attr]
    paged = next(i for i in result.items if i.requested_url == small and i.page_image_index == 1)
    assert paged.outcome == "too_small"
    assert site.requests.count(small) == 1


def test_different_k_writes_different_default_paths(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    monkey_site(ac1_site())
    paths = []
    for k in ("4", "8"):
        code, out, err = cli(fetch.main, ["--run", str(run.path), "--candidates", rev,
                                          "--page-pictures", k], capsys)  # fmt: skip
        assert code == 0, err
        paths.append(out.strip().splitlines()[-1])
        assert "page pictures:" in out
    assert paths[0] != paths[1]


def test_the_byte_budget_stops_the_second_phase(
    run: RunDir, tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Page 0 lists one picture and finishes in the first round; pages 1 and 2 still hold
    entries when the fourth download reaches the budget, so only they get the note."""
    monkeypatch.setattr(fetch, "MAX_PAGE_PICTURE_BYTES", 1024 * 1024)
    routes: dict[str, Route] = {}
    pages = []
    for p, count in enumerate((1, 3, 3)):
        page = f"https://site{p}.example.org/a"
        pages.append(page)
        urls = [f"https://img{p}.example.net/img{j}.png" for j in range(count)]
        routes[page] = page_with(None, urls)
        for j, url in enumerate(urls):
            routes[url] = picture(png(330, 330, seed=p * 10 + j, noise=True))
    site = Site(routes)
    assert 300 * 1024 < len(png(330, 330, 1, noise=True)) < 340 * 1024
    rev = import_lines(run, tmp_path, pages, capsys)
    result = run_candidates(run, site.client(tmp_path), rev, k=4)
    second = [i for i in result.items if i.page_image_index is not None]
    assert len(second) == 4
    noted = sorted(i.requested_url for i in result.items if fetch.BUDGET_NOTE in i.notes)
    assert noted == pages[1:]


@pytest.mark.parametrize("kind", ["too_large", "http_error"])
def test_bodies_that_are_not_kept_count_for_the_byte_budget(
    run: RunDir, tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    """Review finding: a body over the size limit without a declared length is read up to the
    limit, and an error body is read whole; both count, so hostile picture URLs cannot transfer
    200 x 25 MiB."""
    from tests.test_fetch import streamed

    monkeypatch.setattr(fetch, "MAX_PAGE_PICTURE_BYTES", 1024 * 1024)
    body = b"x" * (300 * 1024)
    urls = [f"https://img.example.net/img{j}.png" for j in range(10)]
    routes: dict[str, Route] = {PAGE: page_with(None, urls)}
    for url in urls:
        routes[url] = (
            (lambda request: streamed(body))  # no Content-Length: read up to the limit
            if kind == "too_large"
            else httpx.Response(404, content=body)
        )
    site = Site(routes)
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    client = site.client(tmp_path, max_bytes=200 * 1024 if kind == "too_large" else 1024 * 1024)
    result = run_candidates(run, client, rev, k=8)
    items = pictures_of(result)
    assert {i.outcome for i in items} == {kind}
    expected = 6 if kind == "too_large" else 4  # 6 x 200 KiB or 4 x 300 KiB reach 1 MiB
    assert len(items) == expected
    assert fetch.BUDGET_NOTE in next(i for i in result.items if i.kind == "page").notes


def test_an_image_only_candidate_answering_html_gets_no_page_pictures(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    """Review finding: a candidate that names only an image URL is not page-only, also when that
    URL answers with a page."""
    site = ac1_site()
    site.routes["https://cdn.example.org/looks.png"] = page_with(
        "https://cdn.example.org/og.png", []
    )
    ref = CandidateRef(revsearch_sha256="0" * 64, id="K1")
    requests = [fetch.Request(url="https://cdn.example.org/looks.png", image=True, candidate=ref)]
    items = fetch.fetch_all(fetch.Fetcher(run=run, client=site.client(tmp_path),
                            throttle=Throttle(enabled=False), ai_rules=[], credit_rules=[],
                            exiftool=None), requests)  # fmt: skip
    assert items[0].kind == "page"
    assert fetch.page_picture_plan(items, requests, 4) == []


def test_an_offline_miss_in_the_second_phase_is_an_item_not_exit_3(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    fixtures = tmp_path / "fixtures"
    run_candidates(run, ac1_site().client(tmp_path / "rec", record_dir=fixtures), rev, k=0,
                   out="pages/rec.json")  # fmt: skip
    client = HttpClient(tmp_path / "cache-off", offline=True, fixtures_dir=fixtures)
    result = run_candidates(run, client, rev, k=4, out="pages/off.json")
    items = pictures_of(result)
    assert items
    assert {i.outcome for i in items} == {"unavailable"}


# --- AC5: politeness -------------------------------------------------------------------------


def test_robots_and_reuse_from_the_first_phase(run: RunDir, tmp_path: Path, capsys: Any) -> None:
    og = "https://cdn.example.org/og.png"
    rev = import_lines(run, tmp_path, [PAGE, f"https://other.example.net/p\t{og}"], capsys)
    site = ac1_site()
    site.routes["https://other.example.net/p"] = html("<p>other</p>")
    site.routes["https://cdn.example.org/robots.txt"] = httpx.Response(
        200, content=b"User-agent: *\nDisallow: /img3.png\n"
    )
    result = run_candidates(run, site.client(tmp_path), rev, k=4)
    items = {i.page_image_index: i for i in pictures_of(result)}
    assert items[3].outcome == "robots_disallowed"
    assert items[0].outcome == "fetched"
    assert site.requests.count(og) == 1  # fetched in phase 1 for K2, reused for K1
    assert "https://cdn.example.org/img3.png" not in site.requests


# --- AC6: replay -----------------------------------------------------------------------------


def test_offline_replay_gives_the_same_result_twice(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    fixtures = tmp_path / "fixtures"
    site = ac1_site()
    online = run_candidates(run, site.client(tmp_path / "rec", record_dir=fixtures), rev, k=4,
                            out="pages/online.json")  # fmt: skip
    replays = []
    for name in ("one", "two"):
        client = HttpClient(tmp_path / f"cache-{name}", offline=True, fixtures_dir=fixtures)
        replays.append(run_candidates(run, client, rev, k=4, out=f"pages/{name}.json"))
    assert replays[0].model_dump() == replays[1].model_dump() == online.model_dump()


# --- AC8, AC9, AC10: match.py ----------------------------------------------------------------


def run_intake(run: RunDir, capsys: Any) -> None:
    code, _, err = cli(intake.main, ["--run", str(run.path)], capsys)
    assert code == 0, err


def test_every_page_picture_is_a_row_and_two_copies_give_two_rows(
    run: RunDir, tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    run_intake(run, capsys)
    small = Image.open(media.camera).resize((512, 384))
    buffer = io.BytesIO()
    small.save(buffer, "JPEG", quality=90)
    site = Site({
        PAGE: page_with("https://cdn.example.org/og.jpg", ["https://cdn.example.org/inline.jpg",
                                                         "https://cdn.example.org/other.png"]),
        "https://cdn.example.org/og.jpg": httpx.Response(
            200, content=media.recompressed.read_bytes(), headers={"content-type": "image/jpeg"}),
        "https://cdn.example.org/inline.jpg": httpx.Response(
            200, content=buffer.getvalue(), headers={"content-type": "image/jpeg"}),
        "https://cdn.example.org/other.png": picture(png(640, 480, 7)),
    })  # fmt: skip
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    run_candidates(run, site.client(tmp_path), rev, k=4, out="pages/f.json")
    doc, _ = match.run_match(run, fetches=["pages/f.json"], file=None, out=None)
    rows = sorted(doc.result.candidates, key=lambda c: c.page_image_index or 0)
    assert [(r.page_image_index, r.page_url, r.image_url) for r in rows] == [
        (0, PAGE, "https://cdn.example.org/og.jpg"),
        (1, PAGE, "https://cdn.example.org/inline.jpg"),
        (2, PAGE, "https://cdn.example.org/other.png"),
    ]
    assert [r.cls for r in rows[:2]] == ["recompressed", "resized"]
    assert rows[2].cls == "different"
    assert {r.candidate for r in rows} == {rows[0].candidate}
    assert doc.result.pages_without_picture == []
    assert "#0" in "\n".join(match.summary_lines(doc))


def test_pages_without_a_picture_one_per_reason(run: RunDir, tmp_path: Path, capsys: Any) -> None:
    pages = {
        "https://a.example.org/none": page_with(None, []),  # no_image_urls
        "https://b.example.org/icons": page_with(None, ["https://cdn.example.org/icon.png"]),
        "https://c.example.org/gone": page_with(None, ["https://cdn.example.org/404.png"]),
        "https://d.example.org/diff": page_with(None, ["https://cdn.example.org/img3.png"]),
    }
    site = ac1_site()
    site.routes.update(pages)
    site.routes["https://cdn.example.org/404.png"] = httpx.Response(404)
    site.routes["https://e.example.org/typed"] = html("<p>typed</p>")
    lines = [*pages, "https://e.example.org/typed\thttps://cdn.example.org/404.png"]
    rev = import_lines(run, tmp_path, lines, capsys)
    result = run_candidates(run, site.client(tmp_path), rev, k=4, out="pages/r.json")
    ref = fetch_ref(run, "pages/r.json")
    listed = match.pages_without_picture(result, ref)
    reasons = {m.page_url: m.reason for m in listed}
    assert len(listed) == len(reasons) == 3  # exactly one entry per page
    assert reasons == {
        "https://a.example.org/none": "no_image_urls",
        "https://b.example.org/icons": "below_floor",
        "https://c.example.org/gone": "not_fetched",
    }
    off = run_candidates(run, site.client(tmp_path / "k0"), rev, k=0, out="pages/k0.json")
    reasons0 = {
        m.page_url: m.reason
        for m in match.pages_without_picture(off, fetch_ref(run, "pages/k0.json"))
    }
    assert reasons0["https://b.example.org/icons"] == "not_requested"
    assert "https://e.example.org/typed" not in reasons0  # a typed image URL: never listed


def fetch_ref(run: RunDir, rel: str) -> Any:
    from irr_common.envelope import InputRef
    from irr_common.hashing import sha256_file

    return InputRef(path=rel, sha256=sha256_file(run.path / rel))


def test_match_lists_pages_without_a_picture_sorted(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    run_intake(run, capsys)
    site = ac1_site()
    site.routes.update({f"https://p{i}.example.org/x": page_with(None, []) for i in range(11)})
    rev = import_lines(run, tmp_path, [f"https://p{i}.example.org/x" for i in range(11)], capsys)
    run_candidates(run, site.client(tmp_path), rev, k=4, out="pages/m.json")
    doc, _ = match.run_match(run, fetches=["pages/m.json"], file=None, out=None)
    ids = [m.candidate.id for m in doc.result.pages_without_picture]
    assert ids == [f"K{i}" for i in range(1, 12)]  # K2 before K10
    assert "pages without a picture: 11 (no_image_urls 11" in "\n".join(match.summary_lines(doc))


def test_one_body_is_compared_once_and_reuse_changes_nothing(
    run: RunDir, tmp_path: Path, capsys: Any, media: MediaFixtures, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_intake(run, capsys)
    site = Site({
        "https://a.example.org/p": page_with("https://cdn.example.org/one.jpg", []),
        "https://b.example.org/p": page_with("https://cdn.example.org/one.jpg", []),
        "https://cdn.example.org/one.jpg": httpx.Response(
            200, content=media.recompressed.read_bytes(), headers={"content-type": "image/jpeg"}),
    })  # fmt: skip
    rev = import_lines(
        run, tmp_path, ["https://a.example.org/p", "https://b.example.org/p"], capsys
    )
    run_candidates(run, site.client(tmp_path), rev, k=4, out="pages/two.json")
    calls: list[int] = []
    real = match.classify

    def spy(*args: Any) -> Any:
        calls.append(1)
        return real(*args)

    monkeypatch.setattr(match, "classify", spy)
    reused, _ = match.run_match(run, fetches=["pages/two.json"], file=None, out="match/a.json")
    assert len(calls) == 1  # one subject picture, one body
    first, second = reused.result.candidates
    assert (first.cls, first.alignment, first.phash_distance) == (
        second.cls, second.alignment, second.phash_distance)  # fmt: skip
    calls.clear()
    plain, _ = match.run_match(run, fetches=["pages/two.json"], file=None, out="match/b.json",
                               reuse=False)  # fmt: skip
    assert len(calls) == 2
    assert reused.result.model_dump() == plain.result.model_dump()


# --- AC11: earlier records -------------------------------------------------------------------


def test_records_written_before_still_validate() -> None:
    item = {
        "requested_url": PAGE, "final_url": PAGE, "outcome": "fetched", "status": 200,
        "content_type": "text/html", "kind": "page", "body": None, "text": None,
        "text_truncated": False, "sha1_base32": None, "title": None, "dates": [],
        "attributions": [], "ai_statements": [], "image_urls": [], "candidate": None,
        "found_on": None, "notes": [],
    }  # fmt: skip
    parsed = FetchItem.model_validate(item)
    assert parsed.page_image_index is None
    result = match_model.MatchResult.model_validate(
        {
            "subject": {"path": "input/a.jpg", "sha256": "0" * 64},
            "candidates": [],
            "thresholds": {},
            "tools": {},
        }
    )
    assert result.pages_without_picture == []


def test_firstseen_reads_a_match_record_without_the_new_fields(
    run: RunDir, tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    import firstseen
    from irr_common.envelope import Envelope

    run_intake(run, capsys)
    site = Site({
        PAGE: page_with("https://cdn.example.org/og.jpg", []),
        "https://cdn.example.org/og.jpg": httpx.Response(
            200, content=media.recompressed.read_bytes(), headers={"content-type": "image/jpeg"}),
    })  # fmt: skip
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    run_candidates(run, site.client(tmp_path), rev, k=4, out="pages/old.json")
    _doc, path = match.run_match(run, fetches=["pages/old.json"], file=None, out="match/new.json")
    data = json.loads(path.read_text("utf-8"))
    data["result"].pop("pages_without_picture")
    for row in data["result"]["candidates"]:
        row.pop("page_image_index")
    old = Envelope[match_model.MatchResult].model_validate(data)
    run.write_output("match/old.json", old)
    loaded, _ = firstseen.load_match(run, "match/old.json")
    assert loaded.result.candidates[0].page_image_index is None
    assert firstseen.load_fetches(run, loaded)


# --- AC14: help ------------------------------------------------------------------------------


@pytest.mark.parametrize("module", [fetch, match])
def test_help_says_what_a_page_picture_means(module: Any, capsys: Any) -> None:
    with pytest.raises(SystemExit):
        module.build_parser().parse_args(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert (
        "a picture the page names; it says this page carries the file, not that it is the "
        "picture the engine matched"
    ) in text


# --- M5-08 (N-5): analytics beacons are never requested ---------------------------------------

MATOMO = "https://matomo.example.org/matomo.php?idsite=5&rec=1"  # CORRECTIV's form in M5-07


def test_tracker_pictures_are_never_requested_and_the_page_says_so(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    imgs = [MATOMO, "https://www.facebook.com/tr?id=1&ev=PageView",
            "https://ssl.google-analytics.com/__utm.gif?x=1",
            "https://cdn.example.org/img3.png"]  # fmt: skip
    site = Site({PAGE: page_with(None, imgs),
                 "https://cdn.example.org/img3.png": picture(png(640, 480, 3))})  # fmt: skip
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    result = run_candidates(run, site.client(tmp_path), rev, k=4)
    assert [i.page_image_index for i in pictures_of(result)] == [3]
    assert not any("matomo" in u or "facebook" in u or "analytics" in u for u in site.requests)
    page = next(i for i in result.items if i.kind == "page")
    assert page.image_urls[:3] == imgs[:3]  # the page's own list is kept as it is
    assert page.notes.count(fetch.TRACKER_NOTE) == 1
    assert fetch.TRACKER_NOTE in get_args(fetch_model.FetchNote)  # a fixed note, no page text


def test_a_page_without_trackers_gets_no_tracker_note(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    rev = import_lines(run, tmp_path, [PAGE], capsys)
    result = run_candidates(run, ac1_site().client(tmp_path), rev, k=4)
    page = next(i for i in result.items if i.kind == "page")
    assert fetch.TRACKER_NOTE not in page.notes


@pytest.mark.parametrize(
    ("url", "tracker"),
    [
        (MATOMO, True),
        ("https://stats.example.org/piwik.php?idsite=1", True),
        ("https://cdn.example.org/pixel.gif", True),
        ("https://www.google-analytics.com/collect?v=1", True),
        ("https://stats.g.doubleclick.net/r/collect", True),
        ("https://pixel.wp.com/g.gif?blog=1", True),
        ("https://sb.scorecardresearch.com/p?c1=2", True),
        ("https://www.facebook.com/tr?id=1", True),
        ("https://www.facebook.com/tr/", True),
        ("https://www.facebook.com/trending.jpg", False),
        ("https://www.facebook.com/photo.php?fbid=1", False),
        ("https://cdn.example.org/matomo.php.jpg", False),
        ("https://notgoogle-analytics.com/a.png", False),
        ("https://cdn.example.org/img.png", False),
        ("not a url", False),
    ],
)
def test_is_tracker_picture(url: str, tracker: bool) -> None:
    assert fetch.is_tracker_picture(url) is tracker
