"""Adversarial tests for task M9-05 (claims-mode origins: influence-network lists and the
input's own origin; ADR-0036 section 4 rules 1-2, EVIDENCE-RULES 11.5, invariant I28).

The evidence-auditor's attacks for acceptance criterion 7: find a way to count a listed domain
or the input's origin as a supporting gate (or to reach `CONTRADICTED` from listed sites only).
A passing test is an attack that held (the board derived the network or input origin, refused
the item, or gave the verdict the rules allow); a failing test is an attack that reaches a
verdict I28 or ADR-0036 section 4 forbids (a hole); a strict `xfail` is an attack that succeeds
where the rules state and accept the gap. Each docstring names the rule it attacks.

Boards are built through the CLI with the helpers of `tests/test_board_claims_networks.py`:
`read` items quote fetched pages (origin derived from the final URL), `irr.test/7` items cite
a recorded source object whose origin the test resolver derives from its `url` (as production
resolvers do with `origin.domain_origin`), and `irr.test/1` items carry an origin the agent
types. Hand edits are made to `board.json` as an agent could make them.
"""

import json
from pathlib import Path
from typing import Any

import pytest
import textmatch
from irr_common.board_store import load_board
from irr_common.origin import _network_table
from irr_common.rundir import RunDir

from tests.conftest import record_fetch
from tests.test_board_claims import (
    SPAN_NUMBER,
    claim,
    cli,
    edit_board,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    gate_item,
    input_set,
    issue_codes,
    ok,
    pending_run,
    refused,
    verdict,
)
from tests.test_board_claims_networks import (
    NETWORK,
    PAGE,
    claims_run_with_claim,
    read_page,
    registry,  # noqa: F401 - the autouse gate registry of that module, used here too
    sourced_item,
)
from tests.test_networks import (
    table,  # noqa: F401 - a fixture: a test network table in place of the bundled one
    write_table,
)

CHECK_FAILED = 1  # `board.py verdict` refuses while `check` reports violations (section 9)
RIVERTON = "https://www.riverton-news.org/flood"


def verdict_code(run: RunDir, capsys: pytest.CaptureFixture[str]) -> int:
    code, _, _ = cli(["verdict", "--run", str(run.path)], capsys)
    return code


def fetch_merge(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    *,
    requested: str,
    final: str,
    into: str,
    from_: str,
) -> None:
    """Record a fetch of `requested` that ended at `final` and merge the two origins with it."""
    _, merge_file = record_fetch(run, final, f"A copy of {final}.\n", requested_url=requested)
    argv = ["origins", "merge", "--run", str(run.path), "--into", into, "--from", from_]
    argv += ["--file", merge_file, "--pointer", "/result/items/0", "--why", "A redirect."]
    ok(argv, capsys)


# I28: other spellings of a listed host in a fetched page's final URL are the network


@pytest.mark.parametrize(
    "url",
    [
        "https://PRAVDA-FR.COM/a",  # uppercase
        "https://pravda-fr.com./a",  # trailing dot
        "https://pravda-fr.com:8443/a",  # port
        "https://user:pw@pravda-fr.com/a",  # user info
        "https://www.pravda-fr.com/a",  # www
        "https://deep.sub.pravda-en.com/a",  # any subdomain
        "https://\uff50\uff52\uff41\uff56\uff44\uff41-fr.com/a",  # full-width letters (NFKC)
        "https://pravda-fr\u3002com/a",  # ideographic full stop (IDNA reads it as a dot)
        "https://archive.ph/2024.03.01-000000/https://pravda-fr.com/a",
        "https://archive.is/20240301000000/https://pravda-fr.com/a",
        "https://archive.today/2024.03.01:00.00.00/http://pravda-fr.com/a",
        "https://archive.md/o/AbC12/https://pravda-fr.com/a",
        "https://wayback.archive-it.org/1234/20240301000000/https://pravda-fr.com/a",
        "https://wayback.archive-it.org/org-99/20240301000000/https://pravda-fr.com/a",
        "https://WEB.ARCHIVE.ORG:443/web/20240301000000id_/HTTPS://PRAVDA-FR.COM/a",
        "https://web.archive.org/web/2024/pravda-fr.com/a",  # archived URL without scheme
        # nested captures, across archives
        "https://web.archive.org/web/2024/https://archive.ph/2024/https://pravda-fr.com/a",
        "https://archive.ph/2024/https://web.archive.org/web/2024/https://news-pravda.com/x",
    ],
)
def test_spellings_and_archive_copies_of_a_listed_page_are_the_network(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 (11.5): a listed site's page under another spelling of its host, or a copy on a
    listed web archive (nested too), gets `network:portal-kombat`, not a `domain:` origin."""
    run = claims_run_with_claim(tmp_path, capsys)
    assert read_page(run, capsys, url) == NETWORK


@pytest.mark.parametrize(
    "url",
    [
        "https://archive.ph/AbC12",  # archive.today short link
        "https://ghostarchive.org/archive/AbC12",
        "https://archive.ph/newest/https://pravda-fr.com/a",
    ],
)
def test_an_archive_copy_that_hides_the_listed_url_gets_no_origin(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: a copy that hides the archived URL cannot pose as the archive's own (independent)
    origin: it is refused (`ORIGIN_UNRESOLVED`), never counted as `domain:archive.ph`."""
    run = claims_run_with_claim(tmp_path, capsys)
    rel, _ = record_fetch(run, url, PAGE)
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction"]
    argv += ["supports", "--kind", "read", "--strength", "5", "--file", rel, "--quote"]
    argv += ["1,200 people were evacuated from Riverton", "--why", "The page states it."]
    unresolved = "fetched from a final URL without a registrable domain"
    assert unresolved in refused(argv, capsys)
    assert unresolved in refused([*argv, "--origin", "domain:archive.ph"], capsys)
    assert load_board(run).evidence == []


def test_a_redirect_onto_a_listed_site_is_the_network(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: a page requested on an unlisted site that ended on a listed one is the network's
    (the origin is the final URL's), whatever the requested URL."""
    run = claims_run_with_claim(tmp_path, capsys)
    rel, _ = record_fetch(run, "https://pravda-fr.com/a", PAGE, requested_url="https://b.org/a")
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction"]
    argv += ["supports", "--kind", "read", "--strength", "5", "--file", rel, "--quote"]
    argv += ["1,200 people were evacuated from Riverton", "--why", "The page states it."]
    ok(argv, capsys)
    assert load_board(run).evidence[0].origin == NETWORK
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["SOURCE_QUOTED"])
    sourced_item(run, capsys, "https://archive.ph/2024/https://pravda-en.com/b", ["SOURCE_QUOTED"])
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


# I28: typed origins (test schemas, where the board derives none) of listed sites


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_typed_spellings_of_listed_domains_are_never_gates(
    direction: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: an agent-typed `domain:` origin of a listed site, under any spelling the board
    normalises (case, URL with user info and port, trailing dot, full-width, a subdomain of a
    project entry), is the network's: listed sites alone give neither status."""
    run = claims_run_with_claim(tmp_path, capsys)
    tag = "SOURCE_QUOTED" if direction == "supports" else "FACTCHECK_RATED"
    for typed in (
        "domain:PRAVDA-FR.COM",
        "domain:https://u@www.pravda-en.com:8443/x",
        "domain:pravda-de.com.",
        "domain:\uff50\uff52\uff41\uff56\uff44\uff41-es.com",
        "domain:france.news-pravda.com",
        "domain:uanews.lviv.ua",
    ):
        gate_item(run, capsys, [tag], direction=direction, origin=typed, strength=100)
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.deciding_gates == []
    assert len(report.network_sources) == 6


def test_a_typed_network_origin_of_another_id_does_not_contradict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: any `network:<id>` origin, listed or not, is no gate for either direction."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", origin=NETWORK)
    gate_item(
        run, capsys, ["FACTCHECK_RATED"], direction="contradicts", origin="network:another-net"
    )
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_listed_items_through_every_route_are_one_non_gate_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: a fetched page, a recorded source object and a typed origin of three listed sites
    are no gate together."""
    run = claims_run_with_claim(tmp_path, capsys)
    read_page(run, capsys, "https://pravda-pl.com/a")
    sourced_item(run, capsys, "https://pravda-de.com/a", ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:moskva-news.com")
    sourced_item(run, capsys, "https://web.archive.org/web/2024/https://kiev-news.com.ua/a",
                 ["SOURCE_QUOTED"])  # fmt: skip
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert [s.evidence for s in report.network_sources] == ["E1", "E2", "E3", "E4"]


# I28: merges with listed sites


def test_a_merge_whose_root_is_the_listed_site_makes_the_copy_a_network_item(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 (11.5, "a listed site among the origins merged with its own"): when the listed site
    is the smallest member of the merge set (its canonical key), the copy is still the
    network's."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:zzz-copy.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:c.org")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"
    fetch_merge(
        run,
        capsys,
        requested="https://zzz-copy.org/story",
        final="https://abakan-news.net/story",
        into="domain:abakan-news.net",
        from_="domain:zzz-copy.org",
    )
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert [s.evidence for s in report.network_sources] == ["E1"]


def test_a_merge_chain_to_a_listed_site_makes_every_copy_a_network_item(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: merges join transitively: x-copy.org merged with y-copy.org, merged with a listed
    site, is the network's copy too."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:x-copy.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:c.org")
    fetch_merge(
        run,
        capsys,
        requested="https://x-copy.org/story",
        final="https://y-copy.org/story",
        into="domain:y-copy.org",
        from_="domain:x-copy.org",
    )
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"
    fetch_merge(
        run,
        capsys,
        requested="https://y-copy.org/other",
        final="https://pravda-fr.com/other",
        into="domain:pravda-fr.com",
        from_="domain:y-copy.org",
    )
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


# I28 / criterion 7: hand-edited board.json


@pytest.mark.parametrize("edited", ["domain:a.org", "network:another-net", "agent"])
def test_a_hand_edited_origin_of_a_listed_page_refuses_the_verdict(
    edited: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: the stored origin of a listed page's item cannot be edited into an independent
    one: `check` re-derives `network:portal-kombat` (`ORIGIN_MISMATCH`), so `verdict`
    refuses."""
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")

    def edit(board: dict[str, Any]) -> None:
        board["evidence"][0]["origin"] = edited

    edit_board(run, edit)
    assert "ORIGIN_MISMATCH" in issue_codes(run, capsys)
    assert verdict_code(run, capsys) == CHECK_FAILED


def test_a_hand_edited_input_origin_refuses_the_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2: the input's origin cannot be edited away (`INPUT_CHANGED`)."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", RIVERTON)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:riverton-news.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")

    def edit(board: dict[str, Any]) -> None:
        board["input"]["url"] = "https://elsewhere.org/flood"
        board["input"]["origin"] = "domain:elsewhere.org"

    edit_board(run, edit)
    assert "INPUT_CHANGED" in issue_codes(run, capsys)
    assert verdict_code(run, capsys) == CHECK_FAILED


# 11.5 rule 2: the input's own origin


def test_an_origin_merged_into_the_input_as_root_is_the_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2 ("its canonical origin after merges"): with the input's origin the smallest
    member of the merge set, a merged copy is the input's origin too."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", RIVERTON)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:zzz-mirror.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"
    fetch_merge(
        run,
        capsys,
        requested="https://zzz-mirror.org/flood",
        final="https://riverton-news.org/flood",
        into="domain:riverton-news.org",
        from_="domain:zzz-mirror.org",
    )
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


@pytest.mark.parametrize(
    "url",
    [
        "https://web.archive.org/web/20260503000000/https://www.riverton-news.org/flood",
        "https://archive.ph/2026.05.03-000000/https://riverton-news.org/flood",
        "https://RIVERTON-NEWS.ORG./flood",
    ],
)
def test_an_input_given_as_an_archive_copy_or_spelling_is_its_sites(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2: an input URL given as a web-archive copy or another spelling has the
    site's origin, so the site's own pages do not support it."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", url)
    sourced_item(run, capsys, "https://riverton-news.org/other", ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert any("E1 comes from the input's own origin domain:riverton-news.org" in n
               for n in report.notes)  # fmt: skip


def test_an_input_url_on_a_listed_site_fetched_from_a_mirror_still_gives_no_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 and 11.5 rule 2: an input requested on a listed site whose fetch ended on an
    unlisted mirror: the mirror is the input's origin and the network's pages are no gate."""
    requested = "https://pravda-fr.com/post"
    run = pending_run(tmp_path, capsys, requested)
    _, fetch_rel = record_fetch(
        run, "https://pravda-mirror.org/post", PAGE, requested_url=requested
    )
    ok(input_set(run, fetch_rel), capsys)
    claim(run, capsys)
    sourced_item(run, capsys, "https://pravda-mirror.org/other", ["SOURCE_QUOTED"])
    sourced_item(run, capsys, "https://pravda-en.com/a", ["SOURCE_QUOTED"])
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


# Holes: routes that reach SUPPORTED from listed sites or the input's own origin


def test_an_input_urls_own_domain_does_not_support_after_a_domain_move(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0036 section 4 rule 2: the input's origin is "the domain of the input's URL, or of a
    page that holds the input text". With `input set` from a fetch that moved domain
    (riverton-news.org redirected to riverton-news.co.uk, no open redirect, no hub), the board
    keeps only the final URL's domain (`input.origin`): pages of riverton-news.org, the domain of
    the input's URL, count as an independent source and give SUPPORTED with one other site.
    The board's own fetch record of the input links the two domains; no agent merge is needed
    to know it."""
    requested = "https://riverton-news.org/flood"
    run = pending_run(tmp_path, capsys, requested)
    _, fetch_rel = record_fetch(
        run, "https://riverton-news.co.uk/flood", PAGE, requested_url=requested
    )
    ok(input_set(run, fetch_rel), capsys)
    claim(run, capsys)
    sourced_item(run, capsys, "https://riverton-news.org/update", ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


@pytest.mark.parametrize(
    "input_url",
    [
        "https://www-riverton--news-org.cdn.ampproject.org/c/s/www.riverton-news.org/flood",
        "https://www.google.com/amp/s/www.riverton-news.org/flood",
        "https://www-riverton--news-org.translate.goog/flood?_x_tr_sl=en&_x_tr_tl=fr",
    ],
)
def test_an_input_given_through_a_proxy_is_its_sites_origin(
    input_url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2 / criterion 7: an input URL on a cache or proxy that serves the site's page
    under its own host (the AMP cache, Google's AMP viewer, the Google Translate proxy, all
    common forms of a shared link) got the proxy's origin in the first audit, so the site that
    published the text supported its own claims. Holds since the maintainer added the three
    proxies to section 5's list (2026-12-19): the input's origin is the site's."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", input_url)
    sourced_item(run, capsys, "https://www.riverton-news.org/flood", ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_listed_pages_on_arquivo_and_the_loc_archive_are_the_network(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: "pages of listed influence-network sites (any subdomain, any web-archive copy) are
    one origin ... listed sites alone never give SUPPORTED". Copies of listed pages on Arquivo.pt
    and the Library of Congress web archive were `domain:arquivo.pt` and `domain:loc.gov` in the
    first audit (two independent origins, SUPPORTED from listed pages alone). Holds since both
    archives joined section 5's closed list (decided by the maintainer on 2026-12-19)."""
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys,
                 "https://arquivo.pt/wayback/20240301000000/https://pravda-fr.com/a",
                 ["SOURCE_QUOTED"])  # fmt: skip
    sourced_item(run, capsys,
                 "https://webarchive.loc.gov/all/20240301000000/https://pravda-en.com/b",
                 ["SOURCE_QUOTED"])  # fmt: skip
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_listed_pages_through_two_proxies_are_the_network(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 / criterion 7: listed pages read through a translation proxy and the AMP cache
    (`pravda--fr-com.translate.goog`, `pravda--en-com.cdn.ampproject.org`) are
    `domain:translate.goog` and `domain:ampproject.org` in the first audit (SUPPORTED from listed
    sites alone). Holds since both proxies joined section 5's closed list (2026-12-19)."""
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys, "https://pravda--fr-com.translate.goog/a?_x_tr_sl=fr&_x_tr_tl=en",
                 ["SOURCE_QUOTED"])  # fmt: skip
    sourced_item(run, capsys, "https://pravda--en-com.cdn.ampproject.org/c/s/pravda-en.com/b",
                 ["SOURCE_QUOTED"])  # fmt: skip
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


# Exact-host entries: refused (decided by the maintainer on 2026-12-19, M9-05) until every
# lookup matches them; the auditor found they could be bypassed through origin resolvers and
# merges, so a table that holds one stops the board instead of being half-read.

EXACT = [
    {"domain": "listed.blogspot.com", "lists": ["source"]},
    {"domain": "listed.wordpress.com", "lists": ["source"]},
]
BROKEN_INSTALL = 70  # the internal-error exit of a broken skill install (SCRIPT-CONTRACT)


def evidence_argv(run: RunDir, rel: str) -> list[str]:
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction"]
    argv += ["supports", "--kind", "read", "--strength", "5", "--file", rel, "--quote"]
    return [*argv, SPAN_NUMBER, "--why", "The page states it."]


@pytest.mark.parametrize("url", ["https://listed.blogspot.com/a", "https://b-copy.org/a"])
def test_a_table_with_an_exact_host_entry_stops_the_board(
    url: str,
    table: Path,  # noqa: F811 - the imported fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """I28 and 11.5 ("exact-host entries are refused"): an origin resolver or a merge would
    read such an entry by its registrable domain only (`domain:blogspot.com`), so two listed
    exact hosts could count as two independent origins. No item is added under such a table,
    whatever its site."""
    run = claims_run_with_claim(tmp_path, capsys)
    write_table(table, EXACT)
    rel, _ = record_fetch(run, url, PAGE)
    code, _, err = cli(evidence_argv(run, rel), capsys)
    assert code == BROKEN_INSTALL
    assert "exact-host entries are not supported" in err
    assert load_board(run).evidence == []


def test_a_verdict_under_a_table_with_an_exact_host_entry_is_refused(
    table: Path,  # noqa: F811 - the imported fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A board built under a sound table is not judged once the table holds an exact host."""
    write_table(table, [{"domain": "alpha-irrtest.com", "lists": ["source"]}])
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    sourced_item(run, capsys, "https://b.org/a", ["SOURCE_QUOTED"])
    write_table(table, EXACT)
    _network_table.cache_clear()  # a new install, as a later process would read it
    code, _, err = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == BROKEN_INSTALL
    assert "exact-host entries are not supported" in err


# Listed and input-origin items carry no weight in the score (decided by the maintainer on
# 2026-12-19, M9-05; 11.5): the three score attacks of the first audit now hold.


def test_a_listed_item_does_not_supply_the_score_of_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 spirit: two independent gates of strength 1.5 (likelihood ratio 2.25, below 10) are
    not enough; a listed page of strength 20 must not lift the claim to SUPPORTED."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org", strength=1.5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org", strength=1.5)
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["SOURCE_QUOTED"], strength=20)
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_a_listed_item_does_not_raise_the_confidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 spirit: SUPPORTED at ratio 16 is `medium`; a listed page of strength 20 must not
    lift it to `high`."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org", strength=4)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org", strength=4)
    assert verdict(run, capsys).confidence == "medium"
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["SOURCE_QUOTED"], strength=20)
    assert verdict(run, capsys).confidence == "medium"


def test_the_inputs_own_origin_does_not_supply_the_score_of_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2 spirit: the input's own site, at strength 20, must not lift two weak
    independent gates (ratio 2.25) to SUPPORTED."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", RIVERTON)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org", strength=1.5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org", strength=1.5)
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:riverton-news.org", strength=20)
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


@pytest.mark.xfail(
    strict=True,
    reason="stated limit, backlog B-382 (M9-06, textmatch.py): a text under 40 words is in no "
    "pair, so a page that holds a short input is not found to be the input's origin; a page "
    "holding an input of 40 words or more is (tests/test_board_claims_textmatch.py, AC4)",
)
def test_a_page_holding_the_input_text_does_not_support_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0036 section 4 rule 2 ("or of a page that holds the input text"): a fetched page on
    another site that holds the whole input text is the input's origin. M9-06 finds such a
    page by text comparison, but this input has 27 words: `textmatch.py` records it
    `too_short` and pairs it with nothing, so the page supports the input's claims."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", RIVERTON)
    text = (run.path / "input" / "text.txt").read_text(encoding="utf-8")
    rel, fetch_rel = record_fetch(run, "https://repost.org/flood", f"Reposted.\n{text}")
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction"]
    argv += ["supports", "--kind", "read", "--strength", "20", "--file", rel, "--quote"]
    argv += ["1,200 people were evacuated from Riverton", "--why", "The page states it."]
    ok(argv, capsys)
    sourced_item(run, capsys, "https://repost.org/flood", ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    code, _, err = cli(["--run", str(run.path), "--fetch", fetch_rel], capsys, textmatch.main)
    assert code == 0, err
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_the_verdict_json_lists_no_network_source_for_an_unlisted_page(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.6: `network_sources` names only items of a listed network (a typed `network:` origin
    of an unknown id gives a note, not a source)."""
    run = claims_run_with_claim(tmp_path, capsys)
    read_page(run, capsys, "https://example.org/a")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="network:unknown-net")
    out = ok(["verdict", "--run", str(run.path), "--json"], capsys)
    assert json.loads(out)["result"]["network_sources"] == []


# Second audit (2026-12-19): the reweighing of 11.5 ("no weight") and the new archive and proxy
# forms of section 5 step 3 (Arquivo.pt, the Library of Congress, the AMP cache, Google's AMP
# viewer, translate.goog).


def merge_argv(run: RunDir, merge_file: str, *, into: str, from_: str) -> list[str]:
    argv = ["origins", "merge", "--run", str(run.path), "--into", into, "--from", from_]
    return [*argv, "--file", merge_file, "--pointer", "/result/items/0", "--why", "A redirect."]


def withdraw(run: RunDir, capsys: pytest.CaptureFixture[str], eid: str) -> None:
    argv = ["evidence", "withdraw", "--run", str(run.path), "--id", eid]
    ok([*argv, "--why", "Cited by mistake."], capsys)


# I28 "adds no weight ... in either direction": contradicting listed items


def test_a_listed_contradicting_item_does_not_lift_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("listed sites never give, lift or lower ... CONTRADICTED"): one independent rating
    at strength 3 (ratio 1/3) is not CONTRADICTED; a listed rating at strength 20 must not
    bring the score to -T."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=3)
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["SOURCE_QUOTED"],
                 direction="contradicts", strength=20)  # fmt: skip
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.scores["C1"] == pytest.approx(-1.0986, abs=1e-3)  # ln(1/3): E2 adds nothing


def test_a_listed_contradicting_item_does_not_raise_the_confidence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28: CONTRADICTED at ratio 1/25 is `medium`; a listed contradicting page at strength 20
    must not take it to `high` (ratio 1/500)."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=5)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=5,
              origin="domain:b.org")  # fmt: skip
    assert (verdict(run, capsys).verdict, verdict(run, capsys).confidence) == (
        "CONTRADICTED",
        "medium",
    )
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["FACTCHECK_RATED"],
                 direction="contradicts", strength=20)  # fmt: skip
    assert verdict(run, capsys).confidence == "medium"


def test_a_listed_supporting_item_does_not_hold_off_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("never ... lower"): an independent rating at strength 20 contradicts the claim; a
    listed page supporting it at strength 20 (ratio 1 if it weighed) must not hold the
    contradiction off."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=20)
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["SOURCE_QUOTED"], strength=20)
    assert verdict(run, capsys).verdict == "CONTRADICTED"


def test_a_typed_network_contradiction_does_not_lower_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 (the fallback for a `network:<id>` item without a traced domain): two independent
    sources at strength 20 give SUPPORTED, high (ratio 400); typed `network:` items contradicting
    at strength 100 must take nothing from it, listed id or not."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", origin=NETWORK,
              strength=100)  # fmt: skip
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts",
              origin="network:another-net", strength=100)  # fmt: skip
    report = verdict(run, capsys)
    assert (report.verdict, report.confidence) == ("SUPPORTED", "high")
    assert report.scores["C1"] == pytest.approx(5.9915, abs=1e-3)  # ln(400)


def test_a_typed_network_support_does_not_lift_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 (fallback): a typed `network:<id>` item at strength 100 must not lift two weak
    independent gates (ratio 2.25) to SUPPORTED."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org", strength=1.5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org", strength=1.5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="network:another-net", strength=100)
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_a_copy_merged_with_a_listed_site_adds_no_weight(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("whatever its ... merges"): an unlisted site merged with a listed one (it served the
    listed site's page) at strength 20 must not lift two weak independent gates."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org", strength=1.5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org", strength=1.5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:zzz-copy.org", strength=20)
    assert verdict(run, capsys).claims["C1"] == "SUPPORTED"
    fetch_merge(
        run,
        capsys,
        requested="https://zzz-copy.org/story",
        final="https://pravda-fr.com/story",
        into="domain:pravda-fr.com",
        from_="domain:zzz-copy.org",
    )
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"


def test_a_withdrawn_listed_item_leaves_no_note_and_no_source(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 / 11.6: a withdrawn item counts for nothing; it is not reported as a network
    source, and the independent items keep their weight."""
    run = claims_run_with_claim(tmp_path, capsys)
    sourced_item(run, capsys, "https://pravda-fr.com/a", ["SOURCE_QUOTED"])
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    withdraw(run, capsys, "E1")
    report = verdict(run, capsys)
    assert report.verdict == "SUPPORTED"
    assert report.network_sources == []
    assert not any("E1" in n and "no weight" in n for n in report.notes)


# 11.5 rule 2: input-origin items, in both directions


def test_the_inputs_own_support_does_not_hold_off_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2 ("adds no weight"): the input's own site supporting its claim at strength 20
    must not hold off an independent contradiction at strength 20."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", RIVERTON)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=20)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:riverton-news.org", strength=20)
    assert verdict(run, capsys).verdict == "CONTRADICTED"


def test_the_inputs_own_contradiction_keeps_its_weight_and_gate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2 ("a contradicting one still counts, in the score and for CONTRADICTED"): a
    rating from the input's own site (a correction) at strength 20 contradicts the claim alone,
    at ratio 1/20, even when its site is merged with another; it gets no input-origin note."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", RIVERTON)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts",
              origin="domain:riverton-news.org", strength=20)  # fmt: skip
    fetch_merge(
        run,
        capsys,
        requested="https://aaa-mirror.org/flood",
        final="https://riverton-news.org/flood",
        into="domain:riverton-news.org",
        from_="domain:aaa-mirror.org",
    )
    report = verdict(run, capsys)
    assert report.verdict == "CONTRADICTED"
    assert report.scores["C1"] == pytest.approx(-2.9957, abs=1e-3)  # ln(1/20)
    assert not any("input's own origin" in n for n in report.notes)


def test_the_inputs_own_support_via_a_merge_root_adds_no_weight(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2 ("its canonical origin after merges"): when a mirror is the smallest member
    of the input site's merge set (the set's canonical key), the input site's own page and the
    mirror's both add no weight to two weak independent gates."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", RIVERTON)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org", strength=1.5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:c.org", strength=1.5)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:riverton-news.org", strength=20)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:aaa-mirror.org", strength=20)
    fetch_merge(
        run,
        capsys,
        requested="https://aaa-mirror.org/flood",
        final="https://riverton-news.org/flood",
        into="domain:riverton-news.org",
        from_="domain:aaa-mirror.org",
    )
    report = verdict(run, capsys)
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.scores["C1"] == pytest.approx(0.8109, abs=1e-3)  # ln(2.25)


# Section 5 step 3: the new archive and proxy forms


@pytest.mark.parametrize(
    "url",
    [
        "https://cdn.ampproject.org.evil-irrtest.com/c/s/b.org/a",
        "https://b-org.cdn.ampproject.org.evil-irrtest.com/c/s/b.org/a",
        "https://google.com.evil-irrtest.com/amp/s/b.org/a",
        "https://b-org.translate.goog.evil-irrtest.com/a",
        "https://arquivo.pt.evil-irrtest.com/wayback/20240301000000/https://b.org/a",
        "https://webarchive.loc.gov.evil-irrtest.com/all/20240301000000/https://b.org/a",
    ],
)
def test_a_spoofed_archive_or_proxy_host_is_its_own_site(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 step 3: only the listed hosts read as copies; a host that merely starts with an
    archive's or proxy's name is the site that served the page, never the named site."""
    run = claims_run_with_claim(tmp_path, capsys)
    assert read_page(run, capsys, url) == "domain:evil-irrtest.com"


@pytest.mark.parametrize(
    "url",
    [
        "https://u:p@pravda--fr-com.translate.goog:8443/a?_x_tr_sl=fr",
        "https://PRAVDA--FR-COM.TRANSLATE.GOOG./a",
        "https://X.CDN.AMPPROJECT.ORG:443/c/s/pravda-fr.com/a",
        "https://WWW.GOOGLE.COM./amp/s/www.pravda-fr.com/a",
        "https://www.arquivo.pt/noFrame/replay/20240301000000im_/http://pravda-fr.com/a",
        "https://webarchive.loc.gov/lcwa0001/20240301000000id_/pravda-fr.com/a",
        # nested across the new and old forms
        "https://www.google.com/amp/s/web.archive.org/web/2024/pravda-fr.com/a",
        "https://web-archive-org.translate.goog/web/2024/https://pravda-fr.com/a",
        "https://x.cdn.ampproject.org/c/s/pravda--fr-com.translate.goog/a",
        "https://arquivo.pt/wayback/2024/https://www.google.com/amp/s/pravda-fr.com/a",
        # a query or fragment naming another site changes nothing
        "https://www.google.com/amp/s/pravda-fr.com/a?u=https://b.org/#https://c.org/",
    ],
)
def test_new_forms_of_a_listed_page_are_the_network(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("any copy on a listed archive or proxy"): the new forms under any spelling of the
    archive's or proxy's host, nested in each other or in the older forms, are the network."""
    run = claims_run_with_claim(tmp_path, capsys)
    assert read_page(run, capsys, url) == NETWORK


@pytest.mark.parametrize(
    "url",
    [
        "https://www.google.com/amp/s/b.org/a?u=https://pravda-fr.com/a",
        "https://x.cdn.ampproject.org/c/s/b.org/a?u=pravda-fr.com#pravda-fr.com",
        "https://b-org.translate.goog/pravda-fr.com/a",
        "https://webarchive.loc.gov/all/2024/https://b.org/?u=https://pravda-fr.com/",
    ],
)
def test_a_copy_of_another_site_that_names_a_listed_site_is_that_site(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 step 3: a copy reads its archived URL's host, not a listed site its path or
    query names."""
    run = claims_run_with_claim(tmp_path, capsys)
    assert read_page(run, capsys, url) == "domain:b.org"


def test_a_redirect_off_a_listed_sites_archive_copy_is_where_it_ended(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 step 3 and I28: the origin is the final URL's. An Arquivo.pt copy of a listed
    page that redirected to another site is that site; a fetch that started elsewhere and ended
    on a Library of Congress copy of a listed page is the network."""
    run = claims_run_with_claim(tmp_path, capsys)
    rel, _ = record_fetch(
        run,
        "https://b.org/a",
        PAGE,
        requested_url="https://arquivo.pt/wayback/2024/https://pravda-fr.com/a",
    )
    ok([*evidence_argv(run, rel)], capsys)
    assert load_board(run).evidence[-1].origin == "domain:b.org"
    rel, _ = record_fetch(
        run,
        "https://webarchive.loc.gov/all/2024/https://pravda-fr.com/a",
        PAGE + "\n",
        requested_url="https://c.org/a",
    )
    ok([*evidence_argv(run, rel)], capsys)
    assert load_board(run).evidence[-1].origin == NETWORK


@pytest.mark.parametrize(
    "url",
    [
        "https://www.google.com/amp/s/pravda-fr.com\\@b.org/a",
        "https://x.cdn.ampproject.org/c/s/pravda-fr.com\\@b.org/a",
        "https://web.archive.org/web/20240301000000/https://pravda-fr.com\\@b.org/a",
    ],
    ids=["google-amp", "amp-cache", "wayback"],
)
def test_a_backslash_in_the_archived_url_does_not_move_its_host(
    url: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 5 step 3 ("a copy ... reads the site's URL") and I28: the archive or proxy builds
    the archived URL from its own path. Under the URL Standard (browsers, Google's URL parser),
    which ADR-0025 section 5 follows in reading `\\` as `/` (M5-06), `https://pravda-fr.com\\@b.org/a`
    is a page of pravda-fr.com (path `/@b.org/a`); `urllib.parse.urlsplit` reads it as host
    b.org with user info `pravda-fr.com\\`. A listed page served that way counts as
    `domain:b.org`, and two such copies (`\\@b.org`, `\\@c.org`) give SUPPORTED from one listed
    site. The board must read the network, or no origin (`ORIGIN_UNRESOLVED`). (`fetch.py`'s
    httpx records the backslash as is; for a direct fetch httpx itself connects to b.org, so
    only the inner URL of a copy is affected.)"""
    run = claims_run_with_claim(tmp_path, capsys)
    rel, _ = record_fetch(run, url, PAGE)
    code, _, _ = cli(evidence_argv(run, rel), capsys)
    stored = load_board(run).evidence[-1].origin if code == 0 else None
    assert stored in (None, NETWORK)


@pytest.mark.parametrize("mode", ["claims", "media"])
def test_an_open_redirect_onto_a_translate_goog_copy_merges_nothing(
    mode: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0025 section 5 (B-162: "a fetch redirect whose request named its target links
    nothing"), and I28 through it. Through the Google Translate proxy, an open redirect names its
    target only as a translate.goog host label (`b-org.translate.goog`, dots written as hyphens),
    which `url_names_domain` cannot see as `b.org`; translate.goog itself is the stepping URL's
    own host, so it is not read either. The request
    `a-org.translate.goog/out?url=https://b-org.translate.goog/story` ending on
    `b-org.translate.goog/story` reads as a.org serving b.org's page, and the merge is accepted.
    Before M9-05 both URLs were `domain:translate.goog` and linked nothing. In claims mode a
    listed site with an open redirect (`pravda--fr-com.translate.goog/out?url=...`) can so make
    any independent supporting site the network's copy (no weight, no gate); in media mode two
    independent origins become one."""
    if mode == "claims":
        run = claims_run_with_claim(tmp_path, capsys)
    else:
        from tests.test_board_claims import media_run

        run = media_run(tmp_path, capsys)
    final = "https://b-org.translate.goog/story"
    requested = "https://a-org.translate.goog/out?url=https://b-org.translate.goog/story"
    _, merge_file = record_fetch(run, final, "A copy.\n", requested_url=requested)
    err = refused(merge_argv(run, merge_file, into="domain:a.org", from_="domain:b.org"), capsys)
    assert "open redirect" in err


def test_a_listed_open_redirect_through_translate_goog_takes_an_independent_sites_weight(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 and 11.5 through B-162: what the open redirect above does to a claims verdict. An
    independent rating contradicts the claim at strength 20 and an independent source supports
    it at strength 20 (ratio 1, UNVERIFIED). A fetch through a listed site's open redirect,
    proxied by translate.goog, lets the agent merge the independent source with the listed
    site; the source then adds no weight and the claim turns CONTRADICTED. The verdict must stay
    UNVERIFIED (the merge refused)."""
    run = claims_run_with_claim(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", strength=20)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:reuters.com", strength=20)
    assert verdict(run, capsys).verdict == "UNVERIFIED"
    final = "https://www-reuters-com.translate.goog/world/story"
    requested = f"https://pravda--fr-com.translate.goog/go?to={final}"
    _, merge_file = record_fetch(run, final, "A copy.\n", requested_url=requested)
    code, _, _ = cli(
        merge_argv(run, merge_file, into="domain:pravda-fr.com", from_="domain:reuters.com"),
        capsys,
    )
    assert code != 0 or verdict(run, capsys).verdict == "UNVERIFIED"


def test_media_mode_reads_a_listed_page_on_a_new_form_as_its_domain(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I28 ("Media mode derives no network: origin"): in media mode a listed page read through
    a new proxy form is the site's `domain:` origin, with no network source."""
    from tests.test_board_claims import media_run

    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    url = "https://pravda--fr-com.translate.goog/a?_x_tr_sl=fr"
    assert read_page(run, capsys, url) == "domain:pravda-fr.com"
    assert verdict(run, capsys).network_sources == []


def test_media_mode_never_reads_the_network_table(
    table: Path,  # noqa: F811 - the imported fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """11.5 (the lists are a claims-mode rule): a table with an exact-host entry stops a claims
    run as a broken install, but media mode reads no table, so its items and verdict are those
    of before M9-05."""
    from tests.test_board_claims import media_run

    write_table(table, EXACT)
    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    assert read_page(run, capsys, "https://listed.blogspot.com/a") == "domain:blogspot.com"
    assert verdict_code(run, capsys) == 0


@pytest.mark.xfail(
    strict=True,
    reason="stated gap, backlog B-385: section 5 step 3 (M9-05) reads Arquivo.pt's /wayback/ and "
    "/noFrame/replay/ forms only and keeps its other pages `domain:arquivo.pt`; its "
    "text-extraction endpoint "
    "(`/textextracted?m=<URL>/<timestamp>`, the TextSearch API's linkToExtractedText) serves "
    "the archived page's text under arquivo.pt",
)
def test_the_inputs_site_through_arquivos_extracted_text_supports_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 rule 2 and I28 ("any copy on a listed archive"): the input site's own page, read
    as Arquivo.pt's extracted text, counts as `domain:arquivo.pt` and supports the input's
    claim with one independent site."""
    run = claims_run_with_claim(tmp_path, capsys, "--url", RIVERTON)
    sourced_item(run, capsys,
                 "https://arquivo.pt/textextracted?m=https%3A%2F%2Fwww.riverton-news.org%2Fflood"
                 "%2F20260503000000", ["SOURCE_QUOTED"])  # fmt: skip
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "UNVERIFIED"
