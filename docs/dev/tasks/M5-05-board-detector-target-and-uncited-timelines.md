# M5-05: Board: no detector item on `H:authentic`; every latest timeline in the conflict check

- Status: done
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

- **Rule order (B-156).** The kind rule is step 4 of `check_detector_rules`, after the family
  and declared-family checks and before the family/file targets, so its message is the
  interface text whatever the family. It runs before item rules: a weather item with target
  `H:authentic` is now refused as `DETECTOR_TARGET` (not `CONTEXT_RULE`); `check` on an older
  board reports both.
- **Existing tests whose detector item targeted `H:authentic`** (AC2): the weather attacks of
  `tests/adversarial/test_board_m5_01_attacks.py` accept `DETECTOR_TARGET` for that target
  (`held_to_the_rule`, `expected_codes`); `tests/test_board_context.py` moves the two
  `H:authentic` rows into `test_target_h_authentic_is_refused_first_as_detector_target` and the
  copy test uses `H:manipulated`; `tests/test_board_detectors.py`
  `test_watermark_ai_conflicts_with_a_capture_tag` files its detector row on `H:manipulated`;
  `tests/test_board_cli_check_verdict.py` `test_scenario_weak_only` files the weak item citing
  the capture tag as `inferred`; `tests/test_board_invariants.py` `make_item` moves a generated
  detector item on `H:authentic` to `H:manipulated` and I8 uses `H:manipulated` for kind
  `detector`. The B-156 strict xfail in `test_board_m4_07_attacks.py` is now a passing test.
- **Existing tests whose detector item targeted a claim** (amendment A1): moved to
  `H:manipulated`, the test's subject being origins, families or groups, not the target:
  `test_board_m3_09_attacks.py` (typed origin on a fetched page), `test_board_m4_07_attacks.py`
  (strength-1 watermark conflict), `test_board_context.py` (item rules per schema),
  `test_board_detectors.py` (five origin and family tests), `test_board_fetched_files.py`
  (three origin tests), `test_board_traced_outputs.py` (one group per family),
  `test_board_invariants.py` (`make_item` and I14); `test_board_gates.py`'s context test files
  its C2 item as `computed`. Two weather tests of `test_board_m5_01_attacks.py` compare weather
  with "any other detector item" on a claim: the comparison item now cites an `irr.test/2`
  envelope with a permissive stand-in item rule (`permissive_detector_file`).
- **Existing tie tests** (amendment A3): four tests whose tied copies include an AI statement
  asserted no tag at `/result/earliest`; they now expect `NEAR_LIMIT_HOLD` (still no origin
  tag, still independent of import order): `test_board_m3_13_attacks.py` (two),
  `test_board_m3_06_attacks.py` (import order), `test_board_m4_14_attacks.py`
  (`test_no_hold_without_a_flagged_row`, whose tie case moved to an assert of the hold).
  Amendment A5: `test_board_m3_13_attacks.py`
  `test_origin_traced_waits_for_every_lookup_that_could_withhold_it[ai-labelled]` now expects
  `NEAR_LIMIT_HOLD` where its AI-labelled copy's lookup failed.
- **Where the run is read (B-183).** A new module `irr_common/board_timeline.py`
  (`run_timeline_tags`) reads every latest `irr.firstseen/1` ledger line; `board_gates.
  evaluate_uncited` runs the registered predicates at a pointer with target `H:authentic` and no
  claim value, without the traced-output check (AC6: untraced and other-run records count).
  `outputs.recorded_bytes` reads a recorded output under the cited-file rules (no symlink or
  junction on the path, one hard link, size limit, the ledger's sha256); a second hard link is
  a predicate error like a symlink.
- **No duplicates.** An uncited tag is dropped when an item of the board already shows the
  same tag at the same file and pointer (the cited form of the note covers it); a cited item
  without tags (an untraced record) does not drop it.
- **Run-level predicate errors** are `TimelineError` (file, reason) in `RunFacts` and
  `CheckResult.timeline_errors`, warned as `PREDICATE_ERROR` without an evidence ID. A ledger
  that cannot be read is one `TimelineError` for `.irr/outputs.jsonl` (fails closed). A record
  whose `rules_sha256` is not the installed tables' gives no tags and no error, as when cited.
- **Note format.** Each uncited tag adds a part `<TAG> in <file> at <pointer> (not cited)
  against <capture tag> (<ids>); <why>` to the conflict note; `NEAR_LIMIT_HOLD` against
  `C2PA_CAPTURE` appears once per pair, as for cited items.
- **Verdict inputs.** Uncited timelines are not added to the verdict envelope's `inputs`
  (board and cited files), as B-099 reads every fetch output without listing it.

## Outcome

- `board_evidence.check_detector_rules` refuses every `detector` item on `H:authentic`
  (`DETECTOR_TARGET`, add time and `check`); the B-156 xfail passes.
- New `irr_common/board_timeline.py` reads every latest `irr.firstseen/1` output of the run;
  `board_gates.evaluate_uncited` and `outputs.recorded_bytes` support it. Uncited
  `ORIGIN_AI`/`LOCAL_EDIT`/`NEAR_LIMIT_HOLD` feed 8.1 step 1 through `RunFacts.uncited_tags`;
  unreadable, invalid or overwritten records are `TimelineError`s (8.3 step 0).
- `check --json` gains `uncited_conflict_tags` and `timeline_errors`. EVIDENCE-RULES sections 4,
  8.1, 8.3, 9, I14c, I17 and ARCHITECTURE updated. Beyond the spec: a firstseen output
  replaced by another schema's output is a predicate error too; and the ADR-0025 amendment of
  2026-11-17 (A1 detector items on claims only through an item rule, A2 weak items may lower
  `AUTHENTIC`, A3 a tie with an AI statement holds, A4 a contradiction never lifts the doubt
  on `AUTHENTIC`, A5 an AI copy whose lookup failed holds), decided during this task.

## Follow-ups

- Decided by the maintainer on 2026-11-17 and implemented in this task (ADR-0025 amendment):
  B-190 (A1, `check_detector_rules` step 6: a `detector` item targets a claim only when the
  cited schema has an item rule, `board_gates.has_item_rule`), B-191 (A2, kept: the xfail is a
  passing test, the rule text reads "detector items"), B-192 (A3, `gates/firstseen.py`
  `_tie_holds_ai`: a tie with an AI statement shows `NEAR_LIMIT_HOLD` at `/result/earliest`).
  The three strict xfails pass as tests of the decided behaviour.
- The `evidence-auditor` (AC8) found no attack on the new rules that succeeds against the code;
  its 70 tests are `tests/adversarial/test_board_m5_05_attacks.py`. Three attacks the rules as
  written allow are strict `[ARCH]` xfails, filed as B-190 (detector items contradicting a
  claim the signed capture supports), B-191 (`observed` items on a forensic map against
  `H:authentic`) and B-192 (a tie for the earliest copy hides an AI statement; a predicate
  change, out of scope here).
- A second `evidence-auditor` run on the ADR-0025 amendment found no attack that succeeds
  against the code (section (c) of the attack file); three attacks the rules allow are strict
  `[ARCH]` xfails, filed as B-193 (a renamed detector contradicting `H:manipulated` or
  `H:ai_generated` lifts the 8.1 step 4 block), B-194 (the same with a weak item; the A2 text
  is corrected to say so) and B-195 (an AI copy whose lookup failed, sibling of B-192). They
  predate M5-05. Decided by the maintainer the same day and implemented here (amendment A4:
  `board_rules.supporting_ratios`, 8.1 step 4 compares the supporting evidence of
  `H:manipulated` and `H:ai_generated` only, closing B-193 and B-194; A5:
  `gates/firstseen.py` `_unavailable_holds_ai`); the three xfails pass as tests.
- A third `evidence-auditor` run on A4 and A5 (section (d) of the attack file) found no attack
  that succeeds against the code; one sibling gap the rules allow is a strict `[ARCH]` xfail,
  filed as B-196 (an `edited` row of unknown order gives no `LOCAL_EDIT` and no hold).
- Its minor finding is fixed: the step 0 note reads "cited or not" (a broken record may also be
  cited).
- The `reviewer` found nothing blocking. Fixed from its notes: stated gaps (B-190, B-191, B-192, a
  hand-removed ledger line) next to the rules in EVIDENCE-RULES sections 4, 8.1 and I17; the
  refusal text checked for every family and file; the `verdict` help says check reads the
  run's fetch and timeline outputs; a `TimelineError` reason is cut to 200 characters.
