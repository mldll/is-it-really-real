"""The agent's reply: at most eight lines, and no statements about a person beyond the picture
(task M7-10, acceptance criteria 1 to 3; decided by the maintainer on 2026-12-08 after the M7-06
runs).

The reply never passes through a script, so these tests pin the wording the agent reads:
`SKILL.md`, "Answer"; `references/media-method.md`, "Writing the report"; and the answer check of
`docs/VALIDATION.md`, "End-to-end runs with a live agent". The length limit of `SKILL.md` is
`tests/test_skill_docs.py::test_frontmatter_is_valid_and_within_the_limits` (criterion 4).
"""

import re
from pathlib import Path

import pytest

from tests.test_skill_docs import REFERENCES, SKILL_MD, _flat, _text

ROOT = Path(__file__).resolve().parents[1]
VALIDATION_MD = ROOT / "docs" / "VALIDATION.md"


def _section(path: Path, heading: str) -> str:
    """The flattened text of the `## <heading>` section of `path`, up to the next `## `."""
    text = _text(path)
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert match, (path.name, heading)
    return _flat(match.group(1))


ANSWER = _section(SKILL_MD, "Answer")


# --- AC1: the limit, the private-person rule, the topic of "Outside this check" ----------------


@pytest.mark.parametrize(
    "phrase",
    [
        "use at most eight lines (a bullet or sentence each; keep the skip notice, which counts)",
        "besides the verdict line and the paths",
        'At most one line "Outside this check: ..." may add, outside the eight,',
        "the detail is in the report",
    ],
)
def test_the_answer_states_the_eight_line_limit(phrase: str) -> None:
    assert phrase in ANSWER


@pytest.mark.parametrize(
    "phrase",
    [
        "Add nothing about a private person (name, identity, account, other details) beyond what "
        "the claim or post holds",
        "name a public figure only as the claim or review does",
        "anyone not clearly public is private",
    ],
)
def test_the_answer_states_the_private_person_rule(phrase: str) -> None:
    assert phrase in ANSWER


def test_the_outside_line_is_about_the_picture_never_about_a_person() -> None:
    assert (
        'At most one line "Outside this check: ..." may add, outside the eight, what you know '
        "from elsewhere about the picture and its context, never what a person did, their "
        "reputation or legal matters, even when a source says it; it never contradicts the "
        "verdict"
    ) in ANSWER


# --- AC2: no more "reword its lines", still no evidence beyond the board's ---------------------


def test_reword_its_lines_is_gone_and_no_evidence_is_added() -> None:
    assert "reword its lines" not in _flat(_text(SKILL_MD))
    assert "add no evidence and no other verdict" in ANSWER
    assert "State the board's verdict and no other" in ANSWER


# --- AC3: the report's own text and the validation check -------------------------------------


def test_the_person_rules_hold_in_the_report() -> None:
    report = _section(REFERENCES / "media-method.md", "Writing the report")
    assert (
        'The two person rules of `SKILL.md`, "Answer", hold in your own text of the report too: '
        "nothing about a private person beyond what the claim or post holds, and nothing about "
        "a person beyond the picture (what they did elsewhere, their reputation or legal "
        "matters), even when a source says it"
    ) in report


def test_the_validation_answer_check_counts_eight_lines() -> None:
    heading = "### End-to-end runs with a live agent\n"
    match = re.search(rf"^{re.escape(heading)}(.*?)(?=^##|\Z)", _text(VALIDATION_MD), re.M | re.S)
    assert match, heading
    section = _flat(match.group(1))
    assert (
        "**The answer check** counts the reply's lines against the eight-line limit of "
        '`SKILL.md`, "Answer"'
    ) in section
    assert 'the verdict line, the paths and the one "Outside this check" line' in section
