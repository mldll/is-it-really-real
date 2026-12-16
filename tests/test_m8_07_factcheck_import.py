"""`factcheck.py import`: review pages found by text become a fact-check record (task M8-07,
ADR-0026 as amended by M8-07), by acceptance criterion.

Offline: the review page is the recorded Full Fact page of M5-04 served by an
`httpx.MockTransport`, with its rating replaced for the AI and altered classes (as
`tests/test_m6_18_factcheck.py` builds its ratings); its pictures are synthetic. No socket opens.
"""

import json
from pathlib import Path
from typing import Any

import board
import factcheck
import fetch
import intake
import match
import pytest
from irr_common import http as http_module
from irr_common.board_store import load_board
from irr_common.envelope import read_envelope
from irr_common.factcheck_model import MAX_REVIEWS, FactcheckResult
from irr_common.factcheck_rules import factcheckers_sha256
from irr_common.http import HttpClient, Throttle
from irr_common.outputs import recorded_output
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.fixtures.factcheck_fixtures import FULLFACT_RATING, FULLFACT_URL, PAGE_URLS, page_bytes
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_factcheck_match_pipeline import FULLFACT_IMAGE, TIME, Web, cli, ok

UNLISTED = "https://unlisted-checker.example/review/old-photo"


@pytest.fixture
def run(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    ok(board.main, ["init", "--run", str(target), "--subject", str(media.camera), "--context",
                    "Palestinians celebrating the Gaza ceasefire deal, January 2025"],
       capsys)  # fmt: skip
    return RunDir.open(target)


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any HTTP client built by the script fails the test."""

    def refuse(*args: Any, **kwargs: Any) -> HttpClient:
        raise AssertionError("factcheck.py import must not build an HTTP client")

    monkeypatch.setattr(http_module, "HttpClient", refuse)


def results_file(tmp_path: Path, text: str | bytes, name: str = "reviews.txt") -> Path:
    path = tmp_path / name
    if isinstance(text, str):
        path.write_text(text, encoding="utf-8", newline="\n")
    else:
        path.write_bytes(text)
    return path


def import_argv(run: RunDir, results: Path, *extra: str) -> list[str]:
    return ["import", "--run", str(run.path), "--results", str(results), *extra]


def only_record(run: RunDir) -> Path:
    found = sorted((run.path / "factcheck").glob("factcheck-*.json"))
    assert len(found) == 1, found
    return found[0]


# --- AC1, AC3: the record -------------------------------------------------------------------


def test_import_writes_a_record_of_the_review_urls(
    run: RunDir, tmp_path: Path, no_network: None, capsys: Any
) -> None:
    """AC1 and AC3: URLs in order, comments and blank lines ignored, a bad line and a repeated
    URL skipped with their line numbers; every index field null; the listed publisher named."""
    text = (
        "# reviews found by a web search\n"
        "\n"
        f"{FULLFACT_URL}\n"
        "not a url\n"
        f"{UNLISTED}\thttps://img.example/p.jpg\n"
        f"  {UNLISTED}  \n"
        f"{FULLFACT_URL}#comments\n"
    )
    results = results_file(tmp_path, text)
    argv = import_argv(run, results, "--query", "ceasefire celebration photo", "--language", "en")
    code, out, err = cli(factcheck.main, argv, capsys)
    assert code == 0, err
    path = only_record(run)
    doc = read_envelope(path, FactcheckResult)
    result = doc.result
    assert result.mode == "import"
    assert result.query is not None
    assert result.query.text == "ceasefire celebration photo"
    assert (result.image_url, result.language, result.links) == (None, "en", [])
    assert result.tools == {"factcheckers_sha256": factcheckers_sha256()}
    assert [(r.id, r.url) for r in result.reviews] == [("K1", FULLFACT_URL), ("K2", UNLISTED)]
    first, second = result.reviews
    assert first.listed_publisher == "Full Fact"
    assert second.listed_publisher is None
    for review in result.reviews:
        assert review.model_dump(exclude={"id", "url", "listed_publisher"}) == {
            "claim_text": None, "claimant": None, "claim_date": None, "publisher_name": None,
            "publisher_site": None, "title": None, "textual_rating": None, "review_date": None,
            "language": None,
        }  # fmt: skip
    assert any(w.startswith("line 4:") for w in doc.warnings), doc.warnings
    assert any(w.startswith("line 5:") for w in doc.warnings), doc.warnings
    assert any(w.startswith("line 7:") and "already" in w for w in doc.warnings), doc.warnings
    data = results.read_bytes()
    (copy,) = doc.inputs
    assert copy.path.startswith("factcheck/imported/")
    assert copy.path.endswith(".txt")
    assert (run.path / copy.path).read_bytes() == data
    assert recorded_output(run, run.relative(path), doc_sha(path), "irr.factcheck/1") is not None
    assert doc.network.used is False
    assert doc.network.requests == []
    assert doc.params["command"] == "import"
    assert doc.params["results"] == copy.path
    assert "reviews imported: 2 (1 listed)" in out
    assert "--top 2 --page-pictures 8" in out


def doc_sha(path: Path) -> str:
    from irr_common.hashing import sha256_file

    return sha256_file(path)


def test_at_most_fifty_reviews_are_kept(run: RunDir, tmp_path: Path, capsys: Any) -> None:
    urls = "".join(f"https://fullfact.org/online/review-{n}/\n" for n in range(MAX_REVIEWS + 3))
    code, _, err = cli(factcheck.main, import_argv(run, results_file(tmp_path, urls)), capsys)
    assert code == 0, err
    doc = read_envelope(only_record(run), FactcheckResult)
    assert len(doc.result.reviews) == MAX_REVIEWS
    assert doc.result.reviews[-1].id == f"K{MAX_REVIEWS}"
    assert any("3 more skipped" in w for w in doc.warnings), doc.warnings


def test_an_import_without_a_usable_url_gives_no_next_step(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    code, out, err = cli(factcheck.main, import_argv(run, results_file(tmp_path, "# none\n")),
                         capsys)  # fmt: skip
    assert code == 0, err
    assert read_envelope(only_record(run), FactcheckResult).result.reviews == []
    assert "reviews imported: 0" in out
    assert "fetch.py --candidates" not in out


def test_import_is_deterministic(run: RunDir, tmp_path: Path, capsys: Any) -> None:
    results = results_file(tmp_path, f"{FULLFACT_URL}\n")
    assert cli(factcheck.main, import_argv(run, results), capsys)[0] == 0
    first = json.loads(only_record(run).read_text(encoding="utf-8"))
    assert cli(factcheck.main, import_argv(run, results), capsys)[0] == 0
    second = json.loads(only_record(run).read_text(encoding="utf-8"))
    for doc in (first, second):
        doc.pop("created_at")
    assert first == second


# --- AC2: refusals ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", ["missing", "directory", "not-utf8", "too-big", "language"])
def test_bad_results_files_and_arguments_are_exit_2(
    run: RunDir, tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    extra: list[str] = []
    if case == "missing":
        results = tmp_path / "absent.txt"
    elif case == "directory":
        results = tmp_path / "folder"
        results.mkdir()
    elif case == "not-utf8":
        results = results_file(tmp_path, b"\xff\xfe" + FULLFACT_URL.encode("utf-16-le"))
    elif case == "too-big":
        monkeypatch.setattr(factcheck, "MAX_RESULTS_BYTES", 10)
        results = results_file(tmp_path, f"{FULLFACT_URL}\n")
    else:
        results = results_file(tmp_path, f"{FULLFACT_URL}\n")
        extra = ["--language", "not a code"]
    code, _, err = cli(factcheck.main, import_argv(run, results, *extra), capsys)
    assert code == 2, err
    assert not (run.path / "factcheck" / "imported").exists()  # refused before the copy
    assert not (run.path / "factcheck").exists() or not list(
        (run.path / "factcheck").glob("factcheck-*.json")
    )


@pytest.mark.parametrize("mode", ["links", "api", "import"])
@pytest.mark.parametrize(
    "out", ["board.json", "pages/fetch-00000000.json", "factcheck/imported/x.json",
            "FACTCHECK/Imported/y.json", "factcheck/imported"],
)  # fmt: skip
def test_out_is_refused_over_the_board_another_record_and_the_imported_copies(
    run: RunDir, tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, mode: str, out: str
) -> None:
    """AC2: in each mode; `api` gets a dummy key, because the key check comes first; the refusal
    comes before any request."""
    write_test_output(run, "pages/fetch-00000000.json", {"items": []}, schema="irr.fetch/1")
    if mode == "links":
        argv = ["links", "--run", str(run.path)]
    elif mode == "api":
        monkeypatch.setenv(factcheck.KEY_ENV, "dummy-key-for-the-refusal")

        def refuse(*args: Any, **kwargs: Any) -> HttpClient:
            raise AssertionError("no request may be made")

        monkeypatch.setattr(http_module, "HttpClient", refuse)
        argv = ["api", "--run", str(run.path), "--query", "flooded speedway"]
    else:
        argv = import_argv(run, results_file(tmp_path, f"{FULLFACT_URL}\n"))
    code, _, err = cli(factcheck.main, [*argv, "--out", out], capsys)
    assert code == 4, (mode, out, err)
    assert not (run.path / "factcheck" / "imported").exists()  # refused before the copy


# --- AC4, AC5, AC6: from the record to the gates -------------------------------------------


def rated_page(rating: str) -> bytes:
    html = page_bytes("fullfact-ceasefire-photo.html").decode("utf-8")
    assert FULLFACT_RATING in html
    return html.replace(FULLFACT_RATING, rating).encode("utf-8")


def prepared(run: RunDir, capsys: Any) -> RunDir:
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "time", "--text",
                    "Taken on 15 January 2025.", "--value", TIME], capsys)  # fmt: skip
    ok(intake.main, ["--run", str(run.path)], capsys)
    return run


def import_record(run: RunDir, tmp_path: Path, capsys: Any, *urls: str) -> str:
    results = results_file(tmp_path, "".join(f"{u}\n" for u in urls))
    ok(factcheck.main, import_argv(run, results), capsys)
    return run.relative(only_record(run))


def test_the_record_fetches_each_review_as_a_page_only_candidate(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    """AC4: `fetch.py --candidates <import record>` asks for each kept review page as a
    page-only candidate `K<n>`, not an engine's."""
    rel = import_record(run, tmp_path, capsys, FULLFACT_URL, UNLISTED)
    requests, ref = fetch.candidate_requests(run, rel, top=2)
    assert ref.path == rel
    assert [(r.url, r.requested_as, r.engine) for r in requests] == [
        (FULLFACT_URL, "page", False), (UNLISTED, "page", False)
    ]  # fmt: skip
    assert [r.candidate.id for r in requests if r.candidate is not None] == ["K1", "K2"]


def fetch_and_match(
    run: RunDir, tmp_path: Path, media: MediaFixtures, page: bytes, requests: list[Any],
    inputs: list[Any],
) -> tuple[list[Any], str]:  # fmt: skip
    web = Web({FULLFACT_URL: page}, {FULLFACT_IMAGE: media.crop.read_bytes()})
    with web.client(tmp_path) as client:
        fetch.run_fetch(run, requests, client=client, inputs=inputs, params={}, out=None,
                        throttle=Throttle(enabled=False), page_pictures=8)  # fmt: skip
    doc, path = match.run_match(run, fetches=None, file=None, out=None)
    return list(doc.result.candidates), run.relative(path)


def gate_item(run: RunDir, capsys: Any, rel: str, index: int, target: str) -> list[str]:
    argv = ["evidence", "add", "--run", str(run.path), "--kind", "computed", "--family",
            "match", "--strength", "15", "--file", rel, "--pointer",
            f"/result/candidates/{index}", "--direction", "supports", "--target", target,
            "--why", "The fact-checker's review page shows this picture."]  # fmt: skip
    ok(board.main, argv, capsys)
    return [str(t) for t in load_board(run).evidence[-1].gate_tags]


@pytest.mark.parametrize(
    ("rating", "target", "tag", "verdict"),
    [("AI Made It", "H:ai_generated", "FACTCHECK_AI", "AI_GENERATED"),
     ("Doctored", "H:manipulated", "FACTCHECK_EDIT", "MANIPULATED")],
)  # fmt: skip
def test_an_imported_review_gives_its_gate_and_decides(
    run: RunDir, tmp_path: Path, capsys: Any, media: MediaFixtures,
    rating: str, target: str, tag: str, verdict: str,
) -> None:  # fmt: skip
    """AC5: import, fetch, match, a `computed` item at the review picture's row: the tag of the
    rating's class, and the verdict it decides."""
    prepared(run, capsys)
    rel = import_record(run, tmp_path, capsys, FULLFACT_URL)
    requests, ref = fetch.candidate_requests(run, rel, top=1)
    rows, match_rel = fetch_and_match(run, tmp_path, media, rated_page(rating), requests, [ref])
    ((index, row),) = [(i, r) for i, r in enumerate(rows) if r.image_url == FULLFACT_IMAGE]
    assert (row.cls, row.page_origin_basis) == ("crop", "listed")
    assert row.page_claim_reviews is not None
    assert gate_item(run, capsys, match_rel, index, target) == [tag, "NEAR_DUP"]
    code, _, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 0, err
    result = json.loads((run.path / "report" / "verdict.json").read_text("utf-8"))["result"]
    assert result["verdict"] == verdict
    assert [g["tag"] for g in result["deciding_gates"]] == [tag]


def test_the_same_review_fetched_by_url_gives_no_gate(
    run: RunDir, tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """AC6: the review page and its picture fetched with `fetch.py --url` have no candidate, so
    the picture gets no basis and carries no review: no fact-check gate (why the documents send
    review pages through the record)."""
    prepared(run, capsys)
    requests = [fetch.Request(url=FULLFACT_URL), fetch.Request(url=FULLFACT_IMAGE)]
    rows, match_rel = fetch_and_match(run, tmp_path, media, rated_page("AI Made It"), requests, [])
    ((index, row),) = [(i, r) for i, r in enumerate(rows) if r.image_url == FULLFACT_IMAGE]
    assert row.cls == "crop"
    assert (row.page_origin_basis, row.page_claim_reviews) == (None, None)
    assert gate_item(run, capsys, match_rel, index, "H:ai_generated") == ["NEAR_DUP"]


def test_the_recorded_pages_are_the_ones_named() -> None:
    assert PAGE_URLS["fullfact-ceasefire-photo.html"] == FULLFACT_URL
