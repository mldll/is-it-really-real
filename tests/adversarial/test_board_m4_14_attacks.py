"""Adversarial tests for task M4-14's B-106 rule: rows near a limit give no gate tag
(`docs/EVIDENCE-RULES.md`, "Rows near a limit"; ADR-0023 section 4.3 as amended on 2026-11-12;
`irr_common/align.py` `Comparison.fallback`, `Comparison.tone_near`, `near_threshold`;
`match.py`, `firstseen.py`, `gates/match.py`, `gates/firstseen.py`).

The rule: an `irr.match/1` or `irr.firstseen/1` candidate, or a firstseen earliest copy, with
`near_threshold: true` gives none of `NEAR_DUP`, `EARLIER_COPY`, `LOCAL_EDIT`, `ORIGIN_TRACED`
and `ORIGIN_AI`, and still withholds every tag it withheld before; the flag is set for every pair
the tone-mapped fallback decided, refused or nearly reached. Its stated purpose (M4-14 Goal): a
copy whose class depends on the OpenCV build no longer decides a verdict on one platform and not
on the other.

A failing test is an attack the rules forbid but the code allows; a strict `xfail` (raising
`AssertionError` only; a broken precondition raises `RuntimeError` through `require` and fails
the test) is a result the rules as written allow but that defeats their stated purpose, its
reason an `[ARCH]` question for the maintainer.
"""

from pathlib import Path
from typing import Any

import pytest
from irr_common import align
from irr_common.board_gates import GateTag
from irr_common.match_model import NEAR_DUP_CLASSES
from irr_common.rundir import RunDir

from tests.adversarial.test_match_m3_12_attacks import match_one, require
from tests.fixtures.make_fixtures import MediaFixtures
from tests.gate_records import RUN_ID, SUBJECT, evaluate, make_run
from tests.test_board_verdict import registry  # noqa: F401 (the `irr.test/1` predicate)
from tests.test_gates_firstseen import AI_TEXT, CREDIT, candidate, earliest, record, tags_at
from tests.test_irr_common_align import changed, grey

C = GateTag


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m4-14") / RUN_ID)


def match_tags_of(run: RunDir, row: Any) -> frozenset[GateTag]:
    """The `irr.match/1` tags of `row` (a `MatchCandidate`) cited at `/result/candidates/0`."""
    rec = {"subject": SUBJECT.model_dump(), "candidates": [row.model_dump(by_alias=True,
           mode="json")], "thresholds": {}, "tools": {}}  # fmt: skip
    found = evaluate(run, "irr.match/1", rec, pointer="/result/candidates/0")
    require(found.warnings == (), f"predicate error: {found.warnings}")
    return found.tags


def firstseen_tags(
    run: RunDir, rec: dict[str, Any], pointer: str, target: str
) -> frozenset[GateTag]:
    """`tags_at` with a predicate error as a broken precondition (RuntimeError), so a strict
    xfail cannot hide it."""
    found = evaluate(run, "irr.firstseen/1", rec, pointer=pointer, target=target,
                     family="firstseen")  # fmt: skip
    require(found.warnings == (), f"predicate error: {found.warnings}")
    return found.tags


# --- 1. The earliest copy's flag is not checked against its candidate --------------------------


@pytest.mark.parametrize("flag", [{}, {"near_threshold": None}, {"near_threshold": False}])
@pytest.mark.parametrize(
    ("fields", "tag"), [({"attributions": [CREDIT]}, C.ORIGIN_TRACED),
                        ({"ai_statements": [AI_TEXT]}, C.ORIGIN_AI)]
)  # fmt: skip
def test_an_unflagged_earliest_copy_of_a_flagged_candidate_gives_no_origin_tag(
    run: RunDir, flag: dict[str, Any], fields: dict[str, Any], tag: GateTag
) -> None:
    """Invariant: "a firstseen earliest copy with `near_threshold: true` gives none of ...
    `ORIGIN_TRACED` and `ORIGIN_AI`" (EVIDENCE-RULES "Rows near a limit"); the predicate's
    docstring: no tag from "an earliest copy, whose match row is `near_threshold`".
    `_check_earliest` refuses an earliest copy that differs from its candidate in any field the
    tags read (URLs, statements, `page_origin_basis`, `mirrored`, `keyframe`, ...), but not in
    `near_threshold`, and the tag is read from `earliest.near_threshold`. A record whose only
    candidate is flagged but whose `/result/earliest` omits the flag (or sets it null or false)
    passes the check and gives the origin tag. Expected: a predicate error (the earliest copy
    does not match the record's candidates) or no tag. Not reachable through `firstseen.py`,
    which copies the flag, nor through a hand edit of a traced output (`UNTRACED_ENVELOPE`
    gives no tags): a defence-in-depth gap in the record's self-consistency check."""
    rec = record(
        candidate("M1", "recompressed", "2020-01-01T00:00:00Z", near_threshold=True, **fields),
        top=earliest(**fields, **flag),
    )
    found = evaluate(run, "irr.firstseen/1", rec, pointer="/result/earliest", family="firstseen")
    assert found.warnings or tag not in found.tags, found.tags


# --- 2. A row the tone map refused falls to the hash class, unflagged --------------------------


# Fixed in M4-14 after the audit: the hash class keeps the flag of a tone-refused pair.
def test_a_row_the_tone_map_refuses_gives_the_same_tags_on_either_build(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: Any,
    run: RunDir,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Invariant (M4-14 Goal; ADR-0023 4.3 amendment): a copy whose class depends on the OpenCV
    build gives no gate tag, so its tags do not change with the build. The candidate is the
    camera fixture with every channel times 0.6 (a darker rendering; tone gain 1.66, inside the
    bounds). On this build ORB supports the tone map: `recompressed`, `near_threshold: true`, no
    tag. M4-06 measured ORB support over 6 grid cells on Windows and 3 on Linux for one pair, so
    the other build is simulated by `_orb_supports` returning False: the tone map is refused
    (`safeguard_rejected`, `tone_near`), the pair has no pixel class, its pHash and dHash are
    within the near-duplicate limits, and `classify` resets the flag for the hash class
    (`near = False`): `near_duplicate`, unflagged, `NEAR_DUP`. The build again decides a tag,
    through the class the rule did not flag."""
    cand = changed(media.camera, tmp_path / "pics" / "darker.jpg", lambda x: x * 0.6)
    accepted = match_one(tmp_path / "a", media.camera, cand, capsys)
    require(accepted.cls == "recompressed" and accepted.near_threshold, f"{accepted.cls}")
    with monkeypatch.context() as m:
        m.setattr(align, "_orb_supports", lambda *a, **k: False)
        pair = align.align_pair(grey(media.camera), grey(cand))
        require(pair is not None and pair[1].safeguard_rejected, "the patched ORB refuses")
        refused = match_one(tmp_path / "b", media.camera, cand, capsys)
    require(refused.cls == "near_duplicate", f"hash class expected, got {refused.cls}")
    assert match_tags_of(run, refused) == match_tags_of(run, accepted)


# Fixed in M4-14 after the audit: the hash class keeps the flag of a tone-refused pair.
def test_a_further_copy_never_gives_more_than_a_closer_one(
    media: MediaFixtures, tmp_path: Path, capsys: Any, run: RunDir
) -> None:
    """Invariant (ADR-0023 4.3 amendment: `near_threshold` is true "for every row the tone map
    decided, refused (`safeguard_rejected`) or nearly reached ..., with or without a class";
    a flagged row gives no gate tag). The camera fixture times 0.4 needs a tone gain above
    `TONE_GAIN_MAX`, so the tone map is refused (`safeguard_rejected`); its hashes are close, so
    the row is `near_duplicate` with `near_threshold` false and gives `NEAR_DUP`. The same
    picture times 0.6 (closer to the subject) is accepted by the tone map, `recompressed`,
    flagged, and gives nothing."""
    far = changed(media.camera, tmp_path / "pics" / "x0.4.jpg", lambda x: x * 0.4)
    near = changed(media.camera, tmp_path / "pics" / "x0.6.jpg", lambda x: x * 0.6)
    pair = align.align_pair(grey(media.camera), grey(far))
    require(pair is not None and pair[1].safeguard_rejected, "x0.4 is refused by a safeguard")
    far_row = match_one(tmp_path / "far", media.camera, far, capsys)
    near_row = match_one(tmp_path / "near", media.camera, near, capsys)
    require(far_row.cls == "near_duplicate", f"x0.4 gives {far_row.cls}")
    require(near_row.cls == "recompressed" and near_row.near_threshold, f"{near_row.cls}")
    assert match_tags_of(run, far_row) <= match_tags_of(run, near_row)


# --- 3. A flagged `different` row is not dated, so it withholds nothing ------------------------


BBC = "2014-01-01T00:00:00Z"  # the build-dependent copy, archived first
LATER = "2016-01-01T00:00:00Z"


def _origin_records() -> tuple[dict[str, Any], dict[str, Any]]:
    """Build A: the BBC-like copy M1 is a flagged `crop` covering the subject, archived first,
    so it is the earliest copy (flagged: no tag). Build B: M1 is a flagged `different` row;
    since the maintainer's decision of 2026-11-13 `firstseen.py` dates it and it can be the
    earliest copy (flagged: no tag), so the later credited copy M2 is not."""
    m2 = candidate("M2", "recompressed", LATER, attributions=[CREDIT])
    a = record(
        candidate("M1", "crop", BBC, near_threshold=True),
        m2,
        top=earliest(archived_at=BBC, near_threshold=True),
    )
    b = record(
        candidate("M1", "different", BBC, near_threshold=True),
        m2,
        top=earliest(archived_at=BBC, near_threshold=True),
    )
    return a, b


def _edit_records() -> tuple[dict[str, Any], dict[str, Any]]:
    """Build A: the flagged `crop` M2 archived before the unflagged `edited` M1 withholds
    `LOCAL_EDIT` (the M4-14 safe direction). Build B: M2 is a flagged `different` row, dated
    since 2026-11-13, and withholds `LOCAL_EDIT` as a copy would."""
    m1 = candidate("M1", "edited", "2015-01-01T00:00:00Z")
    return (
        record(m1, candidate("M2", "crop", BBC, near_threshold=True)),
        record(m1, candidate("M2", "different", BBC, near_threshold=True)),
    )


# Decided by the maintainer on 2026-11-13 (was a strict [ARCH] xfail): a flagged `different`
# row is dated and withholds as a copy, so both builds give the same tags.
@pytest.mark.parametrize(
    ("records", "pointer", "target"),
    [(_origin_records, "/result/earliest", "C1"),
     (_edit_records, "/result/candidates/0", "H:manipulated")],
    ids=["origin_traced", "local_edit"],
)  # fmt: skip
def test_a_flagged_copy_withholds_the_same_tags_on_either_build(
    run: RunDir, records: Any, pointer: str, target: str
) -> None:
    """Invariant (M4-14 Goal: a copy whose class depends on the OpenCV build no longer decides a
    verdict on one platform and not on the other; "Rows near a limit": a flagged row still
    withholds). The attack is the one the task names: the earliest copy is chosen so that the
    flagged copy is skipped and an unflagged later copy gives `ORIGIN_TRACED`. The predicates
    choose the earliest copy among all dated candidates, flagged or not, so on one build the
    flagged copy blocks the tag; but on the other build the same pair is a flagged `different`
    row, which never reaches the firstseen record, and the later copy gives the tag."""
    a, b = records()
    assert firstseen_tags(run, a, pointer, target) == firstseen_tags(run, b, pointer, target)


# --- Attacks that failed ("Holds.") ------------------------------------------------------------


def test_a_flagged_earliest_copy_is_not_skipped_for_a_later_unflagged_one(run: RunDir) -> None:
    """Holds. A flagged earliest copy with an unflagged, credited copy archived later: the
    earliest copy is the flagged one and no `ORIGIN_TRACED` comes from the later copy."""
    rec = record(
        candidate("M1", "recompressed", BBC, near_threshold=True),
        candidate("M2", "recompressed", LATER, attributions=[CREDIT]),
        top=earliest(archived_at=BBC, near_threshold=True),
    )
    assert tags_at(run, rec, "/result/earliest") == frozenset()
    assert tags_at(run, rec, "/result/candidates/1") == {C.NEAR_DUP, C.EARLIER_COPY}


def test_a_flagged_edited_candidate_still_withholds_origin_traced(run: RunDir) -> None:
    """Holds. A flagged `edited` candidate archived before the credited earliest copy still
    withholds `ORIGIN_TRACED` (B-138 b)."""
    rec = record(
        candidate("M1", "recompressed", LATER, attributions=[CREDIT]),
        candidate("M2", "edited", BBC, near_threshold=True),
        top=earliest(archived_at=LATER, attributions=[CREDIT]),
    )
    assert tags_at(run, rec, "/result/earliest") == frozenset()


def test_a_flagged_unavailable_copy_still_withholds_local_edit(run: RunDir) -> None:
    """Holds. A flagged near-duplicate whose archive lookup failed still withholds `LOCAL_EDIT`
    (B-102)."""
    rec = record(
        candidate("M1", "edited", "2015-01-01T00:00:00Z"),
        candidate("M2", "crop", None, archive_status="unavailable", near_threshold=True),
    )
    # Withheld by a flagged row, so the conflict check sees a hold (2026-11-13).
    assert tags_at(run, rec, "/result/candidates/0", "H:manipulated") == {C.NEAR_LIMIT_HOLD}


def test_every_near_dup_class_row_flagged_gives_no_match_tag(run: RunDir) -> None:
    """Holds. `identical` and `near_duplicate` rows, which `match.py` never flags, give no
    `NEAR_DUP` when a record flags them anyway (the predicate reads the flag, not the class)."""
    for cls in sorted(NEAR_DUP_CLASSES):
        rec = {"subject": SUBJECT.model_dump(), "candidates": [{
            "id": "M1", "image": {"path": "pages/images/a.jpg", "sha256": "a" * 64},
            "fetch": {"path": "pages/fetch.json", "sha256": "b" * 64}, "candidate": None,
            "page_url": "https://a-site.com/p", "image_url": "https://a-site.com/a.jpg",
            "class": cls, "keyframe": None, "phash_distance": 2, "dhash_distance": 3,
            "alignment": None, "local_difference": None, "flat": False,
            "near_threshold": True}], "thresholds": {}, "tools": {}}  # fmt: skip
        found = evaluate(run, "irr.match/1", rec, pointer="/result/candidates/0")
        assert found.tags == frozenset(), cls


def test_a_null_flag_in_a_match_row_is_refused(run: RunDir) -> None:
    """Holds. `MatchCandidate.near_threshold` is a bool: a match row with `near_threshold: null`
    does not validate (a predicate error, never "not flagged")."""
    rec = {"subject": SUBJECT.model_dump(), "candidates": [{
        "id": "M1", "image": {"path": "pages/images/a.jpg", "sha256": "a" * 64},
        "fetch": {"path": "pages/fetch.json", "sha256": "b" * 64}, "candidate": None,
        "page_url": "https://a-site.com/p", "image_url": "https://a-site.com/a.jpg",
        "class": "crop", "keyframe": None, "phash_distance": 2, "dhash_distance": 3,
        "alignment": None, "local_difference": None, "flat": False,
        "near_threshold": None}], "thresholds": {}, "tools": {}}  # fmt: skip
    found = evaluate(run, "irr.match/1", rec, pointer="/result/candidates/0")
    assert found.warnings
    assert found.tags == frozenset()


# --- 4. The maintainer's decision of 2026-11-13: a flagged `different` row is dated -----------
#
# `firstseen.py` dates a `different` row with `near_threshold: true`; it may be the earliest
# copy (`firstseen_model.may_be_earliest`) and withholds `LOCAL_EDIT` as a copy (`_copy_like`);
# B-100 counts it (`board_check._timeline_copies`).


def flagged_different(cid: str, archived_at: str | None, **fields: Any) -> dict[str, Any]:
    fields.setdefault("covers_subject", False)
    return candidate(cid, "different", archived_at, near_threshold=True, **fields)


AI_COPY: dict[str, Any] = {"ai_statements": [AI_TEXT]}


# Decided by the maintainer on 2026-11-13 (was a strict [ARCH] xfail): the withheld conflict
# tag shows as NEAR_LIMIT_HOLD, which the conflict check reads (tests/test_board_verdict.py).
@pytest.mark.parametrize(
    ("rec", "pointer", "target", "tag"),
    [
        (record(flagged_different("M1", BBC),
                candidate("M2", "recompressed", LATER, **AI_COPY),
                top=earliest(archived_at=BBC, near_threshold=True)),
         "/result/earliest", "C1", C.ORIGIN_AI),
        (record(candidate("M1", "edited", "2015-01-01T00:00:00Z"), flagged_different("M2", BBC)),
         "/result/candidates/0", "H:manipulated", C.LOCAL_EDIT),
    ],
    ids=["origin_ai", "local_edit"],
)  # fmt: skip
def test_a_flagged_different_row_does_not_lift_a_conflict_tag(
    run: RunDir, rec: dict[str, Any], pointer: str, target: str, tag: GateTag
) -> None:
    """Invariant ("Rows near a limit": flagged rows withhold, never give; 8.1 step 1: a conflict
    pair withholds every verdict). Before 2026-11-13 the flagged `different` row was not dated:
    the AI-labelled copy M2 was the earliest copy (`ORIGIN_AI`), or the `edited` candidate M1
    showed a later edit (`LOCAL_EDIT`). Now the flagged row is the earliest copy, or an earlier
    copy, and the tag is gone: a board whose subject carries `C2PA_CAPTURE` loses the conflict
    that withheld `AUTHENTIC`. A row whose class another build may decide thus decides whether a
    conflict holds. The same holds for a flagged `crop` since M4-14; the decision extends it to
    rows that may show another picture."""
    assert tag not in firstseen_tags(run, rec, pointer, target)  # flagged rows still withhold
    assert C.NEAR_LIMIT_HOLD in firstseen_tags(run, rec, pointer, target)


def test_a_flagged_different_row_gives_no_tag_of_its_own(run: RunDir) -> None:
    """Holds. A flagged `different` row archived long before the time claim gives neither
    `NEAR_DUP` nor `EARLIER_COPY`; as the earliest copy, with a credit or an AI statement and a
    page basis, it gives neither `ORIGIN_TRACED` nor `ORIGIN_AI`."""
    for fields in ({"attributions": [CREDIT]}, AI_COPY):
        rec = record(flagged_different("M1", BBC, **fields),
                     top=earliest(archived_at=BBC, near_threshold=True, **fields))  # fmt: skip
        assert firstseen_tags(run, rec, "/result/candidates/0", "C1") == frozenset()
        # Nothing that supports a verdict; an AI statement shows only the hold (2026-11-13).
        assert firstseen_tags(run, rec, "/result/earliest", "C1") <= {C.NEAR_LIMIT_HOLD}


def test_a_flagged_different_row_cannot_stand_in_unflagged_for_the_earliest_copy(
    run: RunDir,
) -> None:
    """Holds. `_check_earliest` refuses an earliest copy that names the flagged `different` row
    without its flag (a predicate error, no tag)."""
    rec = record(flagged_different("M1", BBC, attributions=[CREDIT]),
                 top=earliest(archived_at=BBC, attributions=[CREDIT]))  # fmt: skip
    found = evaluate(run, "irr.firstseen/1", rec, pointer="/result/earliest", family="firstseen")
    assert found.warnings
    assert found.tags == frozenset()


def test_a_tie_with_a_flagged_different_row_leaves_no_earliest_copy(run: RunDir) -> None:
    """Holds. A flagged `different` row archived in the same second as a credited copy is a
    different copy (other image URL): the tie leaves no earliest copy, so no `ORIGIN_TRACED`, and
    a record naming the credited copy as earliest is refused."""
    cands = (flagged_different("M1", BBC),
             candidate("M2", "recompressed", BBC, attributions=[CREDIT]))  # fmt: skip
    assert firstseen_tags(run, record(*cands), "/result/earliest", "C1") == frozenset()
    named = record(*cands, top=earliest(candidate="M2", archived_at=BBC,
                   image_url="https://a-site.com/M2.jpg", attributions=[CREDIT]))  # fmt: skip
    found = evaluate(run, "irr.firstseen/1", named, pointer="/result/earliest", family="firstseen")
    assert found.warnings
    assert found.tags == frozenset()


@pytest.mark.parametrize(
    "rows",
    [
        [flagged_different("M1", BBC), candidate("M2", "recompressed", LATER)],
        [flagged_different("M1", LATER), candidate("M2", "crop", BBC, covers_subject=False)],
        [candidate("M1", "different", BBC), candidate("M2", "resized", LATER)],
        [candidate("M1", "different", BBC, near_threshold=None), flagged_different("M2", LATER)],
        [flagged_different("M1", BBC), flagged_different("M2", BBC)],
        [flagged_different("M1", None, archive_status="unavailable"),
         candidate("M2", "identical", LATER)],
    ],
)  # fmt: skip
def test_the_tool_and_the_predicate_choose_the_same_earliest_copy(
    rows: list[dict[str, Any]],
) -> None:
    """Holds. `firstseen.earliest` and the predicate's `_expected_earliest` agree with flagged,
    unflagged and null-flagged `different` rows, an uncovered crop, ties and failed lookups."""
    import firstseen as tool
    from irr_common.firstseen_model import FirstseenResult, TimelineCandidate
    from irr_common.gates import firstseen as gate

    cands = [TimelineCandidate.model_validate(r) for r in rows]
    mine = tool.earliest(cands)
    top = mine.model_dump(mode="json") if mine is not None else None
    result = FirstseenResult.model_validate(record(*rows, top=top))
    expected = gate._expected_earliest(result)
    assert (mine.candidate if mine else None) == (expected.id if expected else None)
    gate._check_earliest(result)  # raises when they disagree


def test_b100_counts_flagged_different_rows_only() -> None:
    """Holds (safe direction). B-100's copies gain a flagged `different` row, dated or with a
    failed lookup (more withholding of `AUTHENTIC`), never an unflagged or null-flagged one."""
    from irr_common.board_check import _timeline_copies
    from irr_common.firstseen_model import FirstseenResult

    rec = record(
        flagged_different("M1", BBC),
        flagged_different("M2", None, archive_status="unavailable"),
        candidate("M3", "different", BBC),
        candidate("M4", "different", BBC, near_threshold=None),
        flagged_different("M5", None),  # archive_status "none": no capture, not counted
    )
    copies = _timeline_copies("timeline/f.json", FirstseenResult.model_validate(rec))
    assert sorted(c.candidate for c in copies) == ["M1", "M2"]


# --- 5. NEAR_LIMIT_HOLD (maintainer, 2026-11-13) ---------------------------------------------
#
# `gates/firstseen._held` shows `NEAR_LIMIT_HOLD` where `ORIGIN_AI` (at the earliest copy) or
# `LOCAL_EDIT` (at a candidate) is withheld only because of flagged rows, tested on two
# hypotheticals: every flag read as false with flagged `different` rows dropped, or every flagged
# row dropped. `board_rules._CONFLICT_PAIRS` reads it on the AI and edit side.

E_AT = "2015-01-01T00:00:00Z"


def _hold_cases() -> list[Any]:
    return [
        pytest.param(
            record(flagged_different("M1", BBC, **AI_COPY),
                   top=earliest(archived_at=BBC, near_threshold=True, **AI_COPY)),
            "/result/earliest", "C1",
            record(candidate("M1", "crop", BBC, near_threshold=True, **AI_COPY),
                   top=earliest(archived_at=BBC, near_threshold=True, **AI_COPY)),
            id="ai_label_on_the_bbc_copy",
        ),
        pytest.param(
            record(candidate("M1", "crop", BBC, near_threshold=True),
                   candidate("M2", "recompressed", LATER, near_threshold=True, **AI_COPY),
                   top=earliest(archived_at=BBC, near_threshold=True)),
            "/result/earliest", "C1", None, id="origin_ai_two_flagged_rows",
        ),
        pytest.param(
            record(candidate("M1", "edited", E_AT, near_threshold=True),
                   candidate("M2", "crop", BBC, near_threshold=True)),
            "/result/candidates/0", "H:manipulated", None, id="local_edit_two_flagged_rows",
        ),
    ]  # fmt: skip


# Decided by the maintainer on 2026-11-13 (was a strict [ARCH] xfail).
@pytest.mark.parametrize(("rec", "pointer", "target", "other_build"), _hold_cases())
def test_a_flagged_row_withholding_a_conflict_tag_always_shows_the_hold(
    run: RunDir,
    rec: dict[str, Any],
    pointer: str,
    target: str,
    other_build: dict[str, Any] | None,
) -> None:
    """Invariant (EVIDENCE-RULES "Rows near a limit": "A flagged row never lifts a conflict:
    where it is the reason `ORIGIN_AI` or `LOCAL_EDIT` is withheld ..., the item shows
    `NEAR_LIMIT_HOLD`"; M4-14 Goal: the build decides no verdict).

    - `ai_label_on_the_bbc_copy`: the earliest copy is the BBC-like row, AI-labelled, flagged.
      On the build where it is `crop` the hold shows (`other_build`); where it is `different`
      both hypotheticals drop it, so no hold, and a `C2PA_CAPTURE` subject loses its conflict.
    - `origin_ai_two_flagged_rows`: a flagged `crop` (2014, no statement) is the earliest copy;
      the AI-labelled copy (2016) is flagged too. Flags read as false keep the 2014 copy first;
      dropping every flagged row leaves no copy. Another build that classes the 2014 row
      `different` (unflagged, undated) and the 2016 one unflagged gives `ORIGIN_AI`.
    - `local_edit_two_flagged_rows`: a flagged `edited` candidate (2015) after a flagged `crop`
      (2014). Flags read as false keep the 2014 copy, which withholds; dropping every flagged
      row drops the cited candidate. Another build with the crop `different` and the edit
      unflagged gives `LOCAL_EDIT`."""
    if other_build is not None:
        require(C.NEAR_LIMIT_HOLD in firstseen_tags(run, other_build, pointer, target),
                "the other build's row shows the hold")  # fmt: skip
    assert C.NEAR_LIMIT_HOLD in firstseen_tags(run, rec, pointer, target)


# Decided by the maintainer on 2026-11-13 (was a strict [ARCH] xfail).
def test_a_held_origin_ai_does_not_corroborate_meta_ai() -> None:
    """Invariant (`NEAR_LIMIT_HOLD` "decides no verdict and satisfies no gate"; M4-14 Goal: the
    build decides no verdict). `test_origin_ai_and_meta_ai_do_not_corroborate_each_other`
    (tests/test_board_verdict.py): ORIGIN_AI from `domain:a.com` and the subject's META_AI give
    no verdict. When a flagged row withholds that ORIGIN_AI, the same `domain:a.com` item shows
    `NEAR_LIMIT_HOLD` instead, is no longer an excluded origin, and corroborates META_AI."""
    from tests.test_board_verdict import ev, verdict

    def board(tag: GateTag) -> str:
        return verdict(
            ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", family="firstseen",
               tags=[tag]),
            ev(2, "H:ai_generated", strength=20.0, origin="subject", family="exif",
               tags=[C.META_AI]),
        ).verdict  # fmt: skip

    require(board(C.ORIGIN_AI) == "UNVERIFIED", "unflagged: no corroboration")
    assert board(C.NEAR_LIMIT_HOLD) == board(C.ORIGIN_AI)


def test_no_hold_without_a_flagged_row(run: RunDir) -> None:
    """Holds. Records whose rows are unflagged or null-flagged (written before M4-14) show no
    hold: an edit after an unflagged copy, an unflagged `different` row. An AI copy tied with a
    credited one holds since ADR-0025 amendment A3 (M5-05), and an edit beside an unavailable
    copy since ADR-0028 Q6 (M6-06), flagged or not."""
    tie = record(candidate("M1", "recompressed", BBC, **AI_COPY),
                 candidate("M2", "resized", BBC, attributions=[CREDIT]))  # fmt: skip
    assert C.NEAR_LIMIT_HOLD in firstseen_tags(run, tie, "/result/earliest", "C1")
    cases = [
        (record(candidate("M1", "edited", E_AT), candidate("M2", "crop", BBC,
                near_threshold=None)), "/result/candidates/0", "H:manipulated"),
        (record(candidate("M1", "different", BBC, **AI_COPY)), "/result/earliest", "C1"),
    ]  # fmt: skip
    for rec, pointer, target in cases:
        assert C.NEAR_LIMIT_HOLD not in firstseen_tags(run, rec, pointer, target), rec
    unknown_order = record(candidate("M1", "edited", E_AT, near_threshold=False),
                           candidate("M2", "crop", None, archive_status="unavailable"))  # fmt: skip
    assert C.NEAR_LIMIT_HOLD in firstseen_tags(run, unknown_order, "/result/candidates/0",
                                               "H:manipulated")  # fmt: skip


def test_the_hold_shows_through_ties_unavailable_rows_and_keyframes(run: RunDir) -> None:
    """Holds. A flagged copy tied with the AI-labelled one, a flagged unavailable copy before an
    edit, and a video record (keyframes, which withhold `ORIGIN_TRACED` but not `ORIGIN_AI`)
    whose flagged earliest copy hides a later AI-labelled one all show the hold."""
    cases = [
        (record(candidate("M1", "crop", BBC, near_threshold=True),
                candidate("M2", "recompressed", BBC, **AI_COPY)), "/result/earliest", "C1"),
        (record(candidate("M1", "edited", E_AT),
                candidate("M2", "crop", None, archive_status="unavailable",
                          near_threshold=True)), "/result/candidates/0", "H:manipulated"),
        (record(candidate("M1", "crop", BBC, near_threshold=True, keyframe=0),
                candidate("M2", "recompressed", LATER, keyframe=0, **AI_COPY),
                top=earliest(archived_at=BBC, near_threshold=True, keyframe=0)),
         "/result/earliest", "C1"),
    ]  # fmt: skip
    for rec, pointer, target in cases:
        assert C.NEAR_LIMIT_HOLD in firstseen_tags(run, rec, pointer, target), rec


@pytest.mark.usefixtures("registry")
def test_the_hold_conflicts_on_any_item_and_satisfies_no_gate() -> None:
    """Holds. The hold on an item for another target, contradicting, of strength 1 still
    conflicts with C2PA_CAPTURE; carried alone by strong supporting items for H:ai_generated or
    H:manipulated it gives no verdict."""
    from tests.test_board_verdict import ev, verdict

    hidden = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:authentic", "contradicts", kind="read", strength=1.0, origin="domain:a.com",
           family="firstseen", tags=[C.NEAR_LIMIT_HOLD]),
    )  # fmt: skip
    assert hidden.integrity == "CONFLICT"
    assert hidden.verdict == "UNVERIFIED"
    for target in ("H:ai_generated", "H:manipulated"):
        report = verdict(
            ev(1, target, strength=20.0, origin="domain:a.com", family="firstseen",
               tags=[C.NEAR_LIMIT_HOLD]),
            ev(2, target, kind="read", strength=10.0, origin="domain:b.com"),
        )  # fmt: skip
        assert report.verdict == "UNVERIFIED", target
        assert report.deciding_gates == []
