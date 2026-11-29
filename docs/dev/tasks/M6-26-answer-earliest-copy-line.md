# M6-26: The answer's earliest-copy line beside deciding partial copies

- Status: done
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

## Outcome

`report_render._earliest` falls back to `_earliest_cited`: with no earliest copy in the cited timelines, the
answer's line says "none of an earliest class (a whole copy or a crop that covers the subject)" and names the
earliest dated copy a non-withdrawn cited item shows, with its timeline, date, domain and class; else "none found".
Tests: `tests/test_report_m6_26.py`. Docs: `report.py` docstring, `docs/ARCHITECTURE.md`, `media-method.md`
("Writing the report"), `reading-results.md`. No deviation from the spec; `report.md` unchanged (no such line).

## Decisions

- The line reads "Earliest copy: none of an earliest class (a whole copy or a crop that covers the subject);
  earliest dated copy cited: <M> of `<timeline>`, archived <time>, <domain> (<class>)". The class is added so the
  person sees why the copy is not the earliest one; the fixed words are `report_text.EARLIEST_NONE`.
- "Cited" means an item that is not withdrawn and whose pointer resolves to that timeline row (`EvidenceRow.match`,
  so also `/result/earliest` when it resolves); a withdrawn item adds nothing (ADR-0030 section 8). Only rows of
  section 5 count (the `NEAR_DUP` classes): a cited `edited` or `different` row is never named a copy.
- Undated cited copies are skipped; with none dated, the line stays "none found".
- `report.md` has no such line (section 5 is the copies table with its "Earliest" column), so it is unchanged.
  `reading-results.md` did not quote the line; one sentence there and in `media-method.md` ("Writing the report",
  item 4) now says what the line means, so the agent does not have to explain a bare "none found".
- No golden test changed: no existing golden run has a dated cited copy without an earliest copy.

## Follow-ups

- (reviewer, non-blocking) No test pins that an item citing an `irr.match/1` record whose candidate ID equals a dated
  row of a cited timeline leaves the line at "none found". It holds by construction: the key is the item's own file
  and candidate, and a file is either a match record or a timeline.
