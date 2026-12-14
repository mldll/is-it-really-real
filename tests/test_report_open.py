"""Tests for the report and answer of an open run (task M8-03, ADR-0035 sections 2 and 5), by
acceptance criterion, on boards built as in `tests/test_report.py`."""

import json
from pathlib import Path

import pytest
import report
from irr_common.board_rules import ClaimStatus
from irr_common.envelope import read_envelope
from irr_common.report_model import AgentVerdict, ReportResult
from irr_common.report_text import AGENT_LINE, OPEN_AGENT_LINE, OPEN_MODE_LINE
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.test_report import (
    QUOTE,
    REPORT_JSON,
    REPORT_MD,
    board_for,
    cli,
    fixed_clock,  # noqa: F401 - autouse fixture
    make_report,
    ok,
    registry,  # noqa: F401 - autouse fixture
    snapshot,
    verdict,
)

ANSWER_MD = "report/answer.md"
NEUTRAL = "The earlier copy in E1 shows the picture before the claimed day.\n"
SENTENCE = "The picture was online before the day the post names."


def write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, "utf-8", newline="\n")
    return path


def open_run(kind: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    return board_for(kind, tmp_path / "open", capsys, mode="agent", judgement="open")


@pytest.fixture
def ooc_open(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """An open run whose rules' verdict is OUT_OF_CONTEXT (medium), resting on E1."""
    return open_run("OUT_OF_CONTEXT/medium", tmp_path, capsys)


def agent_flags(
    value: str = "OUT_OF_CONTEXT",
    confidence: str | None = "medium",
    sentence: str = SENTENCE,
    nearest: str | None = None,
    why_new: str | None = None,
) -> list[str]:
    flags = ["--verdict", value, "--verdict-sentence", sentence]
    if confidence is not None:
        flags += ["--confidence", confidence]
    if nearest is not None:
        flags += ["--nearest", nearest]
    if why_new is not None:
        flags += ["--why-new", why_new]
    return flags


def open_report(
    run: RunDir,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *flags: str,
    draft: str = NEUTRAL,
) -> tuple[ReportResult, str, str]:
    """report.py on an open run: the record's result, report.md and answer.md."""
    path = write(tmp_path, "draft.md", draft)
    doc, md, _ = make_report(run, capsys, "--text", str(path), *flags)
    return doc.result, md, (run.path / ANSWER_MD).read_text("utf-8")


def refused(
    run: RunDir,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    *flags: str,
    draft: str = NEUTRAL,
) -> tuple[int, str]:
    """report.py's exit code and stderr; the run must be unchanged."""
    path = write(tmp_path, "draft.md", draft)
    before = snapshot(run)
    argv = ["--run", str(run.path), "--text", str(path), "--search-skipped", "declined", *flags]
    code, _, err = cli(report.main, argv, capsys)
    assert snapshot(run) == before
    return code, " ".join(err.split())


# --- AC1: a strict run takes no new flag and is unchanged ---------------------------------------


@pytest.mark.parametrize(
    "flags",
    [
        ["--verdict", "OUT_OF_CONTEXT"],
        ["--nearest", "OUT_OF_CONTEXT"],
        ["--why-new", "Because."],
        ["--confidence", "medium"],
        ["--verdict-sentence", "A sentence."],
    ],
    ids=lambda f: f[0],
)
def test_ac1_every_new_flag_is_refused_in_a_strict_run(
    flags: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("OUT_OF_CONTEXT/medium", tmp_path, capsys, mode="agent")
    code, err = refused(run, tmp_path, capsys, *flags)
    assert code == 2
    assert f"this run's judgement is strict: {flags[0]} is not taken" in err


def test_ac1_a_strict_record_holds_no_open_field(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = board_for("OUT_OF_CONTEXT/medium", tmp_path, capsys)
    make_report(run, capsys)
    data = json.loads((run.path / REPORT_JSON).read_text("utf-8"))
    assert "judgement" not in data["result"]
    assert "agent_verdict" not in data["result"]
    loaded = read_envelope(run.path / REPORT_JSON, ReportResult).result
    assert (loaded.judgement, loaded.agent_verdict) == ("strict", None)


# --- AC2: the flags of an open run --------------------------------------------------------------

LONG = "x" * 301


@pytest.mark.parametrize(
    ("flags", "message"),
    [
        (["--verdict-sentence", SENTENCE, "--confidence", "medium"], "--verdict is required"),
        (
            ["--verdict", "OUT_OF_CONTEXT", "--confidence", "medium"],
            "--verdict-sentence is required",
        ),
        (agent_flags(confidence=None), "--confidence is required for OUT_OF_CONTEXT"),
        (agent_flags("UNVERIFIED", confidence="low"), "--confidence is not taken for UNVERIFIED"),
        (agent_flags("STAGED_SCENE", why_new="A staged scene."), "--nearest is required"),
        (agent_flags("STAGED_SCENE", nearest="MANIPULATED"), "--why-new is required"),
        (agent_flags(nearest="MANIPULATED"), "--nearest is taken with a new label only"),
        (agent_flags(why_new="Because."), "--why-new is taken with a new label only"),
        (agent_flags("STAGED_SCENE", nearest="STAGED", why_new="x"), "--nearest"),
        (agent_flags("staged"), "--verdict"),
        (agent_flags("AB"), "--verdict"),
        (agent_flags("A" * 41), "--verdict"),
        (agent_flags("CONFLICT", nearest="UNVERIFIED", why_new="x"), "CONFLICT"),
        (agent_flags("UNKNOWN", nearest="UNVERIFIED", why_new="x"), "UNKNOWN"),
        (agent_flags("AUTHENTIC_CAPTURE", nearest="AUTHENTIC", why_new="x"), "AUTHENTIC_CAPTURE"),
        (agent_flags("SUPPORTED", nearest="AUTHENTIC", why_new="x"), "SUPPORTED"),
        (agent_flags("CONTRADICTED", nearest="OUT_OF_CONTEXT", why_new="x"), "CONTRADICTED"),
        (agent_flags(sentence=LONG), "--verdict-sentence"),
        (agent_flags(sentence=" ​ "), "--verdict-sentence"),
        (agent_flags("STAGED_SCENE", nearest="MANIPULATED", why_new=LONG), "--why-new"),
        (agent_flags(confidence="none"), "--confidence"),
    ],
)
def test_ac2_each_wrong_flag_of_an_open_run_is_exit_2_and_writes_nothing(
    flags: list[str], message: str, ooc_open: RunDir, tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:  # fmt: skip
    code, err = refused(ooc_open, tmp_path, capsys, *flags)
    assert code == 2, err
    assert message in err


def test_ac2_an_open_run_keeps_the_draft_required(
    ooc_open: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    before = snapshot(ooc_open)
    argv = ["--run", str(ooc_open.path), "--search-skipped", "declined", *agent_flags()]
    code, _, err = cli(report.main, argv, capsys)
    assert code == 2
    assert "--text" in err
    assert snapshot(ooc_open) == before


# --- AC3: a decided agent verdict names the items it rests on -----------------------------------


def test_ac3_a_decided_agent_verdict_without_an_item_is_exit_2(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = "The earlier copy shows the picture before the claimed day.\n"
    code, err = refused(ooc_open, tmp_path, capsys, *agent_flags(), draft=draft)
    assert code == 2
    assert (
        "the agent's verdict OUT_OF_CONTEXT names no evidence item: name the items it rests on "
        "(E<n>)"
    ) in err


def test_ac3_a_new_label_with_a_decided_nearest_needs_an_item(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = agent_flags("STAGED_SCENE", nearest="MANIPULATED", why_new="It was staged.")
    code, err = refused(ooc_open, tmp_path, capsys, *flags, draft="No item named here.\n")
    assert code == 2
    assert "the agent's verdict STAGED_SCENE names no evidence item" in err


def test_ac3_an_unknown_item_is_exit_2_naming_it(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, err = refused(ooc_open, tmp_path, capsys, *agent_flags(), draft="E1 and E7 agree.\n")
    assert code == 2
    assert "E7" in err


def test_ac3_a_withdrawn_item_is_exit_2_naming_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import board

    run = open_run("OUT_OF_CONTEXT/high", tmp_path, capsys)
    ok(board.main, ["evidence", "withdraw", "--run", str(run.path), "--id", "E2",
                    "--why", "The second copy is the same site."], capsys)  # fmt: skip
    verdict(run, capsys)
    code, err = refused(run, tmp_path, capsys, *agent_flags(), draft="E1 and E2 agree.\n")
    assert code == 2
    assert "E2" in err
    assert "withdrawn" in err


def test_ac3_an_unverified_agent_verdict_needs_no_item(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = agent_flags("UNVERIFIED", confidence=None, sentence="It is not settled yet.")
    result, _, _ = open_report(ooc_open, tmp_path, capsys, *flags, draft="Nothing decides.\n")
    assert result.agent_verdict is not None
    assert result.agent_verdict.cited == []


def test_ac3_a_quote_placeholder_names_its_item(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = open_run("UNVERIFIED/missing", tmp_path, capsys)
    flags = agent_flags("OUT_OF_CONTEXT", confidence="low")
    result, md, _ = open_report(
        run, tmp_path, capsys, *flags, draft="The page says {{quote:E1}}.\n"
    )
    assert result.agent_verdict is not None
    assert result.agent_verdict.cited == ["E1"]
    assert QUOTE in md


@pytest.mark.parametrize(
    "draft",
    [
        "The earlier copy is older. <!-- E1 -->\n",
        "The [earlier copy](E1) is older.\n",
        "The earlier copy at https://example.com/E1 is older.\n",
        "The earlier copy at <https://example.com/E1> is older.\n",
    ],
    ids=["comment", "link-target", "url", "autolink"],
)
def test_ac3_an_item_the_reader_does_not_see_is_no_citation(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str], draft: str
) -> None:
    code, err = refused(ooc_open, tmp_path, capsys, *agent_flags(), draft=draft)
    assert code == 2
    assert "the agent's verdict OUT_OF_CONTEXT names no evidence item" in err


def test_ac3_an_item_in_a_url_is_not_read_as_unknown(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    draft = "E1 shows the copy at https://example.com/E12 before the claimed day.\n"
    result, _, _ = open_report(ooc_open, tmp_path, capsys, *agent_flags(), draft=draft)
    assert result.agent_verdict is not None
    assert result.agent_verdict.cited == ["E1"]


def test_ac2_a_sentence_of_exactly_300_characters_passes(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    sentence = ("The picture was online before the day. " * 8)[:299] + "."
    assert len(sentence) == report.OPEN_TEXT_CHARS
    result, _, _ = open_report(ooc_open, tmp_path, capsys, *agent_flags(sentence=sentence))
    assert result.agent_verdict is not None
    assert result.agent_verdict.sentence.text == sentence
    code, err = refused(ooc_open, tmp_path, capsys, *agent_flags(sentence=sentence + "x"))
    assert code == 2
    assert "300" in err


def test_ac2_the_limit_counts_the_cleaned_text(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Over 300 characters as given, within 300 once hidden characters are removed: passes."""
    sentence = "The picture was online before the day the post names." + "\u200b" * 300
    result, _, _ = open_report(ooc_open, tmp_path, capsys, *agent_flags(sentence=sentence))
    assert result.agent_verdict is not None
    assert result.agent_verdict.sentence.text == SENTENCE


def test_the_summary_names_the_agents_verdict(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = write(tmp_path, "draft.md", NEUTRAL)
    flags = agent_flags("MANIPULATED", confidence="low")
    _, _, out = make_report(ooc_open, capsys, "--text", str(path), *flags)
    assert (
        "agent's verdict: MANIPULATED (nearest MANIPULATED, differs from the rules' verdict)"
        in out.splitlines()
    )


@pytest.mark.parametrize(
    "fields",
    [
        {"value": "OUT_OF_CONTEXT", "nearest": "MANIPULATED"},
        {"why_new": {"text": "Because."}},
        {"value": "STAGED", "new_label": True, "differs": True},
        {"value": "STAGED", "new_label": True, "why_new": {"text": "Because."}, "differs": False},
        {
            "value": "AUTHENTIC",
            "nearest": "AUTHENTIC",
            "new_label": True,
            "why_new": {"text": "B."},
        },
        {"confidence": None},
        {"value": "UNVERIFIED", "nearest": "UNVERIFIED"},
    ],
)
def test_the_agent_verdict_record_is_consistent(fields: dict[str, object]) -> None:
    base: dict[str, object] = {
        "value": "OUT_OF_CONTEXT", "nearest": "OUT_OF_CONTEXT", "new_label": False,
        "why_new": None, "confidence": "medium", "sentence": {"text": SENTENCE}, "cited": ["E1"],
        "differs": False,
    }  # fmt: skip
    AgentVerdict.model_validate(base)
    with pytest.raises(ValidationError):
        AgentVerdict.model_validate({**base, **fields})


# --- AC4: the header and the answer's two lines -------------------------------------------------


def header(md: str) -> list[str]:
    """The lines of report.md between `# Report` and the agent line, blanks dropped."""
    lines = md.splitlines()
    start = lines.index("# Report") + 1
    end = lines.index(OPEN_AGENT_LINE)
    return [line for line in lines[start:end] if line]


def test_ac4_the_same_verdict_as_the_rules(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, md, answer = open_report(ooc_open, tmp_path, capsys, *agent_flags())
    assert md.splitlines()[0] == OPEN_MODE_LINE
    assert header(md) == [
        f"**Agent's verdict: OUT_OF_CONTEXT** (medium) - {SENTENCE}",
        "The rules give: OUT_OF_CONTEXT (medium).",
        "Integrity (rules): UNKNOWN; claims (rules): C1 (time) CONTRADICTED",
    ]
    assert AGENT_LINE not in md
    assert answer.splitlines()[:3] == [
        f"Agent's verdict: OUT_OF_CONTEXT (medium) - {SENTENCE}",
        "The rules give: OUT_OF_CONTEXT (medium).",
        "",
    ]


def test_ac4_a_different_verdict_is_said_to_differ(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = agent_flags("MANIPULATED", confidence="low", sentence="The sky was replaced.")
    _, md, answer = open_report(ooc_open, tmp_path, capsys, *flags)
    assert header(md)[:2] == [
        "**Agent's verdict: MANIPULATED** (low) - The sky was replaced.",
        "The rules give: OUT_OF_CONTEXT (medium). The agent's verdict differs from the rules'.",
    ]
    assert answer.splitlines()[:2] == [
        "Agent's verdict: MANIPULATED (low) - The sky was replaced.",
        "The rules give: OUT_OF_CONTEXT (medium). The agent's verdict differs from the rules'.",
    ]


def test_ac4_a_new_label_with_its_nearest(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = agent_flags(
        "STAGED_SCENE",
        confidence="medium",
        sentence="The flood was re-enacted for a film.",
        nearest="OUT_OF_CONTEXT",
        why_new="The scene is real but was staged, which none of the five says.",
    )
    _, md, answer = open_report(ooc_open, tmp_path, capsys, *flags)
    assert header(md)[:3] == [
        "**Agent's verdict: STAGED_SCENE** (medium) - The flood was re-enacted for a film.",
        "New label; nearest verdict: OUT_OF_CONTEXT. Why none of the five fits: The scene is "
        "real but was staged, which none of the five says.",
        "The rules give: OUT_OF_CONTEXT (medium). The agent's verdict differs from the rules'.",
    ]
    assert answer.splitlines()[:2] == [
        "Agent's verdict: STAGED_SCENE (medium) - The flood was re-enacted for a film. "
        "Nearest: OUT_OF_CONTEXT.",
        "The rules give: OUT_OF_CONTEXT (medium). The agent's verdict differs from the rules'.",
    ]


def test_ac4_an_agent_unverified_beside_a_decided_rules_verdict(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = agent_flags("UNVERIFIED", confidence=None, sentence="One copy is not enough.")
    _, md, answer = open_report(ooc_open, tmp_path, capsys, *flags, draft="One site only.\n")
    assert header(md)[:2] == [
        "**Agent's verdict: UNVERIFIED** (not decided) - One copy is not enough.",
        "The rules give: OUT_OF_CONTEXT (medium). The agent's verdict differs from the rules'.",
    ]
    assert answer.splitlines()[:2] == [
        "Agent's verdict: UNVERIFIED (not decided) - One copy is not enough.",
        "The rules give: OUT_OF_CONTEXT (medium). The agent's verdict differs from the rules'.",
    ]


def test_ac4_a_decided_agent_verdict_beside_rules_unverified(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = open_run("UNVERIFIED/missing", tmp_path, capsys)
    flags = agent_flags("OUT_OF_CONTEXT", confidence="low")
    _, md, answer = open_report(run, tmp_path, capsys, *flags)
    assert header(md)[1] == (
        "The rules give: UNVERIFIED (not decided). The agent's verdict differs from the rules'."
    )
    assert answer.splitlines()[1] == header(md)[1]


def test_ac4_the_appendix_and_the_answer_keep_the_board_facts(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    strict_run = board_for("OUT_OF_CONTEXT/medium", tmp_path / "strict", capsys, mode="agent")
    write(tmp_path, "neutral.md", "The board's reading stands.\n")
    make_report(strict_run, capsys, "--text", str(tmp_path / "neutral.md"))
    strict_answer = (strict_run.path / ANSWER_MD).read_text("utf-8").splitlines()
    _, md, answer = open_report(ooc_open, tmp_path, capsys, *agent_flags())
    assert answer.splitlines()[3:] == [
        line.replace(strict_run.path.as_posix(), ooc_open.path.as_posix())
        for line in strict_answer[2:]
    ]
    assert md.index(OPEN_AGENT_LINE) < md.index(NEUTRAL.strip()) < md.index("## 5. Earliest copies")


# --- AC5: the open wording check ----------------------------------------------------------------


def test_ac5_the_rules_verdict_named_in_the_draft_passes(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = agent_flags("MANIPULATED", confidence="low", sentence="The sky was replaced.")
    draft = "The rules say OUT_OF_CONTEXT from E1, but the picture is manipulated: E1 shows it.\n"
    result, _, _ = open_report(ooc_open, tmp_path, capsys, *flags, draft=draft)
    assert result.agent_verdict is not None
    assert result.agent_verdict.value == "MANIPULATED"


def test_ac5_a_third_verdict_is_refused(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = agent_flags("MANIPULATED", confidence="low", sentence="The sky was replaced.")
    code, err = refused(ooc_open, tmp_path, capsys, *flags, draft="E1: it is ai-generated.\n")
    assert code == 1
    assert '"is ai-generated" (AI_GENERATED)' in err


@pytest.mark.parametrize("flag", ["--verdict-sentence", "--why-new"])
def test_ac5_the_flags_text_is_checked_too(
    flag: str, ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    values = {"--verdict-sentence": SENTENCE, "--why-new": "It was staged."}
    values[flag] = "It is authentic after all."
    flags = agent_flags(
        "STAGED_SCENE",
        sentence=values["--verdict-sentence"],
        nearest="OUT_OF_CONTEXT",
        why_new=values["--why-new"],
    )
    code, err = refused(ooc_open, tmp_path, capsys, *flags)
    assert code == 1
    assert flag in err
    assert "AUTHENTIC" in err


def test_ac5_the_label_and_a_claim_status_pass(
    ooc_open: RunDir, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    flags = agent_flags(
        "STAGED_AUTHENTIC_SCENE",
        nearest="OUT_OF_CONTEXT",
        why_new="A real place, a staged flood.",
    )
    draft = "STAGED_AUTHENTIC_SCENE: E1 shows it. I read C1 as SUPPORTED, not CONTRADICTED.\n"
    result, _, _ = open_report(ooc_open, tmp_path, capsys, *flags, draft=draft)
    assert result.agent_verdict is not None
    assert result.agent_verdict.new_label


# --- AC6: the record ----------------------------------------------------------------------------


def test_ac6_the_record_holds_the_judgement_and_the_agent_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = open_run("OUT_OF_CONTEXT/high", tmp_path / "high", capsys)
    flags = agent_flags(
        "STAGED_SCENE",
        sentence="A staged​  scene.",
        nearest="OUT_OF_CONTEXT",
        why_new="  Staged,\nnot shared out of context. ",
    )
    draft = "E2 first, then E1, then E2 again.\n"
    result, _, _ = open_report(run, tmp_path, capsys, *flags, draft=draft)
    assert result.judgement == "open"
    av = result.agent_verdict
    assert av is not None
    assert (av.value, av.nearest, av.new_label, av.confidence) == (
        "STAGED_SCENE",
        "OUT_OF_CONTEXT",
        True,
        "medium",
    )
    assert av.sentence.text == "A staged scene."
    assert av.sentence.agent is True
    assert av.why_new is not None
    assert av.why_new.text == "Staged, not shared out of context."
    assert av.cited == ["E2", "E1"]
    assert av.differs  # a new label always differs
    data = json.loads((run.path / REPORT_JSON).read_text("utf-8"))["result"]
    assert data["judgement"] == "open"
    assert data["agent_verdict"]["cited"] == ["E2", "E1"]


@pytest.mark.parametrize(
    ("value", "confidence", "differs"),
    [("OUT_OF_CONTEXT", "high", False), ("AUTHENTIC", "low", True)],
)
def test_ac6_differs_compares_with_the_rules_verdict(
    value: str,
    confidence: str,
    differs: bool,
    ooc_open: RunDir,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    flags = agent_flags(value, confidence=confidence, sentence="My reading.")
    result, _, _ = open_report(ooc_open, tmp_path, capsys, *flags, draft="E1 decides.\n")
    av = result.agent_verdict
    assert av is not None
    assert (av.nearest, av.new_label, av.why_new, av.differs) == (value, False, None, differs)


# --- AC7: deterministic, hashed in the params ---------------------------------------------------


def test_ac7_the_record_and_the_answer_are_deterministic_and_hashed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from irr_common.hashing import sha256_bytes

    run = open_run("OUT_OF_CONTEXT/medium", tmp_path, capsys)
    outputs = []
    for _ in range(2):  # the same inputs twice on one run
        open_report(run, tmp_path, capsys, *agent_flags())
        record = (run.path / REPORT_JSON).read_bytes()
        answer = (run.path / ANSWER_MD).read_bytes()
        params = json.loads(record)["params"]
        assert params["answer_sha256"] == sha256_bytes(answer)
        assert params["markdown_sha256"] == sha256_bytes((run.path / REPORT_MD).read_bytes())
        outputs.append((record, answer))
    assert outputs[0] == outputs[1]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("C1 is UNVERIFIED to me.", []),  # a claim status: not checked in an open run
        ("C1 is SUPPORTED, C2 is CONTRADICTED.", []),
        ("The rules say OUT_OF_CONTEXT; I say MANIPULATED.", []),
        (
            "Overall it is UNVERIFIED.",
            ['"is unverified" (UNVERIFIED)', "UNVERIFIED"],
        ),  # untied: a verdict, neither allowed one
        ("It is AUTHENTIC.", ['"is authentic" (AUTHENTIC)', "AUTHENTIC"]),
        ("Verdict: authentic.", ['"Verdict: authentic" (AUTHENTIC)']),
        ("STAGED_SCENE: out of context.", []),  # the label, and an allowed verdict's words
        # A negation states the verdict it implies (data/report-verdict-terms.json): refused.
        ("STAGED_SCENE, not out of context.", ['"not out of context" (AUTHENTIC)']),
    ],
)
def test_ac5_the_open_rule_on_its_own(text: str, found: list[str]) -> None:
    from irr_common.report_text import load_verdict_terms, wording_violations

    terms = load_verdict_terms()
    statuses: dict[str, ClaimStatus] = {"C1": "CONTRADICTED", "C2": "UNVERIFIED"}
    got = wording_violations(
        text, "MANIPULATED", statuses, terms, also="OUT_OF_CONTEXT", label="STAGED_SCENE"
    )
    assert got == found


def test_ac5_the_strict_rule_is_unchanged_without_the_open_arguments() -> None:
    from irr_common.report_text import load_verdict_terms, wording_violations

    terms = load_verdict_terms()
    statuses: dict[str, ClaimStatus] = {"C1": "CONTRADICTED"}
    assert wording_violations("C1 is SUPPORTED.", "OUT_OF_CONTEXT", statuses, terms) == [
        "SUPPORTED"
    ]
    assert wording_violations("It is MANIPULATED.", "OUT_OF_CONTEXT", statuses, terms) == [
        '"is manipulated" (MANIPULATED)',
        "MANIPULATED",
    ]
