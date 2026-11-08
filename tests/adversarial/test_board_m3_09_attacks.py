"""Adversarial tests for task M3-09 (ADR-0015; EVIDENCE-RULES sections 3-5, 8.1 step 2, 8.3
step 0, 9, invariants I13 and I14).

Each test is an attack on the rules for fetched files and derived origins: a `read` item cites
a fetched `.txt` or an allowed recorded output (`READ_NOT_FETCHED`), the origin of a fetched
file or a resolvable object is derived (`ORIGIN_MISMATCH`, `ORIGIN_UNRESOLVED`), the agent's own
items carry `agent`, a merge cites one object linking both origins (`MERGE_UNSUPPORTED`) and
joins supporting items only, `META_AI` corroboration needs an outside origin, a predicate error
at add time persists (B-063), and quotes need 8 letters or digits with `No` characters kept.

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is one the rules as written allow but that defeats their stated
purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other test
is an attack that failed ("holds").

Boards are built through the library API (`add_evidence`, `add_merge`, `check_board`,
`derive_verdict`), as `board.py` does. Fetch outputs are recorded through `RunDir.write_output`
(`tests.conftest.record_fetch`), as `fetch.py` writes them; no ledger line is forged.
`irr.test/1` declares nothing (any family and origin); `irr.test/2` stands in for `irr.intake/1`
(declared origin `subject`); `irr.test/3` has no predicates (an intermediate output). The test
predicate returns the tags in the cited object's `tags` field and raises on a `boom` field.
"""

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    DetectorRuleError,
    EvidenceSpec,
    MergeSourceError,
    OriginRuleError,
    add_evidence,
    add_merge,
)
from irr_common.board_gates import (
    GateContext,
    clear_gates_for_tests,
    register_gate,
    register_origin,
)
from irr_common.board_model import Board, Evidence, GateTag, Subject, add_claim
from irr_common.board_rules import VerdictReport, derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import UntrustedText
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, record_fetched_text, write_test_output

RUN_ID = "20260304T050607Z-0123abcd"
TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"  # declared origin subject, like irr.intake/1
UPSTREAM_SCHEMA = "irr.test/3"  # no predicates: an intermediate output
QUOTE = "the photo was taken on 1 March 2026"
PAGE = f"Local news. Residents said {QUOTE} near the bridge.\n"
AI_QUOTE = "this picture was made by an AI generator"
AI_PAGE = f"Fact check: {AI_QUOTE}, the agency said.\n"


def tags_or_boom(ctx: GateContext) -> frozenset[GateTag]:
    obj = ctx.target_object
    if "boom" in obj:
        raise KeyError("digital_source_type")
    return frozenset(GateTag(t) for t in obj.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_or_boom)
    register_gate(SUBJECT_SCHEMA, tags_or_boom)
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    subject = tmp_path / "subject.jpg"
    subject.write_bytes(b"fake jpeg bytes")
    run = RunDir.create(tmp_path / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[run.copy_input(subject)], claimed_context=UntrustedText(text="X")),
    )
    board, _ = add_claim(board, "event", "A flood in X.", None)
    save_board(run, board, expected_revision=0)
    return run


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1",
        "direction": "supports",
        "kind": "read",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "quote": QUOTE,
        "origin": None,
        "why": "The page says so.",
        **fields,
    }
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, violation: str, **fields: Any) -> str:
    with pytest.raises(OriginRuleError) as caught:
        add_evidence(load_board(run), run, spec(**fields))
    assert caught.value.violation == violation, caught.value.message
    return caught.value.message


def merge(run: RunDir, into: str, from_: str, file: str, pointer: str | None) -> None:
    current = load_board(run)
    updated, _ = add_merge(current, run, into=into, from_=from_, file=file, pointer=pointer,
                           why="one serves the other's page")  # fmt: skip
    save_board(run, updated, expected_revision=current.revision)


def verdict(run: RunDir) -> VerdictReport:
    board = load_board(run)
    result, tags = check_board(board, run)
    assert not result.violations, [i.message for i in result.violations]
    return derive_verdict(board, tags, result.predicate_errors)


def meta_ai(run: RunDir, strength: float) -> None:
    """E<n>: a `computed` reading of the subject's own metadata declaring AI (origin subject)."""
    write_test_output(run, "intake/intake.json", {"tags": ["META_AI"]}, schema=SUBJECT_SCHEMA)
    add(run, target="H:ai_generated", kind="computed", file="intake/intake.json", quote=None,
        strength=strength, family="metadata")  # fmt: skip


# --- Attacks that succeed --------------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-088: "
    "ADR-0015 section 4 says all of the agent's own evidence on one target and "
    "direction forms one group per kind, but section 5 step 3 gives an observed item citing a "
    "fetched page that page's domain: one observation per fetched site is one group per site",
)
def test_observed_items_on_pages_of_many_sites_count_once_per_site(run: RunDir) -> None:
    """ADR-0015 section 4 (B-030): `observed` and `inferred` items carry `agent`, so "all of the
    agent's own evidence on one target and direction forms one group per kind"; I1/I3 spirit.

    Attack (medium): the agent fetches three unrelated pages and adds one `observed` item
    (cap 3) citing each. Step 3 of section 5 (fetched file → `domain:`) runs before step 4
    (`agent`), so the three observations carry three domain origins and form three groups:
    3 x 3 x 3 = 27. With a weak `META_AI` reading (1.5) and one weak outside corroboration
    (1.5) the ratio is 60.75 and the verdict is `AI_GENERATED`; with the agent's observations
    in one group (3) it would be 6.75, below the threshold.
    """
    meta_ai(run, 1.5)
    page = record_fetched_text(run, "https://news.example.org/check", AI_PAGE)
    add(run, target="H:ai_generated", file=page, quote=AI_QUOTE, strength=1.5)
    for site in ("a-site.com", "b-site.com", "c-site.com"):
        rel = record_fetched_text(run, f"https://{site}/gallery", f"Gallery of {site}.\n")
        item = add(run, target="H:ai_generated", kind="observed", file=rel, quote=None,
                   strength=3.0, why="The hands in the picture look rendered.")  # fmt: skip
        assert item.origin == f"domain:{site}"
    observed = [
        g for g in score_targets(load_board(run))["H:ai_generated"].groups if g.kind == "observed"
    ]
    assert verdict(run).verdict != "AI_GENERATED", [g.origin for g in observed]
    assert len(observed) == 1


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-089: "
    "a page that reflects the requested URL (a search or 404 page) gives an "
    "agent-chosen string the page's domain; a rule could refuse quotes found in the fetch "
    "item's requested or final URL",
)
def test_a_search_page_echoing_the_agents_query_corroborates_meta_ai(run: RunDir) -> None:
    """ADR-0015 section 2 ("a quote of them would give an agent-chosen string an outside
    origin") and section 6 / 8.1 step 2 (`META_AI` needs an outside source).

    Attack (medium-high): the agent fetches a news site's search page with the query
    `this picture was made by an AI generator`. The page's visible text is "No results for
    “this picture was made by an AI generator”", a fetched `.txt` with the site's derived
    origin. A `read` item quoting the agent's own query corroborates the subject's `META_AI`
    and the verdict is `AI_GENERATED`, though no outside source said anything.
    """
    meta_ai(run, 20.0)
    query = AI_QUOTE.replace(" ", "+")
    url = f"https://www.news-site.com/search?q={query}"
    text = f"Search. No results for “{AI_QUOTE}”. Try another search.\n"
    rel = record_fetched_text(run, url, text)
    item = add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=10.0)
    assert item.origin == "domain:news-site.com"
    assert verdict(run).verdict != "AI_GENERATED"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-090: "
    "ADR-0015 section 3 makes a Wayback copy domain:archive.org, so one "
    "publisher's statement and its archive copy are two origins; the copy does not redirect, so "
    "no merge can join them either",
)
def test_a_page_and_its_archive_copy_are_two_independent_origins(run: RunDir) -> None:
    """Section 1 ("items sharing an origin are not independent") and 8.2 (`SUPPORTED` needs
    supporting gate items from two distinct canonical origins).

    Attack (medium): the agent quotes one news story from its site and from its Wayback
    Machine copy. The two items carry `domain:a-news.com` and `domain:archive.org`, two
    groups and two origins, so one publisher's statement makes the event claim `SUPPORTED`
    (ratio 100). A merge cannot repair it: the archive fetch's requested and final URLs are
    both on archive.org, so no object links the two origins (`MERGE_UNSUPPORTED`).
    """
    original = "https://www.a-news.com/2026/03/flood"
    add(run, file=record_fetched_text(run, original, PAGE), strength=10.0)
    copy_url = f"https://web.archive.org/web/20260302000000/{original}"
    copy, fetch = record_fetch(run, copy_url, "Wayback Machine. " + PAGE)
    add(run, file=copy, strength=10.0)
    with pytest.raises(MergeSourceError):
        merge(run, "domain:a-news.com", "domain:archive.org", fetch, "/result/items/0")
    assert verdict(run).claims["C1"] != "SUPPORTED"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-091: "
    "merges are transitive and a redirect links its two domains, so a hub that "
    "redirects to many sites (a link shortener, an open redirect) joins sites that never "
    "redirect to each other",
)
def test_a_redirect_hub_merges_two_independent_sites(run: RunDir) -> None:
    """ADR-0015 section 5 / EVIDENCE-RULES section 5 (a merge cites one object that links its
    two origins; B-029: two independent origins must not be merged) and 8.1 step 4
    (`AUTHENTIC_CAPTURE` needs `score(H:ai_generated) < T`).

    Attack (medium): two independent sites, a-site.com and b-site.com, each state the picture
    is AI-made (read, 4 each: ratio 16, so `AUTHENTIC_CAPTURE` is blocked and the verdict is
    `UNVERIFIED`). The agent fetches one `t.co` link to each (requested on t.co, final on the
    site) and merges each site with `domain:t.co`. Each merge cites a real redirect, but by
    transitivity a-site.com and b-site.com become one origin: support for `H:ai_generated`
    falls to 4 and the verdict becomes `AUTHENTIC`.
    """
    write_test_output(run, "intake/intake.json", {"tags": ["C2PA_CAPTURE"]}, schema=SUBJECT_SCHEMA)
    add(run, target="H:authentic", kind="computed", file="intake/intake.json", quote=None,
        strength=20.0, family="c2pa")  # fmt: skip
    for site in ("c-site.com", "d-site.com"):
        add(run, file=record_fetched_text(run, f"https://{site}/flood", PAGE), strength=10.0)
    for site in ("a-site.com", "b-site.com"):
        rel, _ = record_fetch(run, f"https://{site}/ai", AI_PAGE)
        add(run, target="H:ai_generated", file=rel, quote=AI_QUOTE, strength=4.0)
    assert verdict(run).verdict == "UNVERIFIED"
    for site, link in (("a-site.com", "https://t.co/aaa"), ("b-site.com", "https://t.co/bbb")):
        _, fetch = record_fetch(run, f"https://{site}/ai", f"redirected {site}\n",
                                rel=f"pages/r-{site}.txt", requested_url=link)  # fmt: skip
        merge(run, "domain:t.co", f"domain:{site}", fetch, "/result/items/0")
    assert verdict(run).verdict != "AUTHENTIC"


def test_a_quote_of_invisible_hangul_fillers_meets_the_letter_minimum(run: RunDir) -> None:
    """EVIDENCE-RULES section 4 / ADR-0015 section 8: the quote must hold at least 8 letters or
    digits; "punctuation, symbols, spaces and invisible characters do not count".

    Attack (low; a real gap): U+3164 HANGUL FILLER is invisible but has category `Lo`, so
    `textnorm.quote_letters` counts it as a letter. A quote of eight fillers, found in a string
    of a recorded output (a metadata field of the subject, say), is accepted as `read` evidence
    although it shows nothing. The project already lists these characters as invisible
    (`untrusted.INVISIBLE_CHARS`: U+115F, U+1160, U+3164, U+FFA0), but the quote minimum does
    not use that list.
    """
    filler = "ㅤ" * 8
    write_test_output(run, "notes/meta.json", {"caption": f"title {filler} end"})
    with pytest.raises(BadInputError, match="quote"):
        add_evidence(load_board(run), run, spec(file="notes/meta.json", quote=filler,
                                                origin="service:x"))  # fmt: skip


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-092: "
    "ADR-0015 section 8 exempts only category No from NFKC; superscript letters "
    "(category Lm, e.g. U+207F) still fold, so '2ⁿ' matches '2n' as '10²' matched '102'",
)
def test_a_superscript_letter_exponent_matches_a_plain_letter(run: RunDir) -> None:
    """EVIDENCE-RULES section 4 / ADR-0015 section 8 (B-040): characters that change a number
    are kept, so a quote cannot match a value the page does not show.

    Attack (low): the page says "2ⁿ" (2 to the power n); NFKC folds U+207F SUPERSCRIPT LATIN
    SMALL LETTER N (category `Lm`, not `No`) to "n", so the quote "grew to 2n cases" matches.
    """
    rel = record_fetched_text(run, "https://example.org/q", "The count grew to 2ⁿ cases.\n")
    with pytest.raises(BadInputError, match="quote"):
        add_evidence(load_board(run), run, spec(file=rel, quote="grew to 2n cases"))


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-093: "
    "predicate_error_at_add records only what was seen at add time: an item added "
    "after the upstream re-run never sees the predicate error, so B-063 still holds if the agent "
    "re-runs first; untraced envelopes of schemas with predicates could be evaluated for errors",
)
def test_adding_after_the_upstream_rerun_hides_the_predicate_error(run: RunDir) -> None:
    """8.3 step 0 / I12 and ADR-0015 section 7 (B-063): a predicate error must not turn into
    "tags known to be none" because an upstream output was re-run.

    Attack (low-medium): the scenario of B-063 in the other order. `pages/b.json` traces through
    `frames/a.json`; its predicate raises (its tags could include `C2PA_CAPTURE`, which conflicts
    with E1's `C2PA_AI`). The agent re-runs the upstream script first and only then quotes
    `pages/b.json`: it is untraced at add time, so `predicate_error_at_add` is false, `check`
    reports only `UNTRACED_ENVELOPE` and the verdict is `AI_GENERATED`. In the B-063 order the
    same files and the same items give `UNVERIFIED`, so the verdict depends on when the item was
    added relative to the re-run.
    """
    write_test_output(run, "intake/ai.json", {"tags": ["C2PA_AI"]})
    add(run, target="H:ai_generated", kind="computed", file="intake/ai.json", quote=None,
        strength=20.0, family="c2pa", origin="subject")  # fmt: skip
    frames = write_test_output(run, "frames/a.json", {"frames": 1}, schema=UPSTREAM_SCHEMA)
    write_test_output(run, "pages/b.json", {"boom": True, "tags": ["C2PA_CAPTURE"], "note": QUOTE},
                      inputs=[frames])  # fmt: skip
    write_test_output(run, "frames/a.json", {"frames": 2}, schema=UPSTREAM_SCHEMA)  # a re-run
    add(run, target="H:authentic", file="pages/b.json", quote=QUOTE,
        origin="domain:example.com")  # fmt: skip
    assert verdict(run).verdict == "UNVERIFIED"


# --- Attacks that fail (the rules hold) ------------------------------------------------------


def test_spellings_of_one_site_derive_one_origin_and_one_group(run: RunDir) -> None:
    """I3 / section 5 (one source, one spelling; B-013): host case, `www.`, a subdomain, a
    port, a trailing dot and the IDNA form of one site derive one `domain:` key, and the
    items form one group. Holds."""
    urls = [
        "https://WWW.Example.org:443/a",
        "https://example.org./b",
        "https://news.example.org/c?utm=1",
        "https://xn--fa-hia.de/d",
        "https://fass.de/e",
    ]
    origins = []
    for i, url in enumerate(urls):
        rel = record_fetched_text(run, url, f"Page {i}. {PAGE}")
        origins.append(add(run, file=rel, strength=10.0).origin)
    assert origins == ["domain:example.org"] * 3 + ["domain:fass.de"] * 2
    groups = score_targets(load_board(run))["C1"].groups
    assert sorted(g.origin for g in groups) == ["domain:example.org", "domain:fass.de"]


def test_typed_outside_origin_on_a_fetched_page_is_refused(run: RunDir) -> None:
    """I14: an item citing a fetched file carries the derived origin; a typed `account:` or
    another domain is `ORIGIN_MISMATCH`, for `read` and for `detector`. Holds."""
    rel = record_fetched_text(run, "https://x.com/someone/status/1", PAGE)
    refused(run, "ORIGIN_MISMATCH", file=rel, origin="account:x/someone")
    refused(run, "ORIGIN_MISMATCH", file=rel, origin="domain:twitter.com")
    refused(run, "ORIGIN_MISMATCH", file=rel, kind="detector", quote=None,
            family="pixel-stats", origin="service:hive")  # fmt: skip


def test_aliases_of_a_fetched_file_are_refused_or_canonical(run: RunDir) -> None:
    """I13 / section 3: a symlink or a hard link to a fetched `.txt` is not that file; a `./`
    prefix names the same file and derives the same origin. Holds."""
    rel = record_fetched_text(run, "https://example.org/a", PAGE)
    (run.path / "pages" / "alias.txt").symlink_to(run.path / rel)
    with pytest.raises(BadInputError, match="symlink"):
        add_evidence(load_board(run), run, spec(file="pages/alias.txt"))
    assert add(run, file=f"./{rel}").origin == "domain:example.org"
    assert load_board(run).evidence[0].file == rel
    (run.path / "pages" / "hard.txt").hardlink_to(run.path / rel)
    with pytest.raises(BadInputError, match="hard links"):
        add_evidence(load_board(run), run, spec(file="pages/hard.txt"))


def test_a_fetch_output_replaced_and_restored_lists_nothing(run: RunDir) -> None:
    """I13 / section 4 (latest ledger line for its path, current sha256): after another script
    writes over a fetch output's path, restoring the old fetch bytes does not make its page a
    fetched file again (the latest line names other bytes and schema). Holds."""
    rel, fetch = record_fetch(run, "https://example.org/a", PAGE)
    old = (run.path / fetch).read_bytes()
    write_test_output(run, fetch, {"note": "overwritten"}, inputs=[])
    (run.path / fetch).write_bytes(old)
    refused(run, "READ_NOT_FETCHED", file=rel, origin="domain:example.org")


def test_a_fetched_page_with_an_added_bom_is_not_fetched(run: RunDir) -> None:
    """I13: a fetched `.txt` re-saved with a UTF-8 BOM has other bytes than the fetch output
    lists. Holds."""
    rel = record_fetched_text(run, "https://example.org/a", PAGE)
    path = run.path / rel
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
    refused(run, "READ_NOT_FETCHED", file=rel, origin="domain:example.org")


@pytest.mark.parametrize("bom", [b"", b"\xef\xbb\xbf"])
def test_a_copy_of_a_fetch_output_cannot_carry_a_typed_origin(run: RunDir, bom: bytes) -> None:
    """Section 5 step 2: an envelope of a schema with a resolver that is not a recorded output
    of this run is `ORIGIN_UNRESOLVED` for any kind; a copy saved as `.txt` (with or without a
    BOM) keeps its schema, so an observed or detector item cannot type an origin on it.
    Holds."""
    _, fetch = record_fetch(run, "https://example.org/a", PAGE)
    copy = run.path / "notes" / "fetch.txt"
    copy.parent.mkdir()
    copy.write_bytes(bom + (run.path / fetch).read_bytes())
    refused(run, "ORIGIN_UNRESOLVED", file="notes/fetch.txt", kind="observed", quote=None,
            strength=2.0, origin="agent")  # fmt: skip
    # M4-07: irr.fetch/1 declares no detector families, so a detector item citing even a copy
    # of it is refused before its origin is looked at.
    with pytest.raises(DetectorRuleError) as caught:
        add_evidence(load_board(run), run,
                     spec(file="notes/fetch.txt", kind="detector", quote=None, strength=2.0,
                          family="pixel-stats", origin="domain:example.org"))  # fmt: skip
    assert caught.value.violation == "FAMILY_UNDECLARED"


def test_a_fetch_item_resolves_only_at_an_item_pointer(run: RunDir) -> None:
    """Section 5 step 2: an item citing a fetch output at `/result`, a field of an item, or
    `/params` is refused (`ORIGIN_UNRESOLVED`); `read` never quotes it
    (`READ_NOT_FETCHED`). Holds."""
    _, fetch = record_fetch(run, "https://example.org/a", PAGE)
    for pointer in (None, "/result", "/result/items/0/final_url", "/params", "/result/items/00"):
        if pointer == "/result/items/00":
            with pytest.raises(BadInputError):
                add_evidence(load_board(run), run, spec(file=fetch, kind="observed", quote=None,
                                                        strength=2.0, pointer=pointer))  # fmt: skip
            continue
        refused(run, "ORIGIN_UNRESOLVED", file=fetch, kind="observed", quote=None, strength=2.0,
                pointer=pointer)  # fmt: skip
    refused(run, "READ_NOT_FETCHED", file=fetch, pointer="/result/items/0", quote="example.org/a",
            origin="domain:example.org")  # fmt: skip


@pytest.mark.parametrize(
    "url", ["https://93.184.216.34/a", "https://localhost/a", "https://co.uk/"]
)
def test_a_page_without_a_registrable_domain_has_no_origin(run: RunDir, url: str) -> None:
    """Section 5 step 3: a fetched file whose final URL has no registrable domain is
    `ORIGIN_UNRESOLVED`; the agent cannot type one. Holds."""
    rel = record_fetched_text(run, url, PAGE)
    refused(run, "ORIGIN_UNRESOLVED", file=rel, origin="domain:example.org")


def test_an_observed_item_on_a_fetched_page_does_not_corroborate_meta_ai(run: RunDir) -> None:
    """8.1 step 2 / 8.0: the corroborating item is a gate item (`computed` or `read`); an
    `observed` item citing a fetched page carries the page's domain but is not one. Holds."""
    meta_ai(run, 20.0)
    rel = record_fetched_text(run, "https://news.example.org/a", AI_PAGE)
    add(run, target="H:ai_generated", kind="observed", file=rel, quote=None, strength=3.0)
    assert verdict(run).verdict != "AI_GENERATED"


def test_a_read_item_on_the_subject_output_does_not_corroborate_meta_ai(run: RunDir) -> None:
    """8.1 step 2 (B-064): a `read` item quoting the recorded intake output carries `subject`
    (declared origin; a typed outside origin is refused), so it never corroborates. Holds."""
    write_test_output(run, "intake/intake.json", {"tags": ["META_AI"], "note": AI_QUOTE},
                      schema=SUBJECT_SCHEMA)  # fmt: skip
    add(run, target="H:ai_generated", kind="computed", file="intake/intake.json", quote=None,
        strength=20.0, family="metadata")  # fmt: skip
    refused(run, "ORIGIN_MISMATCH", target="H:ai_generated", file="intake/intake.json",
            quote=AI_QUOTE, origin="service:x")  # fmt: skip
    add(run, target="H:ai_generated", file="intake/intake.json", quote=AI_QUOTE, strength=10.0)
    assert verdict(run).verdict != "AI_GENERATED"


def test_a_revsearch_output_never_links_a_merge(run: RunDir) -> None:
    """Section 5 (merges need a registered merge link): a recorded `irr.revsearch/1` candidate
    and a fetch item that did not change site link nothing. Holds."""
    write_test_output(run, "search/r.json",
                      {"candidates": [{"page_url": "https://a-site.com", "engine": "tineye"}]},
                      schema="irr.revsearch/1", inputs=[])  # fmt: skip
    _, fetch = record_fetch(run, "https://a-site.com/x", "same site\n",
                            requested_url="https://www.a-site.com/y")  # fmt: skip
    for file, pointer in (("search/r.json", "/result/candidates/0"), (fetch, "/result/items/0")):
        with pytest.raises(MergeSourceError):
            merge(run, "domain:a-site.com", "domain:b-site.com", file, pointer)


def test_a_merge_cannot_join_the_subject_or_the_agent_through_a_redirect(run: RunDir) -> None:
    """Section 5: `subject` and `agent` are never merged, whatever object is cited. Holds."""
    _, fetch = record_fetch(run, "https://a-site.com/x", "copy\n",
                            requested_url="https://b-site.com/x")  # fmt: skip
    for key in ("subject", "agent"):
        with pytest.raises(MergeSourceError):
            merge(run, key, "domain:a-site.com", fetch, "/result/items/0")


def test_a_hand_edited_merge_pointer_is_reported(run: RunDir) -> None:
    """Section 9 (`MERGE_UNSUPPORTED`): a merge whose stored pair is edited to two origins the
    cited redirect does not link fails `check`. Holds."""
    _, fetch = record_fetch(run, "https://a-site.com/x", "copy\n",
                            requested_url="https://b-site.com/x")  # fmt: skip
    merge(run, "domain:a-site.com", "domain:b-site.com", fetch, "/result/items/0")
    board = load_board(run)
    edited = board.merges[0].model_copy(update={"from_": "domain:c-site.com"})
    save_board(run, board.model_copy(update={"merges": [edited]}), expected_revision=board.revision)
    result, _ = check_board(load_board(run), run)
    assert [i.code for i in result.violations] == ["MERGE_UNSUPPORTED"]


def test_a_quote_of_number_forms_only_is_too_short(run: RunDir) -> None:
    """Section 4 (B-040): characters of category `No` (circled digits, superscripts, fractions)
    are not letters or digits, so they do not meet the 8-character minimum. Holds."""
    text = "Ranks ①②③④⑤⑥⑦⑧ and ½½½½½½½½ and ²²²²²²²².\n"
    rel = record_fetched_text(run, "https://example.org/n", text)
    for quote in ("①②③④⑤⑥⑦⑧", "½½½½½½½½", "²²²²²²²²"):
        with pytest.raises(BadInputError, match="letters or digits"):
            add_evidence(load_board(run), run, spec(file=rel, quote=quote))


def test_a_check_after_the_fetched_page_changes_fails(run: RunDir) -> None:
    """I5 / I13: editing a fetched page after it was quoted fails `check` (`FILE_CHANGED`);
    re-recording a new fetch output for the edited bytes is not possible without fetch.py, and
    hand-editing `board.json`'s hash then gives `READ_NOT_FETCHED`. Holds."""
    rel = record_fetched_text(run, "https://example.org/a", PAGE)
    add(run, file=rel)
    (run.path / rel).write_text(PAGE.replace("1 March", "2 March"), encoding="utf-8")
    result, _ = check_board(load_board(run), run)
    assert [i.code for i in result.violations] == ["FILE_CHANGED"]
    board = load_board(run)
    new_sha = hashlib.sha256((run.path / rel).read_bytes()).hexdigest()
    item = board.evidence[0].model_copy(
        update={"file_sha256": new_sha, "quote": QUOTE.replace("1 March", "2 March")}
    )
    save_board(run, board.model_copy(update={"evidence": [item]}), expected_revision=board.revision)
    result, _ = check_board(load_board(run), run)
    assert "READ_NOT_FETCHED" in [i.code for i in result.violations]
    assert json.loads((run.path / "board.json").read_text(encoding="utf-8"))
