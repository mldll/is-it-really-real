"""Tests for task M4-13: the earliest copy and the edit tags after M3 (ADR-0023 section 3;
EVIDENCE-RULES sections 7, 8.0, 8.3 step 5, 9 and 10).

Predicate rows (`irr_common/gates/firstseen.py`) are table-driven on recorded `irr.firstseen/1`
results (`tests/gate_records.py`): B-107 (ties compare `http` as `https` and drop default
ports), B-138 a (a failed lookup withholds `ORIGIN_TRACED`), B-138 b (the later-edit guard),
B-138 c (same-second ties withhold `LOCAL_EDIT`), B-139 (page pictures give no `LOCAL_EDIT`),
B-127 (video subjects give no `ORIGIN_TRACED`) and B-137 (a mirrored earliest copy gives no
`ORIGIN_TRACED`). The board rules over the run, B-099 (a timeline must cover every fetch output
of the run) and B-100 (a cited timeline that shows a copy older than a time claim withholds
`AUTHENTIC`), run on records written by `match.py` and `firstseen.py` against a synthetic
archive (the M3-06 adversarial helpers); no ledger line is forged.
"""

import json
from pathlib import Path
from typing import Any

import firstseen
import match
import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import GateTag
from irr_common.board_model import Board, Subject, TimeValue, add_claim
from irr_common.board_rules import RunFacts, TimelineCopy, derive_verdict
from irr_common.board_store import load_board
from irr_common.cli import BadInputError
from irr_common.envelope import UntrustedText
from irr_common.firstseen_model import FirstseenResult, TimelineCandidate, tie_url
from irr_common.gates import firstseen as gate
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import (
    FakeArchive,
    cdn,
    image_item,
    page_item,
    ref,
    run_firstseen,
)
from tests.adversarial.test_board_m3_06_attacks import (
    CREDIT_A,
    NEAR_SITE,
    SITE_A,
    SITE_B,
    add,
    at,
    fetch_output,
    make_run,
    support_context,
    timeline,
    verdict,
)
from tests.conftest import record_fetch, record_fetched_text, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.gate_records import RUN_ID, SUBJECT, evaluate
from tests.gate_records import make_run as make_gate_run

C = GateTag
SCHEMA = "irr.firstseen/1"
CREDIT = {"rule": "meta:author", "excerpt": {"text": "Jane Example", "untrusted": True}}
AI = {"rule": "ai-generated", "excerpt": {"text": "Made with an AI tool", "untrusted": True}}
T10, T11, T12 = "2010-01-01T00:00:00Z", "2011-01-01T00:00:00Z", "2012-01-01T00:00:00Z"


@pytest.fixture(scope="module")
def gate_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_gate_run(tmp_path_factory.mktemp("m413") / RUN_ID)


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


def tags(run: RunDir, record: dict[str, Any], pointer: str, target: str) -> frozenset[GateTag]:
    found = evaluate(run, SCHEMA, record, pointer=pointer, target=target, family="firstseen")
    assert found.warnings == (), found.warnings
    return found.tags


def earliest_tags(run: RunDir, record: dict[str, Any]) -> frozenset[GateTag]:
    return tags(run, record, "/result/earliest", "H:authentic")


def index(record: dict[str, Any], cid: str) -> int:
    return next(i for i, c in enumerate(record["result"]["candidates"]
                                        if "result" in record else record["candidates"])
                if c["id"] == cid)  # fmt: skip


# --- Predicate rows ---------------------------------------------------------------------------

# (case, candidates, ORIGIN_TRACED expected at /result/earliest). M1 is the credited earliest
# copy (2011) in every case.
ORIGIN_TRACED_CASES: list[tuple[str, list[dict[str, Any]], bool]] = [
    ("alone", [], True),
    # B-138 a: a failed lookup that could withhold the tag or name another earliest copy
    ("unavailable-edited", [cand("M2", "edited", None, archive_status="unavailable")], False),
    ("unavailable-whole", [cand("M2", "resized", None, archive_status="unavailable")], False),
    (
        "unavailable-covering-crop",
        [cand("M2", "crop", None, archive_status="unavailable")],
        False,
    ),
    # a copy that cannot be the earliest one, nor show an edit, does not withhold it
    (
        "unavailable-near-dup",
        [cand("M2", "near_duplicate", None, archive_status="unavailable")],
        True,
    ),
    (
        "unavailable-partial-crop",
        [cand("M2", "crop", None, archive_status="unavailable", covers_subject=False)],
        True,
    ),
    (
        "unavailable-different",
        [cand("M2", "different", None, archive_status="unavailable")],
        True,
    ),
    ("none-edited", [cand("M2", "edited", None)], True),  # no capture is not a failed lookup
    # B-138 b: an edited variant archived no later than the earliest copy
    ("edited-earlier", [cand("M2", "edited", T10)], False),
    ("edited-same-second", [cand("M2", "edited", T11)], False),
    ("edited-later", [cand("M2", "edited", T12)], True),
    (
        "edited-earlier-behind-a-near-dup",
        [cand("M2", "edited", T10), cand("M3", "near_duplicate", "2009-01-01T00:00:00Z")],
        False,
    ),
    (
        "edited-earlier-behind-a-partial-crop",
        [
            cand("M2", "edited", T10),
            cand("M3", "crop", "2009-01-01T00:00:00Z", covers_subject=False),
        ],
        False,
    ),
    # B-127: a video subject (its rows carry a keyframe)
    ("video", [cand("M2", "different", None, keyframe=3)], False),
]


@pytest.mark.parametrize(
    ("case", "others", "traced"), ORIGIN_TRACED_CASES, ids=[c[0] for c in ORIGIN_TRACED_CASES]
)
def test_origin_traced_rows(
    gate_run: RunDir, case: str, others: list[dict[str, Any]], traced: bool
) -> None:
    """B-138 a, B-138 b, B-127 (EVIDENCE-RULES section 7 `ORIGIN_TRACED`). Where only a failed
    lookup withholds the tag (B-138 a), the earliest copy shows `TRACED_HOLD` instead (ADR-0030
    section 13, M6-23)."""
    record = rec(cand("M1", "recompressed", T11, attributions=[CREDIT]), *others)
    assert record["earliest"]["candidate"] == "M1"
    held = frozenset({C.TRACED_HOLD}) if case.startswith("unavailable-") else frozenset()
    assert earliest_tags(gate_run, record) == (frozenset({C.ORIGIN_TRACED}) if traced
                                               else held)  # fmt: skip


def test_a_video_earliest_copy_keeps_origin_ai_and_earlier_copy(gate_run: RunDir) -> None:
    """B-127: a video subject keeps `ORIGIN_AI` at `/result/earliest` and `EARLIER_COPY` on a
    row matching one keyframe."""
    ai = rec(cand("M1", "recompressed", T11, ai_statements=[AI], keyframe=0))
    assert earliest_tags(gate_run, ai) == {C.ORIGIN_AI}
    credited = rec(cand("M1", "recompressed", T11, attributions=[CREDIT], keyframe=2))
    assert earliest_tags(gate_run, credited) == frozenset()
    assert tags(gate_run, credited, "/result/candidates/0", "C1") == {C.NEAR_DUP, C.EARLIER_COPY}


@pytest.mark.parametrize("mirrored", [True, False])
def test_a_mirrored_earliest_copy_gives_no_origin_traced(gate_run: RunDir, mirrored: bool) -> None:
    """B-137 (first part): a mirrored earliest copy gives no `ORIGIN_TRACED`, still `NEAR_DUP`
    and `EARLIER_COPY`; an upright one gives it."""
    record = rec(cand("M1", "recompressed", T11, attributions=[CREDIT], mirrored=mirrored))
    assert earliest_tags(gate_run, record) == (frozenset() if mirrored
                                               else frozenset({C.ORIGIN_TRACED}))  # fmt: skip
    assert tags(gate_run, record, "/result/candidates/0", "C1") == {C.NEAR_DUP, C.EARLIER_COPY}


# (case, edited candidate fields, other candidates, LOCAL_EDIT expected on M1); a same-second
# copy leaves the order unknown, which shows NEAR_LIMIT_HOLD since M6-06 (ADR-0028 Q6, HELD)
HELD = frozenset({"copy-same-second", "near-dup-same-second", "partial-crop-same-second"})
LOCAL_EDIT_CASES: list[tuple[str, dict[str, Any], list[dict[str, Any]], bool]] = [
    ("alone", {}, [], True),
    ("copy-later", {}, [cand("M2", "recompressed", T11)], True),
    ("copy-earlier", {}, [cand("M2", "recompressed", "2009-01-01T00:00:00Z")], False),
    # B-138 c: a copy archived in the same second
    ("copy-same-second", {}, [cand("M2", "recompressed", T10)], False),
    ("near-dup-same-second", {}, [cand("M2", "near_duplicate", T10)], False),
    (
        "partial-crop-same-second",
        {},
        [cand("M2", "crop", T10, covers_subject=False)],
        False,
    ),
    ("another-edit-same-second", {}, [cand("M2", "edited", T10)], True),
    # B-139: a page picture never gives LOCAL_EDIT
    ("page-picture", {"page_image_index": 0}, [], False),
    (
        "page-picture-before-copies",
        {"page_image_index": 2},
        [cand("M2", "recompressed", T11)],
        False,
    ),
]


@pytest.mark.parametrize(
    ("case", "fields", "others", "edited"), LOCAL_EDIT_CASES, ids=[c[0] for c in LOCAL_EDIT_CASES]
)
def test_local_edit_rows(
    gate_run: RunDir,
    case: str,
    fields: dict[str, Any],
    others: list[dict[str, Any]],
    edited: bool,
) -> None:
    """B-138 c, B-139 (EVIDENCE-RULES section 7 `LOCAL_EDIT`); AC6: the same edited picture
    named directly (no `page_image_index`) gives the tag."""
    record = rec(cand("M1", "edited", T10, **fields), *others)
    found = tags(gate_run, record, f"/result/candidates/{index(record, 'M1')}", "H:manipulated")
    held = frozenset({C.NEAR_LIMIT_HOLD}) if case in HELD else frozenset()
    assert found == (frozenset({C.LOCAL_EDIT}) if edited else held)


# (case, page URL of M2, image URL of M2): M1 is https://www.site-a.com/story, its picture
# https://cdn.site-a.com/a.jpg; both archived in the same second with the same statements.
TIE_CASES = [
    ("http-page", "http://www.site-a.com/story", "https://cdn.site-a.com/a.jpg", True),
    ("http-image", "https://www.site-a.com/story", "http://cdn.site-a.com/a.jpg", True),
    (
        "both-http-default-ports",
        "http://www.site-a.com:80/story",
        "HTTPS://cdn.site-a.com:443/a.jpg",
        True,
    ),
    ("other-port", "https://www.site-a.com:8443/story", "https://cdn.site-a.com/a.jpg", False),
    ("other-host", "https://site-a.com/story", "https://cdn.site-a.com/a.jpg", False),
    ("other-path", "https://www.site-a.com/story2", "https://cdn.site-a.com/a.jpg", False),
]


@pytest.mark.parametrize(("case", "page", "image", "one_copy"), TIE_CASES,
                         ids=[c[0] for c in TIE_CASES])  # fmt: skip
def test_ties_compare_urls_after_scheme_and_port_normalisation(
    gate_run: RunDir, case: str, page: str, image: str, one_copy: bool
) -> None:
    """B-107 (AC5, AC8): the M3-08 C2 pair, one copy listed under `http` and `https`, is one copy
    listed twice: the earliest copy exists (lowest ID) and gives `ORIGIN_TRACED`; another port,
    host or path is another copy (a tie: none). `firstseen.py` and the predicate agree."""
    first = cand(
        "M1",
        "recompressed",
        T11,
        attributions=[CREDIT],
        page_url="https://www.site-a.com/story",
        image_url="https://cdn.site-a.com/a.jpg",
    )
    second = cand("M2", "resized", T11, attributions=[CREDIT], page_url=page, image_url=image)
    record = rec(first, second)
    assert (record["earliest"] is not None) == one_copy
    if one_copy:
        assert record["earliest"]["candidate"] == "M1"
    gate._check_earliest(FirstseenResult.model_validate(record))  # the predicate agrees
    assert earliest_tags(gate_run, record) == (frozenset({C.ORIGIN_TRACED}) if one_copy
                                               else frozenset())  # fmt: skip


@pytest.mark.parametrize(
    ("url", "spelled"),
    [
        ("http://a.com/x", "https://a.com/x"),
        ("HTTP://a.com:80/x?q=1#f", "https://a.com/x?q=1#f"),
        ("https://a.com:443/x", "https://a.com/x"),
        ("https://a.com:80/x", "https://a.com:80/x"),
        ("http://a.com:443/x", "https://a.com:443/x"),
        ("http://a.com:bad/x", "https://a.com:bad/x"),
        ("http://[::1]:80/x", "https://[::1]/x"),
        ("http://u@a.com:80/x?", "https://u@a.com/x?"),
        ("https://a.com:4430/x", "https://a.com:4430/x"),
        (None, None),
    ],
)
def test_tie_url(url: str | None, spelled: str | None) -> None:
    """B-107: the spelling the tie rule compares: scheme and an exact default port only."""
    assert tie_url(url) == spelled


# --- B-099: the timeline covers the whole run ---------------------------------------------------


def credited(media: MediaFixtures) -> tuple[str, Path, str, list[Any]]:
    return ("a.jpg", media.recompressed, SITE_A,
            [page_item(ref(1), SITE_A, attributions=[CREDIT_A])])  # fmt: skip


def rematch(run: RunDir, archive: FakeArchive, out: str) -> tuple[str, dict[str, Any]]:
    """`match.py` without `--fetch` (every recorded fetch output), then `firstseen.py`."""
    _, path = match.run_match(run, fetches=None, file=None, out=f"match/{out}.json")
    return run_firstseen(run, run.relative(path), archive, out=f"timeline/{out}.json")


def warnings_of(run: RunDir, code: str) -> list[str]:
    result, _ = check_board(load_board(run), run)
    assert not result.violations, [i.message for i in result.violations]
    return [i.evidence_id or "" for i in result.warnings if i.code == code]


def test_match_without_fetch_reads_every_recorded_fetch_output(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """`match.py` default (ADR-0023 section 3.1): every recorded `irr.fetch/1` output of the run,
    sorted by path, also one with page items only; none recorded is exit 2."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    with pytest.raises(BadInputError, match=r"no recorded irr\.fetch/1 output"):
        match.run_match(run, fetches=None, file=None, out=None)
    fb = fetch_output(run, [image_item(run, media.resized, "b.jpg", None)], "pages/fetch-b.json")
    fa = fetch_output(run, [image_item(run, media.recompressed, "a.jpg", None)],
                      "pages/fetch-a.json")  # fmt: skip
    _, news = record_fetch(run, "https://news-one.com/story", "A story.\n")
    doc, _ = match.run_match(run, fetches=None, file=None, out=None)
    fetches = [i.path for i in doc.inputs if i.path.startswith(("pages/", "fetch/"))]
    assert fetches == sorted([fa, fb, news])  # page items only: listed, nothing to compare
    assert [c.image_url for c in doc.result.candidates] == [cdn("a.jpg"), cdn("b.jpg")]
    assert doc.params["fetch"] == fetches


def test_a_timeline_counts_until_a_later_fetch_output_holds_an_image(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """AC2 (B-099): a record built from every fetch output gives a counting `ORIGIN_TRACED`
    (`AUTHENTIC`); a later fetch output with a fetched image makes the same item not count
    (`PARTIAL_TIMELINE`, `UNVERIFIED`, the tag still shown for the conflict check), while its
    `EARLIER_COPY` still counts; re-running `match.py` and `firstseen.py` and citing the new
    record counts again."""
    run = make_run(tmp_path, media.camera, [("time", {"start": "2024-05-17T12:00:00Z",
                                                      "end": "2024-05-17T13:00:00Z"})])  # fmt: skip
    archive = FakeArchive()
    _, rel, doc = timeline(run, [credited(media)], archive, {"a.jpg": "20240517140000"})
    assert doc["result"]["earliest"]["page_url"] == SITE_A
    traced = add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    assert traced.gate_tags == [C.ORIGIN_TRACED]
    support_context(run, "C1")
    assert warnings_of(run, "PARTIAL_TIMELINE") == []
    assert verdict(run).verdict == "AUTHENTIC"

    later = [page_item(ref(7), SITE_B), image_item(run, media.resized, "b.jpg", ref(7),
                                                    found_on=SITE_B)]  # fmt: skip
    fetch_output(run, later, "pages/fetch-later.json")
    assert warnings_of(run, "PARTIAL_TIMELINE") == [traced.id]
    report = verdict(run)
    assert report.verdict == "UNVERIFIED"
    assert any("does not cover every fetch output of the run" in n and traced.id in n
               for n in report.notes), report.notes  # fmt: skip

    # EARLIER_COPY from the partial record still counts (a subset hides copies, never adds one)
    old = make_run(tmp_path / "old", media.camera, [("time", {
        "start": "2024-05-17T12:00:00Z", "end": "2024-05-17T13:00:00Z"})])  # fmt: skip
    _, old_rel, old_doc = timeline(old, [credited(media)], FakeArchive(),
                                   {"a.jpg": "20150101000000"})  # fmt: skip
    fetch_output(old, [image_item(old, media.resized, "b.jpg", None)], "pages/fetch-later.json")
    add(old, target="C1", direction="contradicts", file=old_rel, pointer=at(old_doc, "a.jpg"))
    assert verdict(old).verdict == "OUT_OF_CONTEXT"

    archive.captures[cdn("b.jpg")] = [("20240518000000", "200", _digest(run, "b.jpg"))]
    new_rel, new_doc = rematch(run, archive, "all")
    assert new_doc["result"]["earliest"]["page_url"] == SITE_A
    add(run, target="H:authentic", file=new_rel, pointer="/result/earliest")
    assert warnings_of(run, "PARTIAL_TIMELINE") == [traced.id]  # the old item stays partial
    assert verdict(run).verdict == "AUTHENTIC"  # the new item counts


def _digest(run: RunDir, name: str) -> str:
    from tests.adversarial.test_board_m3_04_attacks import body_digest

    return body_digest(run, name)


@pytest.mark.parametrize("later", ["news-page", "image-url"])
def test_only_fetch_outputs_with_an_image_must_be_covered(
    tmp_path: Path, media: MediaFixtures, later: str
) -> None:
    """AC4 (B-099 scope): a later `fetch.py --url` output of a claim's news page (page items
    only) leaves the record covering the run; a `fetch.py --url` output of an image (an earlier
    copy fetched outside any candidate list) makes it partial."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    _, rel, _ = timeline(run, [credited(media)], FakeArchive(), {"a.jpg": "20190501120000"})
    traced = add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    if later == "news-page":
        record_fetched_text(run, "https://news-three.net/story", "A later story.\n")
        assert warnings_of(run, "PARTIAL_TIMELINE") == []
    else:
        fetch_output(run, [image_item(run, media.resized, "old.jpg", None,
                                      url="https://old-blog.net/old.jpg")],
                     "pages/fetch-url.json")  # fmt: skip
        assert warnings_of(run, "PARTIAL_TIMELINE") == [traced.id]


def test_a_partial_timeline_still_counts_for_the_conflict_check(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """B-099: the tags of a partial record keep the conflict check (8.1 step 1): its
    `ORIGIN_TRACED` against an AI tag gives `CONFLICT`, and as an AI tag its `ORIGIN_AI` does."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    _, rel, _ = timeline(run, [credited(media)], FakeArchive(), {"a.jpg": "20190501120000"})
    traced = add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    fetch_output(run, [image_item(run, media.resized, "b.jpg", None)], "pages/fetch-later.json")
    board = load_board(run)
    result, found = check_board(board, run)
    assert result.run_facts.partial_timelines == {traced.id}
    found = {**found, "E99": frozenset({C.META_AI})}
    ai = board.evidence[0].model_copy(update={"id": "E99", "target": "H:ai_generated",
                                             "kind": "inferred"})  # fmt: skip
    with_ai = board.model_copy(update={"evidence": [*board.evidence, ai]})
    report = derive_verdict(with_ai, found, result.predicate_errors, result.run_facts)
    assert report.integrity == "CONFLICT"


# --- B-100: a cited timeline that shows an earlier copy -----------------------------------------

START_2026 = {"start": "2026-03-01T00:00:00Z", "end": "2026-03-01T23:59:59Z"}


@pytest.mark.parametrize(
    ("near_at", "authentic"),
    [("20190101000000", False), ("20260228010000", True), ("20260227235959", False)],
)
def test_authentic_is_withheld_while_a_cited_timeline_shows_an_older_copy(
    tmp_path: Path, media: MediaFixtures, near_at: str, authentic: bool
) -> None:
    """AC3 (B-100): the attributed earliest copy (archived within 24 h of the claim's `start`)
    is cited for H:authentic, the time and place claims are supported; an uncited
    `near_duplicate` row of the same record (a class that cannot be the earliest copy) archived
    in 2019 gives `UNVERIFIED` with the note, integrity as a secondary finding; archived 23 h
    before `start`, `AUTHENTIC`; 24 h and 1 s before, withheld again."""
    run = make_run(tmp_path, media.camera, [("time", START_2026), ("place", None)])
    copies = [credited(media), ("n.jpg", media.stretched_blur, NEAR_SITE, [])]
    _, rel, doc = timeline(run, copies, FakeArchive(),
                           {"a.jpg": "20260301100000", "n.jpg": near_at})  # fmt: skip
    near = doc["result"]["candidates"][int(at(doc, "n.jpg").rsplit("/", 1)[1])]
    assert near["class"] == "near_duplicate"
    assert doc["result"]["earliest"]["image_url"] == cdn("a.jpg")
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1", "C2")
    report = verdict(run)
    if authentic:
        assert report.verdict == "AUTHENTIC"
        return
    assert (report.verdict, report.confidence, report.integrity) == (
        "UNVERIFIED", "none", "AUTHENTIC_CAPTURE")  # fmt: skip
    assert any("meets AUTHENTIC_CAPTURE" in s for s in report.secondary_findings)
    expected = (f"the cited timeline {rel} shows candidate {near['id']} archived "
                f"{near['archived_at']}, before C1; cite it against C1")  # fmt: skip
    assert any(n.startswith("missing: ") and n.endswith(expected) for n in report.notes), (
        report.notes
    )


def test_b100_reads_every_cited_timeline_whatever_the_item(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """B-100: the record may be cited by any item (here an `inferred` note on another
    target); a record nobody cites is not read; a time claim without a value is not compared;
    the earliest qualifying copy is named once per claim."""
    run = make_run(tmp_path, media.camera, [("time", START_2026), ("time", None)])
    _, rel, _ = timeline(run, [credited(media)], FakeArchive(), {"a.jpg": "20260301100000"})
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1", "C2")
    assert verdict(run).verdict == "AUTHENTIC"
    _, other, _ = timeline(run, [("b.jpg", media.resized, SITE_B, [])], FakeArchive(),
                           {"b.jpg": "20200101000000"})  # fmt: skip
    # uncited, the new record (with its earlier copy) is not read: only partial coverage holds
    assert verdict(run).verdict == "UNVERIFIED"
    result, found = check_board(load_board(run), run)
    assert result.timeline_copies == [TimelineCopy(file=rel, candidate="M1",
                                                   archived_at="2026-03-01T10:00:00Z")]  # fmt: skip
    add(run, target="H:manipulated", kind="inferred", family=None, strength=2.0, file=other,
        pointer="/result/candidates/0")  # fmt: skip
    result, found = check_board(load_board(run), run)
    report = derive_verdict(load_board(run), found, result.predicate_errors, result.run_facts)
    notes = [n for n in report.notes if "cite it against" in n]
    assert notes == [n for n in notes if n.endswith("before C1; cite it against C1")]
    assert len(notes) == 1
    assert other in notes[0]


def _board(claims: list[tuple[str, Any]]) -> Board:
    subject = Subject(files=[SUBJECT], claimed_context=UntrustedText(text="X"))
    board = Board(mode="media", run_id=RUN_ID, revision=0, subject=subject)
    for kind, value in claims:
        parsed = TimeValue.model_validate(value) if value else None
        board, _ = add_claim(board, kind, f"A {kind} claim.", parsed)  # type: ignore[arg-type]
    return board


@pytest.mark.parametrize(
    ("archived_at", "start", "held"),
    [
        ("2026-02-27T23:59:59Z", "2026-03-01T00:00:00Z", True),
        ("2026-02-28T00:00:00Z", "2026-03-01T00:00:00Z", False),  # exactly 24 h
        ("2026-03-02T00:00:00Z", "2026-03-01T00:00:00Z", False),
        ("1999-01-01T00:00:00Z", "0001-01-01T00:00:00Z", False),  # no overflow
    ],
)
def test_the_b100_margin_is_that_of_earlier_copy(archived_at: str, start: str, held: bool) -> None:
    """B-100 uses `EARLIER_COPY`'s margin, more than 24 hours before `start`, compared as a
    difference (a claim in year 1 does not overflow); the note only lowers a verdict."""
    from irr_common.board_rules import _earlier_copies_shown, _View

    board = _board([("time", {"start": start, "end": "2026-12-31T00:00:00Z"})])
    view = _View(evidence=(), tags={}, canon={}, scores={}, ratios={},
                 claims={c.id: c for c in board.claims})  # fmt: skip
    copy = TimelineCopy(file="timeline/t.json", candidate="M3", archived_at=archived_at)
    assert bool(_earlier_copies_shown(view, [copy])) == held
    report = derive_verdict(board, {}, facts=RunFacts(timeline_copies=(copy,)))
    assert any("cite it against C1" in n for n in report.notes) == held


def test_run_facts_round_trip_through_check_json(tmp_path: Path, media: MediaFixtures) -> None:
    """`CheckResult` carries the cited timelines' copies (additive field of `irr.check/1`)."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    _, rel, _ = timeline(run, [credited(media)], FakeArchive(), {"a.jpg": "20190501120000"})
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    result, _ = check_board(load_board(run), run)
    data = json.loads(result.model_dump_json())
    assert data["timeline_copies"] == [{"file": rel, "candidate": "M1",
                                        "archived_at": "2019-05-01T12:00:00Z"}]  # fmt: skip


def test_check_reports_partial_timeline_as_a_warning(tmp_path: Path, media: MediaFixtures) -> None:
    """Section 9: `PARTIAL_TIMELINE` is a warning (exit 0), naming the uncovered output."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    _, rel, _ = timeline(run, [credited(media)], FakeArchive(), {"a.jpg": "20190501120000"})
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    fetch_output(run, [image_item(run, media.resized, "b.jpg", None)], "pages/fetch-x.json")
    result, _ = check_board(load_board(run), run)
    (issue,) = [i for i in result.issues if i.code == "PARTIAL_TIMELINE"]
    assert issue.level == "warning"
    assert "pages/fetch-x.json" in issue.message
    assert "ORIGIN_TRACED" in issue.message


# --- B-099 for each of the three tags (verdict rows) --------------------------------------------

# (tag, target of the timeline item, extra items, verdict when the timeline covers the run)
PARTIAL_ROWS = [
    (C.ORIGIN_TRACED, "H:authentic", "AUTHENTIC"),
    (C.ORIGIN_AI, "H:ai_generated", "AI_GENERATED"),
    (C.LOCAL_EDIT, "H:manipulated", "MANIPULATED"),
]


def _partial_board(tag: GateTag, target: str) -> tuple[Board, dict[str, frozenset[GateTag]]]:
    from tests.test_board_verdict import ev, make_board

    items = [
        ev(1, target, origin="domain:a-site.com", family="firstseen"),
        # corroboration for ORIGIN_AI and the context claim's two origins for AUTHENTIC
        ev(
            2,
            "H:ai_generated" if tag == C.ORIGIN_AI else "C1",
            kind="read",
            strength=4.0,
            origin="domain:news-one.com",
        ),
        ev(3, "C1", kind="read", strength=4.0, origin="domain:news-two.org"),
    ]
    return make_board(items), {"E1": frozenset({tag})}


@pytest.mark.parametrize(("tag", "target", "decided"), PARTIAL_ROWS,
                         ids=[str(r[0]) for r in PARTIAL_ROWS])  # fmt: skip
def test_a_partial_timeline_tag_decides_nothing(tag: GateTag, target: str, decided: str) -> None:
    """B-099 for `ORIGIN_TRACED`, `ORIGIN_AI` (with an outside corroboration) and `LOCAL_EDIT`:
    the same board decides with a covering timeline and is `UNVERIFIED` with a partial one, with
    a `not counted:` note naming the item."""
    board, found = _partial_board(tag, target)
    assert derive_verdict(board, found).verdict == decided
    report = derive_verdict(board, found, facts=RunFacts(partial_timelines=frozenset({"E1"})))
    assert report.verdict == "UNVERIFIED"
    assert any(n.startswith(f"not counted: E1 carries {tag} for {target}")
               and "does not cover every fetch output of the run" in n
               for n in report.notes), report.notes  # fmt: skip


@pytest.mark.parametrize("tag", [C.ORIGIN_TRACED, C.ORIGIN_AI])
def test_a_partial_timeline_tag_still_forms_a_conflict_pair(tag: GateTag) -> None:
    """B-099, 8.1 step 1: a partial `ORIGIN_AI` or `ORIGIN_TRACED` still conflicts with the tag
    on the other side of its pair."""
    from tests.test_board_verdict import ev, make_board

    other = C.C2PA_CAPTURE if tag == C.ORIGIN_AI else C.META_AI
    board = make_board([ev(1, "H:authentic", origin="domain:a-site.com"), ev(2, "H:authentic")])
    report = derive_verdict(board, {"E1": frozenset({tag}), "E2": frozenset({other})},
                            facts=RunFacts(partial_timelines=frozenset({"E1"})))  # fmt: skip
    assert report.integrity == "CONFLICT"


def test_no_partial_timeline_warning_without_a_timeline_tag(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """An item with `NEAR_DUP` and `EARLIER_COPY` only gets no `PARTIAL_TIMELINE` warning: those
    tags count from any timeline."""
    run = make_run(tmp_path, media.camera, [("time", {"start": "2024-05-17T12:00:00Z",
                                                      "end": "2024-05-17T13:00:00Z"})])  # fmt: skip
    _, rel, doc = timeline(run, [credited(media)], FakeArchive(), {"a.jpg": "20150101000000"})
    add(run, target="C1", direction="contradicts", file=rel, pointer=at(doc, "a.jpg"))
    fetch_output(run, [image_item(run, media.resized, "b.jpg", None)], "pages/fetch-later.json")
    assert warnings_of(run, "PARTIAL_TIMELINE") == []


def test_firstseen_ignores_the_rules_hash_of_page_only_fetch_outputs(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Decision (M4-13): with `match.py` reading every fetch output, a page-only output written
    with another statement-rules hash (a news page) does not make `firstseen.py` refuse; an
    output its candidates come from still must agree."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    fetch_output(run, [image_item(run, media.recompressed, "a.jpg", ref(1), found_on=SITE_A),
                       page_item(ref(1), SITE_A)], "pages/fetch-a.json")  # fmt: skip
    fetch_output(run, [page_item(ref(2), SITE_B)], "pages/fetch-news.json", rules="1" * 64)
    _, doc = rematch(run, FakeArchive(), "all")
    assert [c["image_url"] for c in doc["result"]["candidates"]] == [cdn("a.jpg")]
    fetch_output(run, [image_item(run, media.resized, "b.jpg", None)], "pages/fetch-b.json",
                 rules="1" * 64)  # fmt: skip
    with pytest.raises(BadInputError, match="different rule files"):
        rematch(run, FakeArchive(), "mixed")


def test_a_video_earlier_copy_still_gives_out_of_context(gate_run: RunDir) -> None:
    """AC7 (B-127): a video subject's credited earliest copy gives no `ORIGIN_TRACED`, while its
    `EARLIER_COPY` row cited against the time claim gives `OUT_OF_CONTEXT`."""
    from irr_common.board_evidence import EvidenceSpec, add_evidence

    record = rec(cand("M1", "recompressed", T11, attributions=[CREDIT], keyframe=1))
    assert earliest_tags(gate_run, record) == frozenset()
    rel = "timeline/video.json"
    write_test_output(gate_run, rel, record, schema=SCHEMA)
    board = load_board(gate_run)
    spec = EvidenceSpec(target="C1", direction="contradicts", kind="computed", strength=20.0,
                        file=rel, pointer="/result/candidates/0", family="firstseen",
                        why="An older copy of the footage.")  # fmt: skip
    board, _ = add_evidence(board, gate_run, spec)
    result, found = check_board(board, gate_run)
    assert not result.violations, [i.message for i in result.violations]
    report = derive_verdict(board, found, result.predicate_errors, result.run_facts)
    assert report.verdict == "OUT_OF_CONTEXT"


# --- B-100: failed archive lookups (ADR-0023 section 3.8 as amended, M4-13) ----------------------

FAILED = TimelineCopy(file="timeline/t.json", candidate="M2", archived_at=None)
OLDER = TimelineCopy(file="timeline/t.json", candidate="M3", archived_at="2019-01-01T00:00:00Z")
LATER = TimelineCopy(file="timeline/t.json", candidate="M4", archived_at="2026-03-01T10:00:00Z")
TIME_2026 = {"start": "2026-03-01T00:00:00Z", "end": "2026-03-01T23:59:59Z"}


@pytest.mark.parametrize(
    ("claims", "copies", "note"),
    [
        ([("time", TIME_2026)], (FAILED,), "the lookup of candidate M2"),
        ([("time", TIME_2026)], (FAILED, LATER), "the lookup of candidate M2"),
        ([("time", TIME_2026)], (FAILED, OLDER), "shows candidate M3 archived"),  # date first
        ([("time", TIME_2026)], (LATER,), None),
        ([("event", None)], (FAILED,), None),  # no time claim with a value: nothing to contradict
        ([("time", None)], (FAILED,), None),
    ],
    ids=[
        "failed",
        "failed-and-later",
        "failed-and-older",
        "later-only",
        "event-only",
        "time-without-value",
    ],
)
def test_a_failed_lookup_withholds_authentic_only_beside_a_time_claim(
    claims: list[tuple[str, Any]], copies: tuple[TimelineCopy, ...], note: str | None
) -> None:
    """Maintainer decision 2026-11-10 (Q2, Fix A): an `unavailable` `NEAR_DUP`-class row of a
    cited timeline withholds `AUTHENTIC` while the board has a time claim with a value; a dated
    older copy is named first; without such a claim nothing is held."""
    from irr_common.board_rules import _earlier_copies_shown, _View

    board = _board(claims)
    view = _View(evidence=(), tags={}, canon={}, scores={}, ratios={},
                 claims={c.id: c for c in board.claims})  # fmt: skip
    notes = _earlier_copies_shown(view, copies)
    if note is None:
        assert notes == []
    else:
        assert len(notes) == 1
        assert note in notes[0]


@pytest.mark.parametrize(
    ("status", "collected"), [("unavailable", True), ("none", False), ("digest_mismatch", False)]
)
def test_only_a_failed_lookup_is_collected(gate_run: RunDir, status: str, collected: bool) -> None:
    """`check` collects undated `NEAR_DUP`-class rows only when their lookup failed: `none` (never
    archived) and `digest_mismatch` (other bytes archived) are answers, not failures."""
    from irr_common.board_evidence import EvidenceSpec, add_evidence

    record = rec(cand("M1", "recompressed", T11, attributions=[CREDIT]),
                 cand("M2", "near_duplicate", None, archive_status=status))  # fmt: skip
    rel = f"timeline/lookup-{status}.json"
    write_test_output(gate_run, rel, record, schema=SCHEMA)
    spec = EvidenceSpec(target="H:authentic", direction="supports", kind="computed",
                        strength=20.0, file=rel, pointer="/result/earliest", family="firstseen",
                        why="The credited earliest copy.")  # fmt: skip
    board, _ = add_evidence(load_board(gate_run), gate_run, spec)
    result, _ = check_board(board, gate_run)
    failed = [c for c in result.timeline_copies if c.file == rel and c.archived_at is None]
    assert bool(failed) == collected
