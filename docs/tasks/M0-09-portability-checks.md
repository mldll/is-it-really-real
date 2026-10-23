# M0-09: Portability rules and static checks

- Status: ready
- Tags: none
- Depends on: M0-08
- Read first: `docs/decisions/0006-windows-runtime-support.md`, `docs/SCRIPT-CONTRACT.md`,
  `scripts/dev/verify.sh`, `pyproject.toml`, `skills/is-it-really-real/scripts/irr_common/cli.py`,
  `docs/validation/README.md`

## Goal

Windows portability is checked on every `verify.sh` run on Linux, written down as a contract rule,
and protected against line-ending changes on Windows checkouts. The one runtime fix that can be
proven on Linux (UTF-8 output on pipes) lands here, so the Windows CI job (M0-10) starts from a
known baseline.

## Deliverables

1. `scripts/dev/verify.sh`: new step `mypy (strict, platform win32)` after the existing mypy step:
   `uv run --frozen mypy --platform win32 --cache-dir .mypy_cache/win32`.
2. `tests/test_irr_common_rundir.py`: replace `os.geteuid()` with a portable check (for example
   `getattr(os, "geteuid", None)` with a `sys.platform` branch) so mypy win32 passes.
3. `pyproject.toml`, `[tool.ruff.lint]`: `preview = true`, `explicit-preview-rules = true`, add
   `"PLW1514"` to `select`.
4. `.gitattributes`:
   ```
   * text=auto eol=lf
   *.body binary
   *.jpg binary
   *.jpeg binary
   *.png binary
   *.webp binary
   *.gif binary
   *.mp4 binary
   *.mov binary
   ```
5. `skills/is-it-really-real/scripts/irr_common/cli.py`: `run_main` reconfigures `sys.stdout` and
   `sys.stderr` to UTF-8 (`errors="replace"`) before calling the script's main, when the stream
   supports `reconfigure` and is not already UTF-8.
6. `docs/SCRIPT-CONTRACT.md`: new section `11. Portability` (text below).
7. `docs/validation/README.md`: rule that runbooks from M2-08 on include a run in Claude Code on
   native Windows and one in a Linux product (Cowork or a cloud session), with a `Platform`
   column in the results table template.
8. `docs/TESTING.md` and `docs/DEV-SETUP.md`: one paragraph each pointing to ADR-0006 (mypy win32
   step; Windows is a runtime target, development stays Linux/WSL2).

Section 11 text (to adapt, not weaken):

> Scripts run on Linux, macOS and native Windows (ADR-0006).
> - Paths: `pathlib` only; paths stored in outputs are relative and use `/` (`as_posix()`).
> - Text files: always pass `encoding="utf-8"`; write `\n` newlines (`irr_common.jsonio`).
> - Subprocesses: argument lists from `shutil.which`; never rely on a shell, shebang or `.sh`.
> - No POSIX-only API (`os.killpg`, `signal.SIGKILL`, `os.geteuid`, `fcntl`, ...) without a
>   `sys.platform == "win32"` branch, and a test for each branch.
> - Correctness must not depend on permission bits or on symlinks alone: on Windows, read-only
>   files cannot be replaced or deleted, and directory junctions behave like symlinks.
> - Checked by `mypy --platform win32` and ruff `PLW1514` in `verify.sh` and by the Windows CI job.

## Interface

`irr_common.cli.run_main` keeps its signature. New private helper
`_ensure_utf8(stream: TextIO) -> None` (name may differ; record it under Decisions).

## Acceptance criteria

1. `verify.sh` contains the win32 mypy step and it passes; reintroducing `os.geteuid()` in a test
   makes it fail (checked once by hand; record the observed error under Decisions).
2. `ruff check` reports `PLW1514` for an `open()` / `read_text()` without `encoding`: a test runs
   ruff on a temporary file and asserts the rule fires.
3. `.gitattributes` exists with the lines above; a test asserts `git check-attr text eol` gives
   `eol: lf` for `scripts/dev/verify.sh` and `binary` (`text: unset`) for a `*.body` path
   (skipped when git is not available).
4. A script run through `run_main` with stdout wrapped as a cp1252 `TextIOWrapper` prints a
   summary containing `"Ж"` without error, and the bytes written are UTF-8.
5. With stdout already UTF-8, or a stream without `reconfigure` (for example `io.StringIO`),
   `run_main` leaves it unchanged.
6. `docs/SCRIPT-CONTRACT.md` section 11 and the `docs/validation/README.md` rule exist (reviewed,
   not tested).
7. `verify.sh` passes.

## Out of scope

The Windows CI job and fixes found by it (M0-10). Doctor hints (M0-11). Enabling ruff preview
rules other than `PLW1514`.

## Decisions

## Outcome

## Follow-ups
