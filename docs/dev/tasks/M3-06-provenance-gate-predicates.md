# M3-06: Gate predicates `NEAR_DUP`, `LOCAL_EDIT`, `EARLIER_COPY`, `ORIGIN_TRACED`, `ORIGIN_AI`

- Status: done
- Tags: none
- Depends on: M3-03, M3-04, M3-09, M3-10
- Read first: `docs/decisions/0016-matching-timeline-and-provenance-tags.md` (sections 1-3),
  `docs/decisions/0007-gate-items-and-tag-inputs.md`, `docs/EVIDENCE-RULES.md` (sections 7,
  8.0-8.2, 10), `irr_common/gates/intake.py` (the M2 predicate as a model),
  `irr_common/match_model.py`, `irr_common/firstseen_model.py`, `docs/TESTING.md` ("Gate
  predicates in tests")

## Goal

The board computes the five provenance tags from cited `irr.match/1` and `irr.firstseen/1`
records exactly as ADR-0016 defines them. From here a recycled photo can reach `OUT_OF_CONTEXT`
(`EARLIER_COPY`), an edited copy of an archived original `MANIPULATED` (`LOCAL_EDIT`), an
attributed earliest copy `AUTHENTIC_CAPTURE` (`ORIGIN_TRACED`), and an earliest copy labelled
as AI-made, with corroboration, `AI_GENERATED` (`ORIGIN_AI`).

## Deliverables

- `irr_common/gates/match.py`: predicate for `irr.match/1`: `NEAR_DUP` at
  `/result/candidates/<i>` when the candidate's class is `identical`, `near_duplicate`,
  `resized`, `recompressed` or `crop`.
- `irr_common/gates/firstseen.py`: predicate for `irr.firstseen/1`:
  - at `/result/candidates/<i>`: `NEAR_DUP` (same classes); `EARLIER_COPY` when the class is a
    `NEAR_DUP` class, `archived_at` is set, and the target is a time claim with a value whose
    `start` minus 24 hours is after `archived_at` (B-043; any other target: none);
    `LOCAL_EDIT` when the class is `edited`, `archived_at` is set and no `NEAR_DUP`-class
    candidate of the same record has an earlier `archived_at`;
  - at `/result/earliest`: `ORIGIN_AI` when `ai_statements` is non-empty; `ORIGIN_TRACED` when
    `attributions` is non-empty and `ai_statements` is empty.
  - No tags from a record whose `rules_sha256` differs from the installed rule files (ADR-0016
    consequences; a skill update under a run is `GATES_CHANGED`), nor at any other pointer.
- Both predicates validate the cited object with the result model (a record that does not
  validate is a predicate error, ADR-0012) and check that the cited envelope traces to the
  subject (as every predicate input does, M2-11).
- `docs/EVIDENCE-RULES.md`: nothing beyond M3-10 (the rows are final there); ARCHITECTURE `gates/`
  row lists the new modules.
- Tests `tests/test_gates_match.py`, `tests/test_gates_firstseen.py`: table-driven on records
  written with `RunDir.write_output`; one end-to-end test per verdict through `board.py init` →
  `intake.py` → recorded `fetch.py` → `match.py` → recorded `firstseen.py` → `board.py evidence
  add` → `board.py verdict` (offline fixtures).

## Interface

`EARLIER_COPY` time comparison: `archived_at < claim.start - timedelta(hours=24)`, both UTC,
compared exactly (`archived_at` is a CDX timestamp to the second).

## Acceptance criteria

1. Each class yields or withholds `NEAR_DUP` as in the table; `edited`, `different` and
   `undecodable` never do.
2. `EARLIER_COPY`: archived 24 h + 1 s before `start` → tag; exactly 24 h → none; no
   `archived_at` (only a declared page date) → none; target a time claim without a value, a place
   claim, or a hypothesis → none.
3. `LOCAL_EDIT`: an `edited` candidate archived before every `NEAR_DUP` copy → tag; a `NEAR_DUP`
   copy archived earlier → none; undated → none; cited through `irr.match/1` → never.
4. `ORIGIN_TRACED` / `ORIGIN_AI` from `/result/earliest`: attribution only → `ORIGIN_TRACED`;
   AI statement (with or without attribution) → `ORIGIN_AI` only; neither → none; `earliest:
   null` → none.
5. A record whose `rules_sha256` differs from the installed files yields no tags; changing a
   rule file after adding an item gives `GATES_CHANGED`.
6. Called directly (the board refuses such items earlier, `ORIGIN_UNRESOLVED`, M3-09), the
   predicate yields no tags and no warning at pointers other than the documented ones
   (`/result`, `/result/candidates`, a field inside a candidate); a malformed candidate at a documented pointer is a
   predicate error and the verdict `UNVERIFIED`.
7. I9 holds for both schemas (the Hypothesis test of I9 gains `irr.match/1` and
   `irr.firstseen/1` records).
8. End to end (offline, synthetic fixtures and recorded responses): an earlier archived
   near-duplicate cited against a time claim → `OUT_OF_CONTEXT` (`medium`); an archived edited
   original cited for `H:manipulated` → `MANIPULATED`; an attributed earliest copy plus a
   supported time and place claim → `AUTHENTIC`; an earliest copy with an AI statement plus
   another outside origin → `AI_GENERATED`, without it → `UNVERIFIED`.
9. `board.py` imports no OpenCV, numpy or Pillow when loading the predicates (subprocess check
   of `sys.modules`).
10. `evidence-auditor` run; successful attacks become tests.

## Out of scope

`FACTCHECK_MATCH` (M5), `C2PA_AI_EDIT` (M3-11), regression case files (M3-07).

## Decisions

- **Rules hash.** `gates/firstseen.installed_rules_sha256()` hashes `data/ai-statements.json`
  and `data/attribution-rules.json` concatenated in that order, as `fetch.load_rules()` does.
  `board.py` cannot import `fetch.py`, because of httpx, so a test pins the two values equal.
  The hash is cached per path, modification time and size, like the intake predicate's AI-rules
  hash.
- **Validation.** The firstseen predicate validates the whole `result` (`FirstseenResult`),
  because `LOCAL_EDIT` reads the record's other candidates. The candidate at the pointer must
  equal the validated candidate at that index (a mismatch is a predicate error).
- **Equal archive times.** For `LOCAL_EDIT`, "earlier" is strict: a `NEAR_DUP` copy archived at
  the same second as the edited variant does not withhold the tag.
- **Tracing.** Tracing to the subject is checked by `board_gates` before any predicate runs
  (M2-11), so the predicates do not repeat it.
- **Test helpers.**
  - `tests/gate_records.py` holds the shared helpers: a run with C1 time with a value, C2 time
    without a value, C3 place, C4 event; and records evaluated as `check` does.
  - The I9 property test for both schemas varies every agent-chosen field and the claims'
    wording (`test_i9_provenance_tags_ignore_the_agents_choices`).
- **End-to-end tests** (`tests/test_provenance_end_to_end.py`) run the real scripts:
  - `revsearch.import_results`, then `fetch.run_fetch` on a `MockTransport` (pages with a meta
    author or an AI statement);
  - `match.run_match` (OpenCV on the synthetic fixtures), then `firstseen.run_firstseen` on a
    fake CDX server;
  - the board CLI.

  The AUTHENTIC case supports its time and place claims with `read` items quoting two fetched
  pages of two sites.

- **Backlog items due "by: M3-06" (reviewer).**
  - B-094 moved to M4-00: no production schema is affected yet.
  - B-096, B-097 and B-099 ([ARCH]) stay open for the maintainer, moved to M3-08. B-099 now
    has an effect: the agent's choice of fetch outputs can select the earliest copy and so
    `ORIGIN_TRACED`/`ORIGIN_AI`.
- **Audit fixes.**
  - `EARLIER_COPY` compares `start - archived_at > 24 h`: `start - 24 h` overflowed for a claim
    in year 1, which made the claim value alone a predicate error.
  - The tags at `/result/earliest` require `earliest` to be the record's own earliest copy:
    recomputed from the candidates by ADR-0016 section 2, with its candidate's URLs and
    statements. Any other value is a predicate error.
  - `TimelineCandidate` requires `archived_at` exactly when `archive_status` is `found`, so a
    self-contradicting record is a predicate error.
- **Review fixes.**
  - `thaw` moved to `board_gates`.
  - A board-level test that a malformed record holds the verdict.
  - Confidence and claim statuses asserted in the end-to-end tests.

## Outcome

- **Predicates:** `irr.match/1` gives `NEAR_DUP`. `irr.firstseen/1` gives `NEAR_DUP`,
  `EARLIER_COPY` and `LOCAL_EDIT` at candidates, and `ORIGIN_AI` or `ORIGIN_TRACED` at
  `/result/earliest`. No tags with other statement rules.
- **Tests:**
  - table tests, I9 for both schemas, and the `GATES_CHANGED` and import checks;
  - an end-to-end verdict per tag through the real scripts (`OUT_OF_CONTEXT` medium,
    `MANIPULATED`, `AUTHENTIC`, `AI_GENERATED` with corroboration and `UNVERIFIED` without);
  - the audit: 3 real gaps fixed, 3 rule questions as strict xfails (B-100 to B-102), and the
    other attacks hold.

## Follow-ups

- **B-100 to B-102** ([ARCH], M3-08); B-096, B-097, B-099 (M3-08); B-094 (M4-00).
- **Cache trust:** cached Wayback answers under `--offline` are trusted like ledger lines
  (auditor note; covered by ADR-0011's threat model unless the maintainer decides otherwise).
- **One archive, two origins:** two archived copies on two sites cited from one firstseen
  record count as two origins, although both dates come from one archive (a resolver decision,
  ADR-0015).
