"""The web archives and proxies added in M9-05 (decided by the maintainer on 2026-12-19).

Arquivo.pt and the Library of Congress web archive keep the original URL in the capture path,
as the Wayback Machine does. The AMP cache, Google's AMP viewer and the Google Translate proxy
serve a site's page under their own host: each copy is read as the site's page, in both modes,
so a copy is never an origin of its own (EVIDENCE-RULES section 5). M10-03 (ADR-0038 section 5)
reads the Translate proxy's parameters as Google documents them
(<https://developers.google.com/search/docs/appearance/ad-network-and-translation>, read
2026-12-24): a copy whose site cannot be read from its host alone names none.
"""

import itertools
import re
from urllib.parse import parse_qs

import pytest
from irr_common.origin import archived_url, domain_origin, hides_archived_url


@pytest.mark.parametrize(
    ("url", "archived"),
    [
        (
            "https://arquivo.pt/wayback/20240101000000/https://www.riverton-news.org/a",
            "https://www.riverton-news.org/a",
        ),
        (
            "https://arquivo.pt/noFrame/replay/20240101000000id_/https://riverton-news.org/a",
            "https://riverton-news.org/a",
        ),
        (
            "https://webarchive.loc.gov/all/20240101000000/https://riverton-news.org/a",
            "https://riverton-news.org/a",
        ),
        (
            "https://webarchive.loc.gov/lcwa0001/20240101000000/https://riverton-news.org/a",
            "https://riverton-news.org/a",
        ),
        (
            "https://riverton--news-org.cdn.ampproject.org/c/s/riverton-news.org/amp/a",
            "https://riverton-news.org/amp/a",
        ),
        (
            "https://riverton--news-org.cdn.ampproject.org/v/riverton-news.org/a?amp_js_v=0.1",
            "https://riverton-news.org/a?amp_js_v=0.1",
        ),
        ("https://www.google.com/amp/s/riverton-news.org/amp/a", "https://riverton-news.org/amp/a"),
        ("https://google.com/amp/riverton-news.org/a", "https://riverton-news.org/a"),
        ("https://www.google.com/AMP/s/riverton-news.org/a", "https://riverton-news.org/a"),
        ("https://www.google.com/amp/S/riverton-news.org/a", "https://riverton-news.org/a"),
        ("https://www.google.com/Amp/riverton-news.org/a", "https://riverton-news.org/a"),
        (
            "https://www-riverton--news-org.translate.goog/a?_x_tr_sl=fr&_x_tr_tl=en",
            "https://www.riverton-news.org/a",
        ),
        # a proxy copy of an archive copy is unwrapped to the site
        (
            "https://www.google.com/amp/s/web.archive.org/web/2024/https://riverton-news.org/a",
            "https://riverton-news.org/a",
        ),
    ],
)
def test_a_copy_gives_the_sites_url(url: str, archived: str) -> None:
    assert archived_url(url) == archived
    assert not hides_archived_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://www-riverton--news-org.translate.goog/a",
        "https://riverton--news-org.cdn.ampproject.org/c/s/riverton-news.org/a",
        "https://www.google.com/amp/s/riverton-news.org/a",
        "https://arquivo.pt/wayback/20240101000000/https://riverton-news.org/a",
        "https://webarchive.loc.gov/all/20240101000000/https://riverton-news.org/a",
        # a dot as IDNA reads it: fetch.py records the plain one
        "https://www.google\u3002com/amp/s/riverton-news.org/a",
        "https://riverton--news-org.translate\u3002goog/a",
    ],
)
def test_a_copy_is_the_sites_origin(url: str) -> None:
    assert domain_origin(url) == "domain:riverton-news.org"


@pytest.mark.parametrize(
    "url",
    [
        "https://cdn.ampproject.org/v0.js",  # the AMP runtime: no site's page
        "https://riverton--news-org.cdn.ampproject.org/",
        "https://x.translate.goog/a",  # one label, no dot once decoded
        "https://a---b-org.translate.goog/a",
        "https://a.b.translate.goog/a",  # more than one label under translate.goog
        "https://xn--80ak-com.translate.goog/a",  # an IDN label: not decoded
    ],
)
def test_a_proxy_path_that_names_no_site_gets_no_origin(url: str) -> None:
    assert archived_url(url) is None
    assert hides_archived_url(url)
    assert domain_origin(url) is None


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        ("https://www.google.com/search?q=riverton", "domain:google.com"),
        ("https://www.google.com/ampersand", "domain:google.com"),
        ("https://www.google.com/AMPersand/s/a.org/x", "domain:google.com"),
        ("https://arquivo.pt/page/search?q=riverton", "domain:arquivo.pt"),
        ("https://webarchive.loc.gov/", "domain:loc.gov"),
        ("https://www.loc.gov/web-archives/", "domain:loc.gov"),
    ],
)
def test_the_archives_and_googles_other_pages_stay_their_own(url: str, origin: str) -> None:
    assert archived_url(url) is None
    assert not hides_archived_url(url)
    assert domain_origin(url) == origin


def test_the_amp_cache_reads_its_path_as_written() -> None:
    """Only Google's viewer is read in any letter case (M10-03); the cache's `/c/S/` names a host
    `S`, which has no registrable domain."""
    assert domain_origin("https://a-org.cdn.ampproject.org/c/S/a.org/x") is None
    assert domain_origin("https://a-org.cdn.ampproject.org/C/s/a.org/x") is None


# --- The Google Translate proxy as documented (M10-03, ADR-0038 section 5) ----------------------

_LONG = "lanfairpwllgwyngyllgogerychwyrndrobwllllantysiliogogogoch-co-uk"


@pytest.mark.parametrize(
    ("url", "host"),
    [  # every example of Google's table
        ("https://example-com.translate.goog", "example.com"),
        ("https://foo-example-com.translate.goog", "foo.example.com"),
        ("https://foo--example-com.translate.goog", "foo-example.com"),
        ("https://0-57hw060o-com.translate.goog/?_x_tr_enc=0", None),
        # the table leaves out the suffix here
        ("https://1-en--us-example-com.translate.goog/?_x_tr_enc=1", "en-us.example.com"),
        ("https://0-en----w45as309w-com.translate.goog/?_x_tr_enc=0", None),
        ("https://1-0-----16pw588q-com.translate.goog/?_x_tr_enc=0,1", None),
        (f"https://{_LONG}.translate.goog/?_x_tr_hp=l", None),
        (f"https://{_LONG}.translate.goog/?_x_tr_hp=www-l", None),
        (
            "https://a--aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-com.translate.goog/"
            "?_x_tr_hp=a--xn--xn--xn--xn--xn--------------------------a",
            None,
        ),
        (
            "https://g5h3969ntadg44juhyah3c9aza87iiar4i410avdl8d3f1fuq3nz05dg5b-com"
            ".translate.goog/?_x_tr_enc=0&_x_tr_hp=0-",
            None,
        ),
    ],
)
def test_googles_examples(url: str, host: str | None) -> None:
    assert archived_url(url) == (None if host is None else f"https://{host}/")
    assert hides_archived_url(url) is (host is None)
    assert (domain_origin(url) is None) is (host is None)


@pytest.mark.parametrize(
    "url",
    [
        "https://a-org.translate.goog/x?_x_tr_hp",  # present without a value
        "https://a-org.translate.goog/x?_x_tr_hp=",
        "https://a-org.translate.goog/x?q=1&_x_tr_sl=fr&_x_tr_hp=b-",
        "https://a-org.translate.goog/x?%5Fx%5Ftr%5Fhp=b-",
        "https://a-org.translate.goog/x?_x_tr_enc=1&_x_tr_enc=0",  # any occurrence
        "https://a-org.translate.goog/x?_x_tr_enc=1,0",
        "https://a-org.translate.goog/x?_x_tr_enc=1%2C0",
        "https://a-org.translate.goog/x?_x_tr_enc=%30",
        "https://0-a-org.translate.goog/x",  # the host alone says so
        "https://1-0-a-org.translate.goog/x?_x_tr_enc=1",
        # inside a capture
        "https://web.archive.org/web/2024/https://a-org.translate.goog/x?_x_tr_hp=b-",
        "https://www.google.com/amp/s/a-org.translate.goog/x?_x_tr_enc=0",
        "https://www.google.com/amp/s/a-org.translate.goog/x%3F_x_tr_hp%3Db-",
    ],
)
def test_a_translated_copy_that_hides_its_site_gets_no_origin(url: str) -> None:
    assert domain_origin(url) is None


@pytest.mark.parametrize(
    ("url", "archived"),
    [
        ("https://1-a-org.translate.goog/x", "https://1.a.org/x"),  # no flag: a label `1`
        ("https://1-a-org.translate.goog/x?_x_tr_enc=2", "https://1.a.org/x"),
        ("https://1-a-org.translate.goog/x?_x_tr_enc=2,1", "https://a.org/x"),
        ("https://a-org.translate.goog/x?_x_tr_enc=1", "https://a.org/x"),
        ("https://a-org.translate.goog/x?q=_x_tr_hp", "https://a.org/x"),  # a value, not a name
        ("https://10-a-org.translate.goog/x", "https://10.a.org/x"),
    ],
)
def test_the_other_translated_copies_are_decoded(url: str, archived: str) -> None:
    assert archived_url(url) == archived


def _documented_host(label: str, query: str) -> str:
    """Google's `decodeHostname`, step by step (the first occurrence of a parameter counts)."""
    params = parse_qs(query, keep_blank_values=True)
    flags = params["_x_tr_enc"][0].split(",") if "_x_tr_enc" in params else []
    prefix = params.get("_x_tr_hp", [""])[0] + label
    if "1" in flags:
        prefix = prefix.removeprefix("1-")
    idn = "0" in flags and prefix.startswith("0-")
    if idn:
        prefix = prefix[2:]
    decoded = re.sub(r"\b-\b", ".", prefix).replace("--", "-")
    return f"xn--{decoded}" if idn else decoded


def test_every_translated_address_is_the_documented_site_or_none() -> None:
    """Acceptance criterion 5, over generated hosts and parameters."""
    starts = ["", "0-", "1-", "1-0-", "0-1-", "1-1-", "xn--", "www-"]
    names = ["a", "a--b", "a---b", "a----b", "en--us", "b-a", "co", "-a", "57hw060o", "0", "1"]
    ends = ["-org", "-co-uk", "-com", "--org", "", "-"]
    flags = ["", "_x_tr_enc=0", "_x_tr_enc=1", "_x_tr_enc=0,1", "_x_tr_enc=", "_x_tr_enc=1,0"]
    heads = ["", "_x_tr_hp=", "_x_tr_hp=l", "_x_tr_hp=b-", "_x_tr_hp=1-", "_x_tr_hp=0-"]
    read = 0
    for start, name, end, flag, head in itertools.product(starts, names, ends, flags, heads):
        label = start + name + end
        for query in {f"{flag}&{head}", f"{head}&_x_tr_sl=fr&{flag}"}:
            origin = domain_origin(f"https://{label}.translate.goog/x?{query}")
            if origin is not None:
                read += 1
                assert origin == domain_origin(f"https://{_documented_host(label, query)}/x")
    assert read > 500  # the rule reads the plain copies, it does not refuse them all
