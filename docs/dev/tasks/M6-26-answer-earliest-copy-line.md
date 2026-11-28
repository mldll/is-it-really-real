# M6-26: The answer's earliest-copy line beside deciding partial copies

- Status: todo
- Tags: none. Report wording only; no rule changes.
- Depends on: M6-12 (results merged)
- Read first:
  - `scripts/irr_common/report_render.py` (`_earliest`, `render_answer`, the report's earliest-copy text);
  - `scripts/irr_common/report_model.py` (the copies of the cited timelines);
  - `scripts/firstseen.py` (`earliest`, `covers_subject`);
  - the M6-12 runbook, F5.

## Goal

The answer must not read as a contradiction. Use case: R2 in M6-12 tier B. `answer.md` printed "Earliest copy: none
found" right under two deciding `EARLIER_COPY` copies archived nine months before the claim. `/result/earliest`
counts only copies that cover the whole picture, and both deciding copies are crops. So the line was true, but the
agent had to explain it to the person.

## Deliverables

- `report_render._earliest`: when no cited timeline has an earliest copy but a cited item's copy is dated, the line
  says that no copy of the whole picture was archived and names the earliest dated copy that a cited item shows:
  candidate, timeline, archived date and domain. Example: "Earliest copy: none of the whole picture; earliest dated
  copy cited: M85 of `timeline/firstseen-b750fc6d.json`, archived 2026-01-19T07:57:09Z, bbc.com". Without dated
  cited copies, the line stays "none found".
- The same distinction in `report.md`'s earliest-copy statement, if it has the same wording.
- `references/reading-results.md`, if it quotes the line.

## Acceptance criteria

1. The R2 shape (two dated crop copies cited as `EARLIER_COPY`, no whole-picture copy): the answer names no
   earliest whole-picture copy and names the earliest dated cited copy.
2. A whole-picture earliest copy: the line is unchanged.
3. Nothing dated and cited: "none found", unchanged.
4. Report outputs stay deterministic (the existing golden tests are updated only where the new line applies).

## Out of scope

What `firstseen.py` counts as the earliest copy (G13, unchanged).

## Decisions

(Recorded during the task.)
