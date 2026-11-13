"""Tests for origins, independence and scoring (task M1-04), by acceptance criterion.

Scoring tests build boards directly (cited files are not read by the scorer); the
`board.py origins merge` tests run the CLI on a real run.
"""

import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from irr_common.board_gates import clear_gates_for_tests, register_origin
from irr_common.board_model import Board, Claim, Evidence, OriginMerge, Subject
from irr_common.board_rules import (
    DETECTOR_AGGREGATE_CAP,
    T,
    canonical_origins,
    score_targets,
)
from irr_common.board_store import BOARD_FILE, load_board
from irr_common.cli import ExitCode, run_main
from irr_common.envelope import InputRef, UntrustedText
from irr_common.hashing import sha256_file
from irr_common.origin import normalize_origin
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, record_fetched_text

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64
QUOTE = "the photo was taken on 1 March 2026"
TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"  # stands in for irr.intake/1: declared origin subject
LABEL = "ela"  # a computed and a detector item of family ela


@pytest.fixture(autouse=True)
def declared_origins() -> Iterator[None]:
    clear_gates_for_tests()
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


def item(
    number: int,
    *,
    target: str = "C1",
    direction: str = "supports",
    kind: str = "read",
    strength: float = 2.0,
    origin: str = "domain:a.com",
    family: str | None = None,
    schema: str | None = None,
) -> Evidence:
    """An evidence item as intake stores it; the cited file is never read by the scorer.

    A `computed` item cites an `irr.test/1` output named after its family (computed items group
    by cited file, ADR-0011); with `schema`, the item cites an output of that schema instead.
    """
    if family is None and kind in ("computed", "detector"):
        family = "ela"
    if schema is None and kind == "computed":
        schema = TEST_SCHEMA
    file = "pages/abc.txt"
    if schema is not None:
        file = f"out/{family}.json" if schema == TEST_SCHEMA else "intake/intake.json"
    return Evidence.model_validate(
        {
            "id": f"E{number}",
            "target": target,
            "direction": direction,
            "kind": kind,
            "strength": strength,
            "file": file,
            "file_sha256": SHA,
            "cited_schema": schema,
            "quote": QUOTE if kind == "read" else None,
            "origin": origin,
            "family": family,
            "why": "test item",
        }
    )


def merge(into: str, from_: str) -> OriginMerge:
    return OriginMerge.model_validate(
        {"into": into, "from": from_, "file": "pages/copy.txt", "file_sha256": SHA, "why": "copy"}
    )


def make_board(evidence: list[Evidence], merges: list[OriginMerge] | None = None) -> Board:
    return Board(
        mode="media",
        run_id=RUN_ID,
        revision=1,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X"),
        ),
        claims=[
            Claim(id="C1", kind="event", text="A flood in X."),
            Claim(id="C2", kind="other", text="Something else."),
        ],
        evidence=evidence,
        merges=merges or [],
    )


# --- AC1: copies from one origin count once (I3) -----------------------------------------------


def test_one_origin_one_family_counts_its_maximum_once() -> None:
    strengths = [3.0, 9.0, 4.0, 9.0, 2.0]
    board_ = make_board([item(i + 1, strength=s) for i, s in enumerate(strengths)])
    score = score_targets(board_)["C1"]
    assert len(score.groups) == 1
    group = score.groups[0]
    assert group.strength == 9.0
    assert group.evidence_ids == ["E1", "E2", "E3", "E4", "E5"]
    assert (group.target, group.direction, group.origin) == ("C1", "supports", "domain:a.com")
    assert group.family_or_kind == "read"
    assert math.isclose(group.contribution, math.log(9.0))
    assert math.isclose(score.score, math.log(9.0))


def test_evidence_ids_are_sorted_by_number() -> None:
    board_ = make_board([item(10), item(2), item(1)])
    assert score_targets(board_)["C1"].groups[0].evidence_ids == ["E1", "E2", "E10"]


def test_more_items_from_one_origin_never_raise_the_score() -> None:
    """I3: further items of an existing group do not increase its score beyond the maximum."""
    base = [item(1, strength=5.0)]
    before = score_targets(make_board(base))["C1"].score
    after = score_targets(make_board([*base, *(item(n, strength=5.0) for n in range(2, 9))]))
    assert math.isclose(after["C1"].score, before)


# --- AC2: independent origins add up ------------------------------------------------------------


def test_items_from_distinct_origins_form_one_group_each() -> None:
    strengths = [3.0, 9.0, 4.0, 9.0, 2.0]
    domains = ["a.com", "b.com", "c.com", "d.com", "e.com"]
    board_ = make_board(
        [
            item(i + 1, strength=s, origin=f"domain:{d}")
            for i, (s, d) in enumerate(zip(strengths, domains, strict=True))
        ]
    )
    score = score_targets(board_)["C1"]
    assert len(score.groups) == 5
    assert math.isclose(score.score, math.log(3 * 9 * 4 * 9 * 2))


def test_grouping_key_uses_family_for_computed_and_detector() -> None:
    board_ = make_board(
        [
            item(1, kind="computed", origin="subject", family="exif", strength=4.0),
            item(2, kind="computed", origin="subject", family="c2pa", strength=5.0),
            item(3, kind="computed", origin="subject", family="exif", strength=6.0),
            item(4, kind="detector", origin="subject", family="ela", strength=2.0),
            item(5, kind="detector", origin="subject", family="ela", strength=3.0),
        ]
    )
    groups = score_targets(board_)["C1"].groups
    assert [(g.family_or_kind, g.strength) for g in groups] == [
        ("c2pa", 5.0),
        ("ela", 3.0),
        ("exif", 6.0),
    ]


def test_items_of_any_kind_citing_a_subject_schema_are_one_group() -> None:
    """ADR-0011 decision 5: whatever kind, family or file, a schema with a declared origin is
    one group per target and direction."""
    board_ = make_board(
        [
            item(1, kind="computed", origin="subject", family="c2pa", schema=SUBJECT_SCHEMA),
            item(2, kind="read", origin="subject", schema=SUBJECT_SCHEMA, strength=9.0),
            item(3, kind="detector", origin="subject", family="ela", schema=SUBJECT_SCHEMA),
        ]
    )
    (group,) = score_targets(board_)["C1"].groups
    assert (group.family_or_kind, group.strength) == ("schema:irr.test/2", 9.0)


@pytest.mark.parametrize("kind", ["read", "observed", "inferred"])
def test_family_on_read_observed_inferred_items_does_not_split_a_group(kind: str) -> None:
    """Section 5 "family-or-kind": a family is defined for detector/computed items only; on
    other kinds the kind groups, so a free-form family cannot split one origin."""
    board_ = make_board(
        [item(n, kind=kind, family=f, strength=2.0) for n, f in enumerate("abc", start=1)]
    )
    groups = score_targets(board_)["C1"].groups
    assert len(groups) == 1
    assert groups[0].family_or_kind == kind


def test_targets_without_evidence_score_zero() -> None:
    scores = score_targets(make_board([]))
    assert list(scores) == ["C1", "C2", "H:authentic", "H:manipulated", "H:ai_generated"]
    assert all(s.score == 0.0 and s.groups == [] for s in scores.values())


def test_each_target_is_scored_on_its_own() -> None:
    board_ = make_board(
        [item(1, target="C1", strength=4.0), item(2, target="H:authentic", strength=3.0)]
    )
    scores = score_targets(board_)
    assert math.isclose(scores["C1"].score, math.log(4.0))
    assert math.isclose(scores["H:authentic"].score, math.log(3.0))
    assert scores["C2"].score == 0.0


def test_threshold_constants() -> None:
    assert math.log(10) == T
    assert math.log(5) == DETECTOR_AGGREGATE_CAP


# --- AC3: merges collapse origins, transitively ------------------------------------------------


def test_merged_origins_form_one_group() -> None:
    evidence = [
        item(1, origin="domain:a.com", strength=3.0),
        item(2, origin="domain:b.com", strength=7.0),
    ]
    assert len(score_targets(make_board(evidence))["C1"].groups) == 2
    merged = make_board(evidence, [merge("domain:a.com", "domain:b.com")])
    groups = score_targets(merged)["C1"].groups
    assert len(groups) == 1
    assert groups[0].origin == "domain:a.com"
    assert groups[0].strength == 7.0
    assert groups[0].evidence_ids == ["E1", "E2"]


def test_merges_are_transitive() -> None:
    evidence = [
        item(1, origin="domain:a.com", strength=3.0),
        item(2, origin="domain:b.com", strength=5.0),
        item(3, origin="domain:c.com", strength=4.0),
    ]
    merges = [merge("domain:a.com", "domain:b.com"), merge("domain:b.com", "domain:c.com")]
    groups = score_targets(make_board(evidence, merges))["C1"].groups
    assert len(groups) == 1
    assert math.isclose(groups[0].contribution, math.log(5.0))


def test_canonical_origin_is_the_smallest_member_whatever_the_direction() -> None:
    merges = [merge("domain:c.com", "domain:b.com"), merge("domain:b.com", "domain:a.com")]
    evidence = [item(1, origin="domain:c.com"), item(2, origin="agent", kind="observed")]
    canon = canonical_origins(make_board(evidence, merges))
    assert canon == {
        "agent": "agent",
        "domain:a.com": "domain:a.com",
        "domain:b.com": "domain:a.com",
        "domain:c.com": "domain:a.com",
    }


def test_a_merge_does_not_join_groups_of_different_families() -> None:
    """A merge only makes origins one origin; the family-or-kind still separates groups."""
    evidence = [
        item(1, origin="domain:a.com", kind="read", strength=3.0),
        item(2, origin="domain:b.com", kind="observed", strength=2.0),
    ]
    merged = make_board(evidence, [merge("domain:a.com", "domain:b.com")])
    assert [g.family_or_kind for g in score_targets(merged)["C1"].groups] == ["observed", "read"]


# --- AC4: supports and contradicts are grouped separately and subtract --------------------------


def test_supports_and_contradicts_subtract() -> None:
    board_ = make_board(
        [
            item(1, direction="supports", strength=9.0),
            item(2, direction="contradicts", strength=4.0),
        ]
    )
    score = score_targets(board_)["C1"]
    assert [(g.direction, g.evidence_ids) for g in score.groups] == [
        ("contradicts", ["E2"]),
        ("supports", ["E1"]),
    ]
    by_direction = {g.direction: g.contribution for g in score.groups}
    assert math.isclose(by_direction["supports"], math.log(9.0))
    assert math.isclose(by_direction["contradicts"], -math.log(4.0))
    assert math.isclose(score.score, math.log(9.0) - math.log(4.0))


def test_contradicting_evidence_alone_gives_a_negative_score() -> None:
    board_ = make_board(
        [
            item(n, direction="contradicts", strength=10.0, origin=f"domain:{d}.com")
            for n, d in ((1, "a"), (2, "b"))
        ]
    )
    assert math.isclose(score_targets(board_)["C1"].score, -2 * math.log(10.0))


# --- AC5: the detector aggregate cap ------------------------------------------------------------


def test_four_detector_groups_contribute_exactly_ln5() -> None:
    board_ = make_board(
        [
            item(n, kind="detector", family=f"ai-detector:d{n}", strength=3.0, origin="subject")
            for n in range(1, 5)
        ]
    )
    score = score_targets(board_)["C1"]
    assert len(score.groups) == 4
    assert math.isclose(math.fsum(g.contribution for g in score.groups), math.log(5))
    assert all(math.isclose(g.contribution, math.log(5) / 4) for g in score.groups)
    assert all(g.strength == 3.0 for g in score.groups)
    assert score.score == math.log(5)  # exact: the cap is applied in exact arithmetic


def test_detector_contributions_below_the_cap_are_not_scaled() -> None:
    board_ = make_board([item(1, kind="detector", family="ela", strength=3.0, origin="subject")])
    assert math.isclose(score_targets(board_)["C1"].score, math.log(3.0))


def test_detector_cap_scales_proportionally() -> None:
    board_ = make_board(
        [
            item(1, kind="detector", family="ela", strength=3.0, origin="subject"),
            item(2, kind="detector", family="noise", strength=2.0, origin="subject"),
            item(3, kind="detector", family="ai-detector:x", strength=3.0, origin="subject"),
        ]
    )
    groups = {g.family_or_kind: g.contribution for g in score_targets(board_)["C1"].groups}
    total = 2 * math.log(3.0) + math.log(2.0)
    assert math.isclose(groups["ela"], math.log(3.0) * math.log(5) / total)
    assert math.isclose(groups["noise"], math.log(2.0) * math.log(5) / total)


def test_detector_cap_applies_per_direction_and_spares_other_kinds() -> None:
    detectors = [
        item(
            n,
            kind="detector",
            family=f"ai-detector:d{n}",
            strength=3.0,
            origin="subject",
            direction=direction,
        )
        for n, direction in enumerate(["supports"] * 4 + ["contradicts"], start=1)
    ]
    computed = item(10, kind="computed", family="c2pa", strength=20.0, origin="subject")
    score = score_targets(make_board([*detectors, computed]))["C1"]
    by_direction: dict[str, float] = {}
    for group in score.groups:
        if group.kind == "detector":
            by_direction[group.direction] = (
                by_direction.get(group.direction, 0.0) + group.contribution
            )
    assert math.isclose(by_direction["supports"], math.log(5))
    assert math.isclose(by_direction["contradicts"], -math.log(3.0))  # below the cap
    expected = math.log(5) - math.log(3.0) + math.log(20.0)
    assert math.isclose(score.score, expected)


def test_detector_cap_is_per_target() -> None:
    evidence = [
        item(
            n,
            kind="detector",
            family=f"ai-detector:d{n}",
            strength=3.0,
            origin="subject",
            target=target,
        )
        for n, target in enumerate(["C1"] * 4 + ["C2"] * 4, start=1)
    ]
    scores = score_targets(make_board(evidence))
    assert math.isclose(scores["C1"].score, math.log(5))
    assert math.isclose(scores["C2"].score, math.log(5))


def test_computed_and_detector_items_of_one_family_are_one_group() -> None:
    """Section 5: one origin and family is one group whatever the kinds; a detector item below
    the group's other evidence adds nothing and is not detector output."""
    board_ = make_board(
        [
            item(1, kind="computed", family="ela", strength=20.0, origin="subject"),
            item(2, kind="detector", family="ela", strength=3.0, origin="subject"),
        ]
    )
    (group,) = score_targets(board_)["C1"].groups
    assert (group.kind, group.family_or_kind, group.strength) == ("computed", LABEL, 20.0)
    assert group.evidence_ids == ["E1", "E2"]
    assert math.isclose(group.contribution, math.log(20.0))
    assert group.detector_contribution == 0.0


def test_only_the_detector_excess_of_a_group_shares_the_detector_cap() -> None:
    """Section 4: a detector item stronger than the computed item of its group adds only its
    excess, and only that excess is scaled by the aggregate cap; the computed part is not."""
    detectors = [
        item(n, kind="detector", family=f"ai-detector:d{n}", strength=3.0, origin="subject")
        for n in range(1, 5)
    ]
    mixed = [
        item(5, kind="computed", family="ela", strength=2.0, origin="subject"),
        item(6, kind="detector", family="ela", strength=3.0, origin="subject"),
    ]
    score = score_targets(make_board([*detectors, *mixed]))["C1"]
    (group,) = [g for g in score.groups if g.family_or_kind == LABEL]
    assert (group.kind, group.strength) == ("detector", 3.0)
    raw_detector = 4 * math.log(3.0) + (math.log(3.0) - math.log(2.0))
    share = (math.log(3.0) - math.log(2.0)) * math.log(5) / raw_detector
    assert math.isclose(group.detector_contribution, share)
    assert math.isclose(group.contribution, math.log(2.0) + share)
    assert math.fsum(g.detector_contribution for g in score.groups) <= math.log(5)
    assert math.isclose(score.score, math.log(2.0) + math.log(5))


def test_a_tie_names_the_group_after_the_kind_that_carries_its_weight() -> None:
    """In a tie the weight is in the non-detector part, so the non-detector kind names the
    group (M1-05 counts computed/read groups by kind)."""
    board_ = make_board(
        [
            item(1, kind="computed", family="ela", strength=3.0, origin="subject"),
            item(2, kind="detector", family="ela", strength=3.0, origin="subject"),
        ]
    )
    (group,) = score_targets(board_)["C1"].groups
    assert group.kind == "computed"
    assert group.detector_contribution == 0.0  # nothing above the computed item
    assert math.isclose(group.contribution, math.log(3.0))


@pytest.mark.parametrize(
    "extra",
    [
        {"kind": "detector", "family": "ela"},  # joins nothing: same family as the computed item
        {"kind": "detector", "family": "ai-detector:d1"},  # joins an existing detector group
        {"kind": "computed", "family": "read"},  # a family spelled like a kind
    ],
)
def test_adding_detector_output_never_weakens_a_contradiction(extra: dict[str, Any]) -> None:
    """Reviewer finding (I3): a detector item added next to a computed or read contradiction
    must not pull that contradiction under the detector cap and so raise the score."""
    detectors = [
        item(
            n,
            kind="detector",
            family=f"ai-detector:d{n}",
            strength=3.0,
            origin="subject",
            direction="contradicts",
        )
        for n in range(1, 5)
    ]
    others = [
        item(
            5,
            kind="computed",
            family="ela",
            strength=3.0,
            origin="subject",
            direction="contradicts",
        ),
        item(6, kind="read", strength=3.0, origin="subject", direction="contradicts"),
    ]
    before = score_targets(make_board([*detectors, *others]))["C1"].score
    added = item(7, strength=3.0, origin="subject", direction="contradicts", **extra)
    after = score_targets(make_board([*detectors, *others, added]))["C1"].score
    assert after <= before
    assert math.isclose(before, -(math.log(5) + 2 * math.log(3.0)))


# --- AC6: independent of insertion order (I4) ---------------------------------------------------

ORIGINS = ["subject", "agent", "domain:a.com", "domain:b.com", "domain:c.com", "service:x"]
KINDS = ["computed", "read", "observed", "inferred", "detector"]
CAPS = {"computed": 20.0, "read": 10.0, "observed": 3.0, "inferred": 2.0, "detector": 3.0}

evidence_rows = st.lists(
    st.tuples(
        st.sampled_from(["C1", "C2", "H:authentic", "H:ai_generated"]),
        st.sampled_from(["supports", "contradicts"]),
        st.sampled_from(KINDS),
        st.floats(min_value=1.0, max_value=20.0, allow_nan=False),
        st.sampled_from(ORIGINS),
        st.sampled_from(["ela", "noise", "ai-detector:x", "match"]),
    ),
    max_size=14,
)
merge_rows = st.lists(
    st.tuples(st.sampled_from(ORIGINS), st.sampled_from(ORIGINS)).filter(lambda p: p[0] != p[1]),
    max_size=5,
)


def build_items(rows: list[tuple[str, str, str, float, str, str]]) -> list[Evidence]:
    items: list[Evidence] = []
    for number, (target, direction, kind, strength, origin, family) in enumerate(rows, start=1):
        if family.startswith("ai-detector:") and kind != "detector":
            family = "ela"
        items.append(
            item(
                number,
                target=target,
                direction=direction,
                kind=kind,
                strength=min(strength, CAPS[kind]),
                origin=origin,
                family=family,
            )
        )
    return items


def dump(board_: Board) -> dict[str, Any]:
    return {
        "scores": {k: v.model_dump(mode="json") for k, v in score_targets(board_).items()},
        "origins": canonical_origins(board_),
    }


@pytest.mark.slow
@settings(max_examples=200, deadline=None)
@given(rows=evidence_rows, merge_pairs=merge_rows, data=st.data())
def test_scores_are_independent_of_insertion_order(
    rows: list[tuple[str, str, str, float, str, str]],
    merge_pairs: list[tuple[str, str]],
    data: st.DataObject,
) -> None:
    items = build_items(rows)
    merges = [merge(a, b) for a, b in merge_pairs]
    reference = dump(make_board(items, merges))
    shuffled_items = data.draw(st.permutations(items))
    shuffled_merges = data.draw(st.permutations(merges))
    # The direction of each merge (into/from) does not matter either.
    flipped = [merge(m.from_, m.into) if data.draw(st.booleans()) else m for m in shuffled_merges]
    assert dump(make_board(list(shuffled_items), flipped)) == reference
    assert json.dumps(reference, sort_keys=True) == json.dumps(
        dump(make_board(list(shuffled_items), flipped)), sort_keys=True
    )


@settings(max_examples=100, deadline=None)
@given(rows=evidence_rows)
def test_adding_items_from_a_grouped_origin_respects_the_group_maximum(
    rows: list[tuple[str, str, str, float, str, str]],
) -> None:
    """I3 as a property: a copy of an existing item (same target, direction, origin, family,
    kind) with any strength up to the group's maximum leaves every score unchanged."""
    items = build_items(rows)
    if not items:
        return
    reference = {k: v.score for k, v in score_targets(make_board(items)).items()}
    first = items[0]
    copy = first.model_copy(update={"id": f"E{len(items) + 1}", "strength": 1.0})
    after = {k: v.score for k, v in score_targets(make_board([*items, copy])).items()}
    assert after == reference


# --- AC7: board.py origins merge ----------------------------------------------------------------


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    """Run board.py through run_main, as the script entry point does; return code, out, err."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A run with a board (claim C1), pages from three domains and a page showing a copy."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    code, out, err = cli(
        [
            "init",
            "--run",
            str(tmp_path / "irr-runs"),
            "--subject",
            str(subject),
            "--context",
            "Flood in X on 1 March 2026",
        ],
        capsys,
    )
    assert code == 0, err
    run_line = next(line for line in out.splitlines() if line.startswith("run: "))
    run = RunDir.open(Path(run_line.removeprefix("run: ")))
    code, _, err = cli(
        ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood in X."],
        capsys,
    )
    assert code == 0, err
    # Fetch items that redirected across sites: the objects an origin merge cites (ADR-0015).
    # Each requested domain redirects to one other site only, so none is a hub (B-091).
    for into, from_ in (("a", "b"), ("b", "c"), ("c", "a")):
        record_fetch(
            run,
            f"https://{into}.com/story",
            f"{from_}.com serves the {into}.com story\n",
            rel=f"pages/{from_}-to-{into}.txt",
            requested_url=f"https://{from_}.com/story",
            fetch_rel=f"fetch/{''.join(sorted(into + from_))}.json",
        )
    return run


def link_file(into: str, from_: str) -> str:
    """The fetch output whose item links the two `domain:` origins (see the fixture)."""
    a, b = sorted(normalize_origin(o).removeprefix("domain:").split(".")[0] for o in (into, from_))
    return f"fetch/{a}{b}.json"


def add_read(run: RunDir, origin: str, strength: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = cli(
        [
            "evidence",
            "add",
            "--run",
            str(run.path),
            "--target",
            "C1",
            "--direction",
            "supports",
            "--kind",
            "read",
            "--strength",
            strength,
            "--file",
            record_fetched_text(
                run, f"https://{origin.removeprefix('domain:')}/story", f"Residents said {QUOTE}.\n"
            ),
            "--quote",
            QUOTE,
            "--origin",
            origin,
            "--why",
            "The page dates the photo.",
        ],
        capsys,
    )
    assert code == 0, err


def merge_cli(
    run: RunDir,
    into: str,
    from_: str,
    capsys: pytest.CaptureFixture[str],
    *,
    file: str | None = None,
    pointer: str = "/result/items/0",
    why: str = "b.com copies the a.com article verbatim",
) -> tuple[int, str, str]:
    if file is None:
        file = link_file(into, from_)
    return cli(
        [
            "origins",
            "merge",
            "--run",
            str(run.path),
            "--into",
            into,
            "--from",
            from_,
            "--file",
            file,
            "--pointer",
            pointer,
            "--why",
            why,
        ],
        capsys,
    )


def test_origins_merge_records_the_merge_and_collapses_groups(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    add_read(run, "domain:a.com", "4", capsys)
    add_read(run, "domain:b.com", "6", capsys)
    assert len(score_targets(load_board(run))["C1"].groups) == 2

    code, out, err = merge_cli(run, "domain:https://www.a.com/story", "domain:B.com", capsys)
    assert code == 0, err
    saved = load_board(run)
    assert saved.revision == 5
    (stored,) = saved.merges
    assert (stored.into, stored.from_, stored.file) == (
        "domain:a.com",
        "domain:b.com",
        "fetch/ab.json",
    )
    assert stored.pointer == "/result/items/0"
    assert stored.file_sha256 == sha256_file(run.path / "fetch" / "ab.json")
    assert "domain:b.com copies domain:a.com" in out
    assert out.rstrip().endswith(f"-> {(run.path / BOARD_FILE).as_posix()}")

    (group,) = score_targets(saved)["C1"].groups
    assert group.origin == "domain:a.com"
    assert math.isclose(group.contribution, math.log(6.0))

    code, out, _ = cli(["show", "--run", str(run.path)], capsys)
    assert code == 0
    assert "origin merges: 1" in out
    assert "domain:b.com copies domain:a.com" in out


def test_origins_merge_is_transitive_through_the_cli(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    for origin, strength in (("domain:a.com", "3"), ("domain:b.com", "5"), ("domain:c.com", "4")):
        add_read(run, origin, strength, capsys)
    assert merge_cli(run, "domain:a.com", "domain:b.com", capsys)[0] == 0
    assert merge_cli(run, "domain:b.com", "domain:c.com", capsys)[0] == 0
    (group,) = score_targets(load_board(run))["C1"].groups
    assert group.evidence_ids == ["E1", "E2", "E3"]


@pytest.mark.parametrize(
    ("into", "from_", "file", "message"),
    [
        ("domain:a.com", "domain:b.com", "pages/missing.txt", "missing"),
        ("domain:a.com", "domain:b.com", "../outside.txt", "outside"),
        ("domain:a.com", "domain:b.com", BOARD_FILE, "cannot be cited"),
        ("domain:a.com", "domain:www.a.com", "fetch/ab.json", "itself"),
        ("domain:a.com", "a.com", "fetch/ab.json", "invalid origin"),
    ],
)
def test_origins_merge_rejects_invalid_input(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    into: str,
    from_: str,
    file: str,
    message: str,
) -> None:
    (run.path.parent / "outside.txt").write_text("outside the run\n", encoding="utf-8")
    before = (run.path / BOARD_FILE).read_bytes()
    code, _, err = merge_cli(run, into, from_, capsys, file=file)
    assert code == ExitCode.BAD_INPUT
    assert message in err
    assert (run.path / BOARD_FILE).read_bytes() == before


@pytest.mark.parametrize(
    ("into", "from_"),
    [
        ("domain:a.com", "domain:b.com"),  # the same merge again
        ("domain:b.com", "domain:a.com"),  # the same merge, other direction
        ("domain:c.com", "domain:a.com"),  # implied by a <- b, b <- c
    ],
)
def test_origins_merge_refuses_a_merge_that_already_holds(
    run: RunDir, capsys: pytest.CaptureFixture[str], into: str, from_: str
) -> None:
    assert merge_cli(run, "domain:a.com", "domain:b.com", capsys)[0] == 0
    assert merge_cli(run, "domain:b.com", "domain:c.com", capsys)[0] == 0
    before = (run.path / BOARD_FILE).read_bytes()
    code, _, err = merge_cli(run, into, from_, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "already" in err
    assert (run.path / BOARD_FILE).read_bytes() == before


@pytest.mark.parametrize("why", ["   ", "x" * 501])
def test_origins_merge_rejects_an_invalid_why(
    run: RunDir, capsys: pytest.CaptureFixture[str], why: str
) -> None:
    code, _, _ = merge_cli(run, "domain:a.com", "domain:b.com", capsys, why=why)
    assert code == ExitCode.BAD_INPUT
    assert load_board(run).merges == []


def test_origins_merge_refuses_a_symlinked_file(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    link = run.path / "pages" / "link.txt"
    try:
        link.symlink_to(run.path / "fetch" / "ab.json")
    except OSError:
        pytest.skip("symlinks are not available")
    code, _, err = merge_cli(run, "domain:a.com", "domain:b.com", capsys, file="pages/link.txt")
    assert code == ExitCode.BAD_INPUT
    assert "symlink" in err


@pytest.mark.slow
@settings(max_examples=200, deadline=None)
@given(rows=evidence_rows, merge_pairs=merge_rows, extra=evidence_rows.filter(len))
def test_adding_an_item_moves_the_score_only_in_its_direction(
    rows: list[tuple[str, str, str, float, str, str]],
    merge_pairs: list[tuple[str, str]],
    extra: list[tuple[str, str, str, float, str, str]],
) -> None:
    """I3 and section 6 as a property: with the merges fixed, adding a supporting item never
    lowers any score and adding a contradicting item never raises one."""
    items = build_items(rows)
    merges = [merge(a, b) for a, b in merge_pairs]
    (new,) = build_items(extra[:1])
    new = new.model_copy(update={"id": f"E{len(items) + 1}"})
    before = score_targets(make_board(items, merges))
    after = score_targets(make_board([*items, new], merges))
    for target, score in after.items():
        delta = score.score - before[target].score
        if target != new.target:
            assert delta == 0.0
        elif new.direction == "supports":
            assert delta >= 0.0
        else:
            assert delta <= 0.0
