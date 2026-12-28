# M11-08: The test suite passes on Windows again

- Status: done
- Tags: none
- Depends on: M11-04
- Read first: `docs/TESTING.md` (the part on Windows), `docs/dev/WORKFLOW.md` "Checks",
  `irr_common/envelope.py` (`MAX_JSON_DEPTH`, `Envelope`, `check_any_envelope`), `tests/test_large_runs.py`,
  `tests/adversarial/test_board_m11_04_attacks.py`

## Goal

On `main` at `0890a45` the offline suite passes on Linux and fails on native Windows: 30 failed, 13121 passed (2026-12-27,
Python 3.14). The release checks need both. The failures are always the same ones, also when a test runs alone, and came with
M11-04 (#264). They have two causes:

| Tests | Cause | Where |
|---|---|---|
| 29: 7 in `test_large_runs.py`, 22 in `test_board_m11_04_attacks.py` | the test deletes a run with `shutil.rmtree`. A run's input is read-only, and Windows deletes no read-only file (`PermissionError`, WinError 5) | the tests |
| 1: `test_the_depth_limit_holds_for_a_remembered_output` | a valid output nested 100 to 128 levels deep in `params` is refused | the skill |

The second is a defect of the skill. JSON is meant to be accepted up to `MAX_JSON_DEPTH` (128) levels "on every interpreter".
`Envelope.params` is a pydantic `JsonValue`, whose check stops at 99 levels on Windows and at 255 on Linux (measured with
pydantic 2.14.1). So the board accepts such a file on Linux and refuses it on Windows, with a message about a "cyclic reference".
No real output comes near that: the deepest JSON among about 2,000 files of recorded runs has 8 levels, in `tests/` 10. The error
only refuses, so it cannot give a wrong verdict.

After this task the suite is green on both systems, and a file is an envelope on both or on neither.

## Deliverables

- A shared test helper that deletes a run folder, read-only files included, used by the two test files.
- `irr_common/envelope.py`: `params` is checked without a limit of its own.
- `docs/TESTING.md`, in the part on Windows: a run's input is read-only, so a test deletes a run with the helper.

## Interface

- **The helper** clears the read-only flag of what it deletes and nothing else. It follows no symbolic link and no junction: what
  one points to stays as it is.
- **`params`** keeps its type for callers (`dict[str, JsonValue]`) and refuses what it refuses now: a value that JSON cannot hold (a
  path, a set) and an object key that is no string. The check does not recurse, so the one limit is `MAX_JSON_DEPTH`, applied to
  the file before it is parsed.
- `MAX_JSON_DEPTH` stays 128. Lowering it under 100 would also work, but it would change a stated limit and what two older attack
  tests expect.

## Acceptance criteria

1. The 30 tests pass on native Windows, with their expectations unchanged and none skipped.
2. An envelope with `params` nested to `MAX_JSON_DEPTH` is accepted, and one level more is refused as "nested too deeply", on Windows
   and on Linux. The comment beside `MAX_JSON_DEPTH` names the measured limits of pydantic.
3. Tests show that `params` with a path, a set or a key that is no string is refused as now.
4. The helper is tested: a read-only file, a read-only file in a subfolder, and a link in the folder whose target survives.
5. `bash scripts/dev/verify.sh` passes on Linux, and `uv run --frozen pytest -q -n auto` passes on native Windows. The PR names the
   commit and both results.

## Out of scope

- How often the Windows suite runs (ADR-0024: once per milestone).
- Other limits of pydantic: `result` is not checked level by level when an output is read back, so none applies there.

## Decisions

Decided by the maintainer on 2026-12-28, with the publication of this spec:

- **`MAX_JSON_DEPTH` stays 128**, and the check of `params` is changed so that the limit holds on every system.

Noted during the implementation:

- The check copies `params`, as pydantic did, so an envelope does not change with the object it was made from.
- It also refuses what pydantic turned into JSON for a caller in Python: a mapping that is no `dict`, a key that is `bytes` or an
  enum member without being a string. No file can hold these, and no script passes them.
- Only the check is changed. Writing `params` has pydantic's limit as before: 99 levels on Windows, 255 on Linux. No script writes
  `params` that deep: they hold a call's own options.

## Outcome

`tests/delete_tree.py` deletes a run folder with its read-only files and follows no link; `test_large_runs.py` and
`test_board_m11_04_attacks.py` use it. `Envelope.params` has a check of its own (`_json_object`), which goes level by level, so
`MAX_JSON_DEPTH` is the one limit on Windows and on Linux. `docs/TESTING.md` names the helper.

## Follow-ups

None.
