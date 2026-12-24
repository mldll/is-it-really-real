"""Adversarial tests for task M10-03 (origins of names with `ß` or `ς` and of copies on Google's
proxies; ADR-0038 sections 4-5, EVIDENCE-RULES section 5).

A passing test is an attack that held. Each docstring names the rule it attacks.
"""

from pathlib import Path

import pytest

from tests.conftest import record_fetch
from tests.test_board_claims import (
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    refused,
)
from tests.test_board_claims_networks import (
    claims_run_with_claim,
    registry,  # noqa: F401 - the autouse gate registry of that module, used here too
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
