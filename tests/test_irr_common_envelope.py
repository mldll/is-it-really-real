"""Tests for irr_common.envelope (M0-03 acceptance criterion 4)."""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from irr_common import envelope as envelope_mod
from irr_common.cli import BadInputError
from irr_common.envelope import (
    Envelope,
    InputRef,
    NetworkLog,
    NetworkRequest,
    read_any_envelope,
    read_envelope,
    utc_now,
    write_envelope,
)
from pydantic import BaseModel, ValidationError


class DemoResult(BaseModel):
    score: float
    labels: list[str]


def make_envelope(**overrides: Any) -> Envelope[DemoResult]:
    fields: dict[str, Any] = {
        "schema": "irr.demo/1",
        "tool": "demo",
        "tool_version": "0.1.0",
        "created_at": datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        "run_id": "20260102T030405Z-1a2b3c4d",
        "inputs": [InputRef(path="input/subject.jpg", sha256="ab" * 32)],
        "params": {"top": 20, "mode": "fast", "nested": {"a": [1, None, True]}},
        "network": NetworkLog(
            used=True,
            requests=[
                NetworkRequest(
                    method="GET",
                    url="https://example.org/x",
                    status=200,
                    from_cache=True,
                    bytes=12,
                    sha256="cd" * 32,
                )
            ],
        ),
        "warnings": ["Grüße"],
        "result": DemoResult(score=0.5, labels=["a", "b"]),
    }
    fields.update(overrides)
    return Envelope[DemoResult].model_validate(fields)


def test_envelope_round_trips(tmp_path: Path) -> None:
    env = make_envelope()
    path = tmp_path / "out.json"
    write_envelope(path, env)
    loaded = read_envelope(path, DemoResult)
    assert loaded == env
    assert isinstance(loaded.result, DemoResult)


def test_envelope_json_layout(tmp_path: Path) -> None:
    path = tmp_path / "out.json"
    write_envelope(path, make_envelope())
    text = path.read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["schema"] == "irr.demo/1"
    assert "schema_" not in data
    assert data["created_at"] == "2026-01-02T03:04:05Z"
    assert list(data) == sorted(data)
    assert "Grüße" in text
    assert text.endswith("}\n")


def test_created_at_is_normalised_to_utc_z() -> None:
    plus_two = timezone(timedelta(hours=2))
    env = make_envelope(created_at=datetime(2026, 1, 2, 5, 4, 5, tzinfo=plus_two))
    dumped = env.model_dump(mode="json", by_alias=True)
    assert dumped["created_at"] == "2026-01-02T03:04:05Z"
    parsed = make_envelope(created_at="2026-01-02T03:04:05Z")
    assert parsed.created_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


@pytest.mark.parametrize("schema", ["irr.demo", "demo/1", "irr.Demo/1", "irr.demo/x", ""])
def test_invalid_schema_string_rejected(schema: str) -> None:
    with pytest.raises(ValidationError):
        make_envelope(schema=schema)


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValidationError):
        make_envelope(created_at=datetime(2026, 1, 2, 3, 4, 5))
    with pytest.raises(ValidationError):
        make_envelope(created_at="2026-01-02T03:04:05")


@pytest.mark.parametrize(
    "field",
    ["schema", "tool", "tool_version", "created_at", "run_id", "inputs", "params", "result"],
)
def test_missing_field_rejected(field: str) -> None:
    data = make_envelope().model_dump(mode="json", by_alias=True)
    del data[field]
    with pytest.raises(ValidationError):
        Envelope[DemoResult].model_validate(data)


def test_unknown_field_rejected() -> None:
    data = make_envelope().model_dump(mode="json", by_alias=True)
    data["surprise"] = 1
    with pytest.raises(ValidationError):
        Envelope[DemoResult].model_validate(data)


def test_read_envelope_rejects_wrong_result(tmp_path: Path) -> None:
    path = tmp_path / "out.json"
    data = make_envelope().model_dump(mode="json", by_alias=True)
    data["result"] = {"score": "not a number", "labels": []}
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(BadInputError, match=r"out\.json"):
        read_envelope(path, DemoResult)


def test_read_envelope_rejects_invalid_json(tmp_path: Path) -> None:
    path = tmp_path / "broken.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(BadInputError, match=r"broken\.json"):
        read_envelope(path, DemoResult)
    with pytest.raises(BadInputError):
        read_any_envelope(tmp_path / "missing.json")


def test_read_any_envelope_leaves_result_as_dict(tmp_path: Path) -> None:
    path = tmp_path / "out.json"
    write_envelope(path, make_envelope())
    data = read_any_envelope(path)
    assert data["result"] == {"score": 0.5, "labels": ["a", "b"]}
    assert data["schema"] == "irr.demo/1"

    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["schema"] = "bad"
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(BadInputError):
        read_any_envelope(path)


def test_utc_now_is_aware_utc_without_microseconds() -> None:
    now = utc_now()
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)
    assert now.microsecond == 0


def test_utc_now_can_be_monkeypatched(monkeypatch: pytest.MonkeyPatch) -> None:
    fixed = datetime(2030, 5, 6, 7, 8, 9, tzinfo=UTC)
    monkeypatch.setattr(envelope_mod, "utc_now", lambda: fixed)
    assert envelope_mod.utc_now() == fixed


@pytest.mark.parametrize("run_id", ["latest", "20260102T030405Z-1A2B3C4D", ""])
def test_invalid_run_id_rejected(run_id: str) -> None:
    with pytest.raises(ValidationError):
        make_envelope(run_id=run_id)


def test_run_id_may_be_null() -> None:
    assert make_envelope(run_id=None).run_id is None


@pytest.mark.parametrize(
    "path", ["/abs/x.jpg", "../x.jpg", "input/../../x", "input\\x.jpg", "", "input//x"]
)
def test_input_ref_path_must_be_relative_posix(path: str) -> None:
    with pytest.raises(ValidationError):
        InputRef(path=path, sha256="ab" * 32)


def test_input_ref_sha256_must_be_lowercase_hex() -> None:
    with pytest.raises(ValidationError):
        InputRef(path="input/x.jpg", sha256="AB" * 32)


# --- M5-08 (N-7): one nesting limit on every interpreter --------------------------------------


def nested(depth: int) -> bytes:
    return ("[" * depth + "1" + "]" * depth).encode()


def test_the_limit_is_far_below_what_any_supported_interpreter_parses() -> None:
    """CPython 3.11's `json.loads` stops at about 995 levels, 3.12 and 3.13 on Windows at about
    3,000 (M5-07); the board walks a record with two frames per level. The deepest real JSON
    the repository held in M5-08 was 10 levels."""
    assert 10 < envelope_mod.MAX_JSON_DEPTH <= 200


@pytest.mark.parametrize(
    ("data", "exceeds"),
    [
        (nested(envelope_mod.MAX_JSON_DEPTH), False),
        (nested(envelope_mod.MAX_JSON_DEPTH + 1), True),
        (b'{"a": {"b": [1, {"c": []}]}}', False),
        (b'"' + b"[" * 5000 + b'"', False),  # brackets inside a string do not count
        (b'["\\"' + b"[" * 5000 + b'"]', False),  # an escaped quote does not end the string
        (
            b'["\\\\"' + nested(envelope_mod.MAX_JSON_DEPTH) + b"]",
            True,
        ),  # an escaped backslash does
        (b"{" * 300, True),  # unbalanced: still too deep
        (b"", False),
    ],
)
def test_json_depth_exceeds(data: bytes, exceeds: bool) -> None:
    assert envelope_mod.json_depth_exceeds(data, envelope_mod.MAX_JSON_DEPTH) is exceeds


def test_parse_json_bytes_refuses_nesting_past_the_limit_with_one_message() -> None:
    limit = envelope_mod.MAX_JSON_DEPTH
    assert envelope_mod.parse_json_bytes(nested(limit), "x.json") is not None
    for depth in (limit + 1, 900, 3000, 100_000):  # every depth, on every interpreter
        with pytest.raises(BadInputError, match=r"x\.json: not valid JSON: nested too deeply"):
            envelope_mod.parse_json_bytes(nested(depth), "x.json")


# --- M11-08: the same limit for `params`, on every platform ------------------------------------


def nested_params(depth: int) -> dict[str, Any]:
    """`params` nested `depth` levels deep, itself counted, in objects and lists by turns."""
    value: Any = 1
    for level in range(depth - 1):
        value = {"a": value} if level % 2 else [value]
    return {"x": value}


def envelope_file(path: Path, params: dict[str, Any]) -> Path:
    data = make_envelope().model_dump(mode="json", by_alias=True)
    path.write_text(json.dumps({**data, "params": params}), encoding="utf-8")
    return path


def test_params_nested_to_the_limit_are_read(tmp_path: Path) -> None:
    params = nested_params(envelope_mod.MAX_JSON_DEPTH - 1)  # the envelope is one level more
    path = envelope_file(tmp_path / "out.json", params)
    assert read_any_envelope(path)["params"] == params
    assert read_envelope(path, DemoResult).params == params


def test_params_nested_past_the_limit_are_refused(tmp_path: Path) -> None:
    deepest = nested_params(envelope_mod.MAX_JSON_DEPTH)
    assert make_envelope(params=deepest).params == deepest
    path = envelope_file(tmp_path / "out.json", nested_params(envelope_mod.MAX_JSON_DEPTH))
    for read in (read_any_envelope, lambda file: read_envelope(file, DemoResult)):
        with pytest.raises(BadInputError, match="nested too deeply"):
            read(path)
    with pytest.raises(ValidationError, match="nested too deeply"):
        make_envelope(params=nested_params(envelope_mod.MAX_JSON_DEPTH + 1))


def held_by_itself() -> list[Any]:
    loop: list[Any] = []
    loop.append(loop)
    return loop


@pytest.mark.parametrize(
    "value",
    [
        *(Path("x.jpg"), b"x", {1, 2}, (1, 2), datetime(2026, 1, 2, tzinfo=UTC), object()),
        *({1: "x"}, {None: "x"}, {"a": [{"b": {2: "x"}}]}, [[Path("x.jpg")]], held_by_itself()),
    ],
    ids=lambda value: type(value).__name__,
)
def test_params_that_json_cannot_hold_are_refused(value: object) -> None:
    with pytest.raises(ValidationError, match="params"):
        make_envelope(params={"x": value})


@pytest.mark.parametrize("params", [[], "x", 1, None, {1: "x"}])
def test_params_must_be_a_json_object(params: object) -> None:
    with pytest.raises(ValidationError, match="params"):
        make_envelope(params=params)


def test_params_are_the_envelopes_own() -> None:
    given: dict[str, Any] = {"a": [1, {"b": 2}]}
    envelope = make_envelope(params=given)
    given["a"][1]["b"] = 3
    assert envelope.params == {"a": [1, {"b": 2}]}
