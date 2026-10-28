"""Tests for the system tool helpers in tests/conftest.py (task M2-09, ADR-0010).

A test that needs exiftool or ffmpeg skips where the tool is missing, except in CI, where
IRR_REQUIRE_TOOLS=1 turns the skip into a failure so a missing tool cannot hide a code path.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests.conftest import REQUIRE_TOOLS_ENV, need_tool, requires_tool

pytest_plugins = ["pytester"]

MISSING_MESSAGE = "exiftool is required in CI (IRR_REQUIRE_TOOLS=1) but not on PATH"

# The inner session sees neither this repository's conftest nor its hooks: the inner conftest
# re-exports the hooks that make `requires_tool` work, as the real one does. Importing
# `tests.conftest` works because `runpytest` runs in this process (not `runpytest_subprocess`).
INNER_CONFTEST = """
from tests.conftest import pytest_configure, pytest_runtest_setup  # noqa: F401
"""

INNER_TESTS = """
from tests.conftest import need_tool, requires_tool


@requires_tool("exiftool")
def test_marked():
    pass


def test_runtime():
    need_tool("exiftool")
"""


@pytest.fixture
def no_tools_on_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """PATH holds only an empty directory, so no system tool is found."""
    empty = tmp_path / "empty-bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))


@pytest.fixture
def inner(pytester: pytest.Pytester) -> pytest.Pytester:
    pytester.makeconftest(INNER_CONFTEST)
    pytester.makepyfile(test_inner=INNER_TESTS)
    return pytester


# AC1 and AC2: skip without the variable, fail with it


@pytest.mark.usefixtures("no_tools_on_path")
def test_missing_tool_skips_when_not_required(
    inner: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(REQUIRE_TOOLS_ENV, raising=False)
    result = inner.runpytest("-rs")
    result.assert_outcomes(skipped=2)
    result.stdout.fnmatch_lines(["*not installed: exiftool*"])


@pytest.mark.usefixtures("no_tools_on_path")
def test_missing_tool_fails_when_required(
    inner: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(REQUIRE_TOOLS_ENV, "1")
    result = inner.runpytest("-rfE")
    # The mark fails the test at setup (an error); need_tool fails it in its body.
    result.assert_outcomes(errors=1, failed=1)
    assert result.stdout.str().count(MISSING_MESSAGE) >= 2
    result.stdout.fnmatch_lines(["*ERROR at setup of test_marked*", MISSING_MESSAGE])
    result.stdout.fnmatch_lines(["*_ test_runtime _*", MISSING_MESSAGE])


@pytest.mark.usefixtures("no_tools_on_path")
def test_only_the_value_1_requires_tools(
    inner: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(REQUIRE_TOOLS_ENV, "0")
    inner.runpytest().assert_outcomes(skipped=2)


def test_present_tool_runs_and_need_tool_returns_its_path(
    inner: pytest.Pytester, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    tool = bin_dir / ("exiftool.exe" if sys.platform == "win32" else "exiftool")
    tool.write_text("", encoding="utf-8")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv(REQUIRE_TOOLS_ENV, "1")
    inner.runpytest().assert_outcomes(passed=2)
    assert Path(need_tool("exiftool")).resolve() == tool.resolve()


@pytest.mark.usefixtures("no_tools_on_path")
def test_requires_tool_names_every_missing_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(REQUIRE_TOOLS_ENV, "1")
    mark = requires_tool("ffmpeg", "ffprobe").mark
    assert mark.name == "requires_tool"
    assert mark.args == ("ffmpeg", "ffprobe")
    assert mark.kwargs["missing"] == (
        "ffmpeg is required in CI (IRR_REQUIRE_TOOLS=1) but not on PATH; "
        "ffprobe is required in CI (IRR_REQUIRE_TOOLS=1) but not on PATH"
    )
