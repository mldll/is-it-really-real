# /// script
# requires-python = ">=3.11"
# dependencies = ["pydantic>=2.7", "tldextract>=5.3"]
# ///
"""The evidence board of a run: subject, claimed context, claims and evidence.

Commands:
    init          create a run (or use an empty one), copy the subject files into `input/` and
                  write `board.json` (`irr.board/1`, revision 1)
    claim add     add a neutral, atomic claim `C<n>` (kind time, place, event, source or other)
    evidence add  add an evidence item `E<n>` citing a file in the run (EVIDENCE-RULES 3-5)
    origins merge declare that one origin copies another, citing a file that shows it
    show          print the board; `--json` prints the stored envelope

Output: `<run>/board.json`, an envelope whose `result` is the board. Every change increments
its `revision`; a change is refused if the file changed since it was read.

Meaning: the board records what is claimed and, later, what evidence cites which file. A claim
on the board is a statement to test, not a finding. The board does not judge anything by
itself: statuses and the verdict are derived from it by fixed rules (docs/EVIDENCE-RULES.md).
`show` does not check that cited files are unchanged.

Example:
    uv run scripts/board.py init --run irr-runs --subject photo.jpg --context "Flood in X, 1 March"
    uv run scripts/board.py claim add --run irr-runs/<run-id> --kind time \\
        --text "The photo was taken on 2026-03-01." \\
        --value '{"start": "2026-03-01T00:00Z", "end": "2026-03-01T23:59Z"}'
    uv run scripts/board.py evidence add --run irr-runs/<run-id> --target C1 \\
        --direction supports --kind read --strength 4 --file pages/abc.txt \\
        --quote "taken on 1 March 2026" --origin domain:example.com --why "The page dates it."
    uv run scripts/board.py origins merge --run irr-runs/<run-id> --into domain:example.com \\
        --from domain:mirror.example --file pages/def.txt --why "Reposts the article verbatim."
"""

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import get_args

from irr_common.board_evidence import EvidenceSpec, add_evidence, add_merge
from irr_common.board_model import (
    CONTEXT_MAX,
    WHY_MAX,
    Board,
    Claim,
    ClaimKind,
    Direction,
    Evidence,
    EvidenceKind,
    OriginMerge,
    Subject,
    add_claim,
    format_validation_error,
    parse_claim_value,
)
from irr_common.board_rules import canonical_origins
from irr_common.board_store import (
    BOARD_FILE,
    board_path,
    load_board,
    load_board_envelope,
    save_board,
)
from irr_common.cli import BadInputError, ExitCode, print_summary, run_main
from irr_common.envelope import RUN_ID_RE, InputRef, UntrustedText, check_run_relative_path
from irr_common.hashing import sha256_file
from irr_common.jsonio import canonical_dumps
from irr_common.rundir import RunDir
from pydantic import ValidationError

CONTEXT_PREVIEW_CHARS = 200
DESCRIPTION = (
    "Evidence board of a run: create it from the subject media and its claimed context, add "
    "neutral atomic claims and evidence that cites files in the run, and show it. The board "
    "records claims and evidence; it does not judge them. A claim is a statement to test, not "
    "a finding."
)
EPILOG = (
    "Commands: init, claim add, evidence add, origins merge, show. Every change writes "
    "<run>/board.json (irr.board/1) with the revision increased by one, and is refused (exit 2)"
    " if the file changed since it was read. A valid board does not mean any claim is true or "
    "that cited files are unchanged; statuses and the verdict follow fixed rules "
    "(docs/EVIDENCE-RULES.md)."
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="board.py", description=DESCRIPTION, epilog=EPILOG)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    init = commands.add_parser(
        "init",
        help="create the board for a new run",
        description=(
            "Copy the subject files into <run>/input/ (read-only) and write board.json. --run is "
            "either a directory for runs (a new <run-id> directory is created in it, named after "
            "the first subject) or a run directory named <YYYYMMDDTHHMMSSZ-hex8> that is empty "
            "or does not exist yet. Exit 2 if the run already has a board."
        ),
    )
    init.add_argument("--run", type=Path, required=True, metavar="DIR", help="runs or run dir")
    init.add_argument(
        "--subject",
        type=Path,
        action="append",
        required=True,
        metavar="PATH",
        help="subject media file (repeatable; the first one names the run)",
    )
    init.add_argument(
        "--context",
        required=True,
        metavar="TEXT",
        help=f"the context the media was shared with, verbatim (at most {CONTEXT_MAX} "
        "characters; stored as untrusted text)",
    )
    init.add_argument(
        "--mode",
        choices=["media"],
        default="media",
        help="board mode (only media for now; claims mode follows in M8)",
    )

    claim = commands.add_parser("claim", help="manage claims")
    claim_commands = claim.add_subparsers(dest="claim_command", required=True, metavar="COMMAND")
    claim_add = claim_commands.add_parser(
        "add",
        help="add a claim C<n>",
        description=(
            "Add a neutral, atomic claim (at most 300 characters; longer text is rejected, never "
            'truncated). --value is JSON: time -> {"start": ISO-8601, "end": ISO-8601} with a '
            'timezone; place -> {"lat": .., "lon": .., "radius_m": > 0} and/or {"name": ..}; '
            "other kinds take no value. Prints the new claim ID."
        ),
    )
    claim_add.add_argument("--run", type=Path, required=True, metavar="DIR", help="run directory")
    claim_add.add_argument("--kind", required=True, choices=get_args(ClaimKind))
    claim_add.add_argument("--text", required=True, help="the claim as a neutral statement")
    claim_add.add_argument("--value", metavar="JSON", help="structured value (time, place)")

    evidence = commands.add_parser("evidence", help="manage evidence")
    evidence_commands = evidence.add_subparsers(
        dest="evidence_command", required=True, metavar="COMMAND"
    )
    evidence_add = evidence_commands.add_parser(
        "add",
        help="add an evidence item E<n>",
        description=(
            "Add one evidence item for or against one target, citing one file inside the run. "
            "Refused (exit 2, nothing written) unless the file is a regular file in the run "
            "(no symlinks), the pointer resolves (.json only), a read item quotes text found in "
            "the file (at least 8 characters after normalisation; .txt, .md or .json, not "
            ".html), detector/computed items name a family, the origin is valid and the "
            "strength is a finite number >= 1. A strength above the kind's cap (computed 20, "
            "read 10, observed 3, inferred 2, detector 3) is clamped and reported. Gate tags "
            "are computed from the cited file (an irr output envelope of this run), never set "
            "by the agent. Accepted evidence is a checked citation, not a finding: weight and "
            "verdict follow fixed rules (docs/EVIDENCE-RULES.md)."
        ),
    )
    evidence_add.add_argument(
        "--run", type=Path, required=True, metavar="DIR", help="run directory"
    )
    evidence_add.add_argument(
        "--target",
        required=True,
        help="claim ID (C<n>) or H:authentic, H:manipulated, H:ai_generated",
    )
    evidence_add.add_argument("--direction", required=True, choices=get_args(Direction))
    evidence_add.add_argument("--kind", required=True, choices=get_args(EvidenceKind))
    evidence_add.add_argument(
        "--strength",
        required=True,
        type=float,
        metavar="S",
        help="likelihood ratio >= 1 in the stated direction (capped by kind)",
    )
    evidence_add.add_argument(
        "--file", required=True, metavar="REL", help="cited file, relative to the run directory"
    )
    evidence_add.add_argument(
        "--origin",
        required=True,
        metavar="O",
        help="subject, agent, domain:<host or URL>, account:<platform>/<handle> or "
        "service:<name> (normalised before it is stored)",
    )
    evidence_add.add_argument(
        "--why", required=True, metavar="TEXT", help=f"what the evidence shows (1-{WHY_MAX} chars)"
    )
    evidence_add.add_argument(
        "--pointer", metavar="P", help="RFC 6901 pointer into a .json file (e.g. /result/x/0)"
    )
    evidence_add.add_argument(
        "--quote", metavar="Q", help="verbatim text from the file (required for kind read)"
    )
    evidence_add.add_argument(
        "--family",
        metavar="F",
        help="method family, required for detector and computed (e.g. match, exif, ela)",
    )

    origins = commands.add_parser("origins", help="manage origins")
    origins_commands = origins.add_subparsers(
        dest="origins_command", required=True, metavar="COMMAND"
    )
    origins_merge = origins_commands.add_parser(
        "merge",
        help="declare that --from copies --into",
        description=(
            "Declare that origin --from copies origin --into (same text, same media, same "
            "timestamp cluster), citing a file inside the run that shows it (same rules as "
            "evidence files; its sha256 is recorded). Merges are transitive: merged origins "
            "count as one origin, named by the alphabetically smallest member. Refused (exit 2, "
            "nothing written) for a self-merge, a merge that already holds (also in the other "
            "direction or implied by earlier merges), an invalid origin or file. A merge only "
            "lowers independence: copies count once per target and direction, so support or "
            "contradiction from them weighs less."
        ),
    )
    origins_merge.add_argument(
        "--run", type=Path, required=True, metavar="DIR", help="run directory"
    )
    origins_merge.add_argument(
        "--into", required=True, metavar="ORIGIN", help="the origin that is copied"
    )
    origins_merge.add_argument(
        "--from",
        dest="from_",
        required=True,
        metavar="ORIGIN",
        help="the origin that copies it (normalised like evidence origins)",
    )
    origins_merge.add_argument(
        "--file", required=True, metavar="REL", help="cited file showing the copy"
    )
    origins_merge.add_argument(
        "--why", required=True, metavar="TEXT", help=f"what shows the copy (1-{WHY_MAX} chars)"
    )

    show = commands.add_parser(
        "show",
        help="print the board",
        description=(
            "Print the board (at most 25 lines; --json prints all of it). It does not check "
            "cited files (see board.py check)."
        ),
    )
    show.add_argument("--run", type=Path, required=True, metavar="DIR", help="run directory")
    show.add_argument("--json", action="store_true", help="print the board.json envelope")
    return parser


def open_run_for_init(target: Path, first_subject: Path) -> RunDir:
    """Return the run directory `init` writes to (see the `init` help for the rules)."""
    if target.exists() and not target.is_dir():
        raise BadInputError(f"--run is not a directory: {target}")
    name = target.resolve().name
    if not re.fullmatch(RUN_ID_RE, name):
        return RunDir.create(target, first_subject)
    if not target.exists():
        return RunDir.create(target.resolve().parent, first_subject, run_id=name)
    if (target / BOARD_FILE).exists() or (target / BOARD_FILE).is_symlink():
        raise BadInputError(
            f"a board already exists in {target}",
            hint="add claims with `board.py claim add`, or start a new run",
        )
    if any(target.iterdir()):
        raise BadInputError(
            f"run directory is not empty: {target}",
            hint="init needs a new or empty run directory",
        )
    return RunDir.open(target)


def cmd_init(args: argparse.Namespace) -> int:
    subjects: list[Path] = args.subject
    unique: dict[str, Path] = {}  # sha256 -> first path with that content
    for path in subjects:
        if not path.is_file():
            raise BadInputError(f"subject is not a readable file: {path}")
        try:
            check_run_relative_path(f"input/{path.name}")
        except ValueError as err:
            raise BadInputError(
                f"unsupported subject file name {path.name!r}: {err}",
                hint="rename the file (no colons or control characters)",
            ) from err
        unique.setdefault(sha256_file(path), path)
    context: str = args.context
    if len(context) > CONTEXT_MAX:
        raise BadInputError(
            f"--context is {len(context)} characters; the limit is {CONTEXT_MAX}",
            hint="pass the claimed context verbatim, shortened to its claims if needed",
        )
    try:
        claimed_context = UntrustedText(text=context)
    except ValidationError as err:
        raise BadInputError(f"invalid --context: {format_validation_error(err)}") from err
    run = open_run_for_init(args.run, subjects[0])
    # The same content under two names is one subject file (the first name given).
    refs: list[InputRef] = [run.copy_input(path) for path in unique.values()]
    board = Board(
        mode=args.mode,
        run_id=run.run_id,
        revision=0,
        subject=Subject(files=refs, claimed_context=claimed_context),
    )
    save_board(run, board, expected_revision=0)
    print_summary(
        [
            f"run: {run.path.as_posix()}",
            f"board initialised: mode {board.mode}, {len(refs)} subject file(s)",
            *(f"subject: {ref.path} sha256 {ref.sha256[:12]}" for ref in refs),
            "next: board.py claim add --run <run> --kind KIND --text TEXT [--value JSON]",
        ],
        board_path(run),
    )
    return int(ExitCode.OK)


def cmd_claim_add(args: argparse.Namespace) -> int:
    run = RunDir.open(args.run)
    board = load_board(run)
    raw: object = None
    if args.value is not None:
        try:
            raw = json.loads(args.value)
        except json.JSONDecodeError as err:
            raise BadInputError(f"--value is not valid JSON: {err}") from err
    value = parse_claim_value(args.kind, raw)
    updated, claim = add_claim(board, args.kind, args.text, value)
    saved = save_board(run, updated, expected_revision=board.revision)
    print_summary(
        [f"{claim.id} added ({claim.kind})", f"board revision {saved.revision}"], board_path(run)
    )
    return int(ExitCode.OK)


def cmd_evidence_add(args: argparse.Namespace) -> int:
    run = RunDir.open(args.run)
    board = load_board(run)
    try:
        spec = EvidenceSpec(
            target=args.target,
            direction=args.direction,
            kind=args.kind,
            strength=args.strength,
            file=args.file,
            pointer=args.pointer,
            quote=args.quote,
            origin=args.origin,
            family=args.family,
            why=args.why,
        )
    except ValidationError as err:
        raise BadInputError(f"invalid evidence: {format_validation_error(err)}") from err
    updated, result = add_evidence(board, run, spec)
    saved = save_board(run, updated, expected_revision=board.revision)
    item = result.evidence
    print_summary(
        [
            f"{item.id} added",
            *result.notes,
            f"{describe_evidence(item)}",
            f"board revision {saved.revision}",
        ],
        board_path(run),
    )
    return int(ExitCode.OK)


def cmd_origins_merge(args: argparse.Namespace) -> int:
    run = RunDir.open(args.run)
    board = load_board(run)
    updated, merge = add_merge(
        board, run, into=args.into, from_=args.from_, file=args.file, why=args.why
    )
    saved = save_board(run, updated, expected_revision=board.revision)
    canon = canonical_origins(saved)
    members = sorted(o for o, root in canon.items() if root == canon[merge.into])
    print_summary(
        [
            f"merge added: {describe_merge(merge)}",
            f"one origin now: {one_line(canon[merge.into], 200)} ({len(members)} origins)",
            f"board revision {saved.revision}",
        ],
        board_path(run),
    )
    return int(ExitCode.OK)


def one_line(text: str, limit: int) -> str:
    """Collapse whitespace, drop control and format characters, shorten to `limit` characters.

    Board text can come from outside (the claimed context); terminal escapes and invisible
    characters (bidi overrides, zero-width) must not reach the reader's terminal.
    """
    visible = "".join(ch for ch in text if ch.isspace() or unicodedata.category(ch)[0] != "C")
    flat = " ".join(visible.split())
    return flat if len(flat) <= limit else flat[: limit - 3] + "..."


def describe_claim(claim: Claim) -> str:
    line = f"{claim.id} [{claim.kind}] {one_line(claim.text, 300)}"
    if claim.value is not None:
        value = claim.value.model_dump(mode="json", exclude_none=True)
        line += f" {json.dumps(value, sort_keys=True, ensure_ascii=False)}"
    return line


def describe_evidence(item: Evidence) -> str:
    requested = (
        f" (requested {item.strength_requested:g})" if item.strength_requested is not None else ""
    )
    family = f" family {item.family}" if item.family is not None else ""
    gates = f" gates {','.join(item.gate_tags)}" if item.gate_tags else ""
    return (
        f"{item.id} {item.direction} {item.target} {item.kind} {item.strength:g}{requested} "
        f"{one_line(item.origin, 200)} {one_line(item.file, 300)}{family}{gates}"
    )


def describe_merge(merge: OriginMerge) -> str:
    return (
        f"{one_line(merge.from_, 200)} copies {one_line(merge.into, 200)} "
        f"({one_line(merge.file, 300)})"
    )


def show_lines(board: Board, run: RunDir) -> list[str]:
    context = one_line(board.subject.claimed_context.text, CONTEXT_PREVIEW_CHARS) or "(empty)"
    return [
        f"board: {board_path(run).as_posix()} (revision {board.revision}, mode {board.mode})",
        *(f"subject: {ref.path} sha256 {ref.sha256[:12]}" for ref in board.subject.files),
        f"context (untrusted): {context}",
        f"claims: {len(board.claims)}",
        *(f"  {describe_claim(claim)}" for claim in board.claims),
        f"evidence: {len(board.evidence)} items",
        *(f"  {describe_evidence(item)}" for item in board.evidence),
        f"origin merges: {len(board.merges)}",
        *(f"  {describe_merge(merge)}" for merge in board.merges),
    ]


def cmd_show(args: argparse.Namespace) -> int:
    run = RunDir.open(args.run)
    if args.json:
        doc = load_board_envelope(run)
        sys.stdout.write(canonical_dumps(doc.model_dump(mode="json", by_alias=True)))
    else:
        print_summary(show_lines(load_board(run), run), None)
    return int(ExitCode.OK)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "init":
        return cmd_init(args)
    if args.command == "claim":
        return cmd_claim_add(args)
    if args.command == "evidence":
        return cmd_evidence_add(args)
    if args.command == "origins":
        return cmd_origins_merge(args)
    return cmd_show(args)


if __name__ == "__main__":
    run_main(main)
