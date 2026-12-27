"""The archive and proxy addresses added in M11-03 (ADR-0039 section 3, EVIDENCE-RULES section 5).

The UK Government Web Archive, Arquivo.pt's extracted text and Jina Reader serve a site's page
under their own host and carry its address: each copy is the site's. A Wikiwix cache page, whose
address form is not documented, names no site. An address of these forms that cannot be read
gives no origin: never the service's own, which would be a second source beside the page.
"""

import itertools
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import pytest
from irr_common.board_evidence import open_redirect, redirect_finals
from irr_common.origin import (
    archived_url,
    domain_origin,
    hides_archived_url,
    named_site,
    network_of_url,
)
from irr_common.urlforms import ascii_url

from tests.conftest import record_fetch
from tests.test_board_claims import (
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    gate_item,
    refused,
    verdict,
)
from tests.test_board_claims_networks import (
    claims_run_with_claim,
    registry,  # noqa: F401 - the autouse gate registry of that module, used here too
    sourced_item,
)

SITE = "domain:riverton-news.org"
PAGE = "https://www.riverton-news.org/flood"
STAMP = "20260503000000"
UKGWA = f"https://webarchive.nationalarchives.gov.uk/ukgwa/{STAMP}/"
TEXT = "https://arquivo.pt/textextracted?m="
JINA = "https://r.jina.ai/"
WIKIWIX = "https://archive.wikiwix.com/cache/"
COPIES = {
    "ukgwa": UKGWA + PAGE,
    "arquivo-text": f"{TEXT}{quote(PAGE, safe='')}%2F{STAMP}",
    "jina": JINA + PAGE,
}


# Criterion 1: every address of the spec's table


@pytest.mark.parametrize(
    ("url", "archived"),
    [
        (UKGWA + PAGE, PAGE),
        (f"https://webarchive.nationalarchives.gov.uk/ukgwa/{STAMP}mp_/{PAGE}", PAGE),
        (f"https://webarchive.nationalarchives.gov.uk/ukgwa/{STAMP}id_/{PAGE}?a=1", f"{PAGE}?a=1"),
        (UKGWA + "riverton-news.org/flood", "https://riverton-news.org/flood"),
        (f"{TEXT}{PAGE}/{STAMP}", PAGE),
        (f"{TEXT}{quote(PAGE, safe='')}/{STAMP}", PAGE),
        (f"{TEXT}{quote(PAGE, safe='')}%2F{STAMP}", PAGE),
        (f"{TEXT}riverton-news.org%2Fflood%2F{STAMP}", "https://riverton-news.org/flood"),
        (f"{TEXT}{quote(PAGE + '?a=1&m=2', safe='')}%2F{STAMP}", f"{PAGE}?a=1&m=2"),
        (f"{TEXT}{PAGE}+here/{STAMP}", f"{PAGE}%20here"),  # a space in the path hides no site
        (f"https://arquivo.pt/textextracted?lang=en&m={PAGE}/{STAMP}", PAGE),
        (f"https://arquivo.pt/textextracted?m={PAGE}/{STAMP}&=x&mM=x", PAGE),
        (JINA + PAGE, PAGE),
        (JINA + "http://riverton-news.org/flood?a=1", "http://riverton-news.org/flood?a=1"),
        (JINA + "www.riverton-news.org/flood", PAGE),
        (JINA + "riverton-news.org", "https://riverton-news.org"),
    ],
)
def test_a_copy_gives_the_sites_url(url: str, archived: str) -> None:
    assert archived_url(url) == archived
    assert not hides_archived_url(url)
    assert domain_origin(url) == SITE
    assert domain_origin(ascii_url(url)) == SITE  # as fetch.py records it


def _spelled(url: str) -> list[str]:
    """The address with its own host in capitals, with a trailing dot, a port and user info."""
    scheme, _, rest = url.partition("://")
    host, slash, path = rest.partition("/")
    hosts = [host.upper(), f"{host}.", f"{host}:443", f"anon@{host}", f"{host}\u3002"]
    return [f"{scheme}://{h}{slash}{path}" for h in hosts] + [f"http://{rest}"]


@pytest.mark.parametrize("service", sorted(COPIES))
def test_the_services_host_is_read_in_every_spelling(service: str) -> None:
    for url in _spelled(COPIES[service]):
        assert domain_origin(url) == SITE, url
        assert domain_origin(url.replace("www.", "")) == SITE, url


def test_arquivos_www_host_is_read_too() -> None:
    url = COPIES["arquivo-text"].replace("arquivo.pt", "www.arquivo.pt")
    assert domain_origin(url) == SITE


@pytest.mark.parametrize(
    "url",
    [
        WIKIWIX,
        f"{WIKIWIX}?url={PAGE}",
        f"{WIKIWIX}index2.php?url={quote(PAGE, safe='')}",
        f"{WIKIWIX}20260503000000/{PAGE}",
        f"https://archive.wikiwix.com/cache?url={PAGE}",
    ],
)
def test_a_wikiwix_cache_page_names_no_site(url: str) -> None:
    for spelled in [url, *_spelled(url)]:
        assert archived_url(spelled) is None
        assert hides_archived_url(spelled)
        assert domain_origin(spelled) is None


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("https://webarchive.nationalarchives.gov.uk/", "domain:nationalarchives.gov.uk"),
        (
            f"https://webarchive.nationalarchives.gov.uk/ukgwa/timeline/{PAGE}",
            "domain:nationalarchives.gov.uk",
        ),
        (
            f"https://webarchive.nationalarchives.gov.uk/ukgwa/*/{PAGE}",
            "domain:nationalarchives.gov.uk",
        ),
        (
            "https://www.nationalarchives.gov.uk/webarchive/find-a-website/",
            "domain:nationalarchives.gov.uk",
        ),
        ("https://arquivo.pt/textsearch?q=riverton", "domain:arquivo.pt"),
        ("https://arquivo.pt/page/search?q=textextracted", "domain:arquivo.pt"),
        ("https://jina.ai/reader/", "domain:jina.ai"),
        ("https://www.wikiwix.com/", "domain:wikiwix.com"),
        ("https://archive.wikiwix.com/", "domain:wikiwix.com"),
        ("https://archive.wikiwix.com/cached", "domain:wikiwix.com"),
    ],
)
def test_the_services_other_pages_stay_their_own(url: str, origin: str) -> None:
    assert archived_url(url) is None
    assert not hides_archived_url(url)
    assert domain_origin(url) == origin


@pytest.mark.parametrize(
    "url",
    [
        # UK Government Web Archive
        UKGWA,
        UKGWA + quote(PAGE, safe=""),
        UKGWA + "https:/www.riverton-news.org/flood",
        UKGWA + "localhost/x",
        f"https://webarchive.nationalarchives.gov.uk/%75kgwa/{STAMP}/{PAGE}",
        # Arquivo.pt's extracted text
        "https://arquivo.pt/textextracted",
        TEXT,
        TEXT + PAGE,  # no date
        f"{TEXT}{PAGE}/2026",
        f"{TEXT}{PAGE}/{STAMP}id_",
        f"{TEXT}{PAGE}/{STAMP}&m=https://b.org/x/{STAMP}",  # two addresses
        f"{TEXT}{PAGE}/{STAMP}&%6D=https://b.org/x/{STAMP}",
        f"{TEXT}{PAGE}/{STAMP}&M=https://b.org/x/{STAMP}",
        f"{TEXT}{PAGE}/{STAMP}&m=",
        f"{TEXT}{PAGE}?q=1&m=https://b.org/x/{STAMP}",
        f"{TEXT}{quote(quote(PAGE, safe=''), safe='')}%2F{STAMP}",  # encoded twice
        f"{TEXT}/{STAMP}",
        # Jina Reader
        JINA,
        f"{JINA}?url={PAGE}",
        JINA + "docs",
        JINA + quote(PAGE, safe=""),
        JINA + "https:/www.riverton-news.org/flood",
        f"{JINA}#{PAGE}",
    ],
)
def test_an_address_that_cannot_be_read_gets_no_origin(url: str) -> None:
    for address in (url, ascii_url(url)):
        assert address is not None
        assert domain_origin(address) is None
        assert archived_url(address) is None
        assert hides_archived_url(address)


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        (f"https://web.archive.org/web/2026/{COPIES['arquivo-text']}", SITE),
        (f"https://web.archive.org/web/2026/{COPIES['jina']}", SITE),
        (JINA + COPIES["ukgwa"], SITE),
        (JINA + JINA + PAGE, SITE),
        (UKGWA + f"https://archive.ph/2026/{PAGE}", SITE),
        (f"{TEXT}{quote(COPIES['jina'], safe='')}%2F{STAMP}", SITE),
        (f"https://r-jina-ai.translate.goog/{PAGE}?_x_tr_sl=fr", SITE),
        (JINA + "https://ghostarchive.org/archive/AbC", None),
        (JINA + WIKIWIX + "x", None),
        (UKGWA + "https://archive.ph/AbC", None),
        # the translated address loses its parameters, and with them the site
        (f"https://arquivo-pt.translate.goog/textextracted?m={PAGE}/{STAMP}", None),
        (JINA * 9 + PAGE, None),  # nested deeper than the unwrapping limit
        # only a plainly written inner address is read
        (JINA + "https://b.org\\@riverton-news.org/x", None),
        (f"{TEXT}https://b.org%5C@riverton-news.org/x/{STAMP}", None),
        (JINA + "https://riverton-news.org@b.org/x", None),
        (JINA + "https://b.org/x%3Fu=https%3A%2F%2Friverton-news.org", "domain:b.org"),
        (JINA + "https://b.org/x%20y%0Az", "domain:b.org"),
        (JINA + "https://b.org/../x", None),
        # an archive's address that is a capture once decoded, at any depth
        (JINA + f"https://web.archive.org/web/2026/{TEXT.replace('?', '%3F')}{PAGE}/{STAMP}", None),
        (UKGWA + f"https://archive.wikiwix.com/cache%3Furl={PAGE}", None),
        (UKGWA + "https://b.org/riverton-news.org", "domain:b.org"),
        (
            JINA + "https://web.archive.org/about",
            None,
        ),  # an archive's own page, read through another
    ],
)
def test_nested_copies_and_look_alikes(url: str, origin: str | None) -> None:
    assert domain_origin(url) == origin


# Criterion 4: generated addresses give the documented site or no origin, never another site


def test_a_generated_address_is_the_documented_site_or_none() -> None:
    hosts = ["a.org", "www.a.org", "A.ORG.", "b\u00fccher.de", "xn--strae-oqa.de", "a.co.uk:8443"]
    schemes = ["https://", "http://", "HTTPS://", "", "https:/", "//"]
    paths = ["", "/", "/x/y", "/x?q=1", "/x?q=1&m=https://c.org/2", "/@c.org", "/https://c.org/x"]
    paths += ["/x%2Fy", "/x y", "/20260101000000", "?u=c.org", "/x/20260101000000/https://c.org/"]
    encodings: list[Callable[[str], str]] = [
        lambda text: text,
        lambda text: quote(text, safe=""),
        lambda text: quote(text, safe=":/"),
        lambda text: quote(quote(text, safe=""), safe=""),
    ]
    forms: list[Callable[[str], str]] = [
        lambda inner: UKGWA + inner,
        lambda inner: UKGWA.replace(f"{STAMP}/", f"{STAMP}mp_/") + inner,
        lambda inner: f"{TEXT}{inner}/{STAMP}",
        lambda inner: f"{TEXT}{inner}%2F{STAMP}&lang=en",
        lambda inner: f"{TEXT}{inner}/{STAMP}&m={inner}/{STAMP}",
        lambda inner: JINA + inner,
        lambda inner: JINA + UKGWA + inner,
        lambda inner: WIKIWIX + inner,
        lambda inner: f"{WIKIWIX}?url={inner}",
    ]
    read = [0] * len(forms)
    for scheme, host, path, encode in itertools.product(schemes, hosts, paths, encodings):
        site = domain_origin(f"https://{host}/")
        assert site is not None
        for number, form in enumerate(forms):
            url = form(encode(f"{scheme}{host}{path}"))
            recorded = ascii_url(url)
            for address in (url, recorded):
                origin = domain_origin(address)
                assert origin in (site, None), address
                read[number] += origin is not None
    # plain addresses are read, not all refused; two addresses and Wikiwix never are
    assert all(count > 300 for i, count in enumerate(read) if i not in (4, 7, 8))
    assert read[4] == read[7] == read[8] == 0


# Criteria 2 and 3: the board, in claims mode (media mode: tests/adversarial/test_board_m5_06)


@pytest.mark.parametrize("service", sorted(COPIES))
def test_a_page_and_its_copy_are_one_source(
    service: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys, PAGE, ["SOURCE_QUOTED"])
    sourced_item(run, capsys, COPIES[service], ["SOURCE_QUOTED"])
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"  # a second site still counts


def test_a_wikiwix_copy_backs_no_item(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys, PAGE, ["SOURCE_QUOTED"])
    rel, _ = record_fetch(run, f"{WIKIWIX}?url={PAGE}", "About 1,200 people were evacuated.\n")
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", "supports"]
    argv += ["--kind", "read", "--strength", "5", "--file", rel, "--quote", "1,200 people"]
    assert "without a registrable domain" in refused(
        [*argv, "--why", "The copy states it."], capsys
    )
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


@pytest.mark.parametrize("service", sorted(COPIES))
def test_the_texts_own_site_read_through_a_service_supports_nothing(
    service: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys, "--url", PAGE)
    sourced_item(run, capsys, COPIES[service], ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


@pytest.mark.parametrize("service", sorted(COPIES))
def test_a_listed_network_page_through_a_service_is_the_networks(service: str) -> None:
    match = network_of_url(COPIES[service].replace("riverton-news.org", "pravda-fr.com"))
    assert match is not None
    assert match.origin == "network:portal-kombat"


# A copy without an origin still counts against a merge (as ADR-0038 section 5 for translate.goog)


@pytest.mark.parametrize(
    ("url", "site"),
    [
        (f"{WIKIWIX}?url={PAGE}", "domain:wikiwix.com"),
        (JINA + quote(PAGE, safe=""), "domain:jina.ai"),
        (TEXT + PAGE, "domain:arquivo.pt"),
        (UKGWA + quote(PAGE, safe=""), "domain:nationalarchives.gov.uk"),
        (f"https://web.archive.org/web/2026/{WIKIWIX}x", "domain:wikiwix.com"),
        (f"{JINA}{WIKIWIX}x", "domain:jina.ai"),
        (COPIES["jina"], SITE),
        ("https://ghostarchive.org/archive/AbC", None),  # as before
    ],
)
def test_a_step_onto_a_copy_without_an_origin_is_named(url: str, site: str | None) -> None:
    assert named_site(url) == site


def test_a_redirect_to_a_wikiwix_copy_still_makes_a_hub(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run_with_claim(tmp_path, capsys)
    for number, final in enumerate((f"{WIKIWIX}?url=https://c.org/x", "https://b.org/story")):
        record_fetch(run, final, f"Page {number}.\n", requested_url=f"https://a.org/r/{number}")
    assert redirect_finals(run, "domain:a.org") == {"domain:wikiwix.com", "domain:b.org"}


@pytest.mark.parametrize("service", sorted(COPIES))
def test_an_open_redirect_onto_a_copy_of_the_named_site_is_found(service: str) -> None:
    item = {
        "requested_url": f"https://a-site.org/out?url={PAGE}",
        "redirects": [COPIES[service]],
        "final_url": COPIES[service],
    }
    assert open_redirect(item) == "a-site.org"
