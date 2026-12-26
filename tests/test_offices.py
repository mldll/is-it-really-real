"""Tests for the statistics-office list, its lookup and the figures of a text (task M11-01; ADR-0039
section 1, EVIDENCE-RULES 11.5), by acceptance criterion. The tag and the rule are in
`tests/test_board_claims_offices.py`."""

import json
from pathlib import Path
from typing import Any

import pytest
from irr_common import offices
from irr_common.offices import OFFICES_PATH, OfficeList, figures, holds_figures, office_for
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


# --- AC6: the figures ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("rose by 3.7 %", {"37"}),
        ("rose by 3,7 %", {"37"}),
        ("389,200 people", {"389200"}),
        ("389.200 people", {"389200"}),
        ("389 200 people", {"389200"}),
        ("389'200 people", {"389200"}),
        ("389\u2019200 people", {"389200"}),
        ("389\u00a0200 people", {"389200"}),
        ("389\u2009200 people", {"389200"}),
        ("389\u202f200 people", {"389200"}),
        ("1,234,567.89", {"123456789"}),
        ("\u0663\u0668\u0669\u0662\u0660\u0660 people", {"389200"}),  # Arabic-Indic digits
        ("\uff13\uff17 per cent", {"37"}),  # full-width digits
        ("from 12 to 15", {"12", "15"}),
        ("12, 15 and 18", {"12", "15", "18"}),  # two separators end a figure
        ("85.", {"85"}),
        ("in 2026", set()),
        ("from 1900 to 2099", set()),
        ("1899 and 2100", {"1899", "2100"}),
        ("2,026 people", set()),  # read as a year
        ("20260 people", {"20260"}),
        ("two million", set()),
        ("x\u00b2 and \u00bd", set()),  # no decimal digits
        ("", set()),
    ],
)
def test_ac6_figures(text: str, found: set[str]) -> None:
    assert figures(text) == found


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


def test_ac6_the_same_digits_are_the_same_figure_by_design() -> None:
    assert figures("1,234") == figures("12,34") == {"1234"}
    assert "by design" in " ".join((figures.__doc__ or "").split())
