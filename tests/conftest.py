"""Shared pytest configuration.

Makes the skill's scripts directory importable, so tests can import `irr_common`
and individual script modules exactly as `uv run scripts/<name>.py` would, and makes
`scripts/dev` importable for tests of the developer tools.
"""

import hashlib
import json
import os
import shutil
import socket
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

from collections.abc import Iterator, Mapping, Sequence  # noqa: E402
from datetime import UTC, datetime  # noqa: E402
from typing import Any  # noqa: E402

import pytest  # noqa: E402
from hypothesis import settings  # noqa: E402
from irr_common import outputs  # noqa: E402
from irr_common import settings as irr_settings  # noqa: E402
from irr_common.board_gates import evaluate_gate_bytes, strict_gates_for_tests  # noqa: E402
from irr_common.board_model import Board, Evidence, GateTag  # noqa: E402
from irr_common.board_store import load_board  # noqa: E402
from irr_common.cli import BadInputError  # noqa: E402
from irr_common.envelope import (  # noqa: E402
    Envelope,
    InputRef,
    parse_any_envelope,
    write_envelope,
)
from irr_common.rundir import RunDir  # noqa: E402

from tests.fixtures.make_fixtures import MediaFixtures, make_all  # noqa: E402

# Property tests are deterministic in CI (GitHub Actions sets CI): a fixed seed per test and no
# example database, so a run is reproducible from the commit alone. Locally Hypothesis explores
# new examples on every run and replays saved failures from `.hypothesis/`. Loaded here, before
# test modules are imported, so their `@settings(...)` inherit it. HYPOTHESIS_PROFILE overrides.
# No profile has a per-example deadline: Hypothesis measures wall time, which a loaded machine or
# the other `pytest -n auto` workers stretch (examples of 25-130 ms took 270-390 ms in a full
# local run), so a deadline failed tests whose code was fine.
settings.register_profile("ci", derandomize=True, database=None, print_blob=True, deadline=None)
settings.register_profile("local", deadline=None)
settings.load_profile(
    os.environ.get("HYPOTHESIS_PROFILE") or ("ci" if os.environ.get("CI") else "local")
)


@pytest.fixture(autouse=True, scope="session")
def strict_gate_predicates() -> Iterator[None]:
    """A gate predicate returning a wrong type fails the test (M1-03) instead of warning."""
    strict_gates_for_tests(True)
    yield
    strict_gates_for_tests(False)


SETTINGS_ENV = (
    "XDG_CONFIG_HOME",
    "APPDATA",
    *(s.env_for(mode) for s in irr_settings.SETTINGS for mode in irr_settings.TABLES),
)


@pytest.fixture(scope="session")
def settings_sandbox(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """An empty home and working directory for the settings loader (M6-08)."""
    base = tmp_path_factory.mktemp("settings-sandbox")
    for name in ("home", "cwd", "config"):
        (base / name).mkdir()
    return base


@pytest.fixture(autouse=True)
def no_command_log(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer's `IRR_COMMAND_LOG` (M6-04) never receives the test suite's script calls."""
    monkeypatch.delenv("IRR_COMMAND_LOG", raising=False)


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, settings_sandbox: Path) -> None:
    """Tests never read the developer's own settings files or variables (M6-08 criterion 8).

    The loader's default home and working directory point at an empty sandbox; the variables
    that choose the user file or a setting are cleared in this process, and `XDG_CONFIG_HOME`
    and `APPDATA` point into the sandbox, so a script run as a subprocess finds no user file
    either. Every settings file read in this process must lie under pytest's temporary root:
    a read elsewhere fails the test.
    """
    for name in SETTINGS_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(settings_sandbox / "config"))
    monkeypatch.setenv("APPDATA", str(settings_sandbox / "config"))
    monkeypatch.setattr(
        irr_settings,
        "default_context",
        lambda: irr_settings.SettingsContext(
            environ=os.environ,
            home=settings_sandbox / "home",
            cwd=settings_sandbox / "cwd",
            platform=sys.platform,
        ),
    )
    root = settings_sandbox.parent.resolve()  # pytest's base temporary directory (tmp_path)
    real_read = irr_settings.read_settings_file

    def guarded_read(path: Path, shown: str) -> tuple[dict[str, object], str] | None:
        assert path.resolve().is_relative_to(root), f"a test read a real settings file: {path}"
        return real_read(path, shown)

    monkeypatch.setattr(irr_settings, "read_settings_file", guarded_read)


TEST_OUTPUT_CREATED_AT = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)


def write_test_output(
    run: RunDir,
    rel: str,
    result: Any,
    *,
    inputs: Sequence[InputRef] | None = None,
    schema: str = "irr.test/1",
    run_id: str | None = None,
    tool: str = "test",
) -> InputRef:
    """Write a test envelope at `rel` through `RunDir.write_output`, so it is a recorded output.

    `inputs` default to the board's subject files, so the output traces to the subject
    (ADR-0011); pass `inputs=[]` for a recorded output that does not trace. `run_id` defaults to
    the run's. The board only takes gate tags and `computed` evidence from such outputs.
    """
    refs = list(load_board(run).subject_files) if inputs is None else list(inputs)
    doc = Envelope[Any](
        schema_=schema,
        tool=tool,
        tool_version="0.0.0",
        created_at=TEST_OUTPUT_CREATED_AT,
        run_id=run.run_id if run_id is None else run_id,
        inputs=refs,
        params={},
        result=result,
    )
    return run.write_output(rel, doc)


def replace_test_output(
    run: RunDir,
    rel: str,
    result: Any,
    *,
    schema: str = "irr.test/1",
    inputs: Sequence[InputRef] | None = None,
) -> InputRef:
    """Write a test envelope of `schema` over the recorded output at `rel` and record it, past
    `RunDir.write_output`'s refusals to replace another schema's output (ADR-0028 Q5) or an
    output with one that drops a subject input (`RunDir.check_rerun`): the state
    a run written before that guard, or by hand, can hold. Returns the new reference."""
    doc = Envelope[Any](
        schema_=schema,
        tool="test",
        tool_version="0.0.0",
        created_at=TEST_OUTPUT_CREATED_AT,
        run_id=run.run_id,
        inputs=list(load_board(run).subject_files) if inputs is None else list(inputs),
        params={},
        result=result,
    )
    path = run.path / rel
    write_envelope(path, doc)
    return record_test_file(run, rel, path.read_bytes())


def msys_spellings(target: Path) -> list[str]:
    """Git Bash spellings that reach a script unconverted (`MSYS_NO_PATHCONV=1`, B-227): the
    drive form of `target` (`/c/<path>`; on Linux `/c` before the path, as Git Bash would show
    a run on drive C:) and a `/tmp/...` path that names no run. Neither leads into a run on any
    platform: Windows reads them as `\\c\\...` and `\\tmp\\...` on the current drive."""
    if target.drive:
        drive = "/" + target.drive[0].lower() + target.as_posix()[len(target.drive) :]
    else:
        drive = "/c" + target.as_posix()
    no_run = "/tmp/irr-no-such-run-b227/"  # noqa: S108 - a path that names no run
    return [drive, no_run + "/".join(target.parts[-2:])]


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


PAGE_URL = "https://example.com/page"  # derives origin domain:example.com


def record_fetch(
    run: RunDir,
    url: str,
    text: str | None = None,
    *,
    rel: str | None = None,
    requested_url: str | None = None,
    fetch_rel: str | None = None,
    redirects: Sequence[str] = (),
    claim_reviews: Sequence[Mapping[str, Any]] = (),
    list_text: bool = True,
) -> tuple[str, str]:
    """Make a fetched page's visible text: write `text` at `rel` (default
    `pages/<sha8>-<sha8 of url>.txt`; `text` None keeps the file already there) and record an
    `irr.fetch/1` output listing it with final URL `url` (requested `requested_url`, default
    `url`, redirected through `redirects` in order, M5-06), as `fetch.py` does (ADR-0015
    section 1), at `fetch_rel` (default
    `fetch/<sha12>.json`). Returns the `.txt` path and the fetch output's path (its one item is
    at `/result/items/0`).

    `claim_reviews` are the item's ClaimReview objects (`fetch_model.ClaimReview` as JSON, M9-07);
    with `list_text` False the item lists no visible text.

    The fetch output lists no inputs (a fetch does not trace to the subject); the board then
    derives the origin `domain:<registrable domain of url>` for every item citing the file, and
    a requested URL on another domain links the two for an origin merge.
    """
    from irr_common.fetch_model import ClaimReview, FetchedFile, FetchItem, FetchResult

    url_key = hashlib.sha256(url.encode()).hexdigest()[:8]
    if rel is None:
        assert text is not None, "a new page needs its text"
        rel = f"pages/{hashlib.sha256(text.encode()).hexdigest()[:8]}-{url_key}.txt"
    path = run.path / rel
    if text is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    data = path.read_bytes()
    listed = FetchedFile(path=rel, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data))
    item = FetchItem(
        requested_url=requested_url or url,
        final_url=url,
        outcome="fetched",
        status=200,
        content_type="text/html",
        kind="page",
        body=None,
        text=listed if list_text else None,
        text_truncated=False,
        sha1_base32=None,
        title=None,
        dates=[],
        attributions=[],
        ai_statements=[],
        image_urls=[],
        candidate=None,
        found_on=None,
        notes=[],
        redirects=list(redirects),
        claim_reviews=[ClaimReview.model_validate(review) for review in claim_reviews],
    )
    result = FetchResult(items=[item], rules_sha256="0" * 64, user_agent="test")
    key = f"{rel}|{listed.sha256}|{requested_url or url}|{url}" + "".join(
        f"|{r}" for r in redirects
    )
    if claim_reviews or not list_text:
        key += f"|{list_text}|{json.dumps(list(claim_reviews), sort_keys=True)}"
    fetch_rel = fetch_rel or f"fetch/{hashlib.sha256(key.encode()).hexdigest()[:12]}.json"
    write_test_output(
        run, fetch_rel, result.model_dump(mode="json"), inputs=[], schema="irr.fetch/1"
    )
    return rel, fetch_rel


def record_fetched_text(
    run: RunDir,
    url: str,
    text: str | None = None,
    *,
    rel: str | None = None,
    requested_url: str | None = None,
    redirects: Sequence[str] = (),
) -> str:
    """`record_fetch`, returning only the `.txt` path to cite in `read` evidence."""
    return record_fetch(run, url, text, rel=rel, requested_url=requested_url, redirects=redirects)[
        0
    ]


def write_page(
    run: RunDir, rel: str, text: str, encoding: str = "utf-8", *, url: str = PAGE_URL
) -> str:
    """Write `text` at `rel`; a `.txt` file is also recorded as fetched from `url`
    (`record_fetched_text`), so `read` items may quote it (ADR-0015 section 2). Other files
    (markup) stay unrecorded. Returns `rel`."""
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding=encoding)
    if rel.endswith(".txt"):
        record_fetched_text(run, url, rel=rel)
    return rel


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


@pytest.fixture(autouse=True)
def no_real_browser(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that starts a real browser, unless it is marked `live` (ADR-0019 section 8).

    Patches both `irr_common.browser.launch` and Playwright's own entry points
    (`sync_playwright`, `async_playwright`), so a name imported elsewhere cannot escape it.
    Tests replace `launch` with a fake session after this runs (`tests/test_browsersearch.py`).
    """
    if request.node.get_closest_marker("live") is not None:
        return

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test tried to start a real browser (mark it live)")

    from irr_common import browser

    monkeypatch.setattr(browser, "launch", refuse)
    try:
        import playwright.sync_api
    except ImportError:  # pragma: no cover - Playwright is a dev dependency
        return
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", refuse)
    import playwright.async_api

    monkeypatch.setattr(playwright.async_api, "async_playwright", refuse)


@pytest.fixture
def no_real_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make socket connections and DNS lookups fail loudly (M0-04, M3-07): a test using it
    proves that its code reaches no network, not even through a library."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test tried to open a real network connection")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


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
