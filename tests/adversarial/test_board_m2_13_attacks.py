"""Adversarial tests for task M2-13: what reaches the intake gates from `c2pa_read._summarise`
(EVIDENCE-RULES section 7, ADR-0013, `irr_common/gates/intake.py`).

M2-13 stops counting, in `dropped`, a delta without failures of an ingredient that names no
manifest, and lets `ACTION_RE` accept capitals. The rule under attack: no C2PA tag from a
summary intake cut or partly refused (`truncated`, `dropped`); a failing delta of a manifest-less
ingredient, or a delta of an ingredient that names a manifest missing from the store, stays in
`dropped` (task acceptance criteria 4 and 5). Each docstring names the rule. A failing test is
an attack the rules forbid but the code allows. Tests marked "Holds." document attacks that were
tried and failed.

Stores are crafted as raw SDK JSON and summarised by `_summarise` (the `summarised` builder of
`tests/test_gates_intake.py`), then evaluated by the `irr.intake/1` predicate.
"""

from typing import Any

import pytest
from irr_common.board_gates import GateTag
from irr_common.board_store import save_board
from irr_common.rundir import RunDir

from tests.test_gates_intake import (
    AI,
    CAPTURE,
    PLAIN_COMPONENT,
    PLAIN_URI,
    RUN_ID,
    SUBJECT_BYTES,
    plain_delta,
    record,
    summarised,
    table_board,
    tags,
)

C = GateTag
NONE: frozenset[GateTag] = frozenset()
# A refused or cut value keeps every C2PA tag away; the trusted AI declaration it cannot hide is
# META_AI (ADR-0017 section 5, M3-11).
AI_DECLARED_ONLY = frozenset({GateTag.META_AI})
FAILURE = {"code": "assertion.dataHash.mismatch", "url": "self#jumbf=/c2pa/x"}


@pytest.fixture(scope="module")
def table_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    path = tmp_path_factory.mktemp("m2-13") / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.png").write_bytes(SUBJECT_BYTES)
    save_board(run, table_board(), expected_revision=0)
    return run


# --- Broken -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "deltas",
    [
        {"failure": FAILURE},  # one failure as an object, not a list
        {"failure": "assertion.dataHash.mismatch"},  # a failure as text
        [{"failure": [FAILURE]}],  # validationDeltas not an object
        "failure: assertion.dataHash.mismatch",
    ],
    ids=["failure-object", "failure-text", "deltas-list", "deltas-text"],
)
def test_a_malformed_failure_of_a_plain_component_delta_is_refused_not_clean(
    table_run: RunDir, deltas: Any
) -> None:
    """Section 7: no C2PA tag from a summary intake partly refused (`dropped`); M2-13 AC4: a
    failing delta of an ingredient that names no manifest stays in `dropped`.

    `_status_lists` reads a `failure` (or `validationDeltas`) that is not a list (an object) as
    no failure at all, without counting the refused value. Before M2-13 the delta still counted
    in `dropped` because no ingredient took it; now it is a "clean" plain-file delta, so a
    `Trusted` AI store whose plain component carries a failure in that shape gets `C2PA_AI`.
    """
    delta = {"ingredientAssertionURI": PLAIN_URI, "validationDeltas": deltas}
    store_ = summarised(ingredients=[PLAIN_COMPONENT], deltas=[delta])
    assert store_["dropped"] >= 1, "a refused failure value of a delta is not counted"
    assert tags(table_run, record(store_)) == AI_DECLARED_ONLY


@pytest.mark.parametrize(("dst", "tag"), [(AI, C.C2PA_AI), (CAPTURE, C.C2PA_CAPTURE)])
def test_a_plain_sibling_with_the_same_label_hides_the_delta_of_a_missing_manifest(
    table_run: RunDir, dst: str, tag: GateTag
) -> None:
    """Section 7 / ADR-0013: a hidden part of the store gives no C2PA tag; M2-13 AC5: a delta of
    an ingredient that names a manifest missing from the store stays in `dropped`.

    The delta key is (parent label, ingredient label). A plain ingredient (no
    `active_manifest`) with the same label as an ingredient naming a manifest the store does not
    hold puts that key into `plain_keys`, so the missing manifest's clean delta is no longer
    counted. Alone, the missing-manifest ingredient's delta gives `dropped == 1` (the M2-13
    test `missing-manifest`); with the lookalike sibling it gives 0 and the store gets `tag`,
    although the missing manifest may hold an AI source type or a failure.
    """
    missing = {
        "relationship": "componentOf",
        "label": "c2pa.ingredient.v3",
        "active_manifest": "urn:c2pa:missing",
    }
    alone = summarised([("c2pa.created", dst)], ingredients=[missing], deltas=[plain_delta()])
    assert alone["dropped"] == 1  # the baseline the code already enforces
    store_ = summarised(
        [("c2pa.created", dst)], ingredients=[missing, PLAIN_COMPONENT], deltas=[plain_delta()]
    )
    assert store_["dropped"] >= 1, "the missing manifest's delta is hidden by a plain sibling"
    assert tag not in tags(table_run, record(store_))


# --- Holds --------------------------------------------------------------------------------------


def test_holds_a_failing_and_a_clean_delta_merged_under_one_key_stay_dropped(
    table_run: RunDir,
) -> None:
    """Holds. Two deltas with the same URI merge in `_deltas`; one failure makes the merged
    delta failing, so it stays in `dropped` whichever comes first."""
    for order in ([plain_delta(), plain_delta("x.y")], [plain_delta("x.y"), plain_delta()]):
        store_ = summarised(ingredients=[PLAIN_COMPONENT], deltas=order)
        assert store_["dropped"] == 1
        assert tags(table_run, record(store_)) == AI_DECLARED_ONLY


def test_holds_duplicate_plain_labels_with_a_failing_delta_stay_dropped(
    table_run: RunDir,
) -> None:
    """Holds. Two plain ingredients under one label share one delta; a failure in it keeps it
    dropped."""
    store_ = summarised(
        ingredients=[PLAIN_COMPONENT, {**PLAIN_COMPONENT, "relationship": "inputTo"}],
        deltas=[plain_delta("assertion.dataHash.mismatch")],
    )
    assert store_["dropped"] == 1
    assert tags(table_run, record(store_)) == AI_DECLARED_ONLY


@pytest.mark.parametrize("bad", ["bad label!", 7, ""])
def test_holds_a_plain_ingredient_with_an_unreadable_manifest_label_stays_dropped(
    table_run: RunDir, bad: object
) -> None:
    """Holds. An `active_manifest` that is not a readable label is refused (counted) and keeps
    the ingredient out of `plain_keys`."""
    ingredient = {**PLAIN_COMPONENT, "active_manifest": bad}
    store_ = summarised(ingredients=[ingredient], deltas=[plain_delta()])
    assert store_["dropped"] >= 1
    assert tags(table_run, record(store_)) == AI_DECLARED_ONLY


@pytest.mark.parametrize(
    "name", ["C2PA.created", "c2pa.CREATED", "C2pa.Created", "c2pa.created.", "c2pa.created_"]
)
@pytest.mark.parametrize("dst", [AI, CAPTURE])
def test_holds_a_capitalised_lookalike_of_created_gives_no_tag(
    table_run: RunDir, name: str, dst: str
) -> None:
    """Holds. AC7: capitals carry no meaning; a lookalike of `c2pa.created` creates nothing, so
    neither `C2PA_AI`, `C2PA_CAPTURE` nor `META_AI` follows. With an AI type it is an action
    other than `c2pa.created`, which ADR-0017 section 4 calls a generative edit."""
    store_ = summarised([(name, dst)])
    assert store_["dropped"] == 0
    expected = frozenset({C.C2PA_AI_EDIT}) if dst == AI else NONE
    assert tags(table_run, record(store_)) == expected


@pytest.mark.parametrize("name", ["C2PA.created", "c2pa.Edited", "C2PA.PLACED"])
def test_holds_an_ai_source_type_on_a_capitalised_action_still_blocks_capture(
    table_run: RunDir, name: str
) -> None:
    """Holds. Section 7: no AI-involved source type in any action of any manifest; the check
    reads source types, not action names, so a capitalised action cannot carry one past it."""
    store_ = summarised([("c2pa.created", CAPTURE), (name, AI)])
    assert store_["dropped"] == 0
    assert C.C2PA_CAPTURE not in tags(table_run, record(store_))
