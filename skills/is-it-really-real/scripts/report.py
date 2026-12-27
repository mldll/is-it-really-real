# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "pydantic>=2.12.2",
#     "tldextract==5.4.0",
# ]
# ///
"""The report of a run (task M6-02; ADR-0027 section 3).

Reads `report/verdict.json` and requires it current (`irr_common.report_inputs`: the board
derives the same verdict from the same files now; else exit 1 "run board.py verdict first",
nothing written). Writes `report/report.json` (`irr.report/1`, the template report, the same in
every mode) and `report/report.md` rendered from it, in the mode the run recorded at
`board.py init` (setting `report`, M6-08; never read from the settings files again):

- `agent` (default): the board's fixed header (verdict, confidence, integrity, each claim's
  status, then "The text below was written by the agent; the verdict above is the board's."),
  the agent's draft (`--text`), then sections 5-10 as an appendix "From the board and the cited
  files". The draft loses control and format characters, raw HTML, images and links (clean
  `http(s)` autolinks stay); `{{quote:E<n>}}` becomes item E<n>'s quote, escaped and marked.
  A draft that names another verdict than the board's (a canonical verdict or claim-status
  name, or a phrase of `data/report-verdict-terms.json`, also negated) is refused: exit 1,
  nothing written, each phrase named on stderr with its line and the rule it breaks.
- `noted`: the template report with the agent's note (`--note`, at most 800 characters) after
  section 4, headed "The agent's reading; not part of the verdict"; the same wording check.
- `strict`: the template report only.

Sections: 1 verdict, 2 claimed context, 3 why, 4 what is missing, 5 earliest copies, 6
evidence, 7 searches run (the skip notice of ADR-0019 section 9 when no reverse search ran:
`--search-skipped` is then required and names the reason), 8 evidence image (when
`report/evidence.json` is current), 9 credits and limits, 10 run. Untrusted text is marked in
the JSON and escaped in the Markdown. Withdrawn items are listed under "Withdrawn" (section 6).

Also writes `report/answer.md` (G6, M6-15; `<stem>-answer.md` for another `--out`): the verdict
and its sentence, at most 3 lines of deciding (else the strongest) evidence, at most 2 of what
is missing, the earliest copy (else the earliest dated copy a cited item shows, said to be of
no earliest class, M6-26) or "none found", the files, and the skip notice when no reverse
search ran; board facts only, for the agent to relay. Its sha256 is in the record's params, as
report.md's is.

Input checks (B-226, ADR-0030 section 8): the run's settings in `board.json` must equal those
`board.py init` recorded in `board/init.json` (a recorded output), and every withdrawn item
must match its recorded `board/withdraw-E<n>.json` and the reverse; else exit 1, nothing
written.

Open runs (judgement `open`, ADR-0035 sections 2 and 5, M8-03): the agent states its own verdict
with `--verdict` (one of the five values, or a new label `^[A-Z][A-Z0-9_]{2,39}$` with
`--nearest` and `--why-new`), `--confidence` (low, medium, high; none for `UNVERIFIED`) and
`--verdict-sentence`; a strict run refuses each of these flags. The report's header shows the
agent's verdict, then the rules' verdict and whether they differ, then "The text below was written
by the agent; the verdict above is the agent's, the rules' verdict is shown beside it."; sections
5-10 follow as the appendix and `report.json`'s sections are the rules' template report, as in a
strict run, with `judgement` and `agent_verdict` added. A decided agent verdict (its nearest is not
`UNVERIFIED`) needs the draft to name at least one active item (`E<n>`, also as
`{{quote:E<n>}}`); an unknown or withdrawn `E<n>` is refused. The wording check then refuses a
verdict other than the agent's nearest and the rules' verdict, in the draft and in the flags' text;
the new label is allowed and claim-status names are not checked. A new label that names another
verdict or status than its nearest is refused (exit 2, ADR-0038 section 6), and so is, with the
wording check's exit code, a verdict given to the rules that is not theirs. In every run a stated
confidence must be the one recorded beside its verdict (M10-05). `answer.md` begins with the
agent's verdict and the rules' instead of the board's verdict line. An open run may also state a
reverse search it left out by choice (M9-01): `--search-skipped chosen` with the agent's reason in
`--search-skipped-why` (cleaned and checked as the sentence is), shown after the skip notice in
`report.md` and `answer.md`; a strict run refuses `chosen`. The reason is the agent's statement,
not evidence that no earlier copy exists.

Claims-mode runs (ADR-0036, M9-08): `report.json` holds `irr_common.report_claims_model`'s result
(`board_mode` `claims`; `mode` stays the report mode), and `report.md` its own sections: the run's
settings and input, the verdict (the agent's first in an open run), the claims with their span,
status and counted origins, what was not checked, the sources on network lists, evidence, the
recorded text searches, why, what is missing, credits and limits, the run. The verdict values are
`SUPPORTED`, `CONTRADICTED` and `UNVERIFIED`; the flags of an open run work alike with them;
`--search-skipped` is refused; a wording refusal is exit 2.

Meaning: the report repeats what the board, the verdict and the cited files say; it adds no
finding and is never cited (`BOARD_OUTPUT_CITED`). In an open run the agent's verdict is the
agent's judgement of the evidence, shown beside the rules' and marked as the agent's; it changes
no rule and not the board's verdict. A verdict other than `UNVERIFIED` says the
cited evidence meets the rules, not that it proves the media or its context genuine or false;
`UNVERIFIED` says the evidence does not decide, not that the media is fake.

Example:
    uv run scripts/report.py --run irr-runs/20260101T000000Z-1a2b3c4d --text draft.md
"""

import argparse
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import irr_common
from irr_common import envelope, outputs
from irr_common.board_model import Board
from irr_common.board_rules import ClaimStatus, ClaimsVerdict, Confidence, Verdict
from irr_common.board_store import (
    INIT_FILE,
    INIT_SCHEMA,
    InitRecord,
    load_board,
    withdrawal_mismatches,
)
from irr_common.cli import (
    BadInputError,
    ExitCode,
    IrrError,
    RefusedError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.envelope import Envelope, InputRef, parse_json_bytes
from irr_common.hashing import sha256_bytes
from irr_common.jsonio import atomic_write_bytes
from irr_common.report_build import AGENT_TEXT_CHARS, Built, agent, build_report, clean
from irr_common.report_claims import (
    CLAIMS_TITLES,
    build_claims_report,
    claims_verdict_of,
    render_claims,
    render_claims_answer,
)
from irr_common.report_claims_model import ClaimsAgentVerdict, ClaimsReportResult
from irr_common.report_claims_wording import claims_wording_findings
from irr_common.report_inputs import CurrentVerdict, current_verdict
from irr_common.report_model import REPORT_FILE, SCHEMA, AgentText, AgentVerdict, ReportResult
from irr_common.report_render import clean_draft, quotes_of, render, render_answer
from irr_common.report_text import (
    CLAIMS_REFUSED_LABELS,
    CLAIMS_VERDICTS,
    MODES,
    REFUSED_LABELS,
    SKIP_REASONS,
    VERDICTS,
    ReportMode,
    SkipReason,
    StatedLevels,
    VerdictTerms,
    WordingFinding,
    label_conflict,
    load_verdict_terms,
    seen_text,
    wording_findings,
)
from irr_common.rundir import RunDir
from pydantic import JsonValue, ValidationError

TOOL = "report"
REPORT_DIR = "report"
RESERVED_STEMS = ("verdict", "evidence", "answer")  # board.py verdict, evidence.py, answer.md
NOTE_CHARS = 800
MAX_INPUT_BYTES = 64 * 1024
OPEN_TEXT_CHARS = 300  # --verdict-sentence and --why-new (M8-03)
LABEL_RE = re.compile(r"^[A-Z][A-Z0-9_]{2,39}$")
URL_RE = re.compile(r"(?i)\b(?:[a-z][a-z0-9+.-]*://|www\.)[^\s<>]*")
ITEM_RE = re.compile(r"(?<![A-Za-z0-9_])E([1-9][0-9]*)(?![A-Za-z0-9_])")
AgentConfidence = Literal["low", "medium", "high"]


@dataclass(frozen=True)
class OpenFlags:
    """The agent's verdict as given on the command line (M8-03); None for a flag not given."""

    verdict: str | None = None
    nearest: str | None = None
    why_new: str | None = None
    confidence: str | None = None
    sentence: str | None = None
    skip_why: str | None = None  # --search-skipped-why (M9-01)

    def given(self) -> list[str]:
        """The flags given, in the order `--help` lists them."""
        named = (
            ("--verdict", self.verdict),
            ("--nearest", self.nearest),
            ("--why-new", self.why_new),
            ("--confidence", self.confidence),
            ("--verdict-sentence", self.sentence),
            ("--search-skipped-why", self.skip_why),
        )
        return [flag for flag, value in named if value is not None]


@dataclass(frozen=True)
class OpenVerdict[V: str]:
    """The agent's verdict after the flag checks, before the draft is read; `V` holds the
    verdict values of the run's mode."""

    value: str
    nearest: V
    new_label: bool
    why_new: AgentText | None
    confidence: AgentConfidence | None
    sentence: AgentText


class WordingError(IrrError):
    """The agent's words name another verdict than the board's (exit 1, nothing written)."""

    default_code = ExitCode.CHECK_FAILED


class RecordMismatchError(IrrError):
    """board.json differs from what board.py recorded in the ledger (exit 1, nothing written)."""

    default_code = ExitCode.CHECK_FAILED


def _recorded_result(run: RunDir, path: str, schema: str) -> bytes | None:
    """The bytes of the latest ledger record of `path` when it has `schema` and its bytes are
    as recorded, else None."""
    record = outputs.latest_records(run).get(path)
    if record is None or record.schema_ != schema:
        return None
    return outputs.recorded_bytes(run, record)


def check_board_records(run: RunDir, board: Board) -> None:
    """B-226 and ADR-0030 section 8: the board's mode and settings equal `board/init.json`, and
    the withdrawn items equal the run's recorded withdraw records (ID, time, reason), both
    ways. RecordMismatchError (exit 1) otherwise: board.json was edited by hand or a record is
    missing. The ledger stops accidental edits, not a determined forger (EVIDENCE-RULES 4)."""
    hint = "board.json must stay as board.py wrote it; start a new run"
    data = _recorded_result(run, INIT_FILE, INIT_SCHEMA)
    if data is None:
        raise RecordMismatchError(
            f"the run has no recorded {INIT_FILE}: its settings cannot be checked", hint=hint
        )
    try:
        init = Envelope[InitRecord].model_validate(parse_json_bytes(data, INIT_FILE)).result
    except ValidationError as err:
        raise RecordMismatchError(f"{INIT_FILE} is not an {INIT_SCHEMA} record", hint=hint) from err
    if init.mode != board.mode or init.settings != board.settings:
        changed = sorted(
            name
            for name in {*init.settings, *board.settings}
            if init.settings.get(name) != board.settings.get(name)
        )
        raise RecordMismatchError(
            "board.json's settings differ from those board.py init recorded "
            f"({', '.join(changed) or 'mode'})",
            hint=hint,
        )
    mismatches = withdrawal_mismatches(run, board)  # ADR-0032 Q11: shared with check
    if mismatches:
        raise RecordMismatchError(mismatches[0][1], hint=hint)


def out_paths(run: RunDir, out: str | None) -> tuple[Path, Path]:
    """The record's path (`--out`, default `report/report.json`) and `report.md`'s (same stem,
    `.md`). RunDir rules first; then RefusedError (exit 4) unless it lies under `report/`
    (spelled exactly so, `RunDir.spelled_first`: `REPORT/r.json` is refused on every platform,
    B-227), has a `.json` name and its stem is not `verdict` or `evidence` (the board's other
    outputs)."""
    given = out or REPORT_FILE
    path = run.output_path(given)
    rel = run.relative(path)
    parts = rel.split("/")
    if len(parts) < 2 or parts[0] != REPORT_DIR or run.spelled_first(given) != REPORT_DIR:
        raise RefusedError(
            f"--out must name a file under {REPORT_DIR}/: {clean(given, 120)}",
            hint=f"the report is a board output; use {REPORT_FILE}",
        )
    # Exactly `.json`: `report.JSON` would share `report.md` with `report.json` (C6).
    stem = path.stem.casefold()
    if path.suffix != ".json" or stem in RESERVED_STEMS or stem.endswith("-answer"):
        raise RefusedError(
            "--out must name a .json record other than report/verdict.*, report/evidence.*, "
            "report/answer.* and report/*-answer.* (answer.md is written next to the record), "
            f"not {clean(rel, 120)}",
            hint=f"use {REPORT_FILE}; report.md is written next to it",
        )
    return path, path.with_suffix(".md")


def read_text_file(path: Path, flag: str, limit: int) -> str:
    """A draft or note: UTF-8, at most `limit` characters (BadInputError, exit 2)."""
    try:
        with path.open("rb") as handle:
            data = handle.read(MAX_INPUT_BYTES + 1)
    except OSError as err:
        raise BadInputError(f"{flag}: cannot read {path.name}: {err.strerror or err}") from err
    if len(data) > MAX_INPUT_BYTES:
        raise BadInputError(f"{flag}: {path.name} is larger than {MAX_INPUT_BYTES} bytes")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise BadInputError(f"{flag}: {path.name} is not UTF-8 text") from err
    if len(text) > limit:
        raise BadInputError(
            f"{flag}: {path.name} has {len(text)} characters; the limit is {limit}",
            hint="shorten it: the board's sections follow in the report anyway",
        )
    return text


def check_mode(mode: ReportMode, text: Path | None, note: Path | None) -> None:
    """Each mode takes its own input only (exit 2 otherwise)."""
    if mode == "agent" and text is None:
        raise BadInputError(
            "this run's report mode is agent: pass --text DRAFT.md with your report text",
            hint="the mode was recorded by board.py init (setting report)",
        )
    if mode != "agent" and text is not None:
        raise BadInputError(f"this run's report mode is {mode}: --text is not taken")
    if mode != "noted" and note is not None:
        raise BadInputError(f"this run's report mode is {mode}: --note is taken in noted only")


def stated_levels[V: str](
    rules: V, confidence: Confidence, opened: OpenVerdict[V] | None = None
) -> StatedLevels:
    """The confidence the agent's words may state (M10-05): the rules' beside their verdict and,
    in an open run, the agent's beside its nearest verdict and its label. An undecided verdict
    has none."""
    own = frozenset({confidence} - {"none"})
    by_name: dict[str, frozenset[str]] = {rules: own}
    if opened is not None:
        given = frozenset(() if opened.confidence is None else (opened.confidence,))
        by_name[opened.nearest] = by_name.get(opened.nearest, frozenset()) | given
        by_name[opened.value] = by_name.get(opened.value, frozenset()) | given
        return StatedLevels(by_name, own, given)
    return StatedLevels(by_name, own)


def check_wording(
    raw: str,
    prepare: Callable[[str], str],
    terms: VerdictTerms,
    verdict: Verdict,
    confidence: Confidence,
    statuses: dict[str, ClaimStatus],
    flag: str,
) -> None:
    """Refuse (WordingError, exit 1) a draft or note whose words, as the report shows them
    (`prepare(raw)`), name another verdict or confidence than the board's; stderr names each
    phrase, its line in the file and the rule (G20, M6-15)."""
    stated = stated_levels(verdict, confidence)
    found = wording_findings(raw, prepare, verdict, statuses, terms, stated=stated)
    if found:
        raise WordingError(
            f"{flag}: the agent's text names another verdict than the board's ({verdict}), "
            "denies it or states another confidence; "
            f"{len(found)} phrase(s) refused:\n" + "\n".join(f"  {flag} {f.text()}" for f in found),
            hint="rephrase without those words (also a negation is refused), or cite the item "
            "with {{quote:E<n>}}; the board's verdict is stated above the text",
        )


@dataclass(frozen=True)
class VerdictWords[V: str]:
    """The verdict values of a run's mode, their number in words and the names a new label may
    not take, for the flag checks and their messages."""

    values: tuple[V, ...]
    count: str
    refused: tuple[str, ...]
    refused_words: str

    def value(self, given: str) -> V | None:
        """`given` as one of the verdict values, else None."""
        return next((v for v in self.values if v == given), None)


MEDIA_WORDS: VerdictWords[Verdict] = VerdictWords(
    VERDICTS, "five", REFUSED_LABELS, "an integrity or claim-status name"
)
CLAIMS_WORDS: VerdictWords[ClaimsVerdict] = VerdictWords(
    CLAIMS_VERDICTS, "three", CLAIMS_REFUSED_LABELS, "a verdict or integrity name of a media run"
)


def _open_text(value: str, flag: str) -> AgentText:
    """A text flag of an open run, cleaned like the draft (Cc and Cf removed, whitespace
    collapsed); BadInputError (exit 2) when it is empty or longer than OPEN_TEXT_CHARS."""
    cleaned = clean(value, MAX_INPUT_BYTES)
    if not cleaned:
        raise BadInputError(f"{flag} is empty")
    if len(cleaned) > OPEN_TEXT_CHARS:
        raise BadInputError(
            f"{flag} has {len(cleaned)} characters; the limit is {OPEN_TEXT_CHARS}",
            hint="one sentence; the reasons go in the draft (--text)",
        )
    return AgentText(text=cleaned)


def check_open_flags[V: str](flags: OpenFlags, words: VerdictWords[V]) -> OpenVerdict[V]:
    """The agent's verdict of an open run from its flags (ADR-0035 section 2), or BadInputError
    (exit 2): `--verdict` and `--verdict-sentence` are required; a new label needs `--nearest`
    and `--why-new`, may not be an integrity or claim-status name and names no verdict but its
    nearest (`label_conflict`, M10-05); one of the five takes neither;
    `--confidence` is required unless the verdict (or its nearest) is `UNVERIFIED`, and refused
    for it. `words` are the values of the run's mode (a claims run has three,
    M9-08). A valid verdict says the flags fit together, not that it suits the evidence."""
    if flags.verdict is None:
        raise BadInputError(
            f"this run's judgement is open: --verdict is required (one of the {words.count} "
            "verdict values, or a new label with --nearest and --why-new)",
            hint="the judgement was recorded by board.py init (setting judgement)",
        )
    value = flags.verdict
    known = words.value(value)
    new_label = known is None
    if new_label:
        if not LABEL_RE.fullmatch(value):
            raise BadInputError(
                f"--verdict {clean(value, 60)!r} is neither one of the {words.count} verdict "
                f"values ({', '.join(words.values)}) nor a new label (A-Z, 0-9 and _, 3 to 40 "
                "characters, starting with a letter)"
            )
        if value in words.refused:
            raise BadInputError(
                f"--verdict {value}: a new label may not be {words.refused_words} "
                f"({', '.join(words.refused)})"
            )
        if flags.nearest is None:
            raise BadInputError(
                f"--nearest is required with a new label ({value}): the nearest of the "
                f"{words.count} verdict values"
            )
        if flags.why_new is None:
            raise BadInputError(
                f"--why-new is required with a new label ({value}): why none of the "
                f"{words.count} fits"
            )
    else:
        if flags.nearest is not None:
            raise BadInputError(f"--nearest is taken with a new label only, not with {value}")
        if flags.why_new is not None:
            raise BadInputError(f"--why-new is taken with a new label only, not with {value}")
    nearest = known if known is not None else words.value(flags.nearest or "")
    if nearest is None:  # argparse takes the values of both modes
        raise BadInputError(f"--nearest must be one of {', '.join(words.values)}")
    part = label_conflict(value, nearest, load_verdict_terms()) if new_label else None
    if part is not None:  # ADR-0038 section 6, M10-05
        raise BadInputError(
            f"--verdict {value}: a new label may not name a verdict or claim status other than "
            f"its nearest ({nearest}), nor be one with other separators or a single word of the "
            f"wording lists; it holds {part}",
            hint=f"{part}: choose a label without it",
        )
    confidence: AgentConfidence | None = None
    if nearest == "UNVERIFIED":
        if flags.confidence is not None:
            raise BadInputError("--confidence is not taken for UNVERIFIED (not decided)")
    else:
        confidences: dict[str, AgentConfidence] = {"low": "low", "medium": "medium", "high": "high"}
        if flags.confidence not in confidences:
            raise BadInputError(f"--confidence is required for {value}: low, medium or high")
        confidence = confidences[flags.confidence]
    if flags.sentence is None:
        raise BadInputError(
            "--verdict-sentence is required in an open run: the verdict in your own words"
        )
    sentence = _open_text(flags.sentence, "--verdict-sentence")
    why_new = _open_text(flags.why_new, "--why-new") if flags.why_new is not None else None
    return OpenVerdict(value, nearest, new_label, why_new, confidence, sentence)


def _shown_text(raw: str) -> str:
    """The draft as `report.md` shows it, a placeholder read as its item's ID, with web
    addresses taken out: an `E<n>` in an HTML comment, a link target or a URL is no citation,
    because the reader does not see it as one."""
    shown = seen_text(clean_draft(raw, lambda eid: f" {eid} "))
    return URL_RE.sub(" ", shown)


def check_skip_why(search_skipped: SkipReason | None, why: str | None) -> AgentText | None:
    """The agent's reason for a reverse search it left out (M9-01, ADR-0035 section 4), cleaned
    as the other open texts, or None; BadInputError (exit 2) when `--search-skipped chosen` comes
    without it, or it comes without `chosen`. Whether a reverse search ran is checked later,
    with the run's records. A reason says why the agent left the search out, not that the
    verdict needs no earlier copy."""
    if search_skipped == "chosen" and why is None:
        raise BadInputError(
            "--search-skipped chosen needs --search-skipped-why: the reason you left the reverse "
            "search out",
            hint="one sentence; it is shown after the skip notice in the report and the answer",
        )
    if why is None:
        return None
    if search_skipped != "chosen":
        raise BadInputError(
            "--search-skipped-why is taken only with --search-skipped chosen",
            hint="declined, no-provider and failed state their reason themselves",
        )
    return _open_text(why, "--search-skipped-why")


def cited_items[V: str](raw: str, board: Board, verdict: OpenVerdict[V]) -> list[str]:
    """The active items the draft names (`E<n>`, also inside `{{quote:E<n>}}`), in order of
    first mention, on the text as a reader sees it. BadInputError (exit 2) for an item that is
    not on the board or is withdrawn, and for a decided agent verdict that names none (ADR-0035
    section 2). Naming an item says the agent rests on it, not that it supports the verdict."""
    status = {e.id: e.withdrawn is None for e in board.evidence}
    named = list(dict.fromkeys(f"E{m.group(1)}" for m in ITEM_RE.finditer(_shown_text(raw))))
    for eid in named:
        if eid not in status:
            raise BadInputError(
                f"--text names {eid}, which is not on the board",
                hint="name the board's items (board.py show lists them)",
            )
        if not status[eid]:
            raise BadInputError(
                f"--text names {eid}, which is withdrawn: a withdrawn item supports no verdict",
                hint="name the active items the verdict rests on",
            )
    if verdict.nearest != "UNVERIFIED" and not named:
        raise BadInputError(
            f"the agent's verdict {verdict.value} names no evidence item: name the items it "
            "rests on (E<n>)"
        )
    return named


def check_open_wording(
    raw: str,
    prepare: Callable[[str], str],
    terms: VerdictTerms,
    agent_verdict: OpenVerdict[Verdict],
    rules: Verdict,
    confidence: Confidence,
    statuses: dict[str, ClaimStatus],
    flag: str,
) -> None:
    """The open run's wording check (ADR-0035 section 5): refuse (WordingError, exit 1) words
    naming a verdict other than the agent's nearest and the rules' verdict, giving the rules
    another verdict than theirs, or stating a confidence that is not the one recorded beside its
    verdict (M10-05); the new label passes and claim-status names are not checked."""
    label = agent_verdict.value if agent_verdict.new_label else None
    found = wording_findings(
        raw,
        prepare,
        agent_verdict.nearest,
        statuses,
        terms,
        also=rules,
        label=label,
        stated=stated_levels(rules, confidence, agent_verdict),
    )
    if found:
        raise WordingError(
            f"{flag}: the agent's text names a verdict other than the agent's "
            f"({agent_verdict.nearest}) and the rules' ({rules}), gives the rules another one or "
            f"states a confidence other than the recorded; {len(found)} phrase(s) "
            "refused:\n" + "\n".join(f"  {flag} {f.text()}" for f in found),
            hint="rephrase without those words (also a negation is refused), or cite the item "
            "with {{quote:E<n>}}",
        )


def run_report(
    run: RunDir,
    *,
    out: str | None,
    text: Path | None,
    note: Path | None,
    search_skipped: SkipReason | None,
    flags: OpenFlags | None = None,
) -> tuple[Envelope[ReportResult] | Envelope[ClaimsReportResult], Path]:
    """Check everything, then write `report.md` and its record. Nothing is written on any
    refusal. `flags` is the agent's verdict, taken in an open run only (M8-03). A claims-mode run
    has its own report (`_run_claims`, M9-08)."""
    paths = out_paths(run, out)
    board = load_board(run)
    recorded = board.settings["report"].value
    modes: dict[str, ReportMode] = {m: m for m in MODES}
    if recorded not in modes:  # pragma: no cover - the board model allows only these
        raise BadInputError(f"unknown report mode {recorded}")
    mode = modes[recorded]
    flags = flags or OpenFlags()
    if board.mode == "claims":
        if search_skipped is not None or flags.skip_why is not None:
            flag = "--search-skipped" if search_skipped is not None else "--search-skipped-why"
            raise BadInputError(
                f"{flag} is not taken for a claims-mode run: it is about the reverse search of a "
                "picture"
            )
        check_mode(mode, text, note)
        return _run_claims(run, paths, board, mode, text, note, flags)
    check_mode(mode, text, note)
    return _run_media(run, paths, board, mode, text, note, search_skipped, flags)


def _check_strict_flags(flags: OpenFlags) -> None:
    """A strict run takes no flag of the agent's verdict (BadInputError, exit 2)."""
    given = flags.given()
    if given:
        raise BadInputError(
            f"this run's judgement is strict: {given[0]} is not taken",
            hint="the judgement was recorded by board.py init (setting judgement)",
        )


def _current(run: RunDir, board: Board) -> CurrentVerdict:
    """The run's current verdict, derived from the same `board` the mode and settings came from,
    with the settings and withdrawals `board.py` recorded."""
    current = current_verdict(run)
    if current.board != board:
        raise RecordMismatchError("board.json changed while report.py read it", hint="run again")
    check_board_records(run, current.board)
    return current


def _quotes(board: Board) -> dict[str, str | None]:
    """The quotes `{{quote:E<n>}}` stands for. A withdrawn item's quote is not checked (ADR-0031
    section 1): never page text here."""
    return {
        e.id: (clean(e.quote, 500) if e.quote and e.withdrawn is None else None)
        for e in board.evidence
    }


def _draft(raw: str, board: Board, titles: frozenset[str] | None = None) -> str:
    """The draft as `report.md` shows it, its quotes filled in; BadInputError (exit 2) for a
    placeholder that names no item with a quote."""
    fill = quotes_of(_quotes(board))
    try:
        return clean_draft(raw, fill) if titles is None else clean_draft(raw, fill, titles)
    except KeyError as err:
        raise BadInputError(
            f"--text: {{{{quote:{clean(str(err.args[0]), 20)}}}}} names no item with a quote",
            hint="use {{quote:E<n>}} for an item E<n> of the board that has a quote and is "
            "not withdrawn",
        ) from err


def _run_media(
    run: RunDir,
    paths: tuple[Path, Path],
    board: Board,
    mode: ReportMode,
    text: Path | None,
    note: Path | None,
    search_skipped: SkipReason | None,
    flags: OpenFlags,
) -> tuple[Envelope[ReportResult], Path]:
    """The report of a media-mode run."""
    opened: OpenVerdict[Verdict] | None = None
    skip_why: AgentText | None = None
    if board.settings["judgement"].value == "strict":
        if search_skipped == "chosen":
            raise BadInputError(
                "this run's judgement is strict: --search-skipped chosen is not taken",
                hint="a strict run runs the reverse search when the upload is allowed; state "
                "why none ran with declined, no-provider or failed",
            )
        _check_strict_flags(flags)
    else:
        if mode != "agent":  # pragma: no cover - board.py init records report agent for open
            raise BadInputError(f"an open run needs report mode agent, not {mode}")
        # An open run's checks run in this order (M8-03): the flags (exit 2) before the verdict
        # is read, then the items the draft names (exit 2), then the wording (exit 1): the
        # draft, then --verdict-sentence, --why-new and --search-skipped-why (M9-01). A test
        # across several broken rules is backlog B-351.
        opened = check_open_flags(flags, MEDIA_WORDS)
        skip_why = check_skip_why(search_skipped, flags.skip_why)
    current = _current(run, board)
    terms = load_verdict_terms()
    report = current.verdict.result
    rules = report.media_verdict()
    stored: AgentText | None = None
    draft: str | None = None
    agent_verdict: AgentVerdict | None = None
    params: dict[str, JsonValue] = {"search_skipped": search_skipped}
    if mode == "agent" and text is not None:  # check_mode: agent always has a text
        raw = read_text_file(text, "--text", AGENT_TEXT_CHARS)
        if opened is not None:
            cited = cited_items(raw, current.board, opened)
            agent_verdict = AgentVerdict(
                value=opened.value,
                nearest=opened.nearest,
                new_label=opened.new_label,
                why_new=opened.why_new,
                confidence=opened.confidence,
                sentence=opened.sentence,
                cited=cited,
                differs=opened.new_label or opened.nearest != rules,
            )
        # The words the reader sees, as rendered, without the quotes (page text, marked).
        if opened is None:
            check_wording(
                raw,
                lambda text: clean_draft(text, lambda _: ""),
                terms,
                rules,
                report.confidence,
                dict(report.claims),
                "--text",
            )
        else:
            for words, prepare, flag in (
                (raw, lambda text: clean_draft(text, lambda _: ""), "--text"),
                (opened.sentence.text, lambda text: text, "--verdict-sentence"),
                *(
                    [(opened.why_new.text, lambda text: text, "--why-new")]
                    if opened.why_new is not None
                    else []
                ),
                *(
                    [(skip_why.text, lambda text: text, "--search-skipped-why")]
                    if skip_why is not None
                    else []
                ),
            ):
                check_open_wording(
                    words,
                    prepare,
                    terms,
                    opened,
                    rules,
                    report.confidence,
                    dict(report.claims),
                    flag,
                )
        draft = _draft(raw, current.board)
        stored = AgentText(text=draft)
        params["text_sha256"] = sha256_bytes(raw.encode("utf-8"))
    elif mode == "noted" and note is not None:
        raw = read_text_file(note, "--note", NOTE_CHARS)
        stored = agent(raw, NOTE_CHARS)
        check_wording(
            raw,
            lambda text: agent(text, NOTE_CHARS).text,
            terms,
            rules,
            report.confidence,
            dict(report.claims),
            "--note",
        )
        params["note_sha256"] = sha256_bytes(raw.encode("utf-8"))
    built: Built = build_report(
        run,
        current,
        mode=mode,
        agent_text=stored,
        skip_reason=search_skipped,
        terms=terms,
        agent_verdict=agent_verdict,
        skip_why=skip_why,
    )
    md_rel = run.relative(paths[1])
    markdown = render(built.result, md_rel.rsplit("/", 1)[0], draft=draft)
    answer = render_answer(built.result, report_md=md_rel, run_dir=run.path.as_posix())
    params.update(_text_hashes(markdown, answer))
    doc = Envelope[ReportResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=list(built.read.values()),
        params=params,
        result=built.result,
    )
    _write(run, paths, doc, markdown, answer)
    return doc, paths[1]


def _text_hashes(markdown: str, answer: str) -> dict[str, JsonValue]:
    """The params that tie `report.md` and `answer.md` to their record."""
    return {
        "markdown_sha256": sha256_bytes(markdown.encode("utf-8")),
        "answer_sha256": sha256_bytes(answer.encode("utf-8")),
    }


def _write[ResultT: (ReportResult, ClaimsReportResult)](
    run: RunDir, paths: tuple[Path, Path], doc: Envelope[ResultT], markdown: str, answer: str
) -> None:
    """Write `report.md`, `answer.md` and the record `doc`; on any refusal or failure the earlier
    files stay as they were."""
    record_path, md_path = paths
    answer_path = answer_path_of(md_path)
    md_rel, answer_rel = run.relative(md_path), run.relative(answer_path)
    # The checks `write_output` makes, before report.md is written (nothing left on refusal).
    outputs.ledger_file(run)
    run.check_replace(record_path, SCHEMA)
    run.check_replace(md_path, SCHEMA)
    run.check_replace(answer_path, SCHEMA)
    run.check_rerun(record_path, doc)
    read = [ref.path for ref in doc.inputs]
    for rel in (md_rel, answer_rel):
        if rel.casefold() in {p.casefold() for p in read}:
            raise RefusedError(f"refusing to write {rel} over a file it reads")
    sides = [
        (md_path, md_rel, markdown.encode("utf-8")),
        (answer_path, answer_rel, answer.encode("utf-8")),
    ]
    previous = {path: path.read_bytes() if path.is_file() else None for path, _, _ in sides}

    def restore() -> None:
        # No report.md or answer.md without its record: the earlier files stay as they were.
        for path, data in previous.items():
            if data is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write_bytes(path, data)

    try:
        for path, rel, data in sides:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_bytes(path, data)
            except OSError as err:
                raise BadInputError(f"cannot write {rel}: {err.strerror or err}") from err
        run.write_output(record_path, doc)
    except BaseException:
        restore()
        raise


# --- claims mode (M9-08) -----------------------------------------------------------------------


def check_claims_wording(
    raw: str,
    prepare: Callable[[str], str],
    terms: VerdictTerms,
    rules: ClaimsVerdict,
    confidence: Confidence,
    statuses: Mapping[str, ClaimStatus],
    flag: str,
    opened: OpenVerdict[ClaimsVerdict] | None = None,
) -> None:
    """The wording check of a claims-mode run (`claims_wording_violations`): refuse, exit 2 (M9-08,
    acceptance criterion 4), words that name a verdict other than the rules' (and, in an open run,
    the agent's nearest) or, in a strict run, a claim's status other than the board's; and, in
    both, a confidence other than the recorded one (`stated_levels`)."""
    found: list[WordingFinding]
    stated = stated_levels(rules, confidence, opened)
    if opened is None:
        found = claims_wording_findings(raw, prepare, rules, statuses, terms, stated=stated)
        allowed = f"the board's ({rules})"
    else:
        label = opened.value if opened.new_label else None
        found = claims_wording_findings(
            raw,
            prepare,
            opened.nearest,
            statuses,
            terms,
            also=rules,
            label=label,
            stated=stated,
        )
        allowed = f"the agent's ({opened.nearest}) and the rules' ({rules})"
    if found:
        raise WordingError(
            f"{flag}: the agent's text names a verdict other than {allowed}, or a claim's status "
            f"or confidence other than the recorded; {len(found)} phrase(s) refused:\n"
            + "\n".join(f"  {flag} {f.text()}" for f in found),
            hint='write a claim\'s status as "C1 is <status>", "C1 and C2 are <status>" or in the '
            'claim\'s own table row, and the verdict as "the text is <verdict>"; rephrase '
            "without those words (also a negation is refused), or cite the item with "
            "{{quote:E<n>}}",
            code=ExitCode.BAD_INPUT,
        )


def _run_claims(
    run: RunDir,
    paths: tuple[Path, Path],
    board: Board,
    mode: ReportMode,
    text: Path | None,
    note: Path | None,
    flags: OpenFlags,
) -> tuple[Envelope[ClaimsReportResult], Path]:
    """The report of a claims-mode run (ADR-0036), with the checks of a media-mode one in the same
    order: the flags, the verdict and the board's records, the items the draft names, the
    wording."""
    opened: OpenVerdict[ClaimsVerdict] | None = None
    if board.settings["judgement"].value == "strict":
        _check_strict_flags(flags)
    else:
        if mode != "agent":  # pragma: no cover - board.py init records report agent for open
            raise BadInputError(f"an open run needs report mode agent, not {mode}")
        opened = check_open_flags(flags, CLAIMS_WORDS)
    current = _current(run, board)
    terms = load_verdict_terms()
    report = current.verdict.result
    rules = claims_verdict_of(report)
    stored: AgentText | None = None
    draft: str | None = None
    agent_verdict: ClaimsAgentVerdict | None = None
    params: dict[str, JsonValue] = {}

    def check(raw: str, prepare: Callable[[str], str], flag: str) -> None:
        check_claims_wording(
            raw, prepare, terms, rules, report.confidence, report.claims, flag, opened
        )

    if mode == "agent" and text is not None:  # check_mode: agent always has a text
        raw = read_text_file(text, "--text", AGENT_TEXT_CHARS)
        if opened is not None:
            agent_verdict = ClaimsAgentVerdict(
                value=opened.value,
                nearest=opened.nearest,
                new_label=opened.new_label,
                why_new=opened.why_new,
                confidence=opened.confidence,
                sentence=opened.sentence,
                cited=cited_items(raw, board, opened),
                differs=opened.new_label or opened.nearest != rules,
            )
        check(raw, lambda t: clean_draft(t, lambda _: "", CLAIMS_TITLES), "--text")
        if opened is not None:
            check(opened.sentence.text, lambda t: t, "--verdict-sentence")
            if opened.why_new is not None:
                check(opened.why_new.text, lambda t: t, "--why-new")
        draft = _draft(raw, board, CLAIMS_TITLES)
        stored = AgentText(text=draft)
        params["text_sha256"] = sha256_bytes(raw.encode("utf-8"))
    elif mode == "noted" and note is not None:
        raw = read_text_file(note, "--note", NOTE_CHARS)
        stored = agent(raw, NOTE_CHARS)
        # The note is shown as one line; its paragraphs are checked apart too, so that a claim ID
        # in one is not read with a status in the next.
        check(raw, lambda t: agent(t, NOTE_CHARS).text, "--note")
        whole = raw.replace("\r\n", "\n").replace("\r", "\n")
        start = 0
        for gap in (*re.finditer(r"\n\s*\n", whole), None):
            end = len(whole) if gap is None else gap.start()
            # Blank lines before the paragraph keep the line numbers of the refusal the note's.
            part = "\n" * whole.count("\n", 0, start) + whole[start:end]
            check(part, lambda t: agent(t, NOTE_CHARS).text, "--note")
            start = end if gap is None else gap.end()
        params["note_sha256"] = sha256_bytes(raw.encode("utf-8"))
    read: Sequence[InputRef]
    result, read = build_claims_report(
        run, current, mode=mode, agent_text=stored, terms=terms, agent_verdict=agent_verdict
    )
    md_rel = run.relative(paths[1])
    markdown = render_claims(result, md_rel.rsplit("/", 1)[0], draft=draft)
    answer = render_claims_answer(result, report_md=md_rel, run_dir=run.path.as_posix())
    params.update(_text_hashes(markdown, answer))
    doc = Envelope[ClaimsReportResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=list(read),
        params=params,
        result=result,
    )
    _write(run, paths, doc, markdown, answer)
    return doc, paths[1]


def answer_path_of(md_path: Path) -> Path:
    """`report/answer.md` next to `report/report.md`; `<stem>-answer.md` for another stem."""
    if md_path.stem == "report":
        return md_path.with_name("answer.md")
    return md_path.with_name(f"{md_path.stem}-answer.md")


def claims_summary_lines(r: ClaimsReportResult, answer: str) -> list[str]:
    """The stdout summary of a claims-mode report."""
    av = r.agent_verdict
    counts = [f"{s} {sum(1 for c in r.claims if c.status == s)}" for s in CLAIMS_VERDICTS]
    decided = r.verdict.verdict != "UNVERIFIED"
    return [
        f"mode: {r.mode} (claims mode, judgement {r.judgement})",
        *(
            [
                f"agent's verdict: {av.value} (nearest {av.nearest}"
                + (", differs from the rules' verdict)" if av.differs else ")")
            ]
            if av is not None
            else []
        ),
        r.verdict.sentence,
        f"confidence: {r.verdict.confidence}" if decided else "verdict: UNVERIFIED (not decided)",
        f"claims: {', '.join(counts)}; not checked: {len(r.not_checked)}; "
        f"evidence: {len(r.evidence)} item(s)",
        f"items of sites on network lists: {len(r.network_sources)}",
        f"answer: {answer} (relay it in the person's language; SKILL.md, Answer)",
    ]


def summary_lines(
    doc: Envelope[ReportResult] | Envelope[ClaimsReportResult], answer: str = "report/answer.md"
) -> list[str]:
    r = doc.result
    if isinstance(r, ClaimsReportResult):
        return claims_summary_lines(r, answer)
    copies = sum(len(t.copies) for t in r.copies.timelines)
    ran = sum(1 for s in r.searches.reverse if s.ran)
    decided = r.verdict.verdict != "UNVERIFIED"
    av = r.agent_verdict
    lines = [
        f"mode: {r.mode}",
        *(
            [
                f"agent's verdict: {av.value} (nearest {av.nearest}"
                + (", differs from the rules' verdict)" if av.differs else ")")
            ]
            if av is not None
            else []
        ),
        r.verdict.sentence,
        f"confidence: {r.verdict.confidence}" if decided else "verdict: UNVERIFIED (not decided)",
        f"evidence: {len(r.evidence)} item(s); copies: {copies} in cited timelines; "
        f"reverse searches: {len(r.searches.reverse)} record(s), {ran} ran; "
        f"fact-check searches: {len(r.searches.factchecks)}",
    ]
    if r.searches.skip_notice:
        lines.append(r.searches.skip_notice)
    lines.append(f"evidence image: {r.evidence_image.path if r.evidence_image else 'not made'}")
    lines.append(f"answer: {answer} (relay it in the person's language; SKILL.md, Answer)")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="report.py",
        description=(
            "Write the report of a run from a current report/verdict.json: report/report.json "
            "(irr.report/1, the template report) and report/report.md, in the report mode the "
            "run recorded (setting report: agent, noted or strict). Mode agent takes the "
            "agent's draft (--text) under the board's header, with the board's sections as an "
            "appendix; noted adds the agent's note (--note) to the template report; strict is "
            "the template report only."
        ),
        epilog=(
            "Meaning: the report repeats what the board, the verdict and the cited files say; "
            "it adds no finding and is never cited. A verdict other than UNVERIFIED says the "
            "cited evidence meets the rules, not that it proves the media or its context "
            "genuine or false; UNVERIFIED says the evidence does not decide, not that the "
            "media is fake. In a strict run the agent's draft and note may not name another "
            "verdict than the rules' (also not negated); quote page text with {{quote:E<n>}}. "
            "Exit codes: 1 a "
            "missing or stale verdict (run board.py verdict first), a draft naming another "
            "verdict (each phrase with its line and rule on stderr), or a board.json whose "
            "settings or withdrawals differ from what board.py recorded; 2 a wrong --text/--note "
            "for the run's mode, a draft over 8000 or a note "
            "over 800 characters, an unknown {{quote:...}}, --search-skipped missing when no "
            "reverse search ran (or given when one ran, or 'failed' without a failed search), "
            "a cited or recorded file changed since; 4 an --out outside report/, not .json, or "
            "on the verdict, the evidence image, an answer file (stem answer or *-answer) or "
            "another script's output. report/answer.md (<stem>-answer.md for another --out) "
            "is written next to report.md: the answer for the agent to relay. In an open run "
            "(judgement open) the agent states its own verdict (--verdict, --confidence, "
            "--verdict-sentence; --nearest and --why-new for a new label): the report shows it "
            "beside the rules' verdict, a decided one must name the items it rests on (E<n>), "
            "and the wording check allows the agent's nearest verdict and the rules'; a strict "
            "run refuses these flags (exit 2). The agent's verdict is the agent's judgement: "
            "the board did not derive it, it changes no rule, and it is not evidence that the "
            "media is genuine or false. Open-run exits: 2 a missing, contradictory or misplaced "
            "flag, a new label that is an integrity or claim-status name or that names a verdict "
            "or status other than its nearest, a --why-new or "
            "--verdict-sentence that is empty or over 300 characters, a cited item not on the "
            "board or withdrawn, or a decided verdict that names no item, --search-skipped "
            "chosen without --search-skipped-why (or the reason without chosen, or empty or "
            "over 300 characters); 1 a draft, sentence or reason naming a verdict other than "
            "the agent's nearest and the rules', or giving the rules another verdict. In every "
            "run a confidence stated in these words must be the recorded one (same exit). In "
            "a strict run --search-skipped chosen is exit "
            "2. A chosen reason is the agent's statement, not evidence that no earlier copy "
            "exists. A claims-mode run (board.py init --mode claims) gets a report on a text: "
            "each claim with its words of the text, its status and the origins counted, what was "
            "not checked and why (a statement about a private person by its ID only), who lists a "
            "cited site as part of an influence network (the list's statement, not a finding of "
            "this tool), and the text searches the scripts recorded. Its verdicts are SUPPORTED, "
            "CONTRADICTED and UNVERIFIED: they are about the claims by the cited evidence, not "
            "about the text as a whole, its author or an outlet. There --search-skipped is not "
            "taken, and a draft, note, sentence or reason naming another verdict, or in a strict "
            "run another status of a claim, is exit 2."
        ),
    )
    add_run_arguments(parser, out_default=REPORT_FILE)
    given = parser.add_mutually_exclusive_group()
    given.add_argument(
        "--text", type=Path, metavar="DRAFT.md", help="the agent's report text (mode agent)"
    )
    given.add_argument(
        "--note",
        type=Path,
        metavar="NOTE.txt",
        help=f"the agent's note, plain text, at most {NOTE_CHARS} characters (mode noted)",
    )
    parser.add_argument(
        "--verdict",
        metavar="VALUE",
        help="open run only: the agent's verdict, one of the five verdict values (a claims run: "
        "SUPPORTED, CONTRADICTED or UNVERIFIED) or a new label "
        "(A-Z, 0-9, _; 3-40 characters) with --nearest and --why-new",
    )
    parser.add_argument(
        "--nearest",
        choices=tuple(dict.fromkeys((*VERDICTS, *CLAIMS_VERDICTS))),
        help="open run, new label only: the nearest of the run's verdict values (five for a "
        "media run; SUPPORTED, CONTRADICTED or UNVERIFIED for a claims run)",
    )
    parser.add_argument(
        "--why-new",
        metavar="TEXT",
        help=f"open run, new label only: why none of the five fits (at most {OPEN_TEXT_CHARS} "
        "characters)",
    )
    parser.add_argument(
        "--confidence",
        choices=("low", "medium", "high"),
        help="open run: the agent's confidence; required unless the verdict (or its nearest) is "
        "UNVERIFIED, refused for it",
    )
    parser.add_argument(
        "--verdict-sentence",
        metavar="TEXT",
        help=f"open run: the verdict in the agent's words (at most {OPEN_TEXT_CHARS} characters)",
    )
    parser.add_argument(
        "--search-skipped",
        choices=tuple(SKIP_REASONS),
        help="media runs only: why no reverse search ran: declined (the person did not agree to "
        "the upload), no-provider, failed (every provider ended with an error), chosen (open run "
        "only: the agent left it out, with --search-skipped-why); required when none ran",
    )
    parser.add_argument(
        "--search-skipped-why",
        metavar="TEXT",
        help=f"open run, with --search-skipped chosen only: why the agent left the reverse search "
        f"out (at most {OPEN_TEXT_CHARS} characters); shown after the skip notice",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    flags = OpenFlags(
        verdict=args.verdict,
        nearest=args.nearest,
        why_new=args.why_new,
        confidence=args.confidence,
        sentence=args.verdict_sentence,
        skip_why=args.search_skipped_why,
    )
    doc, path = run_report(
        run,
        out=args.out,
        text=args.text,
        note=args.note,
        search_skipped=args.search_skipped,
        flags=flags,
    )
    print_summary(summary_lines(doc, run.relative(answer_path_of(path))), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
