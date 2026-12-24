"""Adversarial tests for task M10-03 (origins of names with `ß` or `ς` and of copies on Google's
proxies; ADR-0038 sections 4-5, EVIDENCE-RULES section 5).

A passing test is an attack that held. Each docstring names the rule it attacks.
"""

from pathlib import Path

import httpx
import pytest
from irr_common.board_evidence import open_redirect
from irr_common.http import HttpClient
from irr_common.origin import check_origin, domain_origin, normalize_origin
from irr_common.revsearch_common import normalise_url
from irr_common.robots import RobotsChecker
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


def merge_argv(run_path: Path, file: str, into: str, from_: str) -> list[str]:
    argv = ["origins", "merge", "--run", str(run_path), "--into", into, "--from", from_]
    return [*argv, "--file", file, "--pointer", "/result/items/0", "--why", "A redirect."]


def test_an_open_redirect_through_a_copy_that_hides_its_site_merges_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0025 section 5 (B-162): the request names the copy it steps onto. A translate.goog copy
    with `_x_tr_hp` names no site since M10-03, but its own host is named all the same."""
    run = claims_run_with_claim(tmp_path, capsys)
    copy = "https://lanfair-co-uk.translate.goog/go?_x_tr_hp=l"
    _, merge_file = record_fetch(
        run, "https://b-site.org/story", "A copy.\n",
        requested_url=f"https://a-org.translate.goog/out?url={copy}", redirects=[copy],
    )  # fmt: skip
    err = refused(merge_argv(run.path, merge_file, "domain:a.org", "domain:b-site.org"), capsys)
    assert "open redirect" in err


@pytest.mark.parametrize("named", ["stra\u00dfe.de", "stra%C3%9Fe.de", "xn--strae-oqa.de"])
def test_an_open_redirect_onto_a_sharp_s_site_merges_nothing(
    named: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0025 section 5: the target's Unicode spelling in the request names it, although its
    origin is the A-label now."""
    run = claims_run_with_claim(tmp_path, capsys)
    _, merge_file = record_fetch(
        run, "https://xn--strae-oqa.de/story", "A copy.\n",
        requested_url=f"https://a-site.org/out?url=https://{named}/story",
    )  # fmt: skip
    err = refused(
        merge_argv(run.path, merge_file, "domain:a-site.org", "domain:xn--strae-oqa.de"), capsys
    )
    assert "open redirect" in err


# Found by the audit and fixed: a copy without an origin hides an open redirect or a hub


@pytest.mark.parametrize(
    "copy",
    [
        "https://b-site--x-org.translate.goog/story?_x_tr_hp=l",
        "https://b-site--x-org.translate.goog/story?_x_tr_enc=0",
    ],
)
def test_an_open_redirect_through_a_hidden_copy_of_the_named_site_merges_nothing(
    copy: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0025 section 5 (B-162): the request names the site it is forwarded to, here through a
    copy of that site. Such a copy has no origin (ADR-0038 section 5), but the
    site its host spells is still read as named."""
    run = claims_run_with_claim(tmp_path, capsys)
    named = "https://b.site-x.org/story"
    _, merge_file = record_fetch(
        run, named, "A copy.\n", requested_url=f"https://a-site.org/out?url={named}",
        redirects=[copy],
    )  # fmt: skip
    err = refused(
        merge_argv(run.path, merge_file, "domain:a-site.org", "domain:site-x.org"), capsys
    )
    assert "open redirect" in err


def test_a_redirect_to_a_copy_that_hides_its_site_still_makes_a_hub(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0023 section 1.7 (B-091): a domain that redirects to more than one other registrable
    domain is a hub. A final address on translate.goog that names no site is on another registrable
    domain than the requested one and still counts."""
    run = claims_run_with_claim(tmp_path, capsys)
    record_fetch(
        run, "https://c-org.translate.goog/story?_x_tr_hp=l", "Another page.\n",
        requested_url="https://a-site.org/r/1",
    )  # fmt: skip
    _, merge_file = record_fetch(
        run, "https://b-site.org/story", "A copy.\n", requested_url="https://a-site.org/r/2"
    )
    err = refused(
        merge_argv(run.path, merge_file, "domain:a-site.org", "domain:b-site.org"), capsys
    )
    assert "redirect hub" in err


# Found by the audit and fixed: a capital sigma at the end of a word is two sites


SIGMA_URL = "https://\u0392\u038c\u039b\u039f\u03a3-\u039d\u0395\u0391.gr/flood"


@pytest.mark.parametrize(
    "url",
    [
        SIGMA_URL,
        "https://\u0392\u038c\u039b\u039f\u03a3\u3002gr/x",
        "https://www.\u039d\u0395\u0391\u03a31.gr/x",
    ],
)
def test_an_address_and_its_recorded_form_are_one_origin(url: str) -> None:
    """Section 5 (one source, one origin) and criterion 7: `fetch.py` records `ascii_url(url)`,
    and Python's `lower` would write a final sigma before `-`, a digit or an ideographic stop,
    where `domain_origin` reads the capital as a plain one."""
    recorded = ascii_url(url)
    assert recorded is not None
    assert domain_origin(recorded) == domain_origin(url)


def test_the_inputs_own_page_in_capitals_does_not_support(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2 (the input's own origin supports nothing): the input's own address, fetched
    and recorded, must not be a second, independent source of its claim."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", SIGMA_URL)
    recorded = ascii_url(SIGMA_URL)
    assert recorded is not None
    sourced_item(run, capsys, recorded, ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


# Found by the audit and fixed: a letter that is not `s` is read as the viewer's `/s/`


def test_the_amp_viewers_s_is_an_ascii_letter() -> None:
    """Section 5: `/amp/` and `/s/` in any letter case. `re.IGNORECASE` alone also matches the long
    s (U+017F), whose recorded form (`%C5%BF`) names no site."""
    url = "https://www.google.com/amp/\u017f/a.org/x"
    recorded = ascii_url(url)
    assert recorded is not None
    assert domain_origin(url) == domain_origin(recorded)


# Found by the second audit and fixed: other readers of a host, and nested or partial copies


def test_a_candidate_address_keeps_its_site() -> None:
    """Section 5: a listed result's address and its normalised form are one origin."""
    normal = normalise_url(SIGMA_URL)
    assert normal is not None
    assert domain_origin(normal) == domain_origin(SIGMA_URL)


def test_robots_is_asked_of_the_site_that_is_fetched(tmp_path: Path) -> None:
    """One host for the `robots.txt` request and the page request."""
    seen: list[bytes] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_host)
        return httpx.Response(200, content=b"User-agent: *\nDisallow:\n")

    client = HttpClient(
        cache_dir=tmp_path / "c",
        transport=httpx.MockTransport(answer),
        resolver=lambda _: ["93.184.216.34"],
    )
    robots = RobotsChecker(client)
    assert robots.allowed(SIGMA_URL)
    assert robots.known(SIGMA_URL)
    client.get(SIGMA_URL)
    assert len(seen) == 2
    assert len(set(seen)) == 1


@pytest.mark.parametrize("host", ["co-uk.translate.goog", "1-2-3-4.translate.goog"])
def test_a_named_copy_whose_label_is_no_site_is_an_open_redirect(host: str) -> None:
    """ADR-0025 section 5: the request names the copy's own host."""
    copy = f"https://{host}/go?_x_tr_hp=l"
    item = {
        "requested_url": f"https://a-org.translate.goog/out?url={copy}",
        "redirects": [copy],
        "final_url": "https://b-site.org/story",
    }
    assert open_redirect(item) == "a.org"


@pytest.mark.parametrize(
    "copy",
    [
        "https://b--org-translate-goog.translate.goog/story?_x_tr_hp=l",
        "https://web-archive-org.translate.goog/web/2024/https://b-org.translate.goog/s?_x_tr_hp=l",
        "https://web.archive.org/web/2024/https://b-org.translate.goog/s?_x_tr_hp=l",
        # hidden at both levels (third audit)
        "https://0--b--org-translate-goog.translate.goog/s",
        "https://web-archive-org.translate.goog/web/2024/"
        "https://0-b-org.translate.goog/s?_x_tr_hp=l",
    ],
)
def test_a_nested_hidden_copy_of_the_named_site_is_an_open_redirect(copy: str) -> None:
    """ADR-0025 section 5: the step is onto a copy of the site the request names."""
    item = {
        "requested_url": "https://a-site.org/out?url=https://b.org/story",
        "redirects": [copy],
        "final_url": "https://b.org/story",
    }
    assert open_redirect(item) == "a-site.org"


def test_a_hub_requested_through_a_hidden_copy_is_a_hub(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0023 section 1.7: both requests are on a-site.org, one through its hidden copy."""
    run = claims_run_with_claim(tmp_path, capsys)
    record_fetch(
        run, "https://c-site.org/story", "Another page.\n",
        requested_url="https://a--site-org.translate.goog/r/1?_x_tr_hp=l",
    )  # fmt: skip
    _, merge_file = record_fetch(
        run, "https://b-site.org/story", "A copy.\n", requested_url="https://a-site.org/r/2"
    )
    err = refused(
        merge_argv(run.path, merge_file, "domain:a-site.org", "domain:b-site.org"), capsys
    )
    assert "redirect hub" in err


@pytest.mark.parametrize(
    "url",
    [
        "https://a-org.translate.goog\u3002/x",
        "https://www.google.com\uff61/amp/s/a.org/x",
        "https://archive.ph\u3002/abc",
    ],
)
def test_a_trailing_idna_dot_on_a_proxy_is_no_second_origin(url: str) -> None:
    """Section 5: a trailing dot on the archive's host reads the same, in every IDNA spelling."""
    recorded = ascii_url(url)
    assert recorded is not None
    assert domain_origin(url) == domain_origin(recorded)


# Held


@pytest.mark.parametrize(
    ("url", "origin"),
    [
        # nested: the copy's own parameters are read, whatever the copy is of or lies in
        ("https://web-archive-org.translate.goog/web/2024/https://a.org/x?_x_tr_hp=b-", None),
        ("https://www-google-com.translate.goog/amp/s/a.org/x?_x_tr_enc=0", None),
        ("https://a-org.cdn.ampproject.org/c/s/a-org.translate.goog/x?_x_tr_hp=", None),
        ("https://www-google-com.translate.goog/AMP/S/a.org/x", "domain:a.org"),
        ("https://b--org-translate-goog.translate.goog/x", "domain:b.org"),
        ("https://archive-ph.translate.goog/abc", None),  # a short link names no site
        # the name's own A-label is not how the proxy spells it
        ("https://xn----strae--oqa-de.translate.goog/x", None),
        # the prefix is no label of the site when the flag says so
        ("https://1-co-uk.translate.goog/x?_x_tr_enc=1", None),
        ("https://1-1-org.translate.goog/x?_x_tr_enc=1", "domain:1.org"),
        ("https://www.google.com/AMP/S/HTTPS://XN--STRAE-OQA.DE./x", "domain:xn--strae-oqa.de"),
    ],
)
def test_nested_and_prefixed_copies_name_their_site_or_none(url: str, origin: str | None) -> None:
    """Section 5 step 3: a copy is its site's origin or none, never another site's."""
    assert domain_origin(url) == origin


@pytest.mark.parametrize(
    "extra", ["\u00ad", "\u200b", "\u200c", "\u200d", "\u0301", "\u1e9e", "\uff33"]
)
@pytest.mark.parametrize("letter", ["\u00df", "\u03c2"])
def test_a_kept_letter_beside_other_characters_has_one_stable_origin(
    letter: str, extra: str
) -> None:
    """Section 5: the address, its recorded form and the typed key agree, and the key loads."""
    for host in (f"a{letter}{extra}b.de", f"{extra}a{letter}.gr", f"a{extra}{letter}.co.uk"):
        url = f"https://{host}/x"
        origin = domain_origin(url)
        assert origin is not None
        assert domain_origin(ascii_url(url)) == origin
        assert normalize_origin(f"domain:{host}") == origin
        assert check_origin(origin) == origin


def test_an_open_redirect_onto_the_viewer_in_capitals_is_found() -> None:
    """ADR-0025 section 5: the step onto `/AMP/S/` is a step onto the named site."""
    named = "https://b-site.org/story"
    item = {
        "requested_url": f"https://a-site.org/out?url={named}",
        "redirects": ["https://www.google.com/AMP/S/b-site.org/story"],
        "final_url": named,
    }
    assert open_redirect(item) == "a-site.org"
