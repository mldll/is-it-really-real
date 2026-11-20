"""Tests for the board walkthrough demo (task M1-08), by acceptance criterion.

AC1: `scripts/dev/board_demo.py` runs offline in under 10 seconds of CPU time and reproduces
the outputs in `docs/BOARD-WALKTHROUGH.md` exactly, ignoring timestamps and run IDs.
AC2: the document ends with the rule questions, each with the current value, the trade-off and
the maintainer's decision (recorded at the M1 close, when the walkthrough became a durable doc).
"""

import re
import socket
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import board_demo
import pytest
from irr_common.board_gates import clear_gates_for_tests

REPO_ROOT = Path(__file__).resolve().parent.parent
DEMO = REPO_ROOT / "scripts" / "dev" / "board_demo.py"
WALKTHROUGH = REPO_ROOT / "docs" / "BOARD-WALKTHROUGH.md"
BLOCK_RE = re.compile(r"<!-- demo-output: scenario (\d+) -->\n```text\n(.*?)\n```", re.DOTALL)
RUN_ID_RE = re.compile(r"\b[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\b")
CREATED_AT_RE = re.compile(r'"created_at": "[^"]*"')


@pytest.fixture(autouse=True)
def demo_gates() -> Iterator[None]:
    clear_gates_for_tests()
    yield
    clear_gates_for_tests()


def normalise(text: str) -> str:
    """Replace run IDs and envelope timestamps, which AC1 ignores; drop trailing whitespace.

    Dates inside the data (a claim's value, a copy's `first_seen`) are compared as they are:
    they are what the scenarios are about.
    """
    text = RUN_ID_RE.sub("<run-id>", text)
    text = CREATED_AT_RE.sub('"created_at": "<timestamp>"', text)
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def documented_blocks() -> dict[int, str]:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    return {int(number): block for number, block in BLOCK_RE.findall(text)}


def demo_output(capsys: pytest.CaptureFixture[str], *argv: str) -> str:
    capsys.readouterr()
    assert board_demo.main(list(argv)) == 0
    return capsys.readouterr().out


def test_ac1_document_has_one_output_block_per_scenario() -> None:
    assert sorted(documented_blocks()) == [s.number for s in board_demo.SCENARIOS]


@pytest.mark.parametrize("scenario", board_demo.SCENARIOS, ids=lambda s: f"scenario{s.number}")
def test_ac1_document_reproduces_demo_output(
    scenario: board_demo.Scenario, capsys: pytest.CaptureFixture[str]
) -> None:
    out = demo_output(capsys, "--scenario", str(scenario.number))
    documented = documented_blocks()[scenario.number]
    assert normalise(documented) == normalise(out), (
        f"walkthrough block {scenario.number} is stale: paste the output of "
        f"`uv run python scripts/dev/board_demo.py --scenario {scenario.number}`"
    )


def test_ac1_full_run_is_the_scenarios_in_order(capsys: pytest.CaptureFixture[str]) -> None:
    out = demo_output(capsys)
    blocks = documented_blocks()
    expected = "\n\n".join(blocks[s.number] for s in board_demo.SCENARIOS)
    assert normalise(out) == normalise(expected)


def test_ac1_demo_runs_offline(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("board_demo opened a network connection")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    out = demo_output(capsys)
    assert out.count("=== Scenario ") == len(board_demo.SCENARIOS)


# Runs the demo as a script in its own interpreter and reports that interpreter's CPU time
# (imports included) on stderr, so the limit does not depend on machine load.
CPU_PROBE = (
    "import runpy, sys, time\n"
    "sys.argv = sys.argv[1:]\n"
    "try:\n"
    "    runpy.run_path(sys.argv[0], run_name='__main__')\n"
    "finally:\n"
    "    sys.stderr.write(f'\\ncpu_s={time.process_time():.3f}\\n')\n"
)


def test_ac1_demo_script_runs_in_under_10_seconds(tmp_path: Path) -> None:
    """Under 10 s of CPU time (about 0.2 s measured; its wall time, 2-3 s, is mostly interpreter
    start-up, which a loaded machine stretches). The 120 s timeout only guards against a hang."""
    proc = subprocess.run(  # noqa: S603 - fixed interpreter, fixed probe and script path
        [sys.executable, "-c", CPU_PROBE, str(DEMO)],
        cwd=tmp_path,  # no irr.toml of the checkout is read (M6-08)
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    reported = [line for line in proc.stderr.splitlines() if line.startswith("cpu_s=")]
    assert reported, proc.stderr
    elapsed = float(reported[-1].removeprefix("cpu_s="))
    assert elapsed < 10, f"board_demo.py used {elapsed:.1f} s of CPU time"
    assert normalise(proc.stdout).count("=== Scenario ") == len(board_demo.SCENARIOS)


def test_ac1_each_scenario_reaches_its_specified_outcome(
    capsys: pytest.CaptureFixture[str],
) -> None:
    expected = {
        1: ["verdict: UNVERIFIED", "note: missing: AI_GENERATED needs a supporting gate item"],
        2: ["verdict: OUT_OF_CONTEXT", "deciding: EARLIER_COPY for C1"],
        3: ["verdict: AI_GENERATED", "deciding: C2PA_AI for H:ai_generated"],
        4: ["one origin now: domain:example.com", "claim C1 (event): UNVERIFIED"],
        5: ["verdict: UNVERIFIED", "integrity: CONFLICT", "note: conflict:"],
        6: ["violation FILE_CHANGED E1", "verdict refused:", "[exit 1]"],
    }
    for number, markers in expected.items():
        out = demo_output(capsys, "--scenario", str(number))
        for marker in markers:
            assert marker in out, f"scenario {number}: {marker!r} missing"
    # Scenario 4 ends UNVERIFIED: the last verdict printed is the one after the merge.
    out4 = demo_output(capsys, "--scenario", "4")
    assert out4.rsplit("$ board.py verdict", 1)[1].count("claim C1 (event): UNVERIFIED") == 1


def test_ac2_document_ends_with_questions_with_value_trade_off_and_decision() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", text, re.MULTILINE)
    assert headings[-1] == "Rule questions and decisions"
    questions = text.split("## Rule questions and decisions", 1)[1]
    items = re.findall(r"^### Q\d+\. .+?(?=^### Q\d+\. |\Z)", questions, re.MULTILINE | re.DOTALL)
    assert len(items) >= 3
    for item in items:
        assert "**Current:**" in item, item.splitlines()[0]
        assert "**Trade-off:**" in item, item.splitlines()[0]
        assert "**Decision (" in item, item.splitlines()[0]
    covered = questions.casefold()
    for topic in ("threshold", "cap", "gate"):
        assert topic in covered
