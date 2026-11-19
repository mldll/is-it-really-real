"""The web-archive capture forms the archives document (task M5-08, A-1 to A-3).

Every example below is taken from the archive's own documentation as M5-07 step 10 read it:
archive.today's FAQ (<https://archive.ph/faq>, "How to refer to the saved page?") and Archive-It's
"About Wayback URLs". A capture gives its archived URL; a list, a calendar or a query gives
none (`hides_archived_url`), since it is not one page's capture. `/newest/` and `/oldest/` give
none too (M5-08 review): a fetch follows them to a capture whose own address is read, and a
`/newest/` URL that was not redirected can be archive.today's own page.
"""

import pytest
from irr_common.origin import archived_url, hides_archived_url


@pytest.mark.parametrize(
    ("url", "archived"),
    [
        ("http://archive.is/2013/http://www.google.de/", "http://www.google.de/"),
        ("http://archive.is/201301/http://www.google.de/", "http://www.google.de/"),
        ("http://archive.is/20130101/http://www.google.de/", "http://www.google.de/"),
        ("http://archive.is/2013010103/http://www.google.de/", "http://www.google.de/"),
        ("http://archive.is/201301010313/http://www.google.de/", "http://www.google.de/"),
        ("http://archive.is/20130101031355/http://www.google.de/", "http://www.google.de/"),
        ("http://archive.is/2013-04-17/http://blog.bo.lt/", "http://blog.bo.lt/"),
        ("http://archive.is/2013.04.17-12:08:20/http://blog.bo.lt/", "http://blog.bo.lt/"),  # A-1
        # the long link of archive.today's own share panel (M5-07)
        ("http://archive.today/2026.11.18-183431/https://www.bbc.com/", "https://www.bbc.com/"),
        (
            "http://wayback.archive-it.org/194/20080414172354/http://www.governor.state.nc.us/",
            "http://www.governor.state.nc.us/",
        ),
        (
            "http://wayback.archive-it.org/org-67/20080414172354/http://www.governor.state.nc.us/",
            "http://www.governor.state.nc.us/",
        ),  # A-3
    ],
)
def test_a_documented_capture_gives_its_archived_url(url: str, archived: str) -> None:
    assert archived_url(url) == archived
    assert not hides_archived_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "http://archive.is/http://www.google.de/",  # all snapshots of a URL
        "http://archive.is/www.google.de",  # all saved pages of a domain
        "http://archive.is/*.google.de",  # all subdomains
        "http://archive.is/FWVL",  # a short link
        "http://archive.is/FWVL#40%",
        # documented, but kept out (A-2): unredirected, the page can be archive.today's own
        "http://archive.is/newest/http://reddit.com/",
        "http://archive.is/oldest/http://reddit.com/",
        "http://wayback.archive-it.org/194/*/http://www.governor.state.nc.us/",  # calendar
        "http://wayback.archive-it.org/194-test/*/http://www.governor.state.nc.us/",
        "http://wayback.archive-it.org/all/*/http://www.governor.state.nc.us/",
        "http://wayback.archive-it.org/194/*/http://www.governor.state.nc.us/*",  # prefix query
        "http://wayback.archive-it.org/194/2007*/http://www.governor.state.nc.us/",  # date query
        "http://wayback.archive-it.org/194/200712*/http://www.governor.state.nc.us/",
    ],
)
def test_a_documented_list_calendar_or_query_gives_none(url: str) -> None:
    assert archived_url(url) is None
    assert hides_archived_url(url)
