"""Replay a regression case offline and check its expected outcome (task M3-07).

Reads `cases/<id>/case.json` (fields: `cases/README.md`), and for the case and each of its
`variants` (other claims, other expected outcome): creates a run in a temporary directory with
the case's synthetic subject (`media[].fixture`: a file of `tests/fixtures/make_fixtures.py`, or
a committed file under `tests/fixtures/`) in the case's report mode (`settings.report`) and
judgement mode (`settings.judgement`, default `strict`), adds the
claims, places the case's `files` (copies of `recorded/` files) in the run, runs the `pipeline`
commands, adds the `evidence` items, then runs `board.py check` and `board.py verdict --json`,
`evidence.py` when `expected.image` names the evidence image, and `report.py` (M6-04) with the
case's draft (`report-draft.md`, mode `agent`) or note (`report-note.txt`, mode `noted`) and
its `search_skipped` reason (with `search_skipped_why` for `chosen`). Every script runs in this
process through `run_main`, exactly as its entry point does, with `IRR_OFFLINE=1` and
`IRR_HTTP_FIXTURES` pointing at the case's `recorded/` directory: nothing is fetched, and a
request without a recording (an offline miss) fails the scenario, whatever the verdict.

A claims case (`"mode": "claims"`, M9-10, ADR-0036) checks a text: its `input` (a file of the
case, with the address it came from or `transcribed`) goes to `board.py init --mode claims
--text`, each claim is added with its `span`, and `skips` are recorded with `board.py skip add`.
An `input` taken from a fetched page (M11-06) has no text file: the run starts from its `url`
alone, the pipeline runs up to the command that writes the fetch output `fetch`, `board.py input
set` takes the text at `pointer`, and the claims, the skips and the rest of the pipeline follow.
It has no picture: `media`, `claimed_context`, `search_skipped` and `expected.image` are refused,
as `input`, `skips` and a claim's `span` are in a media case.

Checks: the verdict, its confidence (when given) and the deciding gate tags (`key_gates`, in
order) against `expected`; the evidence image exists when `expected.image` names it; each
machine checkpoint `{"file", "pointer", "equals"}` against the JSON value at `pointer` in that
run file (also `report/report.json`). Text checkpoints are notes for a person and are not
checked.

A pass means this build reaches the recorded outcome on these recorded inputs; it does not mean
the skill would reach it on the live web, where pages, archives and engines change.

Checkpoint values compare as JSON with their types (`1`, `1.0` and `true` differ).

Exit codes: 0 everything matches; 1 the first mismatch of each scenario (file, pointer,
expected, found), an offline miss or a command that failed; 2 a malformed or not offline
`case.json` (also an unknown `{placeholder}`), or a `--keep` directory that is not empty.

Example:
    uv run python scripts/dev/run_case.py cases/ooc-0001
    uv run python scripts/dev/run_case.py cases/ooc-0001 --keep /tmp/ooc-runs
"""

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / "skills" / "is-it-really-real" / "scripts"
for _path in (SCRIPTS_DIR, ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import aigen  # noqa: E402
import board  # noqa: E402
import browsersearch  # noqa: E402
import context  # noqa: E402
import crop  # noqa: E402
import evidence  # noqa: E402
import factcheck  # noqa: E402
import fetch  # noqa: E402
import firstseen  # noqa: E402
import forensics  # noqa: E402
import intake  # noqa: E402
import match  # noqa: E402
import report  # noqa: E402
import revsearch  # noqa: E402
import search  # noqa: E402
import textmatch  # noqa: E402
from irr_common import http  # noqa: E402
from irr_common.cli import run_main  # noqa: E402
from irr_common.jsonpointer import resolve_pointer  # noqa: E402

from tests.fixtures.make_fixtures import MediaFixtures, make_all  # noqa: E402

SCRIPTS: dict[str, Callable[[list[str] | None], int]] = {
    "aigen.py": aigen.main,
    "board.py": board.main,
    "browsersearch.py": browsersearch.main,
    "context.py": context.main,
    "crop.py": crop.main,
    "evidence.py": evidence.main,
    "factcheck.py": factcheck.main,
    "fetch.py": fetch.main,
    "firstseen.py": firstseen.main,
    "forensics.py": forensics.main,
    "intake.py": intake.main,
    "match.py": match.main,
    "report.py": report.main,
    "revsearch.py": revsearch.main,
    "search.py": search.main,
    "textmatch.py": textmatch.main,
}
RUN_ID = "20260101T000000Z-0000000a"
ENV = ("IRR_OFFLINE", "IRR_HTTP_FIXTURES")
PLACEHOLDERS = frozenset({"run", "case", "recorded"})
PLACEHOLDER_RE = re.compile(r"\{([^{}]*)\}")
FIXTURES_DIR = ROOT / "tests" / "fixtures"
DRAFT_FILE = "report-draft.md"  # the agent's draft of a case in mode `agent`
NOTE_FILE = "report-note.txt"  # the agent's note of a case in mode `noted`
# A run-relative path a case may place a file at: no `..`, not the board, its ledger, the
# subject's copies or the board's outputs.
PLACED_RE = re.compile(r"^(?!(?:input|report|\.irr)/)(?!board\.json$)(?!.*(?:^|/)\.\.(?:/|$))"
                       r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$")  # fmt: skip


class CaseError(Exception):
    """`case.json` is malformed or cannot be replayed offline (exit 2)."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Media(_Model):
    # a MediaFixtures field ("camera") or a committed file under tests/fixtures/
    # ("watermarks/sdxl-diffusers.png")
    fixture: str | None = None
    url: str | None = None
    sha256: str | None = None
    license: str


class Claim(_Model):
    kind: str
    text: str
    value: Any = None
    span: str | None = None  # a claims case only: the words of the input the claim rests on


class Skip(_Model):
    """Words of the input that are no claim (`board.py skip add`), in a claims case."""

    span: str
    reason: str


class TextInput(_Model):
    """The text a claims case checks: a file of the case directory (`text`), the address it came
    from (when known) and whether it was typed out from a screenshot; or the text of a page the
    pipeline fetches (`url`, with the run-relative fetch output `fetch` and the `pointer` of the
    page's item in it, as `board.py input set` takes them)."""

    text: Annotated[str, Field(pattern=r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*\.txt$")] | None = None
    url: str | None = None
    transcribed: bool = False
    fetch: Annotated[str, Field(pattern=r"^pages/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.json$")] | None = (
        None
    )
    pointer: Annotated[str, Field(pattern=r"^/result/items/(0|[1-9][0-9]*)$")] | None = None

    @model_validator(mode="after")
    def _a_file_or_a_page(self) -> TextInput:
        page = (self.fetch, self.pointer)
        if self.text is not None:
            if page != (None, None):
                raise ValueError("an input is a text file or a fetched page, not both")
        elif self.url is None or None in page or self.transcribed:
            raise ValueError("an input without text needs url, fetch and pointer only")
        return self


class EvidenceItem(_Model):
    target: str
    direction: Literal["supports", "contradicts"]
    kind: str
    strength: float
    file: str
    why: str
    pointer: str | None = None
    family: str | None = None
    quote: str | None = None
    origin: str | None = None


class Expected(_Model):
    verdict: str
    confidence: str | None = None
    key_gates: list[str]
    image: str | None = None  # "report/evidence.jpg": evidence.py runs and must draw it


class Settings(_Model):
    report: Literal["agent", "noted", "strict"] = "agent"
    # The cases were recorded under v0.1.0's behaviour, where the board's verdict is the answer.
    judgement: Literal["strict", "open"] = "strict"


class PlacedFile(_Model):
    """A file of `recorded/` copied into the run before the pipeline: a page the person saved
    and the agent put in the run (`browsersearch.py --from-page`)."""

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    source: Annotated[str, Field(alias="from", pattern=r"^[A-Za-z0-9_.-]+$")]
    to: str

    @field_validator("to")
    @classmethod
    def _placed_path(cls, value: str) -> str:
        if not PLACED_RE.fullmatch(value):
            raise ValueError(f"not a path a case may place a file at: {value!r}")
        return value


class Checkpoint(_Model):
    file: str
    pointer: str
    equals: Any


class Variant(_Model):
    id: Annotated[str, Field(pattern=r"^[a-z0-9-]{1,40}$")]
    title: str
    claims: list[Claim] | None = None
    evidence: list[EvidenceItem] | None = None
    expected: Expected
    checkpoints: list[Checkpoint | str] = []


class Case(_Model):
    id: str
    title: str
    mode: Literal["media", "claims"] = "media"
    license: str | None = None
    media: list[Media] = []  # a media case: exactly one
    claimed_context: str | None = None  # a media case only, required there
    input: TextInput | None = None  # a claims case only, required there
    settings: Settings = Settings()
    claims: list[Claim] = []
    skips: list[Skip] = []  # a claims case only
    files: list[PlacedFile] = []
    pipeline: list[Annotated[list[str], Field(min_length=1)]]
    search_skipped: Literal["declined", "no-provider", "failed", "chosen"] | None = None
    search_skipped_why: str | None = None  # the agent's reason, with `chosen` only (M9-01)
    evidence: list[EvidenceItem] = []
    expected: Expected
    checkpoints: list[Checkpoint | str] = []
    variants: list[Variant] = []
    sources: list[str] = []
    offline: bool

    @model_validator(mode="after")
    def _why_with_chosen(self) -> Case:
        if (self.search_skipped_why is not None) != (self.search_skipped == "chosen"):
            raise ValueError("search_skipped_why is given exactly when search_skipped is chosen")
        return self

    @model_validator(mode="after")
    def _fields_of_the_mode(self) -> Case:
        """Each mode's own fields are required there and refused in the other."""
        claims = [*self.claims, *(c for v in self.variants for c in v.claims or [])]
        images = [e.image for e in (self.expected, *(v.expected for v in self.variants))]
        if self.mode == "media":
            if not self.media or self.claimed_context is None:
                raise ValueError("a media case needs media and claimed_context")
            if {"input", "skips"} & self.model_fields_set or any(
                c.span is not None for c in claims
            ):
                raise ValueError("input, skips and a claim's span are for a claims case")
            return self
        if self.input is None or any(c.span is None for c in claims):
            raise ValueError("a claims case needs input, and a span for each claim")
        if {"media", "claimed_context", "search_skipped"} & self.model_fields_set:
            raise ValueError("media, claimed_context and search_skipped are for a media case")
        if any(image is not None for image in images):
            raise ValueError("a claims case has no evidence image")
        return self


@dataclass(frozen=True)
class Scenario:
    id: str
    claims: list[Claim]
    evidence: list[EvidenceItem]
    expected: Expected
    checkpoints: list[Checkpoint]


@dataclass(frozen=True)
class Outcome:
    """One scenario's result: `problem` is None when everything matched."""

    scenario: str
    problem: str | None
    verdict: dict[str, Any] | None


class CommandFailedError(Exception):
    pass


def load_case(case_dir: Path) -> Case:
    path = case_dir / "case.json"
    try:
        case = Case.model_validate_json(path.read_bytes())
    except (OSError, ValidationError) as err:
        raise CaseError(f"{path}: {err}") from err
    if not case.offline:
        raise CaseError(f"{path}: not an offline case")
    if case.input is not None:
        if case.input.text is not None and not (case_dir / case.input.text).is_file():
            raise CaseError(f"{path}: input: no {case.input.text} in the case")
    elif len(case.media) != 1 or fixture_file(case.media[0].fixture) is False:
        raise CaseError(f"{path}: an offline case needs one media entry naming a fixture")
    for placed in case.files:
        if not (case_dir / "recorded" / placed.source).is_file():
            raise CaseError(f"{path}: files: no recorded/{placed.source}")
    needed = {"agent": DRAFT_FILE, "noted": NOTE_FILE}.get(case.settings.report)
    if needed is not None and not (case_dir / needed).is_file():
        raise CaseError(f"{path}: report mode {case.settings.report} needs {needed} in the case")
    for command in case.pipeline:
        for part in command:
            unknown = set(PLACEHOLDER_RE.findall(part)) - PLACEHOLDERS
            if unknown:
                raise CaseError(f"{path}: unknown placeholder {sorted(unknown)} in {command}")
    return case


def fixture_file(name: str | None) -> Path | Literal[False] | None:
    """None for a `MediaFixtures` field, the path of a committed fixture file under
    `tests/fixtures/`, False for neither."""
    if name is None:
        return False
    if name in MediaFixtures.__dataclass_fields__:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_.-]+)+", name) or ".." in name:
        return False
    path = FIXTURES_DIR / name
    return path if path.is_file() else False


def subject_file(case: Case, case_dir: Path, media_dir: Path) -> Path:
    """What the case checks: its input text (for a text taken from a fetched page `case.json`,
    which names the page), or its subject generated (or copied) into `media_dir`."""
    if case.input is not None:
        return case_dir / (case.input.text or "case.json")
    name = case.media[0].fixture or ""  # load_case checked it names a fixture
    committed = fixture_file(name)
    if isinstance(committed, Path):
        media_dir.mkdir(parents=True, exist_ok=True)
        return Path(shutil.copy2(committed, media_dir / committed.name))
    return Path(getattr(make_all(media_dir), name))


def scenarios(case: Case) -> list[Scenario]:
    def machine(points: Sequence[Checkpoint | str]) -> list[Checkpoint]:
        return [p for p in points if isinstance(p, Checkpoint)]

    found = [Scenario("main", case.claims, case.evidence, case.expected, machine(case.checkpoints))]
    for v in case.variants:
        found.append(
            Scenario(
                v.id,
                case.claims if v.claims is None else v.claims,
                case.evidence if v.evidence is None else v.evidence,
                v.expected,
                machine(v.checkpoints),
            )
        )
    return found


@contextlib.contextmanager
def offline_env(recorded: Path) -> Iterator[None]:
    saved = {name: os.environ.get(name) for name in ENV}
    os.environ["IRR_OFFLINE"] = "1"
    os.environ["IRR_HTTP_FIXTURES"] = str(recorded)
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


@contextlib.contextmanager
def record_misses() -> Iterator[list[str]]:
    """Every offline miss of `HttpClient` while active ("GET <url>"). The scripts turn a miss
    into an unavailable lookup (fetch item without status, archive unavailable), which can
    leave the verdict unchanged; the runner fails the scenario on any miss instead."""
    misses: list[str] = []
    original = http.HttpClient._request

    def spy(self: http.HttpClient, method: str, url: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return original(self, method, url, *args, **kwargs)
        except http.OfflineMissError:
            misses.append(f"{method} {http.redact_url(url)}")
            raise

    http.HttpClient._request = spy  # type: ignore[method-assign]
    try:
        yield misses
    finally:
        http.HttpClient._request = original  # type: ignore[method-assign]


def same(left: Any, right: Any) -> bool:
    """JSON equality that keeps types apart (`1`, `1.0` and `true` differ)."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def call(argv: list[str]) -> str:
    """Run one script command in this process; its stdout, or CommandFailedError."""
    script, *args = argv
    main = SCRIPTS.get(script)
    if main is None:
        raise CommandFailedError(f"unknown script {script!r} (known: {', '.join(sorted(SCRIPTS))})")
    out, err = io.StringIO(), io.StringIO()
    code: object = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            run_main(main, args)
        except SystemExit as exc:
            code = exc.code
    if code != 0:
        raise CommandFailedError(f"`{' '.join(argv)}` exited {code}: {err.getvalue().strip()}")
    return out.getvalue()


def add_claims(run: Path, claims: Sequence[Claim], skips: Sequence[Skip]) -> None:
    """`board.py claim add` for each claim, then `skip add` for the words not checked."""
    for claim in claims:
        argv = ["board.py", "claim", "add", "--run", str(run), "--kind", claim.kind,
                "--text", claim.text]  # fmt: skip
        if claim.value is not None:
            argv += ["--value", json.dumps(claim.value)]
        if claim.span is not None:
            argv += ["--span", claim.span]
        call(argv)
    for skip in skips:
        call(["board.py", "skip", "add", "--run", str(run), "--span", skip.span,
              "--reason", skip.reason])  # fmt: skip


def evidence_argv(run: Path, item: EvidenceItem) -> list[str]:
    argv = ["board.py", "evidence", "add", "--run", str(run), "--target", item.target,
            "--direction", item.direction, "--kind", item.kind, "--strength",
            repr(item.strength), "--file", item.file, "--why", item.why]  # fmt: skip
    for flag, value in (("--pointer", item.pointer), ("--family", item.family),
                        ("--quote", item.quote), ("--origin", item.origin)):  # fmt: skip
        if value is not None:
            argv += [flag, value]
    return argv


def check(run: Path, scenario: Scenario, report: dict[str, Any]) -> str | None:
    """The first mismatch of `scenario` in `run`, or None."""
    exp = scenario.expected
    gates = [g.get("tag") for g in report.get("deciding_gates", [])]
    for name, want, got in (("verdict", exp.verdict, report.get("verdict")),
                            ("confidence", exp.confidence, report.get("confidence")),
                            ("key gates", exp.key_gates, gates)):  # fmt: skip
        if want is not None and want != got:
            return f"{name}: expected {want!r}, found {got!r}"
    if exp.image is not None and not (run / exp.image).is_file():
        return f"evidence image: {exp.image} was not drawn"
    for point in scenario.checkpoints:
        path = run / point.file
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            return f"checkpoint {point.file} {point.pointer}: cannot read the file ({err})"
        try:
            found = resolve_pointer(document, point.pointer)
        except (KeyError, IndexError, ValueError, TypeError) as err:
            return (f"checkpoint {point.file} {point.pointer}: expected {point.equals!r}, "
                    f"pointer does not resolve ({err})")  # fmt: skip
        if not same(found, point.equals):
            return (f"checkpoint {point.file} {point.pointer}: expected {point.equals!r}, "
                    f"found {found!r}")  # fmt: skip
    return None


def report_argv(case: Case, case_dir: Path, run: Path) -> list[str]:
    """The `report.py` call of the case: its mode's draft or note, and the skip reason."""
    argv = ["report.py", "--run", str(run)]
    if case.settings.report == "agent":
        argv += ["--text", str(case_dir / DRAFT_FILE)]
    elif case.settings.report == "noted":
        argv += ["--note", str(case_dir / NOTE_FILE)]
    if case.search_skipped is not None:
        argv += ["--search-skipped", case.search_skipped]
    if case.search_skipped_why is not None:
        argv += ["--search-skipped-why", case.search_skipped_why]
    return argv


def init_argv(case: Case, run: Path, subject: Path) -> list[str]:
    """The `board.py init` call of the case, by its mode."""
    argv = ["board.py", "init", "--run", str(run)]
    if case.input is not None:
        argv += ["--mode", "claims"]
        if case.input.text is not None:
            argv += ["--text", str(subject)]
        if case.input.url is not None:
            argv += ["--url", case.input.url]
        if case.input.transcribed:
            argv += ["--transcribed"]
    else:
        argv += ["--subject", str(subject), "--context", case.claimed_context or ""]
    return [*argv, "--report", case.settings.report, "--judgement", case.settings.judgement]


def set_fetched_input(run: Path, source: TextInput, commands: list[list[str]]) -> None:
    """Take the input of a claims case from a page (`TextInput.fetch`): run `commands` up to the
    one that writes the fetch output (they are removed from the list), then `board.py input set`.
    CommandFailedError when no command writes it."""
    fetch, pointer = str(source.fetch), str(source.pointer)
    while not (run / fetch).is_file():
        if not commands:
            raise CommandFailedError(f"no command of the pipeline writes the input's {fetch}")
        call(commands.pop(0))
    call(["board.py", "input", "set", "--run", str(run), "--fetch", fetch, "--pointer", pointer])


def run_scenario(
    case: Case, case_dir: Path, scenario: Scenario, subject: Path, work: Path
) -> Outcome:
    run = work / scenario.id / RUN_ID
    values = {"run": str(run), "case": str(case_dir), "recorded": str(case_dir / "recorded")}
    try:
        commands = [[part.format_map(values) for part in command] for command in case.pipeline]
        call(init_argv(case, run, subject))
        for placed in case.files:
            target = run / placed.to
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(case_dir / "recorded" / placed.source, target)
        with record_misses() as misses:
            if case.input is not None and case.input.fetch is not None:
                set_fetched_input(run, case.input, commands)
            add_claims(run, scenario.claims, case.skips)
            for command in commands:
                call(command)
        for item in scenario.evidence:
            call(evidence_argv(run, item))
        call(["board.py", "check", "--run", str(run)])
        report = json.loads(call(["board.py", "verdict", "--run", str(run), "--json"]))["result"]
        if scenario.expected.image is not None:
            call(["evidence.py", "--run", str(run)])
        call(report_argv(case, case_dir, run))
    except (CommandFailedError, KeyError, ValueError) as err:
        return Outcome(scenario.id, f"command failed: {err}", None)
    if misses:
        return Outcome(scenario.id, f"no recording for {misses[0]} ({len(misses)} misses)", report)
    return Outcome(scenario.id, check(run, scenario, report), report)


def run_case(case_dir: Path, keep: Path | None = None) -> list[Outcome]:
    """Replay every scenario of the case in `case_dir`; CaseError for a malformed case."""
    case = load_case(case_dir)
    if keep is not None and keep.exists() and any(keep.iterdir()):
        raise CaseError(f"--keep {keep}: the directory must be new or empty")
    with contextlib.ExitStack() as stack:
        work = (
            keep if keep is not None else Path(stack.enter_context(tempfile.TemporaryDirectory()))
        )
        work.mkdir(parents=True, exist_ok=True)
        subject = subject_file(case, case_dir, work / "media")
        stack.enter_context(offline_env(case_dir / "recorded"))
        return [run_scenario(case, case_dir, s, subject, work) for s in scenarios(case)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run_case.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("case", type=Path, help="case directory, e.g. cases/ooc-0001")
    parser.add_argument(
        "--keep", type=Path, metavar="RUN_DIR", help="keep the runs in this new or empty directory"
    )
    args = parser.parse_args(argv)
    try:
        outcomes = run_case(args.case.resolve(), args.keep)
    except CaseError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    for outcome in outcomes:
        verdict = (outcome.verdict or {}).get("verdict", "-")
        status = "ok" if outcome.problem is None else f"FAIL: {outcome.problem}"
        print(f"{args.case.name} [{outcome.scenario}]: {verdict}: {status}")
    return 0 if all(o.problem is None for o in outcomes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
