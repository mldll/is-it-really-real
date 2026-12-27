"""Score benchmark runs against the frozen set (task M7-01, ADR-0033 sections 2-4).

Reads the set (`cases/bench-set.json`, checked as `bench_case.py check` does) and a directory
of runs, one run directory per item: either named after the item ID (`bench-held-0001/`, a
renamed copy of the run) or keeping its run ID as name and holding `item.txt` with the item ID
on its first line. A run may hold `skill-commit.txt` with the commit of the installed skill. A
run directory is read, never changed.

Per item the outcome is one of:
- `pass`: the run's verdict is the expected one;
- `pass_also`: it is listed in the item's `also_correct`;
- `miss`: `UNVERIFIED`;
- `wrong`: any other decided verdict;
- `invalid` (not scored): the run's `report/verdict.json` is missing, cannot be read or is not
  current (the check of `report.py`, `irr_common.report_inputs`), or the item has two runs;
- `not_run` (not scored, never a miss): no run of the item is in the directory.

Totals, per split and per kind within a split (the two splits are never added together): the
count of each outcome, the decided rate ((pass + pass_also + wrong) / scored), the pass rate
((pass + pass_also) / scored) and the wrong rate (wrong / scored), each with its 95 % Wilson
interval, over the scored runs (pass, pass_also, miss, wrong). Misses are grouped by each known
limit their item declares (`none` for an item with none).

A score says how the runs' verdicts compare with the fact-checks' ratings on this small set; it
does not measure the keyed search path, and with a dozen items its intervals are wide.

**Judgement modes and labels** (task M8-05, ADR-0035 section 6). `--runs` may be given more than
once, each `DIR` or `LABEL=DIR`; the label names the agent (and model) that made the runs and is
chosen by whoever runs the benchmark (`run` for the one unlabelled directory). An open run (its
board records `judgement` `open`) is scored twice: by the rules' verdict as above, and by the
agent's verdict, its nearest value (`outcome_of(item, nearest)`), read from `report/report.json`.
That record counts only as the file `report.py` last recorded (its latest ledger line, the same
bytes) and made from the current verdict (`run.verdict_sha256`); otherwise the agent outcome is
`invalid` with the reason, while the rules' outcome stands. A strict run has no agent outcome.
The agent's outcome is the agent's judgement scored against the fact-check, not a measure of the
rules. `disagreements` lists the open runs whose verdicts differ; `spread` (two or more labels)
lists, per item, each label's agent nearest (or the rules' verdict of a strict run, marked so) and
the number of distinct values: how far agents agree, not which is right.

One unlabelled `--runs` holding no open run writes `irr.benchmark/1` exactly as before (set `v1`
stays reproducible); any other input writes `irr.benchmark/2`.

**Claims items** (task M9-10, ADR-0036 section 9). A set may list items of both modes; a run must
be of its item's mode, else it is `invalid`; so is a claims run that checked another text than its
item's (M11-06): the run's input holds other words than the post's text, alone or with the words of
the prompt around it (`checks_the_items_text`). A claims run has the same outcomes on its three
verdicts, by the rules and, when open, by the agent (its nearest). A set that lists a claims item
writes `irr.benchmark/3`: as `/2`, with each row's `mode` and `sources`, and the totals and misses
of each mode apart, since a score on pictures and one on texts measure different things and are
never added.

Output: `irr.benchmark/1` (or `/2`, `/3`) JSON (`--out`, an envelope per `docs/SCRIPT-CONTRACT.md`
with no run ID; its `created_at` is the newest scored verdict's, or the set's `frozen_at`, so
equal inputs give equal bytes) and the Markdown tables of `docs/BENCHMARK.md` (`--markdown`).
Development tooling: it imports from the skill folder, makes no network call and never
starts an agent.

Exit codes: 0 scored; 1 the set fails its check; 2 usage (a missing set file or runs directory,
a bad, duplicate or second missing label, an output file that cannot be written).

Example:
    uv run scripts/dev/score_benchmark.py --set cases/bench-set.json --runs ~/bench-runs \\
        --split held --out bench.json --markdown bench.md
    uv run scripts/dev/score_benchmark.py --set cases/bench-set.json \\
        --runs model-a=$HOME/runs-a --runs model-b=$HOME/runs-b --out bench.json --markdown bench.md
"""

import argparse
import math
import re
import sys
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = ROOT / "skills" / "is-it-really-real" / "scripts"
DEV_DIR = Path(__file__).resolve().parent
for _path in (SCRIPTS_DIR, DEV_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import irr_common  # noqa: E402 - after the sys.path setup
from bench_case import (  # noqa: E402 - after the sys.path setup
    CLAIMS_KINDS,
    ITEM_ID_RE,
    KINDS,
    MODES,
    SPLITS,
    BenchItem,
    UsageError,
    check_set,
)
from irr_common import outputs  # noqa: E402 - after the sys.path setup
from irr_common.board_evidence import read_input_text  # noqa: E402 - after the sys.path setup
from irr_common.board_store import (  # noqa: E402 - after the sys.path setup
    BOARD_FILE,
    load_board_snapshot,
)
from irr_common.cli import IrrError  # noqa: E402 - after the sys.path setup
from irr_common.envelope import (  # noqa: E402 - after the sys.path setup
    RUN_ID_RE,
    Envelope,
    InputRef,
    parse_json_bytes,
)
from irr_common.jsonio import atomic_write_text, canonical_dumps  # noqa: E402 - after the sys.path setup
from irr_common.report_claims_model import (  # noqa: E402 - after the sys.path setup
    ClaimsAgentVerdict,
    ClaimsReportResult,
)
from irr_common.report_inputs import (  # noqa: E402 - after the sys.path setup
    CurrentVerdict,
    current_verdict,
    refuse_claims_mode,
)
from irr_common.report_model import (  # noqa: E402 - after the sys.path setup
    REPORT_FILE,
    AgentVerdict,
    ReportResult,
)
from irr_common.report_model import SCHEMA as REPORT_SCHEMA  # noqa: E402 - after the sys.path setup
from irr_common.rundir import RunDir  # noqa: E402 - after the sys.path setup
from irr_common.untrusted import strip_invisible  # noqa: E402 - after the sys.path setup
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError  # noqa: E402 - after the sys.path setup

SCHEMA = "irr.benchmark/1"
SCHEMA_V2 = "irr.benchmark/2"
SCHEMA_V3 = "irr.benchmark/3"  # a set with claims items
LABEL_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,39}$")
UNLABELLED = "run"  # the label of the one directory given without one
TOOL = "score_benchmark"
ITEM_TXT = "item.txt"
COMMIT_TXT = "skill-commit.txt"
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
Z95 = 1.959963984540054  # the 97.5th percentile of the standard normal distribution
DIGITS = 4
ACCOUNT = "[account]"  # stands for a handle or a private name in an item's text
KEYCAP_RE = re.compile("[0-9#*]\ufe0f?\u20e3")  # an emoji made of a digit
DASHES = {0x2010: "-", 0x2011: "-", 0x2012: "-", 0x2013: "-", 0x2212: "-"}

Outcome = Literal["pass", "pass_also", "miss", "wrong", "invalid", "not_run"]
OUTCOMES: tuple[Outcome, ...] = ("pass", "pass_also", "miss", "wrong", "invalid", "not_run")
SCORED: tuple[Outcome, ...] = ("pass", "pass_also", "miss", "wrong")
NO_LIMIT = "none"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Rate(_Model):
    """`k` of `n` scored runs, the share and its 95 % Wilson interval (rounded to 4 digits)."""

    k: int
    n: int
    value: float
    low: float
    high: float


class Totals(_Model):
    """Counts of each outcome over `items`; rates over the scored runs (None when none)."""

    items: int
    counts: dict[str, int]
    scored: int
    decided_rate: Rate | None
    pass_rate: Rate | None
    wrong_rate: Rate | None


class SplitTotals(_Model):
    all: Totals
    kinds: dict[str, Totals]  # each kind with at least one item in the split


class FactcheckLink(_Model):
    publisher: str
    url: str


class ItemOutcome(_Model):
    """One item's outcome. `verdict`, `confidence` and `deciding_gates` are the run's current
    verdict (None and [] when the outcome is `invalid` or `not_run`); `reason` says why an
    outcome is `invalid` or `not_run`; `run` is the run directory's name in the runs
    directory."""

    id: str
    split: str
    kind: str
    outcome: Outcome
    expected: str
    also_correct: list[str]
    verdict: str | None
    confidence: str | None
    deciding_gates: list[str]
    known_limits: list[str]
    skill_commit: str | None
    run: str | None
    verdict_sha256: str | None
    reason: str | None
    factchecks: list[FactcheckLink]


class BenchmarkResult(_Model):
    set: str
    frozen_at: date
    splits: list[str]
    items: list[ItemOutcome]
    totals: dict[str, SplitTotals]
    misses_by_limit: dict[str, dict[str, list[str]]]


Judgement = Literal["strict", "open"]


class ItemOutcome2(ItemOutcome):
    """One item's outcome for one label (`irr.benchmark/2`): the rules' outcome as in
    `ItemOutcome`, the run's recorded `judgement` (None when its board cannot be read) and, for
    an open run, the agent's verdict from `report/report.json` and its outcome (by the nearest
    value). `agent_outcome` is None for a strict run or a run not made; `invalid` with
    `agent_reason` when the record does not count. `differs` is the record's (the nearest is
    not the rules' verdict, or a new label). An agent outcome says how the agent's judgement
    compares with the fact-check, not how the rules do."""

    label: str
    judgement: Judgement | None
    agent_verdict: str | None
    agent_nearest: str | None
    agent_new_label: bool | None
    agent_confidence: str | None
    agent_outcome: Outcome | None
    agent_reason: str | None
    differs: bool | None


class ItemOutcome3(ItemOutcome2):
    """One item's outcome for one label (`irr.benchmark/3`): as `ItemOutcome2`, with the item's
    `mode` and the primary `sources` of a claims item that has no fact-check."""

    mode: Literal["media", "claims"]
    sources: list[FactcheckLink]


class ModeTotals(_Model):
    """A label's totals in one split: by the rules' verdict over every item, and by the agent's
    nearest over the label's open runs (empty when it made none)."""

    rules: SplitTotals
    agent: SplitTotals


class ModeMisses(_Model):
    rules: dict[str, list[str]]
    agent: dict[str, list[str]]


class Disagreement(_Model):
    """An open run whose agent verdict differs from the rules' (its nearest, or a new label)."""

    id: str
    split: str
    label: str
    rules_verdict: str | None
    rules_outcome: Outcome
    agent_verdict: str
    agent_nearest: str
    agent_outcome: Outcome


class SpreadValue(_Model):
    """A label's verdict on an item: the agent's nearest (`agent`) or, for a strict run, the
    rules' verdict (`rules`); None when the run is missing or does not count."""

    value: str | None
    source: Literal["agent", "rules"] | None


class SpreadRow(_Model):
    """Per item, each label's verdict and the number of distinct values among them: how far the
    agents agree, not which of them is right."""

    id: str
    split: str
    values: dict[str, SpreadValue]
    distinct: int


class BenchmarkResult2(_Model):
    set: str
    frozen_at: date
    splits: list[str]
    labels: list[str]
    items: list[ItemOutcome2]
    totals: dict[str, dict[str, ModeTotals]]
    misses_by_limit: dict[str, dict[str, ModeMisses]]
    disagreements: list[Disagreement]
    spread: list[SpreadRow]


class BenchmarkResult3(_Model):
    """A set with claims items: `totals` and `misses_by_limit` by label, then mode (`media`,
    `claims`), then split. No number covers both modes."""

    set: str
    frozen_at: date
    splits: list[str]
    labels: list[str]
    modes: list[str]
    items: list[ItemOutcome3]
    totals: dict[str, dict[str, dict[str, ModeTotals]]]
    misses_by_limit: dict[str, dict[str, dict[str, ModeMisses]]]
    disagreements: list[Disagreement]
    spread: list[SpreadRow]


Scored = Envelope[BenchmarkResult] | Envelope[BenchmarkResult2] | Envelope[BenchmarkResult3]


@dataclass(frozen=True)
class RunsSource:
    """A `--runs` argument: the label (None when given without one) and the directory."""

    label: str | None
    path: Path


class SetCheckError(Exception):
    """The set fails the check of `bench_case.py check` (exit 1); one problem per line."""


@dataclass(frozen=True)
class RunEntry:
    """A run directory in the runs directory and the item it is a run of."""

    name: str
    path: Path
    item: str


# --- Rates -----------------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    """The Wilson score interval of `k` successes in `n` trials (n > 0), within [0, 1]. Its
    bound is exactly 0 for 0/n and exactly 1 for n/n (rounding would otherwise leave 1e-17)."""
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z / denom * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    low = 0.0 if k == 0 else max(0.0, centre - half)
    high = 1.0 if k == n else min(1.0, centre + half)
    return low, high


def rate(k: int, n: int) -> Rate | None:
    if n == 0:
        return None
    low, high = wilson(k, n)
    return Rate(
        k=k, n=n, value=round(k / n, DIGITS), low=round(low, DIGITS), high=round(high, DIGITS)
    )


def totals(outcomes: Sequence[ItemOutcome]) -> Totals:
    counts = Counter(o.outcome for o in outcomes)
    scored = sum(counts[o] for o in SCORED)
    correct = counts["pass"] + counts["pass_also"]
    return Totals(
        items=len(outcomes),
        counts={o: counts[o] for o in OUTCOMES},
        scored=scored,
        decided_rate=rate(correct + counts["wrong"], scored),
        pass_rate=rate(correct, scored),
        wrong_rate=rate(counts["wrong"], scored),
    )


def split_totals(outcomes: Sequence[ItemOutcome]) -> SplitTotals:
    kinds = sorted({o.kind for o in outcomes}, key=(*KINDS, *CLAIMS_KINDS).index)
    return SplitTotals(
        all=totals(outcomes),
        kinds={k: totals([o for o in outcomes if o.kind == k]) for k in kinds},
    )


def misses_by_limit(outcomes: Sequence[ItemOutcome]) -> dict[str, list[str]]:
    """Each miss under every known limit its item declares, or under `none`."""
    groups: dict[str, list[str]] = {}
    for o in outcomes:
        if o.outcome == "miss":
            for limit in o.known_limits or [NO_LIMIT]:
                groups.setdefault(limit, []).append(o.id)
    return {limit: sorted(ids) for limit, ids in sorted(groups.items())}


# --- Runs ------------------------------------------------------------------------------------


def _first_line(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return text.splitlines()[0].strip() if text.strip() else ""


def find_runs(runs: Path) -> tuple[dict[str, list[RunEntry]], list[str]]:
    """Run directories by item ID, and a warning for each directory that names no item."""
    found: dict[str, list[RunEntry]] = {}
    warnings: list[str] = []
    for child in sorted(runs.iterdir(), key=lambda p: p.name):
        if not child.is_dir():
            continue
        marker = child / ITEM_TXT
        named = re.fullmatch(ITEM_ID_RE, child.name) is not None
        item: str | None = child.name if named else None
        if marker.is_file():
            try:
                listed = _first_line(marker)
            except (OSError, UnicodeDecodeError) as err:
                warnings.append(f"{child.name}: {ITEM_TXT} cannot be read ({err}); ignored")
                continue
            if item is not None and listed != item:
                warnings.append(f"{child.name}: {ITEM_TXT} names {listed!r}; ignored")
                continue
            item = listed
        if item is None or not re.fullmatch(ITEM_ID_RE, item):
            warnings.append(
                f"{child.name}: neither named after an item nor holding {ITEM_TXT} with an item "
                "ID; ignored"
            )
            continue
        found.setdefault(item, []).append(RunEntry(child.name, child, item))
    return found, warnings


def open_run(path: Path) -> RunDir:
    """The run at `path`: named by its run ID, or (a renamed copy) by the run ID that its
    `board.json` records."""
    if re.fullmatch(RUN_ID_RE, path.name):
        return RunDir.open(path)
    board = path / BOARD_FILE
    if not board.is_file():
        raise ValueError(f"{BOARD_FILE} is missing: not a run directory")
    doc = parse_json_bytes(board.read_bytes(), BOARD_FILE)
    run_id = doc.get("run_id") if isinstance(doc, dict) else None
    if not isinstance(run_id, str) or not re.fullmatch(RUN_ID_RE, run_id):
        raise ValueError(f"{BOARD_FILE} records no valid run ID")
    return RunDir(path.resolve(), run_id)


def skill_commit(path: Path) -> tuple[str | None, str | None]:
    """The commit recorded in `skill-commit.txt` (None when absent) and a warning if invalid."""
    marker = path / COMMIT_TXT
    if not marker.is_file():
        return None, None
    try:
        value = _first_line(marker)
    except (OSError, UnicodeDecodeError) as err:
        return None, f"{path.name}: {COMMIT_TXT} cannot be read ({err})"
    if not COMMIT_RE.fullmatch(value):
        return None, f"{path.name}: {COMMIT_TXT} holds no commit hash"
    return value, None


def outcome_of(item: BenchItem, verdict: str) -> Outcome:
    if verdict == item.expected.verdict:
        return "pass"
    if verdict in item.expected.also_correct:
        return "pass_also"
    if verdict == "UNVERIFIED":
        return "miss"
    return "wrong"


def _row(item: BenchItem, outcome: Outcome, **fields: object) -> ItemOutcome:
    base: dict[str, object] = {
        "verdict": None,
        "confidence": None,
        "deciding_gates": [],
        "skill_commit": None,
        "run": None,
        "verdict_sha256": None,
        "reason": None,
    }
    base.update(fields)
    return ItemOutcome.model_validate(
        {
            "id": item.id,
            "split": item.split,
            "kind": item.kind,
            "outcome": outcome,
            "expected": item.expected.verdict,
            "also_correct": list(item.expected.also_correct),
            "known_limits": list(item.known_limits),
            "factchecks": [{"publisher": f.publisher, "url": f.url} for f in item.factchecks],
            **base,
        }
    )


def _posix_after(reason: str, name: str) -> str:
    """`reason` with each path that starts at the run directory `name` written with `/`, so the
    reason reads the same on Windows (`<run>\\board.json`) as elsewhere. Only the path after
    `name` changes; the rest of the message is kept as it is."""
    pattern = re.compile(re.escape(name) + r"(?:[\\/][^\s:'\"]+)+")
    return pattern.sub(lambda m: m.group(0).replace("\\", "/"), reason)


def _words(text: str) -> list[str]:
    """The words, figures, currency signs and per cent signs of `text`, in order, without case,
    spacing, other punctuation, pictographs and the placeholder `[account]`: an agent copies a
    text with other quotation marks, line breaks or without an emoji, and it stays the same text.
    A `+` or `-` directly before a figure or a currency sign and the marks `. , : / -` directly
    between two digits (`-3.7`, `10-12`) count, so spacing around these marks does too, and so do
    combining marks (vowel signs). Other signs (such as `>` or a plus-minus sign) do not.
    Invisible characters go first, as `board.py` removes them from an input."""
    plain = strip_invisible(text.replace(ACCOUNT, " "), multiline=True)
    plain = KEYCAP_RE.sub(" ", plain)
    # Pictographs, and accents typed alone (an acute accent for an apostrophe), which NFKC would turn
    # into combining marks.
    plain = "".join(" " if unicodedata.category(ch) in ("So", "Sk") else ch for ch in plain)
    plain = unicodedata.normalize("NFKC", plain).casefold().translate(DASHES)
    kinds = ["", *(unicodedata.category(ch) for ch in plain), ""]
    out: list[str] = []
    for ch, before, kind, after in zip(plain, kinds, kinds[1:], kinds[2:], strict=False):
        sign = ch in "+-" and before[:1] not in ("L", "M", "N") and after in ("Nd", "Sc")
        inside = ch in ".,:/-" and before == after == "Nd"
        if kind[:1] in ("L", "M", "N") or sign or inside:
            out.append(ch)
        else:
            out.append(f" {ch} " if kind == "Sc" or ch == "%" else " ")
    return "".join(out).split()


def _holds(words: Sequence[str], part: Sequence[str]) -> bool:
    size = len(part)
    return any(words[i : i + size] == part for i in range(len(words) - size + 1))


def checks_the_items_text(item: BenchItem, text: str) -> bool:
    """Whether `text`, a claims run's input, is the text of `item`: the same words in the same
    order as its `post.text`, alone or with words of the item's `prompt` around them (a run
    starts from the prompt, and an agent may save it whole). A text cut short, a changed word or
    figure, and another item's text are not. It compares words, never what they mean."""
    given, wanted = _words(text), _words(item.post.text)
    if given == wanted:
        return True
    return _holds(given, wanted) and _holds(_words(item.prompt), given)


def score_item(
    item: BenchItem, entries: Sequence[RunEntry]
) -> tuple[ItemOutcome, CurrentVerdict | None, list[str]]:
    """The item's outcome, its current verdict when scored, and warnings."""
    if not entries:
        return _row(item, "not_run", reason="no run in the runs directory"), None, []
    if len(entries) > 1:
        names = ", ".join(e.name for e in entries)
        return _row(item, "invalid", reason=f"{len(entries)} runs of this item: {names}"), None, []
    entry = entries[0]
    commit, warning = skill_commit(entry.path)
    warnings = [warning] if warning else []
    try:
        current = current_verdict(open_run(entry.path))
        if item.mode == "media":
            refuse_claims_mode(current.board, "the item is a picture or a video")
        elif current.board.mode != "claims":
            raise ValueError("this is a media-mode run, and the item is a text (claims mode)")
        else:
            data = read_input_text(current.board, open_run(entry.path))
            if not checks_the_items_text(item, data.decode("utf-8")):
                raise ValueError("the run checked another text than the item's")
    except (IrrError, OSError, ValueError) as err:
        reason = str(err)
        # the longer form first: a relative path is a substring of the absolute one
        for form in sorted({str(entry.path), str(entry.path.resolve())}, key=len, reverse=True):
            reason = reason.replace(form, entry.name)
        reason = _posix_after(reason, entry.name)
        row = _row(item, "invalid", run=entry.name, skill_commit=commit, reason=reason)
        return row, None, warnings
    report = current.verdict.result
    row = _row(
        item,
        outcome_of(item, report.verdict),
        verdict=report.verdict,
        confidence=report.confidence,
        deciding_gates=[str(g.tag) for g in report.deciding_gates],
        run=entry.name,
        skill_commit=commit,
        verdict_sha256=current.ref.sha256,
    )
    return row, current, warnings


# --- Scoring ---------------------------------------------------------------------------------


def _set_input(set_path: Path, set_sha: str) -> InputRef:
    try:
        rel = set_path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        rel = set_path.name
    return InputRef(path=rel, sha256=set_sha)


def parse_runs(arg: str) -> RunsSource:
    """`DIR` or `LABEL=DIR`. An argument whose part before the first `=` holds no path separator
    is read as labelled, and its label must match `LABEL_RE` (UsageError otherwise)."""
    head, sep, tail = arg.partition("=")
    if not sep or "/" in head or "\\" in head:
        return RunsSource(None, Path(arg))
    if not LABEL_RE.fullmatch(head):
        raise UsageError(
            f"--runs {arg}: the label {head!r} must be 1-40 of a-z, 0-9, '.', '_', '-', "
            "starting with a letter or digit"
        )
    if not tail:
        raise UsageError(f"--runs {arg}: no directory after the label")
    return RunsSource(head, Path(tail).expanduser())  # the shell leaves `~` after `=` as it is


def _labels(sources: Sequence[RunsSource]) -> list[str]:
    """Each source's label (`run` for the unlabelled one); UsageError for a second unlabelled
    directory or a label given twice."""
    if sum(1 for src in sources if src.label is None) > 1:
        raise UsageError("--runs: at most one directory may be given without a label")
    labels = [src.label or UNLABELLED for src in sources]
    seen: set[str] = set()
    for label in labels:
        if label in seen:
            raise UsageError(f"--runs: the label {label!r} is given twice")
        seen.add(label)
    return labels


def recorded_judgement(
    entries: Sequence[RunEntry], current: CurrentVerdict | None
) -> Judgement | None:
    """The judgement the run's board records (`strict` for a board written before the setting);
    None when no single run's board can be read."""
    if current is not None:
        board = current.board
    elif len(entries) == 1:
        try:
            board = load_board_snapshot(open_run(entries[0].path))[0].result
        except IrrError, OSError, ValueError:
            return None
    else:
        return None
    value = board.settings["judgement"].value
    return "open" if value == "open" else "strict"


@dataclass(frozen=True)
class AgentSide:
    outcome: Outcome
    reason: str | None = None
    verdict: str | None = None
    nearest: str | None = None
    new_label: bool | None = None
    confidence: str | None = None
    differs: bool | None = None


def _reported_verdict(
    data: bytes, claims_mode: bool
) -> tuple[str, AgentVerdict | ClaimsAgentVerdict | None]:
    """The sha256 of the verdict a report was made from, and its agent verdict, by the run's
    mode (the two modes' records share the schema name, not the shape)."""
    raw = parse_json_bytes(data, REPORT_FILE)
    result: ReportResult | ClaimsReportResult
    if claims_mode:
        result = Envelope[ClaimsReportResult].model_validate(raw).result
    else:
        result = Envelope[ReportResult].model_validate(raw).result
    return result.run.verdict_sha256, result.agent_verdict


def _agent_invalid(reason: str) -> AgentSide:
    return AgentSide("invalid", reason=reason)


def agent_side(item: BenchItem, path: Path, current: CurrentVerdict | None) -> AgentSide:
    """The agent's outcome of an open run: by the nearest value of the verdict in
    `report/report.json`, which counts only as the file `report.py` last recorded (its latest
    ledger line, the same bytes) and made from the current verdict; else `invalid` with the
    reason. It reads the record; it does not check the agent's reasons."""
    if current is None:
        return _agent_invalid("the rules' verdict is not current, so the report cannot be checked")
    try:
        run = open_run(path)
        target = run.path / REPORT_FILE
        if not target.is_file():
            return _agent_invalid(f"{REPORT_FILE} is missing")
        data = target.read_bytes()
        record = outputs.latest_records(run).get(REPORT_FILE)
    except (IrrError, OSError, ValueError) as err:
        return _agent_invalid(f"{REPORT_FILE} cannot be read ({type(err).__name__})")
    recorded = (outputs.sha256_bytes(data), REPORT_SCHEMA)
    if record is None or (record.sha256, record.schema_) != recorded:
        return _agent_invalid(f"{REPORT_FILE} is not the file report.py last recorded")
    try:
        made_from, agent = _reported_verdict(data, current.board.mode == "claims")
    except (IrrError, ValidationError, ValueError) as err:
        return _agent_invalid(f"{REPORT_FILE} cannot be read ({type(err).__name__})")
    if made_from != current.ref.sha256:
        return _agent_invalid(
            f"{REPORT_FILE} was made from another verdict than the current one: run report.py again"
        )
    if agent is None:
        return _agent_invalid(f"{REPORT_FILE} records no agent verdict")
    return AgentSide(
        outcome_of(item, agent.nearest),
        verdict=agent.value,
        nearest=agent.nearest,
        new_label=agent.new_label,
        confidence=agent.confidence,
        differs=agent.differs,
    )


@dataclass(frozen=True)
class _Scored:
    label: str
    row: ItemOutcome
    row2: ItemOutcome2


def _score_source(
    label: str, runs: Path, items: dict[str, BenchItem], ids: Sequence[str]
) -> tuple[list[_Scored], list[str], datetime | None]:
    found, warnings = find_runs(runs)
    warnings += [
        f"{item}: a run of an item not in the set; ignored" for item in found if item not in items
    ]
    scored: list[_Scored] = []
    newest: datetime | None = None
    for item_id in ids:
        item = items[item_id]
        entries = found.get(item_id, [])
        row, current, more = score_item(item, entries)
        warnings += more
        if current is not None:
            stamp = current.verdict.created_at
            newest = stamp if newest is None or stamp > newest else newest
        judgement = recorded_judgement(entries, current) if entries else None
        # `open` implies one run: `recorded_judgement` reads no judgement for two runs of an item
        side = agent_side(item, entries[0].path, current) if judgement == "open" else None
        row2 = ItemOutcome2.model_validate(
            {
                **row.model_dump(),
                "label": label,
                "judgement": judgement,
                "agent_verdict": side.verdict if side else None,
                "agent_nearest": side.nearest if side else None,
                "agent_new_label": side.new_label if side else None,
                "agent_confidence": side.confidence if side else None,
                "agent_outcome": side.outcome if side else None,
                "agent_reason": side.reason if side else None,
                "differs": side.differs if side else None,
            }
        )
        scored.append(_Scored(label, row, row2))
    return scored, warnings, newest


def _agent_view(rows: Sequence[ItemOutcome2]) -> list[ItemOutcome]:
    """The open runs among `rows`, each with its agent outcome as `outcome`."""
    return [
        ItemOutcome.model_validate(
            {k: v for k, v in r.model_dump().items() if k in ItemOutcome.model_fields}
            | {"outcome": r.agent_outcome}
        )
        for r in rows
        if r.agent_outcome is not None
    ]


def _spread(rows: Sequence[ItemOutcome2], labels: Sequence[str]) -> list[SpreadRow]:
    out: list[SpreadRow] = []
    for item_id in sorted({r.id for r in rows}):
        mine = {r.label: r for r in rows if r.id == item_id}
        values: dict[str, SpreadValue] = {}
        for label in labels:
            r = mine[label]
            if r.agent_outcome is not None:
                ok = r.agent_outcome != "invalid"
                values[label] = SpreadValue(
                    value=r.agent_nearest if ok else None, source="agent" if ok else None
                )
            elif r.verdict is not None:
                values[label] = SpreadValue(value=r.verdict, source="rules")
            else:
                values[label] = SpreadValue(value=None, source=None)
        distinct = len({v.value for v in values.values() if v.value is not None})
        split = next(iter(mine.values())).split
        out.append(SpreadRow(id=item_id, split=split, values=values, distinct=distinct))
    return out


def _by_split(
    rows: Sequence[ItemOutcome2], label: str, splits: Sequence[str]
) -> tuple[dict[str, ModeTotals], dict[str, ModeMisses]]:
    """A label's totals and misses in each split, by the rules and by the agent."""
    found: dict[str, ModeTotals] = {}
    missed: dict[str, ModeMisses] = {}
    for sp in splits:
        mine = [r for r in rows if r.label == label and r.split == sp]
        agent = _agent_view(mine)
        found[sp] = ModeTotals(rules=split_totals(mine), agent=split_totals(agent))
        missed[sp] = ModeMisses(rules=misses_by_limit(mine), agent=misses_by_limit(agent))
    return found, missed


def _with_mode(row: ItemOutcome2, item: BenchItem) -> ItemOutcome3:
    sources = [{"publisher": s.publisher, "url": s.url} for s in item.sources]
    return ItemOutcome3.model_validate({**row.model_dump(), "mode": item.mode, "sources": sources})


def score_runs(
    set_path: Path,
    sources: Sequence[RunsSource],
    split: str = "all",
    cases: Path | None = None,
) -> Scored:
    """Score each source's runs against the set (items under `cases`, by default the set file's
    directory): `irr.benchmark/1` for one unlabelled source holding no open run, else
    `irr.benchmark/2`; `irr.benchmark/3` when the set lists a claims item. UsageError for a
    missing path or a bad label; SetCheckError listing the set's problems when it fails its
    check."""
    if not set_path.is_file():
        raise UsageError(f"--set {set_path}: no such file")
    if not sources:
        raise UsageError("--runs: give at least one directory")
    labels = _labels(sources)
    for src in sources:
        if not src.path.is_dir():
            raise UsageError(f"--runs {src.path}: not a directory")
    bench, set_sha, items, problems = check_set(cases or set_path.parent, set_path)
    if problems or bench is None or set_sha is None:
        raise SetCheckError("\n".join(problems) or f"{set_path}: not a set")
    splits = list(SPLITS) if split == "all" else [split]
    ids = [i for i in sorted(it.id for it in bench.items) if items[i].split in splits]
    all_scored: list[_Scored] = []
    by_label: list[tuple[str, list[str]]] = []
    newest: datetime | None = None
    for label, src in zip(labels, sources, strict=True):
        scored, more, stamp = _score_source(label, src.path, items, ids)
        all_scored += scored
        by_label.append((label, more))
        if stamp is not None:
            newest = stamp if newest is None or stamp > newest else newest
    v3 = any(items[it.id].mode == "claims" for it in bench.items)
    v1 = not v3 and len(sources) == 1 and sources[0].label is None
    v1 = v1 and all(s.row2.judgement != "open" for s in all_scored)
    warnings = [w if v1 else f"{label}: {w}" for label, more in by_label for w in more]
    created = newest or datetime.combine(bench.frozen_at, time(0), tzinfo=UTC)
    commits = sorted({s.row.skill_commit for s in all_scored if s.row.skill_commit is not None})
    params: dict[str, JsonValue] = {
        "split": split,
        "set_sha256": set_sha,
        "skill_commits": list(commits),
    }
    if v1:
        rows = [s.row for s in all_scored]
        result = BenchmarkResult(
            set=bench.set,
            frozen_at=bench.frozen_at,
            splits=splits,
            items=rows,
            totals={s: split_totals([r for r in rows if r.split == s]) for s in splits},
            misses_by_limit={s: misses_by_limit([r for r in rows if r.split == s]) for s in splits},
        )
        return Envelope[BenchmarkResult](
            schema_=SCHEMA, tool=TOOL, tool_version=irr_common.__version__, created_at=created,
            run_id=None, inputs=[_set_input(set_path, set_sha)], params=params,
            warnings=warnings, result=result,
        )  # fmt: skip
    rows2 = sorted((s.row2 for s in all_scored), key=lambda r: (r.id, labels.index(r.label)))
    tags: list[JsonValue] = list(labels)
    disagreements = [
        Disagreement(
            id=r.id,
            split=r.split,
            label=r.label,
            rules_verdict=r.verdict,
            rules_outcome=r.outcome,
            agent_verdict=r.agent_verdict,
            agent_nearest=r.agent_nearest,
            agent_outcome=r.agent_outcome,
        )
        for r in rows2
        if r.differs
        and r.agent_verdict is not None
        and r.agent_nearest is not None
        and r.agent_outcome is not None
    ]
    spread = _spread(rows2, labels) if len(labels) >= 2 else []
    if v3:
        rows3 = [_with_mode(r, items[r.id]) for r in rows2]
        modes = [m for m in MODES if any(r.mode == m for r in rows3)]
        by_mode = {
            label: {m: _by_split([r for r in rows3 if r.mode == m], label, splits) for m in modes}
            for label in labels
        }
        result3 = BenchmarkResult3(
            set=bench.set,
            frozen_at=bench.frozen_at,
            splits=splits,
            labels=labels,
            modes=modes,
            items=rows3,
            totals={lb: {m: t for m, (t, _) in got.items()} for lb, got in by_mode.items()},
            misses_by_limit={
                lb: {m: missed for m, (_, missed) in got.items()} for lb, got in by_mode.items()
            },
            disagreements=disagreements,
            spread=spread,
        )
        return Envelope[BenchmarkResult3](
            schema_=SCHEMA_V3, tool=TOOL, tool_version=irr_common.__version__, created_at=created,
            run_id=None, inputs=[_set_input(set_path, set_sha)], params={**params, "labels": tags},
            warnings=warnings, result=result3,
        )  # fmt: skip
    by_label2 = {label: _by_split(rows2, label, splits) for label in labels}
    result2 = BenchmarkResult2(
        set=bench.set,
        frozen_at=bench.frozen_at,
        splits=splits,
        labels=labels,
        items=rows2,
        totals={label: t for label, (t, _) in by_label2.items()},
        misses_by_limit={label: missed for label, (_, missed) in by_label2.items()},
        disagreements=disagreements,
        spread=spread,
    )
    return Envelope[BenchmarkResult2](
        schema_=SCHEMA_V2, tool=TOOL, tool_version=irr_common.__version__, created_at=created,
        run_id=None, inputs=[_set_input(set_path, set_sha)], params={**params, "labels": tags},
        warnings=warnings, result=result2,
    )  # fmt: skip


def score(
    set_path: Path, runs: Path, split: str = "all", cases: Path | None = None
) -> Envelope[BenchmarkResult]:
    """Score one unlabelled directory of strict runs (`irr.benchmark/1`, as before M8-05).
    UsageError when it holds an open run: use `score_runs`, which writes `irr.benchmark/2`."""
    doc = score_runs(set_path, [RunsSource(None, runs)], split, cases)
    if not isinstance(doc.result, BenchmarkResult):
        raise UsageError(f"--runs {runs}: it holds open runs; score them with score_runs")
    return doc


def dumps(doc: Scored) -> str:
    return canonical_dumps(doc.model_dump(mode="json", by_alias=True))


def _counts(t: Totals) -> str:
    return ", ".join(f"{t.counts[o]} {o}" for o in OUTCOMES)


def summary_lines(doc: Scored) -> list[str]:
    """One line per split: `benchmark: held 12 items: 7 pass, 0 pass_also, ...`; with labels or
    open runs one per label and split, the agent's counts after the rules'; with claims items one
    per label, mode and split."""
    res = doc.result
    if isinstance(res, BenchmarkResult):
        return [
            f"benchmark: {sp} {res.totals[sp].all.items} items: {_counts(res.totals[sp].all)}"
            for sp in res.splits
        ]
    parts: list[tuple[str, ModeTotals]] = []
    for label in res.labels:
        if isinstance(res, BenchmarkResult3):
            parts += [(f"{label} {mode} {sp}", res.totals[label][mode][sp])
                      for mode in res.modes for sp in res.splits]  # fmt: skip
        else:
            parts += [(f"{label} {sp}", res.totals[label][sp]) for sp in res.splits]
    lines = []
    for name, t in parts:
        line = f"benchmark: {name} {t.rules.all.items} items: rules {_counts(t.rules.all)}"
        if t.agent.all.items:
            line += f"; agent ({t.agent.all.items} open) {_counts(t.agent.all)}"
        lines.append(line)
    if res.disagreements:
        lines.append(f"disagreements: {len(res.disagreements)}")
    return lines


# --- Markdown --------------------------------------------------------------------------------

SPLIT_TITLES = {"held": "Held-out set", "dev": "Development set"}


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _pct(value: float) -> str:
    return f"{value * 100:.0f}"


def _rate(r: Rate | None) -> str:
    if r is None:
        return "-"
    return f"{r.k}/{r.n} = {_pct(r.value)} % ({_pct(r.low)}-{_pct(r.high)} %)"


def _totals_row(name: str, t: Totals) -> str:
    counts = " | ".join(str(t.counts[o]) for o in OUTCOMES)
    rates = " | ".join(_rate(r) for r in (t.decided_rate, t.pass_rate, t.wrong_rate))
    return f"| {name} | {t.items} | {counts} | {rates} |"


def render_markdown(doc: Scored) -> str:
    """The per-item, totals and misses tables of each split, as `docs/BENCHMARK.md` shows them;
    with labels or open runs, those of each label, then "Disagreements" and "Spread"; with
    claims items, one part per split and mode."""
    if isinstance(doc.result, BenchmarkResult):
        return _markdown_v1(doc.result, doc.inputs[0].sha256)
    return _markdown_labels(doc.result, doc.inputs[0].sha256)


def _markdown_v1(res: BenchmarkResult, set_sha: str) -> str:
    commits = sorted({r.skill_commit for r in res.items if r.skill_commit is not None})
    named = ", ".join(f"`{c}`" for c in commits) or "not recorded"
    out = [
        f"Set `{res.set}` (frozen {res.frozen_at.isoformat()}, sha256 "
        f"`{set_sha}`); skill commit(s): {named}."
    ]
    for split in res.splits:
        rows = [r for r in res.items if r.split == split]
        out += ["", f"### {SPLIT_TITLES[split]} (`{split}`)", ""]
        out += [
            "| Item | Kind | Expected | Also correct | Verdict | Confidence | Outcome "
            "| Deciding gates | Known limits | Fact-check |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for r in rows:
            checks = ", ".join(f"[{_cell(f.publisher)}](<{f.url}>)" for f in r.factchecks)
            out.append(
                f"| {r.id} | {r.kind} | {r.expected} | {', '.join(r.also_correct) or '-'} "
                f"| {r.verdict or '-'} | {r.confidence or '-'} | {r.outcome} "
                f"| {', '.join(r.deciding_gates) or '-'} | {', '.join(r.known_limits) or '-'} "
                f"| {checks} |"
            )
        t = res.totals[split]
        out += ["", "| Group | Items | " + " | ".join(OUTCOMES) + " | Decided | Correct | Wrong |"]
        out.append("|---" * (len(OUTCOMES) + 5) + "|")
        out.append(_totals_row("all", t.all))
        out += [_totals_row(f"kind `{k}`", kt) for k, kt in t.kinds.items()]
        out += ["", "| Known limit | Misses | Items |", "|---|---|---|"]
        groups = res.misses_by_limit[split]
        out += [f"| {lim} | {len(ids)} | {', '.join(ids)} |" for lim, ids in groups.items()]
        if not groups:
            out.append("| - | 0 | - |")
    return "\n".join(out) + "\n"


def _misses_rows(groups: dict[str, list[str]], mode: str) -> list[str]:
    rows = [f"| {mode} | {lim} | {len(ids)} | {', '.join(ids)} |" for lim, ids in groups.items()]
    return rows or [f"| {mode} | - | 0 | - |"]


def _label_part(
    label: str, rows: Sequence[ItemOutcome2], t: ModeTotals, m: ModeMisses, checked_by: str
) -> list[str]:
    """One label's tables: its items, its totals and its misses. `checked_by` heads the column
    that links where the expected verdict comes from."""
    out = ["", f"#### Label `{label}`", ""]
    out += [
        "| Item | Kind | Expected | Also correct | Judgement | Rules' verdict | Confidence "
        "| Rules | Agent's verdict | Nearest | Agent confidence | Agent | Differs "
        f"| Deciding gates | Known limits | {checked_by} |",
        "|---" * 16 + "|",
    ]
    for r in rows:
        links = [*r.factchecks, *(r.sources if isinstance(r, ItemOutcome3) else [])]
        checks = ", ".join(f"[{_cell(f.publisher)}](<{f.url}>)" for f in links)
        differs = "-" if r.differs is None else ("yes" if r.differs else "no")
        out.append(
            f"| {r.id} | {r.kind} | {r.expected} | {', '.join(r.also_correct) or '-'} "
            f"| {r.judgement or '-'} | {r.verdict or '-'} | {r.confidence or '-'} "
            f"| {r.outcome} | {r.agent_verdict or '-'} | {r.agent_nearest or '-'} "
            f"| {r.agent_confidence or '-'} | {r.agent_outcome or '-'} | {differs} "
            f"| {', '.join(r.deciding_gates) or '-'} "
            f"| {', '.join(r.known_limits) or '-'} | {checks} |"
        )
    out += [
        "",
        "| Group | Scored by | Items | " + " | ".join(OUTCOMES) + " | Decided | Correct | Wrong |",
        "|---" * (len(OUTCOMES) + 6) + "|",
    ]
    for judged, mt in (("rules", t.rules), ("agent", t.agent)):
        if judged == "agent" and not mt.all.items:
            continue
        out.append(_totals_row(f"all | {judged}", mt.all))
        out += [_totals_row(f"kind `{k}` | {judged}", kt) for k, kt in mt.kinds.items()]
    out += ["", "| Scored by | Known limit | Misses | Items |", "|---|---|---|---|"]
    out += _misses_rows(m.rules, "rules")
    if t.agent.all.items:
        out += _misses_rows(m.agent, "agent")
    return out


MODE_TITLES = {"media": "pictures and videos", "claims": "texts (claims mode)"}


def _markdown_labels(res: BenchmarkResult2 | BenchmarkResult3, set_sha: str) -> str:
    commits = sorted({r.skill_commit for r in res.items if r.skill_commit is not None})
    named = ", ".join(f"`{c}`" for c in commits) or "not recorded"
    labels = ", ".join(f"`{label}`" for label in res.labels)
    out = [
        f"Set `{res.set}` (frozen {res.frozen_at.isoformat()}, sha256 "
        f"`{set_sha}`); skill commit(s): {named}; labels: {labels}."
    ]
    for split in res.splits:
        title = f"### {SPLIT_TITLES[split]} (`{split}`)"
        if isinstance(res, BenchmarkResult3):
            for mode in res.modes:
                if not any((r.split, r.mode) == (split, mode) for r in res.items):
                    continue
                out += ["", f"{title}: {MODE_TITLES[mode]}"]
                for label in res.labels:
                    mine = [r for r in res.items
                            if (r.split, r.label, r.mode) == (split, label, mode)]  # fmt: skip
                    out += _label_part(label, mine, res.totals[label][mode][split],
                                       res.misses_by_limit[label][mode][split],
                                       "Fact-check or source")  # fmt: skip
            continue
        out += ["", title]
        for label in res.labels:
            rows = [r for r in res.items if r.split == split and r.label == label]
            out += _label_part(label, rows, res.totals[label][split],
                               res.misses_by_limit[label][split], "Fact-check")  # fmt: skip
    out += ["", "### Disagreements", ""]
    if res.disagreements:
        out += [
            "| Item | Label | Rules' verdict | Rules | Agent's verdict | Nearest | Agent |",
            "|---|---|---|---|---|---|---|",
        ]
        out += [
            f"| {d.id} | {d.label} | {d.rules_verdict or '-'} | {d.rules_outcome} "
            f"| {d.agent_verdict} | {d.agent_nearest} | {d.agent_outcome} |"
            for d in res.disagreements
        ]
    else:
        out.append("No open run's verdict differs from the rules'.")
    if len(res.labels) >= 2:
        out += ["", "### Spread", ""]
        out += [
            "| Item | " + " | ".join(f"`{label}`" for label in res.labels) + " | Distinct |",
            "|---" * (len(res.labels) + 2) + "|",
        ]
        for row in res.spread:
            cells = []
            for label in res.labels:
                v = row.values[label]
                cells.append(
                    "-"
                    if v.value is None
                    else v.value + (" (rules)" if v.source == "rules" else "")
                )
            out.append(f"| {row.id} | " + " | ".join(cells) + f" | {row.distinct} |")
    return "\n".join(out) + "\n"


# --- CLI -------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="score_benchmark.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--set", type=Path, required=True, help="the set file (bench-set.json)")
    parser.add_argument(
        "--runs",
        action="append",
        required=True,
        metavar="[LABEL=]DIR",
        help="a directory of runs, optionally labelled with the agent (and model) that made them; "
        "repeatable, at most one without a label",
    )
    parser.add_argument("--split", choices=("held", "dev", "all"), default="all")
    parser.add_argument("--cases", type=Path, help="the items' directory (default: the set's)")
    parser.add_argument("--out", type=Path, help="write the irr.benchmark/1 (or /2, /3) JSON here")
    parser.add_argument("--markdown", type=Path, help="write the Markdown tables here")
    args = parser.parse_args(argv)
    try:
        sources = [parse_runs(arg) for arg in args.runs]
        doc = score_runs(args.set, sources, args.split, args.cases)
    except UsageError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    except SetCheckError as err:
        for line in str(err).splitlines():
            print(f"error: {line}", file=sys.stderr)
        print("the set fails its check (bench_case.py check)", file=sys.stderr)
        return 1
    lines = summary_lines(doc) + doc.warnings[:10]
    for path, text in ((args.out, dumps(doc)), (args.markdown, render_markdown(doc))):
        if path is not None:
            try:
                atomic_write_text(path, text)
            except OSError as err:
                print(f"error: cannot write {path}: {err.strerror or err}", file=sys.stderr)
                return 2
            lines.append(f"-> {path.as_posix()}")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
