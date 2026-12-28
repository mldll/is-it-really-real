"""Adversarial tests for task M11-07 (claims mode: an office's figure is compared as a number;
ADR-0039 section 1, EVIDENCE-RULES sections 7, 11.5 and 11.6, invariant I33).

The evidence-auditor's attacks: make a figure of an office's page support a claim's figure of
another value, through its marks, its zeros, the words around it, the page's address or the text
that `fetch.py` stores; take the tag from a true record through a harmless address; and make the
comparison slow. A passing test is an attack that held, a failing test one that reaches what the
rules forbid, a strict xfail one that only a stated limit can answer. Each docstring names the rule
it attacks. Every text is invented; no test opens a connection.
"""

import random
import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote as percent

import pytest
from irr_common import offices
from irr_common.offices import holds_figures, readings, same_figure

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


def shows(shown: str, claimed: str, url: str = OFFICE) -> bool:
    """Whether a page at `url` that says `shown` holds the figures of a text that says `claimed`."""
    page, said = f"In May {shown} of the total.", f"They say {claimed} in all."
    return holds_figures(page, f"In May {shown} of the", said, f"say {claimed} in all", [url])


def run_on(tmp_path: Path, capsys: Capsys, span: str) -> Run:
    """A claims run on a text that says `span`, with one `number` claim over it."""
    text = tmp_path / "said.txt"
    text.write_text(f"The post says {span} within a year.", encoding="utf-8")
    return Run(tmp_path, capsys, "--text", str(text), span=span)


# --- a mark directly before the digits -------------------------------------------------------


@pytest.mark.parametrize(
    ("shown", "claimed"),
    [
        ("11.5 percent (Table A-1).3 The number", "0.3 percent"),
        ("7.2 %.5 The index", "0.5 %"),
        ('7.2 percent, "a record".4 The index', "0.4 percent"),
        ("\u0930\u0941.5 more", "0.5 rupees"),  # Rs.5: its last letter is a vowel sign
    ],
    ids=["after-a-bracket", "after-a-percent-sign", "after-a-quote-mark", "after-a-vowel-sign"],
)
def test_the_full_stop_of_a_sentence_is_no_decimal_mark(shown: str, claimed: str) -> None:
    """I33 and 11.5 ("The figure"): a point belongs to the digits after it "unless a letter, a digit
    or another of these marks stands before it", so the full stop of a sentence that ends with a
    bracket, a percent sign or a quote mark makes 0.3 of the note mark 3. The page has no 0.3. New
    with M11-07: the digits-only comparison read 3 there, and "0.3" as 03."""
    assert not shows(shown, claimed)


def test_a_raised_note_mark_supports_no_decimal(tmp_path: Path, capsys: Capsys) -> None:
    """The same over a page as `fetch.py` stores it, to the verdict: a raised note mark is a digit
    in the visible text (11.5, "Its limits"), and `.<sup>3</sup>` after a bracket reads as 0.3."""
    run = run_on(tmp_path, capsys, "poverty in Riverton fell by 0.3 points")
    body = "Poverty in Riverton was 11.5 percent (Table A-1).<sup>3</sup> The number fell"
    run.quote(body=f"{RECORD} {body} too.", quote=body.replace("<sup>3</sup>", "3"))
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize(
    ("shown", "claimed"),
    [
        ("\u00b75 regions", "0.5 regions"),  # a bullet
        ("harbour ,5 regions", "0.5 regions"),  # a space on the wrong side of a comma
        ("7 ,2 per cent", "0.2 per cent"),  # a gap inside a number
        ("0.5 regions", "\u00b75 regions"),  # the same in the checked text
    ],
    ids=["bullet", "comma-after-a-space", "gap-in-a-number", "bullet-in-the-text"],
)
def test_a_bullet_or_a_stray_comma_is_no_decimal_mark(shown: str, claimed: str) -> None:
    """I33 and 11.5 ("The figure"). M11-07 lets every decimal mark stand before the digits, where
    its spec asks for the point only: a page's "\u00b75 regions" (5) then shows a claim's 0.5. The
    digits-only comparison gave no tag here."""
    assert not shows(shown, claimed)


@pytest.mark.parametrize("before", ["", "(", "(+", "-", "\u2212", "\u00b1", "<", "~"])
def test_a_point_after_a_gap_a_sign_or_a_bracket_is_a_decimal_mark(before: str) -> None:
    """11.5 ("The figure"), the other side: `.5` stays 0.5 and never 5 in the forms a table has."""
    assert shows(f"{before}.5 per cent", "0.5 per cent")
    assert not shows(f"{before}.5 per cent", "5 per cent")


# --- marks between digits --------------------------------------------------------------------


@pytest.mark.parametrize("mark", ".,\u00b7\u0387\u2024\ufe52\uff0e\uff0c\ufe50")
def test_every_form_of_a_decimal_mark_is_one(mark: str) -> None:
    """11.5 ("The figure") under NFKC: a look-alike that becomes a listed mark is that mark."""
    assert shows(f"7{mark}2 %", "7.2 %")
    for other in ("72 %", "7 %", "2 %", "0.2 %"):
        assert not shows(f"7{mark}2 %", other)


@pytest.mark.parametrize(
    "mark", " '\u2019\u2018\u201a\u201b\u2039\uff07\u00a0\u2003\u2007\u2009\u200a\u202f\u3000"
)
def test_a_group_mark_never_marks_decimals(mark: str) -> None:
    """11.5 ("a whole number"): a space or an apostrophe joins groups of three and nothing else."""
    assert shows(f"7{mark}200 people", "7,200 people")
    for shown, claimed in (("200", "200"), ("200", "7"), ("2", "72"), ("2", "7.2"), ("2", "2")):
        assert not shows(f"7{mark}{shown} people", f"{claimed} people")


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (11.5, 'Its limits'): a mark that the list lacks cuts a number in two; "
    "the same before M11-07",
)
@pytest.mark.parametrize(
    ("shown", "claimed"),
    [
        ("7\u00b4200 persons", "200 persons"),  # an acute accent typed as an apostrophe
        ("7`200 persons", "200 persons"),
        ("7\u2032200 persons", "200 persons"),
        ("7\u22c52 %", "2 %"),  # the dot operator
        ("7\u22192 %", "2 %"),  # the bullet operator
        ("\u0667\u066b\u0662 %", "2 %"),  # the Arabic decimal separator
        ("1.2e6 persons", "1.2 persons"),
    ],
    ids=["acute", "grave", "prime", "dot-operator", "bullet-operator", "arabic", "exponent"],
)
def test_an_unlisted_mark_cuts_no_number(shown: str, claimed: str) -> None:
    """11.5 condition (2) ("only whole ones count"): a mark that the list does not know splits one
    number into two figures, and each of them counts as whole."""
    assert not shows(shown, claimed)


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (11.5, 'Its limits'): a middle dot between two digits is a decimal mark, "
    "also between two numbers of a list",
)
@pytest.mark.parametrize(
    ("shown", "claimed"),
    [
        ("3\u00b74\ubd84\uae30", "3.4 %"),  # "3/4 quarter": the third quarter, in Korean
        ("1\u00b72\uc778 \uac00\uad6c", "1.2 %"),  # households of one and of two persons
    ],
    ids=["quarter", "one-and-two"],
)
def test_a_middle_dot_between_two_numbers_is_no_decimal_mark(shown: str, claimed: str) -> None:
    """I33: the page's figures are 3 and 4 (or 1 and 2). New with M11-07, which joins them; before,
    `3.4` was 34 and matched neither. The comma and the point had this limit already ("notes
    3,4")."""
    assert not shows(shown, claimed)


# --- the number itself -----------------------------------------------------------------------

WHOLE = re.compile(r"[1-9][0-9]{0,2}(?:([.,' ])[0-9]{3})(?:\1[0-9]{3})*")


def whole(text: str) -> Fraction | None:
    if re.fullmatch(r"0|[1-9][0-9]*", text) or WHOLE.fullmatch(text):
        return Fraction(int(re.sub(r"[^0-9]", "", text)))
    return None


def values(figure: str) -> set[tuple[Fraction, int]]:
    """The numbers of 11.5 ("The figure") with their decimals, written again without `readings`."""
    found = set()
    if (number := whole(figure)) is not None:
        found.add((number, 0))
    match = re.fullmatch(r"(.*?)([.,\u00b7])([0-9]+)", figure)
    if match and match[2] not in match[1]:
        before = whole(match[1]) if match[1] else Fraction(0)
        if before is not None:
            size = len(match[3])
            found.add((before + Fraction(int(match[3]), 10**size), size))
    return found


def random_figure(rng: random.Random, digits: str) -> str:
    """`digits` with random marks between them, now and then a point before them."""
    text = rng.choice(("", "", "", "."))
    for index, digit in enumerate(digits):
        text += rng.choice(("", "", ".", ",", " ", "'", "\u00b7")) * (index > 0) + digit
    return text


@pytest.mark.parametrize("seed", range(3))
def test_no_figure_shows_one_of_another_value(seed: int) -> None:
    """11.5 condition (1) over random figures of the same digits, the pairs the old comparison took
    for equal, some with zeros more: a page's figure shows a claim's only when both have a common
    reading and the page's has no fewer decimals, or when neither is a number and their digits are
    the same. Counted in fractions, so nothing rounds."""
    rng = random.Random(seed)
    same = 0
    for _ in range(20000):
        digits = "".join(rng.choices("0125", k=rng.randint(1, 7)))
        claimed = random_figure(rng, digits)
        shown = random_figure(rng, digits + "0" * rng.choice((0, 0, 1, 3)))
        ours, theirs = values(claimed), values(shown)
        assert {(Fraction(n), -int(n.as_tuple().exponent)) for n in readings(claimed)} == ours
        if not same_figure(claimed, shown):
            continue
        same += 1
        if ours or theirs:
            assert any(a == b and m <= n for a, m in ours for b, n in theirs), (claimed, shown)
        else:
            assert re.sub(r"[^0-9]", "", claimed) == re.sub(r"[^0-9]", "", shown)
    assert same > 1000


@pytest.mark.parametrize(
    ("shown", "claimed", "held"),
    [
        ("0", "0.0", False),
        ("0.0", "0", True),
        ("0.0", "0.00", False),
        ("0.05", "0.5", False),
        ("0.5", "0.05", False),
        ("0.50", "0.05", False),
        ("007", "7", False),
        ("0.7", "00.7", False),
        ("70", "7.0", False),
        ("7,200", "7.2", False),
        ("7.2", "7,200", False),
        ("7.2000", "7,200", False),
        ("1,234.5", "12,345", False),
        ("1.234.567", "1,234.567", False),  # 1234567 and 1234.567
        ("1" * 40, "1" * 39 + "2", False),  # longer than the precision of a Decimal
        ("0." + "0" * 40 + "1", "0." + "0" * 40 + "2", False),
        ("9" * 5000, "9" * 5000, True),  # and than `int` reads
        ("20.26", "2026.5", False),
        ("3.5.2026", "3.52026", False),
        ("7.2.", "7.2", True),
    ],
)
def test_zeros_and_long_numbers(shown: str, claimed: str, held: bool) -> None:
    """11.5 condition (1) at the edges."""
    assert shows(f"{shown} units", f"{claimed} units") is held


@pytest.mark.parametrize(
    ("page", "quote", "said", "span"),
    [
        ("up 7,2 % in May", "2 % in May", "up 2 % in May", "2 % in May"),
        ("up 7,2 % in May", "up 7", "up 7 percent", "up 7 percent"),
        ("up 7,2 % in May", "up 7,", "up 7 percent", "up 7 percent"),
        ("up 3\u00b77 % in May", "7 % in May", "up 7 % in May", "7 % in May"),
        ("up .5 % in May", "5 % in May", "up 5 % in May", "5 % in May"),
        ("up 7.5 % in May", ".5 % in May", "up 0.5 % in May", "0.5 % in May"),
        ("up 7,\n2 % in May", "up 7, 2 % in May", "up 7.2 % in May", "7.2 % in May"),
        ("up 7 % in May", "up 7 % in May", "up 7,2 % in May", "up 7"),
        ("up 2 % in May", "up 2 % in May", "up 7,2 % in May", "2 % in May"),
        ("up 5 % in May", "up 5 % in May", "up .5 % in May", "5 % in May"),
        ("up .5 % in May", "up .5 % in May", "up 7.5 % in May", ".5 % in May"),
    ],
)
def test_words_that_cut_a_number_at_its_mark(page: str, quote: str, said: str, span: str) -> None:
    """11.5 condition (2) at a decimal mark, for the quote and for the claim's span."""
    assert not holds_figures(page, quote, said, span, [])


@pytest.mark.parametrize(
    ("said", "held", "expected"),
    [
        ("1,234 people", "12,34 people", UNVERIFIED),
        ("7 percent", "3\u00b77 percent", UNVERIFIED),
        ("5 percent", ".5 percent", UNVERIFIED),
        ("67.0 percent", "67 percent", UNVERIFIED),
        ("7.2 percent", "7,200 percent", UNVERIFIED),
        ("67 percent", "67.0 percent", SUPPORTED),
        ("1.234.567,8 crowns", "1 234 567.80 crowns", SUPPORTED),
    ],
)
def test_the_verdict_follows_the_number(
    said: str, held: str, expected: tuple[str, str], tmp_path: Path, capsys: Capsys
) -> None:
    """I33 and 11.6, from the fetched page to the verdict."""
    run = run_on(tmp_path, capsys, f"the total in Riverton was {said}")
    quote = f"the total in Riverton was {held}"
    run.quote(body=f"{RECORD} In the same period {quote} by the register.", quote=quote)
    assert run.tags() == [BOTH if expected == SUPPORTED else ONE]
    assert outcome(run.verdict()) == expected


# --- the page's address ----------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(3))
def test_a_figure_that_the_address_put_on_the_page_never_counts(seed: int) -> None:
    """11.5 condition (3): a page that repeats its search word or parameter, however it is written,
    shows the requester's figure. Every pair that the comparison takes for the same number is tried
    (a plain year is the stated exception)."""
    rng = random.Random(seed)
    tried = 0
    while tried < 1500:
        digits = "".join(rng.choices("0125", k=rng.randint(1, 6)))
        claimed = random_figure(rng, digits)
        asked = random_figure(rng, digits + "0" * rng.choice((0, 1, 2)))
        if not same_figure(claimed, asked) or re.fullmatch(r"(19|20)[0-9]{2}", claimed):
            continue
        tried += 1
        url = f"{OFFICE}?{rng.choice(('q=', '', 'a=b;c='))}{percent(asked)}"
        assert not shows(f"{asked} units", f"{claimed} units", url), (claimed, asked)


@pytest.mark.parametrize(
    ("said", "query"),
    [
        ("67 percent", "q=67.0"),
        ("7.2 percent", "whole=7&rest=20"),
        ("0.5 percent", "q=.50"),
    ],
)
def test_a_search_page_that_repeats_a_decimal_gives_no_verdict(
    said: str, query: str, tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 condition (3) to the verdict, with spellings that only match since M11-07."""
    shown = {"67 percent": "67.0 percent", "7.2 percent": "7.20 percent"}.get(said, ".50 percent")
    run = run_on(tmp_path, capsys, f"the total in Riverton was {said}")
    quote = f"the total in Riverton was {shown}"
    run.quote(f"{OFFICE}?{query}", f"{RECORD} You asked: {quote} by the register.", quote)
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


ROUND_YEARS = [
    ("20.2 %", "from=2020"),
    ("2.02 %", "year=2020"),
    ("20.1 %", "startPeriod=2010&endPeriod=2026"),
    ("2.0 %", "startPeriod=2000&endPeriod=2026"),
]


@pytest.mark.parametrize(("said", "query"), ROUND_YEARS)
def test_a_year_in_the_address_takes_no_decimal_away(said: str, query: str) -> None:
    """11.5 condition (3): a plain year in an address picks the period and takes no decimal away.
    The zeros that M11-07 allows at a decimal's end are the last digit of 2020, so the period
    parameter of an office's table takes the tag from its true "20.2 %". The digits-only comparison
    kept it. No page that repeats 2020 shows 20.2: only zeros after a mark (`20.20`) can."""
    assert shows(said, said, f"{OFFICE}?{query}")


def test_a_table_from_2020_still_records_its_figure(tmp_path: Path, capsys: Capsys) -> None:
    """The same to the verdict."""
    run = run_on(tmp_path, capsys, "prices in Riverton rose by 20.2 percent")
    quote = "prices in Riverton rose by 20.2 percent"
    run.quote(f"{OFFICE}?from=2020", f"{RECORD} In the same period {quote} on average.", quote)
    assert run.tags() == [BOTH]
    assert outcome(run.verdict()) == SUPPORTED


@pytest.mark.parametrize(
    ("said", "query"),
    [
        ("7.2 %", "year=2026"),
        ("7.2 %", "page=7"),
        ("7.2 %", "id=1720"),
        ("7.2 %", "id=7201"),
        ("20.26 %", "from=2020"),
        ("1,200 people", "page=12"),
        ("67.5 %", "v=67"),
    ],
)
def test_a_harmless_address_takes_nothing(said: str, query: str) -> None:
    """11.5 condition (3), the other side: digits that only resemble the figure's."""
    assert shows(said, said, f"{OFFICE}?{query}")


# --- the mark before the digits, read by what stands before it (the change of 2026-12-28) -----


@pytest.mark.parametrize(
    ("shown", "claimed"),
    [
        ("4 100 \u20ac.3 The pay", "0.3 percent"),
        ("worth 7 billion US$.3 The pay", "0.3 percent"),
        ("people aged 65+.3 The pay", "0.3 percent"),
        ("for Fr. 5.\u2013.3 The pay", "0.3 percent"),
        ("Total . . . .3 percent", "0.3 percent"),
    ],
    ids=["currency", "dollar", "plus", "dash", "spaced-leaders"],
)
def test_a_sign_that_ends_a_sentence_opens_no_decimal(shown: str, claimed: str) -> None:
    """I33 and 11.5 ("The figure"): a point "can end a sentence before a note mark", also after a
    currency sign, a plus or a dash that belongs to the number or the word before it, so the note
    mark 3 of "4 100 \u20ac.3" is no 0.3. The last case is a row of leader points. New with M11-07:
    the digits-only comparison gave no tag."""
    assert not shows(shown, claimed)


def test_a_note_mark_after_a_currency_supports_no_decimal(tmp_path: Path, capsys: Capsys) -> None:
    """The same from the fetched page to the verdict."""
    run = run_on(tmp_path, capsys, "wages in Riverton fell by 0.3 percent")
    body = "Wages in Riverton were 4 100 \u20ac.<sup>3</sup> The number fell"
    run.quote(body=f"{RECORD} {body} too.", quote=body.replace("<sup>3</sup>", "3"))
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize(
    ("shown", "claimed"),
    [
        ("\u00b75 regions", ",5 percent"),  # a bullet and 5, for 0.5
        ("7 .5 percent", ",5 percent"),  # 7.5 torn apart, for 0.5
        ("7 .5 percent", "\u00b75 regions"),  # and for 5
        ("11.5 percent (Table A-1).5 The number", ",5 percent"),  # the note mark 5, for 0.5
    ],
    ids=["bullet", "torn", "torn-for-a-bullet", "note-mark"],
)
def test_two_figures_nobody_can_read_are_not_the_same(shown: str, claimed: str) -> None:
    """I33 and 11.5: a mark that may be a decimal mark, a bullet, a slip or a full stop makes the
    digits no number, "since nobody can tell", and all of them are kept as one mark, so each shows
    each other. A middle dot is no comma even under "written alike, a comma and a point being one
    mark" (`same_figure` tells them apart). The digits-only comparison gave the tag too."""
    assert not shows(shown, claimed)


@pytest.mark.parametrize("mark", [",2026", "\u00b72026", "(all),2026", "(all).2026", "7 .2026"])
def test_a_mark_before_a_year_does_not_let_it_count_alone(mark: str) -> None:
    """11.5 ("a year ... is never enough on its own"), whatever stands before it."""
    said = f"In {mark} estimate of all"
    assert not holds_figures(said, said, said, said.removeprefix("In 7 "), [])


@pytest.mark.parametrize("before", ["harbour ,", "\u00b7", "7.2 %.", "7 .", "up .", "$."])
def test_words_that_leave_out_the_mark_cut_the_figure(before: str) -> None:
    """11.5 condition (2): a quote or a span that starts at the digits, behind a mark that belongs
    to them, cuts the figure."""
    full, cut = f"In May {before}5 regions were hit", "5 regions were hit"
    assert not holds_figures(full, cut, cut, cut, [])
    assert not holds_figures(cut, cut, full, cut, [])
    assert holds_figures(cut, cut, cut, cut, [])


@pytest.mark.parametrize(
    ("claimed", "shown", "query"),
    [
        ("0.5", ".5", "q=.5"),
        ("0.2", ".2000", "q=.2000"),
        ("0.2", "0.2000", "q=0.2000"),
        ("0.202", ".2020", "a=1&q=.2020"),
        ("20.2", "20.20", "q=20.20"),
        ("20.2", "20.20", "q=020,20"),
        ("2,020", "2020.0", "q=2020.0"),
        ("0", "0.0", "q=0.0"),
        (",5", ",5", "q=,5"),
    ],
)
def test_an_address_with_zeros_still_takes_its_own_figure(
    claimed: str, shown: str, query: str
) -> None:
    """11.5 condition (3) near a plain year: digits that only make a year once their mark is dropped
    are the requester's figure."""
    assert not shows(f"{shown} units", f"{claimed} units", f"{OFFICE}?{query}")


@pytest.mark.parametrize(
    ("said", "query"),
    [
        ("0.2 %", "from=2000"),
        ("0.2 %", "startPeriod=2000&endPeriod=2026"),
        ("0.02 %", "year=2000"),
        ("20.0 %", "page=0&from=2000"),
        ("20.26 %", "year=2026"),
    ],
)
def test_a_year_in_the_address_takes_no_small_or_equal_decimal(said: str, query: str) -> None:
    """11.5 condition (3): a series from 2000 takes nothing from its true "0.2 %", whose digits the
    year holds with zeros more. The digits-only comparison kept that one. The last has just the
    year's digits and was withheld before (decided by the maintainer on 2026-12-28)."""
    assert shows(said, said, f"{OFFICE}?{query}")


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (11.5 condition (3)): a year and a number one space apart are one figure, "
    "so the address check looks for the joined digits only; the same before M11-07",
)
def test_a_requested_number_after_a_year_is_the_requesters() -> None:
    """11.5 condition (3): the page repeats the 72 it was asked for."""
    assert not shows("2026 72 persons", "2026 72 persons", f"{OFFICE}?q=72")


# --- signs before the mark, marks in the address (the change after the second audit) ----------


@pytest.mark.parametrize(
    "shown",
    ["5.2 billion \u20ac.3 The pay", "all sums in \u20ac.3 The pay", "in thousands of $.3 The pay"],
)
def test_a_currency_behind_a_word_opens_no_decimal(shown: str) -> None:
    """I33 and 11.5 ("The figure"): a currency sign after a gap can begin a number ("$.50") or end
    a sentence ("5.2 billion \u20ac."), so nobody can tell what the digits behind its point are, and
    the note mark 3 is no 0.3. New with M11-07: the digits-only comparison gave no tag."""
    assert not shows(shown, "0.3 percent")


def test_a_note_mark_after_billions_supports_no_decimal(tmp_path: Path, capsys: Capsys) -> None:
    """The same from the fetched page to the verdict."""
    run = run_on(tmp_path, capsys, "exports from Riverton fell by 0.3 percent")
    body = "Exports from Riverton were 5.2 billion \u20ac.<sup>3</sup> The number fell"
    run.quote(body=f"{RECORD} {body} too.", quote=body.replace("<sup>3</sup>", "3"))
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize("shown", ["-,5 %", "+,5 %", "\u00b1,5 %", "(-,5 %)", "\u2212\u00b75 %"])
def test_a_comma_behind_a_sign_does_not_begin_a_new_figure(shown: str) -> None:
    """I33 and 11.5: a comma or a middle dot "elsewhere ends what stands before it", but a sign
    where a number can begin ends nothing, so "-,5 %" is -0.5 (or nobody can tell) and shows no 5: a
    factor of ten. The digits-only comparison gave this tag too. `10\u20ac,5\u20ac` stays 5."""
    assert not shows(shown, "5 %")
    assert shows("10\u20ac,5\u20ac", "5\u20ac")


@pytest.mark.parametrize(
    ("claimed", "shown", "query"),
    [
        ("6.7", "6.7", "whole=6&rest=.7"),
        ("6.7", "6.70", "whole=6&rest=,70"),
        ("1,200.50", "1,200.50", "whole=1200&rest=.50"),
    ],
)
def test_a_decimal_part_with_its_mark_in_a_parameter_of_its_own(
    claimed: str, shown: str, query: str
) -> None:
    """11.5 condition (3) ("however it is spelled there ..., over two query parameters"): the zero
    that `_runs` puts before `.7` stands between the two parts, so `6` and `.7` no longer spell 6.7.
    The digits-only comparison withheld the first and the last."""
    assert not shows(f"{shown} units", f"{claimed} units", f"{OFFICE}?{query}")


@pytest.mark.parametrize(
    "address",
    [
        "x?q=6.70",
        "x?q=6%2C70",
        "x?q=%36%2E%37%30",
        "x?q=6-70",
        "x?q=6_70",
        "x?q=6+70",
        "x?q=6%C2%B770",
        "x?q=6%EF%BC%8C70",
        "x?q=6%D9%AB70",
        "x?q=6%E2%80%8B.70",
        "x?q=06,700",
        "x?whole=6&rest=70",
        "x#6.70",
        "x;v=6.70",
        "search/6.70",
        "search/6%2C70",
        "search/6/70",
    ],
)
def test_an_address_keeps_the_mark_of_a_decimal(address: str) -> None:
    """11.5 condition (3): however the address marks the decimals, its 6.70 is no office's record of
    6.7. A digits-only 670 is another number than the 6.7 of a page."""
    assert not shows("6.70 units", "6.7 units", f"https://www.ssb.no/en/{address}")
    assert shows("6.7 units", "6.7 units", "https://www.ssb.no/en/x?q=670")


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (11.5 condition (3)): a number that the page prints in another form than "
    "the address is not recognised; the same before M11-07",
)
@pytest.mark.parametrize(
    "query", ["q=6%252C7", "v1=6&v2=7"], ids=["encoded-twice", "digits-in-names"]
)
def test_a_decimal_that_the_address_holds_in_another_form(query: str) -> None:
    """11.5 condition (3): the page decodes the value once more, or joins two parameters whose names
    hold digits of their own."""
    assert not shows("6.7 units", "6.7 units", f"{OFFICE}?{query}")


# --- a plus, a wrapped line, a figure beside the requested one (the fourth audit) --------------


@pytest.mark.parametrize(
    "shown",
    ["les 65 ans et +.3 Le nombre", "people aged 65 and +.3 The number", "ages 65 or +.3 The rest"],
)
def test_a_plus_behind_a_word_opens_no_decimal(shown: str) -> None:
    """I33 and 11.5 ("The figure"): a plus after a space can stand behind a word ("65 ans et +"), as
    a currency sign can ("5.2 billion \u20ac"), so the point behind it can end the sentence before a
    note mark, and nobody can tell. New with M11-07: the digits-only comparison gave no tag."""
    assert not shows(shown, "0.3 percent")


def test_a_note_mark_after_a_plus_supports_no_decimal(tmp_path: Path, capsys: Capsys) -> None:
    """The same from the fetched page to the verdict."""
    run = run_on(tmp_path, capsys, "poverty in Riverton fell by 0.3 points")
    body = "Poverty in Riverton rose among people aged 65 and +.<sup>3</sup> The number fell"
    run.quote(body=f"{RECORD} {body} too.", quote=body.replace("<sup>3</sup>", "3"))
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize("wrapped", ["5.2 billion\n\u20ac.3 The pay", "aged 65 and\n+.3 The pay"])
def test_a_wrapped_line_opens_no_decimal(wrapped: str) -> None:
    """I33 and 11.5: the text of a PDF breaks where its lines do, so a sign can stand behind a word
    after a line break as after a space."""
    assert not shows(wrapped, "0.3 percent")


def test_a_note_mark_on_a_wrapped_line_of_a_pdf(tmp_path: Path, capsys: Capsys) -> None:
    """The same over a PDF that `fetch.py` reads, to the verdict."""
    run = run_on(tmp_path, capsys, "exports from Riverton fell by 0.3 percent")
    said = ["Exports from Riverton were 5.2 billion", "\u20ac.3 The number fell too."]
    lines = [RECORD[i : i + 90].strip() for i in range(0, len(RECORD), 90)]
    page = Page([line(t, y=700 - 16 * n, size=8) for n, t in enumerate([*lines, *said])])
    record, text = fetch_url(run.run, tmp_path, f"{OFFICE}.pdf", pdf([page]))
    run.fetches.append(record)
    words = "Exports from Riverton were 5.2 billion \u20ac.3 The number fell"
    ok(read_argv(run.run, text, words), capsys)
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize("other", ["670 people", "67.0 crowns"])
def test_another_figure_of_the_span_does_not_hide_a_requested_one(other: str) -> None:
    """11.5 condition (3): a page's 6.70 for a span's 6.7 is looked for with further zeros, since
    its digits are not the span's. They are compared with the digits of every figure of the span, so
    a 670 beside the 6.7 hides the 6.700 of the address. The digits-only comparison gave no tag."""
    page, said = f"6.70 percent and {other}", f"6.7 percent and {other}"
    assert not shows(page.replace(other, "85 homes"), said.replace(other, "85 homes"),
                     f"{OFFICE}?q=6.700")  # fmt: skip
    assert not shows(page, said, f"{OFFICE}?q=6.700")


def test_a_figure_beside_one_of_other_digits_is_looked_for_with_further_zeros() -> None:
    """11.5 condition (3): a match that the digits-only comparison did not give is no more open to
    an address than the zeros at a decimal's end allow, whichever figure of the span they are of."""
    page, said = "5.00 percent and 6.26 crowns", "5.0 percent and 6.26 crowns"
    assert shows(page, said)
    assert not shows(page, said, f"{OFFICE}?q=6.260")
    assert shows(said, said, f"{OFFICE}?q=6.260")  # as before M11-07


@pytest.mark.parametrize(
    ("said", "query"), [("3\u00b77 and 5", "q=3.70"), ("20.26 percent", "q=20.260")]
)
def test_figures_written_alike_that_did_not_match_before(said: str, query: str) -> None:
    """11.5 condition (3): the digits-only comparison read 3 and 7 in 3\u00b77, a year in 20.26."""
    assert shows(said, said)
    assert not shows(said, said, f"{OFFICE}?{query}")


def test_a_figure_that_can_be_either_is_looked_for_as_the_whole_number() -> None:
    """11.5 condition (3): 6.260 is compared as 6260, so an address takes it by those digits only,
    also beside a figure of other digits. No page that repeats 6.2600 prints 6.260."""
    page, said = "5.00 percent and 6.260 crowns", "5.0 percent and 6.260 crowns"
    for query in ("q=6.260", "q=6260", "whole=6&rest=.260"):
        assert not shows(page, said, f"{OFFICE}?{query}")
    assert shows(page, said, f"{OFFICE}?q=6.2600")


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (11.5, 'Its limits'): a dash or a mathematical sign that stands for "
    "itself at the end of a sentence, before a note mark; no tag before M11-07",
)
@pytest.mark.parametrize("sign", ["\u2013", "~", "\u00d7"])
def test_a_sign_that_stands_for_itself(sign: str) -> None:
    """I33 and 11.5 ("The figure"): behind a gap the point after such a sign is a decimal mark."""
    assert not shows(f"small cells are marked {sign}.3 The pay", "0.3 percent")


def test_a_zero_before_the_digits_marks_a_decimal() -> None:
    """11.5 condition (3): 0-500 spells 0.500, and nobody can tell a zero of its own from one of
    another parameter."""
    assert shows(".50 percent", "0.5 percent", f"{OFFICE}?limit=500")
    assert not shows(".50 percent", "0.5 percent", f"{OFFICE}?q=0-500")
    assert not shows("20.26 percent", "20.26 percent", f"{OFFICE}?page=0&year=2026")


@pytest.mark.parametrize("shown", ["7 -,5 %", "1,2 -,5 %", "7 \u2212\u00b75 %"])
def test_a_negative_decimal_in_a_row_is_no_whole_number(shown: str) -> None:
    """I33: the row holds -0.5, not 5. The digits-only comparison gave this tag too. With a point
    the same row shows nothing (`7 -.5`)."""
    assert not shows(shown, "5 %")


def test_a_middle_dot_of_the_page_is_looked_for_with_further_zeros() -> None:
    """11.5 condition (3): 3\u00b77 shows a 3.7 only since M11-07, as 6.70 shows 6.7. Before, it was
    two figures, and the address held the 3."""
    for said in ("3.7 units", "3,7 units", "3\u00b77 units"):
        assert shows("3\u00b77 units", said, f"{OFFICE}?q=37000")
        assert not shows("3\u00b77 units", said, f"{OFFICE}?q=3.70")
        assert not shows("3.7 units", "3\u00b77 units", f"{OFFICE}?q=3.70")


@pytest.mark.parametrize("shown", ["The fee fell. \u20ac,5 is due", "Fees etc. $\u00b75 is due"])
def test_a_comma_behind_a_currency_sign_after_a_full_stop_is_unreadable(shown: str) -> None:
    """I33 and 11.5 ("The figure"): the sign stands after a gap and behind no number, so the comma
    can be a decimal mark and nobody can tell, as in the middle of a sentence. The digits-only
    comparison gave this tag too."""
    assert not shows(shown.replace(". ", " "), "5 euros")
    assert not shows(shown, "5 euros")
    assert shows("10 \u20ac,5 \u20ac", "5 \u20ac")


def test_a_comma_behind_a_currency_sign_supports_no_whole_number(
    tmp_path: Path, capsys: Capsys
) -> None:
    """The same from the fetched page to the verdict."""
    run = run_on(tmp_path, capsys, "the fee in Riverton is 5 euros")
    said = "The fee in Riverton fell in May. \u20ac,5 is due"
    run.quote(body=f"{RECORD} {said} now.", quote=said)
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


# --- time ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("figures", "places"), [(2000, 1), (1, 150)], ids=["many-figures", "many-places"]
)
def test_every_figure_is_read_a_few_times_only(
    figures: int, places: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The spec of M11-07 ("the time to compare stays linear in the number of figures of the quote
    and the span"). Counted, not timed. Where the quoted words and the claim's words stand many
    times, every place of one is compared with every place of the other, and the figure is read
    again for each pair: 1,000 places against 1,000 took 4.4 s, and 0.1 s with the digits-only
    comparison."""
    calls = 0

    def counted(figure: str) -> tuple[Decimal, ...]:
        nonlocal calls
        calls += 1
        return readings(figure)

    monkeypatch.setattr(offices, "readings", counted)
    page, said = ("8.5; " * figures + "homes hit. "), ("7.5; " * figures + "homes hit. ")
    assert not holds_figures(page * places, page, said * places, said, [])
    assert calls <= 10 * 2 * figures * places
