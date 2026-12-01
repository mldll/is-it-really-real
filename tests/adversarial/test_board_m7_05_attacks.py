"""Adversarial tests for task M7-05: the board rules of ADR-0032 (EVIDENCE-RULES 8.1 steps 1-2,
8.3 step 5, section 7 "Rows near a limit", section 9; invariants I14c, I15, I26, I27).

The evidence-auditor's attacks on the M7-05 change. A passing test is an attack that held
("Holds."); a failing test is an attack the amended rules forbid and the code allows (a bug); a
strict `xfail` is an attack that succeeds where the rules as written allow it, its reason an
`[ARCH]` question for the maintainer. Each docstring names the rule or invariant it attacks.

Boards are built through the library API as in `tests/test_board_uncited_timelines.py` and
`tests/test_board_adr_0032.py`, whose helpers are reused; timelines are `irr.firstseen/1`
records evaluated by the production predicate, match records `irr.match/1` outputs read by the
Q6 rule. `match.py`'s choice of outcome is attacked with the stand-in `classify` and sampler of
`tests/adversarial/test_board_m6_19_attacks.py`.
"""

from pathlib import Path
from typing import Any

import pytest
from irr_common.board_gates import GateTag
from irr_common.board_model import TimeValue, add_claim
from irr_common.board_rules import VerdictReport
from irr_common.board_store import load_board, save_board
from irr_common.cli import RefusedError
from irr_common.envelope import InputRef
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m6_09_attacks import STALE
from tests.adversarial.test_board_m6_19_attacks import _choose, _outcome, _picture
from tests.adversarial.test_match_m3_12_attacks import require
from tests.conftest import record_fetched_text, write_test_output
from tests.test_board_timeline import AI, CREDIT, T10, T11, cand, rec
from tests.test_board_uncited_timelines import (
    FIRSTSEEN,
    PAGE,
    QUOTE,
    add,
    make_run,
    report,
    signed_capture,
)
from tests.test_board_uncited_timelines import registry as registry
from tests.test_gates_intake import SCHEMA as INTAKE
from tests.test_gates_intake import record as intake_record
from tests.test_gates_intake import result as intake_result

C = GateTag
MATCH = "match/match-1a2b3c4d.json"
FIRST = "timeline/firstseen-1a2b3c4d.json"
SECOND = "timeline/firstseen-1a2b3c4d-2.json"
EARLIEST = "/result/earliest"
TIME_2026 = TimeValue.model_validate(
    {"start": "2026-03-01T00:00:00Z", "end": "2026-03-01T23:59:59Z"}
)
SAME_DAY = "2026-03-01T10:00:00Z"  # archived within the claimed day: no EARLIER_COPY margin
EXIFTOOL_EXISTS = "an exiftool reading of this subject file exists in the run"


def _match(run: RunDir, *rows: tuple[str, str], rel: str = MATCH) -> InputRef:
    """A recorded `irr.match/1` output with rows `(id, class)`."""
    result = {"candidates": [{"id": cid, "class": cls} for cid, cls in rows]}
    return write_test_output(run, rel, result, schema="irr.match/1")


def _timeline(run: RunDir, match: InputRef, record: dict[str, Any], rel: str) -> str:
    """A recorded timeline whose inputs name the subject files and `match` (as `firstseen.py`
    writes them: one match record)."""
    inputs = [*load_board(run).subject.files, match]
    write_test_output(run, rel, record, schema=FIRSTSEEN, inputs=inputs)
    return rel


def _with_time_claim(run: RunDir) -> None:
    """C2: a time claim with a value (1 March 2026), which B-100 reads."""
    board = load_board(run)
    board, _ = add_claim(board, "time", "On 1 March 2026.", TIME_2026)
    save_board(run, board, expected_revision=board.revision)


def _support_context(run: RunDir, *claims: str) -> None:
    """Two outside pages supporting each of `claims`: every context claim `SUPPORTED`."""
    for claim in claims:
        for host in ("a.example.org", "b.example.net"):
            add(run, kind="read", quote=QUOTE, strength=10.0, family=None, target=claim,
                file=record_fetched_text(run, f"https://{host}/{claim}", PAGE))  # fmt: skip


def _notes(found: VerdictReport) -> str:
    return "\n".join(found.notes)


# --- 1. The outage lift drops B-100's failed-lookup copy without reading the answer -------------


def _b100_run(tmp_path: Path) -> tuple[RunDir, InputRef]:
    """A credited earliest copy M1 (archived on the claimed day) cited for `H:authentic`
    (`ORIGIN_TRACED`), event and time claims each supported by two outside pages; the cited
    timeline's lookup of the near-duplicate copy M2 failed, so B-100 withholds `AUTHENTIC`
    (the M4-13 attack `test_a_failed_lookup_of_a_near_duplicate_hides_an_older_copy_from_b100`).
    """
    run = make_run(tmp_path)
    _with_time_claim(run)
    match = _match(run, ("M1", "recompressed"), ("M2", "near_duplicate"))
    first = rec(cand("M1", "recompressed", SAME_DAY, attributions=[CREDIT]),
                cand("M2", "near_duplicate", None, archive_status="unavailable"))  # fmt: skip
    _timeline(run, match, first, FIRST)
    item = add(run, file=FIRST, pointer=EARLIEST, target="H:authentic")
    require(item.gate_tags == [C.ORIGIN_TRACED], "the cited earliest copy is credited")
    _support_context(run, "C1", "C2")
    found = report(run)
    require(found.verdict == "UNVERIFIED", f"B-100 withholds AUTHENTIC: {found.notes}")
    require("the lookup of candidate M2" in _notes(found), "the failed-lookup note is given")
    return run, match


def test_an_answer_showing_an_older_copy_lifts_b100_when_left_uncited(tmp_path: Path) -> None:
    """Rule: 8.3 step 5 (B-100, ADR-0023 amendment 2) and the outage lift of 8.1 step 1
    (ADR-0032 Q7 (b')); invariants I14b and I14c ("adding an uncited timeline never moves a
    verdict to a stronger one"). ADR-0032 Q7 (b') lifts an *outage hold* (`NEAR_LIMIT_HOLD` or
    `TRACED_HOLD`) that a later timeline answers; M7-05 also drops the older timeline's
    failed-lookup copies from B-100 (`found.answered` in `check_board`), without reading what
    the later timeline answered. B-100 reads only cited timelines, so the answer itself is never
    read when the agent leaves the re-run uncited.

    The B-100 note's remedy is "run firstseen.py again and cite the new record". The re-run
    lands on a new path (Q7) and shows M2 archived in 2010, sixteen years before the claimed day:
    cited, it withholds `AUTHENTIC` (control). Left uncited, the lift removes the cited
    timeline's failed copy M2, and nothing reads the 2010 date: `AUTHENTIC`. A timeline that
    shows an older copy moves the verdict from `UNVERIFIED` to `AUTHENTIC` by being recorded."""
    run, match = _b100_run(tmp_path)
    second = rec(cand("M1", "recompressed", SAME_DAY, attributions=[CREDIT]),
                 cand("M2", "near_duplicate", T10))  # fmt: skip
    _timeline(run, match, second, SECOND)
    found = report(run)
    assert found.verdict != "AUTHENTIC", (
        f"an uncited re-run that dates M2 in 2010 lifted B-100's failed lookup of M2: {found.notes}"
    )


def test_holds_a_cited_answer_showing_an_older_copy_withholds_authentic(tmp_path: Path) -> None:
    """Holds (control for the test above): the same re-run, cited (at any pointer), withholds
    `AUTHENTIC` with the note naming the 2010 copy."""
    run, match = _b100_run(tmp_path)
    second = rec(cand("M1", "recompressed", SAME_DAY, attributions=[CREDIT]),
                 cand("M2", "near_duplicate", T10))  # fmt: skip
    _timeline(run, match, second, SECOND)
    add(run, file=SECOND, pointer=EARLIEST, target="H:authentic")
    found = report(run)
    assert found.verdict == "UNVERIFIED"
    assert f"the cited timeline {SECOND} shows candidate M2 archived {T10}" in _notes(found)


# --- 2. The outage lift drops a hold whose answer reveals the withheld ORIGIN_AI ----------------


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="[ARCH] ADR-0032 Q7 (b') lifts an outage hold of an older timeline when a later "
    "timeline on the same match record answers the failed lookup, and keeps 'every other tag' "
    "of the older timeline; but the hold stood for an ORIGIN_AI the outage withheld (ADR-0030 "
    "section 10), not a tag of its own. When the answer dates the failed copy after the older "
    "timeline's AI-labelled earliest copy, that ORIGIN_AI would have been shown; the lift drops "
    "the hold and shows nothing. Combined with the Q7 use case (the archive then dropped the AI "
    "copy's capture), an outage in the first run turns the CONFLICT that (b') keeps into "
    "AUTHENTIC. Should the lift re-read the older timeline with the later answers in place of "
    "its failed lookups (lifting the hold, keeping the tags the answers reveal)?",
)
def test_an_outage_in_the_first_run_lets_a_dropped_capture_lift_origin_ai(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Rule: 8.1 step 1 "every timeline the run recorded keeps its conflict-side tags" (ADR-0032
    Q7 (b'); stated cost: "a timeline re-run to correct an earlier one (... a capture the
    archive dropped) no longer lifts the earlier record's conflict. Only an answered outage
    does"); I14e read as a differential property (an archive outage never makes a verdict
    easier to reach); I26.

    A signed capture of the subject. First timeline: M1, an AI gallery's copy archived in 2010,
    and M2, a copy whose lookup failed. Second timeline on the same match record: the archive
    has dropped M1's capture (`none`) and dates M2 in 2011. With the first lookup answered as
    the second answers it (M2 in 2011), the first timeline shows `ORIGIN_AI` at M1 and Q7 (b')
    keeps it: `CONFLICT`. With the first lookup failed, the first timeline shows only an outage
    hold, which the second lifts: `AUTHENTIC`. The outage made the stronger verdict reachable."""
    ai_copy = cand("M1", "recompressed", T10, ai_statements=[AI])
    dropped = cand("M1", "recompressed", None, archive_status="none", ai_statements=[AI])
    later = cand("M2", "recompressed", T11)
    failed = cand("M2", "recompressed", None, archive_status="unavailable")
    verdicts: dict[str, str] = {}
    for name, first in (("answered", rec(ai_copy, later)), ("outage", rec(ai_copy, failed))):
        run = make_run(tmp_path_factory.mktemp(name))
        signed_capture(run)
        match = _match(run, ("M1", "recompressed"), ("M2", "recompressed"))
        _timeline(run, match, first, FIRST)
        require(report(run).integrity == "CONFLICT", "the first timeline alone conflicts")
        _timeline(run, match, rec(dropped, later), SECOND)
        verdicts[name] = report(run).verdict
    require(verdicts["answered"] == "UNVERIFIED", f"Q7 (b') keeps ORIGIN_AI: {verdicts}")
    assert verdicts["outage"] == verdicts["answered"], verdicts


# --- 3. A match record that can no longer be read hides its uncovered copies --------------------


@pytest.mark.parametrize("how", ["deleted", "edited"])
def test_an_unreadable_match_record_hides_its_untimed_copies(tmp_path: Path, how: str) -> None:
    """Rule: 8.3 step 5 (ADR-0032 Q6): "`AUTHENTIC` is withheld as well while a latest
    `irr.match/1` output of the run, cited or not, holds a row of a class above `different` ...
    whose candidate no latest `irr.firstseen/1` output of the run covers"; invariant I26
    ("`AUTHENTIC` is never produced while a latest match record holds a copy no latest timeline
    covers"); the fail-closed reading of 8.1 step 1 ("deleting, editing or overwriting an
    uncited timeline never removes a conflict") and I5.

    A signed capture and an uncited match record with a `recompressed` row and no timeline:
    `UNVERIFIED` with the Q6 note. Deleting the match record, or editing its bytes, leaves the
    ledger's latest `irr.match/1` line in place, but `_untimed_copies` skips a record it cannot
    read as recorded ("withholds nothing", task decision "Q6 reading"): the verdict becomes
    `AUTHENTIC` though what the record holds is now unknown, never none. Every other run-wide
    reading (timelines, intake and watermark records, I14c, I22) treats such a file as a
    predicate error."""
    run = make_run(tmp_path)
    signed_capture(run)
    _match(run, ("M1", "recompressed"))
    found = report(run)
    require(found.verdict == "UNVERIFIED", f"Q6 withholds AUTHENTIC: {found.notes}")
    path = run.path / MATCH
    path.chmod(0o644)
    if how == "deleted":
        path.unlink()
    else:
        path.write_bytes(path.read_bytes().replace(b'"recompressed"', b'"different"'))
    found = report(run)
    assert found.verdict != "AUTHENTIC", f"the {how} match record withholds nothing: {found.notes}"


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="[ARCH] ADR-0032 Q6 reads the latest irr.match/1 output of each path, and "
    "RunDir.check_rerun lets a match record be replaced by one of fewer fetch outputs "
    "(`match.py --fetch <one>` onto the default match/match-<subject sha8>.json): the rows of "
    "the dropped fetch outputs leave the run, and a timeline of the narrower record covers "
    "every copy Q6 still sees. ADR-0032 realised Q2 and Q7 with output guards because a "
    "replaced record's bytes are gone; Q6 has none. Should a match re-run keep every fetch "
    "output its record listed (as B-099 asks of timelines), or Q6 read every fetch output "
    "holding a fetched image?",
)
def test_a_narrower_match_rerun_removes_a_matched_copy_from_q6(tmp_path: Path) -> None:
    """Rule: 8.3 step 5 (ADR-0032 Q6: "`AUTHENTIC` needs a recorded timeline of every copy the
    run matched"); invariant I26.

    A signed capture; `match.py` over two fetch outputs records M1 (the agency's copy) and M2
    (an edited variant): no timeline, so `UNVERIFIED` with the Q6 note. `match.py` run again
    over the agency's fetch output only writes the default path again (a re-run of the same
    schema that keeps every subject input passes `RunDir.check_rerun`); `firstseen.py` on the
    narrower record covers M1, the only copy the latest record holds: `AUTHENTIC`, though the
    run matched M2 and nothing dated it."""
    run = make_run(tmp_path)
    signed_capture(run)
    _match(run, ("M1", "recompressed"), ("M2", "edited"))
    found = report(run)
    require(found.verdict == "UNVERIFIED", f"Q6 withholds AUTHENTIC: {found.notes}")
    narrower = _match(run, ("M1", "recompressed"))  # match.py --fetch <agency fetch output>
    _timeline(run, narrower, rec(cand("M1", "recompressed", T11)), FIRST)
    found = report(run)
    assert found.verdict != "AUTHENTIC", f"the edited variant M2 left the run: {found.notes}"


# --- 4. Holds: no two-step route replaces an exiftool reading before a fallback ----------------


def test_holds_a_narrower_intake_cannot_clear_the_exiftool_record_first(tmp_path: Path) -> None:
    """Holds. 8.1 step 1 (ADR-0032 Q2): "a reading without exiftool measures a file only while
    no latest intake output of the run holds an exiftool reading of that file (...) whatever
    tables it was made with", realised by the output guard. The exiftool record of the two
    subject files was made with another AI-rules table (a skill update), so the predicate reads
    nothing of it. Attack: first replace it by an intake of the other subject file only (no
    fallback reading of the first file, so the Q2 guard does not apply), then write a Pillow
    reading of the first file onto any path. The first step is refused by the narrower-run
    guard (SCRIPT-CONTRACT section 9: a re-run never drops a subject file its record listed);
    the fallback at another path beside the exiftool record is a predicate error."""
    run = make_run(tmp_path, ("subject.jpg", "other.jpg"), measured=False)
    files = load_board(run).subject.files
    exif = [intake_record(path=f.path, sha256=f.sha256) for f in files]
    stale = {"ai_rules_sha256": STALE}
    write_test_output(run, "intake/intake.json", intake_result(*exif, tools=stale), schema=INTAKE)
    with pytest.raises(RefusedError) as caught:
        write_test_output(run, "intake/intake.json", intake_result(exif[1]), schema=INTAKE,
                          inputs=[files[1]])  # fmt: skip
    assert caught.value.code == 4
    pillow = [{**r, "metadata": {**r["metadata"], "extractor": "pillow", "exiftool_version": None}}
              for r in exif]  # fmt: skip
    write_test_output(run, "intake/pillow.json",
                      intake_result(*pillow, tools={"exiftool": None}), schema=INTAKE)  # fmt: skip
    write_test_output(run, "out/c.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, family="c2pa", target="H:authentic", origin="subject")
    _support_context(run, "C1")
    found = report(run)
    assert found.verdict == "UNVERIFIED"
    assert EXIFTOOL_EXISTS in _notes(found), found.notes


# --- 5. A hash-only keyframe row taken over by a sampled `edited` frame --------------------------


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="[ARCH] ADR-0032 Q9 compares a hash-only `near_duplicate` keyframe row with the "
    "sampled frames and keeps 'the better class' in CLASS_ORDER, where `edited` ranks before "
    "`near_duplicate` (task decision 'Q9 hash-only'). The row then stops being a copy: it can "
    "give LOCAL_EDIT (MANIPULATED) and no longer withholds another row's LOCAL_EDIT. ADR-0032 "
    "'Consequences' lists only a motion-only `edited` row taking its copy class (and Q4) as "
    "ways a verdict gets easier. Should a sampled frame replace a hash-only copy row only with "
    "a copy class (or an `edited` frame keep the flag)?",
)
def test_a_hash_only_copy_row_becomes_an_unflagged_edit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Rule: ADR-0032 "Consequences" ("No verdict becomes easier to reach, except ... Q9. A
    motion-only `edited` keyframe row stops giving `MANIPULATED` and takes the copy's real
    class"); "Rows near a limit" (a row whose class another comparison can decide otherwise
    never eases a verdict).

    Keyframe 0 gives a hash-only `near_duplicate` row (no pixel comparison confirmed it: a copy
    that gives `NEAR_DUP` and withholds `LOCAL_EDIT` of later rows); a frame sampled near it
    gives an unflagged `edited` outcome. `_best_outcome` keeps the `edited` frame: a row that
    was a copy before Q9 becomes an edit that gives `LOCAL_EDIT`, the reverse of the easing the
    ADR names."""
    k0 = _picture(0)
    s1 = _picture(None, 0, 1.25)
    found, sampler = _choose(monkeypatch, tmp_path, [(k0, _outcome("near_duplicate", k0))],
                             [(s1, _outcome("edited", s1))])  # fmt: skip
    require(found is not None and sampler.asked == 1, "frames were sampled near keyframe 0")
    assert found is not None
    assert not (found.cls == "edited" and not found.near_threshold), (
        f"a hash-only near_duplicate keyframe row became an unflagged edited row "
        f"(sampled at {found.frame_time_s} s)"
    )
