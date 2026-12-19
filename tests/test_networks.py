"""Tests for the influence-network lists of claims mode (task M9-05, ADR-0036 section 4 rule 1):
`data/influence-networks.json`, its model and lookup (`irr_common.origin`), its row in
`data/README.md`, and `scripts/dev/refresh_networks.py` (acceptance criteria 1 and 2).

The board's use of the lists is tested in `test_board_claims_networks.py`.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import refresh_networks
from irr_common import origin
from irr_common.cli import BadInputError
from irr_common.networks_model import PROJECT_LIST, InfluenceNetworks
from irr_common.origin import (
    NETWORKS_PATH,
    network_of_domain,
    network_of_url,
    network_origin,
    normalize_origin,
)
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[1]
DATA_README = ROOT / "skills/is-it-really-real/data/README.md"
ANNEX = Path(__file__).parent / "fixtures/networks/annex-sample.txt"
REPORT_URL = (
    "https://www.sgdsn.gouv.fr/files/files/"
    "20240212_NP_SGDSN_VIGINUM_PORTAL-KOMBAT-NETWORK_ENG_VF.pdf"
)
DFRLAB = {
    "url": "https://dfrlab.org/2026/04/08/pravda-in-the-pipeline/",
    "title": "Pravda in the pipeline",
    "publisher": "DFRLab",
    "date": "2026-04-08",
}


def bundled() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(NETWORKS_PATH.read_text(encoding="utf-8"))
    return data


@pytest.fixture
def table(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A test table in place of the bundled one: write it to the returned path."""
    path = tmp_path / "influence-networks.json"
    monkeypatch.setattr(origin, "NETWORKS_PATH", path)
    origin._network_table.cache_clear()
    yield path
    origin._network_table.cache_clear()


def write_table(path: Path, domains: list[dict[str, Any]]) -> None:
    document = {
        "schema": "irr.influence-networks/1",
        "version": 1,
        "networks": [
            {
                "id": "test-net",
                "name": "Test network",
                "lists": [
                    {"id": PROJECT_LIST, "name": "project list", "licence": "MIT"},
                    {
                        "id": "source",
                        "name": "Source list",
                        "licence": "Etalab-2.0",
                        "url": "https://source.example.org/list.pdf",
                        "title": "A list",
                        "published": "2024-02-12",
                        "attribution": "Source: a list",
                        "retrieved": "2026-12-19",
                    },
                ],
                "domains": domains,
            }
        ],
    }
    path.write_text(json.dumps(document), encoding="utf-8")


# AC1: the bundled file, its source, licence and attribution


def test_the_bundled_file_has_the_documented_shape() -> None:
    """Sorted, unique, lowercase, IDNA (ASCII) domains; every domain names a known list; every
    project domain cites a report, and only those do (the model checks all of it)."""
    data = InfluenceNetworks.model_validate(bundled())
    (network,) = data.networks
    assert network.id == "portal-kombat"
    assert network.name == "Portal Kombat (the Pravda network)"
    assert [entry.id for entry in network.lists] == [PROJECT_LIST, "viginum"]
    names = [entry.domain for entry in network.domains]
    assert names == sorted(set(names))
    for entry in network.domains:
        assert entry.domain == entry.domain.lower()
        assert entry.domain.encode("idna").decode("ascii") == entry.domain
        assert set(entry.lists) <= {PROJECT_LIST, "viginum"}
        assert bool(entry.cited) == (PROJECT_LIST in entry.lists)
    viginum = [e for e in network.domains if "viginum" in e.lists]
    assert len(viginum) == 193  # the annex's 193 sites
    assert {"pravda-fr.com", "pravda-en.com", "dneprodzerzhinsk-news.ru"} <= set(names)


def test_the_viginum_list_records_its_source_licence_and_attribution() -> None:
    lists = {entry["id"]: entry for entry in bundled()["networks"][0]["lists"]}
    viginum = lists["viginum"]
    assert viginum["url"] == REPORT_URL
    assert viginum["licence"] == "Etalab-2.0"
    assert viginum["published"] == "2024-02-12"
    assert viginum["attribution"] == "Source: SGDSN / VIGINUM, Portal Kombat, February 2024"
    assert lists[PROJECT_LIST] == {
        "id": PROJECT_LIST,
        "name": "is-it-really-real, from public reports",
        "licence": "MIT",
    }


def test_the_project_list_holds_news_pravda_com_cited_to_dfrlab() -> None:
    project = [
        entry for entry in bundled()["networks"][0]["domains"] if PROJECT_LIST in entry["lists"]
    ]
    assert project == [{"domain": "news-pravda.com", "lists": [PROJECT_LIST], "cited": [DFRLAB]}]


def test_data_readme_records_both_lists() -> None:
    readme = DATA_README.read_text(encoding="utf-8")
    row = next(line for line in readme.splitlines() if line.startswith("| `influence-networks"))
    for needed in (
        REPORT_URL,
        "Etalab 2.0",
        "Source: SGDSN / VIGINUM, Portal Kombat, February 2024",
        "retrieved 2026-12-19",
        "written by hand from a cited public report",
        "MIT",
        "scripts/dev/refresh_networks.py",
    ):
        assert needed in row, needed


def test_no_checkfirst_data_is_bundled() -> None:
    """CheckFirst's repository had no licence (M9-00, D7): no list, citation or note of it."""
    data = bundled()
    assert "checkfirst" not in json.dumps(data).lower()
    assert {entry["id"] for entry in data["networks"][0]["lists"]} == {PROJECT_LIST, "viginum"}


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda d: d.reverse(), "not sorted and unique"),
        (lambda d: d.append(dict(d[0])), "not sorted and unique"),
        (lambda d: d[0].update(domain="Upper-Irrtest.com"), "lowercase ASCII"),
        (lambda d: d[0].update(lists=["unknown"]), "unknown lists"),
        (lambda d: d[0].update(cited=[DFRLAB]), "cites a report, and only one does"),
        (lambda d: d[1].pop("cited"), "cites a report, and only one does"),
    ],
    ids=["order", "duplicate", "case", "unknown-list", "cited-non-project", "uncited-project"],
)
def test_the_model_refuses_a_malformed_table(
    change: Any, reason: str, tmp_path: Path, table: Path
) -> None:
    domains: list[dict[str, Any]] = [
        {"domain": "alpha-irrtest.com", "lists": ["source"]},
        {"domain": "beta-irrtest.com", "lists": [PROJECT_LIST], "cited": [DFRLAB]},
    ]
    change(domains)
    write_table(table, domains)
    with pytest.raises(ValidationError, match=reason):
        InfluenceNetworks.model_validate(json.loads(table.read_text(encoding="utf-8")))
    with pytest.raises(RuntimeError, match="broken skill install"):
        network_of_domain("alpha-irrtest.com")


# The lookup and the origin form


def test_network_origins_normalise_and_check() -> None:
    assert normalize_origin(" Network:Portal-Kombat ") == "network:portal-kombat"
    for bad in ("network:", "network:portal_kombat", "network:pravda.com"):
        with pytest.raises(BadInputError):
            normalize_origin(bad)


@pytest.mark.parametrize(
    ("url", "domain"),
    [
        ("https://pravda-fr.com/a", "pravda-fr.com"),
        ("https://www.pravda-fr.com/a", "pravda-fr.com"),
        ("https://france.news-pravda.com/x", "news-pravda.com"),
        ("https://FRANCE.News-Pravda.com./x", "news-pravda.com"),
        ("https://web.archive.org/web/20240101000000/https://pravda-en.com/b", "pravda-en.com"),
        ("https://archive.ph/2024.01.01-000000/https://lenta.kharkiv.ua/c", "lenta.kharkiv.ua"),
        ("https://arquivo.pt/wayback/20240101000000/https://pravda-pl.com/d", "pravda-pl.com"),
        ("https://pravda--fr-com.translate.goog/a?_x_tr_sl=fr", "pravda-fr.com"),
        ("https://pravda--en-com.cdn.ampproject.org/c/s/pravda-en.com/b", "pravda-en.com"),
        ("https://www.google.com/amp/s/pravda-de.com/e", "pravda-de.com"),
        ("https://example.org/", None),
        ("https://other.kharkiv.ua/", None),  # a neighbour under the same public suffix
        ("https://web.archive.org/", None),  # the archive's own page
        ("not a url", None),
    ],
)
def test_network_of_url(url: str, domain: str | None) -> None:
    match = network_of_url(url)
    assert (match.domain if match else None) == domain
    if match is not None:
        assert match.origin == "network:portal-kombat"


@pytest.mark.parametrize(
    "host", ["listed.example.com", "listed.blogspot.com", "www.alpha-irrtest.com"]
)
def test_an_exact_host_entry_is_refused(host: str, table: Path) -> None:
    """Exact-host entries are refused until every lookup matches them (decided 2026-12-19)."""
    write_table(table, [{"domain": host, "lists": ["source"]}])
    with pytest.raises(RuntimeError, match="exact-host entries are not supported"):
        network_of_url(f"https://{host}/a")


def test_a_registrable_entry_lists_its_subdomains(table: Path) -> None:
    write_table(table, [{"domain": "alpha-irrtest.com", "lists": ["source"]}])
    for url in ("https://alpha-irrtest.com/a", "https://fr.alpha-irrtest.com/a"):
        match = network_of_url(url)
        assert match is not None
        assert match.domain == "alpha-irrtest.com"
    assert network_of_url("https://alpha-irrtest.net/a") is None


def test_network_origin_reads_domain_origins_only() -> None:
    match = network_origin("domain:pravda-de.com")
    assert match is not None
    assert match.lists == ("VIGINUM (SGDSN)",)
    assert network_origin("network:portal-kombat") is None
    assert network_origin("service:pravda-de") is None
    assert network_origin(None) is None


# AC2: refresh_networks.py rebuilds the file offline, byte-identically


def test_parse_annex_reads_the_rows_of_annex_1() -> None:
    assert refresh_networks.parse_annex(ANNEX.read_text(encoding="utf-8")) == [
        "alpha-news-irrtest.com",
        "beta-news-irrtest.net",
        "delta-news-irrtest.org",
        "example.net",
        "lenta-alpha-irrtest.com.ua",
        "very-long-name-news-irrtest.org",  # joined across the cut
    ]


def test_parse_annex_refuses_a_name_that_is_no_registrable_domain() -> None:
    with pytest.raises(ValueError, match="is not a domain"):
        refresh_networks.parse_annex("x[.]localhost   2013-03-07 12:13:21   Yes\n")
    with pytest.raises(ValueError, match=r"is a host under blogspot\.com"):
        refresh_networks.parse_annex("alpha-irrtest.blogspot[.]com   2013-03-07 12:13:21   Yes\n")
    with pytest.raises(ValueError, match=r"is a host under alpha-irrtest\.com"):
        refresh_networks.parse_annex("lenta.alpha-irrtest[.]com   2013-03-07 12:13:21   Yes\n")
    with pytest.raises(ValueError, match="no annex row"):
        refresh_networks.parse_annex("ANNEX 1\nnothing here\nANNEX 2\n")


def test_refresh_is_byte_identical_and_keeps_the_project_entries(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "influence-networks.json"
    out.write_bytes(NETWORKS_PATH.read_bytes())  # the project entries to keep
    argv = ["--from", str(ANNEX), "--retrieved", "2026-12-19", "--out", str(out)]
    assert refresh_networks.main(argv) == 0
    first = out.read_bytes()
    assert refresh_networks.main(argv) == 0
    assert out.read_bytes() == first
    assert "6 VIGINUM domains, 1 project domains" in capsys.readouterr().out
    data = InfluenceNetworks.model_validate(json.loads(first))
    domains = {entry.domain: entry for entry in data.networks[0].domains}
    assert set(domains) == {
        "alpha-news-irrtest.com",
        "beta-news-irrtest.net",
        "delta-news-irrtest.org",
        "example.net",
        "lenta-alpha-irrtest.com.ua",
        "very-long-name-news-irrtest.org",
        "news-pravda.com",
    }
    assert domains["news-pravda.com"].lists == [PROJECT_LIST]
    assert [c.model_dump() for c in domains["news-pravda.com"].cited] == [DFRLAB]
    viginum = next(entry for entry in data.networks[0].lists if entry.id == "viginum")
    assert viginum.retrieved == "2026-12-19"
    assert first.endswith(b"\n")
    assert b"\r" not in first


def test_refresh_needs_a_date(tmp_path: Path) -> None:
    out = tmp_path / "out.json"
    with pytest.raises(SystemExit):
        refresh_networks.main(
            ["--from", str(ANNEX), "--retrieved", "19.12.2026", "--out", str(out)]
        )
    assert not out.exists()
