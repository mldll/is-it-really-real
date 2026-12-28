"""Adversarial tests for task M11-10 (claims mode: letters that a PDF does not name are stored as
U+FFFD, and a figure beside one carries no office's record; ADR-0039 section 2, EVIDENCE-RULES 11.5
and 11.6, invariant I33).

The evidence-auditor's attacks: make a figure that no reader of the page saw support a claim,
through a glyph without a name, its code, its place, the direction of the line or a broken
encoding; get a page stored that must be left out; and make reading or comparing slow. A passing
test is an attack that held, a failing test one that reaches what the rules forbid, a strict xfail
one that only a stated limit can answer. Each docstring names the rule it attacks. Every text is
invented; no test opens a connection.
"""

from pathlib import Path
from typing import Any

import fetch
import pytest
from irr_common import offices, pdf_text
from irr_common.offices import holds_figures
from irr_common.pdf_text import extract
from irr_common.visible_text import clean_lines, parse_page

from tests.fixtures.pdf_fixtures import Page, line, pdf
from tests.test_board_claims import (
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    ok,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
)
from tests.test_board_claims_gates import fetch_url, read_argv
from tests.test_board_claims_offices import BOTH, OFFICE, ONE, RECORD, Run, outcome

Capsys = pytest.CaptureFixture[str]
UNVERIFIED = ("UNVERIFIED", "none")
SUPPORTED = ("SUPPORTED", "medium")
UNKNOWN = "\ufffd"
PEACE = "\u05e9\u05dc\u05d5\u05dd"  # a Hebrew word: a line that holds one runs right to left
ISRAEL = "https://www.cbs.gov.il/riverton"  # a listed office whose releases are in Hebrew


def stored(drawn: str, code: int) -> str:
    """The text of a PDF that draws `drawn`, where `~` is a glyph without a name of code `code`."""
    return clean_lines(extract(pdf([Page([line(drawn)])], unnamed={"~": code}), 300, 1000).text)


def shows(text: str, claimed: str) -> bool:
    """Whether the whole of a page's `text` holds the figures of a text that says `claimed`."""
    said = f"They say {claimed} in all."
    return holds_figures(text, text, said, f"say {claimed} in all", [OFFICE])


def run_on(tmp_path: Path, capsys: Capsys, span: str) -> Run:
    """A claims run on a text that says `span`, with one `number` claim over it."""
    text = tmp_path / "said.txt"
    text.write_text(f"The post says {span} within a year.", encoding="utf-8")
    return Run(tmp_path, capsys, "--text", str(text), span=span)


def quote_last_line(run: Run, url: str, content: bytes) -> None:
    """Fetch `url` serving `content` and cite the last line of the text that `fetch.py` stores."""
    record, path = fetch_url(run.run, run.tmp_path, url, content)
    run.fetches.append(record)
    text = (run.run.path / path).read_text(encoding="utf-8")
    ok(read_argv(run.run, path, text.strip().splitlines()[-1]), run.capsys)


def release(drawn: str, code: int) -> bytes:
    """An office's release as a PDF: RECORD, then the line `drawn` (see `stored`)."""
    lines = [RECORD[i : i + 90].strip() for i in range(0, len(RECORD), 90)]
    texts = [line(words, y=700 - 16 * n, size=8) for n, words in enumerate([*lines, drawn])]
    return pdf([Page(texts)], unnamed={"~": code})


# --- the code of a glyph without a name ------------------------------------------------------


def test_no_code_is_stored_in_a_line_from_left_to_right() -> None:
    """The spec's rule 2 ("never as the value of its code"), over every code of a simple font."""
    assert {code for code in range(256) if stored("Up7~2%", code) != f"Up7{UNKNOWN}2%"} == set()


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (`pdf_text`): PDFium loses its flag for a missing name in a line from "
    "right to left; the same before M11-10; a follow-up of M11-10",
)
def test_no_code_is_stored_in_a_line_from_right_to_left() -> None:
    """The same in a line that holds a Hebrew word. PDFium mirrors and decomposes the characters of
    such a line, and those it changes lose the flag for a missing name, so 54 codes are stored: `(`
    as `)`, 174 as `R`, 189 as the digits of `1/2`."""
    found = {code: stored(f"{PEACE} 7~2 {PEACE}", code) for code in range(256)}
    assert {code: text for code, text in found.items() if text.count(UNKNOWN) != 1} == {}


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (`pdf_text`): PDFium loses its flag for a missing name in a line from "
    "right to left; the same before M11-10; a follow-up of M11-10",
)
@pytest.mark.parametrize(
    ("drawn", "code", "claimed"),
    [("7~2 %", 40, "2 percent"), ("~ 7,5 %", 190, "3 percent")],
    ids=["comma-of-code-40", "bullet-of-code-190"],
)
def test_a_line_from_right_to_left_supports_no_other_figure(
    drawn: str, code: int, claimed: str, tmp_path: Path, capsys: Capsys
) -> None:
    """I33 and 11.5 condition (2) ("nor is a figure with a U+FFFD in such a place"), to the verdict,
    on the site of a listed office: the page shows `7,2 %` or a bullet before `7,5 %`, and is stored
    with a bracket for the comma or the digits of 3/4 for the bullet."""
    run = run_on(tmp_path, capsys, f"prices in Riverton rose by {claimed}")
    words = "Prices in Riverton rose on average by"
    quote_last_line(run, f"{ISRAEL}.pdf", release(f"{PEACE} {drawn} {PEACE} {words}", code))
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize(
    "turned", ["1 0 0 1 100 100 cm", "0.7071 0.7071 -0.7071 0.7071 100 100 cm"]
)
def test_a_drawn_glyph_of_code_0_joins_no_digits(turned: str) -> None:
    """I33 and the spec's rule 2: the page shows `7,2 %`, upright or turned by 45 degrees (a label
    of a chart). Where the box cannot tell whether the glyph draws anything, one of code 0 was
    dropped, not read as white space, so its neighbours were stored as 72."""
    texts = [line("Up 7~2 % in May", x=0, y=0, before=turned)]
    text = clean_lines(extract(pdf([Page(texts)], unnamed={"~": 0}), 300, 1000).text)
    assert "in May" in text
    assert not shows(text, "72 %")


# --- U+FFFD behind a mark or a space ---------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "claimed"),
    [
        ("7\ufffd2 %", "2 %"),
        ("7\ufffd2 %", "7 %"),
        ("7\ufffd2 %", "72 %"),
        ("7 \ufffd %", "7 %"),
        ("\ufffd.5 %", "5 %"),
        ("\ufffd.5 %", "0.5 %"),
        ("-\ufffd5 %", "5 %"),
        ("7,2\ufffd %", "7.2 %"),
        ("7\ufffd\ufffd200 people", "200 people"),
        ("7\u00a0\ufffd people", "7 people"),
        ("\uff17\ufffd\uff12 %", "2 %"),
    ],
)
def test_a_figure_beside_an_unknown_character_shows_nothing(text: str, claimed: str) -> None:
    """11.5 condition (2) in the places that the rule names, also under NFKC."""
    assert not shows(f"In May {text} of all", claimed)
    assert not holds_figures(f"In May {claimed} of all", f"May {claimed} of all",
                             f"In May {text} of all", f"May {text} of all", [])  # fmt: skip


@pytest.mark.parametrize(
    ("drawn", "digit", "claimed"),
    [
        ("~ 200 people", "1", "200 people"),
        ("~,200 people", "1", "200 people"),
        ("~,5 %", "7", "5 %"),
        ("7,~ %", "5", "7 %"),
        ("7.~ %", "5", "7 %"),
    ],
    ids=["group-space", "group-comma", "whole-part", "decimal", "decimal-point"],
)
def test_a_digit_without_a_name_cuts_the_number_it_belongs_to(
    drawn: str, digit: str, claimed: str
) -> None:
    """11.5 condition (2): "only whole ones count: `1,200` cut out of `1,200,000` is no figure of
    the page", and U+FFFD behind one separator cuts (decided on 2026-12-28 after
    this attack). The unnamed glyph is a digit behind a separator, so U+FFFD is not directly beside
    the rest of the number. Where the glyph has the code of its digit, as in most fonts, the
    text held the whole number before M11-10 and gave no tag."""
    assert not shows(f"In May {drawn.replace('~', digit)} of all", claimed)
    text = stored(f"In May {drawn} of all", ord(digit))
    assert UNKNOWN in text
    assert not shows(text, claimed)


@pytest.mark.parametrize("sign", ["-", "\u2013", "$", "~"])
def test_a_point_behind_a_sign_after_an_unknown_digit_is_no_decimal(sign: str) -> None:
    """11.5 ("The figure"): a dash behind a digit and a space opens no decimal (`7 -.5`), and U+FFFD
    can be a digit (decided on 2026-12-28 after this attack). The 7 was stored before M11-10."""
    assert not shows(f"change 7 {sign}.5 % end", "0.5 %")
    assert not shows(f"change \ufffd {sign}.5 % end", "0.5 %")
    text = stored("change ~ -.5 % end", ord("7"))
    assert text == "change \ufffd -.5 % end"
    assert not shows(text, "0.5 %")


@pytest.mark.parametrize("missing", ["5", "\ufffd"])
def test_an_unknown_character_of_the_claim_is_not_passed_over(missing: str) -> None:
    """11.5 condition (1): the quote holds every figure of the span, and U+FFFD can be one that the
    page lacks (decided on 2026-12-28 after this attack). A span beside it keeps its record."""
    page = "Prices rose by 7,2 % in May"
    said = f"Prices rose by 7,2 % in {missing} regions"
    assert not holds_figures(page, page, said, said, [])
    assert holds_figures(page, page, said, "Prices rose by 7,2 % in", [])


def test_the_rest_of_a_number_supports_no_claim(tmp_path: Path, capsys: Capsys) -> None:
    """The same from the fetched PDF to the verdict: the page shows `1 200 people`."""
    run = run_on(tmp_path, capsys, "the floods in Riverton moved 200 people")
    drawn = "the floods in Riverton moved ~ 200 people by the register"
    quote_last_line(run, f"{OFFICE}.pdf", release(drawn, ord("1")))
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


def test_a_whole_figure_a_word_away_keeps_its_record(tmp_path: Path, capsys: Capsys) -> None:
    """11.5, the other side: an unnamed glyph elsewhere in the line takes nothing."""
    run = run_on(tmp_path, capsys, "prices in Riverton rose by 7.2 percent")
    drawn = "~ prices in Riverton rose by 7,2 % ~ on average"
    quote_last_line(run, f"{OFFICE}.pdf", release(drawn, 48))
    assert run.tags() == [BOTH]
    assert outcome(run.verdict()) == SUPPORTED


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (`pdf_text`: characters are read in PDFium's order, mostly the order the "
    "file draws them in); the same with a named comma, and before M11-10",
)
def test_a_mark_drawn_after_its_line() -> None:
    """I33: the page shows `7,2 %`, its comma drawn last, so U+FFFD stands behind the line."""
    texts = [line("Up 72 % in May"), line("~", x=114)]
    text = clean_lines(extract(pdf([Page(texts)], unnamed={"~": 48}), 300, 1000).text)
    assert not shows(text, "72 %")


# --- characters that nobody can name, dropped instead of stored ------------------------------


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="a glyph that a font names by a private character is dropped with the invisible ones; "
    "the same before M11-10; a follow-up of M11-10",
)
def test_a_private_character_between_digits_joins_none() -> None:
    """11.5 condition (2): a font that names a glyph by a private-use character says as little as
    one without a name, and the reader sees a mark there. The character is dropped with the
    invisible ones, so `7`, the mark and `2` are stored as 72. The same before M11-10."""
    text = clean_lines(extract(pdf([Page([line("Up 7\ue0002 % in May")])]), 300, 1000).text)
    assert not shows(text, "72 %")


@pytest.mark.parametrize(
    "charset",
    [
        "utf-8",
        "windows-1252",
        pytest.param(
            "iso-8859-1",
            marks=pytest.mark.xfail(
                strict=True,
                raises=AssertionError,
                reason="`fetch.decode_page` reads the label as written, browsers read it as "
                "windows-1252; the same before M11-10; a follow-up of M11-10",
            ),
        ),
    ],
)
def test_a_dash_of_another_encoding_joins_no_digits(charset: str) -> None:
    """I33 over a web page: 5 to 20 homes, with the dash of windows-1252 (byte 0x96). Declared as
    UTF-8 the byte is U+FFFD. Declared as ISO-8859-1, which every browser reads as windows-1252, it
    is a control character that is dropped, and the page is stored as `520 homes`. The same before
    M11-10."""
    body = b"<html><body><p>The storm hit 5\x9620 homes in May.</p></body></html>"
    markup, _ = fetch.decode_page(body, f"text/html; charset={charset}")
    text = parse_page(markup).text
    assert "homes in May" in text
    assert not shows(text, "520 homes")


# --- the share of a page ---------------------------------------------------------------------


@pytest.mark.parametrize("char", ["\u200b", "\u00ad", "\u2060", "\u3164"])
def test_characters_that_nobody_sees_do_not_count_in_the_share(char: str) -> None:
    """The spec's rule 1 and criterion 5 ("hidden text ... count on neither side"): 21 unnamed
    glyphs and nothing else to read. Named characters that are dropped as invisible counted as
    read ones, so the page was stored as a row of U+FFFD, without the note."""
    texts = [line("~" * 21), line(char * 11, y=600)]
    read = extract(pdf([Page(texts)], unnamed={"~": 48}), 300, 1000)
    assert (clean_lines(read.text), read.unread_pages) == ("", 1)


def test_a_page_left_out_leaves_no_figure() -> None:
    """The spec's rule 1: the named figures of such a page are not stored either."""
    pages = [Page([line("~" * 60), line("Up 7,2 % in May", y=600)]), Page([line("Page two.")])]
    read = extract(pdf(pages, unnamed={"~": 48}), 300, 1000)
    assert (clean_lines(read.text), read.unread_pages) == ("Page two.", 1)


# --- time ------------------------------------------------------------------------------------


def test_reading_unnamed_glyphs_stays_linear(monkeypatch: pytest.MonkeyPatch) -> None:
    """The spec ("the two runs over a page's characters stay linear"). Counted, not timed: each
    character's box is read a few times only, also where every glyph has the code 0."""
    calls = 0
    real = pdf_text._box

    def counted(raw: Any, textpage: Any, index: int) -> tuple[float, float, float, float] | None:
        nonlocal calls
        calls += 1
        return real(raw, textpage, index)

    monkeypatch.setattr(pdf_text, "_box", counted)
    texts = [line("~" * 50, y=700 - 10 * n, size=8) for n in range(60)]
    assert extract(pdf([Page(texts)], unnamed={"~": 0}), 300, 1000).unread_pages == 1
    assert calls <= 3 * 50 * 60


def test_comparing_beside_unknown_characters_stays_linear(monkeypatch: pytest.MonkeyPatch) -> None:
    """11.5: each figure of a quote is looked at once, also where every one is cut."""
    calls = 0
    real = offices._marked

    def counted(text: str, place: tuple[int, int, str]) -> bool:
        nonlocal calls
        calls += 1
        return real(text, place)

    monkeypatch.setattr(offices, "_marked", counted)
    text = "7\ufffd2 " * 5000 + "homes hit"
    assert not holds_figures(text, text, "They say 72 homes hit.", "72 homes hit", [])
    assert calls <= 2 * 5000 + 1
