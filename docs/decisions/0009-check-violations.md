# 0009. `check` re-applies every add-time file rule; changed merge files and stored tags are violations

- Status: accepted
- Date: 2026-10-27

## Context

Task M1-06 implemented `board.py check` and `verdict` (section 9 of `docs/EVIDENCE-RULES.md`).
Section 9 listed the violations as missing, changed or outside-the-run cited files, unresolved
pointers, missing quotes, unknown targets and merges citing a missing file. Three ways to
change a verdict through a hand-edited `board.json` or a changed file passed that list:

1. **A merge whose file changed.** A merge joins two origins and changes scores: two
   contradicting items of strength 4 from separate origins give -ln 16 (claim `CONTRADICTED`),
   merged they give -ln 4. A merge citing a file that no longer shows the copy rests on nothing.
   Invariant I5 already says that modifying *any* cited file makes `check` fail.
2. **A `read` item relabelled `computed`.** Intake requires a `computed` item to cite an output
   envelope of the run (section 4). A hand edit of `kind` skipped that rule: the cap rose from 10
   to 20, and items quoting one page split into one group per invented family (three items:
   3 ln 20 = 8.99 instead of ln 10 = 2.30).
3. **Hand-written gate tags.** Section 7 says the agent cannot set tags; a tag typed into
   `board.json` (`C2PA_CAPTURE` on a plain text file) loaded unchanged.

The M1-06 code reports all three as violations; this record brings the rules in line with it.

## Decision

`check` re-applies every add-time rule that needs a cited file, on the bytes it hashes, and
recomputes gate tags from those bytes. Added violations (codes in `irr_common/board_check.py`):

- `MERGE_FILE_CHANGED`: an origin merge citing a changed file (a missing one stays
  `MERGE_FILE_MISSING`);
- `COMPUTED_NOT_OUTPUT`: a `computed` item citing a file that is not an output envelope of
  this run;
- `GATES_CHANGED`: stored gate tags that differ from the recomputed ones;
- a path through a symlink or junction, or a file with a second hard link, is
  `FILE_OUTSIDE_RUN`, for evidence and merges alike.

`verdict` refuses while any of them exists, like every other violation.

## Consequences

- A verdict can no longer rest on a hand edit that intake would have refused.
- No command removes evidence or merges. A board with one of these violations is repaired by
  restoring the cited file or by starting a new run, as for any changed evidence file.
- `GATES_CHANGED` also fires when predicates change between skill versions during a run;
  how to handle that is decided with the first production predicates (M2-00).

## Alternatives considered

- **Keep section 9 as written** (refuse at load only what the model can see). Rejected: the
  three cases above give verdicts the add-time rules forbid, and I5 already covers merge files.
- **Refuse such boards at load.** Rejected for files and tags: load cannot read cited files, and
  `check` must still be able to show what is wrong.
