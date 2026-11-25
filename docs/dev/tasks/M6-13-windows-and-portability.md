# M6-13: Windows and portability fixes from M6-05

- Status: done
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

- **Where the rewrite is undone.** At the CLI edge (`board.py evidence add` and `origins merge`, the only commands
  with `--pointer`) through `board_evidence.recover_rewritten_pointer`; `add_evidence` and `add_merge` stay strict
  for library callers. The pure split is `jsonpointer.msys_rewrite_candidates`.
- **What counts as an MSYS install prefix.** A drive letter (`C:`), then non-empty folders, the last one named `Git`
  (any case: Windows paths are case-insensitive). The separator is `/`; only a value without any `/` is split at
  `\` (AC1's backslash form). MSYS writes its prefix with `/`, so a backslash in such a value is part of a key
  (`.../Git/result/a\b` reads `/result/a\b`, never the other object `/result/a/b`; evidence-auditor). Other names (`PortableGit`,
  `msys64`) are not recognised: M6-05 met only `Git`. With several `Git` folders, every split is tried from the
  left and the first whose rest resolves wins (`C:/Git/Git/result/...` reads `/result/...` unless `/Git/result/...`
  resolves).
- **When a candidate is kept.** Only when it resolves in the cited `.json` file. If the file is missing, not `.json`,
  too large or not valid JSON, the value is passed on unchanged and refused exactly as before (`invalid --pointer`,
  exit 2). A value starting with `/` (also `//server/...`) is a pointer already and is never rewritten.
- **The note.** Printed on the summary right after the `E<n> added` / `merge added` line; it names the pointer read
  and the install prefix, both cleaned as `board.py` cleans board text (no control or format characters, whitespace
  collapsed, at most 200 and 120 characters; a key of the cited file could otherwise forge a summary line;
  evidence-auditor) and suggests `MSYS_NO_PATHCONV=1`. The board
  stores the recovered pointer; nothing records that it was rewritten.
- **Length bound.** A value over 4096 characters (`MAX_REWRITE_CHARS`) is not read as a rewrite; the split is
  linear per `Git` folder, so a long argument cannot slow the board down (evidence-auditor: 4.5 s for 32 KB before).
- **Settings depth limit.** `MAX_SETTINGS_DEPTH = 32` tables and arrays below the document (`[media]` is 1). Before,
  the limit was wherever the interpreter raised `RecursionError` (about 1000 levels on 3.14, none on 3.11), not a
  fixed value; 32 is far above a real file (1-3) and below any interpreter's recursion depth, so the explicit check
  decides on every Python. The `RecursionError` path stays for files far deeper and gives the same message
  (`nested too deeply (more than 32 levels)`), which is what AC4 tests.
- **AC3 interpreters.** Run in this (Linux) session with `uv run --isolated --python 3.11` and `--python 3.14`: both
  tests failed on 3.11 before the change and pass on 3.11, 3.13 and 3.14 after. The Windows suite in Git Bash is
  part of the release checks (M6-12).

## Outcome

- G1: `board.py evidence add` and `origins merge` read a Git Bash-rewritten `--pointer` back
  (`irr_common.jsonpointer.msys_rewrite_candidates`, `irr_common.board_evidence.recover_rewritten_pointer`), only when it
  resolves in the cited `.json` file, with a cleaned note; everything else is refused as before. Tests:
  `tests/test_board_msys_pointer.py` (including the evidence-auditor's cases).
- G28: `irr_common/settings.py` checks `MAX_SETTINGS_DEPTH = 32` after parsing; same message on the `RecursionError`
  path. Passes on Python 3.11, 3.13 and 3.14 (Linux); the Windows suite runs in M6-12.
- `SKILL.md` step 8, `docs/ARCHITECTURE.md`, `docs/dev/DEV-SETUP.md` and `--help` updated. No deviation from the spec.

## Follow-ups

- (reviewer, non-blocking) When a recovered pointer is refused later (quote not found, an item rule), the error names
  the recovered pointer and the rewrite note is not printed, so the agent sees a pointer it did not type. Option: put
  the note in the error hint too.
- (reviewer, non-blocking) Other MSYS path mappings are still refused (`/tmp/...` becomes the user's Temp folder,
  `/c/...` becomes `C:/...`); belongs with B-227 (other Windows path differences).
