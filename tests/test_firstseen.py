"""Tests for `firstseen.py`: Wayback dating, the earliest copy, tracing (task M3-04).

No test opens a socket: responses are the recordings in `tests/fixtures/http/wayback/` (offline)
or come from `httpx.MockTransport` (online paths: resets, 429, pacing).
"""

import itertools
import json
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import board
import firstseen
import httpx
import pytest
from irr_common.board_gates import declared_families, origin_group, resolve_origin
from irr_common.cli import run_main
from irr_common.envelope import InputRef, UntrustedText
from irr_common.fetch_model import (
    CandidateRef,
    FetchedFile,
    FetchItem,
    FetchResult,
    PageDate,
    Statement,
)
from irr_common.firstseen_model import FirstseenResult, TimelineCandidate
from irr_common.hashing import sha256_file
from irr_common.http import HttpClient, Throttle
from irr_common.outputs import recorded_output, traces_to_subject
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.fixtures import wayback_fixtures as wf

RULES = "1" * 64
REV = "c" * 64  # the revsearch envelope the candidates came from
CREDIT = Statement(rule="meta:author", excerpt=UntrustedText(text="Jane Example"))
AI_TEXT = Statement(rule="ai-generated-label", excerpt=UntrustedText(text="Made with an AI tool"))


def cli(
    main: Callable[[list[str] | None], int], argv: list[str], capsys: Any
) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def _item(**fields: Any) -> FetchItem:
    values: dict[str, Any] = {
        "outcome": "fetched", "status": 200, "body": None, "text": None,
        "text_truncated": False, "sha1_base32": None, "title": None, "dates": [],
        "attributions": [], "ai_statements": [], "image_urls": [], "found_on": None,
        "notes": [], **fields,
    }  # fmt: skip
    return FetchItem(**values)


def build(
    tmp_path: Path,
    capsys: Any,
    copies: Sequence[wf.Copy] = wf.COPIES,
    *,
    rules: Sequence[str] = (RULES,),
    flagged: Sequence[str] = (),
    basis: str = "engine",
    named: Sequence[str] = (),
) -> tuple[RunDir, str]:
    """A run with a subject, fetch outputs for `copies` and a recorded match record of them;
    the match rows of the ids in `flagged` carry `near_threshold: true`; copies with a page
    carry the page origin basis `basis`."""
    subject = tmp_path / "subject.jpg"
    subject.write_bytes(b"synthetic subject")
    target = tmp_path / "20260101T000000Z-0000000a"
    code, _, err = cli(
        board.main,
        ["init", "--run", str(target), "--subject", str(subject), "--context", "a picture"],
        capsys,
    )
    assert code == 0, err
    run = RunDir.open(target)
    subject_ref = next(iter(write_subject_refs(run)))
    envelopes: list[list[FetchItem]] = [[] for _ in rules]
    candidates: list[dict[str, Any]] = []
    for n, copy in enumerate(copies):
        ref = CandidateRef(revsearch_sha256=REV, id=f"K{n + 1}")
        rel = f"pages/images/{copy.id}.jpg"
        path = run.path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(copy.data)
        body = FetchedFile(path=rel, sha256=sha256_file(path), bytes=len(copy.data))
        items = envelopes[n % len(rules)]
        items.append(
            _item(
                requested_url=copy.image_url,
                final_url=copy.image_url,
                kind="image",
                content_type="image/jpeg",
                body=body,
                sha1_base32=copy.digest,
                candidate=ref,
                found_on=copy.page_url,
                ai_statements=[AI_TEXT] if copy.id == "M1" else [],
                requested_as="image",  # as fetch.py writes it since M4-11
                page_origin_basis=basis if copy.page_url is not None else None,
            )
        )
        if copy.page_url is not None:
            dates = (
                [
                    PageDate(
                        source="jsonld_date_published",
                        value=copy.declared,
                        raw=UntrustedText(text=copy.declared),
                    )
                ]
                if copy.declared
                else []
            )
            items.append(
                _item(
                    requested_url=copy.page_url,
                    final_url=copy.page_url,
                    kind="page",
                    content_type="text/html",
                    candidate=ref,
                    dates=dates,
                    attributions=[CREDIT] if copy.id == "M1" else [],
                    requested_as="page",
                )
            )
        candidates.append({"copy": copy, "ref": ref, "body": body, "envelope": n % len(rules)})
    fetch_refs = []
    for i, (items, rule) in enumerate(zip(envelopes, rules, strict=True)):
        result = FetchResult(items=items, rules_sha256=rule, user_agent="test")
        fetch_refs.append(
            write_test_output(
                run,
                f"pages/fetch-{i}.json",
                result.model_dump(mode="json"),
                inputs=[],
                schema="irr.fetch/1",
            )
        )
    match_candidates = []
    for c in candidates:
        entry: wf.Copy = c["copy"]
        alignment = {
            "relation": "similarity", "scale": 1.0, "rotation_deg": 0.0, "overlap": 0.5,
            "covers_subject": entry.covers_subject, "psnr_db": 35.0, "inliers": 100,
        }  # fmt: skip
        match_candidates.append(
            {
                "id": entry.id,
                "image": c["body"].model_dump(include={"path", "sha256"}),
                "fetch": fetch_refs[c["envelope"]].model_dump(),
                "candidate": c["ref"].model_dump(),
                "page_url": entry.page_url,
                "image_url": entry.image_url,
                "class": entry.cls,
                "keyframe": None,
                "phash_distance": 2,
                "dhash_distance": 3,
                "alignment": alignment if entry.cls == "crop" else None,
                "local_difference": None,
                "flat": False,
                "page_origin_basis": basis if entry.page_url is not None else None,
                "image_final_url": entry.image_url,
                "near_threshold": entry.id in flagged,
                **(
                    {"named_by": "claim_review", "claim_review_index": 0}
                    if entry.id in named
                    else {}
                ),
            }
        )
    match_result = {"subject": subject_ref.model_dump(), "candidates": match_candidates,
                    "thresholds": {}, "tools": {}}  # fmt: skip
    match_ref = write_test_output(
        run, "match/match-test.json", match_result,
        inputs=[subject_ref, *fetch_refs], schema="irr.match/1",
    )  # fmt: skip
    return run, match_ref.path


def write_subject_refs(run: RunDir) -> list[InputRef]:
    from irr_common.board_store import load_board

    return list(load_board(run).subject.files)


def offline_client(run: RunDir, fixtures: Path = wf.RECORDINGS) -> HttpClient:
    return HttpClient(run.path.parent / ".irr-cache", offline=True, fixtures_dir=fixtures)


def run_offline(run: RunDir, match: str) -> FirstseenResult:
    with offline_client(run) as client:
        doc, _ = firstseen.run_firstseen(run, match=match, out=None, client=client)
    return doc.result


@pytest.fixture
def scenario(tmp_path: Path, capsys: Any) -> tuple[RunDir, FirstseenResult]:
    run, match = build(tmp_path, capsys)
    return run, run_offline(run, match)


def by_id(result: FirstseenResult) -> dict[str, Any]:
    return {c.id: c for c in result.candidates}


# --- AC1: archived_at from a digest-matched capture of the image URL ---------------------------


def test_digest_matched_captures_date_the_image(scenario: tuple[RunDir, FirstseenResult]) -> None:
    _, result = scenario
    found = by_id(result)
    m1 = found["M1"]
    assert (m1.archive_status, m1.archived_at) == ("found", "2019-05-01T12:00:00Z")
    assert m1.page_first_archived_at == "2019-04-30T08:00:00Z"
    assert (found["M2"].archive_status, found["M2"].archived_at) == ("digest_mismatch", None)
    assert (found["M6"].archive_status, found["M6"].archived_at) == ("none", None)
    assert result.wayback == "offline"


def test_only_classes_that_compare_are_dated(scenario: tuple[RunDir, FirstseenResult]) -> None:
    _, result = scenario
    assert "M7" not in by_id(result)  # `different`
    assert [c.id for c in result.candidates] == ["M4", "M3", "M5", "M1", "M2", "M6", "M8"]


# --- AC2: a CDX failure falls back to the availability API, page only ---------------------------


def test_a_cdx_reset_falls_back_to_the_availability_api(tmp_path: Path, capsys: Any) -> None:
    run, match = build(tmp_path, capsys, [wf.COPIES[0]])

    def reset(request: httpx.Request) -> httpx.Response:
        if request.url.host == "web.archive.org":
            raise httpx.ConnectError("connection reset by peer", request=request)
        return wf.handler(request)

    sleeps: list[float] = []
    client = HttpClient(run.path.parent / ".irr-cache", transport=httpx.MockTransport(reset),
                        resolver=lambda host: [wf.PUBLIC_IP], sleep=sleeps.append)  # fmt: skip
    with client:
        doc, _ = firstseen.run_firstseen(
            run, match=match, out=None, client=client, throttle=Throttle(enabled=False)
        )
    (m1,) = doc.result.candidates
    assert m1.archive_status == "unavailable"
    assert m1.archived_at is None  # the availability API has no digest: never archived_at
    assert m1.page_first_archived_at == "2019-04-30T08:00:00Z"
    assert doc.result.wayback == "availability_only"
    assert doc.result.earliest is None
    assert doc.network.used


def test_an_image_found_with_a_failing_page_query_keeps_found(tmp_path: Path, capsys: Any) -> None:
    """The page CDX query fails after the image was dated: the page comes from the availability
    API, the image keeps `found`, and the record says `availability_only`."""
    run, match = build(tmp_path, capsys, [wf.COPIES[0]])
    page_url = wf.COPIES[0].page_url

    def page_fails(request: httpx.Request) -> httpx.Response:
        if request.url.host == "web.archive.org" and request.url.params.get("url") == page_url:
            raise httpx.ConnectError("reset", request=request)
        return wf.handler(request)

    client = HttpClient(
        run.path.parent / ".irr-cache",
        transport=httpx.MockTransport(page_fails),
        resolver=lambda host: [wf.PUBLIC_IP],
        sleep=lambda s: None,
    )
    with client:
        doc, _ = firstseen.run_firstseen(
            run, match=match, out=None, client=client, throttle=Throttle(enabled=False)
        )
    (m1,) = doc.result.candidates
    assert (m1.archive_status, m1.archived_at) == ("found", "2019-05-01T12:00:00Z")
    assert m1.page_first_archived_at == "2019-04-30T08:00:00Z"
    assert doc.result.wayback == "availability_only"


def test_undecodable_candidates_are_not_dated(tmp_path: Path, capsys: Any) -> None:
    undecodable = wf.Copy("M1", "undecodable", "https://img.site-a.com/a.jpg", None, (), ())
    run, match = build(tmp_path, capsys, [undecodable, wf.COPIES[1]])
    assert [c.id for c in run_offline(run, match).candidates] == ["M2"]


def test_whole_frame_copies_cover_the_subject(scenario: tuple[RunDir, FirstseenResult]) -> None:
    _, result = scenario
    found = by_id(result)
    assert found["M1"].covers_subject is True  # recompressed
    assert found["M3"].covers_subject is False  # a crop smaller than the subject


# --- AC3: the earliest copy shows the whole subject ---------------------------------------------


def test_the_earliest_copy_is_a_whole_subject_copy(
    scenario: tuple[RunDir, FirstseenResult],
) -> None:
    _, result = scenario
    found = by_id(result)
    # Earlier captures exist for a crop smaller than the subject, a near-duplicate and an edit.
    assert found["M3"].archived_at < found["M1"].archived_at
    assert found["M4"].archived_at < found["M1"].archived_at
    assert found["M5"].archived_at < found["M1"].archived_at
    assert result.earliest is not None
    assert (result.earliest.candidate, result.earliest.archived_at) == (
        "M1",
        "2019-05-01T12:00:00Z",
    )


def test_a_crop_covering_the_subject_can_be_the_earliest(tmp_path: Path, capsys: Any) -> None:
    covering = wf.Copy("M3", "crop", wf.COPIES[2].image_url, wf.COPIES[2].page_url,
                       wf.COPIES[2].image_rows, wf.COPIES[2].page_rows)  # fmt: skip
    run, match = build(tmp_path, capsys, [wf.COPIES[0], covering])
    result = run_offline(run, match)
    assert result.earliest is not None
    assert result.earliest.candidate == "M3"


def test_without_a_dated_whole_copy_there_is_no_earliest(tmp_path: Path, capsys: Any) -> None:
    run, match = build(tmp_path, capsys, [wf.COPIES[2], wf.COPIES[3], wf.COPIES[4], wf.COPIES[5]])
    result = run_offline(run, match)
    assert result.earliest is None
    assert all(c.archived_at for c in result.candidates if c.id != "M6")


def test_one_copy_listed_twice_is_picked_by_candidate_number() -> None:
    """ADR-0018 (B-101): equal copies are one copy listed twice, so the lowest number is the
    earliest copy; different copies that tie leave none (the order would be the agent's)."""

    def candidate(cid: str, image_url: str = "https://x.com/a.jpg") -> Any:
        return TimelineCandidate(
            id=cid, cls="recompressed", covers_subject=True, page_url=None,
            image_url=image_url, archived_at="2020-01-01T00:00:00Z",
            archive_status="found", page_first_archived_at=None, declared_published_at=None,
            attributions=[], ai_statements=[],
        )  # fmt: skip

    picked = firstseen.earliest([candidate("M10"), candidate("M2")])
    assert picked is not None
    assert picked.candidate == "M2"
    tied = [candidate("M10"), candidate("M2", "https://x.com/b.jpg")]
    assert firstseen.earliest(tied) is None
    assert firstseen.tie(tied)


# --- AC4: statements and rules ------------------------------------------------------------------


def test_the_earliest_copy_carries_its_page_and_image_statements(
    scenario: tuple[RunDir, FirstseenResult],
) -> None:
    _, result = scenario
    assert result.earliest is not None
    assert result.earliest.attributions == [CREDIT]  # from the page item
    assert result.earliest.ai_statements == [AI_TEXT]  # from the image item
    assert result.earliest.page_url == "https://site-a.com/story"
    assert result.rules_sha256 == RULES


@pytest.mark.parametrize(
    ("basis", "credits"), [("engine", [CREDIT]), ("listed", [CREDIT]), ("same_domain", [])]
)
def test_a_page_lends_its_credits_only_with_an_engine_or_listed_basis(
    tmp_path: Path, capsys: Any, basis: str, credits: list[Statement]
) -> None:
    """M5-06 AC6 (ADR-0025 section 6, B-163): with `same_domain` the page lends its origin
    (the basis is kept) but none of its credits; `engine` and `listed` are unchanged. The
    page's AI statements are read whatever the basis (ADR-0023 section 2.1)."""
    run, match = build(tmp_path, capsys, basis=basis)
    result = run_offline(run, match)
    assert result.earliest is not None
    assert result.earliest.page_origin_basis == basis
    assert result.earliest.attributions == credits
    assert result.earliest.ai_statements == [AI_TEXT]


def test_fetch_outputs_with_different_rules_are_exit_2(tmp_path: Path, capsys: Any) -> None:
    run, match = build(tmp_path, capsys, wf.COPIES[:2], rules=(RULES, "2" * 64))
    code, _, err = cli(
        firstseen.main, ["--run", str(run.path), "--match", match, "--offline"], capsys
    )
    assert code == 2
    assert "different rule files" in err


# --- AC5: declared dates and page captures never date the image ---------------------------------


def test_a_declared_date_does_not_set_archived_at(
    scenario: tuple[RunDir, FirstseenResult],
) -> None:
    _, result = scenario
    m2 = by_id(result)["M2"]
    assert m2.declared_published_at is not None
    assert m2.declared_published_at.value == "2015-06-01T10:00:00Z"
    assert m2.archived_at is None
    m1 = by_id(result)["M1"]
    assert m1.page_first_archived_at < m1.archived_at  # the page capture is only shown


# --- AC6: tracing -------------------------------------------------------------------------------


def test_the_output_traces_to_the_subject_through_the_match(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(wf.RECORDINGS))
    run, match = build(tmp_path, capsys)
    code, out, err = cli(
        firstseen.main,
        ["--run", str(run.path), "--match", match, "--offline"],
        capsys,
    )
    assert code == 0, err
    path = run.path / out.rstrip().rsplit("-> ", 1)[1].removeprefix(run.path.as_posix() + "/")
    assert path.parent.name == "timeline"
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert [i["path"] for i in doc["inputs"]] == [match, "pages/fetch-0.json"]
    rel = run.relative(path)
    assert recorded_output(run, rel, sha256_file(path), "irr.firstseen/1") is not None
    assert traces_to_subject(run, rel, sha256_file(path), write_subject_refs(run))
    assert declared_families("irr.firstseen/1") == frozenset({"firstseen"})
    assert origin_group("irr.firstseen/1") == "irr.match/1"
    assert resolve_origin("irr.firstseen/1", doc, "/result/earliest") == "domain:site-a.com"
    m6 = next(i for i, c in enumerate(doc["result"]["candidates"]) if c["id"] == "M6")
    # no page: the picture's host (ADR-0023 section 2.3, B-112)
    assert resolve_origin("irr.firstseen/1", doc, f"/result/candidates/{m6}") == "domain:f-site.net"
    assert resolve_origin("irr.firstseen/1", doc, "/result") is None


def test_a_match_file_that_is_not_recorded_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    run, match = build(tmp_path, capsys, wf.COPIES[:1])
    (run.path / "match" / "copy.json").write_bytes((run.path / match).read_bytes())
    code, _, err = cli(
        firstseen.main, ["--run", str(run.path), "--match", "match/copy.json", "--offline"], capsys
    )
    assert code == 2
    assert "not a recorded irr.match/1 output" in err


def test_a_changed_image_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    run, match = build(tmp_path, capsys, wf.COPIES[:1])
    (run.path / "pages" / "images" / "M1.jpg").write_bytes(b"changed")
    code, _, err = cli(
        firstseen.main, ["--run", str(run.path), "--match", match, "--offline"], capsys
    )
    assert code == 2
    assert "changed" in err


# --- AC7: politeness --------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_requests_to_one_host_are_a_second_apart(tmp_path: Path, capsys: Any) -> None:
    run, match = build(tmp_path, capsys, wf.COPIES[:2])
    clock = Clock()
    sent: list[tuple[str, float]] = []

    def record(request: httpx.Request) -> httpx.Response:
        sent.append((request.url.host, clock.now))
        return wf.handler(request)

    client = HttpClient(
        run.path.parent / ".irr-cache",
        transport=httpx.MockTransport(record),
        resolver=lambda host: [wf.PUBLIC_IP],
    )
    throttle = Throttle(enabled=True, clock=lambda: clock.now, sleep=clock.sleep)
    with client:
        firstseen.run_firstseen(run, match=match, out=None, client=client, throttle=throttle)
    times = [t for host, t in sent if host == "web.archive.org"]
    assert len(times) >= 4
    assert all(b - a >= 1.0 for a, b in itertools.pairwise(times))


def test_a_429_with_retry_after_is_honoured(tmp_path: Path, capsys: Any) -> None:
    run, match = build(tmp_path, capsys, wf.COPIES[:1])
    calls: list[str] = []

    def busy_once(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "2"})
        return wf.handler(request)

    sleeps: list[float] = []
    client = HttpClient(run.path.parent / ".irr-cache", transport=httpx.MockTransport(busy_once),
                        resolver=lambda host: [wf.PUBLIC_IP], sleep=sleeps.append)  # fmt: skip
    with client:
        doc, _ = firstseen.run_firstseen(
            run, match=match, out=None, client=client, throttle=Throttle(enabled=False)
        )
    assert 2.0 in sleeps
    assert calls[0] == calls[1]  # the same query, retried
    assert doc.result.candidates[0].archive_status == "found"
    assert doc.result.wayback == "cdx"


# --- AC8: offline -----------------------------------------------------------------------------


def test_a_missing_recording_makes_that_candidate_unavailable(
    scenario: tuple[RunDir, FirstseenResult],
) -> None:
    _, result = scenario
    m8 = by_id(result)["M8"]
    assert (m8.archive_status, m8.archived_at, m8.page_first_archived_at) == (
        "unavailable",
        None,
        None,
    )
    assert by_id(result)["M1"].archive_status == "found"  # the others still replay
    assert result.wayback == "offline"


# --- AC9: determinism -------------------------------------------------------------------------


def test_the_same_inputs_give_the_same_result(tmp_path: Path, capsys: Any) -> None:
    run, match = build(tmp_path, capsys)
    assert run_offline(run, match).model_dump() == run_offline(run, match).model_dump()


def test_the_committed_recordings_are_current() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / "rec"
        wf.make_recordings(fresh, Path(tmp) / "cache")
        names = sorted(p.name for p in fresh.iterdir())
        assert names == sorted(p.name for p in wf.RECORDINGS.iterdir())
        for name in names:
            if name.endswith(".body"):
                assert (fresh / name).read_bytes() == (wf.RECORDINGS / name).read_bytes()


# --- AC10: help -------------------------------------------------------------------------------


def test_help_says_what_archived_at_does_not_mean(capsys: Any) -> None:
    code, out, _ = cli(firstseen.main, ["--help"], capsys)
    assert code == 0
    text = " ".join(out.split())
    assert "archived_at is when an archive first stored those exact bytes" in text
    assert "not when the picture was taken or first published" in text
    assert "An empty result does not mean the picture is new" in text


# --- live -------------------------------------------------------------------------------------


@pytest.mark.live
def test_live_cdx_query_returns_rows(tmp_path: Path) -> None:
    """One public CDX query (local machine only: cloud sessions cannot reach web.archive.org)."""
    from irr_common.wayback import earliest_capture

    with HttpClient(tmp_path / "cache") as client:
        capture = earliest_capture(client, "https://www.example.com/", digest=None)
    assert capture is not None
    assert capture.archived_at < "2005-01-01T00:00:00Z"


# --- M4-14: the match row's `near_threshold` reaches the candidates and the earliest copy ------


def test_the_near_flag_is_copied_from_the_match_rows(tmp_path: Path, capsys: Any) -> None:
    """B-106: the firstseen predicates read the flag from this record only, so `firstseen.py`
    must copy it from each match row, to the candidate and to the earliest copy."""
    run, match = build(tmp_path, capsys, flagged=("M1",))
    result = run_offline(run, match)
    found = by_id(result)
    assert found["M1"].near_threshold is True
    assert found["M4"].near_threshold is False
    assert result.earliest is not None
    assert result.earliest.candidate == "M1"
    assert result.earliest.near_threshold is True


def test_the_claimreview_marker_is_copied_from_the_match_rows(tmp_path: Path, capsys: Any) -> None:
    """B-224 (M6-06): a picture only a review's ClaimReview names is a page picture for B-139,
    so `firstseen.py` copies `named_by` from its match row to the candidate."""
    run, match = build(tmp_path, capsys, named=("M1",))
    found = by_id(run_offline(run, match))
    assert found["M1"].named_by == "claim_review"
    assert found["M4"].named_by is None


def test_a_flagged_different_row_is_dated(tmp_path: Path, capsys: Any) -> None:
    """Decided by the maintainer on 2026-11-13 (M4-14): a `different` row flagged
    `near_threshold` is dated and kept in the timeline, where it withholds as a copy; an
    unflagged `different` row is still left out."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    plain = by_id(run_offline(*build(tmp_path / "a", capsys)))
    assert "M7" not in plain  # `different`, unflagged
    flagged = by_id(run_offline(*build(tmp_path / "b", capsys, flagged=("M7",))))
    assert flagged["M7"].cls == "different"
    assert flagged["M7"].near_threshold is True
