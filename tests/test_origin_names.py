"""Domain names with `ß` or `ς` are their own sites (M10-03, ADR-0038 section 4; B-359).

IDNA 2008, which browsers and the HTTP client follow, keeps the two letters; Python's `idna`
codec (IDNA 2003) maps them to `ss` and a plain sigma, another registration.
Every name without them keeps the origin it had (EVIDENCE-RULES section 5).
"""

import pytest
from irr_common.factcheck_rules import publisher_for
from irr_common.origin import domain_origin, normalize_origin, url_names_domain

STRASSE = "domain:xn--strae-oqa.de"
VOLOS = "domain:xn--nxasmm1c.gr"  # with the final sigma


@pytest.mark.parametrize(
    ("host", "origin"),
    [
        ("stra\u00dfe.de", STRASSE),
        ("xn--strae-oqa.de", STRASSE),
        ("STRA\u00dfE.DE", STRASSE),
        ("STRA\u1e9eE.DE", STRASSE),  # the capital sharp s
        ("XN--STRAE-OQA.DE", STRASSE),
        ("stra\u00dfe.de.", STRASSE),
        ("xn--strae-oqa.de.", STRASSE),
        ("www.stra\u00dfe.de", STRASSE),
        ("news.xn--strae-oqa.de:8443", STRASSE),
        ("stra\u00dfe\u3002de", STRASSE),  # a dot as IDNA reads it
        ("\uff53tra\u00dfe.de", STRASSE),  # a full-width letter
        ("stra\u00ad\u00dfe.de", STRASSE),  # a soft hyphen names nothing
        ("b\u00fccher.stra\u00dfe.de", STRASSE),
        ("stra\u00dfe.example.org", "domain:example.org"),
        ("strasse.de", "domain:strasse.de"),
        ("fa\u00df.de", "domain:xn--fa-hia.de"),
        ("fass.de", "domain:fass.de"),
        ("\u03b2\u03cc\u03bb\u03bf\u03c2.gr", VOLOS),
        ("xn--nxasmm1c.gr", VOLOS),
        ("\u03b2\u03cc\u03bb\u03bf\u03c3.gr", "domain:xn--nxasmq6b.gr"),
    ],
)
def test_a_name_with_a_kept_letter_is_its_own_site(host: str, origin: str) -> None:
    assert domain_origin(f"https://{host}/x") == origin
    assert normalize_origin(f"domain:{host}") == origin
    assert normalize_origin(origin) == origin


@pytest.mark.parametrize(
    ("host", "domain"),
    [  # the origins of the release before (v0.3.0)
        ("News.Example.co.uk", "example.co.uk"),
        ("b\u00fccher.de", "xn--bcher-kva.de"),
        ("BU\u0308CHER.de", "xn--bcher-kva.de"),
        ("xn--bcher-kva.de", "xn--bcher-kva.de"),
        ("xn--strasse-.de", "strasse.de"),
        ("\uff45xample.org", "example.org"),
        ("exam\u00adple.org", "example.org"),
        ("ex\u200dample.org", "example.org"),
        ("\u4f8b\u3048.jp", "xn--r8jz45g.jp"),
        ("\u043f\u0440\u0435\u0437\u0438\u0434\u0435\u043d\u0442.\u0440\u0444",
         "xn--d1abbgf6aiiy.xn--p1ai"),
        ("\u2603.net", "xn--n3h.net"),
        # Capital, lunate and mathematical sigmas are sigma, never the final one, wherever they
        # stand (Python's `lower` writes a final sigma at the end of a word).
        ("\u0392\u038c\u039b\u039f\u03a3.gr", "xn--nxasmq6b.gr"),
        ("\u0392\u038c\u039b\u039f\u03a3-\u039d\u0395\u0391.gr", "xn----zlbbn2anm6a8e.gr"),
        ("\u03b2\u03cc\u03bb\u03bf\u03f2.gr", "xn--nxasmq6b.gr"),
        ("\u03b2\u03cc\u03bb\u03bf\U0001d6d3.gr", "xn--nxasmq6b.gr"),
    ],
)  # fmt: skip
def test_every_other_name_keeps_its_origin(host: str, domain: str) -> None:
    assert domain_origin(f"https://{host}/x") == f"domain:{domain}"
    assert normalize_origin(f"domain:{host}") == f"domain:{domain}"


@pytest.mark.parametrize(
    "host",
    [
        "stra\u00dfe..de",
        "xn--\u00df.de",  # not an A-label
        "\u00df" * 70 + ".de",  # longer than a DNS label
        "a_\u00df.de",
        "\u00df\u2026b.de",  # the ellipsis would write dots into the label
        "\u00df\ufe12b.de",  # and this one an ideographic full stop
    ],
)
def test_a_name_with_no_ascii_form_has_no_origin(host: str) -> None:
    assert domain_origin(f"https://{host}/x") is None


@pytest.mark.parametrize("named", ["stra\u00dfe.de", "stra%C3%9Fe.de", "xn--strae-oqa.de"])
def test_a_request_that_names_the_site_is_read_in_every_spelling(named: str) -> None:
    """ADR-0025 section 5: an open redirect's target is found in its Unicode form too."""
    assert url_names_domain(f"https://a.org/out?u=https://{named}/x", "xn--strae-oqa.de")
    assert not url_names_domain("https://a.org/out?u=https://b.de/x", "xn--strae-oqa.de")


def test_a_look_alike_of_a_listed_fact_checker_is_not_listed() -> None:
    """The site of the origin and the listed publisher are read from one name."""
    assert publisher_for("https://lessurligneurs.eu/a") is not None
    assert domain_origin("https://le\u00dfurligneurs.eu/a") == "domain:xn--leurligneurs-m9a.eu"
    assert publisher_for("https://le\u00dfurligneurs.eu/a") is None
