# M5-05: Board: no detector item on `H:authentic`; every latest timeline in the conflict check

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR waits for the maintainer)
- Depends on: M5-00
- Read first: `docs/decisions/0025-rule-decisions-from-m4.md` sections 1, 2 and 7;
  `docs/EVIDENCE-RULES.md` sections 4, 7 ("Rows near a limit"), 8.1 and 8.3 step 5;
  `docs/decisions/0023-provenance-rule-decisions-from-m3.md` section 3.8 (B-100);
  `skills/is-it-really-real/scripts/irr_common/board_gates.py` (`detector_targets`),
  `board_evidence.py` (`check_detector_rules`), `board_check.py` (`_timeline_copies`,
  `CheckResult.run_facts`), `board_rules.py` (`RunFacts`, the conflict check),
  `outputs.py` (`latest_records`); `tests/adversarial/test_board_m4_07_attacks.py`,
  `tests/adversarial/test_board_m4_14_attacks.py`

## Goal

Two board rules decided in ADR-0025. (1) A `detector` item never has target `H:authentic`, so no
renamed forensic family or copied map can take a correct `AUTHENTIC` away (B-156). (2) At verdict
time, the conflict-side tags (`ORIGIN_AI`, `LOCAL_EDIT`, `NEAR_LIMIT_HOLD`) of every latest
recorded `irr.firstseen/1` output of the run count in the conflict check, cited or not, so an
agent cannot hide a conflict by not citing a pointer (B-183). Both only refuse or lower.

## Deliverables

- `irr_common/board_gates.py` / `board_evidence.py`: the kind rule in `check_detector_rules`
  (add time and `check`, code `DETECTOR_TARGET`).
- `irr_common/board_check.py`: the run's latest firstseen outputs read at `check`/`verdict` time;
  their conflict-side tags passed through `RunFacts` (an additive field, e.g.
  `uncited_conflict_tags`: tag, file, pointer).
- `irr_common/board_rules.py`: 8.1 step 1 reads those tags with the cited ones; the verdict notes
  name the file and pointer of a tag that was read uncited.
- `docs/EVIDENCE-RULES.md` sections 4 and 8.1 (and invariant I17's wording); ADR references.
- Tests: the B-156 strict xfail turned into a passing test; new tests below.

## Interface

- Refusal text (exit 2): `a detector item cannot have target H:authentic (ADR-0025 section 1)`.
- `check --json`: the uncited conflict tags listed with file and pointer (additive).
- Verdict note for a conflict found this way:
  `conflict: <TAG> in <file> at <pointer> (not cited) against <TAG> (<evidence id>)`.

## Acceptance criteria

1. `test_a_renamed_forensic_family_cannot_take_authentic_from_a_signed_capture` passes without
   `xfail`: both items are refused at add time, the verdict stays `AUTHENTIC`.
2. A `detector` item of any family (also `pixel-stats`, `ai-detector:x`) supporting or
   contradicting `H:authentic` is refused at add time (exit 2) and reported by `check` on an
   older board as `DETECTOR_TARGET`. Existing tests that file such an item change their target
   (named in Decisions).
3. `observed` and `inferred` items citing `aigen/plugin-input/` keep their current behaviour
   (ADR-0025 section 2): a test pins it.
4. A signed capture plus a latest firstseen record whose earliest copy carries an AI statement:
   `CONFLICT` when the record is cited at `/result/earliest`, at another pointer, or not cited;
   the note names the file and pointer.
5. The same for an `edited` candidate that gives `LOCAL_EDIT` against `C2PA_CAPTURE` (its only
   conflict pair in 8.1 step 1), and for a record that gives `NEAR_LIMIT_HOLD`.
6. Only the latest ledger line of each firstseen output counts: a superseded record in the run
   lowers nothing. A latest record that is not a traced output (untraced, another run's copy)
   counts too, since it can only lower; its tags are evaluated with no target claim value
   (`claim_value=None`, target `H:authentic`), as the conflict check needs no claim. A latest
   ledger line of `irr.firstseen/1` whose file is missing, holds other bytes than the ledger
   records, or is reached through a link is a predicate error (8.3 step 0, `UNVERIFIED`) with a
   note naming the file, as 8.0 treats unreadable fetch outputs: deleting or editing an uncited
   timeline never removes a conflict. A latest record that does not validate is a predicate error (step 0).
7. The uncited tags never raise a verdict and never satisfy a gate (property test over generated
   boards: adding an uncited timeline never moves a verdict from `CONFLICT`/`UNVERIFIED` to a
   stronger one).
8. The `evidence-auditor` runs on the change; its successful attacks become tests.

## Out of scope

Other uncited tags (`EARLIER_COPY` is B-100's rule already); changes to firstseen predicates.

## Decisions

## Outcome

## Follow-ups
