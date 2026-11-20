"""Adversarial tests for task M3-03: the board-facing declarations of `irr.match/1`
(`irr_common/gates/match.py`; EVIDENCE-RULES sections 3-5 and 9, invariant I14; ADR-0015
sections 3 and 5; ADR-0016 section 5).

Each test attacks the origin resolver (a candidate at `/result/candidates/<i>` -> `domain:` of
its fetched page's final URL), the merge links (at `/result`, every pair of page origins of
`NEAR_DUP`-class candidates), the declared family (`match`) or the group (`irr.match/1`).

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is one the rules as written allow but that defeats their stated
purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other test
is an attack that failed ("holds").

Match records are written by `match.py` itself (`match.run_match`) from fetch outputs recorded
through `RunDir.write_output`, as `fetch.py` writes them; no ledger line is forged. Boards are
built through the library API (`add_evidence`, `add_merge`, `check_board`, `score_targets`).
"""

import hashlib
import json
import math
import shutil
from pathlib import Path
from typing import Any

import match
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    ComputedSourceError,
    DetectorRuleError,
    EvidenceSpec,
    MergeSourceError,
    OriginRuleError,
    add_evidence,
    add_merge,
)
from irr_common.board_gates import merge_links
from irr_common.board_model import Board, Evidence, Subject, add_claim
from irr_common.board_rules import score_targets
from irr_common.board_store import load_board, save_board
from irr_common.envelope import UntrustedText
from irr_common.fetch_model import (
    CandidateRef,
    FetchedFile,
    FetchItem,
    FetchResult,
    PageOriginBasis,
)
from irr_common.gates import fetch as fetch_gate
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.fixtures.make_fixtures import MediaFixtures

RUN_ID = "20260304T050607Z-0123abcd"
REV = "a" * 64  # sha256 of an irr.revsearch/1 envelope (the candidates' key)
SITE_A = "https://www.site-a.com/story"
SITE_B = "https://news.site-b.org/item"
EDIT_SITE = "https://edit-site.net/p"
DIFF_SITE = "https://diff-site.net/p"
ERR_SITE = "https://err-site.com/p"
TYPED_PAGE = "https://typed-page.com/x"


def ref(n: int) -> CandidateRef:
    return CandidateRef(revsearch_sha256=REV, id=f"K{n}")


def image_item(
    run: RunDir,
    source: Path,
    name: str,
    candidate: CandidateRef | None,
    *,
    url: str | None = None,
    found_on: str | None = None,
    basis: PageOriginBasis | None = "engine",
) -> FetchItem:
    """`source` copied into the run as a fetched image, described as fetch.py would."""
    rel = f"pages/images/{name}"
    target = run.path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    data = target.read_bytes()
    final = url or f"https://cdn.example.org/{name}"
    return FetchItem(
        requested_url=final, final_url=final, outcome="fetched", status=200,
        content_type="image/jpeg", kind="image",
        body=FetchedFile(path=rel, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data)),
        text=None, text_truncated=False, sha1_base32=None, title=None, dates=[],
        attributions=[], ai_statements=[], image_urls=[], candidate=candidate,
        found_on=found_on, notes=[],
        requested_as=None if candidate is None else "image",
        page_origin_basis=None if candidate is None else basis,
    )  # fmt: skip


def page_item(
    candidate: CandidateRef,
    url: str,
    *,
    outcome: Any = "fetched",
    image_urls: list[str] | None = None,
    found_on: str | None = None,
) -> FetchItem:
    return FetchItem(
        requested_url=url, final_url=url, outcome=outcome,
        status=200 if outcome == "fetched" else 404, content_type="text/html", kind="page",
        body=None, text=None, text_truncated=False, sha1_base32=None, title=None, dates=[],
        attributions=[], ai_statements=[], image_urls=image_urls or [], candidate=candidate,
        found_on=found_on, notes=[],
        requested_as="page" if found_on is None else "image",
    )  # fmt: skip


def fetch_output(run: RunDir, items: list[FetchItem], rel: str) -> str:
    result = FetchResult(items=items, rules_sha256="0" * 64, user_agent="test")
    write_test_output(run, rel, result.model_dump(mode="json"), inputs=[], schema="irr.fetch/1")
    return rel


def make_run(tmp_path: Path, subject: Path) -> RunDir:
    run = RunDir.create(tmp_path / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[run.copy_input(subject)], claimed_context=UntrustedText(text="X")),
    )
    board, _ = add_claim(board, "event", "A flood in X.", None)
    save_board(run, board, expected_revision=0)
    write_test_output(run, "intake/intake.json", {"files": []}, schema="irr.intake/1")
    return run


def run_match(run: RunDir, *fetches: str, out: str | None = None) -> str:
    _, path = match.run_match(run, fetches=list(fetches), file=None, out=out)
    return run.relative(path)


def candidates(run: RunDir, rel: str) -> list[dict[str, Any]]:
    doc = json.loads((run.path / rel).read_text(encoding="utf-8"))
    found: list[dict[str, Any]] = doc["result"]["candidates"]
    return found


def pointer_of(run: RunDir, rel: str, name: str) -> str:
    for i, c in enumerate(candidates(run, rel)):
        if Path(c["image"]["path"]).name == name:
            return f"/result/candidates/{i}"
    raise AssertionError(f"no candidate {name} in {rel}")


class Env:
    """A run whose one match record holds candidates of every relevant kind."""

    def __init__(self, run: RunDir, fetch: str, record: str) -> None:
        self.run = run
        self.fetch = fetch
        self.record = record

    def at(self, name: str) -> str:
        return pointer_of(self.run, self.record, name)


@pytest.fixture
def env(tmp_path: Path, media: MediaFixtures) -> Env:
    run = make_run(tmp_path, media.camera)
    items = [
        page_item(ref(1), SITE_A),
        image_item(run, media.recompressed, "a.jpg", ref(1)),  # NEAR_DUP, page on site A
        page_item(ref(2), SITE_B),
        image_item(run, media.resized, "b.jpg", ref(2)),  # NEAR_DUP, page on site B
        page_item(ref(3), EDIT_SITE),
        image_item(run, media.edited, "e.jpg", ref(3)),  # edited
        page_item(ref(4), DIFF_SITE),
        image_item(run, media.different, "d.jpg", ref(4)),  # different
        # NEAR_DUP, no page fetched; only a typed page URL (`found_on`)
        image_item(run, media.crop_rotated, "c.jpg", ref(5), found_on=TYPED_PAGE),
        page_item(ref(6), ERR_SITE, outcome="http_error"),  # page not fetched (404)
        image_item(run, media.stretched_blur, "n.jpg", ref(6)),  # near_duplicate
    ]
    fetch = fetch_output(run, items, "pages/fetch-1.json")
    record = run_match(run, fetch)
    classes = {Path(c["image"]["path"]).name: c["class"] for c in candidates(run, record)}
    assert classes == {
        "a.jpg": "recompressed",
        "b.jpg": "resized",
        "e.jpg": "edited",
        "d.jpg": "different",
        "c.jpg": "crop",
        "n.jpg": "near_duplicate",
    }
    return Env(run, fetch, record)


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1",
        "direction": "supports",
        "kind": "computed",
        "strength": 20.0,
        "family": "match",
        "origin": None,
        "why": "A copy of the picture is on the page.",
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
                           why="both sites carry a copy")  # fmt: skip
    save_board(run, updated, expected_revision=current.revision)


def violations(run: RunDir) -> list[str]:
    result, _ = check_board(load_board(run), run)
    return [i.code for i in result.violations]


def score(run: RunDir) -> float:
    return score_targets(load_board(run))["C1"].score


# --- Origin resolver -------------------------------------------------------------------------


@pytest.mark.slow
def test_candidate_origin_is_derived_from_its_fetched_page(env: Env) -> None:
    """Holds (section 5 step 2, I14): a candidate's origin is `domain:` of its page's final URL,
    filled in when left out; a typed origin that differs is `ORIGIN_MISMATCH`."""
    item = add(env.run, file=env.record, pointer=env.at("a.jpg"))
    assert item.origin == "domain:site-a.com"
    refused(env.run, "ORIGIN_MISMATCH", file=env.record, pointer=env.at("a.jpg"),
            origin="domain:bbc.co.uk")  # fmt: skip
    refused(env.run, "ORIGIN_MISMATCH", file=env.record, pointer=env.at("a.jpg"),
            origin="domain:cdn.example.org")  # the image's host is never the origin  # fmt: skip
    assert violations(env.run) == []


@pytest.mark.parametrize("kind", ["computed", "inferred", "detector"])
@pytest.mark.parametrize(
    "where",
    ["result", "field", "no_pointer", "subject", "out_of_range"],
)
def test_unresolved_pointers_are_refused_for_every_kind(env: Env, kind: str, where: str) -> None:
    """Holds (section 5 step 2, section 3): an item of any kind at a pointer the resolver does not
    resolve is refused (`ORIGIN_UNRESOLVED`): the whole result, a field inside a candidate, no
    pointer, the subject object, a candidate index past the end (pointer must resolve). A
    candidate whose page was only typed or not fetched resolves to its picture's host since
    M4-11 (`test_a_pageless_candidate_carries_its_pictures_host`)."""
    pointers = {
        "result": "/result",
        "field": env.at("a.jpg") + "/page_url",
        "typed_page": env.at("c.jpg"),
        "http_error_page": env.at("n.jpg"),
        "no_pointer": None,
        "subject": "/result/subject",
        "out_of_range": "/result/candidates/99",
    }
    family = {"computed": "match", "detector": "ela", "inferred": None}[kind]
    strength = {"computed": 20.0, "detector": 3.0, "inferred": 2.0}[kind]
    with pytest.raises((OriginRuleError, ComputedSourceError, DetectorRuleError)) as caught:
        add_evidence(load_board(env.run), env.run,
                     spec(kind=kind, family=family, strength=strength, file=env.record,
                          pointer=pointers[where], origin="domain:site-a.com"))  # fmt: skip
    if kind == "detector":
        # M4-07: the schema declares no detector families, so the item is refused first.
        assert isinstance(caught.value, DetectorRuleError)
        assert caught.value.violation == "FAMILY_UNDECLARED", caught.value.message
    elif kind == "inferred":  # B-088: the agent's own item carries agent at any pointer
        assert isinstance(caught.value, OriginRuleError)
        assert caught.value.violation == "ORIGIN_MISMATCH", caught.value.message
    elif where != "out_of_range":
        assert isinstance(caught.value, OriginRuleError)
        assert caught.value.violation == "ORIGIN_UNRESOLVED", caught.value.message
    assert load_board(env.run).evidence == []


def test_a_typed_found_on_url_is_never_the_page(env: Env) -> None:
    """Holds (ADR-0015 section 3): `found_on` (a URL typed in an import list) never becomes the
    candidate's `page_url`; only a fetched page item of the same candidate does."""
    by_name = {Path(c["image"]["path"]).name: c for c in candidates(env.run, env.record)}
    assert by_name["c.jpg"]["page_url"] is None
    assert by_name["n.jpg"]["page_url"] is None  # the 404 page has a final URL, not a fetch
    assert by_name["a.jpg"]["page_url"] == SITE_A


@pytest.mark.slow
@pytest.mark.parametrize("where", ["typed_page", "http_error_page"])
def test_a_pageless_candidate_carries_its_pictures_host(env: Env, where: str) -> None:
    """Holds since M4-11 (ADR-0023 section 2.3, B-112): a candidate whose page was only typed or
    not fetched (HTTP 404) carries `domain:` of its picture's final URL, never a page's."""
    pointer = env.at({"typed_page": "c.jpg", "http_error_page": "n.jpg"}[where])
    assert add(env.run, file=env.record, pointer=pointer).origin == "domain:example.org"
    refused(env.run, "ORIGIN_MISMATCH", file=env.record, pointer=pointer,
            origin="domain:typed-page.com")  # fmt: skip


def test_an_image_with_its_page_in_another_fetch_envelope_gets_its_hosts_origin(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds (ADR-0015 section 3: joined within one `irr.fetch/1` envelope): a page fetched in
    one envelope never gives an origin to an image of the same candidate in another; the image
    carries its host's origin (ADR-0023 section 2.3, B-112)."""
    run = make_run(tmp_path, media.camera)
    pages = fetch_output(run, [page_item(ref(1), SITE_A)], "pages/fetch-p.json")
    images = fetch_output(
        run, [image_item(run, media.recompressed, "a.jpg", ref(1))], "pages/fetch-i.json"
    )
    record = run_match(run, pages, images)
    assert add(run, file=record, pointer="/result/candidates/0").origin == "domain:example.org"
    refused(run, "ORIGIN_MISMATCH", file=record, pointer="/result/candidates/0",
            origin="domain:site-a.com")  # fmt: skip


def test_computed_items_name_the_match_family_only(env: Env) -> None:
    """Holds (sections 3 and 4): a `computed` item citing `irr.match/1` names `match`; any other
    family is `FAMILY_UNDECLARED`."""
    for family in ("c2pa", "firstseen", "wayback", "matchx"):
        with pytest.raises(ComputedSourceError) as caught:
            add_evidence(load_board(env.run), env.run,
                         spec(file=env.record, pointer=env.at("a.jpg"), family=family))  # fmt: skip
        assert caught.value.violation == "FAMILY_UNDECLARED"


def test_a_read_item_never_quotes_a_match_record(env: Env) -> None:
    """Holds (section 4, I13): `read` items never quote `irr.match/1`, whose strings are URLs."""
    refused(env.run, "READ_NOT_FETCHED", kind="read", family=None, strength=10.0,
            file=env.record, pointer=env.at("a.jpg"), quote="www.site-a.com/story")  # fmt: skip


def test_a_copied_or_edited_match_record_gives_no_origin(env: Env) -> None:
    """Holds (section 5 step 2): a match record that is not a recorded output of this run (a copy
    under another name, or the record edited to name another page) resolves to nothing."""
    data = (env.run.path / env.record).read_bytes()
    (env.run.path / "match" / "copy.json").write_bytes(data)
    refused(env.run, "ORIGIN_UNRESOLVED", kind="computed", family="match", strength=20.0,
            file="match/copy.json", pointer=env.at("a.jpg"))  # fmt: skip
    edited = data.replace(b"www.site-a.com/story", b"www.bbc.co.uk/story")
    assert edited != data
    (env.run.path / env.record).write_bytes(edited)
    refused(env.run, "ORIGIN_UNRESOLVED", kind="computed", family="match", strength=20.0,
            file=env.record, pointer=env.at("a.jpg"), origin="domain:bbc.co.uk")  # fmt: skip


def test_editing_a_cited_match_record_fails_check(env: Env) -> None:
    """Holds (section 9, I5): changing a cited match record after the add is a violation."""
    add(env.run, file=env.record, pointer=env.at("a.jpg"))
    merge(env.run, "domain:site-a.com", "domain:site-b.org", env.record, "/result")
    assert violations(env.run) == []
    path = env.run.path / env.record
    path.write_bytes(path.read_bytes().replace(b"www.site-a.com", b"www.site-c.com"))
    found = violations(env.run)
    assert found
    assert {"FILE_CHANGED", "MERGE_FILE_CHANGED"} <= set(found)


# --- Merge links ---------------------------------------------------------------------------


def test_two_near_dup_sites_of_one_record_merge(env: Env) -> None:
    """Holds (section 5, ADR-0015 section 5): two `NEAR_DUP` candidates of one record link their
    two page origins, cited at `/result`; `check` accepts the merge."""
    merge(env.run, "domain:site-a.com", "domain:site-b.org", env.record, "/result")
    assert violations(env.run) == []


@pytest.mark.parametrize(
    "other",
    [
        "domain:edit-site.net",  # edited candidate
        "domain:diff-site.net",  # different candidate
        "domain:typed-page.com",  # NEAR_DUP, page only typed
        "domain:err-site.com",  # NEAR_DUP, page not fetched (404)
        "domain:unrelated.com",
    ],
)
def test_merges_need_two_near_dup_sites(env: Env, other: str) -> None:
    """Holds (ADR-0015 section 5): a merge needs both origins to carry a `NEAR_DUP` candidate
    in the cited record; an `edited` or `different` candidate, a typed or unfetched page, or an
    unrelated site links nothing. (Since M4-11 a page-less `NEAR_DUP` candidate carries its
    picture's host, B-112, so the images' host does link with site A: both serve a copy.)"""
    with pytest.raises(MergeSourceError):
        merge(env.run, "domain:site-a.com", other, env.record, "/result")


@pytest.mark.parametrize("pointer", [None, "/result/candidates/0", "/result/candidates", ""])
def test_merge_links_are_read_at_result_only(env: Env, pointer: str | None) -> None:
    """Holds: the record links origins at `/result` only (one object showing both copies)."""
    with pytest.raises(MergeSourceError):
        merge(env.run, "domain:site-a.com", "domain:site-b.org", env.record, pointer)


def test_a_merge_cannot_join_candidates_of_two_records(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds (ADR-0015 section 5: two candidates of one record): sites A and B, each in its own
    match record, are not linked by either record."""
    run = make_run(tmp_path, media.camera)
    fa = fetch_output(run, [page_item(ref(1), SITE_A),
                            image_item(run, media.recompressed, "a.jpg", ref(1))],
                      "pages/fetch-a.json")  # fmt: skip
    fb = fetch_output(run, [page_item(ref(2), SITE_B),
                            image_item(run, media.resized, "b.jpg", ref(2))],
                      "pages/fetch-b.json")  # fmt: skip
    ra = run_match(run, fa, out="match/a.json")
    rb = run_match(run, fb, out="match/b.json")
    for record in (ra, rb):
        with pytest.raises(MergeSourceError):
            merge(run, "domain:site-a.com", "domain:site-b.org", record, "/result")


def test_a_copied_match_record_cannot_carry_a_merge(env: Env) -> None:
    """Holds (section 5): a merge cites a recorded output of this run, not a copy of one."""
    shutil.copyfile(env.run.path / env.record, env.run.path / "match" / "copy.json")
    with pytest.raises(MergeSourceError):
        merge(env.run, "domain:site-a.com", "domain:site-b.org", "match/copy.json", "/result")


# --- Groups -------------------------------------------------------------------------------


def test_one_site_counts_once_in_the_match_group(env: Env) -> None:
    """Holds (section 5 grouping, I3): items on one candidate in two match records form one
    group (`schema:irr.match/1`, one origin); an `inferred` item on it is the agent's own
    (B-088), one more group of origin `agent`, never a second site."""
    second = run_match(env.run, env.fetch, out="match/again.json")
    add(env.run, file=env.record, pointer=env.at("a.jpg"), strength=8.0)
    add(env.run, file=second, pointer=pointer_of(env.run, second, "a.jpg"), strength=20.0)
    add(env.run, kind="inferred", family=None, strength=2.0, file=env.record,
        pointer=env.at("a.jpg"))  # fmt: skip
    assert violations(env.run) == []
    assert score(env.run) == pytest.approx(math.log(20.0) + math.log(2.0))
    groups = score_targets(load_board(env.run))["C1"].groups
    assert sorted(g.origin for g in groups) == ["agent", "domain:site-a.com"]


def test_merged_sites_count_once(env: Env) -> None:
    """Holds (section 5): after a merge of two NEAR_DUP sites, their supporting items count once."""
    add(env.run, file=env.record, pointer=env.at("a.jpg"), strength=20.0)
    add(env.run, file=env.record, pointer=env.at("b.jpg"), strength=20.0)
    assert score(env.run) == pytest.approx(2 * math.log(20.0))
    merge(env.run, "domain:site-a.com", "domain:site-b.org", env.record, "/result")
    assert score(env.run) == pytest.approx(math.log(20.0))


@pytest.mark.parametrize("fetch_item", ["image", "page"])
def test_one_candidate_counts_in_one_group_only(env: Env, fetch_item: str) -> None:
    """Holds since ADR-0018 (B-097; section 5 grouping, B-065: one candidate cited through
    several schemas counts once): the candidate a.jpg is cited as `computed` on its match record
    and as `inferred` on the fetch item it came from (its image item, which now takes its page's
    origin, or its page item). Since B-088 the inferred item carries `agent`, so the site's
    origin still counts once (the candidate's), next to the agent's own group."""
    add(env.run, file=env.record, pointer=env.at("a.jpg"), strength=20.0)
    items = json.loads((env.run.path / env.fetch).read_text(encoding="utf-8"))["result"]["items"]
    index = next(
        i
        for i, it in enumerate(items)
        if it["candidate"] and it["candidate"]["id"] == "K1" and it["kind"] == fetch_item
    )
    add(env.run, kind="inferred", family=None, strength=2.0, file=env.fetch,
        pointer=f"/result/items/{index}")  # fmt: skip
    assert violations(env.run) == []
    assert score(env.run) == pytest.approx(math.log(20.0) + math.log(2.0))
    groups = score_targets(load_board(env.run))["C1"].groups
    assert sorted(g.origin for g in groups) == ["agent", "domain:site-a.com"]


def test_a_fetched_image_takes_its_candidates_page_origin_only_from_that_page() -> None:
    """ADR-0018 (B-097): an image item of a candidate has the origin of the candidate's own page
    (requested as the page, B-151), found as match.py finds it (`_page_urls`), when it has a
    page origin basis (B-096); otherwise it keeps the image host's domain."""
    cand = {"revsearch_sha256": "0" * 64, "id": "K1"}
    image = {"kind": "image", "final_url": "https://cdn.example.org/a.jpg", "candidate": cand,
             "requested_as": "image", "page_origin_basis": "engine"}  # fmt: skip
    page: dict[str, object] = {"kind": "page", "requested_as": "page", "outcome": "fetched",
            "final_url": "https://www.site-a.com/story", "candidate": cand}  # fmt: skip

    def origin(*items: dict[str, object], basis: str | None = "engine") -> str | None:
        own = {**image, "page_origin_basis": basis}
        doc = {"result": {"items": [*items, own]}}
        return fetch_gate.final_origin(doc, own, f"/result/items/{len(items)}")

    assert origin(page) == "domain:site-a.com"
    assert origin(page, basis=None) == "domain:example.org"  # no basis (B-096)
    assert origin() == "domain:example.org"  # no page fetched
    assert origin({**page, "requested_as": "image"}) == "domain:example.org"  # B-151
    assert origin({**page, "requested_as": None}) == "domain:example.org"  # an older record
    assert origin({**page, "outcome": "http_error", "final_url": None}) == "domain:example.org"
    other: dict[str, object] = {**page, "candidate": {"revsearch_sha256": "0" * 64, "id": "K2"}}
    assert origin(other) == "domain:example.org"  # another candidate's page


# --- Pages and images joined wrongly -------------------------------------------------------


def test_an_image_not_on_its_page_gets_no_page_origin(tmp_path: Path, media: MediaFixtures) -> None:
    """Attack (ADR-0015 section 3: the page URL is never a URL typed in an import list; an
    agent-typed origin must not count as an independent source): an imported candidate pairs
    the page `bbc.co.uk/news/1` (fetched; it shows `bbc.co.uk/img/real.jpg` only) with an image
    on `uploads.attacker.example`, a copy of the subject. The match record gives that copy the
    origin `domain:bbc.co.uk` as an `identical` copy, and two such imports merge two sites.
    Since M4-11 (ADR-0023 section 2.1, B-096) the image item has no page origin basis (an
    import, not listed, another domain), so the row is accepted with the picture host's origin,
    never the page's."""
    run = make_run(tmp_path, media.camera)
    page = "https://www.bbc.co.uk/news/1"
    items = [
        page_item(ref(1), page, image_urls=["https://www.bbc.co.uk/img/real.jpg"]),
        image_item(
            run,
            media.camera,
            "fake.jpg",
            ref(1),
            url="https://uploads.attacker-host.com/fake.jpg",
            found_on=page,
            basis=None,  # what fetch.py computes for this pairing (B-096)
        ),
    ]
    record = run_match(run, fetch_output(run, items, "pages/fetch-1.json"))
    (candidate,) = candidates(run, record)
    assert candidate["class"] == "identical"
    assert candidate["page_origin_basis"] is None
    item = add(run, file=record, pointer="/result/candidates/0")
    assert item.origin == "domain:attacker-host.com"
    refused(run, "ORIGIN_MISMATCH", file=record, pointer="/result/candidates/0",
            origin="domain:bbc.co.uk")  # fmt: skip


def test_a_page_requested_as_the_image_url_is_not_the_candidates_page(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Attack (ADR-0015 section 3: the page URL is the final URL of the page's own fetch item,
    never the image's host): candidate K1's page URL `site-a.com/photo` served the picture
    (an image item, requested as the page) and its image URL `img-host.net/x` served HTML (a
    page item, `found_on` set: it was requested as the image URL). `match.py` takes the page
    item regardless of which URL it was requested as, so the image fetched from site-a.com
    gets the origin `domain:img-host.net`, the host the candidate named for its image. Expected:
    the candidate's page was not fetched as a page, so the item is refused."""
    run = make_run(tmp_path, media.camera)
    items = [
        page_item(ref(1), "https://img-host.net/x", found_on="https://site-a.com/photo"),
        image_item(run, media.recompressed, "a.jpg", ref(1), url="https://site-a.com/photo"),
    ]
    record = run_match(run, fetch_output(run, items, "pages/fetch-1.json"))
    (candidate,) = candidates(run, record)
    assert candidate["page_url"] != "https://img-host.net/x", (
        "the image URL's item was used as the candidate's page"
    )


def test_near_dups_of_different_keyframes_do_not_link() -> None:
    """Attack (ADR-0015 section 5: both sites carry copies of the same picture): site A carries
    keyframe 0 of the subject video, site B keyframe 7; since M4-11 (ADR-0023 section 1.8,
    B-098) the record does not link them."""

    def rows(frame_b: int) -> dict[str, Any]:
        def row(site: str, frame: int) -> dict[str, Any]:
            return {"class": "recompressed", "keyframe": frame,
                    "page_url": f"https://{site}/1", "page_origin_basis": "engine",
                    "image_url": f"https://{site}/a.jpg"}  # fmt: skip

        return {"result": {"candidates": [row("site-a.com", 0), row("site-b.org", frame_b)]}}

    assert merge_links("irr.match/1", rows(7), "/result") == frozenset()
    linked = frozenset({frozenset({"domain:site-a.com", "domain:site-b.org"})})
    assert merge_links("irr.match/1", rows(0), "/result") == linked  # same keyframe: linked
