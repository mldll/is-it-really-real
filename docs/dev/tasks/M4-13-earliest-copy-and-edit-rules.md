# M4-13: Board: the earliest copy and the edit tags after M3 (ADR-0023 section 3)

- Status: done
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

- **How the run facts reach the verdict.** `board_check` computes them and `CheckResult` carries
  them: the `PARTIAL_TIMELINE` warnings (with evidence IDs, like `PREDICATE_ERROR`) and a new
  additive field `timeline_copies` (the dated `NEAR_DUP`-class candidates of every cited
  `irr.firstseen/1` record, also in `check --json`). `CheckResult.run_facts` turns both into a
  `board_rules.RunFacts`, the new fourth argument of `derive_verdict` (default: none), so
  `board_rules` stays pure. Pipeline test helpers that pass `predicate_errors` now pass
  `run_facts` too.
- **Partial timelines in `board_rules`.** `_View.tags_of` (gates) drops `ORIGIN_TRACED`,
  `ORIGIN_AI` and `LOCAL_EDIT` of a partial item; `shown_tags_of` keeps every tag for the
  conflict check and for the origins excluded from AI corroboration (a partial `ORIGIN_AI` page
  still cannot corroborate itself). The `not counted:` note names the record and the remedy.
  `PARTIAL_TIMELINE` is raised only for an item that carries one of the three tags; an item with
  `EARLIER_COPY` or `NEAR_DUP` only gets no warning.
- **Which fetch outputs must be covered** (`outputs.uncovered_fetch_outputs`): those
  `recorded_fetch_results` returns (latest ledger line, current bytes, this run, a valid result)
  that hold an image item with outcome `fetched` **and a body**, exactly what `match.py`
  compares; requiring an item without a body would make a record partial forever. An output that
  changed since it was recorded lists nothing (as for derived origins); `match.py` refuses it
  anyway. With no such output in the run the rule holds trivially (a record written without a
  match input, as in the predicate unit tests, then covers it). A malformed ledger counts as not
  covered.
- **B-100 note.** One `missing:` note per time claim with a value, naming the earliest
  qualifying copy (by `archived_at`, file, candidate number); it is part of what `AUTHENTIC`
  misses, so it appears among the `missing:` notes of the `UNVERIFIED` verdict. Every cited
  record counts, whatever the citing item's kind (it only lowers a verdict); the margin is
  `EARLIER_COPY`'s, moved to `firstseen_model.EARLIER_COPY_MARGIN` for both.
- **B-107 helper shared.** `firstseen_model.tie_url` is used by `firstseen.py` and the
  predicate, so they cannot disagree on the spelling; a URL whose port does not parse is
  compared as written. Only scheme and default port are normalised (host case and paths are
  not), as decided.
- **B-127, B-137 on old records.** A record written before M4-11 has `keyframe` and `mirrored`
  null; null is read as "still image" and "upright" (such records also lack
  `page_origin_basis`, so they give no `ORIGIN_TRACED` anyway).
- **B-138 a scope.** "Whole-subject candidate" is a candidate that could be the earliest copy
  (`identical`, `recompressed`, `resized`, `crop` covering the subject); an `unavailable`
  `near_duplicate`, partial crop or `different` row does not withhold `ORIGIN_TRACED`.
- **`firstseen.py` rules check.** With `match.py` reading every fetch output, page-only outputs
  (a claim's news page) become match inputs; `firstseen.py` now compares the statement-rules
  hash only across the fetch outputs its candidates come from (all when there is none), since
  page-only outputs give no candidate statements.
- **Audit fixes (evidence-auditor, `tests/adversarial/test_board_m4_13_attacks.py`).**
  Coverage fails closed: every latest `irr.fetch/1` ledger line is read directly (a hard link
  no longer hides it), and one that is missing, changed or malformed must be listed with its
  ledger bytes (`outputs._required_fetch_output`); an intact output of another run is not
  required (`match.py` refuses it). A cited `irr.firstseen/1` record that does not validate is a
  `PREDICATE_ERROR` at any pointer or none (its B-100 copies are unknown). `irr.firstseen/1`
  timestamps must be real calendar times (`firstseen_model.UtcTimestamp`; `2009-02-30` crashed
  `check` before). `tie_url` works on the string, with no URL parser, so an empty `?` or `#`, a
  tab or a newline is kept (only scheme and an exact default port change).
- **`test_an_equal_archive_time_is_not_earlier`** (M3-06) asserted the tie rule ADR-0023 section
  3.4 reverses; renamed `test_an_equal_archive_time_withholds_local_edit` with the decided
  expectation.

## Outcome

Board rules over the run in `irr_common/board_check.py` (`PARTIAL_TIMELINE`, cited timeline
copies, `CheckResult.run_facts`), `irr_common/outputs.py` (`uncovered_fetch_outputs`, fail
closed) and `irr_common/board_rules.py` (`RunFacts`; partial tags conflict-only; B-100 withholds
`AUTHENTIC`); predicate guards in `irr_common/gates/firstseen.py`, the shared `tie_url` and real
timestamps in `irr_common/firstseen_model.py`; `match.py` reads every recorded fetch output by
default. Tests: `tests/test_board_timeline.py`, `tests/adversarial/test_board_m4_13_attacks.py`;
the six strict xfails of AC1 pass. Deviation: `firstseen.py` compares the rules hash only across
its candidates' fetch outputs (Decisions).

## Follow-ups

- [ARCH] (audit) A fetch output re-written to the same path after the older copy went offline
  (`fetch.py` with the same URL list once the picture answers 404) no longer holds a fetched
  image, so a subset timeline covers the run again, although `pages/images/` still holds the
  picture; should coverage read every fetch path ever recorded, or every fetched image file?
  Strict xfail `test_destroying_the_older_fetch_output_makes_a_subset_timeline_count
  [refetched-offline]` - by: M4-99 (maintainer decision).
- [ARCH] (audit) B-100 reads only dated copies and B-138 a waits only for `edited` or
  whole-subject candidates: a `near_duplicate` or partial crop whose lookup failed may be older
  than the claim, yet the timeline gives a counting `ORIGIN_TRACED` and `AUTHENTIC`; should an
  `unavailable` `NEAR_DUP`-class candidate of a cited timeline withhold `AUTHENTIC` while the
  board has a time claim with a value? Strict xfail
  `test_a_failed_lookup_of_a_near_duplicate_hides_an_older_copy_from_b100` - by: M4-99
  (maintainer decision).
- (audit) Usability: a run needing more than `MAX_MATCH_CANDIDATES` (or
  `MAX_TIMELINE_CANDIDATES`) must split `match.py` calls, and every split timeline is then
  partial for good; `match.py` without `--fetch` exits 2 as soon as one recorded fetch output
  changed. Revisit with real M6 runs - by: M6-00.

- (reviewer) The B-099 coverage rule requires a fetched image item **with a body**, which ADR-0023
  section 3.1 does not say (Decisions); the maintainer's check of the EVIDENCE-RULES 8.0 text
  should confirm it. It changes nothing while `fetch.py` writes a body for every `fetched` item.
- (reviewer) `uncovered_fetch_outputs` skips fetch outputs whose bytes changed after they were
  recorded (or no longer validate), so editing a run file can make a partial timeline count as
  covering again; `match.py` then refuses the run. Editing run files is a separate threat
  (I5 covers cited files only); candidate backlog line - by: any.
- (reviewer) Test helpers that call `derive_verdict(board, tags)` without `run_facts` (e.g.
  `tests/test_board_detectors.py`, `tests/test_aigen.py`, the M4-04 and M4-07 attack files) do
  not model the `verdict` path for B-099/B-100; a firstseen board added there later would skip
  both rules. A shared `verdict_of(run)` helper in `tests/conftest.py` would close it - by: any.
