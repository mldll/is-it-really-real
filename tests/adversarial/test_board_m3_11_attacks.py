"""Adversarial tests for task M3-11: intake gate revisions (ADR-0017, EVIDENCE-RULES section 7
and 8.1 step 3 / 8.4, `irr_common/gates/intake.py`, `irr_common/c2pa_read.py`,
`irr_common/untrusted.normalise_source_type`).

Each docstring names the rule under attack. A failing test is an attack the rules forbid but the
code allows (or a tag the rules require but the code withholds). Tests marked "Holds." document
attacks that were tried and failed.

Stores are crafted either as summaries (`store`, `manifest`, `act` of
`tests/test_gates_intake.py`) or as raw SDK JSON summarised by `c2pa_read._summarise`, then
evaluated by the `irr.intake/1` predicate through `tags`.
"""

from collections.abc import Iterator
from typing import Any

import pytest
from irr_common import c2pa_read
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.board_store import save_board
from irr_common.gates import intake as gate
from irr_common.rundir import RunDir

from tests.test_board_verdict import ev, tags_from_file
from tests.test_board_verdict import verdict as board_verdict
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
    manifest,
    record,
    signed,
    store,
    table_board,
    tags,
)

C = GateTag
NONE: frozenset[GateTag] = frozenset()
FAILURE = {"code": "assertion.dataHash.mismatch", "url": "self#jumbf=/c2pa/x"}


@pytest.fixture(scope="module")
def table_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    path = tmp_path_factory.mktemp("m3-11") / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.png").write_bytes(SUBJECT_BYTES)
    save_board(run, table_board(), expected_revision=0)
    return run


def raw(
    data: dict[str, Any],
    ingredients: list[Any] | None = None,
    extra_manifests: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A raw `Trusted` store with one actions assertion `data` on the active manifest,
    summarised by intake."""
    store_ = {
        "active_manifest": "urn:c2pa:active",
        "manifests": {
            "urn:c2pa:active": {
                "assertions": [{"label": "c2pa.actions.v2", "data": data}],
                "ingredients": list(ingredients or []),
            },
            **(extra_manifests or {}),
        },
        "validation_results": {"activeManifest": {"failure": []}, "ingredientDeltas": []},
    }
    common = {"sdk_version": "0.91.0", "trust_list_sha256": gate.installed_trust_sha256()}
    found = c2pa_read._summarise(store_, "Trusted", True, None, c2pa_read._Cuts(), common)
    return found.model_dump(mode="json")


def created(dst: str) -> dict[str, Any]:
    return {"actions": [{"action": "c2pa.created", "digitalSourceType": dst}]}


# --- Broken -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "spelling",
    [
        "http\u017f://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture",  # long s
        "http://cv.\u0131ptc.org/newscodes/digitalsourcetype/digitalCapture",  # dotless i
        "http://cv.\u0130ptc.org/newscodes/digitalsourcetype/digitalCapture",  # dotted capital I
        "http://cv.iptc.org/NEWSCODES/DigitalSourceType/digitalCapture",  # case in the path
    ],
    ids=["long-s", "dotless-i", "dotted-I", "path-case"],
)
def test_a_disguised_capture_spelling_is_not_normalised_into_a_capture(
    table_run: RunDir, spelling: str
) -> None:
    """ADR-0017 section 1: the readers accept `http` or `https`, any case in the host, a
    trailing slash and a bare term; "a value that is not of that vocabulary is kept as it was".
    `SOURCE_TYPE_RE` is ASCII, so a kept non-ASCII value is refused (`dropped`) and no C2PA tag
    follows.

    `_IPTC_SPELLING` puts the prefix under a Unicode `(?i:...)`: Python's case folding lets
    U+017F (long s) match `s` and U+0131 / U+0130 match `i`, and the flag also covers the path
    `/newscodes/digitalsourcetype/`. A non-ASCII lookalike (or a path in another case) is
    rewritten into the canonical `digitalCapture` URI, and the store gets `C2PA_CAPTURE`
    (`AUTHENTIC` through C2PA) from a type that is not the IPTC term. Before M3-11 these values
    were refused.
    """
    assert C.C2PA_CAPTURE not in tags(table_run, record(raw(created(spelling))))


@pytest.mark.parametrize(
    "dst",
    [AI, COMPOSITE],
    ids=["ai-generated-edit", "composite"],
)
def test_a_generative_edit_typed_by_its_action_template_is_c2pa_ai_edit(
    table_run: RunDir, dst: str
) -> None:
    """ADR-0017 section 4 / EVIDENCE-RULES section 7 (`C2PA_AI_EDIT`): a manifest on the chain
    that records a generative edit gives the tag.

    `c2pa.actions.v2` templates set defaults for the actions they name (the reader's own
    docstring: "action templates, which set defaults for actions"), and the reader adds a
    template's type to `source_types`, which blocks `C2PA_CAPTURE`. But `_generative_edit`
    reads only `C2paAction.digital_source_type`, which stays None for an action that inherits
    the type from its template. A trusted, whole, healthy store whose `c2pa.edited` (or
    `c2pa.deleted`) action takes `trainedAlgorithmicMedia` / `compositeWith...` from a template
    gets no `C2PA_AI_EDIT`, so a real signed generative edit reaches no `MANIPULATED` gate.
    """
    data = {
        "templates": [{"action": "c2pa.edited", "digitalSourceType": dst}],
        "actions": [
            {"action": "c2pa.created", "digitalSourceType": CAPTURE},
            {"action": "c2pa.edited"},
        ],
    }
    found = raw(data)
    assert found["dropped"] == 0
    assert not found["truncated"]
    assert dst in found["source_types"]  # the reader saw the template type
    assert C.C2PA_AI_EDIT in tags(table_run, record(found))


def test_a_trusted_ai_creation_in_an_unwalkable_chain_is_meta_ai(table_run: RunDir) -> None:
    """EVIDENCE-RULES section 7, intake bullet (changed by M3-11): "No C2PA tag from a summary
    intake cut or partly refused (`truncated`, `dropped`), or whose chain cannot be walked
    (more than 16 manifests, a fork or a cycle); its AI-generated `c2pa.created` action, if one
    is visible, is `META_AI`." The module docstring says the same ("`META_AI` still comes from
    such a summary").

    `declared_ai` covers only the cut / refused case (`not whole`); a `Trusted`, whole store
    whose chain forks, cycles or is too long carries a visible AI-generated `c2pa.created` and
    gets no tag at all.
    """
    fork = store(
        "Trusted",
        manifest("urn:a", act(dst=AI)),
        [
            manifest("urn:p", act(dst=AI), relationship="parentOf", parent="urn:a"),
            manifest("urn:q", act(dst=AI), relationship="parentOf", parent="urn:a"),
        ],
    )
    cycle = store(
        "Trusted",
        manifest("urn:a", act("c2pa.edited")),
        [
            manifest("urn:p", act(dst=AI), relationship="parentOf", parent="urn:a"),
            manifest("urn:a", act(dst=AI), relationship="parentOf", parent="urn:p"),
        ],
    )
    assert tags(table_run, record(fork)) == {C.META_AI}
    assert tags(table_run, record(cycle)) == {C.META_AI}


def test_a_long_trusted_ai_chain_is_meta_ai(table_run: RunDir) -> None:
    """Same rule as above, for "more than 16 manifests": the AI root past the chain cap is
    visible in the summary, yet the store gets no `META_AI`."""
    labels = [f"urn:m{i}" for i in range(gate.MAX_CHAIN + 1)]
    chain = [
        manifest(labels[i], act("c2pa.edited"), relationship="parentOf", parent=labels[i - 1])
        for i in range(1, len(labels) - 1)
    ]
    chain.append(manifest(labels[-1], act(dst=AI), relationship="parentOf", parent=labels[-2]))
    long = store("Trusted", manifest(labels[0], act("c2pa.edited")), chain)
    assert tags(table_run, record(long)) == {C.META_AI}


@pytest.mark.parametrize(
    "ingredient",
    [
        {
            # validation_results present without failures; the recorded failure is in the
            # older `validation_status` list, which `_ingredient_failures` then ignores.
            "relationship": "componentOf",
            "label": "c2pa.ingredient.v3",
            "validation_results": {
                "activeManifest": {"success": [{"code": "claimSignature.validated"}]}
            },
            "validation_status": [FAILURE],
        },
        {
            # the failure is recorded for a part of the ingredient (its ingredientDeltas).
            "relationship": "componentOf",
            "label": "c2pa.ingredient.v3",
            "validation_results": {
                "activeManifest": {"failure": []},
                "ingredientDeltas": [
                    {
                        "ingredientAssertionURI": "self#jumbf=/c2pa/urn:x/c2pa.assertions/"
                        "c2pa.ingredient.v3",
                        "validationDeltas": {"failure": [FAILURE]},
                    }
                ],
            },
        },
    ],
    ids=["validation-status-beside-results", "recorded-ingredient-delta"],
)
def test_a_capture_with_a_recorded_failure_hidden_in_a_plain_part_is_not_a_capture(
    table_run: RunDir, ingredient: dict[str, Any]
) -> None:
    """ADR-0017 section 2 / EVIDENCE-RULES section 7 (`C2PA_CAPTURE`): "no manifest has failure
    codes or recorded failures of manifest-less ingredients" (B-066).

    `_ingredient_failures` reads a manifest-less ingredient's recorded failures only from
    `validation_results.activeManifest.failure` when `validation_results` is a non-empty
    object, and otherwise from `validation_status`. A failure recorded in `validation_status`
    beside a clean `validation_results`, or in the recorded `ingredientDeltas` of that
    ingredient, is never read: the trusted capture keeps `C2PA_CAPTURE` with a failing part.
    (The second shape is arguable: it is a failure recorded for a part of the part.)
    """
    found = raw(created(CAPTURE), [ingredient])
    assert C.C2PA_CAPTURE not in tags(table_run, record(found))


def test_a_signed_generative_edit_alone_can_give_high_confidence() -> None:
    """EVIDENCE-RULES 8.4: "high: the verdict's gate is satisfied by gate items from at least
    two distinct canonical origins (or by a C2PA tag), and the deciding score is at least `2T`".

    `C2PA_AI_EDIT` is a C2PA tag (EVIDENCE-RULES section 7, ADR-0017 section 4), but
    `board_rules._C2PA_TAGS` still holds only `C2PA_CAPTURE` and `C2PA_AI`: a `MANIPULATED`
    verdict decided by a signed generative edit at score 2T from one origin is `medium`, while
    the same shape for `C2PA_AI` is `high` (`test_confidence_c2pa_tag_replaces_the_second_origin`).
    Either the set or the rule text needs the maintainer's decision.
    """
    clear_gates_for_tests()
    register_gate("irr.test/1", tags_from_file)
    try:
        report = board_verdict(
            ev(1, "H:manipulated", strength=10.0, family="c2pa", tags=[C.C2PA_AI_EDIT]),
            ev(2, "H:manipulated", strength=10.0, family="exif"),
        )
    finally:
        clear_gates_for_tests()
    assert (report.verdict, report.confidence) == ("MANIPULATED", "high")


# --- Holds --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "spelling",
    [
        ST + "digitalCapture/x",
        "http://cv.iptc.org/newscodes/digitalsourcetype/x/digitalCapture",
        "http://cv.iptc.org/newscodes/digitalsourcetype//digitalCapture",
        ST + "digital%43apture",
        "http://cv.iptc.org.evil.example/newscodes/digitalsourcetype/digitalCapture",
        "http://evil.example/newscodes/digitalsourcetype/digitalCapture",
        "http://cv.iptc.org:80/newscodes/digitalsourcetype/digitalCapture",
        "ftp://cv.iptc.org/newscodes/digitalsourcetype/digitalCapture",
        ST + "digitalcapture",
        ST + "DigitalCapture",
        ST + "digitalCapture?x=1",
        ST + "digital\u200bCapture",
        "digital\u0421apture",  # Cyrillic Es
    ],
)
def test_holds_a_mangled_capture_type_gives_no_capture(table_run: RunDir, spelling: str) -> None:
    """Holds. ADR-0017 section 1: other hosts, extra path parts, %-encoding, case in the term,
    hidden or homoglyph characters are not normalised; unknown, they block (or are refused)."""
    assert C.C2PA_CAPTURE not in tags(table_run, record(raw(created(spelling))))


@pytest.mark.parametrize(
    "edit",
    [
        ST + "humanEdits/",
        "https://CV.IPTC.ORG/newscodes/digitalsourcetype/compositeSynthetic",
        "compositeWithTrainedAlgorithmicMedia",
        ST + "x/y",
        "HTTPS://cv.iptc.org/newscodes/digitalsourcetype/algorithmicMedia/",
    ],
)
def test_holds_a_non_compatible_edit_in_any_spelling_blocks_capture(
    table_run: RunDir, edit: str
) -> None:
    """Holds. ADR-0017 section 1: every source type must be capture-compatible after
    normalisation; a disguised non-compatible type blocks the capture tag."""
    data = {
        "actions": [
            {"action": "c2pa.created", "digitalSourceType": CAPTURE},
            {"action": "c2pa.edited", "digitalSourceType": edit},
        ]
    }
    assert C.C2PA_CAPTURE not in tags(table_run, record(raw(data)))


def test_holds_a_non_compatible_template_blocks_capture(table_run: RunDir) -> None:
    """Holds. Template types count in `source_types` and block `C2PA_CAPTURE`."""
    data = {
        "templates": [{"action": "c2pa.edited", "digitalSourceType": ST + "humanEdits"}],
        "actions": [{"action": "c2pa.created", "digitalSourceType": CAPTURE}],
    }
    assert C.C2PA_CAPTURE not in tags(table_run, record(raw(data)))


@pytest.mark.parametrize(
    "ingredient",
    [
        {"relationship": "ParentOf", "label": "x"},
        {"relationship": "parentOf ", "label": "x"},
        {"label": "x"},
        {"relationship": "parentOf", "label": "x", "active_manifest": "urn:missing"},
        {"relationship": "parentOf", "label": "x", "active_manifest": "bad label!"},
    ],
    ids=["case", "space", "none", "missing-manifest", "bad-label"],
)
def test_holds_a_hidden_parent_blocks_capture(
    table_run: RunDir, ingredient: dict[str, Any]
) -> None:
    """Holds. ADR-0017 section 2: a misspelled relationship or unreadable label is refused
    (`dropped`), a parent naming a missing manifest is a plain parent; none gets the tag."""
    assert C.C2PA_CAPTURE not in tags(table_run, record(raw(created(CAPTURE), [ingredient])))


def test_holds_a_self_listed_parent_blocks_capture(table_run: RunDir) -> None:
    """Holds. The active manifest naming itself as `parentOf` is a parent (and a cycle)."""
    ingredient = {
        "relationship": "parentOf",
        "label": "c2pa.ingredient.v3",
        "active_manifest": "urn:c2pa:active",
    }
    assert tags(table_run, record(raw(created(CAPTURE), [ingredient]))) == NONE


def test_holds_a_failing_component_manifest_blocks_capture(table_run: RunDir) -> None:
    """Holds. ADR-0017 section 2: a component manifest whose recorded results fail blocks
    `C2PA_CAPTURE`, also two levels down."""
    ingredient = {
        "relationship": "componentOf",
        "label": "c2pa.ingredient.v3",
        "active_manifest": "urn:c",
        "validation_results": {"activeManifest": {"failure": []}},
    }
    deep = {
        "relationship": "componentOf",
        "label": "c2pa.ingredient.v3",
        "validation_status": [FAILURE],
    }
    extra = {
        "urn:c": {
            "assertions": [{"label": "c2pa.actions.v2", "data": created(CAPTURE)}],
            "ingredients": [deep],
        }
    }
    found = raw(created(CAPTURE), [ingredient], extra)
    assert C.C2PA_CAPTURE not in tags(table_run, record(found))


@pytest.mark.parametrize(
    "make",
    [
        # the failure is on the edit manifest itself
        lambda: store(
            "Trusted",
            manifest("urn:a", act("c2pa.edited")),
            [
                manifest(
                    "urn:p",
                    act("c2pa.edited", dst=AI),
                    relationship="parentOf",
                    parent="urn:a",
                    failures=["assertion.dataHash.mismatch"],
                )
            ],
        ),
        # a recorded failure of a plain part of the active manifest, above the edit
        lambda: store(
            "Trusted",
            {
                **manifest("urn:a", act("c2pa.edited"), plain=["componentOf"]),
                "ingredient_failure_codes": ["assertion.dataHash.mismatch"],
            },
            [
                manifest(
                    "urn:p", act("c2pa.edited", dst=AI), relationship="parentOf", parent="urn:a"
                )
            ],
        ),
        # the edit is in a parent of a component, not on the chain
        lambda: store(
            "Trusted",
            manifest("urn:a", act(dst=CAPTURE)),
            [
                manifest("urn:c", act(), relationship="componentOf", parent="urn:a"),
                manifest(
                    "urn:cp", act("c2pa.edited", dst=AI), relationship="parentOf", parent="urn:c"
                ),
            ],
        ),
        # the edit sits past a cut chain
        lambda: store("Trusted", manifest("urn:a", act("c2pa.edited", dst=AI)), truncated=True),
        lambda: store("Invalid", manifest("urn:a", act("c2pa.edited", dst=COMPOSITE))),
        lambda: store("Valid", manifest("urn:a", act("c2pa.edited", dst=COMPOSITE))),
        # an AI-generated type on a creation is not an edit
        lambda: store("Trusted", manifest("urn:a", act(dst=AI)), [], dropped=1),
    ],
    ids=[
        "failing-edit-manifest",
        "plain-part-failure-above",
        "component-parent",
        "truncated",
        "invalid",
        "valid",
        "ai-creation-cut",
    ],
)
def test_holds_no_c2pa_ai_edit_where_the_rule_forbids_it(table_run: RunDir, make: Any) -> None:
    """Holds. ADR-0017 section 4: only a trusted, whole store with healthy manifests from the
    active one down to the edit, on the chain."""
    assert C.C2PA_AI_EDIT not in tags(table_run, record(make()))


def test_holds_capture_and_ai_edit_never_come_from_one_record(table_run: RunDir) -> None:
    """Holds. ADR-0017 section 4: a generative edit blocks `C2PA_CAPTURE`."""
    for dst in (AI, COMPOSITE):
        found = tags(
            table_run,
            record(
                store("Trusted", manifest("urn:a", act(dst=CAPTURE), act("c2pa.edited", dst=dst)))
            ),
        )
        assert found == {C.C2PA_AI_EDIT}


def test_holds_a_trusted_cut_ai_creation_is_meta_ai_only(table_run: RunDir) -> None:
    """Holds. ADR-0017 section 5 (B-052)."""
    for fields in ({"dropped": 1}, {"truncated": True}):
        found = tags(table_run, record(store("Trusted", manifest("urn:a", act(dst=AI)), **fields)))
        assert found == {C.META_AI}


def test_holds_a_generative_edit_in_an_untrusted_store_is_not_meta_ai(table_run: RunDir) -> None:
    """Holds. EVIDENCE-RULES section 7 (`META_AI`): generative edits never count."""
    for state in ("Valid", "Invalid", "Trusted"):
        c2pa = store(state, manifest("urn:a", act("c2pa.edited", dst=AI)), dropped=1)
        assert C.META_AI not in tags(table_run, record(c2pa))


@pytest.mark.parametrize(
    ("exif", "offset"),
    [
        ("2024-05-17T12:59:00Z", "-00:00"),  # same instant, other spelling: fail closed
        ("2024-05-17T14:59:00+02:00", "+03:00"),
        ("2024-05-17T12:59:00+00:00", "+02:00"),
    ],
)
def test_holds_a_disagreeing_exif_zone_gives_no_signed_time(
    table_run: RunDir, exif: str, offset: str
) -> None:
    """Holds. ADR-0017 section 3 (B-061): with only that EXIF time signed, a time claim gets no
    `C2PA_CAPTURE`."""
    c2pa = store(
        "Trusted",
        manifest("urn:active", act(dst=CAPTURE), capture=signed(exif=exif, offset=offset)),
    )
    assert C.C2PA_CAPTURE not in tags(table_run, record(c2pa), target=TIME_CLAIM)


def test_holds_an_agreeing_exif_zone_still_matches(table_run: RunDir) -> None:
    """Holds (control). A signed time whose zone agrees with OffsetTimeOriginal matches."""
    c2pa = store(
        "Trusted",
        manifest(
            "urn:active",
            act(dst=CAPTURE, when=WHEN_INSIDE),
            capture=signed(exif="2024-05-17T14:59:00+02:00", offset="+02:00"),
        ),
    )
    assert C.C2PA_CAPTURE in tags(table_run, record(c2pa), target=TIME_CLAIM)


@pytest.fixture(autouse=True)
def _no_test_gates_left() -> Iterator[None]:
    yield
    clear_gates_for_tests()
