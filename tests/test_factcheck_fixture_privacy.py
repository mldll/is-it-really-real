"""Every committed fact-check fixture passes the privacy check of
`scripts/dev/trim_factcheck_fixture.py` (M5-09): no person or claimant name, e-mail, person id,
article body, link to a post, key, inline app config, tracking, cookie, other header, media or
local path. Passing says only that no listed leak is there: free text (claims, titles,
headlines) is read by eye before a fixture is committed (M5-10)."""

from pathlib import Path

import pytest
import trim_factcheck_fixture as tf

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "http" / "factcheck"
FILES = sorted(p for p in FIXTURES.rglob("*") if p.is_file())


def test_the_check_covers_the_recorded_pages_the_answers_and_ifcn() -> None:
    names = {p.relative_to(FIXTURES).as_posix() for p in FILES}
    assert {
        "pages/fullfact-ceasefire-photo.html",
        "pages/snopes-hurricane-milton.html",
        "ifcn/signatories-2026-11-16.json",
        "README.md",
    } <= names
    assert sum(name.endswith(".body") for name in names) >= 6


@pytest.mark.parametrize("path", FILES, ids=[p.relative_to(FIXTURES).as_posix() for p in FILES])
def test_a_committed_fixture_holds_no_listed_leak(path: Path) -> None:
    assert tf.check_fixture(path) == []
