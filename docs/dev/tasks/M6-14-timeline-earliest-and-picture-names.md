# M6-14: Timeline: rewritten picture names, and citing the earliest copy

- Status: in-progress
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

- The scheme is read strictly (`wayback.pagespeed_original`): `http(s)`, no query or fragment, a
  file name `x<name>.pagespeed.<two lower-case letters>.<[A-Za-z0-9_-]+>.<[A-Za-z0-9]+>`, and
  `,P<two hex digits>` as the only escape (kept as `%<hex>`, case as given). Any other comma
  escape (such as `,,`), a size prefix (`300x200x...`) or a name without the leading `x` derives
  nothing and is looked up as given (spec: other forms are a follow-up if met). A wrong
  derivation can only miss: a capture counts only with the candidate's own digest.
- Lookups: the digest query of the given name, then of the original; the earliest found wins,
  the given name on a same-second tie (deterministic, and the name the copy was found under).
  Without a match, the digest-free queries (given name first) decide `digest_mismatch` versus
  `none`. Names outside the scheme make exactly the requests they made before, so the existing
  recordings are unchanged.
- A failed lookup of either name makes the candidate `unavailable`, even when the other name was
  found: the failed name's capture could be earlier, and a date that may be too late could make
  another copy the earliest (the safe reading the gates already apply to `unavailable`).
- `archive_url_used` is on `TimelineCandidate` and on `Earliest` (copied like every other row
  field, and `gates/firstseen._check_earliest` compares it), set only with `found`, null in
  records written before (read as `image_url`). `image_url`, the tie key and origins are
  unchanged: the derived name is on the same host and directory.

## Outcome

## Follow-ups
