# M2-13: C2PA summaries of real files: capitalised actions and manifest-less ingredients

- Status: done
- Tags: none
- Depends on: M2-08
- Read first: `docs/dev/validation/M2-08-validate-intake.md` ("Follow-ups"),
  `irr_common/c2pa_read.py` (`_summarise`, `_deltas`), `irr_common/untrusted.py` (`ACTION_RE`),
  `irr_common/gates/intake.py`, `docs/EVIDENCE-RULES.md` section 7

## Goal

No C2PA tag comes from a summary that intake cut or partly refused (M2-07), so a false `dropped`
can cost tags on genuine files. M2-08 found two causes on real files; neither file lost a tag,
because one is an AI edit and the other is only `Valid`. After this task a store counts as
incomplete only when a value was really refused or cut, or when a failure has nowhere else to go.

- A Pixel 10 Pro photo re-signed by Google Photos has the action `c2pa.adjustedColor`, which
  `ACTION_RE` (`^[a-z0-9_.]{1,64}$`) refuses.
- A Photoshop export has a `componentOf` ingredient without a manifest. Its entry in
  `ingredientDeltas` carries no failure, but `_summarise` takes deltas only for ingredients with a
  manifest and counts the rest as `dropped` (`c2pa_read.py`, the line after "Deltas no summarised
  ingredient took").

The cost, from `gates/intake.py`: `C2PA_AI` needs a whole summary and `META_AI` does not cover a
`Trusted` store without failure codes, so a `Trusted` AI picture with such a value gets no AI tag
at all.

## Deliverables

- `irr_common/untrusted.py`: `ACTION_RE` accepts capitals.
- `irr_common/c2pa_read.py`: a delta without failures, of an ingredient that names no manifest, is
  not counted as `dropped`. A failing delta stays counted: the gates read `dropped`, `truncated`
  and each manifest's own codes, never the store's `failure_codes`, so `dropped` is what keeps a
  failing part of a `Trusted` store from giving a C2PA tag.
- Tests on synthetic stores in `tests/test_irr_common_c2pa.py` and `tests/test_gates_intake.py`. No
  real media is committed: the M2-08 inputs stay local (`docs/dev/validation/README.md`).
- The `evidence-auditor` subagent runs on the change, because it decides what reaches the gates.

## Interface

- `ACTION_RE = r"^[A-Za-z0-9_.]{1,64}$"`. No field changes in `irr.intake/1`.

## Acceptance criteria

1. A store with the action `c2pa.adjustedColor` gives `dropped == 0` and lists the action under
   that name.
2. An action name outside the pattern (a space, a control character, more than 64 characters) is
   still refused and counted in `dropped`.
3. A store with an ingredient that names no manifest and a delta without failures gives
   `dropped == 0`.
4. A delta with a failure code, for an ingredient that names no manifest, stays in `dropped` and
   its code in the store's `failure_codes`, so a `Trusted` store gets no C2PA tag. Tested through
   `_summarise` and the gate.
5. A delta with an unexpected URI, for an ingredient that is not summarised, or for an ingredient
   that names a manifest missing from the store, is still counted in `dropped`.
6. Through `_summarise` and the gate, from a store that holds the delta: a `Trusted` AI store with
   a `componentOf` ingredient that names no manifest gets `C2PA_AI`, and one with a capitalised
   action gets it too.
7. Capitals carry no meaning of their own: `c2pa.Created` does not count as `c2pa.created`, in the
   gates or in any other match on action names.

## Out of scope

The interim trust list, expired certificates, and `docs/EVIDENCE-RULES.md`: the rule that a cut or
refused summary gives no C2PA tag stays as it is. Other M2-08 follow-ups are in
`docs/dev/tasks/M2-08-validate-intake.md`.

## Decisions

- **Which deltas are exempt.** A delta leaves `dropped` only when it is well formed
  (`validationDeltas` is an object, `success` and `failure` are lists or absent), has no
  failures, and its key (parent label, ingredient label) belongs to an ingredient with a string
  label and no `active_manifest`, which no ingredient naming a manifest shares. The
  `evidence-auditor` found the last two conditions missing in the first version: a malformed
  `failure` read as empty, and a manifest-less sibling with the same label hid the delta of an
  ingredient naming a missing manifest; both gave `C2PA_AI` or `C2PA_CAPTURE` with `dropped == 0`.
  Its tests are in `tests/adversarial/test_board_m2_13_attacks.py`. The rationale is in the
  comment above the count in `c2pa_read._summarise`.
- **Capitals are matched exactly.** Every match on action names (`gates/intake.py`,
  `intake.generative_edit`, `intake_model.signed_capture_spans`, the created time in
  `intake.md`) compares with `==`; `c2pa.Created` is an edit action with no signed capture time.

## Outcome

- `ACTION_RE` accepts capitals (`irr_common/untrusted.py`); `c2pa.adjustedColor` is listed and
  not counted in `dropped`.
- `c2pa_read._summarise` no longer counts a clean, well-formed delta of a manifest-less
  ingredient in `dropped`; failing, malformed, unattributed and shared-key deltas still count.
- Tests: `tests/test_irr_common_c2pa.py` (AC 1-5, 7), `tests/test_gates_intake.py` (AC 4, 6, 7,
  through `_summarise` and the gate), `tests/adversarial/test_board_m2_13_attacks.py`. No field
  of `irr.intake/1` changed.

## Follow-ups

- `docs/dev/tasks/M2-03-c2pa.md` still quotes the lowercase `ACTION_RE`; the spec is deleted at
  M2-99, so nothing to carry - by: M2-99.
- `_status_lists` reads a malformed status list as empty for deltas taken by an ingredient with a
  manifest and for `activeManifest.failure` (before M2-13 too); count a malformed list as refused
  (`dropped`) - by: any.
- The recorded `validation_status` / `validation_results` of an ingredient without a manifest are
  never read (before M2-13 too); decide whether a recorded failure there should reach
  `failure_codes` or `dropped` - by: M3-00.
