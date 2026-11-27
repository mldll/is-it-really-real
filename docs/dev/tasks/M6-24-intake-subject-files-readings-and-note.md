# M6-24: Intake records of the board's subject files, every reading's AI side, the spared contradiction's note; the hold's conflict reason and refusal hint (ADR-0030 sections 13-14)

- Status: done
- Tags: none (rules decided by the maintainer on 2026-11-27, after PR #162; a maintainer-role session may merge when
  every EVIDENCE-RULES edit maps to ADR-0030 section 14, `docs/dev/WORKFLOW.md`, "Merge policy")
- Depends on: M6-22, M6-23
- Read first: ADR-0030 sections 12 and 14, wordings R-11, R-11b, R-11c; EVIDENCE-RULES section 3 (clamp (2)),
  section 7 (`C2PA_CAPTURE` and the intake tags, "a subject file of the envelope"), 8.1 step 1 (the note format);
  `scripts/irr_common/gates/intake.py`, `scripts/irr_common/board_model.strength_clamp`,
  `scripts/irr_common/board_evidence._apply_clamp`, `scripts/irr_common/board_check._unclamped`,
  `scripts/irr_common/board_rules.py` (conflict note), `scripts/irr_common/board_timeline.py` (latest intake outputs);
  `tests/adversarial/test_board_m6_22_attacks.py` (the three strict xfails)

## Goal

Close B-247, B-248 and B-249. Each needs a record written by hand; none arises in a run that `intake.py` measures.
Also B-251 and B-252 (ADR-0030 section 13, follow-ups decided by the maintainer on 2026-11-27 after PR #164): the
conflict note's reason for a pair against `NEAR_LIMIT_HOLD`, and a refusal hint that names a failed credited row.

## Deliverables

- B-247: an intake record gives tags and signs a value only for a subject file of the board
  (`board.subject.files`), not for any envelope input under `input/`; `add` and `check` agree.
- B-248: section 12.4 (a)'s AI-side check (a record carrying `C2PA_AI`, `C2PA_AI_EDIT` or `META_AI`, or read
  without exiftool or with the error note, signs no value) reads every latest intake output's reading of the cited
  subject file, not only the cited record; computed from the run, never from the agent's fields; `add` and `check`
  agree (a later reading added after the item makes `check` report it, as for the other clamp inputs).
- B-249: the conflict note names a contradiction that clamp (2) spared with its reason (e.g. "E1 contradicts C1
  with a signed value outside it, which counts as C2PA_CAPTURE"); the report shows the same text.
- B-251: in the conflict note, a pair of `ORIGIN_TRACED` or `TRACED_HOLD` against `NEAR_LIMIT_HOLD` gets its own
  reason (a held AI or edit tag: the run cannot rule the AI-labelled copy or the later edit out), not "an AI tag says
  the media is AI-generated"; pairs unchanged.
- B-252: a refused citation of a firstseen record's `/result/earliest` with no earliest copy names, in its hint,
  each failed credited row that shows `TRACED_HOLD` (`/result/candidates/<i>` and its `M<n>`) and says to cite it.
- EVIDENCE-RULES (sections 3, 7, 8.1 step 1 note format), `references/evidence-for-agents.md` if it states the
  rules; every edit mapped to ADR-0030 section 14 in the PR body.
- The three strict xfails of M6-22 and the B-251 one of M6-23 pass as plain tests (markers removed; the B-252 one
  is answered by the hint and turned into a test of it); B-247, B-248, B-249, B-251, B-252 ticked with the merged rule as
  pointer.

## Acceptance criteria

1. B-247: the hand-written envelope of `test_a_record_of_a_non_subject_input_in_a_traced_envelope_signs_no_value`
   gives the other file's record no `C2PA_CAPTURE` and no kept contradiction; the subject file's own record is
   unchanged.
2. B-248: with a second latest reading of the cited file recording `C2PA_AI_EDIT` (or `C2PA_AI`, `META_AI`, no
   exiftool), the contradiction is clamped to 2 and the verdict is not `OUT_OF_CONTEXT`; a second reading that is
   clean changes nothing.
3. B-249: the conflict note and the report name the spared item's reason; every other conflict note is unchanged.
3a. B-251: the auditor's board (a cited credited earliest copy, a failed `edited` row, an independent `LOCAL_EDIT`)
   stays `CONFLICT`, and its note names the held tag's reason, not "an AI tag"; the strict xfail is a plain test.
3b. B-252: citing `/result/earliest` of a record with a failed credited lone copy (or a tie after the outage) is
   refused with a hint naming that row's pointer; citing the row gives `CONFLICT` against `META_AI`.
4. Every existing test passes unchanged except where a test pins the old note text (record each in Decisions).
5. The `evidence-auditor` subagent run; offline only.

## Out of scope

Other intake tags' behaviour on several subject files (ADR-0028 Q3); a new tag for a signed value outside the claim
(ADR-0030 section 12.1 (c), parked).

## Decisions

- B-251 and B-252 were added to this task on 2026-11-27 (decided by the maintainer after PR #164, ADR-0030 section
  13): both touch the conflict note or the refusal path this task already changes.
- B-247: `GateContext.subject_files` (the board's `(path, sha256)`, fixed at `init`) lets `gates/intake.py` refuse a
  record of another file (`_of_subject`), for tags and for `signs_value`. The uncited reading of 8.1 step 1
  (`evaluate_uncited`) passes None and keeps reading the envelope's inputs: its tags only lower a verdict, so a
  hand-written record's AI side still stops one. I9 names the new dependency; the two tests that pin the context's
  field set name the field.
- B-248: `SignedValue` takes the run's latest outputs of the schema (`board_gates._latest_documents`); a latest
  output that cannot be read as recorded makes `signs_claim_value` False (clamp: only lowers).
  `gates/intake._other_readings_clean` reads every record of the same path and sha256: an AI side (as the
  predicate reads it), no exiftool or the error note withholds the signed value. `check` reports an item kept
  before such a reading appeared (`STRENGTH_UNCLAMPED`).
- B-249: the conflict note ends with one clause per spared contradiction named as `C2PA_CAPTURE`.
- B-251: only pairs of `ORIGIN_TRACED` or `TRACED_HOLD` against `NEAR_LIMIT_HOLD` get the hold's reason (the
  decision's scope); `C2PA_CAPTURE`'s pairs keep their reasons.
- B-252: `board_gates.register_origin_hint` / `origin_hint`; `gates/firstseen.earliest_hint` names each row
  `_traced_held` marks when the record has no earliest copy.
- After the review and audit, the maintainer decided four questions on 2026-11-27 (ADR-0030 section 14.4, the
  recommended option each time): every reading of the same bytes must pass; the uncited reading keeps reading
  every file; an unreadable latest intake output withholds every signed value; a hand edit of the subject files
  goes to the backlog (B-253). `_other_readings_clean` became `_reading_signs`, applied to the cited record and to
  every latest record with its sha256; three of the auditor's strict xfails are now plain tests.
- Tests changed because the decisions change what they pin: `test_second_file_record_is_tagged_at_its_own_index`
  (`tests/test_gates_intake.py`: a non-subject record gives no tags, B-247), the `second-reading` case of
  `test_holds_r11c_a_spared_contradiction_conflicts_only_where_h_authentic_does` (no longer spared, B-248), the
  field-set tests of `GateContext`, and the strict xfails of M6-22 (three) and M6-23 (two), now plain tests.

## Outcome

B-247: `GateContext.subject_files` and `gates/intake._of_subject` limit intake tags and signed values to the
board's subject files (the uncited reading keeps reading every file, ADR-0030 section 14.4 (b)). B-248, widened by
section 14.4 (a) and (c): a record signs a value only when every latest reading of the same bytes, under any path,
signs it (`gates/intake._reading_signs`), and not while a latest intake output cannot be read
(`board_gates._latest_documents`). B-249 and B-251: the conflict note explains a spared contradiction and gives a
pair against `NEAR_LIMIT_HOLD` the hold's reason. B-252: `register_origin_hint` and `firstseen.earliest_hint` name
the failed credited rows in a refused `/result/earliest` citation. EVIDENCE-RULES sections 3, 7, 8.1 step 1, 9 and
I9 follow. Tests: `tests/test_board_m6_24.py`, `tests/adversarial/test_board_m6_24_attacks.py` (the auditor's;
one strict `[ARCH]` xfail, B-253), and the five former strict xfails of M6-22 and M6-23.

## Follow-ups

- B-253 ([ARCH], backlog): a hand edit of `board.json`'s `subject.files` after `init` is not detected by `check`.
- Reviewer (non-blocking, kept): the B-249 clause sits right before ", so no verdict is given".
- Auditor (not attacked): place claims (same reading check as time claims) and `irr.keyframes/1` (no signed-value
  function).
