# M6-14: Timeline: rewritten picture names, and citing the earliest copy

- Status: ready
- Tags: none
- Depends on: M6-11
- Read first: M6-11 (G25; G13 as corrected); `scripts/firstseen.py`, `scripts/irr_common/firstseen_model.py`,
  `scripts/irr_common/wayback.py`; `references/reading-results.md`; EVIDENCE-RULES "Rows near a limit" (the decision
  of 2026-11-13 stays: a flagged row may be the earliest copy)

## Goal

(G25, keyed R5) The review's identical copy came under its mod_pagespeed name
(`xAI,P20Plane,P20on,P20fire-thumb-...jpg.pagespeed.ic.<hash>.jpg`); the Wayback lookup of that name gave
`digest_mismatch`, so no archive date and no `ORIGIN_AI` (the plain name was archived in the keyless run). (G13, R4)
the agent cited `/result/earliest`, which was a flagged `different` row; the rule stays (M6-11 correction 2), and the
references tell the agent to cite the copy's own row.

## Deliverables

- `firstseen.py` / `wayback.py`: for an image URL in the mod_pagespeed scheme (a leading `x` on the file name,
  `,P<hex>` escapes for `%<hex>`, a `.pagespeed.<filter>.<hash>.<ext>` suffix), the original URL is derived and
  looked up too. A capture counts as today: its Wayback digest equals the SHA-1 of the candidate's fetched bytes. The
  earliest such capture of either name wins, and the record names the URL it used (`archive_url_used`). When
  mod_pagespeed re-encoded the picture, the original's digest differs and nothing changes (stated limit). Other
  names are looked up as given.
- `references/reading-results.md` and `evidence-for-agents.md`: `/result/earliest` is the earliest archived
  candidate that shows the subject, which can be a flagged row; to cite a copy, cite its own
  `/result/candidates/<i>` row and check its class and flag first.

## Acceptance criteria

1. A recorded CDX fixture where the pagespeed name answers `digest_mismatch` and the derived original name answers a
   capture whose digest equals the candidate's bytes: the candidate is `found` with that date, `archive_url_used`
   names the original (the keyed R5 shape).
2. The same with the original's digest different (re-encoded): unchanged (`digest_mismatch`), no false date.
3. Names outside the scheme are looked up once, as given.
4. The reference lines present (repository contract test on `reading-results.md`).
5. Offline only; fixtures written from the documented CDX format.

## Out of scope

`/result/earliest`'s definition (unchanged, decision of 2026-11-13); other CDN schemes (a follow-up if met).

## Decisions

## Outcome

## Follow-ups
