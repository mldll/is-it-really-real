# M11-06: Instructions, tests, clean-ups

- Status: done
- Tags: none
- Depends on: M11-01, M11-05
- Read first: `docs/decisions/0039-claims-mode-extended.md` section 4, `SKILL.md` ("Before you start"),
  `references/claims-method.md`, `tests/test_skill_package.py` (`run_script`), `scripts/dev/score_benchmark.py`,
  `scripts/dev/record_case.py` (`input_entry`), `docs/TESTING.md`

## Goal

The gaps that the dry runs of the instructions showed are closed, a failing package test says what failed, and code for Python
before 3.14 is gone.

## Deliverables and interface

**Instructions.**

| Where | Change |
|---|---|
| `SKILL.md`, "Before you start" | question (0) of a text run reads `settings:claims.judgement`, and the text says so |
| `claims-method.md` step 2 | "opened on 12 September 2026" is one `event` claim; a `time` claim is for a text whose point is the date itself |
| `claims-method.md` step 6 | when the record states the figure with a limit that the text leaves out ("in cities", "provisional"), cite it at a lower strength, name the limit in `--why` and in the answer |
| `claims-method.md`, "Running the commands" | a quote that holds a double quote is written in single quotes; the quote is not stopped before it |

**A stated limit.** `docs/LIMITATIONS.md` says that a page reposting a text under 40 words is not found to be its copy. The strict
`xfail` `test_a_page_holding_the_input_text_does_not_support_it` becomes an ordinary test that pins the present result and names
ADR-0039 section 4.

**Tests.** `run_script` checks uv's result before it looks for the audit log: a failure shows uv's exit code and message first. A
call that fails with `Access is denied. (os error 5)` is repeated once; a second failure is reported. `docs/TESTING.md` says so.

**Clean-ups.**

1. PEP 695 type parameters in place of the three `TypeVar`/`Generic` uses; `UP046` and `UP047` leave the ignore list.
2. `os.path.isjunction` is called directly (`irr_common/outputs.py`, `irr_common/board_evidence.py`), and any other fallback for
   Python before 3.14 goes; a junction inside the run is then found on Windows.
3. The lower bounds of the runtime dependencies are versions the test suite passes with (`uv sync --resolution lowest-direct`), and
   `docs/TESTING.md` names the command.
4. `score_benchmark.py` reports a claims run whose input text is not its item's text as an error of that item, not as a result.
5. `record_case.py` records a claims run whose text was taken from a fetched page (`input set`), with the address and the pointer.

## Acceptance criteria

1. Each row and point above has a test where code changed; the wording tests of `SKILL.md` and the method are updated.
2. A stand-in uv that fails gives a message with its exit code and text; one that fails once with the Windows message passes; one that
   fails twice does not.
3. The suite passes with the lowest direct versions and with the locked ones.
4. No published result of `docs/BENCHMARK.md` changes.
5. `bash scripts/dev/verify.sh` passes, and the `windows` workflow too.

## Out of scope

The root `README.md`; new rules; other wording of the method.

## Decisions

- **What counts as the item's text** (`score_benchmark.checks_the_items_text`). The run's input is compared with the item's
  `post.text` word by word, both cleaned as `board.py` cleans an input: case, spacing, emoji, the placeholder `[account]` and
  punctuation do not count, except currency signs, `%`, a `+` or `-` directly before a figure, and `. , : / -` directly between
  two digits. Words of the item's prompt may stand around the text, because a run starts from the prompt and the method says to save the text whole. Everything
  else (a changed word or figure, a text cut short, a fetched page, another item's text) is `invalid` with the reason "the run
  checked another text than the item's". `docs/BENCHMARK.md` says so.
- **A case whose text comes from a page** has no text file: `input` holds `url`, `fetch` (the fetch output) and `pointer`. The runner
  runs the pipeline up to the command that writes that output, then `board.py input set`, then the claims (`cases/README.md`).
- **Lower bounds**, each the lowest release that passes on Python 3.14: `httpcore` 1.0.8 and `pydantic` 2.12.2 (earlier ones do not
  import, or fail on the project's models), `httpx` 0.28 (0.27 writes a JSON body in another form than the recordings hold).
  `numpy` 2.3.2 and `pillow` 12.0 are the first releases with wheels for 3.14; earlier ones were not tried. The development bound of
  `ruff` rose to 0.12, the first tried one that knows Python 3.14, since the command lowers the development tools too.
- **Other fallbacks for an older Python:** `crop.py` (`is_junction`), `forensics.available_cpus` (`process_cpu_count`, which reads
  the affinity mask itself) and `trim_factcheck_fixture.py` (`getuser` raises `OSError` alone).
- **The junction check** gives the same result as before on Python 3.14, where `os.path.isjunction` always exists, so no board rule
  changes and the `evidence-auditor` was not asked. A test makes a real junction on Windows; another replaces only the answer of
  `os.path.isjunction` and runs everywhere.
- **Only uv's own failure is repeated.** `run_script` repeats a call when the script never started (no audit log). A script that
  started and failed is not repeated, so a defect on Windows is not hidden.
- **The former `xfail`** is now `test_a_page_holding_a_short_input_text_supports_it_a_stated_limit`: the old name said the
  opposite of what it pins.
- **A passage with an apostrophe and a double quote** cannot stand in single quotes: the method says to choose words that hold
  only one of them.

## Outcome

- `SKILL.md` and `references/claims-method.md` hold the four changes of the table; `docs/LIMITATIONS.md` states the limit of a
  repost of a text under 40 words.
- `tests/test_skill_package.py` (`run_script`) shows uv's exit code and message, and repeats one `Access is denied.` call.
- PEP 695 type parameters, no fallback for an older Python, lower bounds that the suite passes with (`docs/TESTING.md`,
  "Dependency versions"), all pinned by `tests/test_repo_contracts.py`.
- `score_benchmark.py` checks the text of a claims run; `record_case.py` and `run_case.py` take a run that started from a link.
- Not checked here: the `windows` workflow (criterion 5), which only the maintainer starts.

## Follow-ups

- By M11-90: the `windows` workflow, or the Windows suite of the release checks, on the merged commit (criterion 5; the junction
  test runs only there).
- By M11-90: the runs of the claims pilot are on the maintainer's machine. Scoring them again with the new check should
  give the published table; every item's own text and prompt pass it (`tests/test_score_benchmark_claims.py`).
- By the close of M11: the method's example of a quote in single quotes (`--quote '... "..." ...'`) was not run in Windows
  PowerShell 5.1, which may drop the inner double quotes (the board then refuses the quote, so no wrong quote is stored).
- By the close of M11: nothing requires that the prompt of a claims item holds its `post.text` (`bench_case.py`); a run started from
  a prompt that shortens the text would be `invalid`. A test checks the committed items.
