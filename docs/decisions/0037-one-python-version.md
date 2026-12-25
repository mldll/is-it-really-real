# 0037. One Python version, 3.14, for running and testing

- Status: accepted
- Date: 2026-12-19
- Task: M9-03 (implementation); M9-02 (the measurement of the Windows suite)
- Decided by the maintainer on 2026-12-18 (option C below); the Windows test command on 2026-12-19, from the
  M9-02 measurement
- Amends: [ADR-0024](0024-ci-modes-and-local-gate.md) decision 8 (the release checks run Linux and native Windows
  on Python 3.14 alone); [ADR-0006](0006-windows-runtime-support.md) (the Windows suite runs on one version)
- Note, 2026-12-25 (M10-06, decided by the maintainer on 2026-12-24): the one-process figure below, 3479 s, was
  measured in the release checks before M9-02 (M8-98), a few commits earlier. The one-process run of M9-02 itself was
  stopped at 53 %. So "on one commit" and "with the same results" (Context, and the last alternative) are not shown for
  the whole suite. The decision stands; the text below is as it was accepted.

## Context

Every script's PEP 723 header and `pyproject.toml` say `requires-python = ">=3.11"`. The release checks of
ADR-0024 decision 8 run the full suite on Linux and on native Windows with Python 3.11 and 3.14, the oldest and the
newest supported version. On the maintainer's machine the two Windows suites took about two hours of each release's
checks.

The second Windows version found three defects, all in M5 and M6: a test that failed on 3.11 only, a settings
nesting failure on 3.11 only, and a `\\?\` path handled differently on 3.14 only. None has been found since.

Linux was never pinned: `uv` took the newest Python it could get (3.15 in the cloud container), so the Linux suite
did not run on a version the Windows checks covered.

M9-02 measured the Windows suite on Python 3.14 on the maintainer's machine, on one commit: in one process it took
3479 s, with `pytest -n auto` (12 workers) 589 s, with the same results. The longest single test takes about 134 s,
so more workers cannot shorten the run much further.

## Decision

1. **The skill runs on Python 3.14 alone.** Every script's PEP 723 header and `pyproject.toml` say
   `requires-python = "==3.14.*"`; `scripts/dev/check_inline_deps.py` refuses any other string. `uv run` then uses
   3.14 on every machine and downloads it where it is not installed. `doctor.py` reports any other version.
2. **It is tested on Python 3.14 alone**, on Linux and on native Windows. On Linux the pin selects 3.14 with no
   version flag. On Windows the suite runs with `uv run --frozen pytest -q -n auto`, in the `windows` workflow and
   in the release checks.
3. **Moving to a newer version is a deliberate change**, made when the maintainer chooses: the headers,
   `pyproject.toml`, the tool settings (mypy, ruff), the checks and this ADR change together.

## Consequences

- What users run is what the checks ran, on every system; nothing about version support needs saying beyond
  "Python 3.14".
- The release checks run one Windows suite instead of two, in about a sixth of the time of one suite in one process.
- The first run after the update may download Python 3.14 through `uv`; the first run already needs the network for
  the scripts' dependencies.
- The code may use 3.14 syntax (the formatter writes `except A, B:` without parentheses, PEP 758), so a
  script run with an older Python outside `uv run` stops with a `SyntaxError`; with a newer one,
  `doctor.py` reports the version.
- Windows-only defects of other Python versions are no longer looked for. Workarounds for behaviour that still
  occurs on 3.14 stay (for example the stdout encoding of ADR-0006, which changes only in 3.15).

## Alternatives considered

- **A: keep `>=3.11` and test 3.14 alone.** The shortest change, but users on 3.11 to 3.13 and on 3.15 would run
  versions no check covers.
- **B: `>=3.14`.** Users with 3.15 or newer installed would run an untested version, and Linux would stay unpinned.
- **Keep both Windows versions:** about two hours of each release's checks for one maintainer, for a second version
  that found no defect since M6.
- **The Windows suite in one process:** the same results as `-n auto` in about six times the time (M9-02).
