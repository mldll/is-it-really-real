# M4-13: Board: the earliest copy and the edit tags after M3 (ADR-0023 section 3)

- Status: ready
- Tags: none
- Depends on: M4-11
- Read first: `docs/decisions/0023-provenance-rule-decisions-from-m3.md` (sections 2.3, 3),
  `docs/decisions/0016-matching-timeline-and-provenance-tags.md` (sections 2-3),
  `docs/decisions/0018-provenance-rule-fixes.md`, `docs/EVIDENCE-RULES.md` (sections 7, 8, 9,
  10), `firstseen.py`, `irr_common/firstseen_model.py`, `irr_common/gates/firstseen.py`,
  `irr_common/board_rules.py` (statuses, final verdict), `irr_common/outputs.py` (ledger),
  `tests/adversarial/test_board_m3_13_attacks.py`, `test_board_m3_04_attacks.py`,
  `test_match_m3_12_attacks.py`

## Goal

`ORIGIN_TRACED`, `ORIGIN_AI` and `LOCAL_EDIT` come only from a timeline that covers the whole
run, whose lookups all answered, and whose earliest copy can speak for the subject;
`AUTHENTIC` is withheld while a cited timeline shows a copy older than a time claim. Six strict
xfails of the M3 audits pass.

## Deliverables

- Board rules over the run, outside the predicates (I9): `irr_common/board_rules.py` takes their
  inputs as arguments, computed by `board_check` and `verdict`, which hold the run (the ledger and
  the cited records):
  - **B-099:** an item's `ORIGIN_TRACED`, `ORIGIN_AI` or `LOCAL_EDIT` from an `irr.firstseen/1`
    record satisfies a gate only when the record's `irr.match/1` input lists, among its inputs,
    every `irr.fetch/1` output recorded in the run (latest ledger line per path) that holds at
    least one fetched image item (`kind: image`, outcome `fetched`; an output with page items
    only, such as a `fetch.py --url` fetch of a claim's news page, does not count).
    Otherwise the
    tags count for the conflict check only, the verdict lists them as "timeline does not cover
    every fetch output of the run", and `check` warns `PARTIAL_TIMELINE`.
  - **B-100:** final verdict step 5 (`AUTHENTIC`) is withheld when an `irr.firstseen/1` record
    cited by any item holds a `NEAR_DUP`-class candidate with `archived_at` more than 24 h before
    the `start` of a time claim of the board; verdict `UNVERIFIED`, integrity as a secondary
    finding, note `the cited timeline <file> shows candidate <id> archived <time>, before C<n>;
    cite it against C<n>`.
- `match.py`: without `--fetch`, every recorded `irr.fetch/1` output of the run (sorted by path);
  `--fetch` stays for narrowing and tests.
- `firstseen.py` and `irr_common/gates/firstseen.py` (the tie rule is computed by both and must
  agree, `test_firstseen_and_the_predicate_agree_on_every_tie`):
  - **B-107:** page and image URLs are compared for ties after lower-casing the scheme, mapping
    `http` to `https` and dropping default ports.
  - **B-138 a:** no `ORIGIN_TRACED` while an `edited` or whole-subject candidate is `unavailable`.
  - **B-138 b:** no `ORIGIN_TRACED` when an `edited` candidate has an `archived_at` no later than
    the earliest copy's.
  - **B-138 c:** a `NEAR_DUP`-class candidate with `archived_at` <= the edited variant's withholds
    `LOCAL_EDIT`.
  - **B-139:** no `LOCAL_EDIT` from a candidate with a `page_image_index`.
  - **B-127:** no `ORIGIN_TRACED` when the record's subject is a video (its candidates carry a
    `keyframe`, recorded by `firstseen.py` since M4-11); `EARLIER_COPY` and `ORIGIN_AI` unchanged.
  - **B-137 (first part):** no `ORIGIN_TRACED` when the earliest copy is `mirrored`.
- `docs/EVIDENCE-RULES.md` sections 7 (`LOCAL_EDIT`, `ORIGIN_TRACED`, `EARLIER_COPY` rows), 8.0
  or 8.1 (the B-099 coverage rule), 8.3 step 5 (B-100), 9 (`PARTIAL_TIMELINE`), 10 (new
  invariants: a partial timeline never satisfies `ORIGIN_TRACED`, `ORIGIN_AI` or `LOCAL_EDIT`;
  `AUTHENTIC` never while a cited timeline shows a copy older than a time claim). The PR stays
  open for the maintainer.
- Tests: the strict xfails below become passing tests; each bullet gets a table-driven case.

## Interface

No CLI change other than `match.py`'s default. Coverage (B-099) compares paths and sha256 of the
match record's `inputs` with the latest ledger line of every recorded `irr.fetch/1` output.

## Acceptance criteria

1. These strict xfails lose their marker, each rewritten to the decided expectation where it
   asserted another one or asserts today's behaviour as a setup step (the attack and the final
   verdict assertion stay):
   `test_the_earliest_copy_does_not_depend_on_which_fetch_outputs_the_agent_passes` (B-099:
   `--fetch` still narrows the record, so the test asserts that an item citing the partial
   record gets no counting `ORIGIN_TRACED`, warning `PARTIAL_TIMELINE`, instead of a different
   earliest copy),
   `test_citing_the_earliest_copy_cannot_leave_out_what_its_record_shows[EARLIER_COPY]` (B-100),
   `test_origin_traced_waits_for_every_lookup_that_could_withhold_it` (both parameters),
   `test_a_copy_that_cannot_be_the_earliest_does_not_switch_off_the_later_edit_guard` (both),
   `test_an_edited_variant_tied_with_a_copy_gives_no_local_edit` (B-138),
   `test_a_mirrored_subject_is_not_authentic_through_its_credited_original` (B-137).
2. B-099: a record built from all fetch outputs gives `ORIGIN_TRACED` as before; adding a
   fetch output afterwards makes the same item not count (`PARTIAL_TIMELINE`) until `match.py`
   and `firstseen.py` are re-run; `EARLIER_COPY` from the partial record still counts.
3. B-100: an attributed earliest copy (archived within 24 h of the time claim's `start`) cited
   for `H:authentic`, time and place claims supported, and an uncited `near_duplicate` row of
   the same record archived in 2019 (a class that cannot be the earliest copy) against a 2026
   claim: `UNVERIFIED` with the note; the same row archived 23 h before `start`: `AUTHENTIC`.
4. B-099 scope: a later `fetch.py --url` output of a claim's news page (page items only) leaves
   the record covering the run; a `fetch.py --url` output of an image (an earlier copy fetched
   outside any candidate list) makes it partial.
5. B-107: the M3-08 C2 http/https pair is one copy listed twice: the earliest copy exists.
6. B-139: an `edited` page picture archived before every unedited copy gives no `LOCAL_EDIT`;
   the same picture named directly as an image URL still does.
7. B-127: a video subject's earliest copy with a credit gives no `ORIGIN_TRACED`; its
   `EARLIER_COPY` row against a time claim still gives `OUT_OF_CONTEXT`.
8. The tie test between `firstseen.py` and the predicate passes with the new URL comparison.
9. `cases/ooc-0001` still replays to its expected verdict.
10. `evidence-auditor` run; successful attacks become tests or backlog items.

## Out of scope

Origins and merges (M4-11), matching (M4-12), B-137's other two parts (strict xfails stay).

## Decisions

## Outcome

## Follow-ups
