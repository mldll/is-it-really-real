"""Adversarial tests for task M11-03 (ADR-0039 section 3, EVIDENCE-RULES section 5 step 3, 11.5):
copies on the UK Government Web Archive, Arquivo.pt's extracted text, Jina Reader and Wikiwix.

A passing test is an attack that held; those before "Attacks that held" succeeded in the audit and
were fixed. Each docstring names the rule it attacks. Addresses are
recorded as `fetch.py` records them (`urlforms.ascii_url`).
"""

from pathlib import Path

import httpx
import pytest
from irr_common.board_evidence import open_redirect, redirect_finals
from irr_common.factcheck_rules import publisher_for
from irr_common.http import HttpClient
from irr_common.offices import office_for
from irr_common.origin import (
    archived_url,
    domain_origin,
    hidden_service,
    named_site,
    network_of_url,
)
from irr_common.urlforms import ascii_url

from tests.conftest import record_fetch
from tests.test_board_claims import (
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    init_argv,
    ok,
    refused,
    text_file,
    verdict,
)
from tests.test_board_claims_networks import (
    claims_run_with_claim,
    registry,  # noqa: F401 - the autouse gate registry of that module, used here too
    sourced_item,
)

A = "https://a.org/x"
T = "20260503000000"
UK = "https://webarchive.nationalarchives.gov.uk"
UKGWA = f"{UK}/ukgwa/{T}/"
JINA = "https://r.jina.ai/"
TEXT = "https://arquivo.pt/textextracted?m="
WIKIWIX = "https://archive.wikiwix.com/cache/"
WAYBACK = "https://web.archive.org"
TRANSLATED_JINA = "https://r-jina-ai.translate.goog/"


def recorded(url: str) -> str:
    out = ascii_url(url)
    assert out is not None
    return out


def merge_argv(run_path: Path, file: str, into: str, from_: str) -> list[str]:
    argv = ["origins", "merge", "--run", str(run_path), "--into", into, "--from", from_]
    return [*argv, "--file", file, "--pointer", "/result/items/0", "--why", "A redirect."]


def page_and_copy(tmp_path: Path, capsys: pytest.CaptureFixture[str], page: str, copy: str) -> str:
    """The status of a claim supported by `page` and by its copy at `copy`, as recorded."""
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys, page, ["SOURCE_QUOTED"])
    if domain_origin(recorded(copy)) is not None:  # else refused: ORIGIN_UNRESOLVED
        sourced_item(run, capsys, recorded(copy), ["SOURCE_QUOTED"])
    return verdict(run, capsys).claims["C1"]


@pytest.mark.parametrize(
    "copy",
    [
        # typed, `\` ends the host (a.org); recorded as `%5C`, it is user info of b.org
        pytest.param(JINA + "https://a.org\\@b.org/x", id="jina-backslash"),
        pytest.param(UKGWA + "https://a.org\\@b.org/x", id="ukgwa-backslash"),
        # Jina Reader decodes the address it is given
        pytest.param(JINA + "https://a.org%2F@b.org/x", id="jina-encoded-slash"),
        # an address without its scheme, whose host is read as a scheme
        pytest.param(JINA + "a.org://b.org/x", id="jina-host-as-scheme"),
        # the same one level deeper, inside an older form
        pytest.param(f"{JINA}{WAYBACK}/web/2026/a.org://b.org/x", id="wayback-host-as-scheme"),
        pytest.param(f"{JINA}{WAYBACK}/web/2026/https://a.org%5C@b.org/x", id="wayback-userinfo"),
        pytest.param(f"{TEXT}{WAYBACK}/web/2026/https://a.org%255C@b.org/x/{T}", id="in-arquivo"),
        # third audit: a parameter that names the site only once the service has decoded it
        pytest.param(f"{JINA}{TEXT}https://b.org/x/{T}%26m={A}/{T}", id="second-m-in-jina"),
        pytest.param(
            f"{JINA}https://arquivo.pt/textextracted?x=1%26m={A}/{T}&m=https://b.org/x/{T}",
            id="first-m-in-jina",
        ),
        pytest.param(
            f"{UKGWA}https://arquivo.pt/textextracted?%256D={A}/{T}&m=https://b.org/x/{T}",
            id="encoded-m-in-ukgwa",
        ),
        pytest.param(f"{TEXT}{WAYBACK}/web/2026/https://b.org/../../../{A}/{T}", id="dots-in-m"),
        pytest.param(
            f"{JINA}{WAYBACK}/web/2026/https://b.org/.%09./.%09./.%09./{A}", id="tabs-in-dots"
        ),
    ],
)
def test_a_copy_does_not_get_another_sites_origin(
    copy: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 step 3 (`https://a.com\\@b.org/x` is a.com's page) and criterion 4: a copy of
    a.org's page is a.org's or nobody's, so the page and its copy never support a claim."""
    assert page_and_copy(tmp_path, capsys, A, copy) == "UNVERIFIED"


@pytest.mark.parametrize(
    "copy",
    [
        pytest.param(f"https://arquivo.pt/./textextracted?m={A}/{T}", id="arquivo-dot"),
        pytest.param(f"https://arquivo.pt/%2e/textextracted?m={A}/{T}", id="arquivo-encoded-dot"),
        pytest.param(f"{UK}/ukgwa/timeline/../{T}/{A}", id="ukgwa-dots"),
        pytest.param(f"https://archive.wikiwix.com/./cache/?url={A}", id="wikiwix-dot"),
        # a `?` percent-encoded, as an address inside another one can carry it
        pytest.param(f"{JINA}https://arquivo.pt/textextracted%3Fm={A}/{T}", id="arquivo-in-jina"),
        pytest.param(f"{JINA}https://archive.wikiwix.com/cache%3Furl={A}", id="wikiwix-in-jina"),
        # an older form whose separators are encoded, inside Jina Reader
        pytest.param(f"{JINA}{WAYBACK}/web%2F2026%2F{A}", id="wayback-in-jina"),
        # second audit and review: a backslash, a tab or a line break the service may clean away, an
        # address encoded twice in two services, dot segments the client and the server each resolve
        pytest.param(f"{JINA}{WAYBACK}/web\\2026\\{A}", id="wayback-backslash-in-jina"),
        pytest.param(f"{UKGWA}{WAYBACK}/web\\2026\\{A}", id="wayback-backslash-in-ukgwa"),
        pytest.param(f"{JINA}https://arquivo.pt/\\textextracted?m={A}/{T}", id="arquivo-backslash"),
        pytest.param(f"{JINA}{UK}/ukgwa\\{T}\\{A}", id="ukgwa-backslash-in-jina"),
        pytest.param(f"{JINA}https://archive.wikiwix.com/\\cache/?url={A}", id="wikiwix-backslash"),
        pytest.param(f"{JINA}{WAYBACK}/we%09b/2026/{A}", id="wayback-tab-in-jina"),
        pytest.param(f"{JINA}https://arquivo.pt/text%0Aextracted?m={A}/{T}", id="arquivo-newline"),
        pytest.param(f"{JINA}{JINA}{WAYBACK}/web%252F2026%252F{A}", id="wayback-in-two"),
        pytest.param(f"{UKGWA}{JINA}{WAYBACK}/web%252F2026%252F{A}", id="wayback-in-two-others"),
        pytest.param(f"{JINA}https://www.google.com/%61mp/s/a.org/x", id="viewer-in-jina"),
        pytest.param(f"{UK}/%2e/a%2Fb/../ukgwa/{T}/{A}", id="ukgwa-two-dots"),
        pytest.param(f"https://arquivo.pt/%2e/a%2Fb/../textextracted?m={A}/{T}", id="arquivo-two"),
        pytest.param(f"https://archive.wikiwix.com/%2e/a%2Fb/../cache/?url={A}", id="wikiwix-two"),
    ],
)
def test_a_copy_does_not_get_the_services_own_origin(
    copy: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 step 3: an address of these forms that cannot be read gives no origin, never the
    service's own, which is a second source beside the page."""
    assert page_and_copy(tmp_path, capsys, A, copy) == "UNVERIFIED"


@pytest.mark.parametrize(
    "url",
    [
        f"{JINA}https://a.org/../../../https://b.org/x",
        f"{UKGWA}https://a.org/../../../https://b.org/x",
        f"https://arquivo.pt/x/../textextracted?m=https://b.org/x/{T}",
        f"{TEXT}https://b.org/x/{T}",  # holds: nothing to resolve
    ],
)
def test_the_credited_page_is_the_one_requested(url: str, tmp_path: Path) -> None:
    """Section 5 step 3: httpx resolves `..` before it sends the request, so the server is asked
    for b.org's page, while the record (and the origin) keeps the address as typed."""
    sent: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(str(request.url))
        return httpx.Response(200, content=b"b.org's page")

    client = HttpClient(
        cache_dir=tmp_path / "c",
        transport=httpx.MockTransport(answer),
        resolver=lambda _: ["93.184.216.34"],
    )
    final = client.get(url).url
    assert domain_origin(sent[-1]) == "domain:b.org"
    assert domain_origin(recorded(final)) in ("domain:b.org", None)


@pytest.mark.parametrize("service", [JINA, UKGWA, TRANSLATED_JINA])
def test_an_open_redirect_through_an_unread_copy_on_the_same_service_merges_nothing(
    service: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0025 section 5 (B-162): a-site.org forwards to an address its request named, a copy of a
    short link that cannot be read. The step stays on the service's host, so it was not read; before
    M11-03 the record linked the service, not a-site.org, with b-site.org."""
    run = claims_run_with_claim(tmp_path, capsys)
    hop = f"{service}https%3A%2F%2Fbit.ly%2Fx"
    _, file = record_fetch(
        run, "https://b-site.org/story", "A copy.\n",
        requested_url=f"{service}https://a-site.org/go?u={hop}", redirects=[hop],
    )  # fmt: skip
    refused(merge_argv(run.path, file, "domain:a-site.org", "domain:b-site.org"), capsys)


def test_a_redirect_onto_a_copy_that_hides_its_site_still_makes_a_hub(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0023 section 1.7: the copy spells the requested site, but says the name is incomplete."""
    run = claims_run_with_claim(tmp_path, capsys)
    hidden = f"{JINA}https://a-org.translate.goog/x?_x_tr_hp=zz-"
    _, file = record_fetch(run, "https://b.org/s", "B.\n", requested_url="https://a.org/r/0")
    record_fetch(run, hidden, "Hidden.\n", requested_url="https://a.org/r/1")
    err = refused(merge_argv(run.path, file, "domain:a.org", "domain:b.org"), capsys)
    assert "hub" in err


@pytest.mark.parametrize("tail", ["go?y=1%26_x_tr_hp=l", "go?%255Fx_tr_hp=l", "go%253F_x_tr_hp=l"])
def test_a_translated_copy_that_hides_its_site_once_decoded_names_none(tail: str) -> None:
    """ADR-0038 section 5: `_x_tr_hp` says that `anfair.co.uk` is not the whole name."""
    assert domain_origin(f"{JINA}https://anfair-co-uk.translate.goog/{tail}") is None


@pytest.mark.parametrize(
    "url",
    [
        f"{TEXT}https://a.org%EF%BC%8F.b.org/x/{T}",
        f"{TEXT}https://a.org%E2%84%80.b.org/x/{T}",
        f"{JINA}https://a.org\uff0f.b.org/x",
        f"{UKGWA}{WAYBACK}/web/2026/https://a.org\uff1f.b.org/x",
        f"{JINA}https://[a.org/x",
    ],
)
def test_a_host_no_url_parser_accepts_names_no_site(url: str) -> None:
    """Fourth audit: such a host crashed `check` and `verdict` of the whole run."""
    assert domain_origin(url) is None
    assert named_site(url) == hidden_service(url)


# Attacks that held


@pytest.mark.parametrize(
    "url",
    [
        f"{TEXT}https://a.org\\@b.org/x/{T}",
        f"{TEXT}{A};m=https://b.org/{T}",
        f"{TEXT}{A}/{T}#&m=https://b.org/{T}",
        f"{TEXT}https://a.org%0A.b.org/x/{T}",
        f"{TEXT}https://a.org%EF%BC%8F@b.org/x/{T}",
        f"{TEXT}%20{A}/{T}",
        f"{JINA}https://a.org%09.b.org/x",
        f"{JINA}https://a.org%2Eb.org/x",
        f"{JINA}https://a.org?@b.org/x",
        f"{JINA}https://a.org&url=https://b.org/x",
        f"{JINA}/{A}",
        f"{JINA}view-source:{A}",
        f"{JINA}http:a.org/x",
        f"{UKGWA}/{A}",
        f"{UK}//ukgwa//{T}/{A}",
        f"{UK}/ukgwa%2F{T}%2F{A}",
        f"https://r-jina-ai.cdn.ampproject.org/c/s/r.jina.ai/{A}",
        f"https://www.google.com/amp/s/r.jina.ai/{A}",
        f"https://webarchive-nationalarchives-gov-uk.translate.goog/ukgwa/{T}/{A}",
    ],
)
def test_holds_other_spellings_are_the_site_or_none(url: str) -> None:
    """Section 5 step 3: typed and recorded, a copy is a.org's or nobody's."""
    for address in (url, recorded(url)):
        assert domain_origin(address) in ("domain:a.org", None), address


@pytest.mark.parametrize(
    "url",
    [
        JINA + TEXT + A + "/" + T,
        f"{JINA}{TEXT}https%3A%2F%2Fa.org%2Fx%2F{T}",
        f"{JINA}https://a-org.translate.goog/x?_x_tr_sl=fr&_x_tr_tl=en",
        f"{UKGWA}{WAYBACK}/web/2026/{A}",
        f"{TEXT}{JINA}{A}/{T}",
    ],
)
def test_holds_an_ordinary_copy_of_a_copy_is_the_sites(url: str) -> None:
    """Section 5 step 3: the strict reading refuses no plainly written nesting."""
    assert domain_origin(recorded(url)) == "domain:a.org"


@pytest.mark.parametrize("url", [f"{WIKIWIX}?url={A}", f"{JINA}https%3A%2F%2Fa.org", TEXT + A])
def test_holds_a_text_from_an_unread_copy_is_refused(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2: with an unknown site of its own, the text's site could support it."""
    argv = ["--mode", "claims", "--text", str(text_file(tmp_path)), "--url", url]
    refused(init_argv(tmp_path, *argv), capsys)


@pytest.mark.parametrize("form", ["{0}{2}", "{1}{2}/{3}", "{4}{2}"])
def test_holds_a_copy_is_no_office_publisher_or_escape_from_a_network(form: str) -> None:
    """11.5 (`OFFICE_RECORD`, `FACTCHECK_RATED`) and I28: a copy's address is the service's, its
    origin the site's."""

    def copy(site: str) -> str:
        return form.format(JINA, TEXT, site, T, UKGWA)

    office, checker = "https://www.ons.gov.uk/x", "https://www.snopes.com/x"
    assert office_for(office) is not None
    assert publisher_for(checker) is not None
    assert office_for(copy(office)) is None
    assert archived_url(copy(office)) == office
    assert publisher_for(copy(checker)) is None
    listed = network_of_url(copy("https://pravda-fr.com/a"))
    assert listed is not None
    assert listed.origin == "network:portal-kombat"


@pytest.mark.parametrize(
    "copy",
    [
        f"{JINA}https://b-site.org/x",
        f"{JINA}https%3A%2F%2Fb-site.org%2Fx",
        f"{WIKIWIX}?url=https://b-site.org/x",
        f"{TEXT}https%3A%2F%2Fb-site.org%2Fx%2F{T}",
        f"{UKGWA}https://b-site.org/x",
    ],
)
def test_holds_an_open_redirect_onto_a_copy_is_found(copy: str) -> None:
    """ADR-0025 section 5: a request that names the copy it steps onto, read or not, also when it
    is itself read through Jina Reader."""
    for prefix in ("", "https://web.archive.org/web/2026/"):
        item = {
            "requested_url": f"{prefix}https://a-site.org/out?url={copy}",
            "redirects": [copy],
            "final_url": "https://c-site.org/x",
        }
        assert open_redirect(item) == "a-site.org"


def test_holds_a_page_and_its_copy_make_no_hub_but_another_site_does(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0023 section 1.7: redirects of a.org to b.org and to b.org's copy are one site, so the
    merge is allowed now (as for a Wayback copy); a copy that names no site still makes a hub."""
    run = claims_run_with_claim(tmp_path, capsys)
    finals = ["https://b.org/story", f"{JINA}https://b.org/other"]
    files = [
        record_fetch(run, final, f"Page {n}.\n", requested_url=f"https://a.org/r/{n}")[1]
        for n, final in enumerate(finals)
    ]
    assert redirect_finals(run, "domain:a.org") == {"domain:b.org"}
    record_fetch(run, f"{JINA}docs", "Page 3.\n", requested_url="https://a.org/r/3")
    err = refused(merge_argv(run.path, files[0], "domain:a.org", "domain:b.org"), capsys)
    assert "hub" in err


def test_holds_a_merge_of_a_page_with_its_copy_has_nothing_to_join(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5: a site and its copy are one origin; a domain move onto a copy still links."""
    run = claims_run_with_claim(tmp_path, capsys)
    _, file = record_fetch(run, JINA + A, "A.\n", requested_url="https://old.org/x")
    refused(merge_argv(run.path, file, "domain:jina.ai", "domain:old.org"), capsys)
    ok(merge_argv(run.path, file, "domain:a.org", "domain:old.org"), capsys)
