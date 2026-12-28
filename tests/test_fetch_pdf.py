"""Tests for the PDFs `fetch.py` reads in a claims run (tasks M11-02 and M11-10, ADR-0039
section 2), by acceptance criterion. Which characters of a PDF count as visible, and the child
process that reads them, are tested in `tests/test_irr_common_pdf_text.py`.

No test opens a socket: the files of `tests/fixtures/pdf_fixtures.py` are served by an
`httpx.MockTransport` (`tests/test_fetch.py`'s `Site`).
"""

import json
from pathlib import Path

import fetch
import httpx
import pytest
import textmatch
from irr_common import pdf_text
from irr_common.board_model import GateTag
from irr_common.board_store import BOARD_FILE, load_board
from irr_common.envelope import Envelope
from irr_common.fetch_model import FetchItem, FetchResult
from irr_common.hashing import sha256_file
from irr_common.outputs import latest_records
from irr_common.rundir import RunDir

from tests.fixtures.pdf_fixtures import Page, line, pdf
from tests.test_board_claims import claim, claims_run, cli, media_run
from tests.test_fetch import Site, do_fetch, item_for
from tests.test_irr_common_pdf_text import (
    GOOD,
    HIDDEN,
    STATES,
    UNREADABLE,
    every,
    stand_in,
)

Capsys = pytest.CaptureFixture[str]
URL = "https://office.example.org/release.pdf"
STORY = [
    "On 3 May 2026 the river Alder left its banks and flooded the old town.",
    "The fire service moved 1,200 people out of their homes during the night, and",
    "the city opened two schools as shelters. No one was reported missing by noon.",
    "Der Fluss trat über die Ufer; 1.200 Menschen mussten ihre Häuser verlassen.",
]
UKRAINIAN = "Річка вийшла з берегів, і 1200 людей залишили свої домівки."  # noqa: RUF001


def release() -> bytes:
    first = Page([line(words, y=700 - 16 * n, size=10) for n, words in enumerate(STORY)])
    return pdf([first, Page([line(UKRAINIAN)])], title="Flood release")


def answer(data: bytes, content_type: str = "application/pdf") -> httpx.Response:
    return httpx.Response(200, content=data, headers={"content-type": content_type})


def fetched(
    run: RunDir, tmp_path: Path, data: bytes, content_type: str = "application/pdf"
) -> FetchItem:
    site = Site({URL: answer(data, content_type)})
    result, _ = do_fetch(run, site.client(tmp_path), [URL])
    return item_for(result, URL)


def text_of(run: RunDir, item: FetchItem) -> str:
    assert item.text is not None
    return (run.path / item.text.path).read_text(encoding="utf-8")


def quote(run: RunDir, capsys: Capsys, file: str, words: str) -> tuple[int, str, str]:
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", "supports"]
    argv += ["--kind", "read", "--strength", "4", "--file", file, "--quote", words]
    return cli([*argv, "--why", "The release says so."], capsys)


# AC1: the text of a PDF is read, quoted and compared


def test_ac1_a_pdf_gives_its_words(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    item = fetched(run, tmp_path, release())
    assert (item.outcome, item.kind, item.notes) == ("fetched", "page", [])
    assert item.body is not None
    assert item.text is not None
    assert item.body.path.endswith(".pdf")
    assert item.text.path == item.body.path.removesuffix(".pdf") + ".txt"
    for file in (item.body, item.text):
        assert sha256_file(run.path / file.path) == file.sha256
    assert (run.path / item.body.path).read_bytes() == release()
    assert text_of(run, item) == "\n".join([*STORY, UKRAINIAN]) + "\n"
    assert item.title is not None
    assert item.title.text == "Flood release"
    assert item.title.untrusted is True
    assert not item.text_truncated
    read = (item.ai_statements, item.attributions, item.image_urls, item.claim_reviews)
    assert (*read, item.lead_image_urls, item.dates) == ([], [], [], [], [], [])


def test_ac1_a_quote_of_it_is_accepted_and_carries_source_quoted(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    item = fetched(run, tmp_path, release())
    assert item.text is not None
    code, _, err = quote(
        run, capsys, item.text.path, "The fire service moved 1,200 people out of their homes"
    )
    assert code == 0, err
    (evidence,) = load_board(run).evidence
    assert evidence.gate_tags == [GateTag.SOURCE_QUOTED]
    assert evidence.origin == "domain:example.org"
    code, out, err = cli(["check", "--run", str(run.path), "--json"], capsys)
    issues = [i for i in json.loads(out)["result"]["issues"] if i["severity"] == "error"]
    assert not issues, err


def test_ac1_textmatch_compares_it(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    copy = "https://daily.example.net/flood"
    page = "<!doctype html><p>" + "</p><p>".join([*STORY, UKRAINIAN]) + "</p>"
    site = Site({URL: answer(release()), copy: answer(page.encode(), "text/html; charset=utf-8")})
    _, path = do_fetch(run, site.client(tmp_path), [URL, copy])
    argv = ["--run", str(run.path), "--fetch", run.relative(path)]
    code, _, err = cli(argv, capsys, main=textmatch.main)
    assert code == 0, err
    (rel,) = [r.path for r in latest_records(run).values() if r.path.startswith("textmatch/")]
    result = json.loads((run.path / rel).read_text(encoding="utf-8"))["result"]
    ids = {t["url"]: t["id"] for t in result["texts"] if t["url"] is not None}
    assert [sorted(c) for c in result["clusters"]] == [sorted([ids[URL], ids[copy]])]


def test_a_link_to_a_pdf_can_be_the_input(tmp_path: Path, capsys: Capsys) -> None:
    argv = ["init", "--run", str(tmp_path / "irr-runs"), "--mode", "claims", "--url", URL]
    code, out, err = cli(argv, capsys)
    assert code == 0, err
    run = RunDir.open(Path(out.split("run: ", 1)[1].splitlines()[0]))
    _, path = do_fetch(run, Site({URL: answer(release())}).client(tmp_path), [URL])
    argv = ["input", "set", "--run", str(run.path), "--fetch", run.relative(path)]
    code, _, err = cli([*argv, "--pointer", "/result/items/0"], capsys)
    assert code == 0, err
    assert UKRAINIAN in (run.path / "input/text.txt").read_text(encoding="utf-8")


# AC2: hidden text


def test_ac2_hidden_text_is_not_in_the_text_and_cannot_be_quoted(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    lie = "Nobody at all was moved out of the old town that night."
    texts = [
        line("The bridge is open to all traffic."),
        line(lie, y=600, render=3),
        line(lie, y=580, before="/T0 gs"),
        line(lie, y=560, size=0.5),
        line(lie, y=-40),
    ]
    item = fetched(run, tmp_path, pdf([Page(texts)], states=STATES))
    assert text_of(run, item) == "The bridge is open to all traffic.\n"
    assert item.text is not None
    code, _, _ = quote(run, capsys, item.text.path, lie)
    assert code == 2
    assert load_board(run).evidence == []


def test_ac2_a_pdf_with_hidden_text_only_gives_nothing_to_quote(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys)
    data = pdf([Page([HIDDEN["render mode 3"]])], title="Scan")
    client = Site({URL: answer(data)}).client(tmp_path)
    doc, path = fetch.run_fetch(
        run, [fetch.Request(url=URL)], client=client, inputs=[], params={}, out=None
    )
    (item,) = doc.result.items
    assert (item.outcome, item.kind, item.text) == ("fetched", "page", None)
    assert item.notes == ["pdf_no_visible_text"]
    assert list((run.path / "pages").glob("*.txt")) == []
    (told,) = [ln for ln in fetch.summary_lines(doc, run.relative(path)) if URL in ln]
    assert told.endswith(f"{URL} no visible text (a scan?)")


# AC3: media runs, and runs without a board


def test_ac3_a_media_run_keeps_refusing_pdfs(tmp_path: Path, capsys: Capsys) -> None:
    run = media_run(tmp_path, capsys)
    for content_type in ("application/pdf", "application/octet-stream"):
        item = fetched(run, tmp_path / content_type, release(), content_type)
        assert (item.outcome, item.kind, item.body, item.text) == (
            "unsupported_type", None, None, None,
        )  # fmt: skip
    assert [p for p in (run.path / "pages").iterdir() if p.suffix != ".json"] == []


def test_ac3_a_run_without_a_board_keeps_refusing_pdfs(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    (run.path / BOARD_FILE).unlink()
    assert fetched(run, tmp_path, release()).outcome == "unsupported_type"


# AC4: files that cannot be read


@pytest.mark.parametrize("data", UNREADABLE.values(), ids=UNREADABLE.keys())
def test_ac4_a_damaged_or_protected_file_is_noted(
    data: bytes, tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys)
    item = fetched(run, tmp_path, data)
    assert (item.outcome, item.kind, item.text) == ("fetched", "page", None)
    assert (item.notes, item.title) == (["pdf_unreadable"], None)
    assert item.body is not None
    assert (run.path / item.body.path).read_bytes() == data


def test_ac4_the_fetch_exits_0_when_the_child_hangs(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The other URL of the call is fetched as ever; `tests/test_irr_common_pdf_text.py` checks
    that no process is left."""
    run = claims_run(tmp_path, capsys)
    monkeypatch.setattr(pdf_text, "_CHILD", stand_in(tmp_path / "pid"))
    monkeypatch.setattr(pdf_text, "TIMEOUT_S", 2.0)
    other = "https://news.example.org/a"
    page = answer(b"<!doctype html><p>Fine.</p>", "text/html")
    site = Site({URL: answer(GOOD), other: page})
    monkeypatch.setattr(fetch, "make_client", lambda run, offline: site.client(tmp_path))
    argv = ["--run", str(run.path), "--url", URL, "--url", other, "--out", "pages/f.json"]
    code, out, err = cli(argv, capsys, main=fetch.main)
    assert code == 0, err
    assert f"{URL} PDF not readable" in out
    doc = Envelope[FetchResult].model_validate_json(
        (run.path / "pages/f.json").read_text(encoding="utf-8")
    )
    assert item_for(doc.result, URL).notes == ["pdf_unreadable"]
    assert text_of(run, item_for(doc.result, other)) == "Fine.\n"


# AC5: each body is read as what it is


@pytest.mark.parametrize(
    "page",
    [
        b"<!doctype html><title>Flood</title><p>A page.</p>",
        b"<!-- %PDF- --><html><p>A page.</p></html>",
        b"<table><tr><td>%PDF-1.7</td></tr></table>",
        b"\n<!-- x --><head><title>What %PDF-1.7 means</title></head><p>A page.</p>",
    ],
)
@pytest.mark.parametrize("content_type", ["application/pdf", "text/html"])
def test_ac5_a_web_page_is_read_as_one(
    page: bytes, content_type: str, tmp_path: Path, capsys: Capsys
) -> None:
    item = fetched(claims_run(tmp_path, capsys), tmp_path, page, content_type)
    if page.startswith(b"<!doctype") or content_type == "text/html":
        assert (item.outcome, item.kind) == ("fetched", "page")
        assert item.body is not None
        assert item.body.path.endswith(".html")
    else:
        assert item.outcome == "unsupported_type"  # as before: nothing says it is a web page


@pytest.mark.parametrize("before", [b"", b"\xef\xbb\xbf\r\n", b"x" * 1000])
def test_ac5_a_pdf_served_as_a_web_page_is_read_as_a_pdf(
    before: bytes, tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys)
    item = fetched(run, tmp_path, before + release(), "text/html; charset=utf-8")
    assert item.body is not None
    assert item.body.path.endswith(".pdf")
    assert UKRAINIAN in text_of(run, item)


def test_a_marker_past_the_first_1024_bytes_is_no_pdf() -> None:
    assert fetch.is_pdf(b"x" * 1019 + b"%PDF-1.7")
    assert not fetch.is_pdf(b"x" * 1020 + b"%PDF-1.7")


# AC6: determinism


def test_ac6_the_same_file_gives_the_same_text_twice(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    first = fetched(run, tmp_path / "a", release())
    assert first.text is not None
    before = (run.path / first.text.path).read_bytes()
    second = fetched(run, tmp_path / "b", release())
    assert second == first
    assert (run.path / first.text.path).read_bytes() == before


# M11-10: letters that the file does not name


def told(run: RunDir, tmp_path: Path, data: bytes) -> tuple[FetchItem, str]:
    """The item of `data` and its line of the summary."""
    client = Site({URL: answer(data)}).client(tmp_path)
    doc, path = fetch.run_fetch(
        run, [fetch.Request(url=URL)], client=client, inputs=[], params={}, out=None
    )
    (item,) = doc.result.items
    (summary,) = [ln for ln in fetch.summary_lines(doc, run.relative(path)) if URL in ln]
    return item, summary


def test_m11_10_ac1_a_font_without_names_gives_no_text_and_says_so(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys)
    data = pdf([Page([line(STORY[0])])], unnamed=every(STORY[0]), title="Flood release")
    item, summary = told(run, tmp_path, data)
    assert (item.outcome, item.kind, item.text) == ("fetched", "page", None)
    assert item.notes == ["pdf_letters_unknown"]
    assert item.title is not None
    assert list((run.path / "pages").glob("*.txt")) == []
    assert summary.endswith(f"{URL} letters not readable (its fonts do not name them)")


def test_m11_10_ac2_the_text_of_the_other_page_is_stored(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    data = pdf([Page([line("XQXQ")]), Page([line(STORY[0], size=6)])], unnamed={"X": 48, "Q": 49})
    item, summary = told(run, tmp_path, data)
    assert item.notes == ["pdf_letters_unknown"]
    assert item.text is not None
    assert text_of(run, item) == STORY[0] + "\n"
    assert summary.endswith(f"text {item.text.path}, some pages left out: letters not readable")


def test_m11_10_a_scan_beside_an_unread_page_is_told_by_its_letters(
    tmp_path: Path, capsys: Capsys
) -> None:
    data = pdf([Page([HIDDEN["render mode 3"]]), Page([line("XX")])], unnamed={"X": 48})
    item, summary = told(claims_run(tmp_path, capsys), tmp_path, data)
    assert (item.text, item.notes) == (None, ["pdf_letters_unknown"])
    assert summary.endswith("letters not readable (its fonts do not name them)")


def test_m11_10_a_single_unnamed_glyph_needs_no_note(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    item = fetched(run, tmp_path, pdf([Page([line("It rose by 7,2 %.")])], unnamed={",": 48}))
    assert (item.notes, text_of(run, item)) == ([], "It rose by 7\ufffd2 %.\n")


# Limits


def test_the_page_limit_is_a_note(tmp_path: Path, capsys: Capsys) -> None:
    data = pdf([Page([line(f"Page {n}.")]) for n in range(1, 302)])
    run = claims_run(tmp_path, capsys)
    item = fetched(run, tmp_path, data)
    assert item.notes == ["pdf_page_limit"]
    assert item.text_truncated
    assert text_of(run, item).splitlines()[-1] == "Page 300."
    assert fetch.page_gave(item).endswith(".txt, first 300 pages only")


def test_the_text_limit_is_a_note(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fetch, "MAX_TEXT_CHARS", 20)
    run = claims_run(tmp_path, capsys)
    item = fetched(run, tmp_path, release())
    assert item.notes == [fetch.TEXT_CUT_NOTE]
    assert item.text_truncated
    assert text_of(run, item) == STORY[0][:20].rstrip() + "\n"


def test_the_only_date_is_the_servers(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    headers = {"content-type": "application/pdf", "last-modified": "Mon, 04 May 2026 08:00:00 GMT"}
    site = Site({URL: httpx.Response(200, content=release(), headers=headers)})
    result, _ = do_fetch(run, site.client(tmp_path), [URL])
    (date,) = item_for(result, URL).dates
    assert (date.source, date.value) == ("http_last_modified", "2026-05-04T08:00:00Z")
