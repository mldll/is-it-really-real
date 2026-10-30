"""Shared pytest configuration.

Makes the skill's scripts directory importable, so tests can import `irr_common`
and individual script modules exactly as `uv run scripts/<name>.py` would, and makes
`scripts/dev` importable for tests of the developer tools.
"""

import hashlib
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "is-it-really-real"
SCRIPTS_DIR = SKILL_DIR / "scripts"
DEV_SCRIPTS_DIR = REPO_ROOT / "scripts" / "dev"

# Skill scripts go first on sys.path, so they win over a dev module of the same name.
for path in (DEV_SCRIPTS_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from collections.abc import Iterator, Sequence  # noqa: E402
from datetime import UTC, datetime  # noqa: E402
from typing import Any  # noqa: E402

import pytest  # noqa: E402
from hypothesis import settings  # noqa: E402
from irr_common import outputs  # noqa: E402
from irr_common.board_gates import evaluate_gate_bytes, strict_gates_for_tests  # noqa: E402
from irr_common.board_model import Board, Evidence, GateTag  # noqa: E402
from irr_common.board_store import load_board  # noqa: E402
from irr_common.cli import BadInputError  # noqa: E402
from irr_common.envelope import Envelope, InputRef, parse_any_envelope  # noqa: E402
from irr_common.rundir import RunDir  # noqa: E402

from tests.fixtures.make_fixtures import MediaFixtures, make_all  # noqa: E402

# Property tests are deterministic in CI (GitHub Actions sets CI): a fixed seed per test and no
# example database, so a run is reproducible from the commit alone. Locally Hypothesis explores
# new examples on every run and replays saved failures from `.hypothesis/`. Loaded here, before
# test modules are imported, so their `@settings(...)` inherit it. HYPOTHESIS_PROFILE overrides.
settings.register_profile("ci", derandomize=True, database=None, print_blob=True)
settings.load_profile(
    os.environ.get("HYPOTHESIS_PROFILE") or ("ci" if os.environ.get("CI") else "default")
)


@pytest.fixture(autouse=True, scope="session")
def strict_gate_predicates() -> Iterator[None]:
    """A gate predicate returning a wrong type fails the test (M1-03) instead of warning."""
    strict_gates_for_tests(True)
    yield
    strict_gates_for_tests(False)


TEST_OUTPUT_CREATED_AT = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)


def write_test_output(
    run: RunDir,
    rel: str,
    result: Any,
    *,
    inputs: Sequence[InputRef] | None = None,
    schema: str = "irr.test/1",
    run_id: str | None = None,
) -> InputRef:
    """Write a test envelope at `rel` through `RunDir.write_output`, so it is a recorded output.

    `inputs` default to the board's subject files, so the output traces to the subject
    (ADR-0011); pass `inputs=[]` for a recorded output that does not trace. `run_id` defaults to
    the run's. The board only takes gate tags and `computed` evidence from such outputs.
    """
    refs = list(load_board(run).subject.files) if inputs is None else list(inputs)
    doc = Envelope[Any](
        schema_=schema,
        tool="test",
        tool_version="0.0.0",
        created_at=TEST_OUTPUT_CREATED_AT,
        run_id=run.run_id if run_id is None else run_id,
        inputs=refs,
        params={},
        result=result,
    )
    return run.write_output(rel, doc)


def record_test_file(run: RunDir, rel: str, data: bytes) -> InputRef:
    """Write `data` at `rel` and, if it is an `irr` envelope, record it in the output ledger.

    For tests whose cited bytes must be exact (forms `write_output` would not produce). The
    record names the bytes as written, as `RunDir.write_output` does.
    """
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    ref = InputRef(path=rel, sha256=hashlib.sha256(data).hexdigest())
    try:
        schema = str(parse_any_envelope(data, rel)["schema"])
    except BadInputError:
        return ref
    record = {"path": rel, "sha256": ref.sha256, "schema": schema, "tool": "test"}
    outputs.append_record(run, outputs.OutputRecord.model_validate({**record, "tool_version": "0"}))
    return ref


def gate_tags_in_temp_run(
    board: Board, cited: Sequence[tuple[Evidence, bytes]]
) -> dict[str, frozenset[GateTag]]:
    """Gate tags of items on a board built without a run: each item's bytes are written to its
    cited path in a temporary run named `board.run_id` and recorded (`record_test_file`), then
    evaluated as `check` does. An envelope traces when its `inputs` list a subject file of
    `board`. Items citing one path must cite the same bytes."""
    written: dict[str, bytes] = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / board.run_id
        path.mkdir()
        run = RunDir.open(path)
        for evidence, data in cited:
            if written.setdefault(evidence.file, data) != data:
                raise AssertionError(f"two items cite {evidence.file} with different bytes")
            if not (run.path / evidence.file).exists():
                record_test_file(run, evidence.file, data)
        return {e.id: evaluate_gate_bytes(data, e, board, run).tags for e, data in cited}


@pytest.fixture(scope="session")
def media(tmp_path_factory: pytest.TempPathFactory) -> MediaFixtures:
    """Synthetic media generated once per test session (see tests/fixtures/make_fixtures.py)."""
    return make_all(tmp_path_factory.mktemp("media"))


# System tools (exiftool, ffmpeg, ffprobe) are optional for local runs and cloud sessions, where a
# test that needs a missing tool skips. Both CI workflows install the tools and set this variable,
# so there a missing tool fails the test instead of hiding it as a skip (ADR-0010).
REQUIRE_TOOLS_ENV = "IRR_REQUIRE_TOOLS"
_REQUIRES_TOOL_MARK = "requires_tool"


def _tools_required() -> bool:
    return os.environ.get(REQUIRE_TOOLS_ENV) == "1"


def _missing_tool_message(name: str) -> str:
    return f"{name} is required in CI ({REQUIRE_TOOLS_ENV}=1) but not on PATH"


def requires_tool(*names: str) -> pytest.MarkDecorator:
    """Skip the test when a tool is missing; fail it instead when IRR_REQUIRE_TOOLS=1.

    Evaluated once, when the test module is collected (the PATH at that moment counts). A test
    that passes with this mark ran with every named tool on PATH; a skip means only that the tool
    was missing on this machine, not that the code path works without it. Without
    IRR_REQUIRE_TOOLS a missing tool gives `pytest.mark.skip`, not the `requires_tool` mark, so
    `-m requires_tool` selects different tests on different machines.
    """
    missing = [name for name in names if shutil.which(name) is None]
    if not missing:
        return pytest.mark.requires_tool(*names)
    if _tools_required():
        message = "; ".join(_missing_tool_message(name) for name in missing)
        return pytest.mark.requires_tool(*names, missing=message)
    return pytest.mark.skip(reason=f"not installed: {', '.join(missing)}")


def need_tool(name: str) -> str:
    """Return the tool's path; pytest.skip / pytest.fail by the same rule as `requires_tool`.

    For tests that find out at runtime which tool they need. The path comes from
    `shutil.which`, so it is the executable the skill's scripts would run, not a verified one.
    """
    path = shutil.which(name)
    if path is not None:
        return path
    if _tools_required():
        pytest.fail(_missing_tool_message(name), pytrace=False)
    pytest.skip(f"not installed: {name}")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        f"{_REQUIRES_TOOL_MARK}(*names): needs system tools; set by tests.conftest.requires_tool",
    )


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Fail a test whose `requires_tool` mark found a tool missing while IRR_REQUIRE_TOOLS=1."""
    for mark in item.iter_markers(_REQUIRES_TOOL_MARK):
        if "missing" in mark.kwargs:
            pytest.fail(str(mark.kwargs["missing"]), pytrace=False)
