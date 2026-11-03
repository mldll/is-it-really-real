# M3-13: Provenance rule fixes B-097, B-100 (`LOCAL_EDIT` part), B-101, B-102

- Status: done
- Tags: none (rule changes the maintainer decided on 2026-11-02, M3-08 review). The PR changes
  `docs/EVIDENCE-RULES.md`, so it stays open until the maintainer approves it
  (`docs/dev/WORKFLOW.md`, "Merge policy").
- Depends on: M3-06, M3-12
- Read first: `docs/EVIDENCE-RULES.md` sections 5 and 7, ADR-0015 section 3, ADR-0016 sections
  2, 3 and 5 (the group rule of B-065), `irr_common/gates/fetch.py`,
  `irr_common/gates/firstseen.py`, `firstseen.py`, `match.py` (`_page_urls`),
  `tests/adversarial/test_board_m3_03_attacks.py`, `tests/adversarial/test_board_m3_06_attacks.py`

## Goal

Four rule questions from the M3-03 and M3-06 audits, each shown by a strict xfail, get the
options the maintainer chose. They need no real-data measurement. B-096, B-098, B-099 and the
`EARLIER_COPY` part of B-100 wait for the M3-08 run (decided in M4-00).

## Interface

1. **B-097, one picture counts once.**
   - Items citing `irr.fetch/1` count in the `irr.match/1` group (as `irr.firstseen/1` does).
   - An image item with a candidate takes the origin `domain:` of that candidate's page, found
     exactly as `match.py` `_page_urls` finds it: a page item of the same candidate, with
     `found_on` null, outcome `fetched` and a `final_url`. Without such a page item it keeps the
     image host's domain.
   - Not changed here: an image file cited directly (`pages/images/...`, EVIDENCE-RULES section
     5, rule 3) keeps the image host's origin and its kind label, so it still counts apart.
     Recorded as a follow-up for M4-00.
2. **B-100 (`LOCAL_EDIT` part).**
   - `/result/earliest` gives no `ORIGIN_TRACED` when the record shows a later edit: an
     `edited` candidate with an `archived_at`, and no near-duplicate candidate with an earlier
     one.
   - This is the `LOCAL_EDIT` row's condition without the B-102 exemption, so a failed lookup
     cannot switch the guard off.
   - `ORIGIN_AI` is not withheld. The `EARLIER_COPY` part stays open: a predicate does not see
     the board's time claims (I9).
3. **B-101, ties.**
   - Copies that tie on the smallest `archived_at` and differ in `page_url`, `image_url`,
     attributions or AI statements leave the record without an earliest copy (`earliest` null).
   - Copies that are equal in all of these are one copy listed twice, for example the same URL
     imported from two engines. The lowest ID among them stays the earliest copy.
   - `firstseen.py` and the predicate's recomputation apply the same rule. `firstseen.py`'s
     summary says "earliest copy: none (tie)" on a tie, not "none archived".
4. **B-102, failed lookups.** No `LOCAL_EDIT` while any near-duplicate candidate of the record
   has `archive_status` `unavailable`.

## Deliverables

- `irr_common/gates/fetch.py` (group and image origin), `irr_common/gates/firstseen.py` (B-100,
  B-101, B-102), `firstseen.py` (B-101: selection, summary, `--help`), `irr_common/firstseen_model.py`
  docstrings.
- Tests:
  - The strict xfails of B-097, B-101 and B-102, and the `LOCAL_EDIT` case of B-100, become
    ordinary tests. In `test_citing_the_earliest_copy_cannot_leave_out_what_its_record_shows`,
    the `{ORIGIN_TRACED}` assertion at `/result/earliest` flips for `LOCAL_EDIT`. The strict
    xfail moves to a `pytest.param` mark on `[EARLIER_COPY]`.
  - Edge tests, listed in the acceptance criteria.
- `docs/EVIDENCE-RULES.md` sections 5 and 7, and ADR-0018 (accepted, maintainer 2026-11-02).
  Amendment notes in ADR-0015 section 3 and in ADR-0016 sections 2 and 3, including ADR-0016's
  "ties broken by candidate ID".
- Evidence-auditor run.

## Acceptance criteria

1. `test_one_candidate_counts_in_one_group_only[image]` and `[page]` pass without xfail.
2. The `[LOCAL_EDIT]` case of the B-100 test passes, with no `ORIGIN_TRACED` at
   `/result/earliest`. The `[EARLIER_COPY]` case is still a strict xfail naming B-100.
3. `test_a_tie_for_the_earliest_copy_does_not_follow_the_import_order` passes, and a tie gives
   `earliest` null in the record that `firstseen.py` writes.
4. `test_local_edit_waits_for_every_copy_to_be_looked_up` passes.
5. Edge tests:
   - an image item without a fetched page (or whose page has `found_on` set) keeps the image
     host's origin;
   - the same copy imported from two engines keeps its earliest copy (lowest ID);
   - a tie that is not for the earliest copy changes nothing;
   - an `unavailable` candidate whose class is not a near-duplicate does not withhold
     `LOCAL_EDIT`;
   - with an edited variant archived before the credited earliest copy and a third
     near-duplicate copy `unavailable`, the record gives neither `LOCAL_EDIT` nor
     `ORIGIN_TRACED`.
6. All other tests pass unchanged, or with updated expectations that these rules imply, each
   listed in the PR.

## Out of scope

- B-096, B-098 and B-099, and the `EARLIER_COPY` part of B-100: decided in M4-00 with the M3-08
  numbers.
- Image files cited directly (see Interface 1).

## Decisions

- B-101: "a tie" means copies that differ. The same copy listed twice is not a tie. This came
  from the runbook review: `match.py` does not deduplicate across fetch outputs, so every named
  copy that an engine also returned would otherwise tie with itself.
- B-100 and B-102 together: the guard reads the record's content, not the `LOCAL_EDIT` tag. In
  the runbook review, a failed lookup otherwise switched the guard off. B-102 also means a record
  with an `unavailable` copy has no `LOCAL_EDIT`, and so no `C2PA_CAPTURE` + `LOCAL_EDIT`
  conflict: recorded in ADR-0018's consequences.

- **Ties are common (review).** `archived_at` belongs to the image URL, so one image embedded
  on several pages ties by construction. With different pages or statements, its record then
  has no earliest copy. The approved rule stays. ADR-0018 states this consequence, a test pins
  it (`test_one_image_on_two_pages_ties_by_construction`), and M3-08 step 2.9 counts such ties
  for M4-00.
- **ADR-0016 header.** ADR-0018 records what it amends in its own header and in notes inside
  ADR-0016 sections 2 and 3. ADR-0016's header gets no line, because M3-12 adds one at the
  same place.

## Outcome

- ADR-0018 is implemented in `irr_common/gates/fetch.py` (group and image origin),
  `irr_common/gates/firstseen.py` (later-edit guard, ties, failed lookups) and `firstseen.py`
  (ties: selection, summary, `--help`). `docs/EVIDENCE-RULES.md` sections 5 and 7 are updated,
  with notes in ADR-0015 and ADR-0016.
- Tests:
  - the strict xfails of B-097 (also its firstseen variant), B-101 and B-102, and the
    `LOCAL_EDIT` case of B-100, now pass;
  - the `EARLIER_COPY` case of B-100 stays a strict xfail;
  - edge tests for every acceptance criterion.
- Changed expectations:
  - `test_ties_are_broken_by_candidate_number` is now `test_one_copy_listed_twice_is_picked_by_candidate_number`;
  - the `[LOCAL_EDIT]` assertion at `/result/earliest` flipped to no tag;
  - the M3-04 xfail removed.
- Evidence-auditor: no gap against the rules as written; 6 attacks that failed, and 4 rule
  questions as strict xfails, in `tests/adversarial/test_board_m3_13_attacks.py` (below).
- Reviewer: 3 blocking findings fixed (mypy in a test, `--help`, the tie consequence); its
  non-blocking notes applied.
- M3-08 runbook step 2.9 also counts ties for the earliest copy (B-101).

## Follow-ups

Rule questions for M4-00, to decide with the M3-08 numbers (strict xfails in
`tests/adversarial/test_board_m3_13_attacks.py`):

- `ORIGIN_TRACED` while a lookup that could withhold it failed: the edited variant's, or that of
  an AI-labelled whole copy that would be the earliest.
- A `near_duplicate` or a partial crop archived before the edited variant switches off the
  later-edit guard.
- An edited variant archived in the same second as the only unedited copy still gives
  `LOCAL_EDIT`.
- The same image fetched again without its page (a second imported candidate, or a
  `fetch.py --url` output) counts beside the match row.

Also for M4-00:

- the tie rule itself, with the M3-08 count (option: "AI wins", ADR-0018 alternatives);
- whether an image file cited directly as `pages/images/...` counts with its candidate;
- B-096, B-098, B-099 and the `EARLIER_COPY` part of B-100 (PLAN backlog).
