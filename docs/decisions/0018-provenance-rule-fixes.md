# 0018. Provenance rule fixes from the M3 audits: one picture counts once, no earliest copy on a tie, edits wait for every lookup

- Status: accepted
- Approved: maintainer, 2026-11-02 (M3-08 review; options as recommended)
- Date: 2026-11-02
- Amends: ADR-0015 section 3 (origin of a fetched image), ADR-0016 sections 2 and 3
- Amended by: [ADR-0023](0023-provenance-rule-decisions-from-m3.md), 2026-11-06 (decisions 1-4
  extended: one picture counts once however fetched, failed lookups, ties)

## Context

The M3-03 and M3-06 audits left rule questions as strict xfails (backlog B-096 to B-102, due by
M3-08). In the M3-08 review the maintainer decided the four that need no real-data measurement,
with the options recommended there. B-096, B-098, B-099 and the `EARLIER_COPY` part of B-100
wait for the M3-08 run.

- **B-097.** One candidate's picture could count in two groups: a `computed` item on its match
  or firstseen row (`schema:irr.match/1`, the page's domain) and an `observed` item on its fetch
  item (`schema:irr.fetch/1`, the page's domain, or for the image item the image host's domain).
- **B-100.** Citing only `/result/earliest` gave `ORIGIN_TRACED`, and so `AUTHENTIC`, from a
  record whose candidates show `LOCAL_EDIT`: an edited variant archived before every unedited
  copy, so the subject is the later, edited picture.
- **B-101.** A tie on `archived_at` for the earliest copy was broken by candidate ID, which
  follows the agent's import order: the agent chose between `ORIGIN_TRACED` and `ORIGIN_AI`.
- **B-102.** `LOCAL_EDIT` was given while a near-duplicate copy's archive lookup had failed
  (`unavailable`, which is not "no capture"): an unedited copy archived earlier would have
  withheld it.

## Decision

1. **One picture counts once (B-097).** Items citing `irr.fetch/1` count in the `irr.match/1`
   group (with `irr.firstseen/1`). An image item of a candidate has the origin `domain:` of
   the candidate's own page item in the same fetch output, found as `match.py` finds it (kind
   `page`, outcome `fetched`, `found_on` null, with a final URL), as its match and firstseen
   rows have. Without such a page item, or when that page's final URL has no registrable
   domain (then its match row is refused anyway), it keeps the image host's domain.
2. **No `ORIGIN_TRACED` from a record that shows a later edit (B-100, `LOCAL_EDIT` part).**
   `/result/earliest` gives no `ORIGIN_TRACED` when the record shows a later edit: an `edited`
   candidate with an `archived_at` and no near-duplicate candidate archived earlier. This reads
   the record's content, not the `LOCAL_EDIT` tag, so decision 4 cannot switch it off.
   `ORIGIN_AI` is not withheld.
3. **No earliest copy on a tie (B-101).** When eligible copies that differ in page URL, image
   URL or statements share the smallest `archived_at`, the record has no earliest copy
   (`earliest` null): neither `ORIGIN_TRACED` nor `ORIGIN_AI`. Equal copies are one copy listed
   twice (for example the same URL imported from two engines; `match.py` does not deduplicate
   across fetch outputs): the lowest candidate ID stays the earliest copy.
4. **`LOCAL_EDIT` waits for every lookup (B-102).** No `LOCAL_EDIT` while any near-duplicate
   candidate of the record is `unavailable`.

## Consequences

- An agent cannot double a source by citing the fetch item beside the match row.
- A tie costs the origin tags; the timeline rows themselves are unchanged. Ties are not rare:
  `archived_at` belongs to the image URL, so one image embedded on several pages (a wire photo,
  an embed) ties by construction, and with different pages or statements its record has no
  earliest copy, hence neither `ORIGIN_TRACED` nor `ORIGIN_AI`. M3-08 step 2.9 counts these
  ties; M4-00 revisits the rule with those numbers (the alternative below, "AI wins", keeps the
  tags).
- A CDX outage or rate limit now also withholds `LOCAL_EDIT` until the lookups succeed (run
  `firstseen.py` again); with it, a `C2PA_CAPTURE` + `LOCAL_EDIT` conflict (EVIDENCE-RULES 8.1)
  cannot show until then either.
- An image file cited directly (`pages/images/...`, EVIDENCE-RULES section 5, rule 3) keeps the
  image host's origin and its kind label, so it still counts apart from its candidate's rows;
  decided with B-096 in M4-00.
- Still open: the `EARLIER_COPY` part of B-100. A predicate does not see the board's time claims
  (EVIDENCE-RULES I9), so withholding `ORIGIN_TRACED` when the record shows an earlier copy
  needs a board-level check or an I9 change. It is decided after the M3-08 run, with B-096,
  B-098 and B-099.

## Alternatives considered

- **B-100: a conflict pair `ORIGIN_TRACED` + `LOCAL_EDIT`.** It only works when both items are
  cited, and the attack is not citing the second one.
- **B-101: carry the statements of every tied copy (AI wins).** It keeps `ORIGIN_AI` on a tie,
  but mixes two copies' credits and labels into one "earliest copy"; the simpler rule was chosen.
- **B-102: no `LOCAL_EDIT` while `wayback` is not `cdx`.** Broader than needed: a fallback for one
  page capture would withhold it too.
