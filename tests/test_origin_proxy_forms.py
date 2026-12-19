"""The web archives and proxies added in M9-05 (decided by the maintainer on 2026-12-19).

Arquivo.pt and the Library of Congress web archive keep the original URL in the capture path,
as the Wayback Machine does. The AMP cache, Google's AMP viewer and the Google Translate proxy
serve a site's page under their own host: each copy is read as the site's page, in both modes,
so a copy is never an origin of its own (EVIDENCE-RULES section 5).
"""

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
        ("https://arquivo.pt/page/search?q=riverton", "domain:arquivo.pt"),
        ("https://webarchive.loc.gov/", "domain:loc.gov"),
        ("https://www.loc.gov/web-archives/", "domain:loc.gov"),
    ],
)
def test_the_archives_and_googles_other_pages_stay_their_own(url: str, origin: str) -> None:
    assert archived_url(url) is None
    assert not hides_archived_url(url)
    assert domain_origin(url) == origin
