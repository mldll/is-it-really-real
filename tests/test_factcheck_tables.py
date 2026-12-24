"""Tests for `scripts/dev/factcheck_tables.py`, the M5-07 measurement aid that prints the result
rows of fact-check, sun and weather runs. Real records from the scripts (the fact-check pipeline
of M5-04 with the recorded Full Fact and Snopes pages, `context.py sun` and `context.py weather`
on recorded answers); no network."""

import json
from pathlib import Path
from typing import Any

import factcheck_tables as ft
import pytest
from irr_common.envelope import UntrustedText
from irr_common.match_model import MatchCandidate
from PIL import Image

from tests.context_fixtures import (
    KYIV_NIGHT,
    KYIV_PLACE,
    RECORDINGS,
    make_crop,
    make_run,
    sun_cli,
    weather_cli,
)
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_factcheck_match_pipeline import FULLFACT_IMAGE, SNOPES_IMAGE, pipeline, tags_of

pytestmark = pytest.mark.usefixtures("no_real_network")


def fact_check_run(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> tuple[Path, list[MatchCandidate], str]:
    pictures = {FULLFACT_IMAGE: media.crop, SNOPES_IMAGE: media.crop}
    run, rows, rel = pipeline(tmp_path, capsys, monkeypatch, media, pictures)
    return run.path, rows, rel


def test_the_run_tables_show_the_review_pages_the_rows_and_the_tag(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    path, rows, rel = fact_check_run(tmp_path, capsys, monkeypatch, media)
    from irr_common.rundir import RunDir

    (index,) = [i for i, r in enumerate(rows) if r.image_url == FULLFACT_IMAGE]
    assert "FACTCHECK_MATCH" in tags_of(RunDir.open(path), capsys, rel, index)
    text = ft.run_tables(path)
    review = [line for line in text.splitlines() if "fullfact.org/online" in line]
    assert any("Full Fact" in line and "| false_context |" in line for line in review)
    assert any("snopes.com" in line and "| mixed |" in line for line in text.splitlines())
    match = [line for line in text.splitlines() if line.startswith(f"| {rel} |")]
    assert any(FULLFACT_IMAGE[:60] in line and "yes: Full Fact" in line for line in match)
    assert any("snopes" in line and "an excluding rating (mixed)" in line for line in match), match
    assert "FACTCHECK_MATCH" in text.split("## Board")[1]
    assert "Explorer link" not in text  # an API record has no links
    assert "mode api" in text


def test_the_diagnostic_agrees_with_the_predicate_on_every_row(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """`why_no_factcheck` is None exactly where the row gets `FACTCHECK_MATCH` (`match_tags`:
    a near-duplicate class not near a limit, and `factcheck_review` finds a review)."""
    path, rows, rel = fact_check_run(tmp_path, capsys, monkeypatch, media)
    doc = json.loads((path / rel).read_text(encoding="utf-8"))
    seen = {True: 0, False: 0}
    for row in rows:
        if row.page_claim_reviews is None:
            continue
        holds = (
            row.cls in ft.NEAR_DUP_CLASSES
            and not row.near_threshold
            and ft.factcheck_review(row, doc) is not None
        )
        assert (ft.why_no_factcheck(row, doc) is None) == holds
        seen[holds] += 1
    assert seen[True]
    assert seen[False]
    tampered = dict(doc, result=dict(doc["result"], tools={}))
    (good,) = [r for r in rows if r.image_url == FULLFACT_IMAGE]
    assert ft.why_no_factcheck(good, tampered) == "tables in the record are not the installed ones"
    assert ft.why_no_factcheck(good, doc) is None
    (review,) = good.page_claim_reviews or []
    off_site = review.model_copy(update={"url": "https://www.snopes.com/fact-check/x/"})
    no_url = review.model_copy(update={"url": None})
    other_picture = review.model_copy(update={"image_urls": ["https://fullfact.org/other.jpg"]})
    other_article = review.model_copy(update={"url": "https://fullfact.org/online/another/"})
    long_rating = review.model_copy(
        update={"rating_alternate_name": UntrustedText(text="x" * ft.RATING_CHARS)}
    )
    cases: list[tuple[dict[str, Any], str]] = [
        ({"near_threshold": True}, "near a limit (near_threshold)"),
        ({"cls": "different"}, "class different"),
        ({"page_claim_reviews": None}, "no page reviews on the row"),
        ({"page_origin_basis": "same_domain"}, "basis same_domain"),
        ({"page_final_url": "https://fullfact.org/elsewhere/"}, "page redirected"),
        ({"page_claim_reviews_complete": False}, "page reviews incomplete"),
        ({"page_claim_reviews": [long_rating]}, "a rating was cut"),
        ({"page_url": "https://a.example/x", "page_final_url": "https://a.example/x"},
         "page not a listed fact-checker's"),
        ({"page_claim_reviews": [off_site]}, "no false_context review whose own URL"),
        ({"page_claim_reviews": [no_url]}, "no false_context review whose own URL"),
        ({"page_claim_reviews": [other_picture]}, "the picture is not the review's own"),
        # ADR-0030 section 11 (3): a body picture, and the one review is of another article
        ({"page_lead_image_urls": ["https://fullfact.org/lead.jpg"],
          "page_claim_reviews": [other_article]}, "the picture is not the review's own"),
    ]  # fmt: skip
    for update, reason in cases:
        row = good.model_copy(update=update)
        why = ft.why_no_factcheck(row, doc)
        assert why is not None, update
        assert why.startswith(reason), (update, why)
        holds = not row.near_threshold and row.cls in ft.NEAR_DUP_CLASSES
        assert not (holds and ft.factcheck_review(row, doc) is not None), update
    # M10-02 (ADR-0038 section 3): a "false" rating of a claim of fakery is no false context
    fakery = review.model_copy(update={"claim_reviewed": UntrustedText(text="The photo is fake")})
    denied = good.model_copy(update={"page_claim_reviews": [fakery]})
    assert ft.why_no_factcheck(denied, doc) == "an excluding rating (ambiguous)"
    assert ft.factcheck_review(denied, doc) is None
    body_picture = good.model_copy(
        update={"page_lead_image_urls": ["https://fullfact.org/lead.jpg"]}
    )
    assert ft.why_no_factcheck(body_picture, doc) is None  # the page's own review: R-2 holds
    assert ft.factcheck_review(body_picture, doc) is not None
    # ADR-0031 section 2 (M6-27): the review names the page by its slug under another host
    # spelling; the tool agrees with the gate (the record carries the installed slug table).
    (own,) = good.page_claim_reviews or []
    slug = (good.page_final_url or "").rstrip("/").rsplit("/", 1)[-1]
    by_slug = own.model_copy(update={"url": f"https://www.fullfact.org/elsewhere/{slug}"})
    slug_body = body_picture.model_copy(update={"page_claim_reviews": [by_slug]})
    assert ft.why_no_factcheck(slug_body, doc) is None
    assert ft.factcheck_review(slug_body, doc) is not None
    assert ft.tag_cell(slug_body, doc).startswith("yes")


def test_sun_and_weather_records_are_tabled(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("sun", "weather"):
        (tmp_path / name).mkdir()
    sun_run = make_run(tmp_path / "sun", capsys, KYIV_NIGHT, KYIV_PLACE)
    make_crop(sun_run)
    code, _, err = sun_cli(sun_run, capsys)
    assert code == 0, err
    sun = ft.run_tables(sun_run.path).split("## Sun checks")[1].split("##")[0]
    assert "/result/rules/0 direct-sunlight" in sun
    assert "MISMATCH" in sun
    assert "50.45, 30.52, 5000.0" in sun
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    weather_run = make_run(tmp_path / "weather", capsys)
    code, _, err = weather_cli(weather_run, capsys, "--offline")
    assert code == 0, err
    weather = ft.run_tables(weather_run.path).split("## Weather")[1].split("##")[0]
    row = [line for line in weather.splitlines() if line.startswith("| context/weather-")]
    assert len(row) == 1
    assert "C1, C2" in row[0]
    assert "72 h before" not in weather  # M5-08 (N-4): the window's hours are in each row
    assert " | before: hours, precipitation mm, snowfall cm |" in weather
    assert row[0].rstrip(" |").split(" | ")[-1].split(" h: ")[0].isdigit()


def test_lookup_classifies_ratings_and_finds_publishers() -> None:
    text = ft.lookup(
        ["This is an old photo.", "False: AI-generated image", "Mixture", "Explainer"],
        [
            "https://www.reuters.com/fact-check/x",
            "https://fullfact.org/online/x",
            "https://a.example/",
        ],
    )
    assert "| This is an old photo. | false_context |" in text
    assert "| False: AI-generated image | ai_generated |" in text
    assert "| Mixture | mixed |" in text
    assert "| Explainer | - |" in text
    assert "Reuters" in text
    assert "reuters.com" in text
    assert "| https://a.example/ | - |" in text


def test_cells_are_one_line_escaped_and_cut() -> None:
    assert ft.cell(None) == "-"
    assert ft.cell({"text": "a |\nb", "untrusted": True}) == "a \\| b"
    assert ft.cell("x" * 200, 10) == "xxxxxxx..."


def subject_run(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    (run / "input").mkdir(parents=True)
    Image.new("RGB", (40, 30), (10, 20, 30)).save(run / "input" / "subject.jpg")
    return run


def test_crop_cuts_the_box_into_a_png_inside_the_run(tmp_path: Path) -> None:
    run = subject_run(tmp_path)
    path = ft.crop(run, "input/subject.jpg", (5, 5, 20, 10), "crops/sky.png")
    with Image.open(path) as image:
        assert (image.format, image.size) == ("PNG", (20, 10))
    for out, message in [
        ("crops/sky.png", "exists"),
        ("input/c.png", "under input/"),
        ("crops/c.jpg", "PNG"),
        ("../c.png", "not inside the run"),
    ]:
        with pytest.raises(ValueError, match=message):
            ft.crop(run, "input/subject.jpg", (0, 0, 5, 5), out)
    with pytest.raises(ValueError, match="leaves the picture"):
        ft.crop(run, "input/subject.jpg", (30, 0, 20, 5), "crops/d.png")
    assert ft.main(["crop", str(run), "input/subject.jpg", "--box", "0", "0", "5", "5",
                    "--out", "."]) == 2  # fmt: skip
    assert ft.main(["crop", str(run), "input/subject.jpg", "--box", "0", "0", "0", "5",
                    "--out", "crops/e.png"]) == 2  # fmt: skip


def entry(cache: Path, key: str, url: str, body: bytes = b"{}") -> None:
    meta = {"format": "irr.http-entry/1", "key": key, "url": url, "request_url": url,
            "status": 200, "bytes": len(body), "recorded_at": "2026-11-18T10:00:00Z"}  # fmt: skip
    (cache / f"{key}.json").write_text(json.dumps(meta), encoding="utf-8")
    (cache / f"{key}.body").write_bytes(body)


def test_record_copies_entries_of_the_hosts_and_refuses_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    cache, out = tmp_path / "cache", tmp_path / "rec"
    cache.mkdir()
    api = "https://factchecktools.googleapis.com/v1alpha1/claims:search?query=x"
    entry(cache, "a" * 64, api)
    entry(cache, "b" * 64, "https://www.fullfact.org/online/x")
    entry(cache, "c" * 64, "https://example.org/")
    monkeypatch.delenv(ft.KEY_ENV, raising=False)
    with pytest.raises(ValueError, match="so its value can be looked for"):
        ft.record(cache, ["factchecktools.googleapis.com"], out)
    monkeypatch.setenv(ft.KEY_ENV, "proxy")
    with pytest.raises(ValueError, match="so its value can be looked for"):
        ft.record(cache, ["fullfact.org", "factchecktools.googleapis.com"], out)
    assert not out.exists()
    monkeypatch.setenv(ft.KEY_ENV, "k-123456")
    lines = ft.record(cache, ["factchecktools.googleapis.com", "fullfact.org"], out)
    assert len(lines) == 2
    assert not any(line.startswith("REFUSED") for line in lines)
    assert sorted(p.name for p in out.iterdir()) == sorted(
        f"{k * 64}.{s}" for k in "ab" for s in ("json", "body")
    )
    again = ft.record(cache, ["fullfact.org"], out)
    assert len(again) == 1
    assert again[0].endswith("(already there, not copied again)")
    entry(cache, "d" * 64, api + "&key=SECRET")
    entry(cache, "e" * 64, api + "&q=2", body=b'{"echo": "k-123456"}')
    lines = ft.record(cache, ["factchecktools.googleapis.com"], tmp_path / "rec2")
    refused = [line for line in lines if line.startswith("REFUSED")]
    assert len(refused) == 2
    assert any("key parameter" in line for line in refused)
    assert any(ft.KEY_ENV in line for line in refused)
    assert not (tmp_path / "rec2" / f"{'d' * 64}.json").exists()
    monkeypatch.setenv(ft.KEY_ENV, "proxy")
    assert ft.main(["record", "--cache", str(cache), "--host", "example.org",
                    "--out", str(tmp_path / "rec3")]) == 0  # fmt: skip
    assert "example.org" in capsys.readouterr().out


def test_run_out_writes_utf8(tmp_path: Path) -> None:
    run = subject_run(tmp_path)
    out = tmp_path / "tables.md"
    assert ft.main(["run", str(run), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("## Review pages")
    assert "## Board" in text


def test_the_tag_cell_says_yes_only_where_the_row_gives_the_tag(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, media: MediaFixtures
) -> None:
    """M5-08 (N-4): M5-07 read `yes: Full Fact` on C1's `different` row, where the predicate
    held but the class stopped the tag. The cell is `yes` only when the tag holds."""
    path, rows, rel = fact_check_run(tmp_path, capsys, monkeypatch, media)
    doc = json.loads((path / rel).read_text(encoding="utf-8"))
    (good,) = [r for r in rows if r.image_url == FULLFACT_IMAGE]
    assert ft.tag_cell(good, doc) == "yes: Full Fact"
    for update in ({"cls": "different"}, {"near_threshold": True}):
        stopped = good.model_copy(update=update)
        assert ft.factcheck_review(stopped, doc) is not None  # the predicate alone would say yes
        assert ft.tag_cell(stopped, doc) == "-"
    text = ft.run_tables(path)
    assert "| FACTCHECK_MATCH (tag) | first failing condition |" in text
