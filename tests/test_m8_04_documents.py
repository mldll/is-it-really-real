"""The documents ADR-0035 amends (task M8-04, acceptance criteria 4 and 5): each amended ADR
carries its amendment section pointing to ADR-0035 with its earlier text unchanged, and
`CLAUDE.md`, `docs/EVIDENCE-RULES.md`, `docs/ARCHITECTURE.md` and `docs/LIMITATIONS.md` carry the
sentences of the task spec. `SKILL.md` and the references are checked in
`tests/test_skill_docs.py` (criteria 1-3)."""

import hashlib
import re
from pathlib import Path

import pytest

from tests.conftest import REPO_ROOT

DECISIONS = REPO_ROOT / "docs" / "decisions"
AMENDMENT = "### Amendment (2026-12-14, ADR-0035): the open judgement mode"
LINK = "[ADR-0035](0035-open-judgement-mode.md)"
# The sha256 of each ADR as it stood before M8-04 (trailing newlines removed): the text before
# the amendment section must still hash to it, so the amendment changed nothing earlier.
BEFORE = {
    "0001-agent-skill-packaging.md": (
        "40c86b7eb44eb0ed3c32a230476c8ae645a5244a98af1a5ea6235b714b7c38d0"
    ),
    "0004-gated-two-axis-verdicts.md": (
        "b63191159f9d578eb182fd82c0a94c865c76e3c5364574fb7fded33a272b9524"
    ),
    "0027-agent-procedure-report-and-evidence-image.md": (
        "a1d12825c033fca3eebf5a10a72de7a1a9f12aa4456564b400ca1cf800e10164"
    ),
    "0033-benchmark-and-release.md": (
        "56c10e8aacefcc4bc5e2a7cd08759cd72c6da9632059c41f9ebc24419c5c642d"
    ),
}
# What each amendment states, from ADR-0035's "Amendments to earlier decisions".
STATES = {
    "0001-agent-skill-packaging.md": [
        "holds for the strict mode. In the open mode the agent's verdict is not constrained by "
        "the board, only shown beside the board's, and its evidence is.",
    ],
    "0004-gated-two-axis-verdicts.md": [
        'The rejected alternative "let the agent decide freely from evidence" is taken up as '
        "the open mode",
    ],
    "0027-agent-procedure-report-and-evidence-image.md": [
        "**Section 2:** every question is asked at the start",
        "**Section 3:** the open header and wording check",
        "**Section 6:** the free answer",
        "**Section 7:** a setting chooses which verdict is the answer and still changes no rule.",
    ],
    "0033-benchmark-and-release.md": [
        "**Sections 2 and 3:** the outcomes per mode and the spread between agents",
        "**Section 4:** unattended runs beside the keyless runs",
    ],
}


def _flat(text: str) -> str:
    return " ".join(text.split())


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("name", sorted(BEFORE))
def test_ac4_each_amended_adr_carries_its_amendment_and_keeps_its_text(name: str) -> None:
    text = _text(DECISIONS / name)
    assert text.count(AMENDMENT) == 1, name
    earlier, amendment = text.split(AMENDMENT)
    digest = hashlib.sha256(earlier.rstrip("\n").encode("utf-8")).hexdigest()
    assert digest == BEFORE[name], f"{name}: the text before the amendment changed"
    # The section runs to the next heading of its level or above, or to the end.
    section = re.split(r"^#{1,3} ", amendment, maxsplit=1, flags=re.M)[0]
    assert LINK in section
    assert "Decided by the maintainer on 2026-12-14" in section
    for phrase in STATES[name]:
        assert phrase in _flat(section), (name, phrase)


def test_ac5_claude_md_design_rule_2_names_the_open_mode() -> None:
    rules = _flat(_text(REPO_ROOT / "CLAUDE.md"))
    assert (
        "Never move judgement into scripts or rules into prose that code could enforce. In the "
        "open judgement mode the agent also states its own verdict beside the board's "
        "(ADR-0035)."
    ) in rules


def test_ac5_evidence_rules_8_3_states_the_verdict_is_the_same_in_both_modes() -> None:
    text = _text(REPO_ROOT / "docs" / "EVIDENCE-RULES.md")
    section = text[text.index("### 8.3 ") : text.index("### 8.4 ")]
    sentence = (
        "The board's verdict is the same in both judgement modes; in an open run the agent's "
        "verdict is stated beside it in the report (ADR-0035), and no rule here reads the "
        "setting."
    )
    flat = _flat(section)
    assert sentence in flat
    # After the precedence list, whose last step is "Otherwise `UNVERIFIED`".
    assert flat.index("6. Otherwise `UNVERIFIED`.") < flat.index(sentence)


def test_ac5_architecture_names_the_open_mode_in_the_judge_row_and_settings() -> None:
    text = _text(REPO_ROOT / "docs" / "ARCHITECTURE.md")
    judge = next(ln for ln in text.splitlines() if ln.startswith("| **Judge** |"))
    assert "in the open judgement mode (ADR-0035)" in judge
    assert "states its own verdict beside the board's" in judge
    assert "`references/open-mode.md`" in judge
    settings = _flat(text[text.index("- **Settings** (ADR-0027 section 7") :])
    assert "`open`, the default, where the agent states its own verdict beside the board's" in (
        settings
    )


def test_ac5_limitations_states_the_open_modes_limit() -> None:
    flat = _flat(_text(REPO_ROOT / "docs" / "LIMITATIONS.md"))
    for phrase in (
        "**In the open mode the verdict is the agent's judgement.**",
        "two agents, or two runs of one agent, may give different verdicts on the same files",
        "a weaker agent may skip a step that mattered or override a correct rule",
        "The report shows the rules' verdict beside it",
        "(decisions/0035-open-judgement-mode.md#consequences)",
    ):
        assert phrase in flat, phrase
