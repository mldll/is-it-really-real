"""Benchmark items and the frozen set: their models and their check (task M7-01, ADR-0033).

A benchmark item is `cases/bench-<split>-<NNNN>/case.json` (split `held` or `dev`): the
circulating media by URL and SHA-256, the public post, the prompt a run starts from, the
fact-checks and the verdict their rating gives (`cases/README.md`, "Benchmark items"). No media,
page or recording is stored with an item. `cases/bench-set.json` freezes the set: each item's ID
with the SHA-256 of its `case.json` bytes, so an item is never edited after its run.

`check` validates every `cases/bench-*` directory (a valid `case.json` whose `id` is the
directory's name, and no file but `case.json` and an optional `README.md`) and, when a set file
exists, that every listed item exists with the listed hash. A valid item says that its fields
are well formed, not that its expected verdict is right: that comes from the fact-check.

Exit codes: 0 every item and the set are valid (also with no set file yet when `--set` is not
given); 1 a check failed (an invalid item, a file that is not allowed, a hash or item that
differs from the set); 2 usage (a `--set` or `--cases` path that does not exist).

Example:
    uv run python scripts/dev/bench_case.py check
    uv run python scripts/dev/bench_case.py check --set cases/bench-set.json
"""

import argparse
import hashlib
import re
import sys
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

__all__ = [
    "ITEM_ID_RE",
    "KINDS",
    "KNOWN_LIMITS",
    "SPLITS",
    "BenchItem",
    "BenchSet",
    "UsageError",
    "check_set",
    "load_item",
    "load_set",
]

ROOT = Path(__file__).resolve().parents[2]
CASES_DIR = ROOT / "cases"
SET_NAME = "bench-set.json"
ITEM_FILE = "case.json"
ALLOWED_FILES = frozenset({ITEM_FILE, "README.md"})
ITEM_ID_RE = r"^bench-(held|dev)-[0-9]{4}$"
EDITED_HINT = "an item is never edited after its run; add a new item"

Split = Literal["held", "dev"]
Kind = Literal["out_of_context", "ai_generated", "edited", "video", "genuine"]
DecidedVerdict = Literal["AUTHENTIC", "OUT_OF_CONTEXT", "MANIPULATED", "AI_GENERATED"]
# Declared before a run, never after (ADR-0033 section 2). A miss is grouped under each limit
# its item declares, so a known gap is measured rather than hidden.
KnownLimit = Literal[
    "video-no-clean-frame",  # the reviews show only annotated screenshots or collages (B-258)
    "review-refuses-fetch",  # the review page refuses automated fetching
    "rendition-mismatch",  # the circulating file is another rendition than the review's
    "colour-shifted-original",  # the earlier original has shifted colours (B-240)
    "no-earlier-copy-online",  # no earlier copy of the file is known to be online
    "review-in-other-language",  # the review is in another language than the post
]
KNOWN_LIMITS: tuple[str, ...] = get_args(KnownLimit)
SPLITS: tuple[str, ...] = get_args(Split)
KINDS: tuple[str, ...] = get_args(Kind)

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
Text = Annotated[str, StringConstraints(min_length=1, max_length=20_000)]
Url = Annotated[str, StringConstraints(pattern=r"^https?://[^\s]+$", max_length=2048)]
# An account handle (`@name`) in a post's text or the prompt: replaced by `[account]`
# (`cases/README.md`, "Rules"). An e-mail address is refused the same way.
HANDLE_RE = re.compile(r"@[A-Za-z0-9_]")


def _no_handle(value: str) -> str:
    if HANDLE_RE.search(value):
        raise ValueError("holds an account handle (@...): replace it with [account]")
    return value


PublicText = Annotated[Text, AfterValidator(_no_handle)]


def _unique(values: list[str]) -> list[str]:
    if len(set(values)) != len(values):
        raise ValueError("values must be unique")
    return values


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class BenchMedia(_Model):
    """The circulating file as the fact-check links it; never stored with the item."""

    url: Url
    sha256: Sha256
    license: Text
    type: Literal["image", "video"]


class BenchPost(_Model):
    """The public post: its text verbatim, account handles and private names as `[account]`."""

    platform: Text
    date: date
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")]
    region: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    text: PublicText


class BenchFactcheck(_Model):
    url: Url
    publisher: Text
    published: date
    rating: Text  # as the review shows it


class BenchExpected(_Model):
    """The verdict the fact-check's rating gives (ADR-0033 section 2), never the skill's own
    result. `also_correct` lists other decided verdicts the review supports."""

    verdict: DecidedVerdict
    also_correct: Annotated[list[DecidedVerdict], AfterValidator(_unique)]
    rationale: Text

    @model_validator(mode="after")
    def _not_also(self) -> "BenchExpected":
        if self.verdict in self.also_correct:
            raise ValueError("also_correct must not hold the expected verdict")
        return self


class BenchItem(_Model):
    """One benchmark item (`cases/bench-<split>-<NNNN>/case.json`). Every field is required."""

    id: Annotated[str, StringConstraints(pattern=ITEM_ID_RE)]
    split: Split
    kind: Kind
    media: Annotated[list[BenchMedia], Field(min_length=1)]
    post: BenchPost
    prompt: PublicText
    factchecks: Annotated[list[BenchFactcheck], Field(min_length=1)]
    expected: BenchExpected
    known_limits: Annotated[list[KnownLimit], AfterValidator(_unique)]
    notes: str

    @model_validator(mode="after")
    def _consistent(self) -> "BenchItem":
        if self.id.split("-")[1] != self.split:
            raise ValueError(f"id {self.id} does not name split {self.split}")
        if self.kind == "video" and not any(m.type == "video" for m in self.media):
            raise ValueError("an item of kind video needs a media entry of type video")
        return self


class BenchSetItem(_Model):
    id: Annotated[str, StringConstraints(pattern=ITEM_ID_RE)]
    sha256: Sha256  # of the item's case.json bytes


class BenchSet(_Model):
    """`cases/bench-set.json`: the frozen set, committed in one PR before any run."""

    set: Annotated[str, StringConstraints(pattern=r"^v[0-9]+$")]
    frozen_at: date
    items: Annotated[list[BenchSetItem], Field(min_length=1)]

    @model_validator(mode="after")
    def _unique_ids(self) -> "BenchSet":
        _unique([i.id for i in self.items])
        return self


class UsageError(Exception):
    """A path given on the command line does not exist (exit 2)."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_item(case_dir: Path) -> BenchItem:
    """The item of `case_dir`; ValueError naming the file when it is invalid."""
    path = case_dir / ITEM_FILE
    shown = path.as_posix()  # the same message on every platform
    try:
        item = BenchItem.model_validate_json(path.read_bytes())
    except OSError as err:
        raise ValueError(f"{shown}: cannot be read ({err.strerror or err})") from err
    except ValidationError as err:
        raise ValueError(f"{shown}: {err}") from err
    if item.id != case_dir.name:
        raise ValueError(f"{shown}: id {item.id} differs from the directory name")
    return item


def load_set(path: Path) -> tuple[BenchSet, str]:
    """The set file and the SHA-256 of its bytes; ValueError when it is invalid."""
    shown = path.as_posix()  # the same message on every platform
    try:
        data = path.read_bytes()
        return BenchSet.model_validate_json(data), sha256_bytes(data)
    except OSError as err:
        raise ValueError(f"{shown}: cannot be read ({err.strerror or err})") from err
    except ValidationError as err:
        raise ValueError(f"{shown}: {err}") from err


def item_dirs(cases: Path) -> list[Path]:
    return sorted(p for p in cases.glob("bench-*") if p.is_dir())


def check_items(cases: Path) -> tuple[dict[str, BenchItem], list[str]]:
    """Every valid item under `cases` by ID, and one problem per invalid item or stray file."""
    items: dict[str, BenchItem] = {}
    problems: list[str] = []
    for case_dir in item_dirs(cases):
        if not re.fullmatch(ITEM_ID_RE, case_dir.name):
            problems.append(f"{case_dir.name}: not an item directory name (bench-<split>-<NNNN>)")
            continue
        for entry in sorted(case_dir.iterdir()):
            if entry.name not in ALLOWED_FILES or not entry.is_file() or entry.is_symlink():
                problems.append(
                    f"{case_dir.name}/{entry.name}: not allowed in a benchmark item (only "
                    f"{ITEM_FILE} and README.md; no media, page or recording is ever stored)"
                )
        try:
            items[case_dir.name] = load_item(case_dir)
        except ValueError as err:
            problems.append(str(err))
    return items, problems


def check_set(
    cases: Path, set_path: Path | None
) -> tuple[BenchSet | None, str | None, dict[str, BenchItem], list[str]]:
    """The set (None when `set_path` is None or does not exist), its SHA-256, the valid items
    and every problem: the items' own, then each listed item that is missing, invalid or whose
    `case.json` bytes differ from the listed hash."""
    items, problems = check_items(cases)
    if set_path is None or not set_path.is_file():
        return None, None, items, problems
    try:
        bench, set_sha = load_set(set_path)
    except ValueError as err:
        return None, None, items, [*problems, str(err)]
    for listed in bench.items:
        path = cases / listed.id / ITEM_FILE
        if not path.is_file():
            problems.append(
                f"{listed.id}: listed in the set but {listed.id}/{ITEM_FILE} is missing"
            )
        elif sha256_bytes(path.read_bytes()) != listed.sha256:
            problems.append(f"{listed.id}: {ITEM_FILE} differs from the set's hash ({EDITED_HINT})")
    return bench, set_sha, items, problems


def run_check(cases: Path, set_path: Path | None, *, set_required: bool) -> int:
    if not cases.is_dir():
        raise UsageError(f"--cases {cases}: not a directory")
    if set_required and set_path is not None and not set_path.is_file():
        raise UsageError(f"--set {set_path}: no such file")
    bench, _, items, problems = check_set(cases, set_path)
    for problem in problems:
        print(f"error: {problem}", file=sys.stderr)
    listed = {i.id for i in bench.items} if bench is not None else set()
    unlisted = sorted(set(items) - listed) if bench is not None else []
    if bench is None:
        print(f"bench_case: {len(items)} item(s), no set file yet")
    else:
        print(f"bench_case: {len(items)} item(s), set {bench.set} lists {len(bench.items)}")
    if unlisted:
        print(f"note: not in the set: {', '.join(unlisted)}")
    print("ok" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bench_case.py", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="validate every benchmark item and the set's hashes")
    check.add_argument(
        "--set", type=Path, help=f"the set file (default: <cases>/{SET_NAME}, if it exists)"
    )
    check.add_argument("--cases", type=Path, default=CASES_DIR, help="the cases directory")
    args = parser.parse_args(argv)
    set_path = args.set if args.set is not None else args.cases / SET_NAME
    try:
        return run_check(args.cases, set_path, set_required=args.set is not None)
    except UsageError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
