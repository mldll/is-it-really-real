"""The signature time of a camera capture (task M6-20, ADR-0030 section 6, wording R-6).

EVIDENCE-RULES section 7, "Claim-value match" of `C2PA_CAPTURE` for a time claim: when the
active manifest signs no capture time, its signature time stands in for it, as an upper bound
of the capture: the claim's `[start, end]` must contain it. Only for the active manifest of a
capture as `C2PA_CAPTURE` defines it; a manifest with ingredients or edits gets no time match
from its signature time. Place claims are unchanged.

AC1 here (gate table); AC2 (an R8-shaped board through the CLI) in
`tests/test_m6_20_strength.py`.
"""

from typing import Any

import pytest
from irr_common.board_model import GateTag
from irr_common.board_store import save_board
from irr_common.intake_model import C2paManifestSummary, signs_capture_time
from irr_common.rundir import RunDir

from tests.test_gates_intake import (
    CAPTURE,
    NONE,
    PLACE_CLAIM,
    RUN_ID,
    SUBJECT_BYTES,
    TIME_CLAIM,
    WHEN_INSIDE,
    WHEN_OUTSIDE,
    act,
    manifest,
    record,
    signed,
    store,
    table_board,
    tags,
)

C = GateTag


@pytest.fixture(scope="module")
def table_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    """The table board of `tests/test_gates_intake.py` (C1 time, C2 place circle, ...)."""
    path = tmp_path_factory.mktemp("gates") / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.png").write_bytes(SUBJECT_BYTES)
    save_board(run, table_board(), expected_revision=0)
    return run


# C1 of the table board is [2024-05-17T12:00Z, 2024-05-17T13:00Z].
SIGNED_INSIDE = "2024-05-17T12:30:00+00:00"


def pixel(
    signature: str | None = SIGNED_INSIDE, *extra: dict[str, Any], **fields: Any
) -> dict[str, Any]:
    """A Pixel-shaped capture manifest: `c2pa.created` with a capture source type, no signed
    capture time, no GPS, signed at `signature` (M2-08, M6-05 R8)."""
    active = manifest("urn:active", act(dst=CAPTURE), *extra, **fields)
    return {**active, "signature_time": signature}


def capture_tags(target: str, run: RunDir, active: dict[str, Any], *ingredients: Any) -> Any:
    return tags(run, record(store("Trusted", active, list(ingredients))), target)


# --- AC1: the signature time of a Trusted capture -------------------------------------------------


def test_a_signature_time_inside_the_time_claim_gives_c2pa_capture(table_run: RunDir) -> None:
    assert capture_tags(TIME_CLAIM, table_run, pixel()) == {C.C2PA_CAPTURE}
    # The hypothesis target is unchanged: no comparison there.
    assert capture_tags("H:authentic", table_run, pixel()) == {C.C2PA_CAPTURE}


@pytest.mark.parametrize(
    "signature",
    [
        "2024-05-17T13:00:00.000000001Z",  # one nanosecond after the end
        "2024-05-17T11:59:59.999999999Z",  # before the start: still outside
        "2024-05-17T14:30:00+01:00",  # 13:30Z
    ],
)
def test_a_signature_time_outside_the_time_claim_gives_nothing(
    table_run: RunDir, signature: str
) -> None:
    assert capture_tags(TIME_CLAIM, table_run, pixel(signature)) == NONE


@pytest.mark.parametrize(
    "signature",
    ["2024-05-17T13:00:00Z", "2024-05-17T12:00:00Z", "2024-05-17T14:00:00+01:00"],
    ids=["end", "start", "end-in-another-zone"],
)
def test_the_claims_ends_are_inside(table_run: RunDir, signature: str) -> None:
    assert capture_tags(TIME_CLAIM, table_run, pixel(signature)) == {C.C2PA_CAPTURE}


def test_no_signature_time_gives_nothing(table_run: RunDir) -> None:
    assert capture_tags(TIME_CLAIM, table_run, pixel(None)) == NONE


def test_a_parent_ingredient_gives_no_time_match_and_no_capture(table_run: RunDir) -> None:
    root = manifest("urn:root", act(dst=CAPTURE), relationship="parentOf", parent="urn:active")
    assert capture_tags(TIME_CLAIM, table_run, pixel(), root) == NONE
    plain = pixel(SIGNED_INSIDE, plain=["parentOf"])
    assert capture_tags(TIME_CLAIM, table_run, plain) == NONE


@pytest.mark.parametrize("relationship", ["componentOf", "inputTo"])
def test_any_ingredient_takes_the_signature_time_match(
    table_run: RunDir, relationship: str
) -> None:
    """ADR-0030 section 6: "a manifest with ingredients or edits gets no time match from its
    signature time". The capture itself still holds for `H:authentic` (ADR-0017)."""
    part = manifest("urn:part", act(dst=CAPTURE), relationship=relationship, parent="urn:active")
    assert capture_tags(TIME_CLAIM, table_run, pixel(), part) == NONE
    assert capture_tags("H:authentic", table_run, pixel(), part) == {C.C2PA_CAPTURE}
    plain = pixel(SIGNED_INSIDE, plain=[relationship])
    assert capture_tags(TIME_CLAIM, table_run, plain) == NONE


@pytest.mark.parametrize("action", ["c2pa.edited", "c2pa.cropped", "c2pa.color_adjustments"])
def test_an_edit_takes_the_signature_time_match(table_run: RunDir, action: str) -> None:
    """A manifest signed after an edit: its signature time is the edit's, not the capture's."""
    edited = pixel(SIGNED_INSIDE, act(action))
    assert capture_tags(TIME_CLAIM, table_run, edited) == NONE
    assert capture_tags("H:authentic", table_run, edited) == {C.C2PA_CAPTURE}


def test_a_signed_capture_time_wins_over_the_signature_time(table_run: RunDir) -> None:
    """The signature time stands in only when the manifest signs no capture time: a signed
    `when` outside the claim is not rescued by a signature time inside it."""
    outside = {**manifest("urn:active", act(dst=CAPTURE, when=WHEN_OUTSIDE)),
               "signature_time": SIGNED_INSIDE}  # fmt: skip
    assert capture_tags(TIME_CLAIM, table_run, outside) == NONE
    inside = {**manifest("urn:active", act(dst=CAPTURE, when=WHEN_INSIDE)),
              "signature_time": WHEN_OUTSIDE}  # fmt: skip
    assert capture_tags(TIME_CLAIM, table_run, inside) == {C.C2PA_CAPTURE}


@pytest.mark.parametrize(
    "capture",
    [
        signed(exif="2024:05:17 14:00:00"),  # local camera clock, no zone
        signed(exif="2024:05:17 14:00:00", offset="+07:00"),  # signed, outside
        signed(exif="2024-05-17T12:10:00+02:00", offset="+01:00"),  # zones disagree (B-061)
    ],
    ids=["no-zone", "outside", "zones-disagree"],
)
def test_a_signed_exif_time_of_any_form_is_a_signed_capture_time(
    table_run: RunDir, capture: dict[str, Any]
) -> None:
    """A manifest that signs a `DateTimeOriginal` signs a capture time, even one the match
    cannot use: the signature time does not stand in (Decisions, M6-20)."""
    assert capture_tags(TIME_CLAIM, table_run, pixel(SIGNED_INSIDE, capture=capture)) == NONE


def test_gps_alone_is_no_capture_time(table_run: RunDir) -> None:
    capture = signed(lat=46.2, lon=6.15)
    assert capture_tags(TIME_CLAIM, table_run, pixel(SIGNED_INSIDE, capture=capture)) == {
        C.C2PA_CAPTURE
    }


def test_place_claims_are_unchanged(table_run: RunDir) -> None:
    """No signed GPS: no `C2PA_CAPTURE` for the place, whatever the signature time."""
    assert capture_tags(PLACE_CLAIM, table_run, pixel()) == NONE


@pytest.mark.parametrize("state", ["Valid", "Invalid"])
def test_only_a_trusted_store(table_run: RunDir, state: str) -> None:
    assert tags(table_run, record(store(state, pixel())), TIME_CLAIM) == NONE


def test_signs_capture_time() -> None:
    def summary(**fields: Any) -> C2paManifestSummary:
        return C2paManifestSummary.model_validate({**pixel(), **fields})

    assert not signs_capture_time(summary())
    assert signs_capture_time(summary(actions=[act(dst=CAPTURE, when=WHEN_INSIDE)]))
    assert signs_capture_time(summary(signed_capture=signed(exif="2024:05:17 14:00:00")))
    assert not signs_capture_time(summary(signed_capture=signed(lat=1.0, lon=2.0)))
    # A `when` on another action than `c2pa.created` is no capture time.
    assert not signs_capture_time(
        summary(actions=[act(dst=CAPTURE), act("c2pa.edited", when=WHEN_INSIDE)])
    )
