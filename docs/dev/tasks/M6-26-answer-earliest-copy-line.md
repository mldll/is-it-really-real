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
counts only copies of the classes that show the whole subject (`firstseen_model.EARLIEST_CLASSES`: `identical`,
`recompressed`, `resized`, and `crop` with `covers_subject`). The deciding copies are the BBC copy (M85,
`near_duplicate` with `overlay: true`, a class outside that set) and the nv.ua crop (M100, without
`covers_subject`). So the line was true, but the agent had to explain it to the person.

## Deliverables

- `report_render._earliest`: when no cited timeline has an earliest copy but a cited item's copy is dated, the line
  first says that no copy of an earliest class was found, then names the earliest dated copy that a cited item
  shows: candidate, timeline, archived date and domain. "Earliest" orders by `archived_at`, then by timeline path,
  then by candidate number (R2: M85 at 07:57:09Z before M100 at 08:17:00Z, the same day). Example: "Earliest copy:
  none of an earliest class; earliest dated copy cited: M85 of `timeline/firstseen-b750fc6d.json`, archived
  2026-01-19T07:57:09Z, bbc.com" (the final words are M6-26's to choose). Without dated cited copies, the line
  stays "none found".
- The same distinction in `report.md`'s earliest-copy statement, if it has the same wording.
- `references/reading-results.md`, if it quotes the line.

## Acceptance criteria

1. The R2 shape (a dated `near_duplicate` overlay copy and a dated crop without `covers_subject`, both cited as
   `EARLIER_COPY`, no copy of an earliest class): the answer says that no copy of an earliest class was found and
   names the earliest dated cited copy.
2. An earliest copy (a copy of an earliest class): the line is unchanged.
3. Nothing dated and cited: "none found", unchanged.
4. Report outputs stay deterministic (the existing golden tests are updated only where the new line applies).

## Out of scope

What `firstseen.py` counts as the earliest copy (G13, unchanged).

## Decisions

(Recorded during the task.)
