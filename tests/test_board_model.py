"""Tests for irr_common.board_model and irr_common.board_store (task M1-01).

Model-level parts of acceptance criteria 2-5; the CLI side is in test_board_cli_basic.py.
"""

import math
from datetime import UTC, datetime, timedelta, timezone
from json import loads as json_loads
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_model import (
    Board,
    Claim,
    Evidence,
    OriginMerge,
    PlaceValue,
    Subject,
    TimeValue,
    add_claim,
    next_id,
    parse_claim_value,
)
from irr_common.board_store import BOARD_FILE, BOARD_SCHEMA, load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText, read_any_envelope
from irr_common.rundir import RunDir
from pydantic import ValidationError

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    path = tmp_path / RUN_ID
    path.mkdir()
    return RunDir.open(path)


def make_board(run_id: str = RUN_ID, **overrides: Any) -> Board:
    fields: dict[str, Any] = {
        "mode": "media",
        "run_id": run_id,
        "revision": 0,
        "subject": Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flooded street in city X on 1 March 2026"),
        ),
        "claims": [],
        "evidence": [],
        "merges": [],
    }
    fields.update(overrides)
    return Board.model_validate(fields)


def evidence_fields(**overrides: Any) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "id": "E1",
        "target": "C1",
        "direction": "supports",
        "kind": "read",
        "strength": 4.0,
        "file": "pages/abc.txt",
        "file_sha256": SHA,
        "cited_schema": None,
        "quote": "the photo was taken on 1 March",
        "origin": "domain:example.com",
        "why": "The page dates the photo to 1 March.",
    }
    fields.update(overrides)
    return fields


# --- TimeValue (AC3) ---------------------------------------------------------------------------


def test_time_value_normalises_to_utc() -> None:
    value = TimeValue.model_validate(
        {"start": "2026-03-01T10:00:00+02:00", "end": "2026-03-01T12:00:00Z"}
    )
    assert value.start == datetime(2026, 3, 1, 8, tzinfo=UTC)
    assert value.model_dump(mode="json") == {
        "start": "2026-03-01T08:00:00Z",
        "end": "2026-03-01T12:00:00Z",
        "offset": "+02:00",  # M6-16: the offset start was given in, for display
    }


def test_time_value_allows_an_instant() -> None:
    value = TimeValue.model_validate({"start": "2026-03-01T08:00:00Z", "end": "2026-03-01T08:00Z"})
    assert value.start == value.end


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ({"start": "2026-03-01T08:00:00", "end": "2026-03-01T09:00:00Z"}, "timezone"),
        ({"start": "2026-03-02T00:00:00Z", "end": "2026-03-01T00:00:00Z"}, "start must not be"),
        ({"start": 0, "end": "2026-03-01T00:00:00Z"}, "ISO-8601 string"),
        ({"start": "2026-03-01T00:00:00Z"}, "end"),
        ({"start": "yesterday", "end": "2026-03-01T00:00:00Z"}, "start"),
        ({"start": "2026-03-01T00:00Z", "end": "2026-03-01T00:00Z", "tz": "x"}, "tz"),
        ({"start": "0001-01-01T00:00:00+01:00", "end": "2026-03-01T00:00Z"}, "out of range"),
        ({"start": "2026-03-01T00:00Z", "end": "9999-12-31T23:00:00-05:00"}, "out of range"),
    ],
)
def test_time_value_rejects(raw: dict[str, Any], message: str) -> None:
    with pytest.raises(BadInputError) as exc:
        parse_claim_value("time", raw)
    assert message in exc.value.message


# --- PlaceValue (AC3) --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    [
        {"lat": 48.85, "lon": 2.35, "radius_m": 500},
        {"name": "Paris"},
        {"lat": -90, "lon": 180, "radius_m": 0.5, "name": "edge"},
    ],
)
def test_place_value_accepts(raw: dict[str, Any]) -> None:
    value = parse_claim_value("place", raw)
    assert isinstance(value, PlaceValue)


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ({"lat": 90.5, "lon": 0, "radius_m": 10}, "lat"),
        ({"lat": -91, "lon": 0, "radius_m": 10}, "lat"),
        ({"lat": 0, "lon": 181, "radius_m": 10}, "lon"),
        ({"lat": 0, "lon": 0, "radius_m": 0}, "radius_m"),
        ({"lat": 0, "lon": 0, "radius_m": -5}, "radius_m"),
        ({}, "lat, lon and radius_m, or a name"),
        ({"lat": 1.0, "lon": 2.0}, "lat, lon and radius_m"),
        ({"name": "   "}, "name"),
        ({"lat": "1", "lon": 2, "radius_m": 3}, "lat"),
        ({"lat": True, "lon": 2, "radius_m": 3}, "lat"),
        ({"lat": math.nan, "lon": 2, "radius_m": 3}, "lat"),
        ({"lat": 1, "lon": 2, "radius_m": math.inf}, "radius_m"),
    ],
)
def test_place_value_rejects(raw: dict[str, Any], message: str) -> None:
    with pytest.raises(BadInputError) as exc:
        parse_claim_value("place", raw)
    assert message in exc.value.message


# --- Claims (AC3, AC4) -------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["event", "source", "other"])
def test_value_not_allowed_for_kind(kind: str) -> None:
    with pytest.raises(BadInputError) as exc:
        parse_claim_value(kind, {"name": "x"})  # type: ignore[arg-type]
    assert f"kind {kind} takes no value" in exc.value.message


def test_value_optional_for_every_kind() -> None:
    for kind in ("time", "place", "event", "source", "other"):
        assert parse_claim_value(kind, None) is None


def test_claim_text_limit_is_300_characters() -> None:
    board = make_board()
    board, claim = add_claim(board, "other", "x" * 300, None)
    assert len(claim.text) == 300
    with pytest.raises(BadInputError) as exc:
        add_claim(board, "other", "y" * 301, None)
    assert "300" in exc.value.message


@pytest.mark.parametrize("text", ["", "   \n\t"])
def test_claim_text_must_not_be_blank(text: str) -> None:
    with pytest.raises(BadInputError):
        add_claim(make_board(), "other", text, None)


def test_claim_rejects_value_of_the_wrong_kind() -> None:
    place = PlaceValue(name="Paris")
    with pytest.raises(ValidationError, match="kind time"):
        Claim(id="C1", kind="time", text="t", value=place)
    with pytest.raises(ValidationError, match="kind event"):
        Claim(id="C1", kind="event", text="t", value=place)


def test_add_claim_assigns_ids_in_order_and_does_not_mutate() -> None:
    board = make_board()
    board1, c1 = add_claim(board, "time", "The photo was taken on 2026-03-01.", None)
    board2, c2 = add_claim(board1, "place", "The photo was taken in city X.", PlaceValue(name="X"))
    assert (c1.id, c2.id) == ("C1", "C2")
    assert board.claims == []
    assert [c.id for c in board2.claims] == ["C1", "C2"]
    assert board2.revision == board.revision  # only save_board changes the revision


# --- next_id (AC2) -----------------------------------------------------------------------------


def test_next_id() -> None:
    assert next_id("C", []) == "C1"
    assert next_id("C", ["C1", "C2"]) == "C3"
    assert next_id("C", ["C2", "C10", "C3"]) == "C11"
    assert next_id("E", ["C1", "C2", "E1"]) == "E2"
    assert next_id("C", ["E5"]) == "C1"


# --- Board and other models --------------------------------------------------------------------


def test_board_rejects_duplicate_claim_ids() -> None:
    claim = Claim(id="C1", kind="other", text="t", value=None)
    with pytest.raises(ValidationError, match="duplicate claim ID"):
        make_board(claims=[claim, claim])


def test_board_rejects_duplicate_evidence_ids() -> None:
    item = Evidence.model_validate(evidence_fields())
    with pytest.raises(ValidationError, match="duplicate evidence ID"):
        make_board(evidence=[item, item])


def test_board_rejects_malformed_ids() -> None:
    with pytest.raises(ValidationError):
        Claim(id="C0", kind="other", text="t", value=None)
    with pytest.raises(ValidationError):
        Claim(id="X1", kind="other", text="t", value=None)


def test_subject_needs_files_inside_input() -> None:
    context = UntrustedText(text="")
    with pytest.raises(ValidationError):
        Subject(files=[], claimed_context=context)
    with pytest.raises(ValidationError, match="input/"):
        Subject(files=[InputRef(path="pages/a.jpg", sha256=SHA)], claimed_context=context)
    ref = InputRef(path="input/a.jpg", sha256=SHA)
    with pytest.raises(ValidationError, match="duplicate"):
        Subject(files=[ref, ref], claimed_context=context)


def test_claimed_context_is_untrusted_and_limited() -> None:
    ref = InputRef(path="input/a.jpg", sha256=SHA)
    subject = Subject(files=[ref], claimed_context=UntrustedText(text="x" * 2000))
    assert subject.model_dump(mode="json")["claimed_context"]["untrusted"] is True
    with pytest.raises(ValidationError, match="2000"):
        Subject(files=[ref], claimed_context=UntrustedText(text="x" * 2001))


def test_evidence_model_accepts_section_3_fields() -> None:
    item = Evidence.model_validate(
        evidence_fields(
            kind="computed",
            strength=20.0,
            strength_requested=50.0,
            file="match/match.json",
            cited_schema="irr.match/1",
            pointer="/candidates/0",
            quote=None,
            family="match",
            target="H:manipulated",
            gate_tags=["NEAR_DUP", "LOCAL_EDIT", "NEAR_DUP"],
        )
    )
    assert item.gate_tags == ["LOCAL_EDIT", "NEAR_DUP"]  # sorted, unique


@pytest.mark.parametrize(
    "overrides",
    [
        {"strength": math.nan},
        {"strength": math.inf},
        {"strength": 0.5},
        {"target": "H:unknown"},
        {"target": "C0"},
        {"direction": "maybe"},
        {"kind": "rumour"},
        {"file": "../outside.txt"},
        {"file": "/etc/passwd"},
        {"why": ""},
        {"why": "x" * 501},
        {"pointer": "no-leading-slash"},
        {"file_sha256": "abc"},
        {"cited_schema": "match"},  # not an irr schema name
        {"kind": "computed", "family": "match", "quote": None},  # computed without cited_schema
    ],
)
def test_evidence_model_rejects(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Evidence.model_validate(evidence_fields(**overrides))


def test_origin_merge_serialises_from_as_from() -> None:
    merge = OriginMerge.model_validate(
        {
            "into": "domain:a.com",
            "from": "domain:b.com",
            "file": "pages/b.txt",
            "file_sha256": SHA,
            "why": "b.com republishes a.com",
        }
    )
    assert merge.from_ == "domain:b.com"
    assert merge.model_dump(mode="json", by_alias=True)["from"] == "domain:b.com"


# --- board_store: save, load, revisions (AC5, AC6) ---------------------------------------------


def test_first_save_writes_revision_1_envelope(run: RunDir) -> None:
    saved = save_board(run, make_board(), expected_revision=0)
    assert saved.revision == 1
    data = read_any_envelope(run.path / BOARD_FILE)
    assert data["schema"] == BOARD_SCHEMA == "irr.board/1"
    assert data["tool"] == "board"
    assert data["run_id"] == RUN_ID
    assert data["result"]["revision"] == 1
    assert data["inputs"] == [{"path": "input/subject.jpg", "sha256": SHA}]
    assert load_board(run) == saved


def test_each_save_increments_revision(run: RunDir) -> None:
    board = save_board(run, make_board(), expected_revision=0)
    board, _ = add_claim(board, "other", "A claim.", None)
    board = save_board(run, board, expected_revision=board.revision)
    assert board.revision == 2
    assert load_board(run).revision == 2


@pytest.mark.parametrize("stale", [0, 2, 5])
def test_stale_expected_revision_is_refused_and_file_unchanged(run: RunDir, stale: int) -> None:
    board = save_board(run, make_board(), expected_revision=0)
    before = (run.path / BOARD_FILE).read_bytes()
    edited, _ = add_claim(board, "other", "A claim.", None)
    with pytest.raises(BadInputError, match="revision"):
        save_board(run, edited, expected_revision=stale)
    assert (run.path / BOARD_FILE).read_bytes() == before


def test_concurrent_edit_is_detected(run: RunDir) -> None:
    base = save_board(run, make_board(), expected_revision=0)
    first, _ = add_claim(base, "other", "First writer.", None)
    second, _ = add_claim(base, "other", "Second writer.", None)
    save_board(run, first, expected_revision=base.revision)
    with pytest.raises(BadInputError, match="changed since it was loaded"):
        save_board(run, second, expected_revision=base.revision)
    assert [c.text for c in load_board(run).claims] == ["First writer."]


def test_save_refuses_a_board_of_another_run(run: RunDir) -> None:
    with pytest.raises(BadInputError, match="run"):
        save_board(run, make_board(run_id="20260304T050607Z-ffffffff"), expected_revision=0)
    assert not (run.path / BOARD_FILE).exists()


def test_load_without_board_says_how_to_create_one(run: RunDir) -> None:
    with pytest.raises(BadInputError) as exc:
        load_board(run)
    assert "board.py init" in (exc.value.hint or "")


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(schema="irr.intake/1"),
        lambda d: d.update(run_id="20260304T050607Z-ffffffff"),
        lambda d: d["result"].update(run_id="20260304T050607Z-ffffffff"),
        lambda d: d["result"].update(revision=0),
        lambda d: d["result"].update(unknown_field=1),
    ],
)
def test_load_rejects_invalid_board(run: RunDir, mutate: Any) -> None:
    import json

    save_board(run, make_board(), expected_revision=0)
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    mutate(data)
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(BadInputError):
        load_board(run)


def test_load_rejects_board_json_symlink(run: RunDir, tmp_path: Path) -> None:
    real = tmp_path / "elsewhere.json"
    save_board(run, make_board(), expected_revision=0)
    (run.path / BOARD_FILE).replace(real)
    try:
        (run.path / BOARD_FILE).symlink_to(real)
    except OSError:
        pytest.skip("cannot create symlinks here (on Windows: needs Developer Mode)")
    with pytest.raises(BadInputError, match="regular file"):
        load_board(run)
    with pytest.raises(BadInputError, match="regular file"):
        save_board(run, make_board(), expected_revision=1)


def test_save_and_load_round_trip_with_claim_values(run: RunDir) -> None:
    board = make_board()
    time_value = TimeValue(
        start=datetime(2026, 3, 1, 10, tzinfo=timezone(timedelta(hours=2))),
        end=datetime(2026, 3, 1, 23, 59, tzinfo=UTC),
    )
    board, _ = add_claim(board, "time", "Taken on 1 March 2026.", time_value)
    board, _ = add_claim(board, "place", "Taken in X.", PlaceValue(lat=1, lon=2, radius_m=3))
    board, _ = add_claim(board, "event", "Shows the flood.", None)
    saved = save_board(run, board, expected_revision=0)
    loaded = load_board(run)
    assert loaded == saved
    assert isinstance(loaded.claims[0].value, TimeValue)
    assert isinstance(loaded.claims[1].value, PlaceValue)
    assert loaded.claims[2].value is None


def test_untrusted_text_rejects_lone_surrogates() -> None:
    with pytest.raises(ValidationError, match="not valid Unicode"):
        UntrustedText(text="bad \udcff byte")


def test_save_refuses_unencodable_text_and_writes_nothing(run: RunDir) -> None:
    # Validated fields already reject lone surrogates; model_copy skips validation, so the
    # guard in save_board is the last line of defence.
    board, claim = add_claim(make_board(), "other", "ok", None)
    bad = claim.model_copy(update={"text": json_loads('"bad \\udcff"')})
    board = board.model_copy(update={"claims": [bad]})
    with pytest.raises(BadInputError, match="not valid Unicode"):
        save_board(run, board, expected_revision=0)
    assert list(run.path.iterdir()) == []
