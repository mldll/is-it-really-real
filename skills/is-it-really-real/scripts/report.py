# /// script
# requires-python = ">=3.11"
# dependencies = [
#     "pydantic>=2.7",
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

Meaning: the report repeats what the board, the verdict and the cited files say; it adds no
finding and is never cited (`BOARD_OUTPUT_CITED`). A verdict other than `UNVERIFIED` says the
cited evidence meets the rules, not that it proves the media or its context genuine or false;
`UNVERIFIED` says the evidence does not decide, not that the media is fake.

Example:
    uv run scripts/report.py --run irr-runs/20260101T000000Z-1a2b3c4d --text draft.md
"""

import argparse
from collections.abc import Callable
from pathlib import Path

import irr_common
from irr_common import envelope, outputs
from irr_common.board_model import Board
from irr_common.board_rules import ClaimStatus, Verdict
from irr_common.board_store import (
    INIT_FILE,
    INIT_SCHEMA,
    WITHDRAW_SCHEMA,
    InitRecord,
    WithdrawRecord,
    load_board,
    withdraw_file,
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
from irr_common.envelope import Envelope, parse_json_bytes
from irr_common.hashing import sha256_bytes
from irr_common.jsonio import atomic_write_bytes
from irr_common.report_build import AGENT_TEXT_CHARS, Built, agent, build_report, clean
from irr_common.report_inputs import current_verdict
from irr_common.report_model import REPORT_FILE, SCHEMA, AgentText, ReportResult
from irr_common.report_render import clean_draft, quotes_of, render, render_answer
from irr_common.report_text import (
    MODES,
    SKIP_REASONS,
    ReportMode,
    SkipReason,
    VerdictTerms,
    load_verdict_terms,
    wording_findings,
)
from irr_common.rundir import RunDir
from pydantic import JsonValue, ValidationError

TOOL = "report"
REPORT_DIR = "report"
RESERVED_STEMS = ("verdict", "evidence", "answer")  # board.py verdict, evidence.py, answer.md
NOTE_CHARS = 800
MAX_INPUT_BYTES = 64 * 1024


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
    lines: dict[str, int] = {}
    for line in outputs.read_ledger(run):
        if line.schema_ == WITHDRAW_SCHEMA:
            lines[line.path] = lines.get(line.path, 0) + 1
    repeated = sorted(path for path, count in lines.items() if count > 1)
    if repeated:
        raise RecordMismatchError(
            f"the ledger records {repeated[0]} {lines[repeated[0]]} times: a withdrawal is final",
            hint=hint,
        )
    recorded: dict[str, WithdrawRecord] = {}
    for path, record in sorted(outputs.latest_records(run).items()):
        if record.schema_ != WITHDRAW_SCHEMA:
            continue
        raw = outputs.recorded_bytes(run, record)
        try:
            doc = Envelope[WithdrawRecord].model_validate(parse_json_bytes(raw or b"", path))
        except (BadInputError, ValidationError) as err:
            raise RecordMismatchError(
                f"{path} is not the withdraw record the ledger names"
            ) from err
        if path != withdraw_file(doc.result.evidence_id):
            raise RecordMismatchError(f"{path} names {doc.result.evidence_id}", hint=hint)
        recorded[doc.result.evidence_id] = doc.result
    on_board = {e.id: e.withdrawn for e in board.evidence if e.withdrawn is not None}
    for eid in sorted({*recorded, *on_board}, key=lambda i: int(i[1:])):
        kept = recorded.get(eid)
        if kept is None or on_board.get(eid) != kept.withdrawn:
            raise RecordMismatchError(
                f"{eid}: board.json's withdrawal differs from the recorded {withdraw_file(eid)}",
                hint=hint,
            )


def out_paths(run: RunDir, out: str | None) -> tuple[Path, Path]:
    """The record's path (`--out`, default `report/report.json`) and `report.md`'s (same stem,
    `.md`). RunDir rules first; then RefusedError (exit 4) unless it lies under `report/`, has
    a `.json` name and its stem is not `verdict` or `evidence` (the board's other outputs)."""
    given = out or REPORT_FILE
    path = run.output_path(given)
    rel = run.relative(path)
    parts = rel.split("/")
    if len(parts) < 2 or parts[0] != REPORT_DIR:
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


def check_wording(
    raw: str,
    prepare: Callable[[str], str],
    terms: VerdictTerms,
    verdict: Verdict,
    statuses: dict[str, ClaimStatus],
    flag: str,
) -> None:
    """Refuse (WordingError, exit 1) a draft or note whose words, as the report shows them
    (`prepare(raw)`), name another verdict than the board's; stderr names each phrase, its line
    in the file and the rule (G20, M6-15)."""
    found = wording_findings(raw, prepare, verdict, statuses, terms)
    if found:
        raise WordingError(
            f"{flag}: the agent's text names another verdict than the board's ({verdict}); "
            f"{len(found)} phrase(s) refused:\n" + "\n".join(f"  {flag} {f.text()}" for f in found),
            hint="rephrase without those words (also a negation is refused), or cite the item "
            "with {{quote:E<n>}}; the board's verdict is stated above the text",
        )


def run_report(
    run: RunDir,
    *,
    out: str | None,
    text: Path | None,
    note: Path | None,
    search_skipped: SkipReason | None,
) -> tuple[Envelope[ReportResult], Path]:
    """Check everything, then write `report.md` and its record. Nothing is written on any
    refusal."""
    record_path, md_path = out_paths(run, out)
    answer_path = answer_path_of(md_path)
    board = load_board(run)
    recorded = board.settings["report"].value
    modes: dict[str, ReportMode] = {m: m for m in MODES}
    if recorded not in modes:  # pragma: no cover - the board model allows only these
        raise BadInputError(f"unknown report mode {recorded}")
    mode = modes[recorded]
    check_mode(mode, text, note)
    current = current_verdict(run)
    # The board the verdict was checked against; the mode came from the same board.
    if current.board != board:
        raise RecordMismatchError("board.json changed while report.py read it", hint="run again")
    check_board_records(run, current.board)
    terms = load_verdict_terms()
    report = current.verdict.result
    stored: AgentText | None = None
    draft: str | None = None
    params: dict[str, JsonValue] = {"search_skipped": search_skipped}
    if mode == "agent" and text is not None:  # check_mode: agent always has a text
        raw = read_text_file(text, "--text", AGENT_TEXT_CHARS)
        # A withdrawn item's quote is not checked (ADR-0031 section 1): never page text here.
        quotes = {
            e.id: (clean(e.quote, 500) if e.quote and e.withdrawn is None else None)
            for e in current.board.evidence
        }
        # The words the reader sees, as rendered, without the quotes (page text, marked).
        check_wording(
            raw,
            lambda text: clean_draft(text, lambda _: ""),
            terms,
            report.verdict,
            dict(report.claims),
            "--text",
        )
        try:
            draft = clean_draft(raw, quotes_of(quotes))
        except KeyError as err:
            raise BadInputError(
                f"--text: {{{{quote:{clean(str(err.args[0]), 20)}}}}} names no item with a quote",
                hint="use {{quote:E<n>}} for an item E<n> of the board that has a quote and is "
                "not withdrawn",
            ) from err
        stored = AgentText(text=draft)
        params["text_sha256"] = sha256_bytes(raw.encode("utf-8"))
    elif mode == "noted" and note is not None:
        raw = read_text_file(note, "--note", NOTE_CHARS)
        stored = agent(raw, NOTE_CHARS)
        check_wording(
            raw,
            lambda text: agent(text, NOTE_CHARS).text,
            terms,
            report.verdict,
            dict(report.claims),
            "--note",
        )
        params["note_sha256"] = sha256_bytes(raw.encode("utf-8"))
    built: Built = build_report(
        run, current, mode=mode, agent_text=stored, skip_reason=search_skipped, terms=terms
    )
    md_rel = run.relative(md_path)
    base = md_rel.rsplit("/", 1)[0]
    markdown = render(built.result, base, draft=draft).encode("utf-8")
    params["markdown_sha256"] = sha256_bytes(markdown)  # ties report.md to its record
    answer = render_answer(built.result, report_md=md_rel, run_dir=run.path.as_posix())
    answer_bytes = answer.encode("utf-8")
    answer_rel = run.relative(answer_path)
    params["answer_sha256"] = sha256_bytes(answer_bytes)  # ties answer.md to its record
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
    # The checks `write_output` makes, before report.md is written (nothing left on refusal).
    outputs.ledger_file(run)
    run.check_replace(record_path, SCHEMA)
    run.check_replace(md_path, SCHEMA)
    run.check_replace(answer_path, SCHEMA)
    run.check_rerun(record_path, doc)
    for rel in (md_rel, answer_rel):
        if rel.casefold() in {p.casefold() for p in built.read}:
            raise RefusedError(f"refusing to write {rel} over a file it reads")
    sides = [(md_path, md_rel, markdown), (answer_path, answer_rel, answer_bytes)]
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
    return doc, md_path


def answer_path_of(md_path: Path) -> Path:
    """`report/answer.md` next to `report/report.md`; `<stem>-answer.md` for another stem."""
    if md_path.stem == "report":
        return md_path.with_name("answer.md")
    return md_path.with_name(f"{md_path.stem}-answer.md")


def summary_lines(doc: Envelope[ReportResult], answer: str = "report/answer.md") -> list[str]:
    r = doc.result
    copies = sum(len(t.copies) for t in r.copies.timelines)
    ran = sum(1 for s in r.searches.reverse if s.ran)
    decided = r.verdict.verdict != "UNVERIFIED"
    lines = [
        f"mode: {r.mode}",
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
            "media is fake. The agent's draft and note may not name another verdict than the "
            "board's (also not negated); quote page text with {{quote:E<n>}}. Exit codes: 1 a "
            "missing or stale verdict (run board.py verdict first), a draft naming another "
            "verdict (each phrase with its line and rule on stderr), or a board.json whose "
            "settings or withdrawals differ from what board.py recorded; 2 a wrong --text/--note "
            "for the run's mode, a draft over 8000 or a note "
            "over 800 characters, an unknown {{quote:...}}, --search-skipped missing when no "
            "reverse search ran (or given when one ran, or 'failed' without a failed search), "
            "a cited or recorded file changed since; 4 an --out outside report/, not .json, or "
            "on the verdict, the evidence image, an answer file (stem answer or *-answer) or "
            "another script's output. report/answer.md (<stem>-answer.md for another --out) "
            "is written next to report.md: the answer for the agent to relay."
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
        "--search-skipped",
        choices=tuple(SKIP_REASONS),
        help="why no reverse search ran: declined (the person did not agree to the upload), "
        "no-provider, failed (every provider ended with an error); required when none ran",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    doc, path = run_report(
        run, out=args.out, text=args.text, note=args.note, search_skipped=args.search_skipped
    )
    print_summary(summary_lines(doc, run.relative(answer_path_of(path))), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
