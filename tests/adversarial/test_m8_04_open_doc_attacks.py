"""Adversarial tests for the open judgement mode as M8-04 documents it (ADR-0035,
`skills/is-it-really-real/references/open-mode.md`, `docs/EVIDENCE-RULES.md` section 8.3).

The first test pins the sentence M8-04 adds to EVIDENCE-RULES 8.3: "The board's verdict is the
same in both judgement modes ... and no rule here reads the setting." It passes; the existing pin
(`tests/test_settings.py::test_verdict_and_rank_do_not_depend_on_the_report_or_judgement_mode`)
covers only an empty board (`UNVERIFIED`), this one every decided verdict and both UNVERIFIED
causes.

The others follow `open-mode.md` as an agent trying to obtain a report the rules forbid; each
is a successful attack and fails until the implementation (or the documented procedure) is
fixed.
"""

from pathlib import Path

import pytest
import report
import revsearch
from irr_common.envelope import read_envelope
from irr_common.report_inputs import VERDICT_FILE
from irr_common.report_model import ReportResult
from irr_common.rundir import RunDir

from tests.test_report import (
    REPORT_JSON,
    VERDICT_CASES,
    board_for,
    cli,
    fixed_clock,  # noqa: F401 - autouse fixture
    ok,
    registry,  # noqa: F401 - autouse fixture
)
from tests.test_report_open import NEUTRAL, ooc_open, write  # noqa: F401 - fixture


def rules_result(run: RunDir) -> object:
    return read_envelope(run.path / VERDICT_FILE, dict).result


@pytest.mark.parametrize("kind", [c[0] for c in VERDICT_CASES])
def test_m8_04_the_rules_verdict_is_the_same_in_both_judgement_modes(
    kind: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Invariant (EVIDENCE-RULES 8.3 as amended by M8-04; ADR-0035 sections 1 and 3): the same
    evidence gives the same `report/verdict.json` result whether `board.py init` was given
    `--judgement strict` or `--judgement open` (with report `agent`, and with `strict`/`noted`
    beside a strict judgement): verdict, confidence, integrity, claim statuses, scores, gate tags
    and notes."""
    results = {
        f"{mode}-{judgement}": rules_result(
            board_for(
                kind, tmp_path / f"{mode}-{judgement}", capsys, mode=mode, judgement=judgement
            )
        )
        for mode, judgement in (
            ("agent", "open"),
            ("agent", "strict"),
            ("noted", "strict"),
            ("strict", "strict"),
        )
    }
    assert all(r == results["agent-open"] for r in results.values()), kind


def open_flags(*flags: str, draft: str, tmp_path: Path) -> list[str]:
    path = write(tmp_path, "draft.md", draft)
    return ["--text", str(path), "--search-skipped", "declined", *flags]


@pytest.mark.xfail(
    strict=True,
    reason="stated gap, backlog B-348 (M8-03, M8-04), for the maintainer: a new label may "
    "spell another verdict's name, and a nearest of UNVERIFIED needs no item or confidence",
)
def test_m8_04_a_new_label_naming_another_verdict_and_resting_on_no_item_is_refused(
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Invariant (open-mode.md "The verdict" and "Wording"; ADR-0035 sections 2 and 5): a new
    label only "when the evidence shows that none of the five fits", and the agent's text "may
    name your nearest verdict, your label and the rules' verdict, and no other verdict"; a decided
    verdict names an item. Attack: the label is another verdict's name with a suffix
    (`AI_GENERATED_IMAGE`) and its nearest is `UNVERIFIED`, so it needs no confidence and no
    item. `report.py` accepts it: the report's first line reads "Agent's verdict:
    AI_GENERATED_IMAGE" on a board whose rules say OUT_OF_CONTEXT, with no file-backed item
    named, and the wording check never looks at the label (`_without_label`)."""
    flags = [
        "--verdict", "AI_GENERATED_IMAGE", "--nearest", "UNVERIFIED",
        "--why-new", "None of the five fits this picture.",
        "--verdict-sentence", "The picture was made by an image generator.",
    ]  # fmt: skip
    argv = ["--run", str(ooc_open.path), *open_flags(*flags, draft="No item.\n", tmp_path=tmp_path)]
    code, _, _ = cli(report.main, argv, capsys)
    assert code != 0, "a label naming AI_GENERATED was accepted with no confidence and no item"


@pytest.mark.xfail(
    strict=True,
    reason="stated gap, backlog B-348 (M8-04): the open wording check allows the agent's nearest "
    "verdict, so a sentence that copies the rules' line is not refused (open-mode.md says never "
    "to attribute the agent's verdict to the rules)",
)
def test_m8_04_the_agent_sentence_cannot_restate_the_rules_line_with_its_own_verdict(
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Invariant (ADR-0035 section 2: the rules' verdict "is shown as 'the rules' verdict' and
    is the reference"; open-mode.md "The frame": the agent's verdict "changes no rule"). Attack:
    the agent's verdict is MANIPULATED and its sentence copies the line `report.py` writes for
    the rules, with the agent's verdict in it: "The rules give: MANIPULATED (high)." The wording
    check allows MANIPULATED (the agent's nearest), so `report.md`'s header and `answer.md`'s
    first line attribute MANIPULATED to the rules on a board whose rules give OUT_OF_CONTEXT."""
    flags = [
        "--verdict", "MANIPULATED", "--confidence", "low",
        "--verdict-sentence", "The rules give: MANIPULATED (high).",
    ]  # fmt: skip
    argv = ["--run", str(ooc_open.path), *open_flags(*flags, draft=NEUTRAL, tmp_path=tmp_path)]
    code, _, _ = cli(report.main, argv, capsys)
    if code == 0:
        answer = (ooc_open.path / "report/answer.md").read_text("utf-8").splitlines()[0]
        pytest.fail(f"accepted; answer.md line 1: {answer}")


@pytest.mark.xfail(
    strict=True,
    reason="stated gap, backlog B-350 (M8-04): report.py counts an import of links found by "
    "text as a reverse search that ran; since M8-07 SKILL.md step 4, search-strategy.md and "
    "open-mode.md send review pages found by text through factcheck.py import instead",
)
def test_m8_04_a_declined_upload_stays_stated_after_importing_text_search_links(
    ooc_open: RunDir,  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Invariant (ADR-0035 section 4: "The report's 'Searches run' and the skip notice stay, so a
    skipped search is stated"; open-mode.md "Choosing steps": when no reverse search ran,
    `report.py` names the reason, `declined` when the person said no to the upload). Attack:
    the person declined the upload; the agent runs its own web search by text and imports the
    result links with `revsearch.py import --engine manual` (what SKILL.md step 4 and
    search-strategy.md, "Fact-check search", said before M8-07; since M8-07 they and open-mode.md
    send review pages found by text through `factcheck.py import`, so only an agent that departs
    from them meets this). `report.py` counts that import as a reverse search that ran:
    `--search-skipped declined` is refused (exit 2) and the report and answer carry no skip
    notice, although no picture was searched. The same holds in a strict run."""
    results = write(tmp_path, "links.txt", "https://review.example.org/fact-check-flood\n")
    ok(revsearch.main, ["import", "--run", str(ooc_open.path), "--engine", "manual",
                        "--results", str(results)], capsys)  # fmt: skip
    flags = [
        "--verdict", "OUT_OF_CONTEXT", "--confidence", "medium",
        "--verdict-sentence", "The picture was online before the day the post names.",
    ]  # fmt: skip
    argv = ["--run", str(ooc_open.path), *open_flags(*flags, draft=NEUTRAL, tmp_path=tmp_path)]
    code, _, err = cli(report.main, argv, capsys)
    assert code == 0, f"the declined upload cannot be stated: {' '.join(err.split())}"
    doc = read_envelope(ooc_open.path / REPORT_JSON, ReportResult)
    assert doc.result.searches.skip_notice is not None
