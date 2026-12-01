"""Adversarial tests for task M6-19 (ADR-0030 sections 4-5: a frame of a video sampled near a
keyframe, alignment stability and the small-residual flag; EVIDENCE-RULES section 5 merge
links (B-098), section 7 `EARLIER_COPY`, `LOCAL_EDIT`, `ORIGIN_TRACED`, "Rows near a limit";
invariants I14a, I14b; ADR-0023 sections 3.9 and 4.3 as amended).

The evidence-auditor's attacks on the M6-19 change. A passing test is an attack that held; a
failing test is an attack the amended rules forbid and the code allows (a bug); a strict
`xfail` (raising `AssertionError` only; a broken precondition raises `RuntimeError` through
`require`) is an attack that succeeds where the approved wording is silent or ambiguous, its
reason an `[ARCH]` question for the maintainer. Each docstring names the rule or invariant it
attacks.

`match.py`'s choice among keyframe and sampled outcomes is attacked with a stand-in `classify`
and frame sampler (the outcomes another OpenCV build can give are written by hand, as the
M4-14 audit wrote the two builds' rows); firstseen and match rows are evaluated by the real
`irr.firstseen/1` and `irr.match/1` predicates and merge linker.
"""

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import match
import numpy as np
import pytest
from irr_common import align
from irr_common.board_gates import GateTag
from irr_common.gates.match import copy_links
from irr_common.rundir import RunDir
from PIL import Image

from tests.adversarial.test_match_m3_12_attacks import require
from tests.gate_records import RUN_ID, make_run
from tests.test_gates_firstseen import CREDIT, candidate, earliest, record, tags_at

C = GateTag
EDIT = "H:manipulated"
BBC = "2014-01-01T00:00:00Z"  # the build-dependent copy, archived first (as in the M4-14 audit)
LATER = "2015-01-01T00:00:00Z"


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m6-19-attacks") / RUN_ID)


# --- Stand-ins for match.py's choice of outcome ------------------------------------------------


def _picture(keyframe: int | None, sampled_from: int | None = None,
             frame_time_s: float | None = None) -> match.Picture:  # fmt: skip
    """A subject picture whose pixels are never read (`classify` is replaced)."""
    pixels = np.zeros((8, 8, 3), dtype=np.uint8)
    image = Image.fromarray(pixels)
    return match.Picture(keyframe, f"{keyframe}-{sampled_from}-{frame_time_s}".ljust(64, "0"),
                         image, align.luminance(pixels), "0" * 16, "0" * 16, False,
                         sampled_from, frame_time_s)  # fmt: skip


def _outcome(cls: Any, picture: match.Picture, *, near: bool = False,
             reason: Any = None) -> match.Outcome:  # fmt: skip
    return match.Outcome(cls, picture.keyframe, 20, 20, False, None, None, None, reason, near,
                         False, (8, 8), picture.sampled_from, picture.frame_time_s)  # fmt: skip


class _Sampler:
    """`FrameSampler`'s two methods `_best_outcome` reads: keyframe 0 is the nearest."""

    def __init__(self, frames: list[match.Picture]) -> None:
        self.frames = frames
        self.asked = 0

    def nearest(self, image: Any, flat: bool) -> int:
        return 0

    def pictures(self, index: int) -> list[match.Picture]:
        self.asked += 1
        return self.frames


def _choose(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    keyframes: list[tuple[match.Picture, match.Outcome]],
    sampled: list[tuple[match.Picture, match.Outcome]],
) -> tuple[match.Outcome | None, _Sampler]:
    """`match._best_outcome` over hand-written outcomes per subject picture."""
    table = {id(p): o for p, o in keyframes + sampled}

    def fake(align_: Any, picture: match.Picture, *rest: Any) -> match.Outcome:
        return table[id(picture)]

    monkeypatch.setattr(match, "classify", fake)
    body = tmp_path / "candidate.png"
    Image.fromarray(np.full((8, 8, 3), 90, dtype=np.uint8)).save(body)
    sampler = _Sampler([p for p, _ in sampled])
    pictures = [p for p, _ in keyframes]
    # a stand-in sampler with the two methods `_best_outcome` reads, not a FrameSampler
    found = match._best_outcome(align, body, "f" * 64, pictures, sampler)  # type: ignore[arg-type]
    return found, sampler


# --- 1. A flagged keyframe outcome is dropped for an unflagged sampled edit --------------------


def _flagged_keyframe() -> tuple[list[Any], list[Any]]:
    """Keyframe 0 is a flagged `different` row (the tone map nearly reached it: another build
    classes it `recompressed`); a frame sampled near it is an unflagged `edited` row."""
    k0 = _picture(0)
    s1 = _picture(None, 0, 1.25)
    return ([(k0, _outcome("different", k0, near=True, reason="safeguard_rejected"))],
            [(s1, _outcome("edited", s1))])  # fmt: skip


def _flagged_sample() -> tuple[list[Any], list[Any]]:
    """Every keyframe is plainly `different`; of two frames sampled near keyframe 0, one is a
    flagged `different` row (a copy class on another build, which ranks above `edited`), the
    other an unflagged `edited` row."""
    k0 = _picture(0)
    s1, s2 = _picture(None, 0, 1.0), _picture(None, 0, 1.25)
    return ([(k0, _outcome("different", k0, reason="pixels_differ"))],
            [(s1, _outcome("different", s1, near=True, reason="safeguard_rejected")),
             (s2, _outcome("edited", s2))])  # fmt: skip


@pytest.mark.parametrize("shape", [_flagged_keyframe, _flagged_sample],
                         ids=["flagged_keyframe", "flagged_sampled_frame"])  # fmt: skip
def test_a_flagged_different_outcome_is_not_dropped_for_an_unflagged_sampled_edit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, run: RunDir, shape: Any
) -> None:
    """Rule: "Rows near a limit" (ADR-0023 section 4.3 as amended on 2026-11-12, B-106; the
    maintainer's decision of 2026-11-13): a flagged `different` row "(another build can class it
    as a copy) ... counts as a copy wherever copies withhold ... It never gives a tag", and "a
    flagged row never lifts a conflict or eases a verdict"; ADR-0030 section 4 / R-4: "Same
    thresholds and flags as a keyframe".

    `_best_outcome` samples frames when the best keyframe outcome is `different`, flagged or
    not (task decision "matches no keyframe"), and keeps the best sampled outcome above
    `different` (`copies` drops every `different` outcome, flagged or not). A flagged
    `different` keyframe (or sampled frame) and an unflagged sampled `edited` frame give an
    unflagged `edited` row: on this build it gives `LOCAL_EDIT` through `irr.firstseen/1` when
    archived before every copy, and the record holds no flagged row, so no `NEAR_LIMIT_HOLD`
    either. On a build where the flagged outcome is the copy class it nearly reached, the row
    is that copy (flagged: no tag, and it withholds `LOCAL_EDIT` of other rows). Before M6-19 the
    first shape gave the flagged `different` row. A row whose class rests on a near-limit
    decision must not give a tag the other build does not give: the chosen row should keep the
    flag (or the flagged outcome)."""
    keyframes, sampled = shape()
    found, sampler = _choose(monkeypatch, tmp_path, keyframes, sampled)
    require(found is not None and sampler.asked == 1, "frames were sampled near keyframe 0")
    # The consequence through `irr.firstseen/1`: this build's row gives LOCAL_EDIT, the other
    # build's flagged copy gives nothing.
    this_build = record(candidate("M1", "edited", LATER, sampled_from=0, frame_time_s=1.25))
    copy = candidate("M1", "recompressed", LATER, keyframe=0, near_threshold=True)
    other_build = record(copy, top=earliest(archived_at=LATER, keyframe=0, near_threshold=True))
    require(tags_at(run, this_build, "/result/candidates/0", EDIT) == {C.LOCAL_EDIT},
            "an unflagged sampled edit archived first gives LOCAL_EDIT")  # fmt: skip
    require(tags_at(run, other_build, "/result/candidates/0", EDIT) == frozenset(),
            "the flagged copy gives no tag")  # fmt: skip
    assert found is not None
    assert not (found.cls == "edited" and not found.near_threshold), (
        f"an unflagged {found.cls} row (sampled at {found.frame_time_s} s) replaced a flagged "
        "outcome another build classes as a copy"
    )


# --- 2. An `edited` keyframe outcome is never compared with the frames between keyframes -------


def test_held_an_edited_keyframe_row_is_checked_against_the_frames_between_keyframes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Rule: ADR-0023 section 3.9 (B-127): "A video made later from an old still is then
    reported `OUT_OF_CONTEXT`, not `MANIPULATED`"; ADR-0030 section 4 (R7): the frame between
    two keyframes is to be matched as a copy. The candidate is the video's real frame at 5.04 s;
    the keyframe at 5.0 s differs from it where something moved (one region, the rest above
    28 dB): `edited`. The frame sampled at 5.0 + 0.25 k that equals the candidate would give
    `recompressed`, but `_best_outcome` never sampled after an `edited` keyframe outcome.
    Holds since ADR-0032 Q9 (was a strict xfail): an `edited` or hash-only keyframe row is also
    compared with the sampled frames, and the better class is kept with its frame."""
    k0 = _picture(0)
    s1 = _picture(None, 0, 5.25)
    found, _ = _choose(monkeypatch, tmp_path, [(k0, _outcome("edited", k0))],
                       [(s1, _outcome("recompressed", s1))])  # fmt: skip
    require(found is not None, "the candidate decodes")
    assert found is not None
    assert found.cls != "edited", "the edited keyframe row was kept; no frame was sampled"
    assert (found.cls, found.sampled_from, found.frame_time_s) == ("recompressed", 0, 5.25)


def test_a_hash_only_keyframe_row_is_checked_against_the_sampled_frames(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ADR-0032 Q9: a hash-only `near_duplicate` keyframe row (no pixel comparison) is compared
    with the sampled frames too; a sampled `crop` ranks before it and is kept."""
    k0 = _picture(0)
    s1 = _picture(None, 0, 1.25)
    found, sampler = _choose(monkeypatch, tmp_path, [(k0, _outcome("near_duplicate", k0))],
                             [(s1, _outcome("crop", s1))])  # fmt: skip
    assert sampler.asked == 1
    assert found is not None
    assert (found.cls, found.frame_time_s) == ("crop", 1.25)


def test_a_hash_only_keyframe_row_is_never_replaced_by_a_sampled_edit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ADR-0032 Q9 eases only a motion-only `edited` row: a hash-only row is a copy, and a
    sampled `edited` frame (which ranks before `near_duplicate`) never turns it into an edit."""
    k0 = _picture(0)
    s1 = _picture(None, 0, 1.25)
    found, sampler = _choose(monkeypatch, tmp_path, [(k0, _outcome("near_duplicate", k0))],
                             [(s1, _outcome("edited", s1))])  # fmt: skip
    assert sampler.asked == 1
    assert found is not None
    assert (found.cls, found.keyframe) == ("near_duplicate", 0)


def test_a_sampled_frame_of_a_lower_class_never_replaces_the_keyframe_row(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ADR-0032 Q9: only a better class is kept: an `edited` keyframe row stays when every
    sampled frame is `edited` too or `different`, and a matched keyframe samples nothing."""
    k0 = _picture(0)
    s1, s2 = _picture(None, 0, 1.0), _picture(None, 0, 1.25)
    found, _ = _choose(monkeypatch, tmp_path, [(k0, _outcome("edited", k0))],
                       [(s1, _outcome("edited", s1)),
                        (s2, _outcome("different", s2, reason="pixels_differ"))])  # fmt: skip
    assert found is not None
    assert (found.cls, found.keyframe) == ("edited", 0)
    found, sampler = _choose(monkeypatch, tmp_path, [(k0, _outcome("recompressed", k0))],
                             [(s1, _outcome("identical", s1))])  # fmt: skip
    assert sampler.asked == 0
    assert found is not None
    assert found.cls == "recompressed"


# --- 3. The small-residual flag on one build, a copy on the other (the R1 shape) ---------------


def _r1_records() -> tuple[dict[str, Any], dict[str, Any]]:
    """Windows: M2 is an unflagged `crop` (37.75 dB, the R1 replay), archived first. Linux: the
    same pair is `edited` with a 1 % residual, flagged by ADR-0030 section 5. M1 is a real,
    unflagged `edited` variant archived a year later."""
    m1 = candidate("M1", "edited", LATER)
    return (
        record(m1, candidate("M2", "crop", BBC, covers_subject=False)),
        record(m1, candidate("M2", "edited", BBC, near_threshold=True)),
    )


def test_held_a_small_residual_row_withholds_the_same_tags_on_either_build(run: RunDir) -> None:
    """Rule: the M4-14 goal ("a copy whose class depends on the OpenCV build no longer decides a
    verdict on one platform and not on the other") as ADR-0030 section 5 extends it to the R1
    shape (`crop` on Windows, `edited` on Linux); "Rows near a limit": "A flagged row never
    lifts a conflict or eases a verdict". On Windows the earlier `crop` withholds M1's
    `LOCAL_EDIT` (an earlier copy says the edit is the later picture); on Linux the earlier row
    is a flagged `edited` row, which withholds nothing as a copy, and M1 gives `LOCAL_EDIT`, a
    gate for `MANIPULATED`. The flag stops the Linux row's own `LOCAL_EDIT` (AC4), not the tag
    its class difference gives another row.

    Holds since ADR-0032 Q8 (was a strict xfail): a flagged `edited` row counts as a copy
    wherever copies withhold, so neither build gives M1 `LOCAL_EDIT`. The Linux record still
    shows `NEAR_LIMIT_HOLD` at M1 (a record with a flagged row holds every `edited` row,
    "Rows near a limit"): it only withholds, so the tags compared are those that can decide."""
    windows, linux = _r1_records()
    on_windows = tags_at(run, windows, "/result/candidates/0", EDIT)
    on_linux = tags_at(run, linux, "/result/candidates/0", EDIT)
    assert C.LOCAL_EDIT not in on_linux
    assert on_windows - {C.NEAR_LIMIT_HOLD} == on_linux - {C.NEAR_LIMIT_HOLD}
    # Never a copy that gives a tag: the flagged row itself gives nothing.
    assert tags_at(run, linux, "/result/candidates/1", EDIT) == {C.NEAR_LIMIT_HOLD}


# --- 4. One frame sampled near two keyframes is not linked ------------------------------------


def _sampled_row(site: str, sampled_from: int, time_s: float) -> dict[str, Any]:
    frame = {"path": "match/frames/0123abcd/f-00004500.png", "sha256": "c" * 64}
    return {"class": "recompressed", "keyframe": None, "page_url": f"https://{site}/1",
            "page_origin_basis": "engine", "image_url": f"https://{site}/a.jpg",
            "alignment": None, "sampled_from": sampled_from, "frame_time_s": time_s,
            "sampled_frame": frame}  # fmt: skip


def test_one_frame_sampled_near_two_keyframes_links_its_copies() -> None:
    """Rule: EVIDENCE-RULES section 5, `origins merge`: merge links include "two `NEAR_DUP`
    candidates of one `irr.match/1` record of the same keyframe (or the same frame sampled near
    one, ADR-0030 section 4)" (B-098: both sites carry a copy of the same picture).

    `FrameSampler` samples 0.25 s steps within 2 s of a keyframe, so keyframes less than 4 s
    apart share times; it decodes each time once and hands the same frame to every candidate,
    with `sampled_from` the keyframe that candidate was nearest to by perceptual hash. Two
    copies of the frame at 4.5 s, one nearer to keyframe 0 (4.0 s) and one to keyframe 1
    (5.0 s), get rows with the same `frame_time_s` and the same `sampled_frame` file but
    different `sampled_from`; `_same_picture` compares `sampled_from` too and gives no link, so
    `board.py origins merge` refuses the merge (`MERGE_UNSUPPORTED`) and the two copies of one
    picture count as independent origins."""
    video = SimpleNamespace(duration_s=10.0, keyframes=[SimpleNamespace(pts_s=4.0),
                                                       SimpleNamespace(pts_s=5.0)])  # fmt: skip
    # only `times` is called: no run, aligner or keyframe pictures are needed (stand-ins)
    sampler = match.FrameSampler(None, None, video, "0123abcd" * 8, [])  # type: ignore[arg-type]
    require(4.5 in sampler.times(0) and 4.5 in sampler.times(1), "both keyframes sample 4.5 s")
    rows = [_sampled_row("a-site.com", 0, 4.5), _sampled_row("b-site.org", 1, 4.5)]
    result = {"candidates": rows}
    assert copy_links({"result": result}, result, "/result") == frozenset(
        {frozenset({"domain:a-site.com", "domain:b-site.org"})}
    )


# --- Attacks that held -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "marker",
    [{"sampled_from": 0, "frame_time_s": 0.25}, {"sampled_from": 0, "frame_time_s": 0.0},
     {"keyframe": 0}],
    ids=["sampled_from_0", "frame_time_0", "keyframe_0"],
)  # fmt: skip
@pytest.mark.parametrize("other", ["different", "edited_later", "undated"])
def test_holds_any_sampled_row_makes_the_record_a_video(
    run: RunDir, marker: dict[str, Any], other: str
) -> None:
    """Holds (ORIGIN_TRACED row: "the record's subject is not a video (no candidate carries a
    `keyframe`, nor a `sampled_from`)"; I14b). Index 0 and time 0 (falsy values) on a row that
    is not the earliest copy and cannot withhold otherwise (a plain `different` row, an `edited`
    row archived after the earliest copy, an undated row) still withhold `ORIGIN_TRACED`."""
    fields = {
        "different": ("different", "2016-01-01T00:00:00Z"),
        "edited_later": ("edited", "2016-01-01T00:00:00Z"),
        "undated": ("recompressed", None),
    }[other]
    rec = record(
        candidate("M1", "recompressed", "2011-01-01T00:00:00Z", attributions=[CREDIT]),
        candidate("M2", fields[0], fields[1], **marker),
        top=earliest(archived_at="2011-01-01T00:00:00Z", attributions=[CREDIT]),
    )
    still = record(rec["candidates"][0], top=rec["earliest"])
    require(tags_at(run, still, "/result/earliest") == {C.ORIGIN_TRACED}, "the still's tag")
    assert tags_at(run, rec, "/result/earliest") == frozenset()


@pytest.mark.parametrize(
    "drift",
    [{"sampled_from": 1}, {"frame_time_s": 1.5}, {"sampled_from": None},
     {"frame_time_s": None}, {"keyframe": 0, "sampled_from": None, "frame_time_s": None}],
)  # fmt: skip
def test_holds_an_earliest_copy_that_names_another_frame_is_refused(
    run: RunDir, drift: dict[str, Any]
) -> None:
    """Holds (`_check_earliest`, M6-19): an earliest copy whose `sampled_from` or
    `frame_time_s` differ from its candidate's is a predicate error (no tag, `UNVERIFIED`)."""
    from tests.gate_records import evaluate

    row = candidate("M1", "recompressed", "2011-01-01T00:00:00Z", ai_statements=[],
                    sampled_from=0, frame_time_s=1.25)  # fmt: skip
    top = earliest(archived_at="2011-01-01T00:00:00Z", sampled_from=0, frame_time_s=1.25)
    found = evaluate(run, "irr.firstseen/1", record(row, top={**top, **drift}),
                     pointer="/result/earliest", target="C1", family="firstseen")  # fmt: skip
    assert found.tags == frozenset()
    assert found.warnings


def test_holds_a_small_residual_row_gives_no_tag_and_shows_the_hold(run: RunDir) -> None:
    """Holds ("Rows near a limit" as amended by ADR-0030 section 5; AC4): a flagged `edited` row
    archived before every copy gives no `LOCAL_EDIT` and shows `NEAR_LIMIT_HOLD` (read on the
    edit side of the conflict check), and gives no `EARLIER_COPY` against a later time claim;
    it still withholds `ORIGIN_TRACED` of a later credited copy (B-138 b)."""
    flagged = candidate("M2", "edited", BBC, near_threshold=True)
    rec = record(flagged, candidate("M1", "recompressed", LATER, attributions=[CREDIT]),
                 top=earliest(candidate="M1", archived_at=LATER, image_url="https://a-site.com/M1.jpg",
                              attributions=[CREDIT]))  # fmt: skip
    assert tags_at(run, rec, "/result/candidates/0", EDIT) == {C.NEAR_LIMIT_HOLD}
    assert tags_at(run, rec, "/result/earliest") == frozenset()


def test_holds_copies_of_two_frames_or_of_a_frame_and_a_keyframe_do_not_link() -> None:
    """Holds (I14a, B-098): copies of two sampled frames of one keyframe, or of a sampled frame
    and a keyframe, are not linked; nor is a crop pair of one frame without intersecting boxes
    (a missing box links nothing)."""
    a, b = _sampled_row("a-site.com", 0, 4.5), _sampled_row("b-site.org", 0, 4.75)
    result: dict[str, Any] = {"candidates": [a, b]}
    assert copy_links({"result": result}, result, "/result") == frozenset()
    keyframe = {**_sampled_row("b-site.org", 0, 4.5), "keyframe": 0, "sampled_from": None,
                "frame_time_s": None, "sampled_frame": None}  # fmt: skip
    result = {"candidates": [a, keyframe]}
    assert copy_links({"result": result}, result, "/result") == frozenset()
    crops = [{**a, "class": "crop"}, {**_sampled_row("b-site.org", 0, 4.5), "class": "crop"}]
    result = {"candidates": crops}
    assert copy_links({"result": result}, result, "/result") == frozenset()
