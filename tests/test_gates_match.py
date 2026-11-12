"""Tests for the `irr.match/1` predicate: `NEAR_DUP` (task M3-06, ADR-0016 section 3)."""

from typing import Any

import pytest
from irr_common.board_gates import GateTag, registered_schemas
from irr_common.rundir import RunDir

from tests.gate_records import RUN_ID, SUBJECT, evaluate, make_run

SCHEMA = "irr.match/1"
C = GateTag


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("match") / RUN_ID)


def candidate(cls: str, **fields: Any) -> dict[str, Any]:
    return {
        "id": "M1", "image": {"path": "pages/images/a.jpg", "sha256": "a" * 64},
        "fetch": {"path": "pages/fetch.json", "sha256": "b" * 64}, "candidate": None,
        "page_url": "https://a-site.com/p", "image_url": "https://a-site.com/a.jpg",
        "class": cls, "keyframe": None, "phash_distance": 2, "dhash_distance": 3,
        "alignment": None, "local_difference": None, "flat": False, **fields,
    }  # fmt: skip


def record(*candidates: dict[str, Any]) -> dict[str, Any]:
    return {"subject": SUBJECT.model_dump(), "candidates": list(candidates), "thresholds": {},
            "tools": {}}  # fmt: skip


def test_the_match_schema_has_a_predicate() -> None:
    assert SCHEMA in registered_schemas()


@pytest.mark.parametrize(
    ("cls", "expected"),
    [
        ("identical", {C.NEAR_DUP}),
        ("recompressed", {C.NEAR_DUP}),
        ("resized", {C.NEAR_DUP}),
        ("crop", {C.NEAR_DUP}),
        ("near_duplicate", {C.NEAR_DUP}),
        ("edited", set()),
        ("different", set()),
        ("undecodable", set()),
    ],
)
def test_near_dup_follows_the_class(run: RunDir, cls: str, expected: set[GateTag]) -> None:
    found = evaluate(run, SCHEMA, record(candidate(cls)), pointer="/result/candidates/0")
    assert found.warnings == ()
    assert found.tags == expected


@pytest.mark.parametrize(
    "pointer",
    [None, "/result", "/result/candidates", "/result/candidates/0/class", "/result/subject"],
)
def test_other_pointers_give_no_tags_and_no_warning(run: RunDir, pointer: str | None) -> None:
    found = evaluate(run, SCHEMA, record(candidate("identical")), pointer=pointer)
    assert (found.tags, found.warnings) == (frozenset(), ())


def test_a_malformed_candidate_is_a_predicate_error(run: RunDir) -> None:
    bad = candidate("identical")
    del bad["image"]
    found = evaluate(run, SCHEMA, record(bad), pointer="/result/candidates/0")
    assert found.tags == frozenset()
    assert found.warnings
    assert "raised ValidationError" in found.warnings[0]


def test_a_match_record_never_gives_local_edit(run: RunDir) -> None:
    found = evaluate(run, SCHEMA, record(candidate("edited")), pointer="/result/candidates/0")
    assert C.LOCAL_EDIT not in found.tags


# --- M4-14: a row near a limit gives no tag (B-106, ADR-0023 section 4.3 as amended) ---------


@pytest.mark.parametrize("cls", ["recompressed", "resized", "crop"])
def test_a_flagged_row_gives_no_near_dup(run: RunDir, cls: str) -> None:
    found = evaluate(
        run, SCHEMA, record(candidate(cls, near_threshold=True)), pointer="/result/candidates/0"
    )
    assert found.warnings == ()
    assert found.tags == frozenset()


def test_an_unflagged_row_still_gives_near_dup(run: RunDir) -> None:
    found = evaluate(
        run, SCHEMA, record(candidate("crop", near_threshold=False)), pointer="/result/candidates/0"
    )
    assert found.tags == {C.NEAR_DUP}
