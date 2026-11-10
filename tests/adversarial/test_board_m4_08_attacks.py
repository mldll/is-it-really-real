"""Adversarial tests for task M4-08 (ADR-0022; EVIDENCE-RULES section 7, "Intake tags").

Each test is an attack on the `irr.intake/1` predicate and the C2PA reader after ADR-0022: the
retired `minorHumanEdits` leaves `capture_compatible`, `compositeSynthetic` joins `ai_involved`
(a generative edit, never `C2PA_AI`), the informational `known_other` set, the refusal of an
action template whose `action` is not a string (B-153), and the record's
`tools.source_types_sha256` that must equal the installed table's hash.

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` is a successful attack outside the task's scope (its reason says
why and names the question for the maintainer); every other test is an attack that failed
("holds").

Raw stores are summarised by the reader (`c2pa_read._summarise`, through `raw` of the M3-11
attacks) and the record is evaluated as `check` does (`evaluate_gate_bytes`).
"""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest
from irr_common import c2pa_read, c2pa_trust
from irr_common.board_gates import GateTag
from irr_common.board_store import save_board
from irr_common.gates import intake as gate
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_11_attacks import raw
from tests.test_gates_intake import (
    AI,
    CAPTURE,
    COMPOSITE,
    RUN_ID,
    ST,
    SUBJECT_BYTES,
    TIME_CLAIM,
    WHEN_INSIDE,
    act,
    capture_store,
    evaluate,
    manifest,
    record,
    result,
    store,
    table_board,
    tags,
)

C = GateTag
NONE: frozenset[GateTag] = frozenset()
SYNTHETIC = ST + "compositeSynthetic"
MINOR = ST + "minorHumanEdits"
HUMAN = ST + "humanEdits"
COMPOSITE_ANY = ST + "composite"
COMPOSITE_CAPTURE = ST + "compositeCapture"
TARGETS = ("H:authentic", "H:ai_generated", "H:manipulated", TIME_CLAIM)
CREATED_CAPTURE = {"action": "c2pa.created", "digitalSourceType": CAPTURE, "when": WHEN_INSIDE}


@pytest.fixture(scope="module")
def table_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    path = tmp_path_factory.mktemp("m4-08") / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.png").write_bytes(SUBJECT_BYTES)
    save_board(run, table_board(), expected_revision=0)
    return run


def all_tags(run: RunDir, found: dict[str, Any]) -> set[GateTag]:
    """The union of the tags of `found` over the hypothesis targets and the time claim."""
    return {tag for target in TARGETS for tag in tags(run, record(found), target)}


# --- Broken -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "templates",
    [
        {"action": "*", "digitalSourceType": MINOR},
        {"action": "c2pa.edited", "digitalSourceType": SYNTHETIC},
        {"action": 7, "digitalSourceType": AI},
        "c2pa.edited " + HUMAN,
    ],
    ids=["object-minor-human-edits", "object-composite-synthetic", "object-bad-action", "text"],
)
def test_a_templates_field_that_is_not_an_array_does_not_leave_the_capture(
    table_run: RunDir, templates: object
) -> None:
    """EVIDENCE-RULES section 7, "Intake tags": `C2PA_CAPTURE` needs every source type of the
    store ("any action or template of any manifest") capture-compatible, and "no C2PA tag from
    a summary intake cut or partly refused (`truncated`, `dropped`)"; ADR-0022 section 3 (B-153):
    a malformed signed template field "should withhold tags, not create them".

    `_actions` reads `_list(data.get("templates"))`: a `templates` value that is an object (one
    template not wrapped in an array) or text is silently treated as no templates. Its source
    type (`minorHumanEdits`, `compositeSynthetic`, an AI type) never reaches `source_types`,
    nothing counts in `dropped`, and the trusted capture keeps `C2PA_CAPTURE` (an `AUTHENTIC`
    gate) beside a retired or composite term the store declares. The refusal M4-08 added for a
    template whose `action` is not a string does not cover the container. Raw store only: the
    C2PA SDK 0.91 refuses to sign or decode an object here ("invalid type: map, expected a
    sequence"), as it refuses the non-string `action` B-153 guards against.
    """
    data = {"templates": templates, "actions": [CREATED_CAPTURE, {"action": "c2pa.edited"}]}
    found = raw(data)
    assert C.C2PA_CAPTURE not in all_tags(table_run, found)


# --- Out of scope (strict xfail) ----------------------------------------------------------------


@pytest.mark.parametrize(
    "hidden",
    [
        {"actions": {"action": "c2pa.edited", "digitalSourceType": MINOR}},
        {"actions": {"action": "c2pa.edited", "digitalSourceType": SYNTHETIC}},
    ],
    ids=["actions-object-minor", "actions-object-synthetic"],
)
def test_an_actions_field_that_is_not_an_array_does_not_leave_the_capture(
    table_run: RunDir, hidden: dict[str, Any]
) -> None:
    """EVIDENCE-RULES section 7: every source type of any action must be capture-compatible,
    and a partly refused summary gives no C2PA tag. A second actions assertion of the active
    manifest whose `actions` is an object was skipped by `_list` and counted nowhere, so the
    capture of the first assertion survived a retired or composite edit (raw store only).
    Fixed in M4-08: a present `actions` or `templates` that is not an array counts in
    `dropped`."""
    store_ = {
        "active_manifest": "urn:c2pa:active",
        "manifests": {
            "urn:c2pa:active": {
                "assertions": [
                    {"label": "c2pa.actions.v2", "data": {"actions": [CREATED_CAPTURE]}},
                    {"label": "c2pa.actions.v2__1", "data": hidden},
                ],
            }
        },
        "validation_results": {"activeManifest": {"failure": []}, "ingredientDeltas": []},
    }
    common = {"sdk_version": "0.91.0", "trust_list_sha256": gate.installed_trust_sha256()}
    summary = c2pa_read._summarise(store_, "Trusted", True, None, c2pa_read._Cuts(), common)
    assert C.C2PA_CAPTURE not in all_tags(table_run, summary.model_dump(mode="json"))


def duplicate_templates(first: str, second: str) -> dict[str, Any]:
    """A trusted capture whose untyped `c2pa.edited` is named by two templates, `first` and
    `second` in this order (the C2PA SDK 0.91 signs this assertion; the store is `Trusted`)."""
    return {
        "templates": [
            {"action": "c2pa.edited", "digitalSourceType": first},
            {"action": "c2pa.edited", "digitalSourceType": second},
        ],
        "actions": [CREATED_CAPTURE, {"action": "c2pa.edited"}],
    }


@pytest.mark.parametrize("dst", [AI, SYNTHETIC, COMPOSITE])
def test_conflicting_templates_give_the_same_tags_in_either_order(
    table_run: RunDir, dst: str
) -> None:
    """EVIDENCE-RULES section 7 (B-158): two signed templates name `c2pa.edited`, one with a
    generative type and one with `digitalCapture` (c2pa 0.91 signs this; the store reads
    `Trusted`). Before B-158 the first template won: generative first gave `C2PA_AI_EDIT`,
    capture first gave no tag. Templates that give one name different types now conflict:
    the name gets no default and the summary counts the conflict in `dropped`, so neither
    order gives a C2PA tag."""
    generative_first = raw(duplicate_templates(dst, CAPTURE))
    capture_first = raw(duplicate_templates(CAPTURE, dst))
    assert generative_first["dropped"] == capture_first["dropped"] == 1
    assert all_tags(table_run, generative_first) == all_tags(table_run, capture_first) == set()


@pytest.mark.parametrize("name", ["c2pa.edited", "*"])
def test_conflicting_star_or_named_templates_set_no_default(table_run: RunDir, name: str) -> None:
    data = {
        "templates": [
            {"action": name, "digitalSourceType": AI},
            {"action": name, "digitalSourceType": CAPTURE},
        ],
        "actions": [{"action": "c2pa.created"}, {"action": "c2pa.edited"}],
    }
    found = raw(data)
    assert found["dropped"] == 1
    assert [a["digital_source_type"] for a in found["active"]["actions"]] == [None, None]
    assert all_tags(table_run, found) == set()


def test_repeated_templates_with_one_type_still_set_the_default(table_run: RunDir) -> None:
    """Holds: the same name with the same type twice is no conflict."""
    template = {"action": "*", "digitalSourceType": AI}
    found = raw({"templates": [template, template], "actions": [{"action": "c2pa.created"}]})
    assert found["dropped"] == 0
    assert all_tags(table_run, found) == {C.C2PA_AI}


def component_capture(component: dict[str, Any]) -> dict[str, Any]:
    """A raw `Trusted` capture whose `componentOf` ingredient carries the manifest
    `component` (its assertions as given), summarised by intake."""
    store_ = {
        "active_manifest": "urn:c2pa:active",
        "manifests": {
            "urn:c2pa:active": {
                "assertions": [
                    {"label": "c2pa.actions.v2", "data": {"actions": [CREATED_CAPTURE]}}
                ],
                "ingredients": [
                    {
                        "relationship": "componentOf",
                        "active_manifest": "urn:c2pa:part",
                        "label": "c2pa.ingredient.v3",
                    }
                ],
            },
            "urn:c2pa:part": component,
        },
        "validation_results": {"activeManifest": {"failure": []}, "ingredientDeltas": []},
    }
    common = {"sdk_version": "0.91.0", "trust_list_sha256": gate.installed_trust_sha256()}
    found = c2pa_read._summarise(store_, "Trusted", True, None, c2pa_read._Cuts(), common)
    return found.model_dump(mode="json")


HIDDEN_EDIT = {"actions": [{"action": "c2pa.edited", "digitalSourceType": MINOR}]}


def test_a_readable_component_with_a_retired_term_blocks_the_capture(table_run: RunDir) -> None:
    """The control for the next test: the same component, readable, blocks `C2PA_CAPTURE`."""
    found = component_capture({"assertions": [{"label": "c2pa.actions.v2", "data": HIDDEN_EDIT}]})
    assert found["dropped"] == 0
    assert MINOR in found["source_types"]
    assert all_tags(table_run, found) == set()


@pytest.mark.parametrize(
    "component",
    [
        {"assertions": {"label": "c2pa.actions.v2", "data": HIDDEN_EDIT}},
        {"assertions": [{"label": 5, "data": HIDDEN_EDIT}]},
        {"assertions": [{"data": HIDDEN_EDIT}]},
        {"assertions": ["c2pa.actions.v2"]},
    ],
    ids=["assertions-object", "label-int", "label-missing", "assertion-text"],
)
def test_unreadable_assertions_do_not_leave_the_capture(
    table_run: RunDir, component: dict[str, Any]
) -> None:
    """EVIDENCE-RULES section 7 (M4-08 audit, extended): an `assertions` value that is not an
    array, or an assertion that is not an object or has no string label, was skipped without
    `dropped`, hiding the source types a component declared beside a trusted capture. It is
    now refused, so no C2PA tag follows."""
    found = component_capture(component)
    assert found["dropped"] >= 1
    assert C.C2PA_CAPTURE not in all_tags(table_run, found)


def test_the_table_hash_and_the_sets_come_from_one_read(
    table_run: RunDir, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-0022 "Consequences" / EVIDENCE-RULES section 7: no tags from a record measured with
    another source-type table than the installed one. The record is made with table T1
    (`minorHumanEdits` blocks capture); every read of the table after the first returns T2
    (`minorHumanEdits` capture-compatible again), as a skill update between two reads would.
    Before the M4-08 audit fix, `intake_tags` checked T1's hash and `_tags` then read T2's
    sets: `C2PA_CAPTURE` for a store T1 never tags. Now hash and sets come from one snapshot."""
    table = tmp_path / "source-types.json"
    data = json.loads(c2pa_trust.SOURCE_TYPES.read_text(encoding="utf-8"))
    table.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(c2pa_trust, "SOURCE_TYPES", table)
    doc = result(record(capture_store(act("c2pa.edited", dst=MINOR))))
    assert evaluate(table_run, doc).tags == NONE  # made with T1, read with T1
    first = c2pa_trust._installed_table()

    data["sets"]["capture_compatible"].append(MINOR)
    data["sets"]["known_other"].remove(MINOR)
    del data["notes"][MINOR]
    other = tmp_path / "other.json"
    other.write_text(json.dumps(data, indent=2), encoding="utf-8")
    stat = other.stat()
    second = c2pa_trust._table(str(other), stat.st_mtime_ns, stat.st_size)
    reads = iter([first])
    monkeypatch.setattr(c2pa_trust, "_installed_table", lambda: next(reads, second))
    assert evaluate(table_run, doc).tags == NONE


# --- Holds: retired and composite terms (ADR-0022 sections 1-2) ---------------------------------


@pytest.mark.parametrize(
    "spelling",
    [
        "minorHumanEdits",
        "https://CV.IPTC.ORG/newscodes/digitalsourcetype/minorHumanEdits/",
        ST + "MinorHumanEdits",
        ST + "minorhumanedits",
        ST + "minorHumanEdits ",
        ST + "minor​HumanEdits",
        "minorHumanEdits/",
        "compositeCapture",
        "HTTP://cv.iptc.org/newscodes/digitalsourcetype/composite",
        "humanEdits/",
    ],
)
@pytest.mark.parametrize("where", ["action", "template", "star-template", "ingredient"])
def test_holds_no_capture_beside_a_retired_or_composite_term_in_any_spelling(
    table_run: RunDir, spelling: str, where: str
) -> None:
    """Holds. ADR-0022 sections 1-2, EVIDENCE-RULES section 7: `capture_compatible` is
    `digitalCapture` and `computationalCapture` only; the retired `minorHumanEdits`, `humanEdits`
    and the composites block `C2PA_CAPTURE`, normalised or not, whether they type an action, a
    named or `*` template, or a `componentOf` ingredient's action."""
    data: dict[str, Any] = {"actions": [CREATED_CAPTURE]}
    ingredients: list[Any] = []
    extra: dict[str, Any] = {}
    if where == "action":
        data["actions"].append({"action": "c2pa.color_adjustments", "digitalSourceType": spelling})
    elif where == "template":
        data["templates"] = [{"action": "c2pa.cropped", "digitalSourceType": spelling}]
    elif where == "star-template":
        data["templates"] = [{"action": "*", "digitalSourceType": spelling}]
        data["actions"].append({"action": "c2pa.edited"})
    else:
        ingredients = [
            {"relationship": "componentOf", "label": "part", "active_manifest": "urn:c2pa:part"}
        ]
        part = {"action": "c2pa.edited", "digitalSourceType": spelling}
        extra = {
            "urn:c2pa:part": {
                "assertions": [{"label": "c2pa.actions", "data": {"actions": [part]}}]
            }
        }
    found = raw(data, ingredients, extra)
    assert C.C2PA_CAPTURE not in all_tags(table_run, found)
    assert {C.C2PA_AI, C.META_AI}.isdisjoint(all_tags(table_run, found))


@pytest.mark.parametrize(
    "spelling",
    [
        "compositeSynthetic",
        "compositeSynthetic/",
        "https://cv.iptc.org/newscodes/digitalsourcetype/compositeSynthetic",
        "Https://Cv.Iptc.Org/newscodes/digitalsourcetype/compositeSynthetic/",
    ],
)
@pytest.mark.parametrize("typed_by", ["own", "named-template", "star-template"])
def test_holds_composite_synthetic_creation_is_an_edit_never_c2pa_ai_or_meta_ai(
    table_run: RunDir, spelling: str, typed_by: str
) -> None:
    """Holds. ADR-0022 section 2: `compositeSynthetic` joins `ai_involved`, not
    `ai_generated`; it "never gives `C2PA_AI`". A `c2pa.created` typed with it (by itself, a
    named or a `*` template, in any accepted spelling) in a trusted complete store is a
    generative edit (`C2PA_AI_EDIT`); never `C2PA_AI`, `META_AI` or `C2PA_CAPTURE`."""
    if typed_by == "own":
        data: dict[str, Any] = {
            "actions": [{"action": "c2pa.created", "digitalSourceType": spelling}]
        }
    else:
        name = "c2pa.created" if typed_by == "named-template" else "*"
        data = {
            "templates": [{"action": name, "digitalSourceType": spelling}],
            "actions": [{"action": "c2pa.created"}],
        }
    found = raw(data)
    assert found["dropped"] == 0
    assert all_tags(table_run, found) == {C.C2PA_AI_EDIT}


def test_holds_composite_synthetic_at_the_chain_root_is_no_c2pa_ai(table_run: RunDir) -> None:
    """Holds. EVIDENCE-RULES section 7: `C2PA_AI` needs the root's `c2pa.created` with an
    AI-generated type; a root created `compositeSynthetic` under a trusted edit gives
    `C2PA_AI_EDIT` only."""
    root = manifest("urn:r", act(dst=SYNTHETIC), relationship="parentOf", parent="urn:a")
    chain = store("Trusted", manifest("urn:a", act("c2pa.edited")), [root])
    for target in TARGETS:
        assert tags(table_run, record(chain), target) == {C.C2PA_AI_EDIT}


@pytest.mark.parametrize(
    ("state", "failures", "dropped", "truncated"),
    [
        ("Valid", (), 0, False),
        ("Invalid", (), 0, False),
        ("Trusted", ("assertion.dataHash.mismatch",), 0, False),
        ("Trusted", (), 1, False),
        ("Trusted", (), 0, True),
    ],
    ids=["valid", "invalid", "failed", "dropped", "truncated"],
)
def test_holds_composite_synthetic_never_gives_meta_ai(
    table_run: RunDir, state: str, failures: tuple[str, ...], dropped: int, truncated: bool
) -> None:
    """Holds. EVIDENCE-RULES section 7: `META_AI` comes from an AI-generated `c2pa.created`
    of an untrusted, failed, cut or refused store; "generative edits never count". A
    `compositeSynthetic` creation in such a store gives no tag at all."""
    found = store(
        state,
        manifest("urn:a", act(dst=SYNTHETIC), failures=failures),
        dropped=dropped,
        truncated=truncated,
    )
    assert all_tags(table_run, found) == set()


def test_holds_known_other_is_read_by_no_gate(
    table_run: RunDir, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Holds. EVIDENCE-RULES section 7: `known_other` is informational, "no gate reads the
    set"; any type outside `capture_compatible`, known or not, blocks `C2PA_CAPTURE`. With a
    table (recorded by its own hash) whose `known_other` is empty, the four terms still block
    capture and give no AI tag."""
    data = json.loads(c2pa_trust.SOURCE_TYPES.read_text(encoding="utf-8"))
    data["sets"]["known_other"] = []
    data["notes"] = {}
    table = tmp_path / "source-types.json"
    table.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(c2pa_trust, "SOURCE_TYPES", table)
    assert gate.installed_source_types_sha256() == hashlib.sha256(table.read_bytes()).hexdigest()
    for term in (MINOR, HUMAN, COMPOSITE_ANY, COMPOSITE_CAPTURE):
        doc = result(record(capture_store(act("c2pa.edited", dst=term))))
        assert evaluate(table_run, doc).tags == NONE
    assert evaluate(table_run, result(record(capture_store()))).tags == {C.C2PA_CAPTURE}


# --- Holds: refused action templates (ADR-0022 section 3, B-153) --------------------------------


@pytest.mark.parametrize(
    "bad",
    [
        {"action": 7, "digitalSourceType": AI},
        {"action": None, "digitalSourceType": SYNTHETIC},
        {"action": True, "digitalSourceType": COMPOSITE},
        {"action": {"name": "c2pa.created"}, "digitalSourceType": AI},
        {"action": ["*"], "digitalSourceType": AI},
        {"digitalSourceType": AI},
        "c2pa.created",
        None,
        ["c2pa.created", AI],
    ],
    ids=["int", "null", "bool", "object", "list", "missing", "text", "none", "pair"],
)
@pytest.mark.parametrize("label", ["c2pa.actions", "c2pa.actions.v2", "c2pa.actions.v2__3"])
@pytest.mark.parametrize("position", ["first", "last"])
def test_holds_a_refused_template_types_nothing_and_withholds_every_c2pa_tag(
    table_run: RunDir, bad: object, label: str, position: str
) -> None:
    """Holds. ADR-0022 section 3: a template whose `action` is not a string (or that is no
    template object at all) is counted in `dropped` and sets no default, in any actions label
    and wherever it stands among valid templates; with `dropped` the store gets no C2PA tag."""
    good = {"action": "c2pa.edited", "digitalSourceType": CAPTURE}
    templates = [bad, good] if position == "first" else [good, bad]
    data = {"templates": templates, "actions": [{"action": "c2pa.created"}]}
    store_ = {
        "active_manifest": "urn:c2pa:active",
        "manifests": {"urn:c2pa:active": {"assertions": [{"label": label, "data": data}]}},
        "validation_results": {"activeManifest": {"failure": []}, "ingredientDeltas": []},
    }
    common = {"sdk_version": "0.91.0", "trust_list_sha256": gate.installed_trust_sha256()}
    found = c2pa_read._summarise(store_, "Trusted", True, None, c2pa_read._Cuts(), common)
    dumped = found.model_dump(mode="json")
    assert found.dropped >= 1
    assert found.active is not None
    assert [a.digital_source_type for a in found.active.actions] == [None]
    assert all_tags(table_run, dumped) == set()


def test_holds_a_refused_template_in_an_ingredient_withholds_the_capture_of_the_store(
    table_run: RunDir,
) -> None:
    """Holds. EVIDENCE-RULES section 7: a partly refused summary gives no C2PA tag; a refused
    template anywhere in the store (here a `componentOf` part) withholds the active capture."""
    part = {
        "templates": [{"action": 1, "digitalSourceType": CAPTURE}],
        "actions": [{"action": "c2pa.created", "digitalSourceType": CAPTURE}],
    }
    ingredients = [{"relationship": "componentOf", "label": "p", "active_manifest": "urn:c2pa:p"}]
    extra = {"urn:c2pa:p": {"assertions": [{"label": "c2pa.actions", "data": part}]}}
    found = raw({"actions": [CREATED_CAPTURE]}, ingredients, extra)
    assert found["dropped"] == 1
    assert all_tags(table_run, found) == set()


def test_holds_a_refused_template_beside_a_visible_ai_creation_is_meta_ai_only(
    table_run: RunDir,
) -> None:
    """Holds. ADR-0022 section 3 / EVIDENCE-RULES section 7: with `dropped`, "an AI-generated
    `c2pa.created` visible in it gives `META_AI`", never `C2PA_AI`."""
    data = {
        "templates": [{"action": 0, "digitalSourceType": AI}],
        "actions": [{"action": "c2pa.created", "digitalSourceType": AI}],
    }
    found = raw(data)
    assert found["dropped"] == 1
    for target in TARGETS:
        assert tags(table_run, record(found), target) == {C.META_AI}


def test_holds_a_refused_template_typing_ai_gives_no_ai_tag_to_an_untyped_creation(
    table_run: RunDir,
) -> None:
    """Holds. ADR-0022 section 3: before M4-08 a non-string `action` was a `*` default and
    typed an untyped `c2pa.created` as AI-generated (`C2PA_AI`); now nothing types it and the
    store, partly refused, has no tag (no `META_AI` either: no visible AI creation)."""
    for bad in (
        {"action": 5, "digitalSourceType": AI},
        {"digitalSourceType": "trainedAlgorithmicMedia"},
    ):
        found = raw({"templates": [bad], "actions": [{"action": "c2pa.created"}]})
        assert found["active"]["actions"][0]["digital_source_type"] is None
        assert all_tags(table_run, found) == set()


@pytest.mark.parametrize(
    "name", ["", " *", "* ", "C2PA.CREATED", "c2pa.created ", "c2pa.created​", "c2pa.*"]
)
def test_holds_a_template_named_by_another_string_never_types_the_creation(
    table_run: RunDir, name: str
) -> None:
    """Holds. EVIDENCE-RULES section 7: a template sets the type of "the actions it names (or
    of every action, `*`)". A string name that is neither the action's exact name nor `*`
    types nothing; its AI type stays in `source_types` (no capture) and gives no AI tag."""
    data = {
        "templates": [{"action": name, "digitalSourceType": AI}],
        "actions": [{"action": "c2pa.created"}, {"action": "c2pa.edited"}],
    }
    found = raw(data)
    assert [a["digital_source_type"] for a in found["active"]["actions"]] == [None, None]
    assert all_tags(table_run, found) == set()


def test_holds_an_empty_template_name_cannot_type_a_nameless_action(table_run: RunDir) -> None:
    """Holds. A template named `""` is the default `_actions` looks up for an action without a
    string name; such an action is refused by `ACTION_RE` (`dropped`), so no tag follows."""
    data = {
        "templates": [{"action": "", "digitalSourceType": AI}],
        "actions": [{"action": "c2pa.created", "digitalSourceType": AI}, {}, {"action": 3}],
    }
    found = raw(data)
    assert found["dropped"] >= 2
    assert all_tags(table_run, found) == {C.META_AI}


@pytest.mark.parametrize("order", ["named-first", "star-first"])
def test_holds_a_named_template_beats_a_star_template_in_either_order(
    table_run: RunDir, order: str
) -> None:
    """Holds. A template naming the action wins over `*` whatever their order, so the order of
    a named and a `*` template does not change the tags."""
    named = {"action": "c2pa.created", "digitalSourceType": AI}
    star = {"action": "*", "digitalSourceType": CAPTURE}
    templates = [named, star] if order == "named-first" else [star, named]
    found = raw({"templates": templates, "actions": [{"action": "c2pa.created"}]})
    assert found["active"]["actions"][0]["digital_source_type"] == AI
    assert all_tags(table_run, found) == {C.C2PA_AI}


def test_holds_an_own_type_beats_every_template(table_run: RunDir) -> None:
    """Holds. A template types only actions "that carry none of their own": an own capture
    type is kept against named and `*` AI templates (whose type still blocks capture), and an
    own malformed type is refused rather than replaced by a template's."""
    templates = [
        {"action": "c2pa.created", "digitalSourceType": AI},
        {"action": "*", "digitalSourceType": SYNTHETIC},
    ]
    own = raw({"templates": templates, "actions": [CREATED_CAPTURE]})
    assert own["active"]["actions"][0]["digital_source_type"] == CAPTURE
    assert all_tags(table_run, own) == set()
    bad = raw(
        {"templates": templates, "actions": [{"action": "c2pa.created", "digitalSourceType": 1}]}
    )
    assert bad["dropped"] == 1
    assert bad["active"]["actions"][0]["digital_source_type"] is None
    assert all_tags(table_run, bad) == set()


# --- Holds: the recorded table hash (ADR-0022 "Consequences") -----------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "upper",
        "trust",
        "ai-rules",
        "reformatted",
        "zeros",
    ],
)
def test_holds_a_record_with_another_table_hash_gets_no_tags(table_run: RunDir, value: str) -> None:
    """Holds. EVIDENCE-RULES section 7: no tags from a record made with another source-type
    table than the installed one. The installed hash in upper case (refused by the model, a
    predicate error), another installed table's hash, the hash of the same table reformatted,
    or a forged value: none tags an AI store or a capture."""
    installed = gate.installed_source_types_sha256()
    table = c2pa_trust.SOURCE_TYPES.read_bytes()
    reformatted = json.dumps(json.loads(table), indent=4).encode()
    assert reformatted != table
    forged = {
        "upper": installed.upper(),
        "trust": gate.installed_trust_sha256(),
        "ai-rules": gate.installed_ai_rules_sha256(),
        "reformatted": hashlib.sha256(reformatted).hexdigest(),
        "zeros": "0" * 64,
    }[value]
    for rec in (record(store("Trusted", manifest("urn:a", act(dst=AI)))), record(capture_store())):
        found = evaluate(table_run, result(rec, tools={"source_types_sha256": forged}))
        assert found.tags == NONE
        assert evaluate(table_run, result(rec)).tags != NONE


def test_holds_the_table_hash_cannot_be_given_per_file(table_run: RunDir) -> None:
    """Holds. The hash is read from the envelope's `tools` only; a record-level copy is an
    unknown field (a predicate error, no tags), and a missing `tools` value gives none."""
    rec = record(capture_store())
    rec["source_types_sha256"] = gate.installed_source_types_sha256()
    doc = result(rec)
    del doc["tools"]["source_types_sha256"]
    found = evaluate(table_run, doc)
    assert found.tags == NONE
    clean = result(record(capture_store()))
    del clean["tools"]["source_types_sha256"]
    assert evaluate(table_run, clean).tags == NONE


def test_holds_a_changed_table_is_seen_even_with_the_same_size(
    table_run: RunDir, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Holds. The table cache is keyed by path, modification time and size: a same-size edit
    with a new modification time is re-read, so a record made before it gets no tags."""
    table = tmp_path / "source-types.json"
    original = c2pa_trust.SOURCE_TYPES.read_bytes()
    table.write_bytes(original)
    monkeypatch.setattr(c2pa_trust, "SOURCE_TYPES", table)
    doc = result(record(capture_store()))
    assert evaluate(table_run, doc).tags == {C.C2PA_CAPTURE}
    swapped = original.replace(b'"version": 2', b'"version": 3')
    assert len(swapped) == len(original)
    assert swapped != original
    stat = table.stat()
    table.write_bytes(swapped)
    os.utime(table, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    assert evaluate(table_run, doc).tags == NONE


# --- Second audit of B-158 and the unreadable-structure refusal ---------------------------------


def two_assertions(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    """A raw `Trusted` store whose active manifest holds the actions assertions `first` and
    `second` (labels `c2pa.actions` and `c2pa.actions.v2`), summarised by intake."""
    store_ = {
        "active_manifest": "urn:c2pa:active",
        "manifests": {
            "urn:c2pa:active": {
                "assertions": [
                    {"label": "c2pa.actions", "data": first},
                    {"label": "c2pa.actions.v2", "data": second},
                ],
            }
        },
        "validation_results": {"activeManifest": {"failure": []}, "ingredientDeltas": []},
    }
    common = {"sdk_version": "0.91.0", "trust_list_sha256": gate.installed_trust_sha256()}
    found = c2pa_read._summarise(store_, "Trusted", True, None, c2pa_read._Cuts(), common)
    return found.model_dump(mode="json")


def test_a_conflicting_name_does_not_fall_back_to_the_star_template(table_run: RunDir) -> None:
    """EVIDENCE-RULES section 7 (B-158): templates that give one name different types conflict
    and "that name gets no default"; ADR-0022 implementation notes: refusing the conflict "can
    only withhold tags" (preferring one type "would create a tag from an ambiguous
    declaration"). A named template wins over `*`, so `c2pa.created` here is typed only by
    its two named templates, which conflict (AI-generated, `digitalCapture`).

    `_actions` looks up `defaults.get(name, defaults.get("*"))`: the conflicting name has no
    entry, so the untyped `c2pa.created` takes the `*` type (AI-generated). The ambiguity is
    resolved for the AI side and the visible AI creation in the partly refused summary gives
    `META_AI` (with `*` = `digitalCapture` it would be typed capture instead). Without the
    capture template the same store gives `C2PA_AI`; without the AI template it gives none.
    The shape is the B-158 store (which c2pa 0.91 signs) plus a `*` template."""
    templates = [
        {"action": "c2pa.created", "digitalSourceType": AI},
        {"action": "c2pa.created", "digitalSourceType": CAPTURE},
        {"action": "*", "digitalSourceType": AI},
    ]
    found = raw({"templates": templates, "actions": [{"action": "c2pa.created"}]})
    assert found["dropped"] == 1
    assert found["active"]["actions"][0]["digital_source_type"] is None
    assert all_tags(table_run, found) == set()


@pytest.mark.parametrize("order", ["generative-first", "capture-first"])
def test_holds_templates_conflict_only_within_one_actions_assertion(
    table_run: RunDir, order: str
) -> None:
    """Holds. EVIDENCE-RULES section 7: templates conflict only "of one actions assertion";
    each assertion's templates type its own actions. A generative template for `c2pa.edited`
    in one assertion and a capture template for it in the other give the same result in
    either assertion order: the edit typed generative gives `C2PA_AI_EDIT`, the capture is
    blocked by the generative type, nothing is refused."""
    generative = {
        "templates": [{"action": "c2pa.edited", "digitalSourceType": SYNTHETIC}],
        "actions": [CREATED_CAPTURE, {"action": "c2pa.edited"}],
    }
    capture = {
        "templates": [{"action": "c2pa.edited", "digitalSourceType": CAPTURE}],
        "actions": [{"action": "c2pa.edited"}],
    }
    pair = (generative, capture) if order == "generative-first" else (capture, generative)
    found = two_assertions(*pair)
    assert found["dropped"] == 0
    assert all_tags(table_run, found) == {C.C2PA_AI_EDIT}


def test_holds_spellings_of_one_type_are_no_conflict_and_cases_are(table_run: RunDir) -> None:
    """Holds. EVIDENCE-RULES section 7: types are compared in one spelling (`https`, a trailing
    slash, a bare term and the host's case fold); three spellings of the AI-generated type are
    one type (no conflict, `C2PA_AI`). The term's case does not fold, so a differently cased
    term is another type: a conflict, `dropped`, no tag."""
    spellings = [
        AI,
        "trainedAlgorithmicMedia",
        "HTTPS://CV.IPTC.ORG/newscodes/digitalsourcetype/trainedAlgorithmicMedia/",
    ]
    same = [{"action": "c2pa.created", "digitalSourceType": s} for s in spellings]
    found = raw({"templates": same, "actions": [{"action": "c2pa.created"}]})
    assert found["dropped"] == 0
    assert all_tags(table_run, found) == {C.C2PA_AI}
    cased = [*same, {"action": "c2pa.created", "digitalSourceType": "TrainedAlgorithmicMedia"}]
    found = raw({"templates": cased, "actions": [{"action": "c2pa.created"}]})
    assert found["dropped"] == 1
    assert all_tags(table_run, found) == set()


@pytest.mark.parametrize("bad", [5, "", " " + AI, ["x"]], ids=["int", "empty", "space", "list"])
@pytest.mark.parametrize("dst", [AI, CAPTURE, SYNTHETIC])
def test_holds_a_malformed_template_type_hides_no_conflict_from_the_c2pa_tags(
    table_run: RunDir, bad: object, dst: str
) -> None:
    """Holds. A second template for the same name whose type is malformed is refused by the
    type pattern (`dropped`), so the summary gets no C2PA tag in either order; the readable
    template still types the action, so an AI-generated creation is `META_AI` at most (the
    same as a refused template beside a visible AI creation)."""
    good = {"action": "c2pa.created", "digitalSourceType": dst}
    broken = {"action": "c2pa.created", "digitalSourceType": bad}
    results = []
    for templates in ([good, broken], [broken, good]):
        found = raw({"templates": templates, "actions": [{"action": "c2pa.created"}]})
        assert found["dropped"] >= 1
        results.append(all_tags(table_run, found))
    assert results[0] == results[1] <= {C.META_AI}


@pytest.mark.parametrize("relationship", ["parentOf", "componentOf", "inputTo"])
def test_holds_a_template_conflict_in_an_ingredient_withholds_every_c2pa_tag(
    table_run: RunDir, relationship: str
) -> None:
    """Holds. EVIDENCE-RULES section 7: a conflict in an ingredient manifest's templates counts
    in the store's `dropped`, so neither the active capture nor the ingredient's generative
    edit gives a C2PA tag, whatever the ingredient's relationship."""
    part = {
        "templates": [
            {"action": "c2pa.edited", "digitalSourceType": SYNTHETIC},
            {"action": "c2pa.edited", "digitalSourceType": CAPTURE},
        ],
        "actions": [CREATED_CAPTURE, {"action": "c2pa.edited"}],
    }
    ingredients = [{"relationship": relationship, "label": "p", "active_manifest": "urn:c2pa:p"}]
    extra = {"urn:c2pa:p": {"assertions": [{"label": "c2pa.actions.v2", "data": part}]}}
    found = raw({"actions": [CREATED_CAPTURE]}, ingredients, extra)
    assert found["dropped"] == 1
    assert all_tags(table_run, found) == set()


@pytest.mark.parametrize(
    "assertions",
    [None, [None], [{"label": "c2pa.actions.v2"}], [{"label": "c2pa.actions.v2", "data": None}]],
    ids=["assertions-null", "item-null", "data-missing", "data-null"],
)
def test_holds_null_assertions_read_as_absent_and_null_items_are_refused(
    table_run: RunDir, assertions: object
) -> None:
    """Holds. ADR-0022 implementation notes: a `null` container reads as absent (a component
    without assertions hides nothing), while a `null` assertion or actions data is refused;
    neither leaves a C2PA tag that the store's other declarations withhold."""
    found = component_capture({"assertions": assertions})
    assert found["dropped"] == (0 if assertions is None else 1)
    expected = {C.C2PA_CAPTURE} if assertions is None else set()
    assert all_tags(table_run, found) == expected
