# M6-13: Windows and portability fixes from M6-05

- Status: ready
- Tags: none
- Depends on: M6-11
- Read first: `docs/dev/tasks/M6-11-decisions-from-m6-05.md` (G1, G28); `scripts/board.py`,
  `scripts/irr_common/jsonpointer.py`, `scripts/irr_common/board_evidence.py`; `scripts/irr_common/settings.py`;
  `tests/test_settings.py`

## Goal

Two defects M6-05 met on Windows. (G1) In 15 of 16 runs the first `board.py evidence add --pointer /result/...` was
refused (exit 2): Git Bash rewrote the argument to `C:/Program Files/Git/result/...`, and every agent had to retry
with `MSYS_NO_PATHCONV=1`. (G28) The Windows release check on Python 3.11 failed two tests: 3.11's `tomllib` parses
4000 nested dotted keys without `RecursionError`, and `settings.py` detects a too-deep file only through that error.

## Deliverables

- `board.py` (`evidence add`, and every other command taking `--pointer`): a pointer that is not a JSON pointer but
  ends in a Git-for-Windows rewrite of one (`<drive>:/.../Git/<rest>` where `/<rest>` is a valid pointer into the
  cited file, recognised by the install prefix that MSYS prepends) is read as `/<rest>`, and the command prints a
  note naming the rewrite. Anything else stays refused as now.
- `SKILL.md`: one line in the evidence step: on Windows Git Bash, prefix `board.py` calls with `MSYS_NO_PATHCONV=1`;
  the board also reads the rewritten form and says so.
- `irr_common/settings.py`: an explicit nesting-depth check after parsing (the same limit the `RecursionError` path
  enforces today), so a too-deep file is refused (exit 2) on every supported Python; `doctor.py` reports it as a
  failed check as on 3.14.

## Acceptance criteria

1. (M6-05, 15 of 16 runs) `board.py evidence add ... --pointer "C:/Program Files/Git/result/candidates/0"` (and the same with another drive
   and install path, and with backslashes) records the pointer `/result/candidates/0`, prints the note, exit 0.
2. A value that only looks similar (no valid pointer after the prefix, a prefix that is not an MSYS install path, a
   relative path) is still refused with exit 2, as now.
3. `tests/test_settings.py::test_a_deeply_nested_file_is_exit_2_not_a_crash` and
   `::test_doctor_reports_a_deeply_nested_file_as_a_failed_check` pass on Python 3.11 and 3.14 (the Windows suite
   in Git Bash, `--python 3.11`, run by the session for these two files).
4. A test that the depth limit is the same value on both paths (parse error and explicit check).

## Out of scope

Other Windows path differences (B-227); the release checks (M6-12).

## Decisions

## Outcome

## Follow-ups
