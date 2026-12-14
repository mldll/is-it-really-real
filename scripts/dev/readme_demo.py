"""Regenerate the README demo from the synthetic case `e2e-0001`, offline (task M7-02).

Replays `cases/e2e-0001` from its committed recordings exactly as `run_case.py` does (the same
commands, in the same order, every script in this process with `IRR_OFFLINE=1` and the case's
`recorded/` as HTTP fixtures) and writes two files for `README.md`:

- `e2e-0001-transcript.txt`: every command as a person would type it after installing the skill
  (`uv run ${CLAUDE_SKILL_DIR}/scripts/<name>.py ...`) followed by the summary it printed, then
  `report/answer.md`. The temporary folders are replaced by `irr-runs/<run-id>` (the run),
  `no_meta.jpg` (the subject) and `cases/e2e-0001` (the case), so the file does not change
  between runs on one machine;
- `e2e-0001-evidence.jpg`: the run's `report/evidence.jpg`, drawn by `evidence.py`.

The verdict is printed as `board.py verdict` prints it for a person (`run_case.py` asks for
`--json` to check it). The replay fails (exit 1) when the case no longer reaches its expected
verdict or a request has no recording, so a stale demo is never written.

The transcript shows what this build prints on these synthetic recordings; it does not show what
the skill finds on the live web, and the case's subject is a generated picture, not a photo of a
flood. JPEG encoders differ between platforms, so the image is byte-stable on one platform only.

Exit codes: 0 both files written; 1 the replay failed (a command failed, an offline miss, or
another verdict than the case expects); 2 the case cannot be replayed offline.

Example:
    uv run python scripts/dev/readme_demo.py
    uv run python scripts/dev/readme_demo.py --out /tmp/demo
"""

import argparse
import json
import re
import shlex
import shutil
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_case  # noqa: E402

CASE_DIR = ROOT / "cases" / "e2e-0001"
DEFAULT_OUT = ROOT / "docs" / "assets" / "readme"
TRANSCRIPT = "e2e-0001-transcript.txt"
IMAGE = "e2e-0001-evidence.jpg"
RUN_SHOWN = f"irr-runs/{run_case.RUN_ID}"
SCRIPT_PREFIX = "uv run ${CLAUDE_SKILL_DIR}/scripts/"
HEADER = (
    "# The synthetic case cases/e2e-0001, replayed offline from its committed recordings.\n"
    "# The subject is a generated test picture and every page lives on an RFC 2606 domain\n"
    "# (example.org, example.net). Regenerate: uv run python scripts/dev/readme_demo.py\n"
)


class DemoError(Exception):
    """The replay failed: a command, an offline miss, or another outcome than expected."""


@dataclass(frozen=True)
class Demo:
    transcript: str
    image: bytes


VALUE_OPTION_ORDER = ("start", "end", "lat", "lon", "radius_m", "name")


def value_options(value: dict[str, object]) -> list[str]:
    """A claim value as `board.py claim add` options, as a person types it (M7-07: no JSON)."""
    unknown = sorted(set(value) - set(VALUE_OPTION_ORDER))
    if unknown:
        raise ValueError(f"claim value keys without an option: {unknown}")
    return [
        part
        for key in VALUE_OPTION_ORDER
        if key in value
        for part in ("--" + key.replace("_", "-"), str(value[key]))
    ]


def _shown(argv: list[str], replace: Callable[[str], str]) -> str:
    """The command line a person would type: the script through the skill folder."""
    script, *args = argv
    return "$ " + SCRIPT_PREFIX + shlex.join([script, *(replace(a) for a in args)])


def replay(case_dir: Path = CASE_DIR) -> Demo:
    """Replay the case's main scenario and return the transcript and the evidence image.

    Raises `run_case.CaseError` for a case that cannot be replayed offline and `DemoError`
    when the replay does not reach the case's expected outcome."""
    case = run_case.load_case(case_dir)
    scenario = run_case.scenarios(case)[0]
    if scenario.expected.image is None:
        raise run_case.CaseError(f"{case_dir}: the case draws no evidence image")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        subject = run_case.subject_file(case, work / "media")
        run = work / "main" / run_case.RUN_ID
        values = {"run": str(run), "case": str(case_dir), "recorded": str(case_dir / "recorded")}
        shown = [(run, RUN_SHOWN), (subject, subject.name), (case_dir, f"cases/{case_dir.name}")]
        # Each path as given and as the scripts print it (with `/`, on Windows also resolved),
        # longest first, so a transcript made on Windows equals one made elsewhere.
        forms = {
            form: short
            for path, short in shown
            for form in (str(path), path.as_posix(), path.resolve().as_posix())
        }
        pairs = sorted(forms.items(), key=lambda pair: len(pair[0]), reverse=True)

        # A path joined below a shortened one keeps Windows' `\` (`cases/e2e-0001\report-draft.md`).
        below = re.compile(
            "(?:" + "|".join(re.escape(short) for _, short in shown) + r")(?:\\[^\s'\"\\]+)+"
        )

        def replace(text: str) -> str:
            for long, short in pairs:
                text = text.replace(long, short)
            return below.sub(lambda m: m.group(0).replace("\\", "/"), text)

        blocks: list[str] = [HEADER]

        def step(argv: list[str]) -> str:
            out = run_case.call(argv)
            blocks.append(_shown(argv, replace) + "\n" + replace(out))
            return out

        with run_case.offline_env(case_dir / "recorded"), run_case.record_misses() as misses:
            try:
                step(["board.py", "init", "--run", str(run), "--subject", str(subject),
                      "--context", case.claimed_context,
                      "--report", case.settings.report,
                      "--judgement", case.settings.judgement])  # fmt: skip
                for claim in scenario.claims:
                    argv = ["board.py", "claim", "add", "--run", str(run), "--kind", claim.kind,
                            "--text", claim.text]  # fmt: skip
                    if claim.value is not None:
                        argv += value_options(claim.value)
                    step(argv)
                for placed in case.files:
                    target = run / placed.to
                    source = case_dir / "recorded" / placed.source
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                    blocks.append(
                        f"$ mkdir -p {replace(target.parent.as_posix())}\n"
                        f"$ cp {replace(source.as_posix())} {replace(target.as_posix())}\n"
                    )
                for command in case.pipeline:
                    step([part.format_map(values) for part in command])
                for item in scenario.evidence:
                    step(run_case.evidence_argv(run, item))
                step(["board.py", "check", "--run", str(run)])
                step(["board.py", "verdict", "--run", str(run)])
                verdict = json.loads(
                    run_case.call(["board.py", "verdict", "--run", str(run), "--json"])
                )["result"]
                step(["evidence.py", "--run", str(run)])
                step(run_case.report_argv(case, case_dir, run))
            except run_case.CommandFailedError as err:
                raise DemoError(f"command failed: {err}") from err
        if misses:
            raise DemoError(f"no recording for {misses[0]} ({len(misses)} misses)")
        problem = run_case.check(run, scenario, verdict)
        if problem is not None:
            raise DemoError(problem)
        answer = (run / "report" / "answer.md").read_text(encoding="utf-8")
        blocks.append(f"$ cat {RUN_SHOWN}/report/answer.md\n{replace(answer)}")
        transcript = "\n".join(b if b.endswith("\n") else b + "\n" for b in blocks)
        return Demo(transcript, (run / scenario.expected.image).read_bytes())


def write(demo: Demo, out: Path) -> tuple[Path, Path]:
    """Write the transcript and the image into `out`; their paths."""
    out.mkdir(parents=True, exist_ok=True)
    transcript, image = out / TRANSCRIPT, out / IMAGE
    transcript.write_text(demo.transcript, encoding="utf-8", newline="\n")
    image.write_bytes(demo.image)
    return transcript, image


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="readme_demo.py", description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--out", type=Path, default=DEFAULT_OUT, help=f"output folder (default {DEFAULT_OUT})"
    )
    args = parser.parse_args(argv)
    try:
        demo = replay()
    except run_case.CaseError as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    except DemoError as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    for path in write(demo, args.out):
        print(f"-> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
