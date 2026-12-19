"""Tests for `factcheck.py` (task M5-03, ADR-0026 section 7), by acceptance criterion.

Offline: API answers come from the written recordings in `tests/fixtures/http/factcheck/`
(`tests/fixtures/factcheck_fixtures.py`: written from the discovery document's schema, never
recorded from the service) or from an `httpx.MockTransport`. No test calls
`factchecktools.googleapis.com`; the `live` test is run only by the maintainer (M5-07).
"""

import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import board
import factcheck
import httpx
import pytest
from irr_common import board_gates
from irr_common import http as http_module
from irr_common.cli import run_main
from irr_common.engines import factchecktools
from irr_common.envelope import InputRef, read_envelope
from irr_common.factcheck_model import FactcheckResult
from irr_common.factcheck_rules import factcheckers_sha256, load_sites
from irr_common.http import HttpClient
from irr_common.outputs import recorded_output
from irr_common.rundir import RunDir

from tests.conftest import record_test_file, write_test_output
from tests.fixtures.factcheck_fixtures import (
    BAD_KEY_QUERY,
    FULLFACT_URL,
    MALDITA_URL,
    NO_KEY_QUERY,
    NO_MATCH_QUERY,
    PUBLIC_IP,
    QUERY,
    RECORDINGS,
    REUTERS_URL,
    SEARCH_PAGE_1,
    SNOPES_URL,
    TEST_KEY,
    handler,
    make_recordings,
)
from tests.fixtures.make_fixtures import MediaFixtures

CONTEXT = (
    "Breaking: this pho\u200bto shows   the flooded speedway in Daytona after the storm "
    "last night, share before they delete it"
)
CONTEXT_QUERY = "Breaking: this photo shows the flooded speedway in Daytona after the storm"
Handler = Callable[[httpx.Request], httpx.Response]


def cli(argv: list[str], capsys: Any, main: Any = None) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main or factcheck.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


@pytest.fixture
def run(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    argv = ["init", "--run", str(target), "--subject", str(media.camera), "--context", CONTEXT]
    code, _, err = cli(argv, capsys, board.main)
    assert code == 0, err
    return RunDir.open(target)


@pytest.fixture(autouse=True)
def clean_environment(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Offline tests see no real key and no fixture directory unless they set one."""
    if request.node.get_closest_marker("live") is not None:
        return
    for name in (factcheck.KEY_ENV, "IRR_OFFLINE", "IRR_HTTP_FIXTURES"):
        monkeypatch.delenv(name, raising=False)


class Service:
    """A scripted API: every request is kept; `answer` gives the response."""

    def __init__(self, answer: Handler = handler) -> None:
        self.answer = answer
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        return self.answer(request)


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> Service:
    """Route the script's own HttpClient to the scripted API (no socket opens)."""
    scripted = Service()
    real = HttpClient

    def factory(cache_dir: Path, **kwargs: Any) -> HttpClient:
        if kwargs.get("offline"):
            return real(cache_dir, **kwargs)
        return real(cache_dir, transport=httpx.MockTransport(scripted),
                    resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None,
                    **kwargs)  # fmt: skip

    monkeypatch.setattr(http_module, "HttpClient", factory)
    return scripted


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any HTTP client built by the script fails the test."""

    def refuse(*args: Any, **kwargs: Any) -> HttpClient:
        raise AssertionError("factcheck.py links must not build an HTTP client")

    monkeypatch.setattr(http_module, "HttpClient", refuse)


def records(run: RunDir) -> list[Path]:
    return sorted((run.path / "factcheck").glob("factcheck-*.json"))


def only_record(run: RunDir) -> Path:
    found = records(run)
    assert len(found) == 1, found
    return found[0]


def result_of(path: Path) -> FactcheckResult:
    return read_envelope(path, FactcheckResult).result


def all_bytes(*roots: Path) -> bytes:
    return b"".join(
        p.read_bytes() for root in roots for p in sorted(root.rglob("*")) if p.is_file()
    )


def api_argv(run: RunDir, *extra: str) -> list[str]:
    return ["api", "--run", str(run.path), *extra]


# --- AC0, AC1: links without a key or network ------------------------------------------------


def test_links_need_no_key_and_no_network(run: RunDir, no_network: None, capsys: Any) -> None:
    assert factcheck.KEY_ENV not in os.environ
    code, out, err = cli(["links", "--run", str(run.path), "--language", "es"], capsys)
    assert code == 0, err
    path = only_record(run)
    doc = read_envelope(path, FactcheckResult)
    result = doc.result
    assert doc.schema_ == "irr.factcheck/1"
    assert doc.tool == "factcheck"
    assert doc.network.used is False
    assert doc.network.requests == []
    assert result.mode == "links"
    assert result.reviews == []
    assert result.image_url is None
    assert result.query is not None
    assert result.query.text == CONTEXT_QUERY  # 12 words, the hidden character removed
    assert result.query.untrusted is True
    assert result.tools == {"factcheckers_sha256": factcheckers_sha256()}
    explorer = result.links[0]
    assert explorer.kind == "explorer"
    assert explorer.url == (
        "https://toolbox.google.com/factcheck/explorer/search/"
        "Breaking%3A%20this%20photo%20shows%20the%20flooded%20speedway%20in%20Daytona%20after"
        "%20the%20storm;hl=es"
    )
    spanish = [name for name, _, languages in load_sites() if "es" in languages]
    assert [link.publisher for link in result.links[1:]] == spanish
    assert len(spanish) >= 5
    for link in result.links[1:]:
        assert link.kind == "site"
        assert link.url.startswith(f"https://www.bing.com/search?q=site%3A{link.domain}%20Breaking")
        assert f"{link.publisher}: {link.url}" in out  # one printed link per selected site
    assert f"Fact Check Explorer: {explorer.url}" in out
    assert out.splitlines()[-1] == f"-> {path.as_posix()}"
    assert len(out.splitlines()) <= 25
    assert recorded_output(run, run.relative(path), doc_sha(path), "irr.factcheck/1") is not None


def doc_sha(path: Path) -> str:
    from irr_common.hashing import sha256_file

    return sha256_file(path)


def test_links_without_a_language_list_every_site(
    run: RunDir, no_network: None, capsys: Any
) -> None:
    code, out, err = cli(["links", "--run", str(run.path), "--query", "old flood photo"], capsys)
    assert code == 0, err
    result = result_of(only_record(run))
    sites = load_sites()
    assert [link.domain for link in result.links[1:]] == [domain for _, domain, _ in sites]
    assert result.links[0].url.endswith("/search/old%20flood%20photo")  # no hl without a language
    # The contract's 25 lines hold the Explorer link and the first sites; the record has all.
    assert len(out.splitlines()) <= 25
    assert "more site links in the record" in out
    assert "not findings" in out


def test_a_given_query_is_cleaned_untrusted_text(
    run: RunDir, no_network: None, capsys: Any
) -> None:
    dirty = "old\u202e flood\u200b   photo\n" + "x" * 400
    code, _, err = cli(["links", "--run", str(run.path), "--query", dirty], capsys)
    assert code == 0, err
    query = result_of(only_record(run)).query
    assert query is not None
    assert query.text.startswith("old flood photo x")
    assert len(query.text) == 300
    assert "\u202e" not in only_record(run).read_text(encoding="utf-8")


def test_links_are_deterministic(run: RunDir, no_network: None, capsys: Any) -> None:
    argv = ["links", "--run", str(run.path), "--language", "en"]
    assert cli(argv, capsys)[0] == 0
    first = result_of(only_record(run)).model_dump_json()
    assert cli(argv, capsys)[0] == 0
    assert result_of(only_record(run)).model_dump_json() == first


@pytest.mark.parametrize(
    "extra", [["--query", " \u200b "], ["--language", "not a code"], ["--language", "e"]]
)
def test_links_refuse_bad_arguments(run: RunDir, capsys: Any, extra: list[str]) -> None:
    code, _, err = cli(["links", "--run", str(run.path), *extra], capsys)
    assert code == 2, err
    assert records(run) == []


def test_links_out_path_outside_the_run_is_refused(run: RunDir, capsys: Any) -> None:
    code, _, _ = cli(["links", "--run", str(run.path), "--out", "../x.json"], capsys)
    assert code == 4


def test_out_may_not_replace_the_board_or_another_scripts_record(
    run: RunDir, no_network: None, capsys: Any
) -> None:
    board_bytes = (run.path / "board.json").read_bytes()
    write_test_output(run, "pages/fetch-00000000.json", {"items": []}, schema="irr.fetch/1")
    fetch_bytes = (run.path / "pages" / "fetch-00000000.json").read_bytes()
    for out in ("board.json", "BOARD.JSON", "pages/fetch-00000000.json", ".irr/outputs.jsonl"):
        code, _, err = cli(["links", "--run", str(run.path), "--out", out], capsys)
        assert code == 4, (out, err)
    assert (run.path / "board.json").read_bytes() == board_bytes
    assert (run.path / "pages" / "fetch-00000000.json").read_bytes() == fetch_bytes
    # Its own earlier record may be replaced (the default name does that on a repeated call).
    for _ in range(2):
        argv = ["links", "--run", str(run.path), "--out", "factcheck/mine.json"]
        assert cli(argv, capsys)[0] == 0


def test_a_missing_run_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    code, _, _ = cli(["links", "--run", str(tmp_path / "nope")], capsys)
    assert code == 2


# --- AC2: the key ----------------------------------------------------------------------------


def test_api_without_a_key_is_exit_3_naming_the_variable_and_links(
    run: RunDir, service: Service, capsys: Any
) -> None:
    code, _, err = cli(api_argv(run, "--query", QUERY), capsys)
    assert code == 3
    assert "IRR_FACTCHECK_API_KEY" in err
    assert "factcheck.py links" in err
    assert service.requests == []
    assert records(run) == []


def test_the_key_goes_in_the_header_and_nowhere_else(
    run: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    code, out, err = cli(api_argv(run, "--query", QUERY, "--language", "en"), capsys)
    assert code == 0, err
    assert len(service.requests) == 2  # the second page follows nextPageToken
    for request in service.requests:
        assert request.method == "GET"
        assert request.headers["x-goog-api-key"] == TEST_KEY
        assert TEST_KEY not in str(request.url)
        assert "key" not in request.url.params
    first = service.requests[0].url
    assert first.host == "factchecktools.googleapis.com"
    assert first.path == "/v1alpha1/claims:search"
    assert dict(first.params) == {"query": QUERY, "languageCode": "en", "pageSize": "20"}
    assert service.requests[1].url.params["pageToken"] == "CAo-page-2"
    stored = all_bytes(run.path, run.path.parent / ".irr-cache")
    assert TEST_KEY.encode() not in stored
    assert TEST_KEY not in out + err
    doc = read_envelope(only_record(run), FactcheckResult)
    assert TEST_KEY not in json.dumps(doc.params)
    assert doc.network.used is True
    assert len(doc.network.requests) == 2
    assert all(TEST_KEY not in request.url for request in doc.network.requests)


def test_the_value_proxy_sends_no_key_header(
    run: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(factcheck.KEY_ENV, "proxy")
    code, _, err = cli(api_argv(run, "--query", QUERY, "--language", "en"), capsys)
    assert code == 0, err
    assert service.requests
    for request in service.requests:
        assert "x-goog-api-key" not in request.headers
        assert "authorization" not in request.headers
        assert "key" not in request.url.params
    assert factchecktools.key_headers("proxy") == {}
    assert factchecktools.key_headers(" Proxy ") == {}
    assert factchecktools.key_headers(TEST_KEY) == {"X-goog-api-key": TEST_KEY}


def test_the_record_name_does_not_depend_on_the_key(
    run: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key in (TEST_KEY, "another-key-000000"):
        monkeypatch.setenv(factcheck.KEY_ENV, key)
        assert cli(api_argv(run, "--query", QUERY, "--language", "en"), capsys)[0] == 0
    assert len(records(run)) == 1


# --- AC3: which picture URLs may be sent -----------------------------------------------------

PICTURE = "https://img.site-a.com/copies/flood.jpg"
FINAL = "https://cdn.site-a.com/copies/flood-final.jpg"


def match_row(number: int, **fields: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": f"M{number}",
        "image": {"path": f"pages/images/{number}.jpg", "sha256": f"{number:064x}"},
        "fetch": {"path": "pages/fetch-00000000.json", "sha256": "f" * 64},
        "candidate": {"revsearch_sha256": "e" * 64, "id": f"K{number}"},
        "page_url": f"https://site-{number}.com/story",
        "image_url": f"https://img.site-{number}.com/picture.jpg",
        "class": "recompressed",
        "keyframe": None,
        "phash_distance": 0,
        "dhash_distance": 0,
        "alignment": None,
        "local_difference": None,
        "flat": False,
        "page_origin_basis": "engine",
        "image_final_url": None,
        "near_threshold": False,
    }
    row.update(fields)
    return row


def write_match(run: RunDir, rows: list[dict[str, Any]], rel: str = "match/match-1.json") -> str:
    subject = board_subject(run)
    result = {
        "subject": subject.model_dump(),
        "candidates": rows,
        "thresholds": {},
        "tools": {},
        "pages_without_picture": [],
    }
    write_test_output(run, rel, result, schema="irr.match/1")
    return rel


def board_subject(run: RunDir) -> InputRef:
    from irr_common.board_store import load_board

    return load_board(run).subject_files[0]


def source_record(run: RunDir, rel: str, schema: str, **result: Any) -> dict[str, str]:
    """A recorded revsearch or factcheck record of this run, as a row's `candidate`."""
    if schema == "irr.revsearch/1":
        body: dict[str, Any] = {
            "subject": board_subject(run).model_dump(),
            "upload": None,
            "links": [],
            "candidates": [],
            "engine": "tineye",
            **result,
        }
    else:
        body = {"query": {"text": "q", "untrusted": True}, "image_url": None, "language": None,
                "links": [], "reviews": [], "tools": {}, **result}  # fmt: skip
    ref = write_test_output(run, rel, body, schema=schema, inputs=[])
    return {"revsearch_sha256": ref.sha256, "id": "K1"}


LISTED = "https://img.listed.org/"
SAVED_PAGE = {"parser": "bing-web/1", "browser": None, "browser_version": None, "headless": None,
              "outcome": "ok", "page": None, "screenshot": None}  # fmt: skip
LIVE_BROWSER = {**SAVED_PAGE, "browser": "chrome", "browser_version": "156", "headless": False}


@pytest.fixture
def matched(run: RunDir) -> RunDir:
    def listed(number: int, name: str, candidate: dict[str, str] | None) -> dict[str, Any]:
        return match_row(number, image_url=LISTED + name, page_origin_basis="listed",
                         candidate=candidate, **{"class": "crop"})  # fmt: skip

    review = source_record(run, "factcheck/api.json", "irr.factcheck/1", mode="api")
    links = source_record(run, "factcheck/links.json", "irr.factcheck/1", mode="links")
    engine = source_record(run, "search/api.json", "irr.revsearch/1", mode="api")
    live = source_record(run, "search/live.json", "irr.revsearch/1", mode="browser",
                         browser=LIVE_BROWSER)  # fmt: skip
    saved = source_record(run, "search/saved.json", "irr.revsearch/1", mode="browser",
                          browser=SAVED_PAGE)  # fmt: skip
    imported = source_record(run, "search/import.json", "irr.revsearch/1", mode="import")
    found_by_text = source_record(run, "factcheck/import.json", "irr.factcheck/1", mode="import")
    other_run = write_test_output(run, "search/other.json", {
        "subject": board_subject(run).model_dump(), "upload": None, "links": [],
        "candidates": [], "engine": "tineye", "mode": "api",
    }, schema="irr.revsearch/1", inputs=[], run_id="20250101T000000Z-0000000b")  # fmt: skip
    write_match(
        run,
        [
            match_row(1, image_url=PICTURE, image_final_url=FINAL, page_origin_basis="engine"),
            listed(2, "a.jpg", review),
            listed(8, "engine.jpg", engine),
            listed(9, "live.jpg", live),
            listed(10, "imported-share-page.jpg", imported),
            listed(11, "saved-page.jpg", saved),
            listed(12, "links-record.jpg", links),
            listed(13, "unknown-record.jpg", {"revsearch_sha256": "e" * 64, "id": "K1"}),
            listed(14, "no-candidate.jpg", None),
            listed(15, "other-run.jpg", {"revsearch_sha256": other_run.sha256, "id": "K1"}),
            listed(16, "factcheck-import.jpg", found_by_text),  # M8-07: not an index
            match_row(3, image_url="https://img.imported.org/typed.jpg",
                      page_origin_basis="same_domain"),
            match_row(4, image_url="https://private.example/signed.jpg?sig=abc", candidate=None,
                      page_url=None, page_origin_basis=None),
            match_row(5, image_url="https://img.near.org/limit.jpg", near_threshold=True),
            match_row(6, image_url="https://img.other.org/different.jpg",
                      **{"class": "different"}),
            match_row(7, image_url="https://img.edit.org/edited.jpg", **{"class": "edited"}),
        ],
    )  # fmt: skip
    return run


@pytest.mark.parametrize(
    "url",
    [
        PICTURE,
        FINAL,
        LISTED + "a.jpg",
        LISTED + "engine.jpg",
        LISTED + "live.jpg",
        "HTTPS://IMG.SITE-A.COM/copies/flood.jpg",
    ],
)
def test_image_url_of_a_public_near_duplicate_row_is_sent(
    matched: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    code, out, err = cli(api_argv(matched, "--image-url", url, "--language", "en"), capsys)
    assert code == 0, err
    assert len(service.requests) == 1
    sent = service.requests[0].url
    assert sent.path == "/v1alpha1/claims:imageSearch"
    assert set(sent.params) == {"imageUri", "languageCode", "pageSize"}  # no maxAgeDays, no key
    doc = read_envelope(only_record(matched), FactcheckResult)
    assert doc.result.image_url == sent.params["imageUri"]
    assert doc.result.query is None
    assert [ref.path for ref in doc.inputs] == ["match/match-1.json"]
    if url == PICTURE:
        assert [review.url for review in doc.result.reviews] == [REUTERS_URL]
        assert "picture URL sent" in out


@pytest.mark.parametrize(
    "url",
    [
        "https://img.imported.org/typed.jpg",  # an imported candidate's own URL (same_domain)
        # A picture a fetched page lists, when the page itself was typed or fed by hand (an
        # unlisted share page names its picture too): refused whatever the page lists.
        LISTED + "imported-share-page.jpg",
        LISTED + "saved-page.jpg",  # browsersearch.py --from-page counts as an import
        LISTED + "links-record.jpg",
        LISTED + "unknown-record.jpg",
        LISTED + "no-candidate.jpg",
        LISTED + "other-run.jpg",
        LISTED + "factcheck-import.jpg",  # a review page found by text (M8-07)
        "https://private.example/signed.jpg?sig=abc",  # a fetch.py --url item (no candidate)
        "https://img.near.org/limit.jpg",  # near a limit
        "https://img.other.org/different.jpg",  # not the same picture
        "https://img.edit.org/edited.jpg",  # `edited` is not a NEAR_DUP class
        "https://arbitrary.example/picture.jpg",
        "https://site-1.com/story",  # a row's page URL is not its picture URL
        "input/camera.jpg",  # the subject's path
        "file:///tmp/subject.jpg",
        "",
    ],
)
def test_any_other_image_url_is_refused_before_anything_is_sent(
    matched: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    code, _, err = cli(api_argv(matched, "--image-url", url), capsys)
    assert code == 4, err
    assert "private link" in err
    assert service.requests == []
    assert records(matched) == []


def test_the_subject_file_name_is_refused(
    matched: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    subject = board_subject(matched).path
    code, _, _ = cli(api_argv(matched, "--image-url", subject), capsys)
    assert code == 4
    assert service.requests == []


def test_the_policy_is_checked_without_a_key_too(
    matched: RunDir, service: Service, capsys: Any
) -> None:
    code, _, _ = cli(api_argv(matched, "--image-url", "https://arbitrary.example/p.jpg"), capsys)
    assert code == 4


def test_a_match_file_that_is_not_a_recorded_output_allows_nothing(
    run: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A hand-written match file, an edited one, and one of another run give no permission."""
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    rel = write_match(run, [match_row(1, image_url=PICTURE)])
    path = run.path / rel
    original = path.read_bytes()
    path.write_bytes(original.replace(b"flood.jpg", b"other.jpg"))  # edited after recording
    assert cli(api_argv(run, "--image-url", PICTURE), capsys)[0] == 4
    assert cli(api_argv(run, "--image-url", PICTURE.replace("flood", "other")), capsys)[0] == 4
    path.unlink()
    (run.path / "match" / "copy.json").write_bytes(original)  # never recorded at this path
    assert cli(api_argv(run, "--image-url", PICTURE), capsys)[0] == 4
    other = json.loads(original)
    other["run_id"] = "20250101T000000Z-0000000b"
    record_test_file(run, "match/other-run.json", json.dumps(other).encode("utf-8"))
    assert cli(api_argv(run, "--image-url", PICTURE), capsys)[0] == 4
    assert service.requests == []


# --- AC4: answers, paging, offline replay, refusals ------------------------------------------


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)


def offline_argv(run: RunDir, query: str, *extra: str) -> list[str]:
    return api_argv(run, "--query", query, "--language", "en", "--offline", *extra)


def test_the_written_answers_parse_into_reviews_with_every_field(
    run: RunDir, recorded: None, capsys: Any
) -> None:
    code, out, err = cli(offline_argv(run, QUERY), capsys)
    assert code == 0, err
    doc = read_envelope(only_record(run), FactcheckResult)
    result = doc.result
    assert result.mode == "api"
    assert result.links == []
    assert result.query is not None
    assert result.query.text == QUERY
    assert [review.id for review in result.reviews] == ["K1", "K2", "K3", "K4", "K5"]
    assert [review.url for review in result.reviews] == [
        FULLFACT_URL,
        SNOPES_URL,
        "https://blog-d.org/checks/milton",
        MALDITA_URL,
        REUTERS_URL,
    ]
    first = result.reviews[0].model_dump()
    assert first == {
        "id": "K1",
        "claim_text": {
            "text": "A photo shows Palestinians celebrating the recent ceasefire deal",
            "untrusted": True,
        },
        "claimant": {"text": "Claimant 1", "untrusted": True},
        "claim_date": "2025-01-16T00:00:00Z",
        "publisher_name": {"text": "Full Fact", "untrusted": True},
        "publisher_site": {"text": "fullfact.org", "untrusted": True},
        "url": FULLFACT_URL,
        "title": {
            "text": "Old photo of Palestinians celebrating shared as recent",
            "untrusted": True,
        },
        "textual_rating": {"text": "This is an old photo.", "untrusted": True},
        "review_date": "2025-01-21T15:34:08Z",
        "language": "en",
        "listed_publisher": "Full Fact",
    }
    snopes, blog, maldita, reuters = result.reviews[1:]
    assert snopes.claim_date == "2024-10-09T10:00:00Z"  # an offset becomes UTC
    assert snopes.listed_publisher == "Snopes.com"
    assert blog.listed_publisher is None  # anyone can publish ClaimReview markup
    assert blog.review_date is None  # "not a date"
    assert blog.language == "en-US"
    assert blog.title is not None
    assert blog.title.text == "Milton pictures <b>checked</b>"  # kept as data, hidden char removed
    assert blog.textual_rating is not None
    assert blog.textual_rating.text == "Fake news"
    assert maldita.claimant is None
    assert maldita.claim_date is None
    assert maldita.listed_publisher == "Maldita.es"
    assert reuters.listed_publisher == "Reuters"
    assert doc.warnings == ["result 5: no usable review URL; skipped"]
    assert [request.from_cache for request in doc.network.requests] == [True, True]
    lines = out.splitlines()
    assert "K1 Full Fact | This is an old photo. | 2025-01-21 | " + FULLFACT_URL in lines
    assert "K3 Some Blog (not listed) | Fake news | - | https://blog-d.org/checks/milton" in lines
    assert "Fetch the review pages (fetch.py --candidates <this file>)" in out
    assert "a review counts only when its page shows the picture (ADR-0026)." in out
    assert lines[-1] == f"-> {only_record(run).as_posix()}"
    assert len(lines) <= 25


def test_offline_replay_is_byte_identical(
    run: RunDir, recorded: None, service: Service, capsys: Any
) -> None:
    assert cli(offline_argv(run, QUERY), capsys)[0] == 0
    first = result_of(only_record(run)).model_dump_json()
    assert cli(offline_argv(run, QUERY), capsys)[0] == 0
    assert result_of(only_record(run)).model_dump_json() == first
    # The same request answered by the scripted service gives the same result.
    code, _, err = cli(api_argv(run, "--query", QUERY, "--language", "en", "--out",
                                "factcheck/online.json"), capsys)  # fmt: skip
    assert code == 0, err
    assert result_of(run.path / "factcheck" / "online.json").model_dump_json() == first
    assert len(service.requests) == 2


def test_paging_stops_at_the_limit(
    run: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    code, _, err = cli(api_argv(run, "--query", QUERY, "--limit", "2"), capsys)
    assert code == 0, err
    assert len(service.requests) == 1  # the first page already holds 3 rows
    assert service.requests[0].url.params["pageSize"] == "2"
    assert [review.id for review in result_of(only_record(run)).reviews] == ["K1", "K2"]


def test_paging_is_bounded(run: RunDir, tmp_path: Path) -> None:
    def endless(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"claims": [], "nextPageToken": "again"})

    seen = Service(endless)
    client = HttpClient(tmp_path / "cache", offline=False, transport=httpx.MockTransport(seen),
                        resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None)  # fmt: skip
    with client:
        rows = factchecktools.search(client, TEST_KEY, query="q", image_url=None, language=None,
                                     max_age_days=7, limit=5)  # fmt: skip
    assert rows == []
    # A token that never ends is one more request; after that the same page comes from the
    # cache, and the loop ends at MAX_PAGES.
    assert len(seen.requests) == 2
    assert seen.requests[0].url.params["maxAgeDays"] == "7"
    assert factchecktools.MAX_PAGES == 10


def test_no_match_is_an_empty_record(run: RunDir, recorded: None, capsys: Any) -> None:
    code, out, err = cli(offline_argv(run, NO_MATCH_QUERY), capsys)
    assert code == 0, err
    assert result_of(only_record(run)).reviews == []
    assert "reviews reported: 0" in out


def test_an_offline_run_without_any_recording_is_exit_3(
    run: RunDir, recorded: None, capsys: Any
) -> None:
    code, _, err = cli(offline_argv(run, "never recorded"), capsys)
    assert code == 3
    assert "offline" in err
    assert records(run) == []


@pytest.mark.parametrize("query", [NO_KEY_QUERY, BAD_KEY_QUERY])
def test_the_recorded_refusals_are_exit_3_refused_the_key(
    run: RunDir, recorded: None, capsys: Any, query: str
) -> None:
    code, _, err = cli(offline_argv(run, query), capsys)
    assert code == 3
    assert "refused the key" in err
    assert "IRR_FACTCHECK_API_KEY" in err
    assert TEST_KEY not in err
    assert "unregistered" not in err  # the service's own text is not repeated
    assert "API key not valid" not in err
    assert records(run) == []


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "bad query"}}),
        (500, {}),
        (429, {}),
        (200, "not json"),
        (200, ["a list"]),
        (200, {"claims": "not a list"}),
    ],
)
def test_other_failures_are_exit_3_without_the_key_message(
    run: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch,
    status: int, body: Any,
) -> None:  # fmt: skip
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    content = body.encode() if isinstance(body, str) else json.dumps(body).encode()
    service.answer = lambda request: httpx.Response(status, content=content)
    code, _, err = cli(api_argv(run, "--query", QUERY), capsys)
    assert code == 3, err
    assert "refused the key" not in err
    assert TEST_KEY not in err
    assert records(run) == []


@pytest.mark.parametrize(
    "extra",
    [
        ["--query", QUERY, "--limit", "0"],
        ["--query", QUERY, "--limit", "51"],
        ["--query", QUERY, "--max-age-days", "0"],
        ["--query", QUERY, "--language", "english language"],
        ["--query", "\u200b"],
        ["--image-url", PICTURE, "--max-age-days", "30"],
    ],
)
def test_bad_api_arguments_are_exit_2(
    matched: RunDir, service: Service, capsys: Any, monkeypatch: pytest.MonkeyPatch,
    extra: list[str],
) -> None:  # fmt: skip
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    code, _, _ = cli(api_argv(matched, *extra), capsys)
    assert code == 2
    assert service.requests == []


def test_query_and_image_url_exclude_each_other(matched: RunDir, capsys: Any) -> None:
    code, _, _ = cli(api_argv(matched, "--query", QUERY, "--image-url", PICTURE), capsys)
    assert code == 2
    code, _, _ = cli(api_argv(matched), capsys)
    assert code == 2


def test_the_key_is_not_an_argument(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        factcheck.main(["api", "--help"])
    options = set(re.findall(r"--[a-z-]+", capsys.readouterr().out.split("options:")[1]))
    assert {"--query", "--image-url", "--limit", "--offline"} <= options
    assert not any("key" in option for option in options)


def test_the_recordings_are_current(tmp_path: Path) -> None:
    fresh = tmp_path / "recordings"
    make_recordings(fresh, tmp_path / "cache")
    committed = {p.name: p.read_bytes() for p in RECORDINGS.iterdir() if p.is_file()}
    committed.pop("README.md", None)
    regenerated = {p.name: p.read_bytes() for p in fresh.iterdir()}
    assert regenerated.keys() == committed.keys()
    for name, data in regenerated.items():
        assert TEST_KEY.encode() not in data
        if name.endswith(".json"):
            left = {k: v for k, v in json.loads(data).items() if k != "recorded_at"}
            right = {k: v for k, v in json.loads(committed[name]).items() if k != "recorded_at"}
            assert left == right, name
        else:
            assert data == committed[name], name


def test_the_written_answer_has_the_documented_shape() -> None:
    rows, token = factchecktools.parse(SEARCH_PAGE_1)
    assert token == "CAo-page-2"  # noqa: S105 - a page token of the written answer
    assert [row.publisher_name for row in rows] == ["Full Fact", "Snopes", "Some Blog"]
    assert factchecktools.parse({}) == ([], None)
    assert factchecktools.parse({"results": [{"claim": None}, "x"]}) == ([], None)


# --- AC9: the board --------------------------------------------------------------------------


def test_the_schema_has_a_resolver_and_no_predicate(
    run: RunDir, recorded: None, capsys: Any
) -> None:
    assert cli(offline_argv(run, QUERY), capsys)[0] == 0
    document = json.loads(only_record(run).read_text(encoding="utf-8"))
    schema = "irr.factcheck/1"
    assert schema == factcheck.SCHEMA
    assert board_gates.has_origin_resolver(schema)
    assert board_gates.declared_origin(schema) is None
    assert schema not in board_gates.registered_schemas()  # no gate predicate
    assert board_gates.declared_families(schema) == frozenset()  # never `computed`
    assert schema in board_gates.READ_REFUSED_SCHEMAS
    assert board_gates.origin_group(schema) == "irr.match/1"
    origins = [
        board_gates.resolve_origin(schema, document, f"/result/reviews/{i}") for i in range(5)
    ]
    assert origins == [
        "domain:fullfact.org",
        "domain:snopes.com",
        "domain:blog-d.org",
        "domain:maldita.es",
        "domain:reuters.com",
    ]
    for pointer in ("/result", "/result/reviews", "/result/reviews/0/url", "/result/query", None):
        assert board_gates.resolve_origin(schema, document, pointer) is None


@pytest.mark.parametrize(
    ("kind", "extra", "message"),
    [
        ("read", ["--quote", "This is an old photo.", "--pointer", "/result/reviews/0"],
         "may not quote"),
        ("computed", ["--family", "factcheck", "--pointer", "/result/reviews/0"],
         "computed evidence must cite"),
    ],
)  # fmt: skip
def test_a_record_cannot_be_quoted_or_cited_as_computed(
    run: RunDir, recorded: None, capsys: Any, kind: str, extra: list[str], message: str
) -> None:
    assert cli(offline_argv(run, QUERY), capsys)[0] == 0
    rel = run.relative(only_record(run))
    argv = ["evidence", "add", "--run", str(run.path), "--target", "H:authentic", "--direction",
            "contradicts", "--kind", kind, "--strength", "5", "--file", rel, "--why",
            "A fact-check says the photo is old.", *extra]  # fmt: skip
    code, _, err = cli(argv, capsys, board.main)
    assert code == 2
    assert message in err


def test_a_record_that_traces_to_the_subject_is_still_not_computed(
    matched: RunDir, recorded: None, capsys: Any
) -> None:
    """An `--image-url` record has a match record as its input, so it traces to the subject;
    it is refused as `computed` all the same: the schema declares no families."""
    argv = api_argv(matched, "--image-url", PICTURE, "--language", "en", "--offline")
    assert cli(argv, capsys)[0] == 0
    rel = matched.relative(only_record(matched))
    for family in ("factcheck", "match", "sun"):
        argv = ["evidence", "add", "--run", str(matched.path), "--target", "H:authentic",
                "--direction", "contradicts", "--kind", "computed", "--family", family,
                "--strength", "8", "--file", rel, "--pointer", "/result/reviews/0", "--why",
                "A fact-check says the photo is old."]  # fmt: skip
        code, _, err = cli(argv, capsys, board.main)
        assert code == 2, err
        assert "family" in err or "families" in err


def test_a_links_record_resolves_no_origin(run: RunDir, no_network: None, capsys: Any) -> None:
    assert cli(["links", "--run", str(run.path)], capsys)[0] == 0
    document = json.loads(only_record(run).read_text(encoding="utf-8"))
    for pointer in ("/result/links/0", "/result/links/1", "/result/reviews/0"):
        assert board_gates.resolve_origin("irr.factcheck/1", document, pointer) is None


# --- help and live ---------------------------------------------------------------------------


def test_help_says_what_a_record_does_not_mean(capsys: Any) -> None:
    for argv in (["--help"], ["links", "--help"], ["api", "--help"]):
        with pytest.raises(SystemExit):
            factcheck.main(argv)
        text = " ".join(capsys.readouterr().out.split())
        assert "discovery only" in text
        assert "gives no gate tag and cannot be quoted" in text
    assert "never the subject file" in text
    assert "IRR_FACTCHECK_API_KEY" in text


@pytest.mark.live
def test_live_text_search_answers(run: RunDir, capsys: Any) -> None:
    """Maintainer only (M5-07): needs IRR_FACTCHECK_API_KEY and the network."""
    if not os.environ.get(factcheck.KEY_ENV):
        pytest.skip("no IRR_FACTCHECK_API_KEY")
    code, _, err = cli(api_argv(run, "--query", "old flood photo", "--limit", "5"), capsys)
    assert code == 0, err
