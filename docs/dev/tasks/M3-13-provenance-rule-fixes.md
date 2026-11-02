# M3-13: Provenance rule fixes B-097, B-100 (`LOCAL_EDIT` part), B-101, B-102

- Status: ready
- Tags: none (rule changes the maintainer decided on 2026-11-02, M3-08 review)
- Depends on: M3-06, M3-12
- Read first: `docs/EVIDENCE-RULES.md` sections 5 and 7, ADR-0015 section 3, ADR-0016 sections
  2-3, `irr_common/gates/fetch.py`, `irr_common/gates/firstseen.py`, `firstseen.py`,
  `tests/adversarial/test_board_m3_03_attacks.py`, `tests/adversarial/test_board_m3_06_attacks.py`

## Goal

Four rule questions from the M3-03 and M3-06 audits, each shown by a strict xfail, get the
options the maintainer chose. They need no real-data measurement. The B-096, B-098, B-099 and
the `EARLIER_COPY` part of B-100 wait for the M3-08 run.

1. **B-097, one picture counts once.** Items citing `irr.fetch/1` count in the `irr.match/1`
   group. An image fetch item of a candidate whose page was fetched in the same output takes the
   page's origin (the `domain:` of the page item's final URL), as its match and firstseen rows
   do. Without a fetched page it keeps the image host's domain.
2. **B-100 (`LOCAL_EDIT` part).** `/result/earliest` gives no `ORIGIN_TRACED` when any candidate
   of the same record has `LOCAL_EDIT` by the candidate rule. `ORIGIN_AI` is not withheld. The
   `EARLIER_COPY` part stays open: a predicate does not see the board's time claims (I9).
3. **B-101, ties.** When two or more eligible copies share the earliest `archived_at`, the record
   has no earliest copy (`earliest` null), so neither `ORIGIN_TRACED` nor `ORIGIN_AI` follows
   the import order. `firstseen.py` and the predicate's recomputation apply the same rule.
4. **B-102, failed lookups.** No `LOCAL_EDIT` while any near-duplicate candidate of the record
   has `archive_status` `unavailable`.

## Deliverables

- `irr_common/gates/fetch.py` (group and image origin), `irr_common/gates/firstseen.py`
  (B-100, B-101, B-102), `firstseen.py` (B-101).
- The strict xfails of B-097, B-101, B-102 and the `LOCAL_EDIT` case of B-100 become ordinary
  tests; the `EARLIER_COPY` case of B-100 stays a strict xfail. Tests for the edges: a fetch
  image item without a fetched page; a tie between copies that are not the earliest; an
  `unavailable` copy that is not a near-duplicate.
- `docs/EVIDENCE-RULES.md` sections 5 and 7, ADR-0018 (accepted, maintainer 2026-11-02), and
  the affected lines of ADR-0015 and ADR-0016 (amendment notes).
- Evidence-auditor run.

## Acceptance criteria

1. `test_one_candidate_counts_in_one_group_only[image]` and `[page]` pass without xfail.
2. `test_citing_the_earliest_copy_cannot_leave_out_what_its_record_shows[LOCAL_EDIT]` passes;
   the `[EARLIER_COPY]` case is still a strict xfail naming B-100.
3. `test_a_tie_for_the_earliest_copy_does_not_follow_the_import_order` passes, and a tie gives
   `earliest` null in the record written by `firstseen.py`.
4. `test_local_edit_waits_for_every_copy_to_be_looked_up` passes.
5. Edge tests: an image item without a fetched page keeps the image host's origin; a tie that
   is not for the earliest copy changes nothing; an `unavailable` candidate of a class that is
   not a near-duplicate does not withhold `LOCAL_EDIT`.
6. All other tests pass unchanged (or with updated expectations that the spec's rules imply,
   each listed in the PR).

## Out of scope

B-096, B-098, B-099 and the `EARLIER_COPY` part of B-100 (after the M3-08 run).

## Decisions

## Outcome

## Follow-ups
