"""Turn a dogfooding run and its command log into an offline regression case (task M6-04).

Reads the run (`--run`): `board.json` (claims, evidence items, report mode, subject),
`report/verdict.json` (the expected outcome) and `report/report.json` (checkpoints), and the
command log (`--log`, the file `IRR_COMMAND_LOG` named while the session ran:
`irr_common.cli.log_command`), and writes `<out>/case.json` (fields: `cases/README.md`):

- `claims` and `evidence` from the board, in order; an evidence item's `origin` only when its
  logged `evidence add` call gave one (otherwise the board derives it again);
- `pipeline`: the log's successful calls on this run (`--run {run}`), in order, without the
  calls the runner makes itself (every `board.py` call: `init`, claims, evidence, `check`,
  `verdict`, also `show` and `rank`; `evidence.py` and `report.py`, which run after the
  verdict) and without `doctor.py`; a `firstseen.py` call without `--out` gets the session's
  output path (its default name hashes a timestamped record, `pin_outputs`). A logged
  absolute path under `<out>/recorded/`, or with the content of a file there, becomes
  `{recorded}/<name>`; any other absolute path that exists is refused (the replay could not
  find it). A file the pipeline reads from the run that no
  script wrote and that equals a `recorded/` file (a result page the person saved and the
  agent put in the run) becomes a `files` entry;
- `settings.report` from the board (and `settings.judgement` when the board's is `open`; a
  case's default is `strict`), the draft (`--text`) or note (`--note`) of the last
  successful `report.py` call copied to `report-draft.md` or `report-note.txt`, and its
  `--search-skipped` reason;
- `expected` from `report/verdict.json` (verdict, confidence, deciding gate tags) and `image`
  when a successful `evidence.py` call drew `report/evidence.jpg`;
- checkpoints on `report/report.json`: the mode, the verdict sentence, what is missing, the
  searches and the copies.

A claims run (ADR-0036, M9-10) gives a claims case: `mode`, the checked text copied from the run
to `input.txt` (`input`, with its address and `transcribed`), each claim's `span`, the words not
checked (`skips`), and checkpoints on the input, the claims, what was not checked and the listed
networks in place of the searches and copies. Its `license` is left for a person to state: nothing
in a run shows who wrote its text. It takes no `--fixture`. A run whose text was taken from a
fetched page (`board.py input set`) gives an `input` without a text file: the page's address, the
fetch output and the pointer of its item, from which the replay sets the text again (M11-06).

It refuses (exit 1) a run whose HTTP answers were not all replayed from `<out>/recorded/`: a
request in an envelope that is not recorded there or did not come from a recording, and any
offline miss, found by replaying the new case with `scripts/dev/run_case.py` before
`case.json` is written. The replay must also reach the run's verdict, so a case that is
written replays.

One log per run: the log cannot tell runs apart (every call's own run is `{run}`), so a log
holding the calls of two runs is refused when the number of its claim, evidence or firstseen
calls differs from the board's and the ledger's (a mismatch of content is found by the replay).
An absolute argument that exists and is neither in the run nor equal to a `recorded/` file is
refused, also one that is not a path (`--pointer /`): rare in a pipeline, which holds no
`board.py` call. Origin merges are not supported (exit 2).

A written case says what this build does with these commands on these recorded inputs; it does
not say the agent would run the same commands again.

Exit codes: 0 written; 1 refused: an answer not replayed from `recorded/`, a replay that fails
or reaches another outcome; 2 bad input: a missing or malformed run, log or `recorded/`, a log
of another run, a subject that is not the fixture, an existing `case.json` without `--force`.

Example:
    uv run python scripts/dev/record_case.py --run irr-runs/20261123T101500Z-1a2b3c4d \\
        --log dogfood/e2e-0001.jsonl --fixture camera --out cases/e2e-0001 \\
        --title "A flood picture shared as yesterday's (dogfooding session, synthetic)"
"""

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import run_case
from irr_common.jsonpointer import resolve_pointer

DROPPED_SCRIPTS = frozenset({"board.py", "evidence.py", "report.py", "doctor.py"})
REPORT_POINTERS = ("/result/mode", "/result/verdict/sentence", "/result/missing",
                   "/result/searches", "/result/copies")  # fmt: skip
CLAIMS_POINTERS = ("/result/mode", "/result/board_mode", "/result/input",
                   "/result/verdict/sentence", "/result/missing", "/result/claims",
                   "/result/not_checked", "/result/network_sources")  # fmt: skip
INPUT_FILE = "input.txt"
LEDGER = ".irr/outputs.jsonl"
CASE_LICENSE = "MIT (project; synthetic media and pages written for the case)"
# A fixture backs the line above; nothing shows who wrote a claims run's text, so a person states
# it (`tests/test_claims_cases.py` refuses a committed claims case that does not).
CLAIMS_LICENSE = "not stated: say here that the text and pages were written for the project"


class RecordError(Exception):
    """Bad input (exit 2)."""


class RefusedRunError(Exception):
    """The run cannot become a case that replays (exit 1)."""


@dataclass(frozen=True)
class Call:
    script: str
    argv: list[str]
    exit_code: int


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError) as err:
        raise RecordError(f"cannot read {path}: {err}") from err
    if not isinstance(data, dict):
        raise RecordError(f"{path}: not a JSON object")
    return data


def read_log(path: Path) -> list[Call]:
    try:
        lines = path.read_text("utf-8").splitlines()
    except OSError as err:
        raise RecordError(f"cannot read the log {path}: {err}") from err
    calls = []
    for number, line in enumerate(lines, 1):
        try:
            entry = json.loads(line)
            call = Call(str(entry["script"]), [str(a) for a in entry["argv"]],
                        int(entry["exit_code"]))  # fmt: skip
        except (ValueError, KeyError, TypeError) as err:
            raise RecordError(f"{path} line {number}: not a command log line ({err})") from err
        calls.append(call)
    return calls


def option(argv: list[str], flag: str) -> str | None:
    """The value of the last `flag VALUE` or `flag=VALUE` in `argv`."""
    found = None
    for index, arg in enumerate(argv):
        if arg == flag and index + 1 < len(argv):
            found = argv[index + 1]
        elif arg.startswith(flag + "="):
            found = arg.split("=", 1)[1]
    return found


def on_this_run(call: Call) -> bool:
    return option(call.argv, "--run") == "{run}"


def board_calls(calls: list[Call], *words: str) -> list[Call]:
    """The `board.py <words>` calls that name a run (`--help` and usage errors name none)."""
    return [c for c in calls if c.script == "board.py" and c.argv[: len(words)] == list(words)
            and option(c.argv, "--run") is not None]  # fmt: skip


def run_path(run: Path, arg: str) -> Path:
    """The run file a logged argument names (`{run}/<rel>` or a path relative to the run)."""
    return run / arg.removeprefix("{run}/") if arg.startswith("{run}/") else run / arg


class Mapper:
    """Maps the logged arguments of the kept calls to case placeholders."""

    def __init__(self, run: Path, recorded: Path) -> None:
        self.run = run
        self.recorded = recorded
        self.by_hash = {sha256_file(p): p.name for p in sorted(recorded.iterdir()) if p.is_file()}
        self.ledgered = {json.loads(line)["path"] for line in
                         (run / LEDGER).read_text("utf-8").splitlines()}  # fmt: skip
        self.files: dict[str, str] = {}  # run-relative path -> recorded/ name

    def argv(self, argv: list[str]) -> list[str]:
        return [self.arg(arg) for arg in argv]

    def arg(self, arg: str) -> str:
        if arg.startswith("--") and "=" in arg:
            flag, value = arg.split("=", 1)
            return f"{flag}={self.value(value)}"
        return arg if arg.startswith("-") else self.value(arg)

    def value(self, value: str) -> str:
        if value == "{run}":
            return value
        path = Path(value)
        if path.is_absolute() and path.exists():
            return self.outside(path)
        self.note_placed(value)
        return value

    def outside(self, path: Path) -> str:
        resolved = path.resolve()
        if resolved.is_relative_to(self.recorded.resolve()):
            return "{recorded}/" + resolved.relative_to(self.recorded.resolve()).as_posix()
        if resolved.is_file():
            name = self.by_hash.get(sha256_file(resolved))
            if name is not None:
                return "{recorded}/" + name
        raise RecordError(
            f"the pipeline names {path}, which is neither in the run nor in recorded/: "
            "copy the file into recorded/ (from the case's fixture generator)"
        )

    def note_placed(self, value: str) -> None:
        """Record a run file the agent put in the run (no script wrote it) as a `files` entry
        when it equals a file of recorded/."""
        if value.startswith("{") and not value.startswith("{run}/"):
            return
        try:
            path = run_path(self.run, value)
            if not path.is_file() or not path.resolve().is_relative_to(self.run.resolve()):
                return
        except OSError, ValueError:
            return
        rel = path.resolve().relative_to(self.run.resolve()).as_posix()
        if rel in self.ledgered or rel.startswith(("input/", ".irr/")):
            return
        name = self.by_hash.get(sha256_file(path))
        if name is not None:
            self.files[rel] = name


def pin_outputs(run: Path, calls: list[Call], pipeline: list[list[str]]) -> list[list[str]]:
    """`pipeline` with an explicit `--out` on each call whose default output name a replay
    would not reproduce: `firstseen.py` names its record after the sha256 of the match record,
    whose bytes hold the time it was made. The path is the session's, from the run's ledger
    (the n-th firstseen record for the n-th successful firstseen call)."""
    records = [json.loads(line) for line in (run / LEDGER).read_text("utf-8").splitlines()]
    outs = [r["path"] for r in records if r.get("tool") == "firstseen"]
    calls_of = [i for i, c in enumerate(calls) if c.script == "firstseen.py"]
    if len(outs) != len(calls_of):
        raise RecordError(
            f"the ledger holds {len(outs)} firstseen records, the log {len(calls_of)} "
            "successful firstseen calls: a log of another run (use one log per run)"
        )
    pinned = [list(command) for command in pipeline]
    for index, out in zip(calls_of, outs, strict=True):
        if option(calls[index].argv, "--out") is None:
            pinned[index] += ["--out", out]
    return pinned


def unreplayed_requests(run: Path, recorded: Path) -> list[str]:
    """Requests in the run's envelopes that were not answered from a recording of `recorded`."""
    urls = {read_json(p).get("url") for p in recorded.glob("*.json")}
    problems = []
    for path in sorted(run.rglob("*.json")):
        try:
            data = json.loads(path.read_text("utf-8"))
        except OSError, ValueError:
            continue
        network = data.get("network") if isinstance(data, dict) else None
        if not isinstance(network, dict):
            continue
        for request in network.get("requests", []):
            if request.get("url") not in urls or not request.get("from_cache"):
                problems.append(
                    f"{run_rel(run, path)}: {request.get('method')} {request.get('url')}"
                )
    return problems


def run_rel(run: Path, path: Path) -> str:
    return path.relative_to(run).as_posix()


def evidence_entries(board: dict[str, Any], adds: list[Call]) -> list[dict[str, Any]]:
    items = board["evidence"]
    if len(items) != len(adds):
        raise RecordError(
            f"the log holds {len(adds)} evidence add calls, the board {len(items)} items: "
            "a log of another run (use one log per run)"
        )
    entries = []
    for item, add in zip(items, adds, strict=True):
        strength = item["strength_requested"] if item["strength_requested"] is not None else (
            item["strength"])  # fmt: skip
        entry: dict[str, Any] = {
            "target": item["target"], "direction": item["direction"], "kind": item["kind"],
            "strength": strength, "file": item["file"], "why": item["why"],
        }  # fmt: skip
        for key in ("pointer", "family", "quote"):
            if item.get(key) is not None:
                entry[key] = item[key]
        if option(add.argv, "--origin") is not None:
            entry["origin"] = item["origin"]
        entries.append(entry)
    return entries


def claim_entries(board: dict[str, Any], adds: list[Call]) -> list[dict[str, Any]]:
    claims = board["claims"]
    if len(claims) != len(adds):
        raise RecordError(
            f"the log holds {len(adds)} claim add calls, the board {len(claims)} claims: "
            "a log of another run (use one log per run)"
        )
    entries = []
    for claim in claims:
        entry: dict[str, Any] = {"kind": claim["kind"], "text": claim["text"]}
        if claim.get("value") is not None:
            entry["value"] = {k: v for k, v in claim["value"].items() if v is not None}
        if claim.get("span") is not None:
            entry["span"] = claim["span"]
        entries.append(entry)
    return entries


def check_subject(board: dict[str, Any], fixture: str) -> str:
    """The fixture's licence line; RecordError unless the run's one subject is that fixture."""
    files = board["subject"]["files"]
    if len(files) != 1:
        raise RecordError(f"a case has one subject file; the run has {len(files)}")
    if run_case.fixture_file(fixture) is False:
        raise RecordError(f"--fixture {fixture}: neither a make_fixtures.py file nor a file "
                          "under tests/fixtures/")  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        stub = run_case.Case.model_validate({
            "id": "x", "title": "x", "media": [{"fixture": fixture, "license": "x"}],
            "claimed_context": "x", "pipeline": [], "expected": {"verdict": "x", "key_gates": []},
            "offline": True,
        })  # fmt: skip
        made = run_case.subject_file(stub, Path(tmp), Path(tmp))
        if Path(files[0]["path"]).name != made.name or files[0]["sha256"] != sha256_file(made):
            raise RecordError(
                f"the run's subject {files[0]['path']} is not the fixture {fixture} ({made.name}"
                " as this environment generates it)"
            )
    if isinstance(run_case.fixture_file(fixture), Path):
        return f"MIT (project; tests/fixtures/{fixture})"
    return "MIT (generated by tests/fixtures/make_fixtures.py)"


def input_entry(board: dict[str, Any], run: Path) -> tuple[dict[str, Any], dict[str, Path]]:
    """The case's `input` and the text file to copy into the case: none for a text taken from a
    fetched page, which the replay takes from the recorded page again. RecordError for a run
    whose input was never set."""
    given = board["input"]
    if given.get("text") is None:
        raise RecordError(
            "the run has no input text: it started from a URL, and board.py input set never ran"
        )
    if given.get("fetch") is not None:
        page = given["fetch"]
        return {"url": given["url"], "fetch": page["file"], "pointer": page["pointer"]}, {}
    entry: dict[str, Any] = {"text": INPUT_FILE}
    if given.get("url") is not None:
        entry["url"] = given["url"]
    if given.get("transcribed"):
        entry["transcribed"] = True
    return entry, {INPUT_FILE: run / given["text"]["path"]}


def subject_entries(
    board: dict[str, Any], run: Path, fixture: str | None
) -> tuple[dict[str, Any], dict[str, Path]]:
    """What the case checks, by the run's mode, and the files it needs in the case directory."""
    if board.get("mode") == "claims":
        if fixture is not None:
            raise RecordError("--fixture names a picture: a claims run has none")
        entry, files = input_entry(board, run)
        skips = [{"span": n["span"], "reason": n["reason"]} for n in board["not_checked"]]
        return {"input": entry, **({"skips": skips} if skips else {})}, files
    if fixture is None:
        raise RecordError("--fixture is required for a run on a picture")
    media = [{"fixture": fixture, "license": check_subject(board, fixture)}]
    return {"media": media, "claimed_context": board["subject"]["claimed_context"]["text"]}, {}


def build_case(
    run: Path, calls: list[Call], fixture: str | None, out: Path, title: str
) -> tuple[dict[str, Any], dict[str, Path]]:
    """The case and the files to copy into the case directory (name -> source)."""
    board = read_json(run / "board.json").get("result")
    verdict = read_json(run / "report" / "verdict.json").get("result")
    report = read_json(run / "report" / "report.json")
    if not isinstance(board, dict) or not isinstance(verdict, dict):
        raise RecordError(f"{run}: board.json or report/verdict.json has no result")
    if board.get("merges"):
        raise RecordError("the board merges origins; a case cannot replay merges")
    recorded = out / "recorded"
    if not recorded.is_dir():
        raise RecordError(f"no {recorded}: generate the case's recordings first")
    checked, extra = subject_entries(board, run, fixture)
    claims_mode = board.get("mode") == "claims"
    ok = [c for c in calls if c.exit_code == 0]
    if len(board_calls(ok, "init")) != 1:
        raise RecordError(
            "the log must hold exactly one successful board.py init (one log per run)"
        )
    claims = claim_entries(board, board_calls(ok, "claim", "add"))
    evidence = evidence_entries(board, board_calls(ok, "evidence", "add"))

    mapper = Mapper(run, recorded)
    kept = [c for c in ok if c.script not in DROPPED_SCRIPTS and on_this_run(c)]
    pipeline = pin_outputs(run, kept, [[c.script, *mapper.argv(c.argv)] for c in kept])
    mode = board["settings"]["report"]["value"]
    # A board written before the setting is read as `strict` (M8-02), the case's default.
    judgement = board["settings"].get("judgement", {}).get("value", "strict")
    reports = [c for c in ok if c.script == "report.py" and on_this_run(c)]
    if not reports:
        raise RecordError("the log holds no successful report.py call on this run")
    last = reports[-1].argv
    for flag, name in (("--text", run_case.DRAFT_FILE), ("--note", run_case.NOTE_FILE)):
        given = option(last, flag)
        if given is not None:
            source = run_path(run, given) if given.startswith("{run}/") else Path(given)
            if not source.is_file():
                raise RecordError(f"report.py {flag} {given}: the file is gone")
            extra[name] = source
    drew = any(c.script == "evidence.py" and on_this_run(c) for c in ok)
    expected: dict[str, Any] = {
        "verdict": verdict["verdict"], "confidence": verdict["confidence"],
        "key_gates": [g["tag"] for g in verdict["deciding_gates"]],
    }  # fmt: skip
    if drew and (run / "report" / "evidence.jpg").is_file():
        expected["image"] = "report/evidence.jpg"
    checkpoints: list[Any] = [
        "Recorded from a dogfooding session's IRR_COMMAND_LOG (scripts/dev/record_case.py): "
        "the pipeline is the session's commands; the report checkpoints are its report.json"
    ]
    pointers = CLAIMS_POINTERS if claims_mode else REPORT_POINTERS
    checkpoints += [{"file": "report/report.json", "pointer": pointer,
                     "equals": resolve_pointer(report, pointer)}
                    for pointer in pointers]  # fmt: skip
    case: dict[str, Any] = {
        "id": out.name,
        "title": title,
        **({"mode": "claims"} if claims_mode else {}),
        "license": CLAIMS_LICENSE if claims_mode else CASE_LICENSE,
        **checked,
        "settings": {"report": mode, **({"judgement": judgement} if judgement != "strict" else {})},
        "claims": claims,
    }
    if mapper.files:
        case["files"] = [{"from": name, "to": rel} for rel, name in sorted(mapper.files.items())]
    case["pipeline"] = pipeline
    skipped = option(last, "--search-skipped")
    if skipped is not None:
        case["search_skipped"] = skipped
    skipped_why = option(last, "--search-skipped-why")
    if skipped_why is not None:
        case["search_skipped_why"] = skipped_why
    case |= {"evidence": evidence, "expected": expected, "checkpoints": checkpoints,
             "sources": [], "offline": True}  # fmt: skip
    return case, extra


def replay(case: dict[str, Any], extra: dict[str, Path], out: Path) -> None:
    """Replay the case in a copy of the case directory; RefusedRunError on any problem."""
    with tempfile.TemporaryDirectory() as tmp:
        trial = Path(tmp) / out.name
        shutil.copytree(out / "recorded", trial / "recorded")
        for name, source in extra.items():
            shutil.copyfile(source, trial / name)
        (trial / "case.json").write_text(json.dumps(case), "utf-8")
        # The replay's own calls never reach the session's log (one log per run).
        saved = os.environ.pop("IRR_COMMAND_LOG", None)
        try:
            outcomes = run_case.run_case(trial)
        except run_case.CaseError as err:
            raise RefusedRunError(f"the case does not load: {err}") from err
        finally:
            if saved is not None:
                os.environ["IRR_COMMAND_LOG"] = saved
        for outcome in outcomes:
            if outcome.problem is not None:
                raise RefusedRunError(f"the replay fails: {outcome.problem}")


def record(run: Path, log: Path, fixture: str | None, out: Path, title: str, *, force: bool,
           answer: Path | None = None) -> Path:  # fmt: skip
    """Write `<out>/case.json` (and the draft or note); its path."""
    if not (run / "board.json").is_file():
        raise RecordError(f"{run}: not a run (no board.json)")
    target = out / "case.json"
    if target.exists() and not force:
        raise RecordError(f"{target} exists (pass --force to replace it)")
    missed = unreplayed_requests(run, out / "recorded")
    if missed:
        raise RefusedRunError(
            f"{len(missed)} answer(s) not replayed from {out / 'recorded'}, first: {missed[0]}"
        )
    case, extra = build_case(run, read_log(log), fixture, out, title)
    old_text = read_json(target).get("input", {}).get("text") if target.exists() else None
    replay(case, extra, out)
    replaced = [old_text] if old_text in {p.name for p in out.glob("*.txt")} else []
    for name in (run_case.DRAFT_FILE, run_case.NOTE_FILE, INPUT_FILE, *replaced):
        with contextlib.suppress(FileNotFoundError):
            (out / name).unlink()
    for name, source in extra.items():
        shutil.copyfile(source, out / name)
    if answer is not None:
        shutil.copyfile(answer, out / "answer.md")
    target.write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", "utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="record_case.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--run", type=Path, required=True, help="the dogfooding run directory")
    parser.add_argument("--log", type=Path, required=True, help="the IRR_COMMAND_LOG file")
    parser.add_argument("--fixture",
                        help="the subject of a run on a picture (required there): a "
                             "make_fixtures.py file (camera) or a file under tests/fixtures/ "
                             "(watermarks/sdxl-diffusers.png); none for a claims run")  # fmt: skip
    parser.add_argument("--out", type=Path, required=True,
                        help="the case directory, holding recorded/")  # fmt: skip
    parser.add_argument("--title", required=True, help="the case's title")
    parser.add_argument("--answer", type=Path, help="the agent's answer, copied to answer.md")
    parser.add_argument("--force", action="store_true", help="replace an existing case.json")
    args = parser.parse_args(argv)
    try:
        path = record(args.run.resolve(), args.log, args.fixture, args.out.resolve(), args.title,
                      force=args.force, answer=args.answer)  # fmt: skip
    except RecordError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    except RefusedRunError as err:
        print(f"refused: {err}", file=sys.stderr)
        return 1
    print(f"wrote {path} (replayed offline: ok)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
