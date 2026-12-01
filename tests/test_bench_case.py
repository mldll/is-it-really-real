"""Benchmark items and the frozen set (`scripts/dev/bench_case.py`, task M7-01, AC1 and AC2)."""

import copy
import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import bench_case
import pytest
from bench_case import KNOWN_LIMITS, BenchItem, BenchSet
from pydantic import ValidationError

from tests.conftest import REPO_ROOT

EXAMPLE = REPO_ROOT / "tests" / "fixtures" / "bench" / "example-case.json"


def example() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(EXAMPLE.read_text("utf-8"))
    return data


def changed(change: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    data = copy.deepcopy(example())
    change(data)
    return data


def write_item(cases: Path, data: dict[str, Any]) -> Path:
    case_dir: Path = cases / str(data["id"])
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "case.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return case_dir


def write_set(cases: Path, *ids: str) -> Path:
    items = [
        {"id": i, "sha256": hashlib.sha256((cases / i / "case.json").read_bytes()).hexdigest()}
        for i in ids
    ]
    path = cases / "bench-set.json"
    path.write_text(json.dumps({"set": "v1", "frozen_at": "2026-12-01", "items": items}), "utf-8")
    return path


def check(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    capsys.readouterr()
    code = bench_case.main(["check", *argv])
    out, err = capsys.readouterr()
    return code, out, err


# --- AC1: the item model ---------------------------------------------------------------------


def test_the_example_item_is_valid() -> None:
    item = BenchItem.model_validate(example())
    assert (item.id, item.split, item.kind) == ("bench-held-0001", "held", "out_of_context")
    assert item.expected.verdict == "OUT_OF_CONTEXT"


def test_the_example_uses_rfc_2606_domains_only() -> None:
    item = BenchItem.model_validate(example())
    urls = [m.url for m in item.media] + [f.url for f in item.factchecks]
    assert all(
        u.split("/")[2].endswith(("example.org", "example.net", "example.com")) for u in urls
    )
    assert item.post.platform.endswith("example.net")


@pytest.mark.parametrize(
    "field", ["id", "split", "kind", "media", "post", "prompt", "factchecks", "expected",
              "known_limits", "notes"],
)  # fmt: skip
def test_a_missing_field_is_rejected(field: str) -> None:
    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(lambda d: d.pop(field)))


@pytest.mark.parametrize(
    "path",
    [("post", "text"), ("post", "date"), ("expected", "rationale"), ("expected", "also_correct")],
)
def test_a_missing_nested_field_is_rejected(path: tuple[str, str]) -> None:
    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(lambda d: d[path[0]].pop(path[1])))


def test_unverified_is_never_expected() -> None:
    def change(d: dict[str, Any]) -> None:
        d["expected"]["verdict"] = "UNVERIFIED"

    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(change))


def test_unverified_is_never_also_correct() -> None:
    def change(d: dict[str, Any]) -> None:
        d["expected"]["also_correct"] = ["UNVERIFIED"]

    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(change))


def test_the_expected_verdict_in_also_correct_is_rejected() -> None:
    def change(d: dict[str, Any]) -> None:
        d["expected"]["also_correct"] = ["AI_GENERATED", "OUT_OF_CONTEXT"]

    with pytest.raises(ValidationError, match="also_correct must not hold the expected verdict"):
        BenchItem.model_validate(changed(change))


def test_another_decided_verdict_in_also_correct_is_accepted() -> None:
    def change(d: dict[str, Any]) -> None:
        d["expected"]["also_correct"] = ["AI_GENERATED"]

    assert BenchItem.model_validate(changed(change)).expected.also_correct == ["AI_GENERATED"]


def test_an_unknown_known_limit_is_rejected() -> None:
    def change(d: dict[str, Any]) -> None:
        d["known_limits"] = ["hard-item"]

    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(change))


@pytest.mark.parametrize("limit", KNOWN_LIMITS)
def test_every_listed_known_limit_is_accepted(limit: str) -> None:
    def change(d: dict[str, Any]) -> None:
        d["known_limits"] = [limit]

    assert BenchItem.model_validate(changed(change)).known_limits == [limit]


def test_the_closed_list_of_known_limits() -> None:
    assert KNOWN_LIMITS == (
        "video-no-clean-frame",
        "review-refuses-fetch",
        "rendition-mismatch",
        "colour-shifted-original",
        "no-earlier-copy-online",
        "review-in-other-language",
    )


@pytest.mark.parametrize(
    "sha", ["", "abc", "0B5D" + "0" * 60, "g" * 64, "0" * 63, "0" * 65], ids=repr
)
def test_a_bad_sha256_is_rejected(sha: str) -> None:
    def change(d: dict[str, Any]) -> None:
        d["media"][0]["sha256"] = sha

    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(change))


@pytest.mark.parametrize(
    ("key", "value"),
    [("split", "test"), ("split", "HELD"), ("kind", "satire"), ("kind", "")],
)
def test_an_unknown_split_or_kind_is_rejected(key: str, value: str) -> None:
    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(lambda d: d.__setitem__(key, value)))


def test_the_id_must_name_the_split() -> None:
    with pytest.raises(ValidationError, match="does not name split dev"):
        BenchItem.model_validate(changed(lambda d: d.__setitem__("split", "dev")))


def test_an_extra_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        BenchItem.model_validate(changed(lambda d: d.__setitem__("verdict", "AUTHENTIC")))


def test_an_account_handle_in_the_post_or_prompt_is_rejected() -> None:
    """Privacy (`cases/README.md`, "Rules"): handles are replaced by `[account]`."""

    def in_post(d: dict[str, Any]) -> None:
        d["post"]["text"] = "@someone said this is Valencia"

    def in_prompt(d: dict[str, Any]) -> None:
        d["prompt"] = "Is this real? Posted by @someone."

    for change in (in_post, in_prompt):
        with pytest.raises(ValidationError, match=r"\[account\]"):
            BenchItem.model_validate(changed(change))


def test_a_video_item_needs_a_video_file() -> None:
    with pytest.raises(ValidationError, match="type video"):
        BenchItem.model_validate(changed(lambda d: d.__setitem__("kind", "video")))


def test_a_set_with_a_duplicate_item_is_rejected() -> None:
    entry = {"id": "bench-held-0001", "sha256": "0" * 64}
    with pytest.raises(ValidationError):
        BenchSet.model_validate({"set": "v1", "frozen_at": "2026-12-01", "items": [entry, entry]})


# --- AC2: the check --------------------------------------------------------------------------


def test_a_valid_set_built_here_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cases = tmp_path / "cases"
    write_item(cases, example())
    dev = changed(lambda d: d.update({"id": "bench-dev-0001", "split": "dev"}))
    write_item(cases, dev)
    write_set(cases, "bench-held-0001", "bench-dev-0001")
    (cases / "bench-held-0001" / "README.md").write_text("Notes.\n", encoding="utf-8")
    code, out, err = check(capsys, "--cases", str(cases))
    assert code == 0, err
    assert "set v1 lists 2" in out
    code, _, err = check(capsys, "--cases", str(cases), "--set", str(cases / "bench-set.json"))
    assert code == 0, err


def test_an_edited_item_fails_its_hash(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cases = tmp_path / "cases"
    case_dir = write_item(cases, example())
    write_set(cases, "bench-held-0001")
    edited = changed(lambda d: d.__setitem__("notes", "edited after the run"))
    (case_dir / "case.json").write_text(json.dumps(edited, indent=2) + "\n", encoding="utf-8")
    code, _, err = check(capsys, "--cases", str(cases))
    assert code == 1
    assert "differs from the set's hash" in err
    assert "an item is never edited after its run; add a new item" in err


@pytest.mark.parametrize("name", ["photo.jpg", "page.html", "recorded"])
def test_a_file_other_than_case_json_or_readme_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str
) -> None:
    cases = tmp_path / "cases"
    case_dir = write_item(cases, example())
    write_set(cases, "bench-held-0001")
    if name == "recorded":
        (case_dir / name).mkdir()
    else:
        (case_dir / name).write_bytes(b"x")
    code, _, err = check(capsys, "--cases", str(cases))
    assert code == 1
    assert f"bench-held-0001/{name}: not allowed" in err


def test_an_invalid_item_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cases = tmp_path / "cases"
    write_item(cases, changed(lambda d: d["expected"].__setitem__("verdict", "UNVERIFIED")))
    code, _, err = check(capsys, "--cases", str(cases))
    assert code == 1
    assert "bench-held-0001/case.json" in err


def test_an_item_in_another_directory_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = tmp_path / "cases"
    case_dir = write_item(cases, example())
    case_dir.rename(cases / "bench-held-0002")
    code, _, err = check(capsys, "--cases", str(cases))
    assert code == 1
    assert "differs from the directory name" in err


def test_a_listed_item_that_is_missing_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = tmp_path / "cases"
    write_item(cases, example())
    set_path = write_set(cases, "bench-held-0001")
    data = json.loads(set_path.read_text("utf-8"))
    data["items"].append({"id": "bench-held-0002", "sha256": "0" * 64})
    set_path.write_text(json.dumps(data), encoding="utf-8")
    code, _, err = check(capsys, "--cases", str(cases))
    assert code == 1
    assert "bench-held-0002: listed in the set" in err


def test_an_unlisted_item_is_noted_not_failed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = tmp_path / "cases"
    write_item(cases, example())
    write_set(cases, "bench-held-0001")
    write_item(cases, changed(lambda d: d.__setitem__("id", "bench-held-0002")))
    code, out, err = check(capsys, "--cases", str(cases))
    assert code == 0, err
    assert "note: not in the set: bench-held-0002" in out


def test_the_repository_passes_without_a_set_file(capsys: pytest.CaptureFixture[str]) -> None:
    """M7-06 adds the set; until then the repository's (absent) items pass."""
    code, out, err = check(capsys)
    assert code == 0, err
    if not (REPO_ROOT / "cases" / "bench-set.json").exists():
        assert "no set file yet" in out


def test_a_missing_set_given_explicitly_is_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = check(capsys, "--cases", str(tmp_path), "--set", str(tmp_path / "none.json"))
    assert code == 2
    assert "no such file" in err


def test_no_subcommand_is_usage(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        bench_case.main([])
    assert exc.value.code == 2
