# M7-07: A claim value without JSON quoting (`board.py claim add`)

- Status: done
- Tags: none
- Depends on: M7-06 (results merged)
- Read first:
  - the M7-06 runbook, "Install check" (the Codex row);
  - `skills/is-it-really-real/scripts/board.py` (`claim add`, `cmd_claim_add`);
  - `skills/is-it-really-real/scripts/irr_common/board_model.py` (`parse_claim_value`, `TimeValue`, `PlaceValue`);
  - `SKILL.md` step 1 and `references/media-method.md`, "Step 1: board and claims";
  - `tests/test_board_cli_basic.py`.

## Goal

An agent whose shell is Windows PowerShell 5.1 can give a claim its time or place value.

Use case (M7-06, Codex on Windows): `board.py claim add ... --value '{"start": "2024-05-17T00:00:00+02:00", ...}'`
reached the script without its inner double quotes. PowerShell 5.1 drops them when it passes an argument to a
native program, so `json.loads` failed ("--value is not valid JSON"). The agent tried five quoting forms, gave up,
and added the time claim with no value, so the stop test and the timeline could not test the date. Claude Code on
Windows runs Git Bash and never met it. After this task, the documented command holds no JSON and works the same in
bash, zsh, PowerShell 5.1 and PowerShell 7.

## Deliverables

- `board.py claim add`: new options that carry a value as plain arguments:
  - time: `--start ISO-8601` and `--end ISO-8601` (both required together; a timezone required as today);
  - place: `--lat`, `--lon`, `--radius-m` (the three together) and/or `--name`.

  They build the same dictionary that `--value` gives and go through `parse_claim_value` unchanged, so every check
  and message stays. `--value` stays for compatibility. It cannot be combined with the new options (exit 2,
  naming both). The time options are refused for a place claim and the reverse (exit 2). The offset kept for
  display (M6-16) is read from `--start` as from `--value`'s `start`.
- On a `--value` that is not valid JSON, the error adds a hint that names the new options and says that some
  shells remove the quotes inside an argument.
- `SKILL.md` step 1 and `references/media-method.md`: every example uses the new options. `--value` is no longer
  shown; the help text still lists it. `SKILL.md`'s body must stay under 300 lines (`tests/test_skill_docs.py`; it
  is at 297, and M7-10 needs room too): change the two example lines, add none.
- `board.py claim add --help` and the module docstring: the new options, with one example each.

## Interface

```text
board.py claim add --run DIR --kind time --text TEXT --start 2024-05-17T00:00:00+02:00 --end 2024-05-17T23:59:59+02:00
board.py claim add --run DIR --kind place --text TEXT --lat 46.2 --lon 6.15 --radius-m 15000 --name Geneva
```

`--lat`, `--lon` and `--radius-m` are parsed as floats by argparse. A value that is not a number is refused
(exit 2), as the JSON form refuses it.

## Acceptance criteria

1. `--start`/`--end` give a claim whose stored value and display offset equal those of the same value given as
   `--value` JSON (time). The same holds for `--lat`/`--lon`/`--radius-m`/`--name` (place), with and without
   `--name`.
2. `--start` without `--end` (and the reverse), `--lat` without `--lon` or `--radius-m`, and a time option on a
   place claim (and the reverse) are refused with exit 2 and a message naming the option.
3. `--value` with any of the new options: exit 2.
4. `--value` with the quotes removed (`{start:2024-05-17T00:00:00+02:00,end:...}`, as PowerShell 5.1 passes it):
   exit 2. The message names `--start`/`--end`.
5. Every example in `SKILL.md` and `references/` that adds a claim with a value uses the new options (a test
   scans them for `--value '{`).
6. Existing `--value` tests pass unchanged.

## Out of scope

- Other scripts: none takes a JSON argument (checked in M7-06).
- Parsing quote-less JSON: guessing at mangled input would accept values the person never wrote.

## Decisions

- Value options on a kind that takes another value, or none (`event`, `source`, `other`), are refused like
  the wrong one of time and place (exit 2, naming the option and the claim's kind).
- The `next:` line of `board.py init` names the new options instead of `[--value JSON]`, so an agent that follows
  it never reaches JSON; `docs/BOARD-WALKTHROUGH.md` shows the new line (its test reproduces the demo output).
- `scripts/dev/board_demo.py`, `run_case.py` and the walkthrough's demo commands keep `--value`: they pass
  arguments as a list, with no shell, and they show that `--value` still works. `readme_demo.py` switches to the
  new options, since its transcript shows every command as a person types it, and the README links it.
- `references/evidence-for-agents.md`, "Values", names the options instead of the JSON keys (beyond the spec's
  list, found in review).
- `--lat`, `--lon` and `--radius-m` are read by argparse as floats, so `nan` and `inf` get past argparse; the
  model refuses them (`allow_inf_nan=False`), as it refuses `NaN` and `Infinity` through JSON.

## Outcome

- `board.py claim add` takes `--start`/`--end` (time) and `--lat`/`--lon`/`--radius-m`/`--name` (place)
  (`value_from_options`); they build the dictionary `--value` gives and pass through `parse_claim_value` unchanged.
- `--value` stays; an invalid JSON value names the new options and the quote removal of some shells.
- `SKILL.md` step 1, `references/evidence-for-agents.md` ("Values"), the help text, the module docstring, the
  `init` `next:` line, the walkthrough's `next:` lines and the README demo transcript show the options.
- Tests: `tests/test_board_claim_options.py` (AC1-AC5); the existing `--value` tests are unchanged (AC6).

## Follow-ups

- A value starting with `-` (for example a `--name` beginning with a dash) needs the `--name=-X` form, as `--text`
  does already (argparse); negative coordinates parse as given. Not worth a change.
