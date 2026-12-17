"""Tests for a reverse search the agent leaves out by choice (task M9-01, ADR-0035 section 4):
`report.py --search-skipped chosen` with `--search-skipped-why`, open runs only."""

import json
from pathlib import Path

import pytest
import report
import run_case
from irr_common.report_text import SKIP_REASONS, skip_notice
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.conftest import REPO_ROOT
from tests.test_report import (
    REPORT_JSON,
    board_for,
    cli,
    fixed_clock,  # noqa: F401 - autouse fixture
    make_report,
    registry,  # noqa: F401 - autouse fixture
    revsearch,
    snapshot,
)
from tests.test_report_open import (
    ANSWER_MD,
    NEUTRAL,
    agent_flags,
    ooc_open,  # noqa: F401 - fixture
    write,
)

WHY = "The C2PA capture record already dates the picture, so an earlier copy would add nothing."
CHOSEN = ["--search-skipped", "chosen", "--search-skipped-why", WHY]
SKILL = REPO_ROOT / "skills" / "is-it-really-real"


def run_with(
    run: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], *flags: str
) -> tuple[int, str]:
    """report.py's exit code and stderr, with no --search-skipped added; the run must be
    unchanged on a refusal."""
    path = write(tmp_path, "draft.md", NEUTRAL)
    before = snapshot(run)
    code, _, err = cli(report.main, ["--run", str(run.path), "--text", str(path), *flags], capsys)
    if code != 0:
        assert snapshot(run) == before
    return code, " ".join(err.split())


# --- AC1: an open run states the chosen skip and its reason --------------------------------------


def test_ac1_an_open_run_states_a_chosen_skip_with_its_reason(
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = write(tmp_path, "draft.md", NEUTRAL)
    doc, md, out = make_report(
        ooc_open, capsys, "--text", str(path), *agent_flags(), *CHOSEN, skipped=None
    )
    s = doc.result.searches
    assert s.skip_reason == "chosen"
    assert s.skip_why is not None
    assert s.skip_why.text == WHY
    notice = skip_notice("chosen")
    assert "(the agent chose not to run it)" in notice
    assert s.skip_notice == notice
    reason_line = f"The agent's reason: {WHY}"
    assert notice in md
    assert reason_line in md
    assert md.index(notice) < md.index(reason_line)
    answer = (ooc_open.path / ANSWER_MD).read_text("utf-8")
    assert notice in answer
    assert reason_line in answer
    assert answer.index(notice) < answer.index(reason_line)
    raw = json.loads((ooc_open.path / REPORT_JSON).read_text("utf-8"))
    assert raw["result"]["searches"]["skip_why"]["text"] == WHY
    assert notice in out


def test_ac1_the_reason_is_cleaned_like_the_other_open_texts(
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = write(tmp_path, "draft.md", NEUTRAL)
    messy = "  An earlier copy\u200b would\n add   nothing.\u0007 "
    doc, _, _ = make_report(
        ooc_open,
        capsys,
        "--text",
        str(path),
        *agent_flags(),
        "--search-skipped",
        "chosen",
        "--search-skipped-why",
        messy,
        skipped=None,
    )
    assert doc.result.searches.skip_why is not None
    assert doc.result.searches.skip_why.text == "An earlier copy would add nothing."


# --- AC2: a strict run refuses it ----------------------------------------------------------------


@pytest.mark.parametrize("mode", ["agent", "noted", "strict"])
def test_ac2_a_strict_run_refuses_chosen(
    mode: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("OUT_OF_CONTEXT/medium", tmp_path / "run", capsys, mode=mode)
    given = {"agent": ["--text", str(write(tmp_path, "d.md", NEUTRAL))],
             "noted": ["--note", str(write(tmp_path, "n.txt", "A note."))],
             "strict": []}[mode]  # fmt: skip
    before = snapshot(run)
    code, _, err = cli(report.main, ["--run", str(run.path), *given, *CHOSEN], capsys)
    err = " ".join(err.split())
    assert code == 2
    assert "this run's judgement is strict: --search-skipped chosen is not taken" in err
    assert "declined" in err
    assert "no-provider" in err
    assert "failed" in err
    assert snapshot(run) == before


def test_ac2_a_strict_run_refuses_the_reason_flag_with_another_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("OUT_OF_CONTEXT/medium", tmp_path / "run", capsys, mode="agent")
    code, err = run_with(
        run, tmp_path, capsys, "--search-skipped", "declined", "--search-skipped-why", WHY
    )
    assert code == 2
    assert "this run's judgement is strict: --search-skipped-why is not taken" in err


# --- AC3: the pair and the text are checked -------------------------------------------------------


@pytest.mark.parametrize(
    ("flags", "words"),
    [
        (["--search-skipped", "chosen"], "--search-skipped chosen needs --search-skipped-why"),
        (["--search-skipped", "declined", "--search-skipped-why", WHY],
         "--search-skipped-why is taken only with --search-skipped chosen"),
        (["--search-skipped-why", WHY],
         "--search-skipped-why is taken only with --search-skipped chosen"),
        (["--search-skipped", "chosen", "--search-skipped-why", " \u200b "],
         "--search-skipped-why is empty"),
        (["--search-skipped", "chosen", "--search-skipped-why", "x" * 301],
         "--search-skipped-why has 301 characters; the limit is 300"),
    ],
    ids=["no-reason", "another-reason", "reason-alone", "empty", "too-long"],
)  # fmt: skip
def test_ac3_a_missing_misplaced_empty_or_long_reason_is_exit_2(
    flags: list[str],
    words: str,
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, err = run_with(ooc_open, tmp_path, capsys, *agent_flags(), *flags)
    assert code == 2
    assert words in err


# --- AC4: the reason goes through the open wording check -----------------------------------------


def test_ac4_a_reason_naming_another_verdict_is_exit_1(
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, err = run_with(
        ooc_open,
        tmp_path,
        capsys,
        *agent_flags(),
        "--search-skipped",
        "chosen",
        "--search-skipped-why",
        "The picture is AI_GENERATED anyway.",
    )
    assert code == 1
    assert "--search-skipped-why" in err


def test_ac4_a_reason_naming_the_agents_verdict_passes(
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, _ = run_with(
        ooc_open,
        tmp_path,
        capsys,
        *agent_flags(),
        "--search-skipped",
        "chosen",
        "--search-skipped-why",
        "The review already shows it is OUT_OF_CONTEXT.",
    )
    assert code == 0


# --- AC5: not when a reverse search ran -----------------------------------------------------------


def test_ac5_chosen_is_refused_when_a_reverse_search_ran(
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    revsearch(ooc_open, "search/bing.json", mode="browser", candidates=2)
    code, err = run_with(ooc_open, tmp_path, capsys, *agent_flags(), *CHOSEN)
    assert code == 2
    assert "--search-skipped chosen: the run holds a reverse search that ran" in err


# --- AC6: records without the reason keep their bytes ---------------------------------------------


@pytest.mark.parametrize("judgement", ["strict", "open"])
def test_ac6_a_record_of_another_reason_has_no_skip_why_key(
    judgement: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("OUT_OF_CONTEXT/medium", tmp_path / "run", capsys, mode="agent",
                    judgement=judgement)  # fmt: skip
    path = write(tmp_path, "draft.md", NEUTRAL)
    flags = agent_flags() if judgement == "open" else []
    make_report(run, capsys, "--text", str(path), *flags)
    raw = json.loads((run.path / REPORT_JSON).read_text("utf-8"))
    assert "skip_why" not in raw["result"]["searches"]
    assert "The agent's reason:" not in (run.path / ANSWER_MD).read_text("utf-8")


def test_ac6_the_three_earlier_reasons_keep_their_notices() -> None:
    assert list(SKIP_REASONS) == ["declined", "no-provider", "failed", "chosen"]
    assert skip_notice("declined").startswith(
        "Reverse image search was not run (the person did not agree to the upload)."
    )


# --- AC7: the documents name the fourth reason ----------------------------------------------


@pytest.mark.parametrize(
    "rel",
    ["SKILL.md", "references/open-mode.md", "references/media-method.md",
     "references/search-strategy.md"],
)  # fmt: skip
def test_ac7_the_documents_name_chosen(rel: str) -> None:
    text = (SKILL / rel).read_text("utf-8")
    assert "chosen" in text
    assert "--search-skipped-why" in text


def test_ac7_open_mode_no_longer_forbids_a_chosen_skip() -> None:
    text = " ".join((SKILL / "references" / "open-mode.md").read_text("utf-8").split())
    assert "is not skipped by choice" not in text
    assert "--search-skipped chosen" in text


# --- AC8: regression cases ------------------------------------------------------------------------


def _case(**extra: object) -> dict[str, object]:
    case = json.loads((REPO_ROOT / "cases" / "ooc-0001" / "case.json").read_text("utf-8"))
    case.pop("search_skipped", None)
    case.pop("search_skipped_why", None)
    return {**case, **extra}


def test_ac8_a_case_takes_chosen_with_its_reason(tmp_path: Path) -> None:
    case = run_case.Case.model_validate(_case(search_skipped="chosen", search_skipped_why=WHY))
    argv = run_case.report_argv(case, tmp_path, tmp_path / "run")
    assert argv[-4:] == ["--search-skipped", "chosen", "--search-skipped-why", WHY]


@pytest.mark.parametrize(
    "extra",
    [{"search_skipped": "chosen"}, {"search_skipped": "declined", "search_skipped_why": WHY},
     {"search_skipped_why": WHY}],
    ids=["no-reason", "another-reason", "reason-alone"],
)  # fmt: skip
def test_ac8_a_case_refuses_a_reason_that_does_not_fit(extra: dict[str, object]) -> None:
    with pytest.raises(ValidationError, match="search_skipped_why"):
        run_case.Case.model_validate(_case(**extra))
