"""The real review pages and API answers recorded in M5-07 (2026-11-18), through the real
scripts (task M5-10). The files are trimmed by `scripts/dev/trim_factcheck_fixture.py`
(`tests/fixtures/http/factcheck/README.md`); the pictures stay synthetic: no picture bytes are
committed.

`board.py init` → `intake.py` → candidates (`factcheck.py api --offline` on a recorded answer,
or `revsearch.py import` of the review page, as M5-07 reached each page) → `fetch.py
--candidates` (the page from an `httpx.MockTransport`, the subject's crop served at one picture
address) → `match.py` → `board.py evidence add`. What each page gives:

- BOOM: the crop at the picture its ClaimReview names (`.webp`): `FACTCHECK_MATCH`; then the
  recorded image search on that matched picture names BOOM and The Quint.
- Maldita: "Bulo" (`false_context`, M5-08) and no picture in the review, so the lead picture is
  the review's own: the crop there gives `FACTCHECK_MATCH`.
- CORRECTIV: no ClaimReview markup: no tag.
- Aos Fatos: "distorcido" (`false_context`), but the review names a picture the page does not
  show (B-198), so the lead picture is not the review's own: no tag. Since M6-06 (ADR-0028
  Q13) `fetch.py` fetches the named picture as a page picture (basis `listed`, `named_by:
  claim_review`); served the crop there (a written response: that picture was never
  recorded), it gives `FACTCHECK_MATCH`.
"""

import json
from pathlib import Path
from typing import Any

import board
import factcheck
import factcheck_tables as ft
import fetch
import intake
import match
import pytest
import revsearch
from irr_common.board_store import load_board
from irr_common.http import Throttle
from irr_common.match_model import MatchCandidate
from irr_common.rundir import RunDir

from tests.fixtures.factcheck_fixtures import (
    BOOM_REVIEW_IMAGE,
    BOOM_URL,
    PAGE_URLS,
    REAL_AOSFATOS_IMAGE,
    REAL_AOSFATOS_REVIEW_IMAGE,
    REAL_AOSFATOS_URL,
    REAL_CORRECTIV_IMAGE,
    REAL_CORRECTIV_URL,
    REAL_MALDITA_IMAGE,
    REAL_MALDITA_URL,
    RECORDED_API,
    TEST_KEY,
    page_bytes,
)
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_factcheck_match_pipeline import Web, cli, ok, tags_of

pytestmark = pytest.mark.usefixtures("no_real_network")

TIME = '{"start": "2025-01-15T18:00Z", "end": "2025-01-15T23:00Z"}'
MALABAR_QUERY = "Malabar Gold showroom empty boycott photo"
MALDITA_BODY_IMAGE = (
    "https://maldita.es/uploads/images/2022/07/62cbd1e932c38bulo-foto-basura-orgullo-jpg.jpg"
)
QUINT_URL = (
    "https://www.thequint.com/news/webqoof/"
    "malabar-gold-and-diamonds-boycott-recent-viral-image-fact-check"
)


def start(tmp_path: Path, capsys: Any, media: MediaFixtures) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    ok(board.main, ["init", "--run", str(target), "--subject", str(media.camera), "--context",
                    "A photo shared as recent"], capsys)  # fmt: skip
    run = RunDir.open(target)
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "time", "--text",
                    "Taken this week.", "--value", TIME], capsys)  # fmt: skip
    ok(intake.main, ["--run", str(run.path)], capsys)
    return run


def api_candidates(
    run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch, out: str, *argv: str
) -> str:
    """`factcheck.py api --offline` on the recorded answers; the record's run path (`out`)."""
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDED_API))
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    ok(factcheck.main, ["api", "--run", str(run.path), *argv, "--language", "en", "--offline",
                        "--out", out], capsys)  # fmt: skip
    monkeypatch.delenv("IRR_HTTP_FIXTURES")
    return out


def imported_candidates(run: RunDir, tmp_path: Path, capsys: Any, url: str) -> str:
    results = tmp_path / "results.txt"
    results.write_text(f"{url}\n", encoding="utf-8")
    ok(revsearch.main, ["import", "--run", str(run.path), "--engine", "bing", "--results",
                        str(results), "--out", "search/review.json"], capsys)  # fmt: skip
    return "search/review.json"


def fetch_and_match(
    run: RunDir, tmp_path: Path, rel: str, pictures: dict[str, Path]
) -> tuple[list[MatchCandidate], str, dict[str, Any]]:
    requests, ref = fetch.candidate_requests(run, rel, top=20)
    served = {url: page_bytes(name) for name, url in PAGE_URLS.items()}
    web = Web(served, {url: path.read_bytes() for url, path in pictures.items()})
    with web.client(tmp_path) as client:
        fetch.run_fetch(run, requests, client=client, inputs=[ref], params={}, out=None,
                        throttle=Throttle(enabled=False), page_pictures=4)  # fmt: skip
    doc, path = match.run_match(run, fetches=None, file=None, out=None)
    document = json.loads(path.read_text(encoding="utf-8"))
    return list(doc.result.candidates), run.relative(path), document


def row_for(rows: list[MatchCandidate], picture: str) -> tuple[int, MatchCandidate]:
    (found,) = [(i, r) for i, r in enumerate(rows) if r.image_requested_url == picture]
    return found


def test_boom_the_recorded_image_search_leads_to_factcheck_match(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """M5-07 F4 on the recorded files: the text search names The Quint's and BOOM's reviews;
    BOOM's page rates the claim "False" (`false_context`) and its ClaimReview names the `.webp`
    picture, where the subject's crop is served: `FACTCHECK_MATCH`, BOOM as the publisher. The
    matched picture may then be sent to the image search (a matched copy's public URL), whose
    recorded answer names BOOM and The Quint."""
    run = start(tmp_path, capsys, media)
    rel = api_candidates(run, capsys, monkeypatch, "factcheck/text.json", "--query", MALABAR_QUERY)
    record = json.loads((run.path / rel).read_text(encoding="utf-8"))["result"]
    assert [r["url"] for r in record["reviews"]] == [QUINT_URL, BOOM_URL]
    assert [r["claimant"]["text"] for r in record["reviews"]] == ["Claimant 1", "Claimant 2"]
    rows, match_rel, document = fetch_and_match(run, tmp_path, rel, {BOOM_REVIEW_IMAGE: media.crop})
    index, row = row_for(rows, BOOM_REVIEW_IMAGE)
    assert (row.cls, row.page_origin_basis, row.page_final_url) == ("crop", "listed", BOOM_URL)
    assert row.page_claim_reviews is not None
    (review,) = row.page_claim_reviews
    assert review.rating_alternate_name is not None
    assert review.rating_alternate_name.text == "False"
    assert ft.why_no_factcheck(row, document) is None
    assert ft.tag_cell(row, document) == "yes: BOOM"
    assert tags_of(run, capsys, match_rel, index) == ["FACTCHECK_MATCH", "NEAR_DUP"]
    assert load_board(run).evidence[-1].origin == "domain:boomlive.in"
    image = api_candidates(run, capsys, monkeypatch, "factcheck/image.json", "--image-url",
                           BOOM_REVIEW_IMAGE)  # fmt: skip
    found = json.loads((run.path / image).read_text(encoding="utf-8"))["result"]["reviews"]
    assert [r["url"] for r in found] == [BOOM_URL, QUINT_URL]


def test_maldita_bulo_on_its_lead_picture_gives_factcheck_match(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Maldita's review is rated "Bulo" (`false_context` since M5-08) and names no picture, so
    its lead picture (`og:image`) is the review's own: the crop there gives the tag. Any other
    picture of the page would not (the synthetic picture decides)."""
    run = start(tmp_path, capsys, media)
    rel = imported_candidates(run, tmp_path, capsys, REAL_MALDITA_URL)
    rows, match_rel, document = fetch_and_match(
        run, tmp_path, rel, {REAL_MALDITA_IMAGE: media.crop}
    )
    index, row = row_for(rows, REAL_MALDITA_IMAGE)
    assert (row.cls, row.page_origin_basis) == ("crop", "listed")
    assert row.page_claim_reviews is not None
    (review,) = row.page_claim_reviews
    assert review.rating_alternate_name is not None
    assert review.rating_alternate_name.text == "Bulo"
    assert ft.why_no_factcheck(row, document) is None
    assert tags_of(run, capsys, match_rel, index) == ["FACTCHECK_MATCH", "NEAR_DUP"]


def test_maldita_another_picture_of_the_page_gives_the_tag(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """The same review, the crop at a picture the page shows in its body (not its lead
    picture): the review names no picture and is the page's only review, so every picture the
    page shows takes its rating (ADR-0030 section 2, M6-18; before, only the lead picture)."""
    run = start(tmp_path, capsys, media)
    rel = imported_candidates(run, tmp_path, capsys, REAL_MALDITA_URL)
    rows, match_rel, document = fetch_and_match(
        run, tmp_path, rel, {MALDITA_BODY_IMAGE: media.crop}
    )
    index, row = row_for(rows, MALDITA_BODY_IMAGE)
    assert (row.cls, row.page_origin_basis) == ("crop", "listed")
    assert ft.why_no_factcheck(row, document) is None
    assert tags_of(run, capsys, match_rel, index) == ["FACTCHECK_MATCH", "NEAR_DUP"]


def test_correctiv_has_no_markup_and_gives_no_tag(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """CORRECTIV's review page carries no ClaimReview markup (M5-07): the crop at its lead
    picture is an ordinary near-duplicate, with no review on the row and no tag."""
    run = start(tmp_path, capsys, media)
    rel = imported_candidates(run, tmp_path, capsys, REAL_CORRECTIV_URL)
    rows, match_rel, document = fetch_and_match(
        run, tmp_path, rel, {REAL_CORRECTIV_IMAGE: media.crop}
    )
    index, row = row_for(rows, REAL_CORRECTIV_IMAGE)
    assert (row.cls, row.page_origin_basis) == ("crop", "listed")
    assert row.page_claim_reviews == []
    assert ft.why_no_factcheck(row, document) == "no false_context rating"
    assert tags_of(run, capsys, match_rel, index) == ["NEAR_DUP"]


def test_aos_fatos_the_lead_picture_is_not_the_reviews_own(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Aos Fatos rates the claim "distorcido" (`false_context`), but its ClaimReview names a
    picture of its own that the page does not show (B-198), so the lead picture (named with a
    bare query key, M5-08 N-3) is not the review's: no tag."""
    run = start(tmp_path, capsys, media)
    rel = imported_candidates(run, tmp_path, capsys, REAL_AOSFATOS_URL)
    rows, match_rel, document = fetch_and_match(
        run, tmp_path, rel, {REAL_AOSFATOS_IMAGE: media.crop}
    )
    index, row = row_for(rows, REAL_AOSFATOS_IMAGE)
    assert (row.cls, row.page_origin_basis) == ("crop", "listed")
    assert row.page_claim_reviews is not None
    (review,) = row.page_claim_reviews
    assert review.image_urls == [REAL_AOSFATOS_REVIEW_IMAGE]
    assert REAL_AOSFATOS_REVIEW_IMAGE not in (row.page_lead_image_urls or [])
    assert ft.why_no_factcheck(row, document) == (
        "the picture is not the review's own (review image, lead picture, or a picture the page "
        "shows while it carries one review or one rating class and the review's own url names the "
        "page, ADR-0030 section 11, ADR-0031 section 2)"
    )
    assert tags_of(run, capsys, match_rel, index) == ["NEAR_DUP"]


def test_aos_fatos_the_picture_its_review_names_is_fetched_and_counts(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """ADR-0028 Q13 (B-198): the picture the ClaimReview names is fetched after the page's own
    pictures, within the same budget, as a page picture with basis `listed` and `named_by:
    claim_review`; the crop there meets every guard of ADR-0026 section 6: `FACTCHECK_MATCH`
    against the time claim. Against a `source` claim the same row decides nothing (guard 4)."""
    run = start(tmp_path, capsys, media)
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "source", "--text",
                    "Posted by the city's own account."], capsys)  # fmt: skip
    rel = imported_candidates(run, tmp_path, capsys, REAL_AOSFATOS_URL)
    rows, match_rel, document = fetch_and_match(
        run, tmp_path, rel, {REAL_AOSFATOS_REVIEW_IMAGE: media.crop}
    )
    index, row = row_for(rows, REAL_AOSFATOS_REVIEW_IMAGE)
    assert (row.cls, row.page_origin_basis) == ("crop", "listed")
    assert (row.named_by, row.claim_review_index, row.page_image_index) == ("claim_review", 0,
                                                                            None)  # fmt: skip
    assert ft.why_no_factcheck(row, document) is None
    assert tags_of(run, capsys, match_rel, index) == ["FACTCHECK_MATCH", "NEAR_DUP"]
    assert load_board(run).evidence[-1].origin == "domain:aosfatos.org"
    assert tags_of(run, capsys, match_rel, index, target="C2") == ["FACTCHECK_MATCH", "NEAR_DUP"]
    code, _out, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 0, err
    report = json.loads((run.path / "report" / "verdict.json").read_text("utf-8"))["result"]
    assert report["claims"] == {"C1": "CONTRADICTED", "C2": "UNVERIFIED"}
    assert report["verdict"] == "OUT_OF_CONTEXT"
    assert any("FACTCHECK_MATCH counts only on items contradicting a time, place or event claim"
               in n for n in report["notes"])  # fmt: skip


@pytest.mark.parametrize(("k", "named_fetched"), [(1, False), (2, True)])
def test_aos_fatos_the_named_picture_stays_within_the_page_picture_budget(
    tmp_path: Path, capsys: Any, media: MediaFixtures, k: int, named_fetched: bool
) -> None:
    """The named picture comes after the page's own pictures and inside the page's K pictures
    (ADR-0020): with K = 1 the page keeps its first own picture and the named one is not
    requested; with K = 2 it keeps one own and the named one."""
    run = start(tmp_path, capsys, media)
    rel = imported_candidates(run, tmp_path, capsys, REAL_AOSFATOS_URL)
    requests, ref = fetch.candidate_requests(run, rel, top=20)
    served = {url: page_bytes(name) for name, url in PAGE_URLS.items()}
    pictures = {REAL_AOSFATOS_IMAGE: media.crop, REAL_AOSFATOS_REVIEW_IMAGE: media.crop}
    web = Web(served, {url: path.read_bytes() for url, path in pictures.items()})
    with web.client(tmp_path) as client:
        doc, _ = fetch.run_fetch(run, requests, client=client, inputs=[ref], params={}, out=None,
                                 throttle=Throttle(enabled=False), page_pictures=k)  # fmt: skip
    own = [i for i in doc.result.items if i.page_image_index is not None]
    named = [i for i in doc.result.items if i.named_by is not None]
    kept = [i for i in [*own, *named] if i.outcome == "fetched" and i.kind == "image"]
    assert len(kept) <= k
    assert [i.requested_url for i in own] == [REAL_AOSFATOS_IMAGE]
    expected = [(REAL_AOSFATOS_REVIEW_IMAGE, "fetched", "listed")] if named_fetched else []
    assert [(i.requested_url, i.outcome, i.page_origin_basis) for i in named] == expected


@pytest.mark.parametrize(
    ("argv", "language", "publishers"),
    [
        (["--query", "Palestinians celebrating ceasefire old photo"], "en", ["Full Fact"]),
        (["--query", "calles de Madrid basura después del Orgullo"], "es", ["Newtral"]),
        (["--query", MALABAR_QUERY], "en", ["The Quint", "BOOM Fact Check"]),
        (["--query", "Hurricane Milton from space"], "en", ["Snopes.com", "Snopes"]),
    ],
    ids=["full-fact", "newtral", "malabar", "milton"],
)  # fmt: skip
def test_every_recorded_answer_replays_with_its_reviews(
    run_dir: RunDir,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    language: str,
    publishers: list[str],
) -> None:
    """Each recorded answer replays offline for the call that made it (the key is not part of
    the cache key), with its reviews in the API's order and its claimants as `Claimant <n>`."""
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDED_API))
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    code, _, err = cli(factcheck.main, ["api", "--run", str(run_dir.path), *argv, "--language",
                                        language, "--offline"], capsys)  # fmt: skip
    assert code == 0, err
    (record,) = (run_dir.path / "factcheck").glob("factcheck-*.json")
    reviews = json.loads(record.read_text(encoding="utf-8"))["result"]["reviews"]
    assert [r["publisher_name"]["text"] for r in reviews] == publishers
    for review in reviews:
        if review.get("claimant") is not None:
            assert review["claimant"]["text"].startswith("Claimant ")


@pytest.fixture
def run_dir(tmp_path: Path, capsys: Any, media: MediaFixtures) -> RunDir:
    return start(tmp_path, capsys, media)
