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
  nothing written, the words named.
- `noted`: the template report with the agent's note (`--note`, at most 800 characters) after
  section 4, headed "The agent's reading; not part of the verdict"; the same wording check.
- `strict`: the template report only.

Sections: 1 verdict, 2 claimed context, 3 why, 4 what is missing, 5 earliest copies, 6
evidence, 7 searches run (the skip notice of ADR-0019 section 9 when no reverse search ran:
`--search-skipped` is then required and names the reason), 8 evidence image (when
`report/evidence.json` is current), 9 credits and limits, 10 run. Untrusted text is marked in
the JSON and escaped in the Markdown.

Meaning: the report repeats what the board, the verdict and the cited files say; it adds no
finding and is never cited (`BOARD_OUTPUT_CITED`). A verdict other than `UNVERIFIED` says the
cited evidence meets the rules, not that it proves the media or its context genuine or false;
`UNVERIFIED` says the evidence does not decide, not that the media is fake.

Example:
    uv run scripts/report.py --run irr-runs/20260101T000000Z-1a2b3c4d --text draft.md
"""

import argparse
from pathlib import Path

import irr_common
from irr_common import envelope, outputs
from irr_common.board_rules import ClaimStatus, Verdict
from irr_common.board_store import load_board
from irr_common.cli import (
    BadInputError,
    ExitCode,
    IrrError,
    RefusedError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.envelope import Envelope
from irr_common.hashing import sha256_bytes
from irr_common.jsonio import atomic_write_bytes
from irr_common.report_build import AGENT_TEXT_CHARS, Built, agent, build_report, clean
from irr_common.report_inputs import current_verdict
from irr_common.report_model import REPORT_FILE, SCHEMA, AgentText, ReportResult
from irr_common.report_render import clean_draft, quotes_of, render
from irr_common.report_text import (
    MODES,
    SKIP_REASONS,
    ReportMode,
    SkipReason,
    VerdictTerms,
    load_verdict_terms,
    wording_violations,
)
from irr_common.rundir import RunDir
from pydantic import JsonValue

TOOL = "report"
REPORT_DIR = "report"
RESERVED_STEMS = ("verdict", "evidence")  # board.py verdict, evidence.py
NOTE_CHARS = 800
MAX_INPUT_BYTES = 64 * 1024


class WordingError(IrrError):
    """The agent's words name another verdict than the board's (exit 1, nothing written)."""

    default_code = ExitCode.CHECK_FAILED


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
    if path.suffix != ".json" or path.stem.casefold() in RESERVED_STEMS:
        raise RefusedError(
            "--out must name a .json record other than report/verdict.* and report/evidence.*, "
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
    text: str, terms: VerdictTerms, verdict: Verdict, statuses: dict[str, ClaimStatus]
) -> None:
    found = wording_violations(text, verdict, statuses, terms)
    if found:
        raise WordingError(
            f"the agent's text names another verdict than the board's ({verdict}): "
            + ", ".join(found),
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
    board = load_board(run)
    recorded = board.settings["report"].value
    modes: dict[str, ReportMode] = {m: m for m in MODES}
    if recorded not in modes:  # pragma: no cover - the board model allows only these
        raise BadInputError(f"unknown report mode {recorded}")
    mode = modes[recorded]
    check_mode(mode, text, note)
    current = current_verdict(run)
    terms = load_verdict_terms()
    report = current.verdict.result
    stored: AgentText | None = None
    draft: str | None = None
    params: dict[str, JsonValue] = {"search_skipped": search_skipped}
    if mode == "agent" and text is not None:  # check_mode: agent always has a text
        raw = read_text_file(text, "--text", AGENT_TEXT_CHARS)
        quotes = {e.id: (clean(e.quote, 500) if e.quote else None) for e in current.board.evidence}
        # The words the reader sees, as rendered, without the quotes (page text, marked).
        check_wording(
            clean_draft(raw, lambda _: ""),
            terms,
            report.verdict,
            dict(report.claims),
        )
        try:
            draft = clean_draft(raw, quotes_of(quotes))
        except KeyError as err:
            raise BadInputError(
                f"--text: {{{{quote:{clean(str(err.args[0]), 20)}}}}} names no item with a quote",
                hint="use {{quote:E<n>}} for an item E<n> of the board that has a quote",
            ) from err
        stored = AgentText(text=draft)
        params["text_sha256"] = sha256_bytes(raw.encode("utf-8"))
    elif mode == "noted" and note is not None:
        raw = read_text_file(note, "--note", NOTE_CHARS)
        stored = agent(raw, NOTE_CHARS)
        check_wording(stored.text, terms, report.verdict, dict(report.claims))
        params["note_sha256"] = sha256_bytes(raw.encode("utf-8"))
    built: Built = build_report(
        run, current, mode=mode, agent_text=stored, skip_reason=search_skipped, terms=terms
    )
    md_rel = run.relative(md_path)
    base = md_rel.rsplit("/", 1)[0]
    markdown = render(built.result, base, draft=draft).encode("utf-8")
    params["markdown_sha256"] = sha256_bytes(markdown)  # ties report.md to its record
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
    run.check_rerun(record_path, doc)
    if md_rel.casefold() in {p.casefold() for p in built.read}:
        raise RefusedError(f"refusing to write report.md over a file it reads: {md_rel}")
    previous = md_path.read_bytes() if md_path.is_file() else None
    try:
        md_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(md_path, markdown)
    except OSError as err:
        raise BadInputError(f"cannot write {md_rel}: {err.strerror or err}") from err
    try:
        run.write_output(record_path, doc)
    except BaseException:
        # No report.md without its record: the earlier pair stays as it was.
        if previous is None:
            md_path.unlink(missing_ok=True)
        else:
            atomic_write_bytes(md_path, previous)
        raise
    return doc, md_path


def summary_lines(doc: Envelope[ReportResult]) -> list[str]:
    r = doc.result
    copies = sum(len(t.copies) for t in r.copies.timelines)
    ran = sum(1 for s in r.searches.reverse if s.ran)
    lines = [
        f"mode: {r.mode}",
        r.verdict.sentence,
        f"confidence: {r.verdict.confidence}",
        f"evidence: {len(r.evidence)} item(s); copies: {copies} in cited timelines; "
        f"reverse searches: {len(r.searches.reverse)} record(s), {ran} ran; "
        f"fact-check searches: {len(r.searches.factchecks)}",
    ]
    if r.searches.skip_notice:
        lines.append(r.searches.skip_notice)
    lines.append(f"evidence image: {r.evidence_image.path if r.evidence_image else 'not made'}")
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
            "missing or stale verdict (run board.py verdict first) or a draft naming another "
            "verdict; 2 a wrong --text/--note for the run's mode, a draft over 8000 or a note "
            "over 800 characters, an unknown {{quote:...}}, --search-skipped missing when no "
            "reverse search ran (or given when one ran, or 'failed' without a failed search), "
            "a cited or recorded file changed since; 4 an --out outside report/, not .json, or "
            "on the verdict, the evidence image or another script's output."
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
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
