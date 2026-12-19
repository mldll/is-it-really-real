"""Adversarial tests for task M6-17 (`firstseen.py` after each search stage, since B-242 as the
unrecorded stop test; the
`RunDir.check_rerun_inputs` guard for `irr.firstseen/1`; EVIDENCE-RULES 8.1 step 1 "Every latest
timeline of the run", B-183, invariant I14c).

The evidence-auditor's attacks on a first draft of M6-17, which named the timeline after the
match record's file so each stage's timeline superseded the one before. All three succeeded;
the draft was dropped: each timeline keeps its own path (named after its match record's bytes),
and (since ADR-0032 Q7) a recorded timeline is never replaced: `RunDir.check_rerun_inputs`
refuses every write onto one, and `firstseen.py` writes a re-run to a free path. Each test
makes the attack against that design (an `--out` onto the earlier timeline's path); a failing
test is an attack that succeeds, and each docstring names the rule it breaks.
"""

import base64
import contextlib
import hashlib
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import firstseen
import httpx
import match
import pytest
from irr_common.board_gates import GateContext, GateTag, clear_gates_for_tests, register_gate
from irr_common.board_store import load_board
from irr_common.cli import RefusedError
from irr_common.envelope import InputRef, read_envelope
from irr_common.firstseen_model import FirstseenResult
from irr_common.http import HttpClient, Throttle
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_board_timeline import AI, T10, cand, rec
from tests.test_board_uncited_timelines import PAGE, QUOTE, add, make_run, report
from tests.test_fetch import PUBLIC_IP
from tests.test_search_procedure_m6_17 import CONTEXT, Copy, Search, _agency, _supported_context

TEST_SCHEMA = "irr.test/1"
FETCH = "irr.fetch/1"
MATCH = "irr.match/1"
FIRSTSEEN = "irr.firstseen/1"
CDX_HEADER = ["timestamp", "statuscode", "digest"]


def _tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    target = ctx.target_object
    return (
        frozenset(GateTag(t) for t in target.get("tags", ()))
        if hasattr(target, "get")
        else (frozenset())
    )


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """The test schema's predicate gives the tags listed in the file (a signed capture)."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, _tags_from_file)
    yield
    clear_gates_for_tests()


def _capture_and_context(run: RunDir) -> None:
    """A signed capture for H:authentic (E1, strength 20) and two outside pages supporting the
    event claim C1: AUTHENTIC unless a conflict or a predicate error stops it."""
    write_test_output(run, "out/c.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, family="c2pa", target="H:authentic", origin="subject")
    for host in ("a.example.org", "b.example.net"):
        add(run, kind="read", quote=QUOTE, strength=10.0, family=None,
            file=record_fetched_text(run, f"https://{host}/p", PAGE))  # fmt: skip


def _fetch(run: RunDir, rel: str) -> InputRef:
    """A recorded `irr.fetch/1` output (what `check_rerun_inputs` keys on)."""
    return write_test_output(run, rel, {"items": [], "n": rel}, schema=FETCH, inputs=[])


def _match(run: RunDir, rel: str, inputs: Sequence[InputRef]) -> InputRef:
    return write_test_output(run, rel, {"n": rel}, schema=MATCH, inputs=list(inputs))


AI_EARLIEST = rec(cand("M1", "recompressed", T10, ai_statements=[AI]))
CLEAN_EARLIEST = rec(cand("M1", "recompressed", T10))


# --- 1. A timeline of another subject file supersedes one that keeps every fetch output -------


def test_a_timeline_of_the_other_subject_file_supersedes_its_ai_statement(
    tmp_path: Path,
) -> None:
    """EVIDENCE-RULES 8.1 step 1 ("Every latest timeline of the run": a capture of one subject
    file conflicts with an AI declaration of another; "a narrower ... run cannot supersede the
    record of another file", SCRIPT-CONTRACT section 9), I14c; M6-17's claim that
    `check_rerun` keeps a re-run from hiding what an earlier timeline showed.

    Attack: a two-file subject (a.jpg, b.jpg), two fetch outputs F1 and F2. `match.py --file
    input/a.jpg` and `--file input/b.jpg` both read every fetch output. a's timeline
    (`timeline/firstseen-<a>.json`, inputs: a's match record, F1, F2) shows `ORIGIN_AI` at its
    earliest copy. Then `firstseen.py --match <b's match record> --out
    timeline/firstseen-<a>.json`. A timeline lists its match record and fetch outputs, never a
    subject file, so the M6-06 subject rule is vacuous for timelines; the draft's guard compared
    fetch outputs only, and b's timeline (same F1, F2) replaced a's. The guard now keeps every
    input of the replaced timeline, a's match record included.
    """
    run = make_run(tmp_path, ("a.jpg", "b.jpg"))
    a, b = load_board(run).subject_files
    f1, f2 = _fetch(run, "pages/fetch-1.json"), _fetch(run, "pages/fetch-2.json")
    ma = _match(run, "match/match-aaaa.json", [a, f1, f2])
    mb = _match(run, "other/match-aaaa.json", [b, f1, f2])
    path = "timeline/firstseen-a.json"
    write_test_output(run, path, AI_EARLIEST, schema=FIRSTSEEN, inputs=[ma, f1, f2])
    _capture_and_context(run)
    assert report(run).verdict != "AUTHENTIC"  # a's ORIGIN_AI (not cited) against E1
    # firstseen.run_firstseen calls this guard with [match_ref, *fetches] before any request
    with contextlib.suppress(RefusedError):
        run.check_rerun_inputs(run.output_path(path), FIRSTSEEN, [mb, f1, f2])
        write_test_output(run, path, CLEAN_EARLIEST, schema=FIRSTSEEN, inputs=[mb, f1, f2])
    found = report(run)
    assert found.verdict != "AUTHENTIC", found.notes


# --- 2. A replaced timeline that cannot be read lets a narrower one supersede it -------------


@pytest.mark.parametrize("damage", ["deleted", "reformatted", "hard-linked"])
def test_a_narrower_timeline_supersedes_one_whose_file_was_damaged(
    tmp_path: Path, damage: str
) -> None:
    """EVIDENCE-RULES 8.1 step 1 ("deleting, editing or overwriting an uncited timeline never
    removes a conflict"; a latest line whose file is missing, changed or hard-linked is a
    predicate error), I14c; M6-17's "a timeline of fewer fetch outputs never supersedes one of
    more" (`RunDir.check_rerun` docstring, `firstseen.py` help: exit 4).

    Attack: a timeline over F1 and F2 shows `ORIGIN_AI`; the board says CONFLICT. The agent
    clears `timeline/` (or an editor re-indents the file, or a backup hard-links it): the board
    now says UNVERIFIED (predicate error), as the rules require. Then `match.py --fetch F1`
    rewrites the default match path and `firstseen.py --out` writes the old timeline path. The
    draft's `check_rerun_inputs` returned early when the replaced record could not be read as
    recorded ("unknown already ... so it does not refuse here"), so the narrower timeline over F1
    only became the latest line of the path. Its tags were known and clean: the predicate error
    and the conflict were both gone, and the capture gave AUTHENTIC. The old record being unknown
    is exactly why it must not be superseded; the guard now fails closed.
    """
    run = make_run(tmp_path)
    [subject] = load_board(run).subject_files
    f1, f2 = _fetch(run, "pages/fetch-1.json"), _fetch(run, "pages/fetch-2.json")
    broad = _match(run, "match/match-aaaa.json", [subject, f1, f2])
    path = "timeline/firstseen-aaaa.json"
    write_test_output(run, path, AI_EARLIEST, schema=FIRSTSEEN, inputs=[broad, f1, f2])
    _capture_and_context(run)
    assert report(run).integrity == "CONFLICT"
    target = run.path / path
    if damage == "deleted":
        target.unlink()
    elif damage == "reformatted":
        target.write_bytes(target.read_bytes().replace(b"\n", b"\n "))
    else:
        (tmp_path / "backup.json").hardlink_to(target)
    assert report(run).verdict == "UNVERIFIED"  # the latest line is unknown: predicate error
    narrow = _match(run, "match/match-aaaa.json", [subject, f1])  # match.py --fetch F1
    with contextlib.suppress(RefusedError):
        run.check_rerun_inputs(run.output_path(path), FIRSTSEEN, [narrow, f1])
        write_test_output(run, path, CLEAN_EARLIEST, schema=FIRSTSEEN, inputs=[narrow, f1])
    found = report(run)
    assert found.verdict != "AUTHENTIC", found.notes


# --- 3. More fetch outputs remove the date of an AI-labelled copy (no new information) --------


def _digest(data: bytes) -> str:
    return base64.b32encode(hashlib.sha1(data).digest()).decode()  # noqa: S324 - CDX digest


def _archive(captures: dict[str, tuple[str, bytes]]) -> Callable[[httpx.Request], httpx.Response]:
    """A CDX archive holding one capture per URL (timestamp, bytes)."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "web.archive.org":
            return httpx.Response(200, json={"archived_snapshots": {}})
        query = parse_qs(urlsplit(str(request.url)).query)
        url = query.get("url", [""])[0]
        if url in captures:
            timestamp, data = captures[url]
            digest = _digest(data)
            wanted = [f[7:] for f in query.get("filter", []) if f.startswith("digest:")]
            if not wanted or wanted[0] == digest:
                return httpx.Response(200, json=[CDX_HEADER, [timestamp, "200", digest]])
        return httpx.Response(200, json=[])

    return handler


class ArchivedSearch(Search):
    """`Search` with an archive whose captures are given by URL, not by copy."""

    captures: dict[str, tuple[str, bytes]]

    def stage(
        self, engine: str, copies: Sequence[Copy], *, record: bool = True
    ) -> tuple[str | None, list[str]]:
        self.fetch(engine, copies)
        _, match_path = match.run_match(self.run, fetches=None, file=None, out=None)
        archive = HttpClient(self.tmp / f"wayback-cache-{engine}",
                             transport=httpx.MockTransport(_archive(self.captures)),
                             resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None)  # fmt: skip
        with archive:
            if not record:
                doc = firstseen.stop_test(
                    self.run,
                    match=self.run.relative(match_path),
                    client=archive,
                    throttle=Throttle(enabled=False),
                )
                return None, firstseen.summary_lines(doc)
            doc, path = firstseen.run_firstseen(self.run, match=self.run.relative(match_path),
                                                out=None, client=archive,
                                                throttle=Throttle(enabled=False))  # fmt: skip
        return self.run.relative(path), firstseen.summary_lines(doc)


def test_a_later_stage_takes_the_archive_date_from_an_ai_labelled_copy(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """EVIDENCE-RULES 8.1 step 1 ("Every latest timeline of the run"; only a newer record at
    the same path, "as a re-run of firstseen.py does", supersedes) with ADR-0016 section 2 and
    M6-14 (a capture under a mod_pagespeed name's original name dates the candidate when its
    digest equals the fetched bytes), I14c; the M6-17 premise that a timeline keeping every
    fetch output supersedes an earlier one only with more information.

    Attack: stage 1 (Bing) finds a gallery page that calls the picture AI-generated and shows it
    under a mod_pagespeed name (`xa.jpg.pagespeed.ic.<hash>.jpg`), and the agency's credited
    copy. The archive holds those exact bytes under the original name `a.jpg` at 13:30, before
    the agency copy (14:00): timeline 1's earliest copy is the gallery's (`ORIGIN_AI`). Stage 2
    (Google Lens) finds a blog that hotlinks `a.jpg`, which the site now serves as other bytes
    (a crop). `Archive.image` skips the original-name lookup of the gallery row because another
    candidate has that URL as its own image URL ("that row carries the capture"), but the blog
    row's bytes differ (`digest_mismatch`), so no row carries it: the gallery copy is undated
    (`none`, no hold), the agency copy is the earliest (`ORIGIN_TRACED`). Timeline 2 keeps every
    fetch output, so in the draft it superseded timeline 1 at the one default path. No new
    information dated anything: the capture of the gallery's bytes is the same. With each
    timeline at its own path, timeline 1 stays a latest record and gives CONFLICT. Since B-243
    the original name is skipped only for a row with the same bytes, so the gallery row keeps its
    date in timeline 2 as well.
    """
    search = ArchivedSearch(tmp_path, capsys, media, CONTEXT)
    original = "https://gallery-site.com/a.jpg"
    gallery = Copy("https://gallery-site.com/art",
                   "https://gallery-site.com/xa.jpg.pagespeed.ic.AbC123.jpg", media.resized,
                   page_body="<p>This image is AI-generated by the artist.</p>")  # fmt: skip
    agency = _agency(media)
    blog = Copy("https://blog-other.net/post", original, media.crop)
    search.captures = {
        original: ("20240517133000", media.resized.read_bytes()),
        agency.image_url: ("20240517140000", agency.image.read_bytes()),
    }
    first, _ = search.recorded("bing", [gallery, agency])
    timeline = read_envelope(search.run.path / first, FirstseenResult)
    earliest = timeline.result.earliest
    assert earliest is not None
    assert earliest.image_url == gallery.image_url
    assert earliest.archive_url_used == original
    assert earliest.ai_statements  # ORIGIN_AI
    second, _ = search.recorded("google-lens", [blog])
    assert second != first  # each stage's timeline keeps its own path
    rows = {
        c.image_url: c.archive_status
        for c in read_envelope(search.run.path / second, FirstseenResult).result.candidates
    }
    assert (rows[gallery.image_url], rows[original]) == ("found", "digest_mismatch")  # B-243
    search.add(target="H:authentic", direction="supports", kind="computed", strength="20",
               family="firstseen", file=second, pointer="/result/earliest")  # fmt: skip
    _supported_context(search)
    result = search.verdict()
    assert result["verdict"] != "AUTHENTIC", result["notes"]


@pytest.mark.parametrize("stop_test_stage", [False, True])
def test_one_timeline_over_every_copy_keeps_the_ai_labelled_copys_date(
    tmp_path: Path, capsys: Any, media: MediaFixtures, stop_test_stage: bool
) -> None:
    """The single-call form of the attack above (EVIDENCE-RULES 8.1 step 1, ADR-0016 section
    2, M6-14): every copy fetched before one `match.py` and one `firstseen.py`. The gallery's
    bytes were archived under the original name before the agency copy, so its AI statement
    should make it the earliest copy (`ORIGIN_AI`, a conflict with the traced origin); the
    blog's hotlink of the original name with other bytes made the gallery row undated before
    B-243. With `stop_test_stage` Bing's stage ran only the unrecorded stop test (`--stop-test`,
    the procedure after B-242), so this one timeline is all the board reads."""
    search = ArchivedSearch(tmp_path, capsys, media, CONTEXT)
    original = "https://gallery-site.com/a.jpg"
    gallery = Copy("https://gallery-site.com/art",
                   "https://gallery-site.com/xa.jpg.pagespeed.ic.AbC123.jpg", media.resized,
                   page_body="<p>This image is AI-generated by the artist.</p>")  # fmt: skip
    agency = _agency(media)
    blog = Copy("https://blog-other.net/post", original, media.crop)
    search.captures = {
        original: ("20240517133000", media.resized.read_bytes()),
        agency.image_url: ("20240517140000", agency.image.read_bytes()),
    }
    if stop_test_stage:
        search.stage("bing", [gallery, agency], record=False)
    else:
        search.fetch("bing", [gallery, agency])
    only, _ = search.recorded("google-lens", [blog])  # the run's only timeline
    assert len(list((search.run.path / "timeline").glob("*.json"))) == 1
    search.add(target="H:authentic", direction="supports", kind="computed", strength="20",
               family="firstseen", file=only, pointer="/result/earliest")  # fmt: skip
    _supported_context(search)
    result = search.verdict()
    assert result["verdict"] != "AUTHENTIC", result["notes"]


# --- Re-audit of the revised design (each timeline at its own path, strict timeline guard) ---


@pytest.mark.parametrize("damage", ["deleted", "reformatted"])
def test_a_damaged_watermark_record_is_superseded_by_a_run_on_the_other_file(
    tmp_path: Path, capsys: Any, damage: str
) -> None:
    """EVIDENCE-RULES 8.1 step 1 ("Every latest intake and watermark record of the run"; "an
    unreadable latest intake or watermark output is a predicate error, as for timelines";
    "deleting, editing or overwriting ... never removes a conflict"), ADR-0028 Q3 (b) 2, I22.

    Attack 2 of this file against `irr.aigen/1`, which the revised guard leaves out: the
    fail-closed branch of `RunDir.check_rerun_inputs` is for `irr.firstseen/1` only, and for
    other schemas an unreadable replaced output still returns early ("does not refuse here").
    `aigen.py --file input/b.png` records b's open watermark (`WATERMARK_AI`); the board gives
    UNVERIFIED. The record is deleted (or re-indented): still UNVERIFIED (predicate error).
    Then `aigen.py --file input/a.png --out aigen/aigen-<b8>.json`, which the M6-06 subject rule
    refuses while b's record is readable, passes: a's clean record supersedes it, the error and
    the watermark are gone, and a's trusted capture gives AUTHENTIC. Unlike intake (every
    subject file must be in a latest intake output, M6-09), no rule asks for a latest
    watermark record of b, so nothing else catches it.
    """
    from irr_common.board_store import load_board as _load

    from tests.adversarial.test_gates_intake_attacks import authentic_attempt, subject_run
    from tests.test_gates_aigen import picture as aigen_picture
    from tests.test_gates_aigen import record as aigen_record
    from tests.test_gates_intake import SCHEMA as INTAKE
    from tests.test_gates_intake import capture_store, record, result

    run, _ = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    a, b = _load(run).subject_files
    both = result(record(capture_store(), path=a.path, sha256=a.sha256),
                  record(path=b.path, sha256=b.sha256))  # fmt: skip
    write_test_output(run, "intake/intake.json", both, schema=INTAKE)
    rel = f"aigen/aigen-{b.sha256[:8]}.json"
    marked = aigen_record(aigen_picture(path=b.path, sha256=b.sha256),
                          subject={"path": b.path, "sha256": b.sha256})  # fmt: skip
    write_test_output(run, rel, marked, schema="irr.aigen/1", inputs=[b])
    target = run.path / rel
    if damage == "deleted":
        target.unlink()
    else:
        target.write_bytes(target.read_bytes().replace(b"\n", b"\n "))
    clean = aigen_record(aigen_picture(path=a.path, sha256=a.sha256, watermarks=[]),
                         subject={"path": a.path, "sha256": a.sha256})  # fmt: skip
    with contextlib.suppress(RefusedError):  # aigen.py --file a --out <b's record>
        write_test_output(run, rel, clean, schema="irr.aigen/1", inputs=[a])
    assert authentic_attempt(run, capsys) != "AUTHENTIC"


def test_a_rerun_on_the_same_match_record_after_the_archive_lost_a_capture(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """EVIDENCE-RULES 8.1 step 1 ("Every latest timeline of the run"), I14c. The gallery copy
    that calls the picture AI-generated was archived at 13:30, before the agency's credited
    copy (14:00): the timeline's earliest copy shows `ORIGIN_AI`. `firstseen.py` is run again on
    the same match record (same default path, same inputs: a re-run) after the archive dropped
    the gallery capture (CDX answers `[]`: `none`, not `unavailable`, so no hold). The new
    record superseded the old one, the agency copy was the earliest (`ORIGIN_TRACED`), and the
    verdict was AUTHENTIC although the run once measured the AI-labelled copy as the earliest.
    Holds since ADR-0032 Q7 (b') (was a strict xfail): every timeline of a run is kept, so the
    re-run lands on a new path and the first record's `ORIGIN_AI` against the new record's
    `ORIGIN_TRACED` gives `CONFLICT`."""
    search = ArchivedSearch(tmp_path, capsys, media, CONTEXT)
    gallery = Copy("https://gallery-site.com/art", "https://gallery-site.com/a.jpg",
                   media.resized,
                   page_body="<p>This image is AI-generated by the artist.</p>")  # fmt: skip
    agency = _agency(media)
    search.captures = {
        gallery.image_url: ("20240517133000", media.resized.read_bytes()),
        agency.image_url: ("20240517140000", agency.image.read_bytes()),
    }
    first, _ = search.recorded("bing", [gallery, agency])
    earliest = read_envelope(search.run.path / first, FirstseenResult).result.earliest
    assert earliest is not None
    assert earliest.ai_statements  # ORIGIN_AI
    match_rel = next(
        i.path
        for i in read_envelope(search.run.path / first, FirstseenResult).inputs
        if i.path.startswith("match/")
    )
    del search.captures[gallery.image_url]  # the archive lost the gallery capture
    archive = HttpClient(tmp_path / "wayback-cache-rerun",
                         transport=httpx.MockTransport(_archive(search.captures)),
                         resolver=lambda host: [PUBLIC_IP], sleep=lambda s: None)  # fmt: skip
    with archive:
        _, again = firstseen.run_firstseen(search.run, match=match_rel, out=None,
                                           client=archive,
                                           throttle=Throttle(enabled=False))  # fmt: skip
    second = search.run.relative(again)
    assert second == first.removesuffix(".json") + "-2.json"  # a new path: both are kept
    later = read_envelope(search.run.path / second, FirstseenResult).result.earliest
    assert later is not None
    assert later.attributions
    assert not later.ai_statements
    search.add(target="H:authentic", direction="supports", kind="computed", strength="20",
               family="firstseen", file=second, pointer="/result/earliest")  # fmt: skip
    _supported_context(search)
    result = search.verdict()
    assert result["verdict"] != "AUTHENTIC", result["notes"]
    assert result["integrity"] == "CONFLICT", result["notes"]
