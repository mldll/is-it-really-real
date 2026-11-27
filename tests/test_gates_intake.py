"""Tests for the `irr.intake/1` gate predicate: irr_common.gates.intake (task M2-07).

One section per acceptance criterion. Table tests write intake records through
`RunDir.write_output` (traced to the subject) and evaluate them as `check` does
(`evaluate_gate_bytes`); the end-to-end tests run `board.py init`, `intake.py`,
`board.py evidence add` and `board.py verdict` in-process on C2PA-signed fixtures, with the test
CA made trusted through the one anchor loader `c2pa_trust.load_trust_anchors` (M2-03).
"""

import hashlib
import itertools
import json
import math
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import board
import intake
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from irr_common import c2pa_read, c2pa_trust
from irr_common.board_gates import (
    GateEvaluation,
    GateTag,
    declared_families,
    declared_origin,
    evaluate_gate_bytes,
    origin_group,
    registered_schemas,
)
from irr_common.board_model import (
    KIND_CAPS,
    Board,
    Evidence,
    PlaceValue,
    Subject,
    TimeValue,
    add_claim,
)
from irr_common.board_store import load_board, save_board
from irr_common.cli import run_main
from irr_common.envelope import InputRef, UntrustedText
from irr_common.gates import intake as gate
from irr_common.intake_model import EARTH_RADIUS_M, C2paManifestSummary, C2paResult, haversine_m
from irr_common.intake_model import signed_capture_spans as capture_spans
from irr_common.intake_model import signed_capture_times as capture_times
from irr_common.rundir import RunDir
from irr_common.untrusted import normalise_source_type

from tests.conftest import SCRIPTS_DIR, write_test_output
from tests.fixtures.c2pa_fixtures import (
    CAPTURE_EXIF,
    CAPTURE_WHEN,
    SigningCa,
    actions,
    make_ca,
    sign,
)
from tests.fixtures.make_fixtures import MediaFixtures

SCHEMA = "irr.intake/1"
RUN_ID = "20260304T050607Z-0123abcd"
ST = "http://cv.iptc.org/newscodes/digitalsourcetype/"
CAPTURE = ST + "digitalCapture"
COMPUTATIONAL = ST + "computationalCapture"
AI = ST + "trainedAlgorithmicMedia"
COMPOSITE = ST + "compositeWithTrainedAlgorithmicMedia"
FILM = ST + "negativeFilm"
SUBJECT_BYTES = b"\x89PNG fake subject bytes"
SUBJECT = InputRef(path="input/subject.png", sha256=hashlib.sha256(SUBJECT_BYTES).hexdigest())
C = GateTag
NONE: frozenset[GateTag] = frozenset()
# Claims of the table board (`table_board`): C1 time, C2 place circle, C3 place name only,
# C4 event, C5 source, C6 other, C7 time without value.
TIME_CLAIM, PLACE_CLAIM = "C1", "C2"
CENTRE = (46.2, 6.15)
WHEN_INSIDE = "2024-05-17T12:59:00Z"  # C1 is [12:00Z, 13:00Z]
WHEN_OUTSIDE = "2024-05-17T13:01:00Z"  # one minute after the end


# --- Record builders ---------------------------------------------------------------------------


def act(
    name: str = "c2pa.created", dst: str | None = None, when: str | None = None
) -> dict[str, Any]:
    return {"action": name, "digital_source_type": dst, "when": when, "software_agent": None}


def manifest(
    label: str,
    *acts: dict[str, Any],
    relationship: str = "active",
    parent: str | None = None,
    failures: Sequence[str] = (),
    capture: dict[str, Any] | None = None,
    plain: Sequence[str] = (),
) -> dict[str, Any]:
    return {
        "label": label,
        "relationship": relationship,
        "parent_label": parent,
        "failure_codes": list(failures),
        "claim_generator": None,
        "signer_issuer": None,
        "signer_common_name": None,
        "signature_time": None,
        "actions": list(acts),
        "signed_capture": capture,
        "ingredients_without_manifest": list(plain),
    }


def signed(
    *,
    exif: str | None = None,
    offset: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> dict[str, Any]:
    return {
        "datetime_original": exif,
        "offset_time_original": offset,
        "gps_lat": lat,
        "gps_lon": lon,
    }


def store(
    state: str | None = "Trusted",
    active: dict[str, Any] | None = None,
    ingredients: Sequence[dict[str, Any]] = (),
    *,
    truncated: bool = False,
    dropped: int = 0,
    present: bool = True,
) -> dict[str, Any]:
    manifests = [*([active] if active else []), *ingredients]
    types = {a["digital_source_type"] for m in manifests for a in m["actions"]}
    return {
        "present": present,
        "embedded": True if present else None,
        "remote_url": None,
        "validation_state": state if present else None,
        "failure_codes": sorted({c for m in manifests for c in m["failure_codes"]}),
        "read_error": None,
        "active": active,
        "ingredients": list(ingredients),
        "source_types": sorted(t for t in types if t),
        "dropped": dropped,
        "sdk_version": "0.91.0",
        "trust_list_sha256": gate.installed_trust_sha256(),
        "truncated": truncated,
    }


NO_STORE: Callable[[], dict[str, Any]] = lambda: store(None, present=False)  # noqa: E731 - a factory, read once per row


def declaration(rule: str = "xmp-digital-source-type") -> dict[str, Any]:
    fields = {
        "xmp-digital-source-type": "XMP-iptcExt:DigitalSourceType",
        "png-parameters": "PNG:Parameters",
        "png-prompt-workflow": "PNG:Prompt",
    }
    return {"rule": rule, "field": fields[rule], "value": {"text": "declared", "untrusted": True}}


def record(
    c2pa: dict[str, Any] | None = None,
    declarations: Sequence[dict[str, Any]] = (),
    *,
    path: str = SUBJECT.path,
    sha256: str = SUBJECT.sha256,
) -> dict[str, Any]:
    return {
        "path": path,
        "sha256": sha256,
        "bytes": len(SUBJECT_BYTES),
        "media_type": "image/png",
        "image": None,
        "thumbnail": None,
        "metadata": {
            "extractor": "exiftool",
            "exiftool_version": "12.76",
            "capture": {},
            "xmp_digital_source_types": [],
            "ai_declarations": list(declarations),
            "tags": {},
            "truncated": False,
            "dropped": 0,
            "notes": [],
        },
        "c2pa": NO_STORE() if c2pa is None else c2pa,
        "jpeg": None,
        "keyframes": None,
        "keyframe_count": None,
        "notes": [],
    }


def result(*files: dict[str, Any], tools: dict[str, Any] | None = None) -> dict[str, Any]:
    default = {
        "exiftool": "12.76",
        "ffmpeg": None,
        "c2pa_sdk": "0.91.0",
        "trust_list_sha256": gate.installed_trust_sha256(),
        "ai_rules_sha256": gate.installed_ai_rules_sha256(),
        "source_types_sha256": gate.installed_source_types_sha256(),
    }
    return {"files": list(files), "tools": {**default, **(tools or {})}}


def capture_store(*extra: dict[str, Any], state: str = "Trusted", **fields: Any) -> dict[str, Any]:
    """A store whose active manifest records a camera capture (signed `when` inside C1)."""
    return store(
        state,
        manifest("urn:active", act(dst=CAPTURE, when=WHEN_INSIDE), *extra),
        **fields,
    )


def ai_store(state: str = "Trusted", failures: Sequence[str] = ()) -> dict[str, Any]:
    return store(state, manifest("urn:active", act(dst=AI), failures=failures))


def edited_ai_chain(*, root_failures: Sequence[str] = (), plain: bool = False) -> dict[str, Any]:
    """An AI-generated root edited by a trusted editor: active `c2pa.edited`, `parentOf` root."""
    root = manifest(
        "urn:root",
        act(dst=AI),
        relationship="parentOf",
        parent="urn:active",
        failures=root_failures,
    )
    active = manifest("urn:active", act("c2pa.edited"), plain=["parentOf"] if plain else [])
    return store("Trusted", active, [] if plain else [root])


def long_chain(links: int, *, root: dict[str, Any] | None = None) -> dict[str, Any]:
    """A chain of `links` manifests, the active one first, ending in an AI-created root."""
    labels = [f"urn:m{i}" for i in range(links)]
    active = manifest(labels[0], act(dst=CAPTURE), act("c2pa.edited"))
    chain = [
        manifest(labels[i], act("c2pa.edited"), relationship="parentOf", parent=labels[i - 1])
        for i in range(1, links - 1)
    ]
    chain.append(
        root or manifest(labels[-1], act(dst=AI), relationship="parentOf", parent=labels[-2])
    )
    return store("Trusted", active, chain)


# --- The table run ----------------------------------------------------------------------------


def table_board() -> Board:
    board_ = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[SUBJECT], claimed_context=UntrustedText(text="A photo")),
    )
    time = TimeValue.model_validate({"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"})
    place = PlaceValue(lat=CENTRE[0], lon=CENTRE[1], radius_m=1000.0)
    for kind, value in [
        ("time", time),
        ("place", place),
        ("place", PlaceValue(name="Lausanne")),
        ("event", None),
        ("source", None),
        ("other", None),
        ("time", None),
    ]:
        board_, _ = add_claim(board_, kind, f"A {kind} claim.", value)  # type: ignore[arg-type]
    return board_


@pytest.fixture(scope="module")
def table_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    path = tmp_path_factory.mktemp("gates") / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.png").write_bytes(SUBJECT_BYTES)
    save_board(run, table_board(), expected_revision=0)
    return run


_COUNTER = itertools.count()


def evidence_for(
    rel: str, data: bytes, *, pointer: str | None, target: str, **fields: Any
) -> Evidence:
    values: dict[str, Any] = {
        "id": "E1",
        "target": target,
        "direction": "supports",
        "kind": "computed",
        "strength": 20.0,
        "file": rel,
        "file_sha256": hashlib.sha256(data).hexdigest(),
        "cited_schema": SCHEMA,
        "pointer": pointer,
        "origin": "subject",
        "family": "c2pa",
        "why": "The intake record of the subject file.",
    }
    values.update(fields)
    return Evidence.model_validate(values)


def evaluate(
    run: RunDir,
    doc: dict[str, Any],
    *,
    pointer: str | None = "/result/files/0",
    target: str = "H:authentic",
    inputs: Sequence[InputRef] | None = None,
) -> GateEvaluation:
    rel = f"intake/t{next(_COUNTER)}.json"
    write_test_output(run, rel, doc, schema=SCHEMA, inputs=inputs)
    data = (run.path / rel).read_bytes()
    item = evidence_for(rel, data, pointer=pointer, target=target)
    return evaluate_gate_bytes(data, item, load_board(run), run)


def tags(run: RunDir, rec: dict[str, Any], target: str = "H:authentic") -> frozenset[GateTag]:
    found = evaluate(run, result(rec), target=target)
    assert found.warnings == (), found.warnings
    return found.tags


# --- Registration (deliverables) ----------------------------------------------------------------


def test_intake_schema_declares_predicate_families_and_origin() -> None:
    assert SCHEMA in registered_schemas()
    assert declared_families(SCHEMA) == frozenset({"c2pa", "metadata", "jpeg"})
    assert declared_origin(SCHEMA) == "subject"
    assert origin_group(SCHEMA) == SCHEMA


def test_keyframes_schema_declares_only_its_origin_in_the_intake_group() -> None:
    assert "irr.keyframes/1" not in registered_schemas()
    assert declared_families("irr.keyframes/1") == frozenset()
    assert declared_origin("irr.keyframes/1") == "subject"
    assert origin_group("irr.keyframes/1") == SCHEMA


def test_ai_rules_path_is_the_one_metadata_applies() -> None:
    from irr_common import metadata

    assert gate.AI_RULES_PATH == metadata.RULES_PATH
    assert gate.installed_ai_rules_sha256() == metadata.ai_rules_sha256()
    assert gate.installed_trust_sha256() == c2pa_trust.trust_anchors_sha256()


# --- AC1: C2PA_AI and C2PA_CAPTURE, condition by condition ---------------------------------------


@pytest.mark.parametrize(
    ("c2pa", "expected"),
    [
        pytest.param(lambda: capture_store(), {C.C2PA_CAPTURE}, id="trusted-capture"),
        pytest.param(
            lambda: store("Trusted", manifest("urn:a", act(dst=COMPUTATIONAL))),
            {C.C2PA_CAPTURE},
            id="computational-capture",
        ),
        pytest.param(lambda: capture_store(state="Valid"), NONE, id="capture-valid-untrusted"),
        pytest.param(lambda: capture_store(state="Invalid"), NONE, id="capture-invalid"),
        pytest.param(
            lambda: store("Trusted", manifest("urn:a", act("c2pa.opened", dst=CAPTURE))),
            NONE,
            id="capture-without-created",
        ),
        pytest.param(
            lambda: store("Trusted", manifest("urn:a", act(dst=FILM))), NONE, id="negative-film"
        ),
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act(dst=CAPTURE)),
                [manifest("urn:i", act(dst=AI), relationship="componentOf", parent="urn:a")],
            ),
            NONE,
            id="capture-with-ai-component",
        ),
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act(dst=CAPTURE)),
                [manifest("urn:i", act(dst=COMPOSITE), relationship="inputTo", parent="urn:a")],
            ),
            NONE,
            id="capture-with-composite-input",
        ),
        pytest.param(
            # ADR-0017 section 4: a trusted generative edit is C2PA_AI_EDIT, never a capture.
            lambda: capture_store(act("c2pa.edited", dst=COMPOSITE)),
            {C.C2PA_AI_EDIT},
            id="composite-edit",
        ),
        pytest.param(
            lambda: capture_store(act("c2pa.edited", dst=AI)), {C.C2PA_AI_EDIT}, id="ai-type-edit"
        ),
        pytest.param(lambda: capture_store(truncated=True), NONE, id="capture-truncated"),
        pytest.param(lambda: capture_store(dropped=1), NONE, id="capture-dropped"),
        pytest.param(lambda: ai_store(), {C.C2PA_AI}, id="trusted-ai"),
        pytest.param(lambda: ai_store("Valid"), {C.META_AI}, id="ai-valid-is-meta"),
        pytest.param(lambda: ai_store("Invalid"), {C.META_AI}, id="ai-invalid-is-meta"),
        pytest.param(
            lambda: store("Trusted", manifest("urn:a", act("c2pa.opened", dst=AI))),
            {C.C2PA_AI_EDIT},  # an AI-generated type on another action is an edit (ADR-0017 s4)
            id="ai-without-created",
        ),
        pytest.param(
            lambda: store("Trusted", manifest("urn:a", act(dst=COMPOSITE))),
            {C.C2PA_AI_EDIT},
            id="composite-created",
        ),
        pytest.param(
            lambda: store("Trusted", manifest("urn:a", act(dst=AI)), truncated=True),
            {C.META_AI},  # ADR-0017 section 5: a cut summary still shows the declaration
            id="ai-truncated",
        ),
        pytest.param(lambda: edited_ai_chain(), {C.C2PA_AI}, id="ai-root-edited-by-trusted-editor"),
        pytest.param(
            lambda: edited_ai_chain(root_failures=["signingCredential.untrusted"]),
            {C.META_AI},
            id="ai-root-untrusted-link",
        ),
        pytest.param(
            lambda: edited_ai_chain(root_failures=["assertion.dataHash.mismatch"]),
            {C.META_AI},
            id="ai-root-invalid-link",
        ),
        pytest.param(lambda: edited_ai_chain(plain=True), NONE, id="plain-file-parent"),
        pytest.param(lambda: long_chain(gate.MAX_CHAIN), {C.C2PA_AI}, id="chain-of-16"),
        pytest.param(
            lambda: long_chain(gate.MAX_CHAIN + 1), {C.META_AI}, id="chain-of-17"
        ),  # too long to walk: no C2PA tag; its visible AI creation is META_AI (ADR-0017 s5)
    ],
)
def test_c2pa_conditions(
    table_run: RunDir, c2pa: Callable[[], dict[str, Any]], expected: set[GateTag]
) -> None:
    assert tags(table_run, record(c2pa())) == frozenset(expected)


def test_real_photo_with_an_ai_component_is_neither_ai_nor_capture(table_run: RunDir) -> None:
    component = manifest("urn:i", act(dst=AI), relationship="componentOf", parent="urn:a")
    found = tags(
        table_run, record(store("Trusted", manifest("urn:a", act(dst=CAPTURE)), [component]))
    )
    assert found == NONE  # the component is not on the chain; its trusted AI type blocks capture


def test_source_type_listed_only_for_the_store_blocks_capture(table_run: RunDir) -> None:
    """`source_types` is the reader's union over the store; an AI-involved type there blocks
    the capture tag even when no summarised action carries it."""
    c2pa = {**capture_store(), "source_types": [CAPTURE, COMPOSITE]}
    assert tags(table_run, record(c2pa)) == NONE


def test_fork_of_a_manifest_parent_and_a_plain_parent_gives_no_c2pa_tag(table_run: RunDir) -> None:
    root = manifest("urn:p", act(dst=AI), relationship="parentOf", parent="urn:a")
    fork = store("Trusted", manifest("urn:a", act("c2pa.edited"), plain=["parentOf"]), [root])
    # No C2PA tag from a broken chain; its visible AI creation is META_AI (ADR-0017 s5, M3-11).
    assert tags(table_run, record(fork)) == {C.META_AI}


def test_a_capture_with_a_plain_parent_gets_no_capture_tag(table_run: RunDir) -> None:
    """ADR-0017 section 2 (B-060): a capture has no parent, so a `parentOf` ingredient, even a
    plain file, withholds C2PA_CAPTURE (in M2 an open chain still let it through)."""
    c2pa = store("Trusted", manifest("urn:a", act(dst=CAPTURE), plain=["parentOf"]))
    assert tags(table_run, record(c2pa)) == NONE


def test_chain_with_a_fork_or_a_cycle_gives_no_c2pa_tag(table_run: RunDir) -> None:
    fork = store(
        "Trusted",
        manifest("urn:a", act("c2pa.edited")),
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
    assert tags(table_run, record(fork)) == {C.META_AI}  # ADR-0017 s5 (M3-11)
    assert tags(table_run, record(cycle)) == {C.META_AI}


def test_long_chain_also_blocks_the_capture_of_its_active_manifest(table_run: RunDir) -> None:
    """A capture on an active manifest whose chain cannot be walked: the summary may hold more
    than intake read, so no C2PA tag at all (AC1, last clause)."""
    film = manifest(f"urn:m{gate.MAX_CHAIN}", act(dst=FILM), relationship="parentOf",
                    parent=f"urn:m{gate.MAX_CHAIN - 1}")  # fmt: skip
    assert tags(table_run, record(long_chain(gate.MAX_CHAIN, root=None))) == {C.C2PA_AI}
    assert tags(table_run, record(long_chain(gate.MAX_CHAIN + 1, root=film))) == NONE


# --- AC2: META_AI ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "rule", ["xmp-digital-source-type", "png-parameters", "png-prompt-workflow"]
)
def test_meta_ai_for_each_declaration_rule(table_run: RunDir, rule: str) -> None:
    """Any declaration intake recorded gives META_AI; whether a file's fields match a rule is
    `irr_common.metadata`'s job, tested in `tests/test_irr_common_metadata.py` (M2-02)."""
    assert tags(table_run, record(declarations=[declaration(rule)])) == {C.META_AI}


@pytest.mark.parametrize(
    ("c2pa", "expected"),
    [
        pytest.param(lambda: ai_store("Valid"), {C.META_AI}, id="untrusted-ai-created"),
        pytest.param(lambda: ai_store(), {C.C2PA_AI}, id="trusted-ai-created"),
        pytest.param(
            lambda: store("Valid", manifest("urn:a", act(dst=CAPTURE), act("c2pa.edited", dst=AI))),
            NONE,
            id="untrusted-ai-edit",
        ),
        pytest.param(
            lambda: store(
                "Valid", manifest("urn:a", act(dst=CAPTURE), act("c2pa.edited", dst=COMPOSITE))
            ),
            NONE,
            id="untrusted-composite-edit",
        ),
        pytest.param(
            lambda: store("Valid", manifest("urn:a", act(dst=COMPOSITE))),
            NONE,
            id="untrusted-composite-created",
        ),
        pytest.param(
            lambda: capture_store(act("c2pa.edited", dst=AI)),
            {C.C2PA_AI_EDIT},  # never META_AI; the edit is its own tag since ADR-0017
            id="trusted-ai-edit-blocks",
        ),
        pytest.param(
            lambda: capture_store(act("c2pa.edited", dst=COMPOSITE)),
            {C.C2PA_AI_EDIT},
            id="trusted-composite-edit-blocks",
        ),
        pytest.param(
            lambda: store(
                "Trusted",
                manifest("urn:a", act(dst=CAPTURE)),
                [
                    manifest(
                        "urn:i",
                        act(dst=AI),
                        relationship="componentOf",
                        parent="urn:a",
                        failures=["signingCredential.untrusted"],
                    )
                ],
            ),
            {C.META_AI},
            id="failed-ai-ingredient-in-trusted-store",
        ),
        pytest.param(
            lambda: {**ai_store("Valid"), "validation_state": None, "embedded": False},
            {C.META_AI},
            id="remote-store-not-fetched",
        ),
    ],
)
def test_meta_ai_from_manifests(
    table_run: RunDir, c2pa: Callable[[], dict[str, Any]], expected: set[GateTag]
) -> None:
    assert tags(table_run, record(c2pa())) == frozenset(expected)


def test_no_store_and_no_declaration_gives_no_tags(table_run: RunDir) -> None:
    assert tags(table_run, record()) == NONE


# --- AC3: a trusted capture and an AI declaration together ---------------------------------------


def test_capture_and_declaration_give_both_tags_and_the_board_a_conflict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rec = record(capture_store(), [declaration()])
    run = cli_run(tmp_path, capsys)
    write_test_output(run, "intake/intake.json", result(rec), schema=SCHEMA)
    add_item(run, capsys, "H:authentic")
    board_ = load_board(run)
    assert board_.evidence[0].gate_tags == [C.C2PA_CAPTURE, C.META_AI]
    out = verdict(run, capsys)
    assert out["integrity"] == "CONFLICT"
    assert out["verdict"] == "UNVERIFIED"


# --- AC4 and AC5: the claim-value match of C2PA_CAPTURE --------------------------------------


def time_store(**capture: Any) -> dict[str, Any]:
    when = capture.pop("when", None)
    return store(
        "Trusted",
        manifest(
            "urn:a", act(dst=CAPTURE, when=when), capture=signed(**capture) if capture else None
        ),
    )


@pytest.mark.parametrize(
    ("c2pa", "expected"),
    [
        pytest.param(lambda: time_store(when=WHEN_INSIDE), True, id="when-inside"),
        pytest.param(lambda: time_store(when="2024-05-17T12:00:00Z"), True, id="when-at-start"),
        pytest.param(lambda: time_store(when="2024-05-17T13:00:00Z"), True, id="when-at-end"),
        pytest.param(lambda: time_store(when=WHEN_OUTSIDE), False, id="when-one-minute-out"),
        pytest.param(
            lambda: time_store(exif="2024:05:17 14:30:00", offset="+02:00"),
            True,
            id="exif-with-offset",
        ),
        pytest.param(
            lambda: time_store(exif="2024:05:17 12:30:00"), False, id="exif-without-offset"
        ),
        pytest.param(
            lambda: time_store(when=WHEN_INSIDE, exif="2024-05-17T15:30:00+02:00"),
            False,
            id="mixed-inside-and-outside",
        ),
        pytest.param(
            lambda: time_store(when=WHEN_INSIDE, exif="2024:05:17 23:00:00"),
            True,
            id="zoneless-exif-ignored",
        ),
        pytest.param(lambda: time_store(), False, id="no-signed-time"),
    ],
)
def test_time_claim_match(
    table_run: RunDir, c2pa: Callable[[], dict[str, Any]], expected: bool
) -> None:
    found = tags(table_run, record(c2pa()), target=TIME_CLAIM)
    assert found == (frozenset({C.C2PA_CAPTURE}) if expected else NONE)
    assert tags(table_run, record(c2pa()), target="H:authentic") == {C.C2PA_CAPTURE}


def north_of_centre(metres: float) -> float:
    return CENTRE[0] + math.degrees(metres / EARTH_RADIUS_M)


@pytest.mark.parametrize(
    ("capture", "target", "expected"),
    [
        pytest.param({"lat": north_of_centre(999), "lon": CENTRE[1]}, PLACE_CLAIM, True, id="999m"),
        pytest.param(
            {"lat": north_of_centre(1001), "lon": CENTRE[1]}, PLACE_CLAIM, False, id="1001m"
        ),
        pytest.param({"lat": CENTRE[0], "lon": CENTRE[1]}, "C3", False, id="name-only-claim"),
        pytest.param({}, PLACE_CLAIM, False, id="no-signed-gps"),
        pytest.param({"lat": CENTRE[0]}, PLACE_CLAIM, False, id="latitude-only"),
    ],
)
def test_place_claim_match(
    table_run: RunDir, capture: dict[str, float], target: str, expected: bool
) -> None:
    rec = record(time_store(when=WHEN_INSIDE, **capture))
    assert tags(table_run, rec, target=target) == (
        frozenset({C.C2PA_CAPTURE}) if expected else NONE
    )


def test_haversine_is_metres_on_the_mean_sphere() -> None:
    assert EARTH_RADIUS_M == 6_371_008.8  # ADR-0013 section 4
    assert haversine_m(*CENTRE, *CENTRE) == 0.0
    # One degree of longitude on the equator, from the radius written out.
    assert haversine_m(0.0, 0.0, 0.0, 1.0) == pytest.approx(111_195.08, abs=0.01)
    assert haversine_m(CENTRE[0], CENTRE[1], north_of_centre(1000), CENTRE[1]) == pytest.approx(
        1000.0, abs=1e-6
    )
    # A quarter of the meridian.
    assert haversine_m(0.0, 0.0, 90.0, 0.0) == pytest.approx(math.pi / 2 * EARTH_RADIUS_M)


def test_signed_capture_times_keep_only_times_with_a_zone() -> None:
    summary = C2paManifestSummary.model_validate(
        manifest(
            "urn:a",
            act(dst=CAPTURE, when="2024-05-17T12:00:00Z"),
            act("c2pa.edited", when="2024-05-18T00:00:00Z"),  # not a creation
            capture=signed(exif="2024:05:17 14:00:00", offset="+02:00"),
        )
    )
    assert [t.isoformat() for t in capture_times(summary)] == [
        "2024-05-17T12:00:00+00:00",
        "2024-05-17T14:00:00+02:00",
    ]
    zoneless = summary.model_copy(update={"signed_capture": None, "actions": []})
    assert capture_times(zoneless) == []


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        ("2024-05-17T13:00:00Z", ("13:00:00+00:00", "13:00:00+00:00")),
        ("2024-05-17T13:00:00.000000900Z", ("13:00:00+00:00", "13:00:00.000001+00:00")),
        ("2024-05-17T12:59:59.999999000Z", ("12:59:59.999999+00:00", "12:59:59.999999+00:00")),
        ("2024-05-17T12:30:00+12:75", None),  # offset minutes above 59 (evidence-auditor)
        ("2024-05-17T12:30:00+24:00", None),
        ("2024-02-30T12:00:00Z", None),
        ("9999-12-31T23:59:59.999999500Z", None),  # its ceiling is past year 9999
    ],
)
def test_signed_capture_spans_hold_the_time_exactly(
    when: str, expected: tuple[str, str] | None
) -> None:
    summary = C2paManifestSummary.model_validate(manifest("urn:a", act(dst=CAPTURE, when=when)))
    spans = capture_spans(summary)
    if expected is None:
        assert spans == []
    else:
        [(floor, ceil)] = spans
        assert (floor.isoformat()[11:], ceil.isoformat()[11:]) == expected


# --- AC6: other claims and hypotheses -----------------------------------------------------------


@pytest.mark.parametrize(
    "target", ["C4", "C5", "C6", "C7"], ids=["event", "source", "other", "no-value"]
)
def test_no_capture_tag_for_claims_without_a_comparable_value(
    table_run: RunDir, target: str
) -> None:
    assert tags(table_run, record(capture_store()), target=target) == NONE


@pytest.mark.parametrize("target", ["H:authentic", "H:manipulated", "H:ai_generated"])
def test_hypothesis_targets_get_the_tag_without_comparison(table_run: RunDir, target: str) -> None:
    far = time_store(when="2001-01-01T00:00:00Z", lat=0.0, lon=0.0)
    assert tags(table_run, record(far), target=target) == {C.C2PA_CAPTURE}


def test_claim_targets_never_affect_the_ai_tags(table_run: RunDir) -> None:
    for target in ["C1", "C2", "C4", "H:authentic"]:
        assert tags(table_run, record(ai_store()), target=target) == {C.C2PA_AI}
        assert tags(table_run, record(declarations=[declaration()]), target=target) == {C.META_AI}


# --- AC7: pointers and malformed records -----------------------------------------------------


@pytest.mark.parametrize(
    "pointer", [None, "/result", "/result/files", "/result/files/0/c2pa", "/result/tools"]
)
def test_only_a_whole_file_record_is_tagged(table_run: RunDir, pointer: str | None) -> None:
    found = evaluate(table_run, result(record(ai_store())), pointer=pointer)
    assert (found.tags, found.warnings, found.notes) == (NONE, (), ())


def test_second_file_record_is_tagged_at_its_own_index(table_run: RunDir) -> None:
    """The record at `/result/files/<i>` is the one read. A record of an envelope input that is
    not a subject file of the board gives no tags (ADR-0030 section 14.1, B-247)."""
    other = InputRef(path="input/other.png", sha256="b" * 64)
    doc = result(record(ai_store(), path=other.path, sha256=other.sha256), record(ai_store()))
    found = evaluate(table_run, doc, pointer="/result/files/1", inputs=[other, SUBJECT])
    assert found.tags == {C.C2PA_AI}
    found = evaluate(table_run, doc, pointer="/result/files/0", inputs=[other, SUBJECT])
    assert found.tags == NONE


def test_malformed_record_is_a_predicate_error(table_run: RunDir) -> None:
    rec = record(ai_store())
    del rec["c2pa"]
    found = evaluate(table_run, result(rec))
    assert found.tags == NONE
    [warning] = found.warnings
    assert "raised ValidationError" in warning
    assert SCHEMA in warning


def test_malformed_tools_are_a_predicate_error(table_run: RunDir) -> None:
    doc = result(record(ai_store()))
    del doc["tools"]["ai_rules_sha256"]
    assert evaluate(table_run, doc).warnings != ()


def test_malformed_record_makes_the_verdict_unverified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rec = record(ai_store())
    del rec["c2pa"]
    run = cli_run(tmp_path, capsys)
    write_test_output(run, "intake/intake.json", result(rec), schema=SCHEMA)
    add_item(run, capsys, "H:ai_generated")
    code, out = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0
    found = [i["code"] for i in json.loads(out)["result"]["issues"]]
    assert "PREDICATE_ERROR" in found
    report = verdict(run, capsys)
    assert (report["verdict"], report["confidence"]) == ("UNVERIFIED", "none")
    assert any(n.startswith("predicate error: E1 (intake/intake.json)") for n in report["notes"])


# --- AC8: the record must name a subject file ----------------------------------------------------


@pytest.mark.parametrize(
    ("path", "sha256", "inputs"),
    [
        pytest.param(SUBJECT.path, "c" * 64, None, id="sha-not-an-input"),
        pytest.param("input/other.png", SUBJECT.sha256, None, id="path-not-an-input"),
        pytest.param("outputs/copy.png", "d" * 64, "copy", id="input-outside-input-dir"),
    ],
)
def test_record_of_a_file_that_is_not_a_subject_input_gets_no_tags(
    table_run: RunDir, path: str, sha256: str, inputs: str | None
) -> None:
    refs = [SUBJECT, InputRef(path=path, sha256=sha256)] if inputs else None
    found = evaluate(table_run, result(record(ai_store(), path=path, sha256=sha256)), inputs=refs)
    assert (found.tags, found.warnings) == (NONE, ())


# --- AC9: I9, agent-chosen fields never change the tags -----------------------------------------


@settings(
    max_examples=60, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    why=st.text(alphabet="abcXYZ .,!", min_size=1, max_size=200).filter(lambda s: s.strip()),
    family=st.sampled_from(["c2pa", "metadata", "jpeg", "exif", "ela"]),
    origin=st.sampled_from(["subject", "agent", "domain:example.com", "service:x"]),
    strength=st.floats(min_value=1.0, max_value=20.0),
    direction=st.sampled_from(["supports", "contradicts"]),
    kind=st.sampled_from(["computed", "read", "observed", "inferred", "detector"]),
    which=st.sampled_from(["capture-and-meta", "ai", "edited-ai", "none"]),
)
def test_i9_agent_fields_never_change_intake_tags(
    table_run: RunDir,
    why: str,
    family: str,
    origin: str,
    strength: float,
    direction: str,
    kind: str,
    which: str,
) -> None:
    rec = {
        "capture-and-meta": lambda: record(capture_store(), [declaration()]),
        "ai": lambda: record(ai_store()),
        "edited-ai": lambda: record(edited_ai_chain()),
        "none": lambda: record(),
    }[which]()
    rel = f"intake/i9-{which}.json"
    if not (table_run.path / rel).exists():
        write_test_output(table_run, rel, result(rec), schema=SCHEMA)
    data = (table_run.path / rel).read_bytes()
    board_ = load_board(table_run)
    base = evaluate_gate_bytes(
        data, evidence_for(rel, data, pointer="/result/files/0", target="C1"), board_, table_run
    )
    varied = evidence_for(
        rel,
        data,
        pointer="/result/files/0",
        target="C1",
        why=why,
        family=family if kind in ("computed", "detector") else None,
        origin=origin,
        strength=min(strength, KIND_CAPS[kind]),
        direction=direction,
        kind=kind,
        quote="intake.json record" if kind == "read" else None,
    )
    assert evaluate_gate_bytes(data, varied, board_, table_run) == base


# --- AC13: trust anchors and AI rules must be the installed ones ----------------------------------


@pytest.mark.parametrize("field", ["trust_list_sha256", "ai_rules_sha256"])
def test_record_made_with_other_lists_or_rules_gets_no_tags(table_run: RunDir, field: str) -> None:
    found = evaluate(table_run, result(record(ai_store()), tools={field: "e" * 64}))
    assert (found.tags, found.warnings) == (NONE, ())


def test_file_record_read_against_other_anchors_gets_no_tags(table_run: RunDir) -> None:
    c2pa = {**ai_store(), "trust_list_sha256": "e" * 64}
    assert tags(table_run, record(c2pa)) == NONE


def test_changing_the_bundled_rules_after_adding_gives_gates_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    rules = tmp_path / "ai-metadata.json"
    rules.write_bytes(gate.AI_RULES_PATH.read_bytes())
    monkeypatch.setattr(gate, "AI_RULES_PATH", rules)
    run = cli_run(tmp_path, capsys)
    write_test_output(run, "intake/intake.json", result(record(ai_store())), schema=SCHEMA)
    add_item(run, capsys, "H:ai_generated")
    assert load_board(run).evidence[0].gate_tags == [C.C2PA_AI]
    rules.write_bytes(rules.read_bytes() + b"\n")
    code, out = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 1
    [changed] = [i for i in json.loads(out)["result"]["issues"] if i["code"] == "GATES_CHANGED"]
    assert "start a new run" in changed["message"]


def test_changing_the_trust_anchors_after_adding_gives_gates_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    run = cli_run(tmp_path, capsys)
    write_test_output(run, "intake/intake.json", result(record(ai_store())), schema=SCHEMA)
    add_item(run, capsys, "H:ai_generated")
    assert load_board(run).evidence[0].gate_tags == [C.C2PA_AI]
    real = c2pa_trust.load_trust_anchors()
    monkeypatch.setattr(c2pa_trust, "load_trust_anchors", lambda: real + "\n")
    code, out = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 1
    assert "GATES_CHANGED" in {i["code"] for i in json.loads(out)["result"]["issues"]}


# --- CLI helpers ------------------------------------------------------------------------------


def cli(
    argv: list[str], capsys: pytest.CaptureFixture[str], main: Any = board.main
) -> tuple[int, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int), err
    return code, out + err


def ok(argv: list[str], capsys: pytest.CaptureFixture[str], main: Any = board.main) -> str:
    code, out = cli(argv, capsys, main)
    assert code == 0, out
    return out


def init_run(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    subject: Path,
    claims: Sequence[tuple[str, str]] = (),
) -> RunDir:
    target = tmp_path / "20260101T000000Z-0000000a"
    ok(["init", "--run", str(target), "--subject", str(subject), "--context", "A photo"], capsys)
    run = RunDir.open(target)
    for kind, value in claims:
        ok(["claim", "add", "--run", str(run.path), "--kind", kind, "--text", f"A {kind} claim.",
            "--value", value], capsys)  # fmt: skip
    return run


def cli_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A run whose subject is `SUBJECT_BYTES` at `input/subject.png` and one event claim."""
    source = tmp_path / "subject.png"
    source.write_bytes(SUBJECT_BYTES)
    run = init_run(tmp_path, capsys, source)
    assert load_board(run).subject.files == [SUBJECT]
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    return run


def add_item(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    target: str,
    *,
    file: str = "intake/intake.json",
) -> str:
    return ok(
        [
            *("evidence", "add", "--run", str(run.path), "--target", target),
            *("--direction", "supports", "--kind", "computed", "--strength", "20"),
            *("--file", file, "--pointer", "/result/files/0", "--family", "c2pa"),
            *("--origin", "subject", "--why", "The intake record of the subject."),
        ],
        capsys,
    )


def verdict(run: RunDir, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    out = ok(["verdict", "--run", str(run.path), "--json"], capsys)
    report: dict[str, Any] = json.loads(out)["result"]
    return report


# --- AC10: end to end on signed fixtures ---------------------------------------------------------


@pytest.fixture(scope="module")
def ca() -> SigningCa:
    return make_ca("IRR Gate Test Root")


def trust(monkeypatch: pytest.MonkeyPatch, ca: SigningCa) -> None:
    """Make `ca` the anchors of `read_c2pa` and of the predicate's expected hash alike."""
    monkeypatch.setattr(c2pa_trust, "load_trust_anchors", lambda: ca.ca_pem)


def run_intake(run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    ok(["--run", str(run.path)], capsys, intake.main)


def test_end_to_end_ai_signed_file_is_ai_generated_with_medium_confidence(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
) -> None:
    signed_file = sign(
        media.camera,
        tmp_path / "ai.jpg",
        ca,
        [actions({"action": "c2pa.created", "digitalSourceType": AI})],
    )
    run = init_run(tmp_path, capsys, signed_file, [("event", "null")])
    trust(monkeypatch, ca)
    run_intake(run, capsys)
    assert "gates C2PA_AI" in add_item(run, capsys, "H:ai_generated")
    report = verdict(run, capsys)
    assert (report["verdict"], report["confidence"]) == ("AI_GENERATED", "medium")  # Q3


CAPTURE_TIME_CLAIM = json.dumps({"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"})


def capture_run(
    media: MediaFixtures, tmp_path: Path, capsys: pytest.CaptureFixture[str], ca: SigningCa
) -> RunDir:
    created = {"action": "c2pa.created", "digitalSourceType": CAPTURE, "when": CAPTURE_WHEN}
    signed_file = sign(
        media.camera,
        tmp_path / "capture.jpg",
        ca,
        [actions(created), {"label": "stds.exif", "data": CAPTURE_EXIF}],
    )
    return init_run(tmp_path, capsys, signed_file, [("time", CAPTURE_TIME_CLAIM)])


def test_end_to_end_capture_signed_file_is_authentic(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
) -> None:
    run = capture_run(media, tmp_path, capsys, ca)
    trust(monkeypatch, ca)
    run_intake(run, capsys)
    assert "gates C2PA_CAPTURE" in add_item(run, capsys, "H:authentic")
    assert "gates C2PA_CAPTURE" in add_item(run, capsys, "C1")
    report = verdict(run, capsys)
    assert report["verdict"] == "AUTHENTIC"
    assert report["claims"] == {"C1": "SUPPORTED"}  # the tag replaces the second origin (8.2)


def test_end_to_end_the_same_file_against_the_bundled_lists_is_unverified(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    ca: SigningCa,
) -> None:
    run = capture_run(media, tmp_path, capsys, ca)
    run_intake(run, capsys)  # the test CA is not on the bundled lists: Valid, untrusted
    add_item(run, capsys, "H:authentic")
    add_item(run, capsys, "C1")
    assert load_board(run).evidence[0].gate_tags == []
    assert verdict(run, capsys)["verdict"] == "UNVERIFIED"


# --- AC11: board.py loads the predicates without c2pa, Pillow or numpy -------------------------


def test_board_check_imports_no_c2pa_pillow_or_numpy(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = cli_run(tmp_path, capsys)
    write_test_output(run, "intake/intake.json", result(record(ai_store())), schema=SCHEMA)
    add_item(run, capsys, "H:ai_generated")
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})\n"
        "import board\n"
        "from irr_common.cli import run_main\n"
        "try:\n"
        f"    run_main(board.main, ['check', '--run', {str(run.path)!r}])\n"
        "except SystemExit:\n"
        "    pass\n"
        "loaded = sorted(m for m in sys.modules if m.split('.')[0] in {'c2pa', 'PIL', 'numpy'})\n"
        "assert 'irr_common.gates.intake' in sys.modules\n"
        "print('LOADED', loaded)\n"
    )
    done = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False
    )
    assert "LOADED []" in done.stdout, done.stdout + done.stderr
    assert "gates C2PA_AI" in done.stdout or "check passed" in done.stdout, done.stdout


# --- Real-file summaries through `_summarise` (M2-13) ------------------------------------------


def summarised(
    actions: Sequence[tuple[str, str | None]] = (("c2pa.created", AI),),
    ingredients: Sequence[Any] = (),
    deltas: Sequence[Any] = (),
) -> dict[str, Any]:
    """A raw `Trusted` store, by default an AI generation, summarised by intake."""
    data = {
        "actions": [
            {"action": name, **({"digitalSourceType": dst} if dst else {})} for name, dst in actions
        ]
    }
    raw = {
        "active_manifest": "urn:c2pa:active",
        "manifests": {
            "urn:c2pa:active": {
                "assertions": [{"label": "c2pa.actions.v2", "data": data}],
                "ingredients": list(ingredients),
            }
        },
        "validation_results": {"activeManifest": {"failure": []}, "ingredientDeltas": list(deltas)},
    }
    common = {"sdk_version": "0.91.0", "trust_list_sha256": gate.installed_trust_sha256()}
    result_ = c2pa_read._summarise(raw, "Trusted", True, None, c2pa_read._Cuts(), common)
    return result_.model_dump(mode="json")


PLAIN_URI = "self#jumbf=/c2pa/urn:c2pa:active/c2pa.assertions/c2pa.ingredient.v3"
PLAIN_COMPONENT = {"relationship": "componentOf", "label": "c2pa.ingredient.v3"}


def plain_delta(*failures: str) -> dict[str, Any]:
    return {
        "ingredientAssertionURI": PLAIN_URI,
        "validationDeltas": {"failure": [{"code": code} for code in failures]},
    }


def test_a_trusted_ai_store_with_a_plain_component_and_a_clean_delta_gets_c2pa_ai(
    table_run: RunDir,
) -> None:
    store_ = summarised(ingredients=[PLAIN_COMPONENT], deltas=[plain_delta()])
    assert store_["dropped"] == 0
    assert tags(table_run, record(store_)) == {C.C2PA_AI}


def test_a_trusted_ai_store_with_a_capitalised_action_gets_c2pa_ai(table_run: RunDir) -> None:
    store_ = summarised([("c2pa.created", AI), ("c2pa.adjustedColor", None)])
    assert store_["dropped"] == 0
    assert tags(table_run, record(store_)) == {C.C2PA_AI}


def test_a_failing_delta_of_a_plain_component_keeps_every_c2pa_tag_away(
    table_run: RunDir,
) -> None:
    store_ = summarised(
        ingredients=[PLAIN_COMPONENT], deltas=[plain_delta("assertion.dataHash.mismatch")]
    )
    assert store_["dropped"] == 1
    assert store_["failure_codes"] == ["assertion.dataHash.mismatch"]
    # No C2PA tag from a partly refused summary; its AI declaration is META_AI (ADR-0017 s5).
    assert tags(table_run, record(store_)) == {C.META_AI}


@pytest.mark.parametrize("dst", [AI, CAPTURE])
def test_a_capitalised_created_is_no_creation(table_run: RunDir, dst: str) -> None:
    store_ = summarised([("c2pa.Created", dst)])
    assert store_["dropped"] == 0
    assert [a["action"] for a in store_["active"]["actions"]] == ["c2pa.Created"]
    # Not a creation: with an AI type it is an edit action (ADR-0017 s4), with a capture type
    # nothing.
    expected = {C.C2PA_AI_EDIT} if dst == AI else NONE
    assert tags(table_run, record(store_)) == expected


def test_a_capitalised_created_is_an_edit_and_gives_no_signed_capture_time() -> None:
    lookalike = C2paManifestSummary.model_validate(
        manifest("urn:active", act("c2pa.Created", dst=AI, when=WHEN_INSIDE))
    )
    assert capture_spans(lookalike) == []
    c2pa = C2paResult.model_validate(store("Trusted", lookalike.model_dump(mode="json")))
    assert intake.generative_edit(c2pa) is True


# --- M3-11: ADR-0017 (capture-compatible types, clean stores, C2PA_AI_EDIT, META_AI) ----------

HUMAN_EDITS = ST + "humanEdits"
MINOR_EDITS = ST + "minorHumanEdits"
SYNTHETIC = ST + "compositeSynthetic"


@pytest.mark.parametrize(
    ("extra_type", "expected"),
    [
        # ADR-0022 (M4-08): the retired `minorHumanEdits` blocks capture (was C2PA_CAPTURE),
        # and `compositeSynthetic` on the chain is a generative edit (was no tag).
        (MINOR_EDITS, NONE),
        (COMPUTATIONAL, {C.C2PA_CAPTURE}),
        (HUMAN_EDITS, NONE),
        (SYNTHETIC, {C.C2PA_AI_EDIT}),
        (ST + "algorithmicMedia", NONE),
        ("https://example.org/vocab/other", NONE),
    ],
    ids=["minor", "computational", "human-edits", "synthetic", "algorithmic", "unknown"],
)
def test_capture_needs_only_capture_compatible_types(
    table_run: RunDir, extra_type: str, expected: set[GateTag]
) -> None:
    c2pa = capture_store(act("c2pa.edited", dst=extra_type))
    assert tags(table_run, record(c2pa)) == frozenset(expected)


def test_capture_with_a_manifest_parent_or_failing_parts_gets_no_capture(table_run: RunDir) -> None:
    parent = manifest("urn:p", act(dst=CAPTURE), relationship="parentOf", parent="urn:active")
    with_parent = store(
        "Trusted", manifest("urn:active", act(dst=CAPTURE, when=WHEN_INSIDE)), [parent]
    )
    assert C.C2PA_CAPTURE not in tags(table_run, record(with_parent))
    failing = dict(manifest("urn:active", act(dst=CAPTURE, when=WHEN_INSIDE)))
    failing["ingredient_failure_codes"] = ["assertion.dataHash.mismatch"]
    assert tags(table_run, record(store("Trusted", failing))) == NONE


def test_a_trusted_composite_on_a_parent_of_the_chain_is_c2pa_ai_edit(table_run: RunDir) -> None:
    parent = manifest(
        "urn:p", act("c2pa.edited", dst=COMPOSITE), relationship="parentOf", parent="urn:a"
    )
    root = manifest("urn:r", act(dst=CAPTURE), relationship="parentOf", parent="urn:p")
    chain = store("Trusted", manifest("urn:a", act("c2pa.edited")), [parent, root])
    assert tags(table_run, record(chain)) == {C.C2PA_AI_EDIT}


@pytest.mark.parametrize(
    ("make", "why"),
    [
        (lambda: store("Valid", manifest("urn:a", act("c2pa.edited", dst=AI))), "untrusted"),
        (
            lambda: store("Trusted", manifest("urn:a", act("c2pa.edited", dst=AI)), dropped=1),
            "cut",
        ),
        (
            lambda: store(
                "Trusted",
                manifest("urn:a", act("c2pa.edited")),
                [
                    manifest(
                        "urn:p", act("c2pa.edited", dst=AI), relationship="parentOf", parent="urn:a"
                    ),
                    manifest("urn:q", act(), relationship="parentOf", parent="urn:a"),
                ],
            ),
            "fork",
        ),
        (
            lambda: store(
                "Trusted",
                manifest("urn:a", act("c2pa.edited"), failures=["signingCredential.untrusted"]),
                [
                    manifest(
                        "urn:p", act("c2pa.edited", dst=AI), relationship="parentOf", parent="urn:a"
                    )
                ],
            ),
            "failure-before-the-edit",
        ),
        (
            lambda: store(
                "Trusted",
                manifest("urn:a", act(dst=CAPTURE)),
                [
                    manifest(
                        "urn:i",
                        act("c2pa.edited", dst=AI),
                        relationship="componentOf",
                        parent="urn:a",
                    )
                ],
            ),
            "component-only",
        ),
    ],
    ids=["untrusted", "cut", "fork", "failure-before-the-edit", "component-only"],
)
def test_no_c2pa_ai_edit_without_a_trusted_whole_healthy_chain(
    table_run: RunDir, make: Callable[[], dict[str, Any]], why: str
) -> None:
    assert C.C2PA_AI_EDIT not in tags(table_run, record(make()))


def test_the_google_photos_shape_is_c2pa_ai_edit(table_run: RunDir) -> None:
    """M2-08: a Pixel photo re-signed by Google Photos after a generative removal."""
    root = manifest("urn:cam", act(dst=COMPUTATIONAL), relationship="parentOf", parent="urn:gp")
    photos = manifest("urn:gp", act("c2pa.deleted", dst=COMPOSITE), act("c2pa.adjustedColor"))
    assert tags(table_run, record(store("Trusted", photos, [root]))) == {C.C2PA_AI_EDIT}


@pytest.mark.parametrize(
    "spelling",
    [
        "https://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia",
        "HTTP://CV.IPTC.ORG/newscodes/digitalsourcetype/trainedAlgorithmicMedia/",
        "trainedAlgorithmicMedia",
    ],
)
def test_reader_normalises_source_type_spellings(spelling: str) -> None:
    store_ = summarised([("c2pa.created", spelling)])
    assert store_["source_types"] == [AI]
    assert store_["active"]["actions"][0]["digital_source_type"] == AI


@pytest.mark.parametrize("padded", [" digitalCapture", "\x1fdigitalCapture\n", CAPTURE + " "])
def test_padded_source_types_are_not_normalised(padded: str) -> None:
    """Only the spellings ADR-0017 section 1 lists are folded; padding is not one of them."""
    assert normalise_source_type(padded) == padded
    store_ = summarised([("c2pa.created", padded)])
    assert CAPTURE not in store_["source_types"]


def test_recorded_failures_of_a_manifest_less_ingredient_are_kept() -> None:
    ingredient = {
        "relationship": "componentOf",
        "label": "c2pa.ingredient.v3",
        "validation_results": {
            "activeManifest": {"failure": [{"code": "assertion.dataHash.mismatch"}]}
        },
    }
    store_ = summarised([("c2pa.created", CAPTURE)], ingredients=[ingredient])
    assert store_["active"]["ingredient_failure_codes"] == ["assertion.dataHash.mismatch"]
    assert "assertion.dataHash.mismatch" in store_["failure_codes"]


# --- M4-08: ADR-0022 (retired and composite source types, malformed templates, table hash) ----

COMPOSITE_ANY = ST + "composite"
COMPOSITE_CAPTURE = ST + "compositeCapture"


def test_ac1_a_capture_with_a_minor_human_edits_action_gets_no_capture(table_run: RunDir) -> None:
    c2pa = capture_store(act("c2pa.color_adjustments", dst=MINOR_EDITS))
    assert tags(table_run, record(c2pa)) == NONE
    assert tags(table_run, record(capture_store())) == {C.C2PA_CAPTURE}


def test_ac2_composite_synthetic_on_the_chain_is_a_generative_edit_never_c2pa_ai(
    table_run: RunDir,
) -> None:
    root = manifest("urn:r", act(dst=CAPTURE), relationship="parentOf", parent="urn:a")
    chain = store("Trusted", manifest("urn:a", act("c2pa.edited", dst=SYNTHETIC)), [root])
    assert tags(table_run, record(chain)) == {C.C2PA_AI_EDIT}
    assert tags(table_run, record(chain), TIME_CLAIM) == {C.C2PA_AI_EDIT}
    # A `c2pa.created` typed compositeSynthetic is a composite (an edit), not an AI generation.
    created = store("Trusted", manifest("urn:a", act(dst=SYNTHETIC)))
    assert tags(table_run, record(created)) == {C.C2PA_AI_EDIT}
    assert tags(table_run, record(store("Valid", manifest("urn:a", act(dst=SYNTHETIC))))) == NONE


@pytest.mark.parametrize("term", [COMPOSITE_ANY, COMPOSITE_CAPTURE, HUMAN_EDITS, MINOR_EDITS])
def test_ac3_known_other_terms_block_capture_and_give_no_ai_tag(
    table_run: RunDir, term: str
) -> None:
    edited = capture_store(act("c2pa.edited", dst=term))
    assert tags(table_run, record(edited)) == NONE
    assert tags(table_run, record(edited), TIME_CLAIM) == NONE
    created = store("Trusted", manifest("urn:a", act(dst=term, when=WHEN_INSIDE)))
    assert tags(table_run, record(created)) == NONE
    untrusted = store("Valid", manifest("urn:a", act(dst=term)))
    assert tags(table_run, record(untrusted)) == NONE


def templated(template: dict[str, Any]) -> dict[str, Any]:
    """A raw `Trusted` store whose actions assertion holds one untyped `c2pa.created` and
    `template`, summarised by intake (the SDK refuses to sign such a template, so it is raw)."""
    data = {"templates": [template], "actions": [{"action": "c2pa.created"}]}
    raw = {
        "active_manifest": "urn:c2pa:active",
        "manifests": {
            "urn:c2pa:active": {"assertions": [{"label": "c2pa.actions.v2", "data": data}]}
        },
        "validation_results": {"activeManifest": {"failure": []}, "ingredientDeltas": []},
    }
    common = {"sdk_version": "0.91.0", "trust_list_sha256": gate.installed_trust_sha256()}
    found = c2pa_read._summarise(raw, "Trusted", True, None, c2pa_read._Cuts(), common)
    return found.model_dump(mode="json")


@pytest.mark.parametrize(
    "template",
    [
        {"action": 7, "digitalSourceType": AI},
        {"digitalSourceType": AI},
        {"action": None, "digitalSourceType": AI},
        {"action": ["c2pa.created"], "digitalSourceType": AI},
        {"action": 7, "digitalSourceType": COMPOSITE},
    ],
    ids=["int", "missing", "null", "list", "int-composite"],
)
def test_ac4_a_template_without_a_string_action_withholds_every_tag(
    table_run: RunDir, template: dict[str, Any]
) -> None:
    found = templated(template)
    assert found["dropped"] >= 1
    assert found["active"]["actions"] == [act()]  # the action stays untyped
    assert template["digitalSourceType"] in found["source_types"]
    for target in ("H:authentic", "H:ai_generated", "H:manipulated", TIME_CLAIM):
        assert tags(table_run, record(found), target) == NONE


def test_ac4_a_star_template_still_types_the_action_and_gives_c2pa_ai(table_run: RunDir) -> None:
    found = templated({"action": "*", "digitalSourceType": AI})
    assert found["dropped"] == 0
    assert found["active"]["actions"] == [act(dst=AI)]
    assert tags(table_run, record(found)) == {C.C2PA_AI}


def test_ac4_a_template_without_action_or_type_is_still_refused() -> None:
    """A template's `action` is required in C2PA 2.x, whatever else it sets."""
    found = templated({"softwareAgent": "x"})
    assert found["dropped"] == 1
    assert found["active"]["actions"] == [act()]


@pytest.mark.parametrize("value", [None, "e" * 64], ids=["missing", "other"])
def test_ac5_a_record_made_with_another_source_type_table_gets_no_tags(
    table_run: RunDir, value: str | None
) -> None:
    doc = result(record(ai_store()), tools={"source_types_sha256": value})
    if value is None:
        del doc["tools"]["source_types_sha256"]
    found = evaluate(table_run, doc)
    assert (found.tags, found.warnings) == (NONE, ())
    assert evaluate(table_run, result(record(ai_store()))).tags == {C.C2PA_AI}


def test_ac5_changing_the_source_type_table_after_adding_gives_gates_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    table = tmp_path / "source-types.json"
    table.write_bytes(c2pa_trust.SOURCE_TYPES.read_bytes())
    monkeypatch.setattr(c2pa_trust, "SOURCE_TYPES", table)
    run = cli_run(tmp_path, capsys)
    write_test_output(run, "intake/intake.json", result(record(ai_store())), schema=SCHEMA)
    add_item(run, capsys, "H:ai_generated")
    assert load_board(run).evidence[0].gate_tags == [C.C2PA_AI]
    table.write_bytes(table.read_bytes() + b"\n")
    code, out = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 1
    [changed] = [i for i in json.loads(out)["result"]["issues"] if i["code"] == "GATES_CHANGED"]
    assert "start a new run" in changed["message"]


def signed_capture_run(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
    *extra: dict[str, Any],
) -> RunDir:
    """A trusted signed capture (time inside C1) whose actions assertion also holds `extra`,
    with intake run on it."""
    created = {"action": "c2pa.created", "digitalSourceType": CAPTURE, "when": CAPTURE_WHEN}
    signed_file = sign(
        media.camera,
        tmp_path / "capture.jpg",
        ca,
        [actions(created, *extra), {"label": "stds.exif", "data": CAPTURE_EXIF}],
    )
    run = init_run(tmp_path, capsys, signed_file, [("time", CAPTURE_TIME_CLAIM)])
    trust(monkeypatch, ca)
    run_intake(run, capsys)
    return run


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        (MINOR_EDITS, None),
        (COMPOSITE_ANY, None),
        (COMPOSITE_CAPTURE, None),
        (SYNTHETIC, "gates C2PA_AI_EDIT"),
    ],
    ids=["minor-human-edits", "composite", "composite-capture", "composite-synthetic"],
)
def test_ac1_to_ac3_on_a_signed_capture(
    media: MediaFixtures,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    ca: SigningCa,
    term: str,
    expected: str | None,
) -> None:
    edit = {"action": "c2pa.edited", "digitalSourceType": term}
    run = signed_capture_run(media, tmp_path, capsys, monkeypatch, ca, edit)
    [stored] = json.loads((run.path / "intake/intake.json").read_text("utf-8"))["result"]["files"]
    assert stored["c2pa"]["validation_state"] == "Trusted"
    assert term in stored["c2pa"]["source_types"]
    added = add_item(run, capsys, "H:authentic")
    assert ("gates" not in added) if expected is None else (expected in added)
    assert "C2PA_CAPTURE" not in added
    add_item(run, capsys, "C1")
    on_time = load_board(run).evidence[-1]
    assert GateTag.C2PA_CAPTURE not in on_time.gate_tags
    assert (on_time.strength, on_time.clamp) == (2.0, "unsigned_value")  # ADR-0030 section 7
    assert verdict(run, capsys)["verdict"] != "AUTHENTIC"


def write_plain_intake(run: RunDir, rel: str = "intake/intake.json") -> InputRef:
    """A valid intake record of every subject file of `run`, without C2PA or AI metadata (no
    tags): what tests of other schemas need so their outputs trace to the subject. Since M6-06
    every latest intake output of the run is read by the conflict check (ADR-0028 Q2, Q3), so a
    stand-in that does not validate would be a predicate error."""
    files = [record(path=f.path, sha256=f.sha256) for f in load_board(run).subject.files]
    return write_test_output(run, rel, result(*files), schema=SCHEMA)
