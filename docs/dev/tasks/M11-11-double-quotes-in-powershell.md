# M11-11: A quote that holds double quotes works in every shell

- Status: ready
- Tags: none
- Depends on: M11-06
- Read first: `references/claims-method.md` ("Running the commands"), `SKILL.md` (the paragraph above "Which mode"),
  `irr_common/textnorm.py` (`normalize_text`, `_PUNCTUATION`), `tests/test_claims_procedure.py` (the phrases of "Running the
  commands", `test_no_quote_is_stopped_before_a_double_quote`), `tests/test_skill_docs.py` (the shell rule)

## Goal

The method's advice for a passage with double quotes works in Windows PowerShell 5.1, the shell that Windows brings, and not only
in bash. The method now says to put such a quote in single quotes. PowerShell 5.1 drops the inner `"` when it starts a program:

| Argument in single quotes | What the script gets in PowerShell 5.1 |
|---|---|
| `'... called it "the worst flood in a century" on Monday'` | six arguments: "unrecognized arguments", or a required option said to be missing |
| `'the "older" numbers'` | one argument without the quotes: nobody notices in `--why`; `--quote` is refused as not on the page |
| `'... called it “the worst flood in a century” on Monday'` | one argument, whole |

The board already treats every kind of double quote mark as the same when it looks for a quote or a span (`“ ” „ « »` and `"`). So
one sentence settles it for every shell, and no code changes. Tried on 2026-12-28 with `board.py evidence add` in Git Bash and in
PowerShell 5.1 (`-Command` and `-EncodedCommand`): the quote with “ and ” was found on a page that has straight ones.

## Deliverables

- `references/claims-method.md`, "Running the commands", and the shell sentence of `SKILL.md`.
- Tests in `tests/test_claims_procedure.py` and `tests/test_skill_docs.py`.

## Interface

`claims-method.md`: the last two points of "Running the commands" become

> - Put a quote that holds a double quote in single quotes, and write its double quotes as “ and ”:
>   `--quote 'The mayor called it “the worst flood in a century” on Monday'`. The board takes every kind of double quote mark as
>   the same, and Windows PowerShell 5.1 loses a straight one, even in single quotes. Do not stop the quote before it.
> - Single quotes keep a `$` too, but end at an apostrophe, in PowerShell also at a typographic one (’): of a passage that holds
>   an apostrophe and a double quote, choose words that hold only one of them. A file (`--text <draft.md>`, the text itself) is
>   not affected.

`SKILL.md`: "... or single-quote words that must stay as they are" gets "(with “ and ” for double quotes inside them)".

## Acceptance criteria

1. The section holds both points; the example, read as bash reads it, is one argument with “ and ” and no straight double quote.
2. `quote_places` finds the example's words in a page that writes them with `"`, with „ and “, and with « and ».
3. On Windows only: `powershell.exe` started with `-EncodedCommand` and the example's words hands a Python child exactly one
   argument for `--quote`, equal to the text. Elsewhere the test is skipped, with that reason: a session on Linux writes it, and
   it runs with the suite on Windows in the milestone's release checks.
4. No command in the documents holds a straight double quote inside a single-quoted argument.
5. `SKILL.md` stays under its line limit; `bash scripts/dev/verify.sh` passes.

## Out of scope

- Escaping with `\"`: PowerShell 5.1 needs it, but bash and PowerShell 7.3 and later hand the backslash on, and the quote is then
  refused.
- An option that reads the quote from a file. The message argparse gives for a torn argument.
- `board.py`'s JSON values, which have plain options since M7-07.

## Decisions

Decided by the maintainer on 2026-12-28, with the publication of this spec:

- **One rule for every shell**, instead of one per shell: an agent does not always know which one runs its commands. The cost is
  that the report shows “ and ” where the page has `"`.

## Outcome

## Follow-ups
