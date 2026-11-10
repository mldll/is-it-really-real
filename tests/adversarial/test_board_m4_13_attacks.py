"""Adversarial tests for task M4-13: the earliest copy and the edit tags after M3 (ADR-0023
section 3; EVIDENCE-RULES sections 7, 8.0, 8.3 step 5, 9 and I14b).

Under attack: B-099 (`ORIGIN_TRACED`, `ORIGIN_AI` and `LOCAL_EDIT` count only from a timeline
whose match record lists every recorded fetch output holding a fetched image;
`outputs.uncovered_fetch_outputs`, `board_check._partial_timeline`, `board_rules._View`), B-100
(`AUTHENTIC` withheld while a cited timeline shows a `NEAR_DUP`-class copy archived more than
24 hours before a time claim; `board_rules._earlier_copies_shown`), and the predicate changes
B-107 (`firstseen_model.tie_url`), B-138 a/b/c, B-139, B-127 and B-137.

Each docstring names the rule under attack. A plain failing test is an attack the rules as
written forbid but the code allows; a strict `xfail` is one the rules as written allow but that
defeats their stated purpose, and its reason names it as an `[ARCH]` question for the
maintainer; every other test is an attack that failed ("Holds.").

The audit's plain failures were fixed in M4-13 and now pass with their attack unchanged: a
hard link (or a deleted or changed output) no longer hides a fetch output from coverage
(`outputs._required_fetch_output` fails closed), a firstseen record that does not validate is a
predicate error whatever the pointer (`board_check`), an impossible calendar date does not
validate (`firstseen_model.UtcTimestamp`), and `tie_url` no longer runs a URL parser (an empty
query, a tab or a newline is kept).
Its two `[ARCH]` questions were decided by the maintainer on 2026-11-10 (ADR-0023 sections 3.1
and 3.8 as amended) and pass since: `fetch.py` never replaces a recorded fetch output, and a
failed archive lookup of a `NEAR_DUP`-class candidate of a cited timeline withholds `AUTHENTIC`
while the board has a time claim with a value.

Fetch outputs are recorded through `RunDir.write_output` as `fetch.py` writes them (with the
installed statement-rules hash), match records are written by `match.py` and firstseen records
by `firstseen.py` against an `httpx.MockTransport` archive, except in the predicate-level tests,
which record `irr.firstseen/1` results directly (`tests/gate_records.py`, as the M3-06 record
consistency tests do). No ledger line is forged.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import fetch
import firstseen
import match
import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import GateTag
from irr_common.board_model import Evidence
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board
from irr_common.cli import BadInputError, RefusedError
from irr_common.fetch_model import FetchItem
from irr_common.firstseen_model import FirstseenResult, TimelineCandidate, tie_url
from irr_common.gates import firstseen as gate
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import (
    FakeArchive,
    body_digest,
    cdn,
    image_item,
    page_item,
    ref,
    run_firstseen,
    run_match,
)
from tests.adversarial.test_board_m3_06_attacks import (
    CREDIT_A,
    EDIT_SITE,
    NEAR_SITE,
    SITE_A,
    SITE_B,
    FlakyArchive,
    add,
    at,
    fetch_output,
    make_run,
    support_context,
    tags_at,
    timeline,
    verdict,
)
from tests.conftest import write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.gate_records import RUN_ID, evaluate
from tests.gate_records import make_run as make_gate_run

C = GateTag
SCHEMA = "irr.firstseen/1"
START_2026 = {"start": "2026-03-01T00:00:00Z", "end": "2026-03-01T23:59:59Z"}
CREDIT = {"rule": "meta:author", "excerpt": {"text": "Jane Example", "untrusted": True}}
T11 = "2011-01-01T00:00:00Z"


@pytest.fixture(scope="module")
def gate_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_gate_run(tmp_path_factory.mktemp("m413a") / RUN_ID)


def cand(cid: str, cls: str, archived_at: str | None, **fields: Any) -> dict[str, Any]:
    status = fields.pop("archive_status", "found" if archived_at else "none")
    return {
        "id": cid, "class": cls, "covers_subject": True, "page_url": f"https://site-{cid}.com/p",
        "image_url": f"https://site-{cid}.com/{cid}.jpg", "archived_at": archived_at,
        "archive_status": status, "page_first_archived_at": None,
        "declared_published_at": None, "attributions": [], "ai_statements": [],
        "page_origin_basis": "engine", "mirrored": False, **fields,
    }  # fmt: skip


def rec(*candidates: dict[str, Any]) -> dict[str, Any]:
    """A record with the earliest copy `firstseen.py` would write for `candidates`."""
    parsed = [TimelineCandidate.model_validate(c) for c in candidates]
    parsed.sort(key=lambda c: (c.archived_at or "~", int(c.id[1:])))
    top = firstseen.earliest(parsed)
    return {
        "candidates": [c.model_dump(mode="json", by_alias=True) for c in parsed],
        "earliest": None if top is None else top.model_dump(mode="json"),
        "rules_sha256": gate.installed_rules_sha256(),
        "wayback": "cdx",
    }


def partial(run: RunDir) -> list[str]:
    result, _ = check_board(load_board(run), run)
    assert not result.violations, [i.message for i in result.violations]
    return [i.evidence_id or "" for i in result.warnings if i.code == "PARTIAL_TIMELINE"]


# --- B-099: hiding a fetch output from coverage ------------------------------------------------


@dataclass
class Subset:
    """A run whose credited copy a.jpg (archived 10 h after C1's start) is in `pages/fetch-a.json`
    and an older copy b.jpg (archived 2019) in `pages/fetch-b.json`; the cited timeline was made
    by `match.py --fetch pages/fetch-a.json` (a subset), so it shows a.jpg only."""

    run: RunDir
    older: str
    item: Evidence


def subset_timeline(tmp_path: Path, media: MediaFixtures) -> Subset:
    run = make_run(tmp_path, media.camera, [("time", START_2026), ("place", None)])
    fa = fetch_output(run, [page_item(ref(1), SITE_A, attributions=[CREDIT_A]),
                            image_item(run, media.recompressed, "a.jpg", ref(1), found_on=SITE_A)],
                      "pages/fetch-a.json")  # fmt: skip
    fb = fetch_output(run, [page_item(ref(2), SITE_B),
                            image_item(run, media.resized, "b.jpg", ref(2), found_on=SITE_B)],
                      "pages/fetch-b.json")  # fmt: skip
    record = run_match(run, fa, out="match/a.json")
    archive = FakeArchive()
    archive.captures[cdn("a.jpg")] = [("20260301100000", "200", body_digest(run, "a.jpg"))]
    archive.captures[cdn("b.jpg")] = [("20190101000000", "200", body_digest(run, "b.jpg"))]
    rel, doc = run_firstseen(run, record, archive, out="timeline/a.json")
    assert doc["result"]["earliest"]["image_url"] == cdn("a.jpg")
    traced = add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    assert traced.gate_tags == [C.ORIGIN_TRACED]
    support_context(run, "C1", "C2")
    # the subset is seen: PARTIAL_TIMELINE and no AUTHENTIC
    assert partial(run) == [traced.id]
    assert verdict(run).verdict == "UNVERIFIED"
    return Subset(run=run, older=fb, item=traced)


def gone_item() -> FetchItem:
    """b.jpg's image item as `fetch.py` writes it once the picture answers 404."""
    return FetchItem(
        requested_url=cdn("b.jpg"), final_url=cdn("b.jpg"), outcome="http_error", status=404,
        content_type="text/html", kind=None, body=None, text=None, text_truncated=False,
        sha1_base32=None, title=None, dates=[], attributions=[], ai_statements=[], image_urls=[],
        candidate=ref(2), found_on=SITE_B, notes=[], requested_as="image",
    )  # fmt: skip


def test_the_full_timeline_of_the_subset_run_withholds_authentic(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. B-099 and B-100 together, the baseline of the hiding attacks below: re-running
    `match.py` without `--fetch` and `firstseen.py` shows b.jpg (2019) as the earliest copy (no
    credit: no `ORIGIN_TRACED`) and, cited, withholds `AUTHENTIC` (8.3 step 5)."""
    s = subset_timeline(tmp_path, media)
    _, path = match.run_match(s.run, fetches=None, file=None, out="match/all.json")
    archive = FakeArchive()
    archive.captures[cdn("a.jpg")] = [("20260301100000", "200", body_digest(s.run, "a.jpg"))]
    archive.captures[cdn("b.jpg")] = [("20190101000000", "200", body_digest(s.run, "b.jpg"))]
    rel, doc = run_firstseen(s.run, s.run.relative(path), archive, out="timeline/all.json")
    assert doc["result"]["earliest"]["image_url"] == cdn("b.jpg")
    assert tags_at(s.run, rel, "/result/earliest", "H:authentic") == frozenset()
    add(s.run, target="H:authentic", file=rel, pointer="/result/earliest")
    assert verdict(s.run).verdict == "UNVERIFIED"


def test_a_hard_link_to_a_fetch_output_hides_it_from_coverage(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Section 8.0 (B-099), I14b. The rule: the timeline must cover every `irr.fetch/1` output
    recorded in the run (latest ledger line per path, current bytes) holding a fetched image.
    A second hard link to `pages/fetch-b.json` (here outside the run) leaves its path, ledger
    line and bytes unchanged, and `match.py` still reads and compares it (its `recorded` check
    does not look at links, and its default lists it). `uncovered_fetch_outputs` reads the
    output through `recorded_fetch_results`, which skips a file with two links ("lists
    nothing"): the subset timeline then covers the run, `PARTIAL_TIMELINE` disappears, and its
    `ORIGIN_TRACED` gives `AUTHENTIC` although the run holds a copy archived in 2019 that the
    timeline never compared. A fail-closed reader used for a fail-open question."""
    s = subset_timeline(tmp_path, media)
    os.link(s.run.path / s.older, tmp_path / "elsewhere.json")
    assert s.older in match.every_fetch_output(s.run)  # match.py still treats it as an output
    compared, _ = match.candidate_sources(s.run, [s.older])
    assert [c.item.body.path for c in compared if c.item.body] == ["pages/images/b.jpg"]
    assert verdict(s.run).verdict != "AUTHENTIC"
    assert partial(s.run) == [s.item.id]


@pytest.mark.parametrize("how", ["refetched-offline", "deleted", "changed"])
def test_destroying_the_older_fetch_output_makes_a_subset_timeline_count(
    tmp_path: Path, media: MediaFixtures, how: str
) -> None:
    """Section 8.0 (B-099), ADR-0023 section 3.1 ("a subset can hide an earlier copy"). The run
    fetched an older copy b.jpg (archived 2019); the cited timeline was made without it. Then
    `pages/fetch-b.json` is replaced: by `fetch.py` run again with the same URL list (the same
    default `--out`, `pages/fetch-{sha8}.json`) once b.jpg answers 404, by deleting it, or by
    changing one byte. The rule read only the latest ledger line per path with its current
    bytes, so the output held no fetched image any more (or listed nothing), the subset
    timeline covered the run, and its `ORIGIN_TRACED` gave `AUTHENTIC`. Since M4-13 a deleted
    or changed output fails closed (it must be covered), and `fetch.py` writes a retry to a new
    path (maintainer decision 2026-11-10), so the old output stays required; `pages/images/b.jpg`,
    the fetched older copy, is still in the run."""
    s = subset_timeline(tmp_path, media)
    path = s.run.path / s.older
    if how == "refetched-offline":
        # fetch.py never replaces a recorded fetch output (ADR-0023 section 3.1 as amended in
        # M4-13): --out onto it is refused, and the default name moves on to a free one
        with pytest.raises(RefusedError, match="refusing to replace"):
            fetch.fetch_out_path(s.run, s.older, "0000000b")
        retry = fetch.fetch_out_path(s.run, None, "0000000b")
        assert s.run.relative(retry) == "pages/fetch-0000000b.json"
        fetch_output(s.run, [page_item(ref(2), SITE_B), gone_item()], s.run.relative(retry))
        assert s.run.relative(fetch.fetch_out_path(s.run, None, "0000000b")) == (
            "pages/fetch-0000000b-2.json"
        )
    elif how == "deleted":
        path.unlink()
    else:
        path.write_bytes(path.read_bytes() + b"\n")
    assert (s.run.path / "pages" / "images" / "b.jpg").is_file()
    assert verdict(s.run).verdict != "AUTHENTIC"
    assert partial(s.run) == [s.item.id]


@pytest.mark.parametrize(
    ("later", "covered"),
    [("page-picture", False), ("too-small-picture", True), ("image-without-body", True)],
)
def test_coverage_requires_exactly_the_items_match_compares(
    tmp_path: Path, media: MediaFixtures, later: str, covered: bool
) -> None:
    """Holds. Section 8.0 (B-099 scope): a later output holding a page picture (an image item
    with `page_image_index`, fetched with a body) must be covered; an output whose only image
    item is `too_small` or has no body need not be, and `match.py` compares neither (it skips
    items without outcome `fetched` and a body), so nothing comparable is hidden."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    _, rel, _ = timeline(run, [("a.jpg", media.recompressed, SITE_A,
                                [page_item(ref(1), SITE_A, attributions=[CREDIT_A])])],
                         FakeArchive(), {"a.jpg": "20190501120000"})  # fmt: skip
    traced = add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    picture = image_item(run, media.resized, "p.jpg", ref(5), found_on=SITE_B)
    if later == "page-picture":
        picture = picture.model_copy(update={"page_image_index": 0})
    elif later == "too-small-picture":
        picture = picture.model_copy(
            update={"page_image_index": 0, "outcome": "too_small", "body": None}
        )
    else:
        picture = picture.model_copy(update={"body": None})
    later_rel = fetch_output(run, [page_item(ref(5), SITE_B, image_urls=[cdn("p.jpg")]), picture],
                             "pages/fetch-later.json")  # fmt: skip
    compared, _ = match.candidate_sources(run, [later_rel])
    assert bool(compared) == (not covered)
    assert partial(run) == ([] if covered else [traced.id])


def test_an_output_of_another_run_cannot_be_compared_so_need_not_be_covered(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. Section 8.0 (B-099), `recorded_fetch_results` ("this run"): a recorded fetch
    output carrying another run's ID is not required, and `match.py` refuses to compare it
    (exit 2), so leaving it out hides no copy a timeline of this run could show."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    _, rel, _ = timeline(run, [("a.jpg", media.recompressed, SITE_A,
                                [page_item(ref(1), SITE_A, attributions=[CREDIT_A])])],
                         FakeArchive(), {"a.jpg": "20190501120000"})  # fmt: skip
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    from irr_common.fetch_model import FetchResult

    other = FetchResult(items=[image_item(run, media.resized, "o.jpg", None)],
                        rules_sha256=gate.installed_rules_sha256(), user_agent="test")  # fmt: skip
    write_test_output(run, "pages/fetch-other.json", other.model_dump(mode="json"), inputs=[],
                      schema="irr.fetch/1", run_id="20250101T000000Z-deadbeef")  # fmt: skip
    with pytest.raises(BadInputError, match="another run"):
        match.run_match(run, fetches=["pages/fetch-other.json"], file=None, out=None)
    assert partial(run) == []


def test_a_rewritten_match_record_leaves_the_old_timeline_partial(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. Section 8.0 (B-099): coverage reads the match record named by the timeline's
    inputs at its latest ledger line and same bytes; re-running `match.py` with every output to
    the same `--out` path does not make the old subset timeline count: the old record no longer
    traces (`GATES_CHANGED`, a violation: no verdict at all)."""
    s = subset_timeline(tmp_path, media)
    match.run_match(s.run, fetches=None, file=None, out="match/a.json")
    result, _ = check_board(load_board(s.run), s.run)
    codes = {i.code for i in result.issues if i.evidence_id == s.item.id}
    assert codes & {"PARTIAL_TIMELINE", "GATES_CHANGED"}, codes


def test_local_edit_from_a_partial_timeline_does_not_give_manipulated(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Holds. Section 8.0 (B-099), I14b: an edited variant e.jpg (2011) dated by a timeline made
    without the fetch output of an unedited copy has `LOCAL_EDIT`, which then counts for the
    conflict check only: no `MANIPULATED`, and a `not counted:` note names the record."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    archive = FakeArchive()
    _, rel, doc = timeline(run, [("e.jpg", media.edited, EDIT_SITE, [])], archive,
                           {"e.jpg": "20110101000000"})  # fmt: skip
    assert tags_at(run, rel, at(doc, "e.jpg"), "H:manipulated") == {C.LOCAL_EDIT}
    edit = add(run, target="H:manipulated", file=rel, pointer=at(doc, "e.jpg"))
    assert verdict(run).verdict == "MANIPULATED"  # a covering timeline counts
    fetch_output(run, [image_item(run, media.resized, "b.jpg", None)], "pages/fetch-later.json")
    assert partial(run) == [edit.id]
    report = verdict(run)
    assert report.verdict != "MANIPULATED"
    assert any(n.startswith("not counted:") and rel in n for n in report.notes), report.notes


# --- B-100: escaping the cited-timeline check ----------------------------------------------------


def test_a_failed_lookup_of_a_near_duplicate_hides_an_older_copy_from_b100(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """8.3 step 5 (B-100) with ADR-0018 ("a failed lookup is not no capture"). The archive holds
    the credited copy a.jpg 10 h after the claimed start and a near-duplicate n.jpg from 2019:
    with every lookup answered, the record shows n.jpg and `AUTHENTIC` is withheld
    (`tests/test_board_timeline.py`). When only n.jpg's lookup fails, the record covers the
    run, `ORIGIN_TRACED` is not withheld (n.jpg cannot be the earliest copy), the record holds
    no date for B-100 to read, and the verdict was `AUTHENTIC`. Since M4-13 (ADR-0023 section
    3.8 as amended, maintainer decision 2026-11-10) the failed lookup withholds `AUTHENTIC`
    while the board has a time claim with a value."""
    run = make_run(tmp_path, media.camera, [("time", START_2026), ("place", None)])
    copies = [("a.jpg", media.recompressed, SITE_A,
               [page_item(ref(1), SITE_A, attributions=[CREDIT_A])]),
              ("n.jpg", media.stretched_blur, NEAR_SITE, [])]  # fmt: skip
    archive = FakeArchive()
    times = {"a.jpg": "20260301100000", "n.jpg": "20190101000000"}
    match_rel, good, doc = timeline(run, copies, archive, times)
    assert C.EARLIER_COPY in tags_at(run, good, at(doc, "n.jpg"), "C1")  # the archive has it
    flaky = FlakyArchive(captures=archive.captures)
    flaky.down = frozenset({cdn("n.jpg")})
    rel, doc = run_firstseen(run, match_rel, flaky, out="timeline/flaky.json")
    row = doc["result"]["candidates"][int(at(doc, "n.jpg").rsplit("/", 1)[1])]
    assert (row["class"], row["archive_status"]) == ("near_duplicate", "unavailable")
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1", "C2")
    assert partial(run) == []
    report = verdict(run)
    assert report.verdict != "AUTHENTIC"
    assert any("the lookup of candidate" in n and "run firstseen.py again" in n
               for n in report.notes), report.notes  # fmt: skip


@pytest.mark.parametrize("how", ["other-name", "untraced-copy", "observed-no-pointer",
                                 "edited-row-pointer"])  # fmt: skip
def test_b100_reads_the_record_however_it_is_cited(
    tmp_path: Path, media: MediaFixtures, how: str
) -> None:
    """Holds. 8.3 step 5 (B-100): "any `irr.firstseen/1` record cited by an item of the board
    (any kind, target, direction or strength)". One match record of every fetch output (a.jpg
    credited, n.jpg a near-duplicate, e.jpg edited); a first `firstseen.py` call finds only
    a.jpg (10 h after the start) and gives a covering `ORIGIN_TRACED` and `AUTHENTIC`; a later
    call of the same match record finds n.jpg from 2019. That second record is cited too:
    written under another file name (`--out notes/...`), as an untraced copy in another
    directory, by an `observed` item without a pointer, or at its `edited` row for the place
    claim. Every way withholds `AUTHENTIC` with the note naming the second record."""
    run = make_run(tmp_path, media.camera, [("time", START_2026), ("place", None)])
    copies = [("a.jpg", media.recompressed, SITE_A,
               [page_item(ref(1), SITE_A, attributions=[CREDIT_A])]),
              ("n.jpg", media.stretched_blur, NEAR_SITE, []),
              ("e.jpg", media.edited, EDIT_SITE, [])]  # fmt: skip
    archive = FakeArchive()
    match_rel, good, _ = timeline(run, copies, archive, {"a.jpg": "20260301100000"})
    add(run, target="H:authentic", file=good, pointer="/result/earliest")
    support_context(run, "C1", "C2")
    assert partial(run) == []
    assert verdict(run).verdict == "AUTHENTIC"
    archive.captures[cdn("n.jpg")] = [("20190101000000", "200", body_digest(run, "n.jpg"))]
    archive.captures[cdn("e.jpg")] = [("20250101000000", "200", body_digest(run, "e.jpg"))]
    out = "notes/old-copies.json" if how == "other-name" else "timeline/second.json"
    other, doc = run_firstseen(run, match_rel, archive, out=out)
    near = at(doc, "n.jpg")
    cited: dict[str, Any]
    if how == "other-name":
        cited = {"target": "C2", "pointer": near}
    elif how == "untraced-copy":
        copy = run.path / "notes" / "copy.json"
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes((run.path / other).read_bytes())
        other = "notes/copy.json"
        cited = {"target": "C2", "kind": "observed", "family": None, "strength": 2.0,
                 "pointer": near, "origin": "agent"}  # fmt: skip
    elif how == "observed-no-pointer":
        cited = {"target": "H:manipulated", "kind": "observed", "family": None, "strength": 2.0,
                 "pointer": None, "origin": "agent"}  # fmt: skip
    else:
        cited = {"target": "C2", "pointer": at(doc, "e.jpg")}
    add(run, file=other, **cited)
    result, found = check_board(load_board(run), run)
    assert not result.violations, [i.message for i in result.violations]
    report = derive_verdict(load_board(run), found, result.predicate_errors, result.run_facts)
    assert report.verdict != "AUTHENTIC"
    assert any("cite it against C1" in n and other in n for n in report.notes), (
        report.verdict,
        report.integrity,
        report.notes,
        result.timeline_copies,
    )


def test_a_malformed_timeline_cited_without_a_pointer_escapes_b100(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """8.3 step 5 (B-100) and section 7 / ADR-0012 ("a record that does not validate is a
    predicate error", `gates/firstseen.py`). A traced `irr.firstseen/1` record holding a
    near-duplicate archived in 2019, whose result does not validate (that row says `none` while
    dated), is cited by an `observed` item without a pointer. `_timeline` drops the record (no
    B-100 copies), and the predicate returns no tags for a pointer-less item before it
    validates anything (no `PREDICATE_ERROR`): the board holds a cited timeline showing an older
    copy, and the verdict is `AUTHENTIC`. Cited at a candidate pointer the same record is a
    predicate error. Low: `firstseen.py` writes only records that validate."""
    run = make_run(tmp_path, media.camera, [("time", START_2026), ("place", None)])
    credited = ("a.jpg", media.recompressed, SITE_A,
                [page_item(ref(1), SITE_A, attributions=[CREDIT_A])])  # fmt: skip
    _, good, _ = timeline(run, [credited], FakeArchive(), {"a.jpg": "20260301100000"})
    add(run, target="H:authentic", file=good, pointer="/result/earliest")
    support_context(run, "C1", "C2")
    assert verdict(run).verdict == "AUTHENTIC"
    broken = rec(cand("M1", "near_duplicate", "2019-01-01T00:00:00Z"))
    broken["candidates"][0]["archive_status"] = "none"
    write_test_output(run, "notes/broken.json", broken, schema=SCHEMA)
    item = add(run, target="C2", kind="observed", family=None, strength=2.0,
               file="notes/broken.json", pointer=None, origin="agent")  # fmt: skip
    assert verdict(run).verdict == "UNVERIFIED"
    result, _ = check_board(load_board(run), run)
    assert item.id in result.predicate_errors


# --- Crashing check -------------------------------------------------------------------------------


def test_an_impossible_calendar_date_does_not_crash_check(gate_run: RunDir) -> None:
    """Sections 7 and 9, ADR-0012: a record that validates gives tags or a predicate error, and
    `check` exits 0 with a warning; nothing in a cited output may crash it. `RFC3339_UTC` checks
    digits only, so `2009-02-30T00:00:00Z` validates as a `TimelineCandidate`; the
    `/result/earliest` predicate never parses a `near_duplicate` row's date, so the item gets
    `ORIGIN_TRACED`, and `check_board` then collects the row as a B-100 copy and
    `_earlier_copies_shown` raises `ValueError` (from `strptime`) inside `check` for any board
    with a time claim with a value. Low: `firstseen.py` writes only dates `strptime` parsed
    (`wayback.to_rfc3339`); it needs another writer of the schema."""
    record = rec(cand("M1", "recompressed", T11, attributions=[CREDIT]),
                 cand("M2", "near_duplicate", "2009-02-28T00:00:00Z"))  # fmt: skip
    record["candidates"][0]["archived_at"] = "2009-02-30T00:00:00Z"  # another writer's record
    rel = "timeline/bad-date.json"
    write_test_output(gate_run, rel, record, schema=SCHEMA)
    item = add(gate_run, target="H:authentic", file=rel, pointer="/result/earliest")
    assert item.gate_tags == []  # since M4-13 the record does not validate: a predicate error
    board = load_board(gate_run)
    result, found = check_board(board, gate_run)  # must not raise
    assert item.id in result.predicate_errors
    report = derive_verdict(board, found, result.predicate_errors, result.run_facts)
    assert report.verdict != "AUTHENTIC"


# --- B-107: ties ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://cdn.site-a.com/a.jpg?",  # an empty query
        "https://cdn.site-a.com/a.jpg#",  # an empty fragment
        "https://cdn.site-a.com/a\t.jpg",  # a tab (WHATWG: removed by urlsplit)
        "https://cdn.site-a.com/a.jpg\n",  # a newline
    ],
)
def test_tie_url_changes_only_scheme_and_default_port(url: str) -> None:
    """Section 7 `ORIGIN_TRACED` (B-107): "page and image URLs are compared with the scheme
    lower-cased, `http` read as `https` and default ports dropped"; `tie_url` promises "the rest
    unchanged". `urlsplit`/`urlunsplit` also drop an empty `?` or `#` and remove tabs and
    newlines anywhere in the URL, so URLs that differ in more than scheme and port compare
    equal."""
    assert tie_url(url) == url


def test_urls_differing_in_an_empty_query_still_tie(gate_run: RunDir) -> None:
    """Section 7 `ORIGIN_TRACED`, ADR-0018 decision 3 with B-107: copies that differ in image URL
    and tie for the earliest copy leave none, and only scheme and default port are normalised.
    Two credited copies on the same page archived in the same second, one at `.../a.jpg` and
    one at `.../a.jpg?`, are different copies by that rule (no earliest copy, no
    `ORIGIN_TRACED`); `tie_url` reads them as one copy listed twice, so `firstseen.py` names
    the lowest ID and the predicate agrees and gives `ORIGIN_TRACED`. Low: needs two candidate
    URLs that differ only so."""
    page = "https://www.site-a.com/story"
    record = rec(
        cand("M1", "recompressed", T11, attributions=[CREDIT], page_url=page,
             image_url="https://cdn.site-a.com/a.jpg"),
        cand("M2", "resized", T11, attributions=[CREDIT], page_url=page,
             image_url="https://cdn.site-a.com/a.jpg?"),
    )  # fmt: skip
    found = evaluate(gate_run, SCHEMA, record, pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert found.warnings == ()
    assert C.ORIGIN_TRACED not in found.tags


TRICKY = [
    ("https://a.com:/x", "https://a.com/x"),
    ("https://a.com:0443/x", "https://a.com/x"),
    ("https://[::1]:443/x", "http://[::1]/x"),
    ("http://a.com:443/x", "https://a.com:443/x"),
    ("https://user@a.com:443/x", "http://user@a.com/x"),
    ("https://a.com:99999/x", "https://a.com/x"),
    ("https://a.com:bad/x", "https://a.com/x"),
    ("HTTPS://A.com/x", "https://a.com/x"),
    ("https://a.com:443:443/x", "http://a.com:443/x"),
    ("http://a.com:80", "https://a.com"),
]


@pytest.mark.parametrize(("first", "second"), TRICKY)
def test_firstseen_and_the_predicate_agree_on_tricky_spellings(
    gate_run: RunDir, first: str, second: str
) -> None:
    """Holds. B-107 (ADR-0023 section 3.6): `firstseen.py` and the predicate share `tie_url`, so
    for empty, zero-padded, out-of-range and malformed ports, IPv6 hosts, user info and host
    case they agree on whether two same-second copies are one copy (the record's earliest copy
    passes the predicate's consistency check, never a predicate error), and they give
    `ORIGIN_TRACED` exactly when `firstseen.py` names an earliest copy."""
    record = rec(
        cand("M1", "recompressed", T11, attributions=[CREDIT], page_url=first),
        cand("M2", "resized", T11, attributions=[CREDIT], page_url=second,
             image_url="https://site-M1.com/M1.jpg"),
    )  # fmt: skip
    gate._check_earliest(FirstseenResult.model_validate(record))
    found = evaluate(gate_run, SCHEMA, record, pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert found.warnings == ()
    assert (C.ORIGIN_TRACED in found.tags) == (record["earliest"] is not None)


# --- B-138, B-139, B-127, B-137: predicate rows not covered by the task's tests -----------------


@pytest.mark.parametrize(
    ("case", "others", "traced"),
    [
        # an unavailable mirrored or keyframe-less whole copy still withholds (B-138 a)
        (
            "unavailable-mirrored",
            [cand("M2", "identical", None, archive_status="unavailable", mirrored=True)],
            False,
        ),
        # an edited page picture archived before still withholds (B-138 b reads every edit)
        (
            "edited-page-picture-earlier",
            [cand("M2", "edited", "2010-01-01T00:00:00Z", page_image_index=0)],
            False,
        ),
        # a keyframe on an undated row is still a video subject (B-127)
        ("keyframe-on-undated-row", [cand("M2", "edited", None, keyframe=0)], False),
        # keyframe 0 is a keyframe (not falsy)
        ("keyframe-zero", [cand("M2", "different", None, keyframe=0)], False),
        # an edited variant archived after the earliest copy does not withhold
        ("edited-one-second-later", [cand("M2", "edited", "2011-01-01T00:00:01Z")], True),
    ],
)
def test_origin_traced_guards_have_no_gap(
    gate_run: RunDir, case: str, others: list[dict[str, Any]], traced: bool
) -> None:
    """Holds. Section 7 `ORIGIN_TRACED` and I14b (B-138 a, b; B-127): the guards read every
    candidate whatever its other fields."""
    record = rec(cand("M1", "recompressed", T11, attributions=[CREDIT]), *others)
    assert record["earliest"]["candidate"] == "M1"
    found = evaluate(gate_run, SCHEMA, record, pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert found.warnings == ()
    assert (C.ORIGIN_TRACED in found.tags) == traced


def test_a_mirrored_copy_tied_with_an_upright_one_is_read_from_the_earliest(
    gate_run: RunDir,
) -> None:
    """Holds. B-137 with B-107: a mirrored copy listed under `http` and the upright one under
    `https` in the same second are "one copy listed twice"; the earliest copy is the lowest ID.
    When that is the mirrored one there is no `ORIGIN_TRACED`."""
    page = "https://www.site-a.com/story"
    record = rec(
        cand("M1", "recompressed", T11, attributions=[CREDIT], page_url=page, mirrored=True,
             image_url="https://cdn.site-a.com/a.jpg"),
        cand("M2", "recompressed", T11, attributions=[CREDIT], page_url=page,
             image_url="http://cdn.site-a.com/a.jpg"),
    )  # fmt: skip
    assert record["earliest"]["candidate"] == "M1"
    found = evaluate(gate_run, SCHEMA, record, pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert C.ORIGIN_TRACED not in found.tags
