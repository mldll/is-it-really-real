"""From a fact-check review page to a verdict through the real scripts (task M5-04, acceptance
criteria 5 to 7; ADR-0026 section 6).

`board.py init` → `intake.py` → `factcheck.py api` (written API answers, offline) →
`fetch.py --candidates` (the recorded Full Fact and Snopes pages from an `httpx.MockTransport`,
their pictures synthetic) → `match.py` (OpenCV) → `board.py evidence add` → `board.py verdict`.
The M3-08 C1 shape: the subject is a crop of the picture Full Fact's page presents as its own
(`og:image`), and the page's ClaimReview rates "This is an old photo...". The C3 shape: Snopes'
page rates "Mixture". No socket opens.
"""

import io
import json
from pathlib import Path
from typing import Any

import board
import factcheck
import fetch
import httpx
import intake
import match
import pytest
from irr_common.board_gates import GateTag
from irr_common.board_store import load_board
from irr_common.cli import run_main
from irr_common.factcheck_rules import factcheckers_sha256, ratings_sha256
from irr_common.fetch_model import FetchItem
from irr_common.http import HttpClient, Throttle
from irr_common.match_model import MatchCandidate
from irr_common.rundir import RunDir
from PIL import Image

from tests.fixtures.factcheck_fixtures import (
    FULLFACT_RATING,
    FULLFACT_URL,
    PAGE_URLS,
    QUERY,
    RECORDINGS,
    SNOPES_URL,
    TEST_KEY,
    page_bytes,
)
from tests.fixtures.make_fixtures import MediaFixtures

PUBLIC_IP = "93.184.216.34"
FULLFACT_IMAGE = "https://fullfact.org/media/images/gaza-cropped_sfLSOh3.6c5b7db7.fill-1200x630.jpg"
SNOPES_IMAGE = (
    "https://mediaproxy.snopes.com/width/1200/https://media.snopes.com/2024/10/"
    "hurricane_milton_footage.png"
)
SECOND = "https://fullfact.org/media/images/side-by-side-original.jpg"
TIME = '{"start": "2025-01-15T18:00Z", "end": "2025-01-15T23:00Z"}'
CLAIM_REVIEWED = (
    "A photo shows Palestinians celebrating in the streets after the announcement of the recent "
    "Gaza ceasefire deal."
)


def cli(main: Any, argv: list[str], capsys: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def ok(main: Any, argv: list[str], capsys: Any) -> str:
    code, out, err = cli(main, argv, capsys)
    assert code == 0, err
    return out


def synthetic(seed: int) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (320, 240), (seed * 37 % 256, seed * 91 % 256, 80)).save(buffer, "JPEG")
    return buffer.getvalue()


class Web:
    """The fixture pages; `pictures` by URL; robots.txt 404; anything else a synthetic picture."""

    def __init__(self, pages: dict[str, bytes], pictures: dict[str, bytes]) -> None:
        self.pages, self.pictures, self.count = pages, pictures, 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.count += 1
        if url.endswith("/robots.txt") or url.startswith("https://blog-d.org"):
            return httpx.Response(404, content=b"not found")
        if url in self.pages:
            return httpx.Response(200, content=self.pages[url],
                                  headers={"content-type": "text/html; charset=utf-8"})  # fmt: skip
        body = self.pictures.get(url, synthetic(self.count))
        return httpx.Response(200, content=body, headers={"content-type": "image/jpeg"})

    def client(self, tmp_path: Path) -> HttpClient:
        return HttpClient(
            tmp_path / "cache", offline=False, max_bytes=fetch.MAX_IMAGE_BYTES,
            transport=httpx.MockTransport(self.handler), resolver=lambda host: [PUBLIC_IP],
            sleep=lambda s: None,
        )  # fmt: skip


def pipeline(
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
    media: MediaFixtures,
    pictures: dict[str, Path],
    pages: dict[str, bytes] | None = None,
) -> tuple[RunDir, list[MatchCandidate], str]:
    """Run every script up to `match.py`; return the run, the match rows and the record's path."""
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    ok(board.main, ["init", "--run", str(target), "--subject", str(media.camera), "--context",
                    "Palestinians celebrating the Gaza ceasefire deal, January 2025"],
       capsys)  # fmt: skip
    run = RunDir.open(target)
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "time", "--text",
                    "Taken on 15 January 2025.", "--value", TIME], capsys)  # fmt: skip
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "source", "--text",
                    "Posted by a news agency."], capsys)  # fmt: skip
    ok(intake.main, ["--run", str(run.path)], capsys)
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    ok(factcheck.main, ["api", "--run", str(run.path), "--query", QUERY, "--language", "en",
                        "--offline"], capsys)  # fmt: skip
    monkeypatch.delenv("IRR_HTTP_FIXTURES")
    (record,) = (run.path / "factcheck").glob("factcheck-*.json")
    requests, ref = fetch.candidate_requests(run, run.relative(record), top=20)
    served = {url: page_bytes(name) for name, url in PAGE_URLS.items()}
    served.update(pages or {})
    web = Web(served, {url: path.read_bytes() for url, path in pictures.items()})
    with web.client(tmp_path) as client:
        fetch.run_fetch(run, requests, client=client, inputs=[ref], params={}, out=None,
                        throttle=Throttle(enabled=False), page_pictures=4)  # fmt: skip
    doc, path = match.run_match(run, fetches=None, file=None, out=None)
    return run, list(doc.result.candidates), run.relative(path)


def row_of(rows: list[MatchCandidate], url: str) -> tuple[int, MatchCandidate]:
    (found,) = [(i, r) for i, r in enumerate(rows) if r.image_url == url]
    return found


def tags_of(run: RunDir, capsys: Any, rel: str, index: int, target: str = "C1") -> list[str]:
    argv = ["evidence", "add", "--run", str(run.path), "--kind", "computed", "--family",
            "match", "--strength", "10", "--file", rel, "--pointer",
            f"/result/candidates/{index}", "--direction", "contradicts", "--target", target,
            "--why", "The publisher's review shows this picture."]  # fmt: skip
    ok(board.main, argv, capsys)
    return [str(t) for t in load_board(run).evidence[-1].gate_tags]


def test_full_fact_rates_the_lead_picture_an_old_photo(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """AC5: the row is a `crop` of the page's `og:image`, the review's rating is a sentence
    in the class `false_context`, Full Fact is listed: `FACTCHECK_MATCH`; against the time
    claim at strength 10, `OUT_OF_CONTEXT`, with the review's `claim_reviewed` in the note.
    AC7: Snopes' lead picture, the same crop, rated "Mixture": no tag."""
    pictures = {FULLFACT_IMAGE: media.crop, SNOPES_IMAGE: media.crop}
    run, rows, rel = pipeline(tmp_path, capsys, monkeypatch, media, pictures)
    doc = json.loads((run.path / rel).read_text(encoding="utf-8"))
    assert doc["result"]["tools"]["factcheckers_sha256"] == factcheckers_sha256()
    assert doc["result"]["tools"]["factcheck_ratings_sha256"] == ratings_sha256()
    index, row = row_of(rows, FULLFACT_IMAGE)
    assert (row.cls, row.page_origin_basis, row.page_final_url) == ("crop", "listed", FULLFACT_URL)
    assert row.page_lead_image_urls == [FULLFACT_IMAGE]
    assert row.image_requested_url == FULLFACT_IMAGE
    assert row.page_claim_reviews is not None
    (review,) = row.page_claim_reviews
    assert review.rating_alternate_name is not None
    assert review.rating_alternate_name.text == FULLFACT_RATING
    assert review.claim_reviewed is not None
    assert review.claim_reviewed.text == CLAIM_REVIEWED
    assert tags_of(run, capsys, rel, index) == ["FACTCHECK_MATCH", "NEAR_DUP"]
    assert load_board(run).evidence[-1].origin == "domain:fullfact.org"
    snopes_index, snopes = row_of(rows, SNOPES_IMAGE)
    assert snopes.cls == "crop"
    assert snopes.page_claim_reviews is not None
    assert tags_of(run, capsys, rel, snopes_index) == ["NEAR_DUP"]
    code, out, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 0, err
    assert out.splitlines()[0].startswith("verdict: OUT_OF_CONTEXT")
    report = json.loads((run.path / "report" / "verdict.json").read_text("utf-8"))["result"]
    assert report["claims"]["C1"] == "CONTRADICTED"
    assert [(g["tag"], g["evidence_ids"]) for g in report["deciding_gates"]] == [
        ("FACTCHECK_MATCH", ["E1"])
    ]
    expected = (
        f'FACTCHECK_MATCH (E1): Full Fact rates "{CLAIM_REVIEWED}" as "{FULLFACT_RATING}" on '
        f"a page whose own picture is this one ({FULLFACT_URL})"
    )
    assert expected in report["notes"]
    assert f"note: {expected}" in out


def test_the_tag_counts_against_a_source_claim_for_nothing(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """AC9, 8.2: the same item against the source claim carries the tag and decides nothing."""
    run, rows, rel = pipeline(tmp_path, capsys, monkeypatch, media, {FULLFACT_IMAGE: media.crop})
    index, _ = row_of(rows, FULLFACT_IMAGE)
    assert tags_of(run, capsys, rel, index, target="C2") == ["FACTCHECK_MATCH", "NEAR_DUP"]
    code, _out, err = cli(board.main, ["verdict", "--run", str(run.path)], capsys)
    assert code == 0, err
    report = json.loads((run.path / "report" / "verdict.json").read_text("utf-8"))["result"]
    assert report["verdict"] == "UNVERIFIED"
    assert report["claims"]["C2"] == "UNVERIFIED"
    assert any(
        "FACTCHECK_MATCH counts only on items contradicting a time, place or event claim" in n
        for n in report["notes"]
    )


def test_the_subject_shown_in_the_body_of_a_page_with_one_review_gives_the_tag(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """M6-18 AC3 (R3, ADR-0030 section 2): the review page shows the subject in its body, not
    as its lead picture (the stamped `og:image`) and not as a picture the ClaimReview names; the
    page carries one review, which names no picture, so the body picture takes its rating
    (before M6-18: no tag)."""
    html = page_bytes("fullfact-ceasefire-photo.html").decode("utf-8")
    html = html.replace('<img src="/static/img', f'<img src="{SECOND}"><img src="/static/img', 1)
    pages = {FULLFACT_URL: html.encode("utf-8")}
    run, rows, rel = pipeline(tmp_path, capsys, monkeypatch, media, {SECOND: media.crop}, pages)
    index, row = row_of(rows, SECOND)
    assert (row.cls, row.page_origin_basis) == ("crop", "listed")
    assert row.page_claim_reviews is not None
    assert len(row.page_claim_reviews) == 1
    assert row.page_claim_reviews[0].image_urls == []
    assert SECOND not in (row.page_lead_image_urls or [])
    assert tags_of(run, capsys, rel, index) == ["FACTCHECK_MATCH", "NEAR_DUP"]


SECOND_REVIEW = """,
 {
  "@context": "http://schema.org",
  "@type": "ClaimReview",
  "claimReviewed": "Another claim about the same events.",
  "reviewRating": {"@type": "Rating", "alternateName": "Unproven"},
  "url": "https://fullfact.org/online/another-review/",
  "datePublished": "2025-01-22"
 }
]"""


def test_the_body_picture_of_a_page_with_two_rating_classes_gives_no_tag(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """M6-18 AC3: the same page with a second review whose rating is in another class (none):
    the body picture takes neither rating; the lead picture still takes the false-context one
    (ADR-0030 section 2 widens only the pictures a review naming none covers)."""
    html = page_bytes("fullfact-ceasefire-photo.html").decode("utf-8")
    html = html.replace('<img src="/static/img', f'<img src="{SECOND}"><img src="/static/img', 1)
    end = '"third-party-fact-check"\n  ]\n }\n]'
    assert html.count(end) == 1
    html = html.replace(end, end.removesuffix("\n]") + SECOND_REVIEW)
    pages = {FULLFACT_URL: html.encode("utf-8")}
    pictures = {SECOND: media.crop, FULLFACT_IMAGE: media.crop}
    run, rows, rel = pipeline(tmp_path, capsys, monkeypatch, media, pictures, pages)
    index, row = row_of(rows, SECOND)
    assert row.page_claim_reviews is not None
    assert len(row.page_claim_reviews) == 2
    assert row.page_claim_reviews_complete is True
    assert tags_of(run, capsys, rel, index) == ["NEAR_DUP"]
    lead, _ = row_of(rows, FULLFACT_IMAGE)
    assert tags_of(run, capsys, rel, lead) == ["FACTCHECK_MATCH", "NEAR_DUP"]


def test_a_same_domain_picture_carries_no_review(tmp_path: Path) -> None:
    """AC6: a picture whose basis is `same_domain` (the page does not list it) never carries
    the page's reviews; one with basis `listed` or `engine` does."""
    page = FetchItem.model_validate(
        {"requested_url": FULLFACT_URL, "final_url": FULLFACT_URL, "outcome": "fetched",
         "status": 200, "content_type": "text/html", "kind": "page", "body": None, "text": None,
         "text_truncated": False, "sha1_base32": None, "title": None, "dates": [],
         "attributions": [], "ai_statements": [], "image_urls": [], "candidate": None,
         "found_on": None, "notes": [], "requested_as": "page",
         "claim_reviews": [{"url": FULLFACT_URL, "date_published": None,
                            "claim_reviewed": {"text": "x" * 500, "untrusted": True},
                            "rating": None, "author": None, "image_urls": []}],
         "lead_image_urls": [FULLFACT_IMAGE]}
    )  # fmt: skip
    for basis, expected in (("same_domain", False), (None, False), ("listed", True),
                            ("engine", True)):  # fmt: skip
        image = page.model_copy(update={"kind": "image", "requested_as": "image",
                                        "page_origin_basis": basis, "claim_reviews": [],
                                        "requested_url": FULLFACT_IMAGE})  # fmt: skip
        source = match.Source(image, page_ref(), FULLFACT_URL, page)
        fields = match.page_review_fields(source)
        assert bool(fields) is expected, basis
        if expected:
            (copied,) = fields["page_claim_reviews"]
            assert copied.claim_reviewed is not None
            assert len(copied.claim_reviewed.text) == 500  # all fetch.py stores (M10-02)
            assert fields["page_final_url"] == FULLFACT_URL
            assert fields["image_requested_url"] == FULLFACT_IMAGE
    image = page.model_copy(update={"kind": "image", "page_origin_basis": "listed"})
    assert match.page_review_fields(match.Source(image, page_ref(), None, None)) == {}


def page_ref() -> Any:
    from irr_common.envelope import InputRef

    return InputRef(path="pages/fetch.json", sha256="b" * 64)


def test_snopes_alone_never_tags(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """AC7, C3 shape: "Mixture" on Snopes' own lead picture gives no tag, and the board's
    verdict stays `UNVERIFIED`."""
    run, rows, rel = pipeline(tmp_path, capsys, monkeypatch, media, {SNOPES_IMAGE: media.crop})
    index, row = row_of(rows, SNOPES_IMAGE)
    assert row.page_final_url == SNOPES_URL
    assert tags_of(run, capsys, rel, index) == ["NEAR_DUP"]
    assert GateTag.FACTCHECK_MATCH not in load_board(run).evidence[0].gate_tags


def test_on_a_hypothesis_the_tag_counts_for_nothing(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """AC9, 8.2: an item contradicting `H:authentic` carries the tag and decides nothing."""
    run, rows, rel = pipeline(tmp_path, capsys, monkeypatch, media, {FULLFACT_IMAGE: media.crop})
    index, _ = row_of(rows, FULLFACT_IMAGE)
    assert tags_of(run, capsys, rel, index, target="H:authentic") == ["FACTCHECK_MATCH",
                                                                       "NEAR_DUP"]  # fmt: skip
    ok(board.main, ["verdict", "--run", str(run.path)], capsys)
    report = json.loads((run.path / "report" / "verdict.json").read_text("utf-8"))["result"]
    assert report["verdict"] == "UNVERIFIED"
    assert report["deciding_gates"] == []
    assert any("FACTCHECK_MATCH for H:authentic (contradicts)" in n for n in report["notes"])


def test_an_unlisted_review_page_is_ordinary_read_evidence(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """AC7: a false-context review on an unlisted site gives no tag, and a `read` item quoting
    its visible text is accepted as ordinary evidence."""
    run, _, _ = pipeline(tmp_path, capsys, monkeypatch, media, {})
    url = "https://unlisted-checker.com/review/old-photo"
    block = json.dumps({"@context": "https://schema.org", "@type": "ClaimReview", "url": url,
                        "reviewRating": {"alternateName": "Out of context"}})  # fmt: skip
    page = (f'<!doctype html><html><head><title>t</title><script type="application/ld+json">'
            f"{block}</script></head><body><p>This photo was taken in May 2021, not in "
            "January 2025.</p></body></html>").encode()  # fmt: skip
    web = Web({url: page}, {})
    with web.client(tmp_path) as client:
        doc, _ = fetch.run_fetch(run, [fetch.Request(url=url)], client=client, inputs=[],
                                 params={}, out=None, throttle=Throttle(enabled=False))  # fmt: skip
    (item,) = doc.result.items
    assert item.text is not None
    argv = ["evidence", "add", "--run", str(run.path), "--kind", "read", "--strength", "5",
            "--file", item.text.path, "--quote", "taken in May 2021, not in January 2025",
            "--direction", "contradicts", "--target", "C1",
            "--why", "An unlisted site says the photo is older."]  # fmt: skip
    ok(board.main, argv, capsys)
    added = load_board(run).evidence[-1]
    assert (added.kind, added.origin, added.gate_tags) == (
        "read", "domain:unlisted-checker.com", [])  # fmt: skip


@pytest.mark.parametrize(
    "note",
    ["more ClaimReview objects on the page than are listed", "malformed JSON-LD block ignored",
     "ClaimReview object not read: a value breaks its limits"],
)  # fmt: skip
def test_a_page_with_unlisted_reviews_is_marked_incomplete(note: str) -> None:
    """Review of M5-04: a sixth review, a malformed block or an unreadable review could be of
    an excluding class, so the row says its list is not the page's whole list."""
    page = FetchItem.model_validate(
        {"requested_url": FULLFACT_URL, "final_url": FULLFACT_URL, "outcome": "fetched",
         "status": 200, "content_type": "text/html", "kind": "page", "body": None, "text": None,
         "text_truncated": False, "sha1_base32": None, "title": None, "dates": [],
         "attributions": [], "ai_statements": [], "image_urls": [], "candidate": None,
         "found_on": None, "notes": [], "requested_as": "page", "claim_reviews": [],
         "lead_image_urls": [FULLFACT_IMAGE]}
    )  # fmt: skip
    image = page.model_copy(update={"kind": "image", "requested_as": "image",
                                    "page_origin_basis": "listed"})  # fmt: skip
    whole = match.page_review_fields(match.Source(image, page_ref(), FULLFACT_URL, page))
    assert whole["page_claim_reviews_complete"] is True
    noted = page.model_copy(update={"notes": [note]})
    cut = match.page_review_fields(match.Source(image, page_ref(), FULLFACT_URL, noted))
    assert cut["page_claim_reviews_complete"] is False


# --- M5-08 (N-3): a picture named with a bare query key ----------------------------------------

CARD = "https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/card?00e45b2b"


def test_a_picture_named_with_a_bare_query_key_carries_the_page_reviews(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """M5-07 found Aos Fatos' `og:image` named as `.../opengraph-image?<token>` (a query key with
    no `=`): `fetch.py` recorded it as `...?<token>=`, so the page/picture join missed it, the
    row had basis `same_domain` and no page reviews. Recorded as requested, the row is `listed`,
    carries the review and, a crop rated as an old photo, gives `FACTCHECK_MATCH`."""
    page = page_bytes("fullfact-ceasefire-photo.html").replace(
        FULLFACT_IMAGE.encode(), CARD.encode()
    )
    run, rows, rel = pipeline(tmp_path, capsys, monkeypatch, media, {CARD: media.crop},
                              pages={FULLFACT_URL: page})  # fmt: skip
    (index,) = [i for i, r in enumerate(rows) if r.image_requested_url == CARD]
    row = rows[index]
    assert row.image_url == CARD + "="  # the final URL stays as the HTTP layer recorded it
    assert (row.cls, row.page_origin_basis) == ("crop", "listed")
    assert row.page_claim_reviews is not None
    assert tags_of(run, capsys, rel, index) == ["FACTCHECK_MATCH", "NEAR_DUP"]
