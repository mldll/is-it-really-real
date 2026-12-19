"""Clamps by direction and for every intake citation (task M6-22, ADR-0030 section 12, wording
R-11).

EVIDENCE-RULES section 3: each clamp to 2 spares an item only when its cited record shows the
claim's value in the item's own direction. (1) `match`/`firstseen` on a time claim: spared only
when contradicting with `EARLIER_COPY` or `FACTCHECK_MATCH`. (2) Any item citing an
`irr.intake/1` record on a time or place claim: spared when supporting with `C2PA_CAPTURE`, or
when contradicting without `C2PA_CAPTURE` while the record signs a value of the claim's kind.
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import GateContext, clear_gates_for_tests, register_gate
from irr_common.board_model import GateTag, PlaceValue, add_claim, strength_clamp
from irr_common.board_store import load_board, save_board
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import FakeArchive
from tests.adversarial.test_board_m3_06_attacks import SITE_A, TIME, add, at, make_run, timeline
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.conftest import record_fetched_text, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import CAPTURE, act, manifest, record, result, signed, store
from tests.test_m6_20_strength import DAY, LANDMARK, LANDMARK_QUOTE, LANDMARK_TEXT, r8_run

C = GateTag
INTAKE = {"file": "intake/intake.json", "pointer": "/result/files/0", "origin": None}
OTHER_DAY = "2025-11-21T06:12:00Z"  # the day after DAY
PAGES = [
    ("https://www.harbour-news.example.com/a", "The photo was taken on 20 November 2025 at the "
     "harbour.\n", "taken on 20 November 2025 at the harbour", 5.0),
    ("https://www.city-paper.example.net/b", "Photographed at the memorial on 20 November "
     "2025.\n", "Photographed at the memorial on 20 November 2025", 4.0),
]  # fmt: skip


def signed_run(
    tmp_path: Path,
    media: MediaFixtures,
    active: dict[str, Any],
    state: str = "Trusted",
    place: PlaceValue | None = None,
) -> RunDir:
    """A run of `active` (the intake record's active manifest) with the day claim C1 and the
    place claim C2 (`place`, default the memorial's circle)."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    board = load_board(run)
    value = place or PlaceValue(lat=25.033, lon=121.5654, radius_m=500.0)
    board, _ = add_claim(board, "place", "At the Harbour Memorial.", value)
    save_board(run, board, expected_revision=board.revision)
    [subject] = load_board(run).subject_files
    rec = record(store(state, active), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(rec), schema="irr.intake/1")
    return run


def captured(when: str | None = OTHER_DAY, signature: str | None = None, **fields: Any) -> Any:
    return {**manifest("urn:active", act(dst=CAPTURE, when=when), **fields),
            "signature_time": signature}  # fmt: skip


def pages_for_the_day(run: RunDir) -> None:
    for url, text, quote, strength in PAGES:
        page = record_fetched_text(run, url, text)
        add(run, target="C1", kind="read", strength=strength, family=None, file=page, quote=quote)


def place_supported(run: RunDir) -> None:
    add(run, target="C2", family="metadata", strength=2.0, **INTAKE)
    page = record_fetched_text(run, LANDMARK, LANDMARK_TEXT)
    add(run, target="C2", kind="read", strength=5.0, family=None, file=page, quote=LANDMARK_QUOTE)


# --- AC1 (B-246): a signed value outside the claim keeps its weight against it ------------------


def test_a_signed_time_against_the_claim_keeps_twenty_and_holds_the_verdict(
    tmp_path: Path, media: MediaFixtures
) -> None:
    run = signed_run(tmp_path, media, captured())
    add(run, target="H:authentic", family="c2pa", **INTAKE)
    against = add(run, target="C1", direction="contradicts", family="c2pa", **INTAKE)
    pages_for_the_day(run)
    place_supported(run)
    assert (against.gate_tags, against.strength, against.clamp) == ([], 20.0, None)
    report = run_verdict(run)
    assert report.verdict == "UNVERIFIED", report.notes
    assert report.claims["C1"] == "UNVERIFIED"


def test_the_same_signed_time_cited_for_the_claim_is_clamped(
    tmp_path: Path, media: MediaFixtures
) -> None:
    run = signed_run(tmp_path, media, captured())
    item = add(run, target="C1", family="c2pa", **INTAKE)
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


@pytest.mark.parametrize(
    ("active", "state"),
    [
        (captured(None), "Trusted"),  # signs no time, no signature time
        (captured(None, signature="2025-11-21T06:12:00Z", plain=["parentOf"]), "Trusted"),
        # A capture with an edit action: C2PA_CAPTURE for H:authentic holds, but its signature
        # time is the edit's, so it stands in for no capture time (`_bare_capture`).
        (
            {
                **manifest("urn:active", act(dst=CAPTURE), act("c2pa.color_adjustments")),
                "signature_time": "2025-11-21T06:12:00Z",
            },
            "Trusted",
        ),
        # A componentOf ingredient without a manifest: the same.
        (captured(None, signature="2025-11-21T06:12:00Z", plain=["componentOf"]), "Trusted"),
        (captured("2025-11-21 14:12:00"), "Trusted"),  # no zone: not usable
        (captured(), "Valid"),  # not trusted
        (captured(), "Invalid"),
    ],
    ids=[
        "no-time",
        "signature-of-an-edit-chain",
        "signature-of-an-edit",
        "signature-with-an-ingredient",
        "no-zone",
        "valid",
        "invalid",
    ],
)
def test_a_record_that_signs_no_usable_time_is_clamped_both_ways(
    tmp_path: Path, media: MediaFixtures, active: dict[str, Any], state: str
) -> None:
    if active["actions"][0]["when"] == "2025-11-21 14:12:00":
        active = {**active, "actions": [act(dst=CAPTURE)],
                  "signed_capture": signed(exif="2025:11:21 14:12:00")}  # fmt: skip
    run = signed_run(tmp_path, media, active, state)
    for direction in ("supports", "contradicts"):
        item = add(run, target="C1", direction=direction, family="c2pa", **INTAKE)
        assert (item.strength, item.clamp) == (2.0, "unsigned_value"), direction


@pytest.mark.parametrize(
    ("signature", "kept"),
    [("2025-11-19T15:59:59Z", True), (OTHER_DAY, False), ("2025-11-20T06:12:00Z", False)],
    ids=["before-the-claim", "after-the-claim", "inside-the-claim"],
)
def test_a_signature_time_counts_against_the_claim_only_before_it(
    tmp_path: Path, media: MediaFixtures, signature: str, kept: bool
) -> None:
    """ADR-0030 section 6: a bare capture that signs no time has its signature time as the
    capture's upper bound; R-11b: it rules the claim out only when it lies before the claim's
    start (one after the claim is consistent with a capture in it)."""
    run = signed_run(tmp_path, media, captured(None, signature=signature))
    item = add(run, target="C1", direction="contradicts", family="c2pa", **INTAKE)
    assert (item.strength, item.clamp) == ((20.0, None) if kept else (2.0, "unsigned_value"))


def test_a_signed_gps_outside_the_place_keeps_its_weight_against_it(
    tmp_path: Path, media: MediaFixtures
) -> None:
    far = captured(capture=signed(lat=46.2, lon=6.15))  # Geneva, not Taipei
    run = signed_run(tmp_path, media, far)
    against = add(run, target="C2", direction="contradicts", family="c2pa", **INTAKE)
    assert (against.strength, against.clamp) == (20.0, None)
    supporting = add(run, target="C2", family="c2pa", **INTAKE)
    assert (supporting.strength, supporting.clamp) == (2.0, "unsigned_value")


def test_a_name_only_place_has_no_signed_value(tmp_path: Path, media: MediaFixtures) -> None:
    far = captured(capture=signed(lat=46.2, lon=6.15))
    run = signed_run(tmp_path, media, far, place=PlaceValue(name="Taipei"))
    against = add(run, target="C2", direction="contradicts", family="c2pa", **INTAKE)
    assert (against.strength, against.clamp) == (2.0, "unsigned_value")


# --- AC2 (B-244): any family on the intake record ----------------------------------------------


@pytest.mark.parametrize(
    "how",
    [
        {"kind": "computed", "family": "metadata"},
        {"kind": "computed", "family": "jpeg"},
        {"kind": "read", "family": None, "strength": 10.0, "quote": "digitalCapture"},
    ],
    ids=["metadata", "jpeg", "read"],
)
@pytest.mark.parametrize("target", ["C1", "C2"])
def test_any_family_citing_the_intake_record_is_clamped(
    tmp_path: Path, media: MediaFixtures, how: dict[str, Any], target: str
) -> None:
    run = r8_run(tmp_path, media, OTHER_DAY)
    fields = {"strength": 20.0, **how}
    item = add(run, target=target, **{**INTAKE, **fields})
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_the_late_signed_r8_board_needs_a_dated_page(tmp_path: Path, media: MediaFixtures) -> None:
    run = r8_run(tmp_path, media, OTHER_DAY)
    weak = record_fetched_text(run, PAGES[0][0], PAGES[0][1])
    add(run, target="C1", kind="read", strength=1.5, family=None, file=weak, quote=PAGES[0][2])
    add(run, target="C1", family="metadata", strength=20.0, **INTAKE)
    assert run_verdict(run).verdict == "UNVERIFIED"
    page = record_fetched_text(run, PAGES[1][0], PAGES[1][1])
    add(run, target="C1", kind="read", strength=5.0, family=None, file=page, quote=PAGES[1][2])
    report = run_verdict(run)
    assert (report.verdict, report.confidence) == ("AUTHENTIC", "medium"), report.notes
    assert report.claims["C1"] == "SUPPORTED"


# --- AC3 (B-245): a tag spares only in the direction it decides --------------------------------


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


@pytest.fixture
def test_tags() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate("irr.test/1", tags_from_file)
    yield
    clear_gates_for_tests()


@pytest.mark.parametrize("family", ["match", "firstseen"])
@pytest.mark.parametrize("tag", ["EARLIER_COPY", "FACTCHECK_MATCH"])
@pytest.mark.parametrize(("direction", "clamped"), [("supports", True), ("contradicts", False)])
def test_a_contradiction_tag_spares_only_a_contradiction(
    tmp_path: Path,
    media: MediaFixtures,
    test_tags: None,
    family: str,
    tag: str,
    direction: str,
    clamped: bool,
) -> None:
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    write_test_output(run, "out/row.json", {"tags": [tag]})
    item = add(run, target="C1", direction=direction, file="out/row.json", family=family,
               origin="subject")  # fmt: skip
    assert item.strength == (2.0 if clamped else 20.0)
    assert item.clamp == ("no_earlier_copy" if clamped else None)


def test_an_earlier_copy_cited_for_the_claim_no_longer_cancels_the_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    run = make_run(tmp_path, media.camera, [("time", TIME)])
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20200101000000"})  # fmt: skip
    against = add(run, target="C1", direction="contradicts", file=rel, pointer=at(doc, "a.jpg"))
    assert run_verdict(run).verdict == "OUT_OF_CONTEXT"
    wrong = add(run, target="C1", direction="supports", file=rel, pointer=at(doc, "a.jpg"))
    assert (against.strength, wrong.strength, wrong.clamp) == (20.0, 2.0, "no_earlier_copy")
    assert run_verdict(run).verdict == "OUT_OF_CONTEXT"


def test_a_matching_signed_time_cited_against_the_claim_is_clamped(
    tmp_path: Path, media: MediaFixtures
) -> None:
    run = signed_run(tmp_path, media, captured("2025-11-20T06:12:00Z"))
    item = add(run, target="C1", direction="contradicts", family="c2pa", **INTAKE)
    assert item.gate_tags == [C.C2PA_CAPTURE]
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


# --- The rule as a table -------------------------------------------------------------------------

INTAKE_SCHEMA = "irr.intake/1"


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"family": "match", "claim_kind": "time", "direction": "contradicts"}, "no_earlier_copy"),
        ({"family": "match", "claim_kind": "time", "direction": "contradicts",
          "tags": [C.FACTCHECK_MATCH]}, None),
        ({"family": "firstseen", "claim_kind": "time", "direction": "supports",
          "tags": [C.EARLIER_COPY]}, "no_earlier_copy"),
        ({"family": "firstseen", "claim_kind": "place", "direction": "supports"}, None),
        ({"cited_schema": INTAKE_SCHEMA, "family": "metadata", "claim_kind": "time"},
         "unsigned_value"),
        ({"cited_schema": INTAKE_SCHEMA, "family": "c2pa", "claim_kind": "place",
          "tags": [C.C2PA_CAPTURE]}, None),
        ({"cited_schema": INTAKE_SCHEMA, "family": "c2pa", "claim_kind": "time",
          "direction": "contradicts", "tags": [C.C2PA_CAPTURE], "signs_value": True},
         "unsigned_value"),
        ({"cited_schema": INTAKE_SCHEMA, "family": "c2pa", "claim_kind": "time",
          "direction": "contradicts", "signs_value": True}, None),
        ({"cited_schema": INTAKE_SCHEMA, "family": "c2pa", "claim_kind": "time",
          "direction": "contradicts"}, "unsigned_value"),
        ({"cited_schema": INTAKE_SCHEMA, "family": "c2pa", "claim_kind": "time",
          "signs_value": True}, "unsigned_value"),
        ({"cited_schema": INTAKE_SCHEMA, "family": "c2pa", "claim_kind": "event"}, None),
        ({"cited_schema": INTAKE_SCHEMA, "family": "c2pa", "claim_kind": None}, None),
        ({"cited_schema": "irr.test/1", "family": "c2pa", "claim_kind": "time"}, None),
    ],
)  # fmt: skip
def test_strength_clamp_r11(fields: dict[str, Any], expected: str | None) -> None:
    values: dict[str, Any] = {"family": None, "cited_schema": None, "direction": "supports",
                              "claim_kind": None, "tags": [], "signs_value": False}  # fmt: skip
    assert strength_clamp(**{**values, **fields}) == expected


# --- AC4: check reports the reason and catches an unclamped board -------------------------------


def test_check_names_the_direction_in_the_reason(tmp_path: Path, media: MediaFixtures) -> None:
    run = signed_run(tmp_path, media, captured("2025-11-20T06:12:00Z"))
    add(run, target="C1", direction="contradicts", family="c2pa", **INTAKE)
    result, _ = check_board(load_board(run), run)
    assert not result.violations
    [warning] = [i for i in result.issues if i.code == "STRENGTH_CLAMPED"]
    assert "against time claim C1" in warning.message
    assert "matches the claim" in warning.message


def test_a_hand_edit_that_undoes_the_new_clamp_is_a_violation(
    tmp_path: Path, media: MediaFixtures
) -> None:
    run = r8_run(tmp_path, media, OTHER_DAY)
    add(run, target="C1", family="metadata", strength=20.0, **INTAKE)
    board = load_board(run)
    last = board.evidence[-1]
    edited = last.model_copy(update={"strength": 20.0, "strength_requested": None, "clamp": None})
    board = board.model_copy(update={"evidence": [*board.evidence[:-1], edited]})
    save_board(run, board, expected_revision=board.revision)
    result, _ = check_board(load_board(run), run)
    assert [v.code for v in result.violations] == ["STRENGTH_UNCLAMPED"]


# --- R-11b (ADR-0030 section 12.4) ------------------------------------------------------------


def test_a_reading_without_exiftool_signs_no_value(tmp_path: Path, media: MediaFixtures) -> None:
    """R-11b (a): the Pillow fallback can miss an AI declaration that would conflict."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject_files
    rec = record(store("Trusted", captured()), path=subject.path, sha256=subject.sha256)
    rec["metadata"]["extractor"] = "pillow"
    rec["metadata"]["exiftool_version"] = None
    # ADR-0032 Q2: a Pillow reading never replaces the run's exiftool record; another path.
    write_test_output(run, "intake/pillow.json", result(rec), schema="irr.intake/1")
    item = add(run, target="C1", direction="contradicts", family="c2pa",
               **{**INTAKE, "file": "intake/pillow.json"})  # fmt: skip
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_a_signed_time_the_match_cannot_read_takes_the_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11b (c), "every one outside the claim": a usable signed `when` outside the claim and a
    signed `DateTimeOriginal` without a zone (which could lie inside it) is no contradiction."""
    active = {**captured(), "signed_capture": signed(exif="2025:11:20 14:12:00")}
    run = signed_run(tmp_path, media, active)
    item = add(run, target="C1", direction="contradicts", family="c2pa", **INTAKE)
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_every_signed_time_outside_the_claim_keeps_the_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    active = {**captured(), "signed_capture": signed(exif="2025:11:21 14:12:00", offset="+08:00")}
    run = signed_run(tmp_path, media, active)
    item = add(run, target="C1", direction="contradicts", family="c2pa", **INTAKE)
    assert (item.strength, item.clamp) == (20.0, None)


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_keyframes_record_is_clamped_both_ways(
    tmp_path: Path, media: MediaFixtures, direction: str
) -> None:
    """R-11b (d): `irr.keyframes/1` is in the intake group; its container `creation_time` is
    no signed value."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    video = {
        "duration_s": 3.0, "width": 64, "height": 48, "codec": "h264", "fps": 25.0,
        "rotation": 0, "creation_time": {"text": "2025-11-20T06:12:00Z", "untrusted": True},
        "ffmpeg_version": "6.1.1",
    }  # fmt: skip
    keyframes = {"video": video, "frames": [], "dropped_duplicates": 0, "capped": False}
    rel = "intake/keyframes/0123abcd/keyframes.json"
    write_test_output(run, rel, keyframes, schema="irr.keyframes/1")
    item = add(run, target="C1", direction=direction, kind="read", family=None, strength=10.0,
               file=rel, pointer="/result/video", origin=None,
               quote="2025-11-20T06:12:00Z")  # fmt: skip
    assert (item.strength, item.clamp) == (2.0, "unsigned_value")


def test_the_intake_group_is_the_registered_one() -> None:
    """`board_model.INTAKE_GROUP_SCHEMAS` names every schema whose items count in the intake
    origin group (the model cannot import the registry)."""
    from irr_common.board_gates import all_registered_schemas, origin_group
    from irr_common.board_model import INTAKE_GROUP_SCHEMAS

    group = {s for s in all_registered_schemas() if origin_group(s) == "irr.intake/1"}
    assert group == INTAKE_GROUP_SCHEMAS


def test_the_exiftool_error_note_is_the_metadata_modules() -> None:
    """R-11c (C): the gate reads the note `irr_common.metadata` writes (the gate module may not
    import that module, which needs Pillow)."""
    from irr_common import intake_model, metadata

    assert intake_model.NOTE_EXIFTOOL_ERROR == metadata.NOTE_EXIFTOOL_ERROR


def test_a_two_file_board_spares_no_contradiction() -> None:
    """R-11c (B)."""
    fields: dict[str, Any] = {
        "family": "c2pa",
        "cited_schema": "irr.intake/1",
        "direction": "contradicts",
        "claim_kind": "time",
        "tags": [],
        "signs_value": True,
    }
    assert strength_clamp(**fields) is None
    assert strength_clamp(**fields, one_subject_file=False) == "unsigned_value"
