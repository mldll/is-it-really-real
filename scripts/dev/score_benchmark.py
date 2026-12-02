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

Output: `irr.benchmark/1` JSON (`--out`, an envelope per `docs/SCRIPT-CONTRACT.md` with no run
ID; its `created_at` is the newest scored verdict's, or the set's `frozen_at`, so equal inputs
give equal bytes) and the Markdown tables of `docs/BENCHMARK.md` (`--markdown`). Development
tooling: it imports from the skill folder, makes no network call and never starts an agent.

Exit codes: 0 scored; 1 the set fails its check; 2 usage (a missing set file or runs directory,
an output file that cannot be written).

Example:
    uv run scripts/dev/score_benchmark.py --set cases/bench-set.json --runs ~/bench-runs \\
        --split held --out bench.json --markdown bench.md
"""

import argparse
import math
import re
import sys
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
    ITEM_ID_RE,
    KINDS,
    SPLITS,
    BenchItem,
    UsageError,
    check_set,
)
from irr_common.board_store import BOARD_FILE  # noqa: E402 - after the sys.path setup
from irr_common.cli import IrrError  # noqa: E402 - after the sys.path setup
from irr_common.envelope import (  # noqa: E402 - after the sys.path setup
    RUN_ID_RE,
    Envelope,
    InputRef,
    parse_json_bytes,
)
from irr_common.jsonio import atomic_write_text, canonical_dumps  # noqa: E402 - after the sys.path setup
from irr_common.report_inputs import CurrentVerdict, current_verdict  # noqa: E402 - after the sys.path setup
from irr_common.rundir import RunDir  # noqa: E402 - after the sys.path setup
from pydantic import BaseModel, ConfigDict  # noqa: E402 - after the sys.path setup

SCHEMA = "irr.benchmark/1"
TOOL = "score_benchmark"
ITEM_TXT = "item.txt"
COMMIT_TXT = "skill-commit.txt"
COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
Z95 = 1.959963984540054  # the 97.5th percentile of the standard normal distribution
DIGITS = 4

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
    kinds = sorted({o.kind for o in outcomes}, key=KINDS.index)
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


def score(
    set_path: Path, runs: Path, split: str = "all", cases: Path | None = None
) -> Envelope[BenchmarkResult]:
    """Score the runs in `runs` against the set at `set_path` (items under `cases`, by default
    the set file's directory). UsageError for a missing path; SetCheckError listing the set's
    problems when it fails its check."""
    if not set_path.is_file():
        raise UsageError(f"--set {set_path}: no such file")
    if not runs.is_dir():
        raise UsageError(f"--runs {runs}: not a directory")
    bench, set_sha, items, problems = check_set(cases or set_path.parent, set_path)
    if problems or bench is None or set_sha is None:
        raise SetCheckError("\n".join(problems) or f"{set_path}: not a set")
    splits = list(SPLITS) if split == "all" else [split]
    found, warnings = find_runs(runs)
    listed = {i.id for i in bench.items}
    warnings += [
        f"{item}: a run of an item not in the set; ignored" for item in found if item not in listed
    ]
    rows: list[ItemOutcome] = []
    newest: datetime | None = None
    for item_id in sorted(listed):
        item = items[item_id]
        if item.split not in splits:
            continue
        row, current, more = score_item(item, found.get(item_id, []))
        rows.append(row)
        warnings += more
        if current is not None:
            stamp = current.verdict.created_at
            newest = stamp if newest is None or stamp > newest else newest
    result = BenchmarkResult(
        set=bench.set,
        frozen_at=bench.frozen_at,
        splits=splits,
        items=rows,
        totals={s: split_totals([r for r in rows if r.split == s]) for s in splits},
        misses_by_limit={s: misses_by_limit([r for r in rows if r.split == s]) for s in splits},
    )
    commits = sorted({r.skill_commit for r in rows if r.skill_commit is not None})
    return Envelope[BenchmarkResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=newest or datetime.combine(bench.frozen_at, time(0), tzinfo=UTC),
        run_id=None,
        inputs=[_set_input(set_path, set_sha)],
        params={"split": split, "set_sha256": set_sha, "skill_commits": list(commits)},
        warnings=warnings,
        result=result,
    )


def dumps(doc: Envelope[BenchmarkResult]) -> str:
    return canonical_dumps(doc.model_dump(mode="json", by_alias=True))


def summary_lines(doc: Envelope[BenchmarkResult]) -> list[str]:
    """One line per split: `benchmark: held 12 items: 7 pass, 0 pass_also, ...`."""
    lines = []
    for split in doc.result.splits:
        t = doc.result.totals[split].all
        counts = ", ".join(f"{t.counts[o]} {o}" for o in OUTCOMES)
        lines.append(f"benchmark: {split} {t.items} items: {counts}")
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


def render_markdown(doc: Envelope[BenchmarkResult]) -> str:
    """The per-item, totals and misses tables of each split, as `docs/BENCHMARK.md` shows them."""
    res = doc.result
    commits = sorted({r.skill_commit for r in res.items if r.skill_commit is not None})
    named = ", ".join(f"`{c}`" for c in commits) or "not recorded"
    out = [
        f"Set `{res.set}` (frozen {res.frozen_at.isoformat()}, sha256 "
        f"`{doc.inputs[0].sha256}`); skill commit(s): {named}."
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


# --- CLI -------------------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="score_benchmark.py",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--set", type=Path, required=True, help="the set file (bench-set.json)")
    parser.add_argument("--runs", type=Path, required=True, help="the directory of runs")
    parser.add_argument("--split", choices=("held", "dev", "all"), default="all")
    parser.add_argument("--cases", type=Path, help="the items' directory (default: the set's)")
    parser.add_argument("--out", type=Path, help="write the irr.benchmark/1 JSON here")
    parser.add_argument("--markdown", type=Path, help="write the Markdown tables here")
    args = parser.parse_args(argv)
    try:
        doc = score(args.set, args.runs, args.split, args.cases)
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
