"""M6-16: page text and credits that read as the page shows them, and an evidence image that
shows what decided (M6-11 G7, G8, G16, G18), by acceptance criterion.

AC1 (R7): adjacent block and inline elements never glue, so a date quote is accepted. AC2 (R1,
R5): credit rules do not read navigation, sidebars and footers outside an article; an excerpt
appears once per candidate. AC3: panels numbered 1..n; a claim's window in its own offset; no
empty picture box; the subject panel always present; a signature panel when a C2PA tag decides
(R8) and a panel for a cited crop's fetched source (R6). AC4: the panel list comes from the
records only (no platform-dependent input); the full suite runs on Windows in the release checks.
"""

import json
from pathlib import Path
from typing import Any

import board
import crop
import evidence
import firstseen
import numpy as np
import pytest
from irr_common import report_build
from irr_common.board_model import Claim, TimeValue, offset_of, parse_claim_value
from irr_common.cli import BadInputError
from irr_common.envelope import Envelope, UntrustedText
from irr_common.evidence_draw import GAP, LINE
from irr_common.fetch_model import Statement, unique_excerpts
from irr_common.firstseen_model import FirstseenResult
from irr_common.report_inputs import current_verdict
from irr_common.rundir import RunDir
from irr_common.visible_text import parse_page
from pydantic import ValidationError

from tests.fixtures.c2pa_fixtures import SigningCa
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_evidence_image import (
    add,
    canvas,
    crop_run,  # noqa: F401 - fixture
    draw,
    ok,
    ooc_run,  # noqa: F401 - fixture
    panel,
    verdict,
)
from tests.test_fetch import Site, do_fetch, html, item_for
from tests.test_gates_intake import add_item, ca, capture_run, run_intake, trust  # noqa: F401
from tests.test_provenance_end_to_end import Copy, candidate_index, pipeline

R7_PAGE = "<p>Published: 12:45pm, 14 Aug 2015</p><p>Updated: 1:20pm, 14 Aug 2015</p>"


def page_run(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    ok(board.main, ["init", "--run", str(target), "--context", "a picture",
                    "--subject", str(media.camera)], capsys)  # fmt: skip
    run = RunDir.open(target)
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "event",
                    "--text", "The picture shows the flood in X."], capsys)  # fmt: skip
    return run


# --- AC1 (R7, G18): separated page text -------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        R7_PAGE,
        # the same lines as inline siblings (no text between the elements)
        "<div><span>Published: 12:45pm, 14 Aug 2015</span><span>Updated: 1:20pm, 14 Aug 2015"
        "</span></div>",
        # block elements M6-16 added to the list
        "<details><summary>Published: 12:45pm, 14 Aug 2015</summary>"
        "<fieldset><legend>Updated: 1:20pm, 14 Aug 2015</legend></fieldset></details>",
    ],
    ids=["paragraphs", "inline-siblings", "details-legend"],
)
def test_adjacent_elements_never_glue(body: str) -> None:
    text = parse_page(f"<html><body>{body}</body></html>").text
    assert "2015Updated" not in text
    assert "Published: 12:45pm, 14 Aug 2015" in text
    assert "Updated: 1:20pm, 14 Aug 2015" in text


def test_punctuation_between_inline_siblings_still_joins() -> None:
    """Only a letter or digit meeting a letter or digit is separated: an AI statement split
    over two spans still reads as the rule expects (M6-16 audit)."""
    assert parse_page("<p><span>AI</span><span>-generated</span> image</p>").text == (
        "AI-generated image"
    )
    assert parse_page("<p><b>2015</b><i>Updated</i></p>").text == "2015 Updated"


def test_text_running_into_an_inline_element_stays_one_word() -> None:
    """Only element after element is separated: `un<b>true</b>` reads "untrue", as a reader
    sees it, so no quote can take "true" out of it."""
    assert parse_page("<p>un<b>true</b> and <i>so</i>.</p>").text == "untrue and so."


def test_a_fetched_page_with_both_dates_accepts_a_quote_of_the_first(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = page_run(tmp_path, media, capsys)
    site = Site({"https://news.example.org/2015/clip": html(R7_PAGE)})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://news.example.org/2015/clip"])
    item = item_for(result, "https://news.example.org/2015/clip")
    assert item.text is not None
    text = (run.path / item.text.path).read_text("utf-8")
    assert text.splitlines() == [
        "Published: 12:45pm, 14 Aug 2015",
        "Updated: 1:20pm, 14 Aug 2015",
    ]
    add(run, capsys, target="C1", direction="supports", kind="read", strength="2",
        file=item.text.path, quote="Published: 12:45pm, 14 Aug 2015")  # fmt: skip


# --- AC2 (R1, R5, G8): credits without page chrome, each excerpt once ------------------------

CHROME_PAGE = (
    '<div id="content"><p>A flood in X on Monday.</p></div>'
    '<aside class="widget widget_archive"><h2>Archives</h2><ul>'
    "<li>Photo: March 2015</li><li>Photo: February 2015</li></ul></aside>"
    '<div id="sidebar"><p>Image credit: our gallery</p></div>'
    '<nav class="main-menu"><a href="/">Photos: home</a></nav>'
    '<footer id="colophon">© 2026 Example News. All rights reserved.</footer>'
    '<div class="site-footer">Credit: the web team</div>'
)


def test_credits_in_sidebars_menus_and_footers_are_not_read(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = page_run(tmp_path, media, capsys)
    site = Site({"https://example.org/chrome": html(CHROME_PAGE)})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/chrome"])
    item = item_for(result, "https://example.org/chrome")
    assert item.attributions == []
    assert item.text is not None
    text = (run.path / item.text.path).read_text("utf-8")
    assert "© 2026 Example News" in text  # the visible text keeps the chrome (quotes)
    assert "Photo: March 2015" in text


def test_a_credit_inside_an_article_is_read_also_in_its_footer(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    body = (
        "<article><p>A flood in X.</p><footer>Photo: Jane Doe / Agency</footer></article>"
        '<footer class="site-footer">© 2026 Example News</footer>'
    )
    run = page_run(tmp_path, media, capsys)
    site = Site({"https://example.org/article": html(body)})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/article"])
    item = item_for(result, "https://example.org/article")
    assert [s.rule for s in item.attributions] == ["photo-credit"]
    assert "Jane Doe" in item.attributions[0].excerpt.text
    assert "2026 Example News" not in item.attributions[0].excerpt.text


def test_content_text_drops_only_marked_chrome() -> None:
    facts = parse_page(
        '<body><p>Before</p><nav><a>Home</a></nav><div class="main-menu">Menu</div>'
        '<main><aside class="sidebar">Side</aside><p>Main</p></main>'
        '<div role="contentinfo">Info</div><div class="footnote menu-item">Kept</div></body>'
    )
    assert facts.text.splitlines() == ["Before", "Home", "Menu", "Side", "Main", "Info", "Kept"]
    assert facts.content_text.splitlines() == ["Before", "Main", "Kept"]


@pytest.mark.parametrize(
    "page",
    [
        '<body class="ast-no-sidebar"><article><p>Photo: Jane Doe</p></article></body>',
        '<body class="has-sidebar sidebar"><p>Photo: Jane Doe</p></body>',
        '<html class="nav-open menu"><body><p>Photo: Jane Doe</p></body></html>',
        '<div class="layout-with-sidebar"><article><p>Photo: Jane Doe</p></article></div>',
        '<main class="site-footer"><p>Photo: Jane Doe</p></main>',
    ],
    ids=["no-sidebar-body", "sidebar-body", "nav-open-html", "layout-wrapper", "main"],
)
def test_a_layout_class_on_a_wrapper_never_empties_the_content(page: str) -> None:
    """Markers are whole class names, and `html`, `body` and `main` are never chrome."""
    assert parse_page(page).content_text == "Photo: Jane Doe"


def statement(rule: str, text: str) -> Statement:
    return Statement(rule=rule, excerpt=UntrustedText(text=text))


def test_identical_excerpts_of_one_candidate_appear_once() -> None:
    page = [statement("copyright-sign", "Photo: A. B. (c) Agency"),
            statement("photo-credit", "Photo: A. B. (c) Agency")]  # fmt: skip
    image = [
        statement("XMP-dc:Creator", "A. B."),
        statement("credit-line", "Photo: A. B. (c) Agency"),
    ]
    credits = firstseen._credits(page, image)
    assert [(s.rule, s.excerpt.text) for s in credits] == [
        ("copyright-sign", "Photo: A. B. (c) Agency"),
        ("XMP-dc:Creator", "A. B."),
    ]
    assert unique_excerpts([statement("a", ""), statement("b", "x")]) == [statement("b", "x")]


def test_ai_statements_keep_every_rule() -> None:
    """A gate reads the AI statements' rule IDs: they are not merged by excerpt."""
    found = [statement("ai-generated", "Made with AI"), statement("metadata:xmp", "Made with AI")]
    assert firstseen._statements(found, []) == found


def test_the_report_lists_an_excerpt_once_also_from_an_older_timeline(
    ooc_run: RunDir,  # noqa: F811 - fixture
) -> None:
    """A timeline written before M6-16 can hold one excerpt under two rules: shown once."""
    data = json.loads((ooc_run.path / "timeline" / "firstseen.json").read_text("utf-8"))
    row = next(c for c in data["result"]["candidates"] if c["id"] == "M2")
    same = {"rule": "photo-credit", "excerpt": {"text": "Photo: X", "untrusted": True}}
    row["attributions"] = [same, {**same, "rule": "credit-line"}]
    timeline = Envelope[FirstseenResult].model_validate(data)
    section = report_build._copies(current_verdict(ooc_run), {"timeline/firstseen.json": timeline})
    (copy,) = [c for t in section.timelines for c in t.copies if c.candidate == "M2"]
    assert [c.text for c in copy.credits] == ["Photo: X"]


# --- AC3 (G7): numbers, offsets, no empty box ----------------------------------------------


def titles(doc: Any) -> list[str]:
    return [p.labels[0] for p in doc.result.panels]


@pytest.mark.slow
def test_panels_are_numbered_in_order_without_gaps(
    ooc_run: RunDir,  # noqa: F811 - fixture
    crop_run: RunDir,  # noqa: F811 - fixture
    capsys: Any,
) -> None:
    for run in (ooc_run, crop_run):
        doc, _ = draw(run, capsys)
        numbers = [title.split(".", 1)[0] for title in titles(doc)]
        assert numbers == [str(n) for n in range(1, len(doc.result.panels) + 1)]
    assert titles(doc) == ["1. Subject", "2. Crops the agent looked at (where, not what)"]


R1_WINDOW = '{"start": "2026-05-10T00:00+02:00", "end": "2026-05-10T23:59+02:00"}'


@pytest.mark.slow
def test_a_claim_window_is_labelled_in_its_own_offset(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    copies = [Copy("https://old-news.com/2015/flood", "https://img.old-news.com/f.jpg",
                   media.recompressed, archived="20150301120000")]  # fmt: skip
    run, record = pipeline(tmp_path, capsys, media, copies, [("time", R1_WINDOW)])
    i = candidate_index(run, record, "recompressed")
    add(run, capsys, target="C1", direction="contradicts", kind="computed", strength="20",
        family="firstseen", file=record, pointer=f"/result/candidates/{i}")  # fmt: skip
    verdict(run, capsys)
    doc, _ = draw(run, capsys)
    timeline = panel(doc, "timeline")
    (interval,) = [m for m in timeline.marks if m.kind == "interval"]
    assert interval.label == "C1 claimed 2026-05-10 to 2026-05-10 (+02:00)"
    assert "C1 in UTC: 2026-05-09 22:00 to 2026-05-10 21:59" in timeline.labels
    stored = json.loads((run.path / "board.json").read_text("utf-8"))["result"]["claims"][0]
    assert stored["value"] == {"start": "2026-05-09T22:00:00Z", "end": "2026-05-10T21:59:00Z"}
    assert stored["offset"] == "+02:00"  # on the claim: records compare the value as before


def test_a_claim_in_utc_is_labelled_utc_and_stored_as_before() -> None:
    value = parse_claim_value("time", {"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"})
    assert isinstance(value, TimeValue)
    claim = Claim(id="C1", kind="time", text="On 17 May.", value=value)
    assert claim.model_dump(mode="json") == {
        "id": "C1", "kind": "time", "text": "On 17 May.",
        "value": {"start": "2024-05-17T12:00:00Z", "end": "2024-05-17T13:00:00Z"},
    }  # fmt: skip
    assert evidence.claim_window("C1", value.start, value.end, claim.offset) == (
        "C1 claimed 2024-05-17 to 2024-05-17 (UTC)"
    )


def test_the_offset_is_taken_from_start_never_given() -> None:
    with pytest.raises(BadInputError, match="offset"):
        parse_claim_value(
            "time", {"start": "2026-05-10T00:00Z", "end": "2026-05-10T01:00Z", "offset": "+02:00"}
        )
    assert offset_of("2026-05-10T00:00-05:30") == "-05:30"
    assert offset_of("2026-05-10T00:00+00:00") is None
    assert offset_of("2026-05-10T00:00+01:00:30") is None  # seconds: labelled in UTC
    with pytest.raises(ValidationError, match="only a time claim"):
        Claim(id="C1", kind="event", text="A flood.", offset="+02:00")


def test_the_subject_alone_leaves_no_empty_picture_box(
    crop_run: RunDir,  # noqa: F811 - fixture
    capsys: Any,
) -> None:
    doc, _ = draw(crop_run, capsys)
    subject = panel(doc, "copy")
    (picture,) = subject.pictures
    assert picture.role == "subject"
    assert "no earlier copy cited" in subject.labels
    # the panel is as high as the picture and its title: no empty box below or beside it
    assert subject.canvas.h == LINE * 3 + picture.canvas.h
    drawn = canvas(crop_run)
    text_x = picture.canvas.x + picture.canvas.w + GAP
    beside = drawn[picture.canvas.y : picture.canvas.y + LINE, text_x : text_x + 200]
    assert (beside < 200).any()  # the subject's labels are drawn right next to it


# --- AC3 (G16): the subject, the signature (R8) and the compared picture (R6) -------------------


def test_a_deciding_signature_gets_a_panel_next_to_the_subject(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,  # noqa: F811 - fixture
) -> None:
    """R8: the integrity rests on a trusted capture and only a crop is cited besides it."""
    run = capture_run(media, tmp_path, capsys, ca)
    trust(monkeypatch, ca)
    run_intake(run, capsys)
    assert "gates C2PA_CAPTURE" in add_item(run, capsys, "H:authentic")
    subject = run.relative(next((run.path / "input").iterdir()))
    out = ok(crop.main, ["--run", str(run.path), "--from", subject, "--box", "10,10,40,30"],
             capsys)  # fmt: skip
    png = next(line.split()[1] for line in out.splitlines() if line.startswith("crop: "))
    add(run, capsys, target="C1", direction="supports", kind="observed", strength="2", file=png)
    report = verdict(run, capsys)
    assert report["integrity"] == "AUTHENTIC_CAPTURE"
    doc, _ = draw(run, capsys)
    assert [p.kind for p in doc.result.panels] == ["copy", "signature", "crops"]
    assert [(p.role, p.path) for p in panel(doc, "copy").pictures] == [("subject", subject)]
    signature = panel(doc, "signature")
    assert signature.evidence == ["E1"]
    assert signature.labels[0] == "2. Signature (C2PA, from the intake record)"
    assert signature.labels[1] == f"E1: C2PA_CAPTURE | {subject}"
    assert "state: Trusted" in signature.labels
    # certificate text is drawn, but recorded only as untrusted text (CLAUDE.md rule 6)
    assert "signer: [untrusted 0] | [untrusted 1]" in signature.labels
    assert [(t.text, t.untrusted) for t in signature.untrusted] == [
        ("IRR Gate Test Root Signer", True), ("IRR Test", True)
    ]  # fmt: skip
    assert not any("IRR Gate Test Root Signer" in label for p in doc.result.panels
                   for label in p.labels)  # fmt: skip
    assert any(lab.startswith("signature time: ") for lab in signature.labels)
    assert "source types: digitalCapture" in signature.labels
    assert [r.path for r in signature.records] == ["intake/intake.json"]


def test_a_withdrawn_signature_item_gets_no_panel(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,  # noqa: F811 - fixture
) -> None:
    run = capture_run(media, tmp_path, capsys, ca)
    trust(monkeypatch, ca)
    run_intake(run, capsys)
    add_item(run, capsys, "H:authentic")
    ok(board.main, ["evidence", "withdraw", "--run", str(run.path), "--id", "E1",
                    "--why", "Cited by mistake."], capsys)  # fmt: skip
    subject = run.relative(next((run.path / "input").iterdir()))
    out = ok(crop.main, ["--run", str(run.path), "--from", subject, "--box", "10,10,40,30"],
             capsys)  # fmt: skip
    png = next(line.split()[1] for line in out.splitlines() if line.startswith("crop: "))
    add(run, capsys, target="C1", direction="supports", kind="observed", strength="2", file=png)
    verdict(run, capsys)
    doc, _ = draw(run, capsys)
    assert [p.kind for p in doc.result.panels] == ["copy", "crops"]


@pytest.mark.slow
def test_a_crop_of_a_fetched_picture_shows_that_picture_next_to_the_subject(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """R6: the agent compared the subject with a picture a page carries and cited a crop of it."""
    copies = [Copy("https://agency.example.com/original", "https://img.agency.example.com/o.jpg",
                   media.recompressed)]  # fmt: skip
    run, _ = pipeline(tmp_path, capsys, media, copies)
    (picture_file,) = sorted((run.path / "pages" / "images").iterdir())
    fetched = run.relative(picture_file)
    assert fetched.startswith("pages/images/")
    out = ok(crop.main, ["--run", str(run.path), "--from", fetched, "--box", "20,20,60,40"],
             capsys)  # fmt: skip
    png = next(line.split()[1] for line in out.splitlines() if line.startswith("crop: "))
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "event",
                    "--text", "The picture shows the flood in X."], capsys)  # fmt: skip
    add(run, capsys, target="C1", direction="supports", kind="observed", strength="2", file=png)
    verdict(run, capsys)
    doc, _ = draw(run, capsys)
    assert [p.kind for p in doc.result.panels] == ["copy", "compared", "crops"]
    compared = panel(doc, "compared")
    assert compared.evidence == ["E1"]
    assert [(p.role, p.path) for p in compared.pictures] == [
        ("subject", "input/camera.jpg"), ("compared", fetched)
    ]  # fmt: skip
    (mark,) = compared.marks
    assert (mark.kind, mark.picture) == ("crop", 1)
    assert mark.source is not None
    assert (mark.source.x, mark.source.w) == (20, 60)
    assert "compared picture, fetched from example.com" in compared.labels
    assert fetched in compared.labels
    drawn = canvas(run)
    picture = compared.pictures[1].canvas
    assert np.abs(drawn[picture.y : picture.y + picture.h, picture.x : picture.x + picture.w]
                  - 255).mean() > 10  # fmt: skip


@pytest.mark.slow
def test_a_crop_of_the_subject_adds_no_compared_panel(
    crop_run: RunDir,  # noqa: F811 - fixture
    capsys: Any,
) -> None:
    doc, _ = draw(crop_run, capsys)
    assert "compared" not in [p.kind for p in doc.result.panels]


# --- AC4: the same panel list everywhere -----------------------------------------------------


def test_the_panel_list_comes_from_the_records_only(
    crop_run: RunDir,  # noqa: F811 - fixture
    capsys: Any,
) -> None:
    """Two draws give the same panels and labels; nothing platform-dependent (paths are
    run-relative with `/`, dates formatted by hand) enters them. The Windows suite of the
    release checks (M6-12) draws the same fixtures."""
    first, _ = draw(crop_run, capsys)
    second, _ = draw(crop_run, capsys)
    assert first.result.panels == second.result.panels
    for p in first.result.panels:
        assert all("\\" not in label for label in p.labels)
