"""Tests for the statistics-office list, its lookup and the figures of a text (tasks M11-01 and
M11-07; ADR-0039 section 1, EVIDENCE-RULES 11.5), by acceptance criterion. The tag and the rule are
in `tests/test_board_claims_offices.py`."""

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from irr_common import offices
from irr_common.offices import (
    OFFICES_PATH,
    OfficeList,
    holds_figures,
    office_for,
    readings,
    same_figure,
)
from pydantic import ValidationError

EU_OECD_EFTA = {
    *("AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU", "IE"),
    *("IT", "LT", "LU", "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK"),  # EU
    *("CH", "IS", "LI", "NO"),  # EFTA
    *("AU", "CA", "CL", "CO", "CR", "GB", "IL", "JP", "KR", "MX", "NZ", "TR", "US"),  # other OECD
}


def table() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(OFFICES_PATH.read_text(encoding="utf-8"))
    return data


# --- the list --------------------------------------------------------------------------------


def test_the_list_holds_the_offices_of_the_fixed_membership() -> None:
    listed = OfficeList.model_validate(table())
    assert {o.state for o in listed.offices} == EU_OECD_EFTA | {"EU"}
    many = [o.state for o in listed.offices if o.state != "US"]
    assert len(many) == len(set(many))
    assert {o.name for o in listed.offices if o.state == "US"} == {
        "Bureau of Economic Analysis",
        "Bureau of Labor Statistics",
        "Census Bureau",
    }


def test_every_listed_address_is_found_and_only_shared_hosts_have_a_path() -> None:
    listed = OfficeList.model_validate(table())
    for office in listed.offices:
        for site in office.sites:
            assert office_for(f"https://{site.host}{site.path or ''}") == office
    paths = {s.host for o in listed.offices for s in o.sites if s.path is not None}
    assert paths == {"ec.europa.eu", "www.llv.li"}


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["offices"].reverse(),
        lambda d: d["offices"].append(d["offices"][-1]),
        lambda d: d["offices"][0]["sites"].append({"host": "destatis.de"}),  # twice
        lambda d: d["offices"][0]["sites"].append({"host": "Example.org"}),
        lambda d: d["offices"][0]["sites"].append({"host": "gov.uk"}),  # a public suffix
        lambda d: d["offices"][0]["sites"].append({"host": "www.example.org"}),
        lambda d: d["offices"][0]["sites"].append({"host": "example.org", "path": "/"}),
        lambda d: d["offices"][0]["sites"].append({"host": "example.org", "path": "/a/"}),
        lambda d: d["offices"][0]["sites"].append({"host": "example.org", "path": "/a/../b"}),
        lambda d: d["offices"][0].update(sites=[]),
        lambda d: d["offices"][0].update(state="Austria"),
        lambda d: d.pop("source"),
        lambda d: d.update(schema="irr.statistics-offices/2"),
    ],
)
def test_a_malformed_list_is_refused(change: Any) -> None:
    data = table()
    change(data)
    with pytest.raises(ValidationError):
        OfficeList.model_validate(data)


def test_a_broken_list_stops_the_skill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "statistics-offices.json"
    path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(offices, "OFFICES_PATH", path)
    offices._entries.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="broken skill install"):
            office_for("https://www.destatis.de/")
    finally:
        monkeypatch.undo()
        offices._entries.cache_clear()


# --- AC5: the lookup -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "state"),
    [
        # a registrable domain lists every host under it
        ("https://destatis.de/", "DE"),
        ("https://www.destatis.de/EN/Press/2026/05/x.html", "DE"),
        ("http://www-genesis.destatis.de/datenbank/online?q=1#top", "DE"),
        # an exact host, with or without www.
        ("https://dzs.gov.hr/news", "HR"),
        ("https://www.dzs.gov.hr/news", "HR"),
        ("https://bfs.admin.ch/x", "CH"),
        ("https://www.bfs.admin.ch/x", "CH"),
        # a path
        ("https://ec.europa.eu/eurostat", "EU"),
        ("https://ec.europa.eu/eurostat/", "EU"),
        ("https://ec.europa.eu/eurostat/web/x?a=../b", "EU"),
        ("https://www.llv.li/de/landesverwaltung/amt-fuer-statistik/x", "LI"),
        # upper case, a trailing dot, user info, a port
        ("HTTPS://WWW.DESTATIS.DE/X", "DE"),
        ("https://www.destatis.de./x", "DE"),
        ("https://user:pw@www.destatis.de/x", "DE"),
        ("https://www.destatis.de:443/x", "DE"),
    ],
)
def test_ac5_a_listed_page(url: str, state: str) -> None:
    found = office_for(url)
    assert found is not None
    assert found.state == state


@pytest.mark.parametrize(
    "url",
    [
        # neighbours of an exact host
        "https://gov.hr/",
        "https://vlada.gov.hr/",
        "https://web.dzs.gov.hr/",
        "https://www.admin.ch/",
        "https://statistics.sk/",
        # other names
        "https://destatis.de.example.org/",
        "https://notdestatis.de/",
        "https://destatis.com/",
        "https://example.org/www.destatis.de/",
        # outside the path
        "https://ec.europa.eu/eurostatistics",
        "https://ec.europa.eu/",
        "https://ec.europa.eu/commission/eurostat",
        "https://ec.europa.eu/EUROSTAT/x",
        "https://ec.europa.eu/%65urostat/x",
        "https://webgate.ec.europa.eu/eurostat",
        "https://www.llv.li/de/landesverwaltung/amt-fuer-kultur",
        "https://service.llv.li/de/landesverwaltung/amt-fuer-statistik",
        # user info that spells a listed host
        "https://www.destatis.de@example.org/",
        "https://example.org\\@www.destatis.de/",
        "https://ec.europa.eu\\eurostat",
        # look-alikes: a sharp s, its A-label, another alphabet
        "https://de\u00dftatis.de/",
        "https://in\u00dfe.ro/",  # insse.ro under IDNA 2003
        "https://xn--ine-hoa.ro/",
        "https://\u0455tat.si/",
        # a path that can lead out of itself
        "https://ec.europa.eu/eurostat/../budget",
        "https://ec.europa.eu/eurostat/./x",
        "https://ec.europa.eu/eurostat/..;a=1/budget",
        "https://ec.europa.eu/eurostat/%2e%2e/budget",
        "https://ec.europa.eu/eurostat%2f..%2fbudget",
        "https://ec.europa.eu/eurostat/x%2Fy",
        "https://ec.europa.eu/eurostat/x%252fy",
        "https://ec.europa.eu/eurostat/x%5cy",
        "https://www.destatis.de/a/../b",
        # copies
        "https://web.archive.org/web/20260503000000/https://www.destatis.de/x",
        "https://www-destatis-de.translate.goog/x",
        # not a web address
        "ftp://www.destatis.de/x",
        "www.destatis.de/x",
        "//www.destatis.de/x",
        "https://",
        "https://[::1",
        "",
        None,
        7,
    ],
)
def test_ac5_another_page(url: object) -> None:
    assert office_for(url) is None


# --- the figures (M11-01 AC6, M11-07) --------------------------------------------------------

ARABIC_INDIC = {ord(str(n)): 0x0660 + n for n in range(10)}
FULL_WIDTH = {ord(str(n)): 0xFF10 + n for n in range(10)}


@pytest.mark.parametrize("digits", [{}, ARABIC_INDIC, FULL_WIDTH])
@pytest.mark.parametrize(
    ("figure", "numbers"),
    [
        ("72", ["72"]),
        ("7,2", ["7.2"]),
        ("7.2", ["7.2"]),
        ("7\u00b72", ["7.2"]),
        ("67.0", ["67"]),
        (".5", ["0.5"]),
        (",5", []),  # 0.5 or the comma of a list: nobody can tell
        ("\u00b75", []),
        ("0.5", ["0.5"]),
        ("0", ["0"]),
        ("389,200", ["389200", "389.2"]),
        ("389.200", ["389200", "389.2"]),
        ("389\u00b7200", ["389.2"]),  # a middle dot marks decimals only
        ("389 200", ["389200"]),
        ("389'200", ["389200"]),
        ("389\u2019200", ["389200"]),
        ("389\u00a0200", ["389200"]),
        ("389\u2009200", ["389200"]),
        ("389\u202f200", ["389200"]),
        ("389200", ["389200"]),
        ("7 300\u00a0000", ["7300000"]),  # the spaces are one kind
        ("1'234\u2019567", ["1234567"]),  # and so are the apostrophes
        ("1,234,567.89", ["1234567.89"]),
        ("1.234.567,89", ["1234567.89"]),
        ("1 234 567,89", ["1234567.89"]),
        ("1,234.567", ["1234.567"]),
        ("1234,567", ["1234.567"]),
        ("1,234,567", ["1234567"]),
        ("12,34", ["12.34"]),
        ("0,123", ["0.123"]),  # a zero starts no group
        ("3.5.2026", []),
        ("2026 389,200", []),
        ("2026 7,2", []),
        ("1,200 000", []),
        ("1,234,567,89", []),
        ("12,34,567", []),
        ("1234 567", []),
        ("007", []),
        ("01.5", []),
        ("0 123", []),
    ],
)
def test_the_numbers_a_figure_can_stand_for(
    figure: str, numbers: list[str], digits: dict[int, int]
) -> None:
    assert sorted(readings(figure.translate(digits))) == sorted(map(Decimal, numbers))


ONE_WAY = [("67", "67.0"), ("7.2", "7.20"), ("1,200", "1,200.00"), ("67", "67\u00b70")]
BOTH_WAYS = [
    ("7.2", "7,2"),
    ("0.5", ".5"),
    ("3.7", "3\u00b77"),
    ("389.200", "389,200"),
    ("389 200", "389,200"),
    ("389'200", "389200"),
    ("1.234.567,89", "1,234,567.89"),
    ("1,234", "1.234"),  # the stated limit: thousands or decimals
    ("1.234", "1234"),
    ("3.5.2026", "3.5.2026"),  # no number: written alike
    ("2026 389,200", "2026 389.200"),
]
OTHERS = [
    ("72", "7,2"),
    ("25", "2.5"),
    ("67", "6.7"),
    ("1,234", "12,34"),
    ("5", ".5"),
    ("5", ",5"),
    ("5", "\u00b75"),
    ("0.5", ",5"),
    ("0.5", "\u00b75"),
    ("7", "3\u00b77"),
    ("37", "3\u00b77"),
    ("7.2", "7,200"),  # a figure that can be either is compared as the whole number
    ("7.2", "7.200"),
    ("1,200", "1.2000"),
    ("2026 72", "2026 7,2"),
    ("5.6 7", "5 6.7"),
    ("3.5.2026", "35.2026"),
    ("352026", "3.5.2026"),
    ("7", "007"),
    ("389,200", "389.201"),
]


@pytest.mark.parametrize(
    ("claimed", "shown", "same"),
    [
        *((a, b, True) for a, b in ONE_WAY),
        *((b, a, False) for a, b in ONE_WAY),  # the page may have rounded
        *((a, b, True) for a, b in BOTH_WAYS),
        *((b, a, True) for a, b in BOTH_WAYS),
        *((a, b, False) for a, b in OTHERS),
        *((b, a, False) for a, b in OTHERS),
    ],
)
def test_a_figure_shows_another_as_a_number(claimed: str, shown: str, same: bool) -> None:
    """Decided by the maintainer on 2026-12-27 and 28 (EVIDENCE-RULES 11.5)."""
    assert same_figure(claimed, shown) is same
    page, said = f"In all {shown} per cent, by the register.", f"They say {claimed} per cent."
    span = f"say {claimed} per cent"
    assert holds_figures(page, f"all {shown} per cent", said, span, []) is same


@pytest.mark.parametrize(
    ("page", "span", "held"),
    [
        ("from 12 to 15", "12 or 15", True),
        ("12, 15 and 18", "12, 15 and 18", True),  # two separators end a figure
        ("12, 15 and 18", "1215 and 18", False),
        ("a total of 85.", "85 homes", True),
        ("in 1899", "in 1899", True),
        ("in 1900", "in 1900", False),  # years alone
        ("in 2026", "in 2026", False),
        ("in 2099", "in 2099", False),
        ("in 2100", "in 2100", True),
        ("2,026 people", "2,026 people", False),  # read as a year
        ("1.950 people", "1.950 people", False),
        ("20.26 per cent", "20.26 per cent", True),
        ("2026.5 points", "2026.5 points", True),
        ("20260 people", "20260 people", True),
        ("two million", "two million", False),
        ("x\u00b2 and \u00bd", "x\u00b2 and \u00bd", False),  # no decimal digits
        ("rate of .5 here", "rate of 5 here", False),
        ("see No.5 here", "see 5 here", True),  # the point belongs to the word
        ("see ..5 here", "see 5 here", True),
        ("rate (.5) here", "rate 0.5 here", True),
        ("rate of 3\u00b77 here", "rate of 3 here", False),
        ("rate (,5) here", "rate 5 here", False),
        ("rate ($.5) here", "rate 0.5 here", True),
        ("rate\n$.5 here", "rate 0.5 here", False),  # a line of a PDF can end before the sign
        ("rate +.5 here", "rate 0.5 here", False),  # or a note mark: "aged 65 and +.5"
        ("rate $.5 here", "rate 0.5 here", False),  # or a note mark: "in thousands of $.5"
        ("rate -.5 here", "rate 0.5 here", True),
        ("4 100 \u20ac.5 Here", "0.5 Here", False),  # a note mark again
        ("10\u20ac,5\u20ac here", "5\u20ac here", True),
        ("rate ,5 here", "rate ,5 here", False),  # nobody can tell, even written alike
        ("rate ,5 or 72 here", "rate ,5 or 72 here", False),
        ("11.5 % (Table 1).3 The", "3 The", False),  # a note mark after a full stop
        ("11.5 % (Table 1).3 The", "0.3 The", False),
        ("7 .2 per cent", "0.2 per cent", False),  # a number torn apart
        ("in 2026\n.5 per cent", "0.5 per cent", True),  # the next cell of a table
        ("10 \u20ac,5 \u20ac here", "5 \u20ac here", True),
        ("rate \u20ac,5 here", "rate 5 here", False),
        ("a fee. \u20ac,5 here", "5 here", False),
        ("etc. $\u00b75 here", "5 here", False),
        ("10%,5% and 2%", "10%, 5% and 2%", True),  # a comma of the list, without its space
        ("10%,5% and 2%", "a rate of 0.5%", False),
        ("3.6\uff05\uff0c2019", "3.6% in 2019", True),  # full-width, as in Japanese
        ("(women),2026 estimate", "women, 2026 estimate", False),  # a year alone
        ("women ,2026 estimate", "women ,2026 estimate", False),
        ("(women).2026 estimate", "(women).2026 estimate", False),
        ("\u0663\u0668\u0669\u066c\u0662\u0660\u0660", "389,200", False),  # another mark
        ("\u0663\u0668\u0669,\u0662\u0660\u0660 people", "389,200 people", True),
        ("389,200 people", "\uff13\uff18\uff19\uff12\uff10\uff10 people", True),
    ],
)
def test_which_figures_a_text_holds(page: str, span: str, held: bool) -> None:
    assert holds_figures(page, page, span, span, []) is held


PAGE = "Registered: 1,200 persons and 85 homes in 2026.\nRegion 1\n200 persons\nTotal: 7 300 000"


@pytest.mark.parametrize(
    ("quote", "span", "held"),
    [
        ("1,200 persons and 85 homes", "1200 people", True),
        ("1,200 persons and 85 homes", "85 homes and 1.200 people", True),
        ("1,200 persons and", "1,200 people, 85 homes", False),  # every figure
        ("85 homes in 2026", "85 homes in 2026", True),
        ("85 homes in 2026", "85 homes in 2025", False),  # every figure, a year too
        ("1,200 persons and 85 homes", "85 homes in 2026", False),
        ("homes in 2026.", "homes in 2026", False),  # a year alone is not enough
        ("Region 1 200 persons", "1,200 people", False),  # two lines are two figures
        ("Region 1 200 persons", "200 people", True),
        ("300 000", "300,000 people", False),  # cut on the left
        ("Total: 7 300", "7,300 people", False),  # cut on the right
        ("Total: 7 300 000", "7.3 million", False),  # other digits
        ("9,999 persons", "9,999 people", False),  # not on the page
    ],
)
def test_figures_are_read_where_the_quote_stands(quote: str, span: str, held: bool) -> None:
    """The three conditions decided by the maintainer on 2026-12-26 (EVIDENCE-RULES 11.5)."""
    assert holds_figures(PAGE, quote, f"They say: {span}.", span, []) is held


def test_a_span_that_cuts_a_number_has_no_record() -> None:
    page, text = "In all 200 persons.", "They say 1,200 people left."
    assert not holds_figures(page, "200 persons", text, "200 people left", [])
    twice = f"{text} Later 200 people left."  # the words stand there whole too
    assert holds_figures(page, "200 persons", twice, "200 people left", [])


@pytest.mark.parametrize("gap", ["", " ", "\u00a0", "\u2009"])
def test_a_fraction_beside_a_number_makes_it_another(gap: str) -> None:
    said = "The rate was 3 per cent"
    quote = f"The rate was 3{gap}\u00bd per cent"
    assert not holds_figures(f"{quote} of all.", quote, said, said, [])


@pytest.mark.parametrize(
    ("page", "claimed", "held"),
    [
        ("7\ufffd2 %", "2 %", False),
        ("7\ufffd2 %", "7 %", False),
        ("7\ufffd2 %", "72 %", False),
        ("7\ufffd2 %", "7,2 %", False),
        ("\ufffd5 %", "5 %", False),  # an unnamed minus, perhaps
        ("5\ufffd", "5 %", False),
        ("5 \ufffd", "5 %", False),  # as a fraction behind a space
        ("7,2 % \ufffd", "7,2 %", True),
        ("7,2 %, \ufffd", "7,2 %", True),
        ("\ufffd: 7,2 %", "7,2 %", True),
        ("85, \ufffd", "85 homes", True),  # a comma and a space: a list
        ("\ufffd 7,2 %", "7,2 %", False),  # behind one separator, perhaps a digit of the number
        ("\ufffd\u00a0200", "200 people", False),
        ("\ufffd,200", "200 people", False),
        ("\ufffd'200", "200 people", False),
        ("7.\ufffd %", "7 %", False),
        ("7\u00b7\ufffd %", "7 %", False),
        ("200 \ufffd", "200 people", False),
        ("\ufffd\n200", "200 people", True),  # a line break joins no digits
        ("7\ufffd2 % and 85 homes", "85 homes", True),
    ],
)
def test_m11_10_ac6_a_figure_beside_an_unknown_letter_is_not_whole(
    page: str, claimed: str, held: bool
) -> None:
    said, quote = f"They say {claimed} in all.", f"It was {page} in May"
    assert holds_figures(f"{quote}.", quote, said, f"say {claimed} in all", []) is held


def test_m11_10_the_figures_of_a_span_beside_an_unknown_letter_are_not_whole() -> None:
    said = "They say 7\ufffd2 % in all"
    assert not holds_figures("It was 7 or 2 % in May.", "It was 7 or 2 % in May", said, said, [])


@pytest.mark.parametrize("gap", ["\n", "\r\n", "\t", "  ", " \n ", "\u2028", "\u00a0\u00a0"])
def test_a_wider_gap_joins_no_digits(gap: str) -> None:
    page = f"Region 1{gap}200 persons"
    assert not holds_figures(page, "Region 1 200 persons", "1,200 people", "1,200 people", [])


@pytest.mark.parametrize(
    ("url", "held"),
    [
        ("https://www.ssb.no/en/x", True),
        ("https://www.ssb.no/en/table/1200", True),  # a path that is no search route: stated gap
        ("https://www.ssb.no/en/x?year=2026&page=12", True),
        ("https://www.ssb.no/en/x?year=1200", False),
        ("https://www.ssb.no/en/x?q=1200", False),
        ("https://www.ssb.no/en/x?q=1%2C200+people", False),
        ("https://www.ssb.no/en/x?amount=1200.00", False),
        ("https://www.ssb.no/en/x?1200", False),
        ("https://www.ssb.no/en/x?1200=a", False),
        ("https://www.ssb.no/en/x#1200", False),
        ("https://www.ssb.no/en/x;n=1200", False),
        ("https://www.ssb.no/en/search/1200", False),
        ("https://www.ssb.no/en/search/1+200", False),
        ("https://www.ssb.no/en/x?id=91200&n=12001", True),  # inside a longer number
        ("https://www.ssb.no/en/x?key=REDACTED", False),  # nobody can tell what it held
    ],
)
def test_a_figure_of_the_request_does_not_count(url: str, held: bool) -> None:
    text = "1,200 people"
    assert holds_figures(PAGE, "1,200 persons", text, text, ["https://ssb.no/", url]) is held


@pytest.mark.parametrize(
    ("number", "url", "held"),
    [
        ("2026", "https://www.ssb.no/en/x?year=2026", True),  # it picks the period
        ("1950", "https://www.ssb.no/en/x?q=1950", True),  # the stated gap
        ("1,950", "https://www.ssb.no/en/x?q=1950", False),
        ("1 950", "https://www.ssb.no/en/x?q=1,950", False),
        ("1,950", "https://www.ssb.no/en/x?q=1951", True),
    ],
)
def test_a_plain_year_of_the_address_blocks_nothing(number: str, url: str, held: bool) -> None:
    """Decided by the maintainer on 2026-12-26 (EVIDENCE-RULES 11.5)."""
    said = f"85 homes and {number} people"
    page = f"In all {said} were hit."
    assert holds_figures(page, said, said, said, [url]) is held


@pytest.mark.parametrize(
    ("figure", "word", "held"),
    [
        ("67.0", "67", False),
        ("67.0", "67.0", False),
        ("67.0", "670", False),  # the address is read by its digits
        ("6.7", "6.7", False),
        ("6.7", "6,70", True),  # a page that repeats it prints 6.70: the test below
        ("6.7", "670", True),
        ("0.1", "100", True),
        ("0.2", "2000", True),
        ("0.2", ".2000", True),
        ("0.2026", "0-2026", False),
        ("20.26", "2026", True),  # a year
        ("20.2", "2020", True),
        ("20.26", "20.26", False),
        ("6.7", "671", True),
        ("0.0", "0", False),
        ("0.0", "5", True),
        ("0", "+".join(["5", "0"]), False),
        ("1,200", "+".join(["0"] * 5000 + ["1200"]), False),  # linear in the address
        ("67", "6.7", False),
        ("0.5", "0.5", False),
        (".5", "0.5", False),
        ("67.0", "6", True),
        ("1,200", "12", True),  # its zeros are no decimals
        ("1,200", "1200", False),
        ("1,200", "1.2", True),
    ],
)
def test_a_decimal_of_the_request_does_not_count(figure: str, word: str, held: bool) -> None:
    said = f"In all {figure} per cent"
    url = f"https://www.ssb.no/en/x?q={word}"
    assert holds_figures(f"{said} of them.", said, said, said, [url]) is held


@pytest.mark.parametrize(
    ("shown", "query", "held"),
    [
        ("1.20", "q=1.20", False),
        ("1.20", "q=1,20", False),
        ("1.20", "q=01.200", False),  # with further zeros, since the text writes other digits
        ("1.20", "q=1200", True),
        ("1.2", "q=1.200", True),  # the digits of the text: as before 2026-12-27
        ("1.200", "q=1.2", True),  # 1200, not 1.2
        ("1.20", "page=1&size=20", False),  # nobody can tell it from the line above
        ("1.2", "page=1&size=20", True),
        ("1.2", "q=1.20", True),
        ("1.20", "year=2026&page=0", True),
    ],
)
def test_the_figure_the_page_prints_is_looked_for_in_its_address(
    shown: str, query: str, held: bool
) -> None:
    """Decided by the maintainer on 2026-12-28: a page that repeats its search shows no record."""
    claimed = "1,200" if shown == "1.200" else "1.2"
    page, said = f"In all {shown} per cent of them.", f"In all {claimed} per cent"
    url = f"https://www.ssb.no/en/x?{query}"
    assert holds_figures(page, f"In all {shown} per cent", said, said, [url]) is held


def test_a_point_behind_a_sign_on_a_letter_is_no_decimal_mark() -> None:
    page = "In all \u0930\u0941.5 more"  # Rs.5: its last letter is a vowel sign
    assert holds_figures(page, page, "They say 5 more", "say 5 more", [])
