# M4-08: Intake: retired and composite source types, malformed action templates

- Status: ready
- Tags: none
- Depends on: M4-00 (ADR-0022 accepted)
- Read first: `docs/decisions/0022-intake-source-type-and-template-revisions.md`,
  `docs/decisions/0017-intake-gate-revisions.md` (section 1), `docs/EVIDENCE-RULES.md`
  (section 7, "Intake tags"), `irr_common/c2pa_read.py` (`_actions`), `irr_common/c2pa_trust.py`,
  `irr_common/gates/intake.py`, `data/c2pa/source-types.json`, `data/c2pa/README.md`

## Goal

Intake reads the IPTC source types as the vocabulary stands after its 2024-09-17 revision and
refuses malformed action templates, as ADR-0022 decides: `minorHumanEdits` no longer keeps
`C2PA_CAPTURE`, `compositeSynthetic` on the chain is a generative edit, the other composite terms
block capture without an AI tag, a template without a string `action` withholds tags instead
of typing every action, and a record made with another source-type table gives no tags.

## Deliverables

- `data/c2pa/source-types.json`: `version` 2; `capture_compatible` without `minorHumanEdits`;
  `ai_involved` with `compositeSynthetic`; new set `known_other` (`composite`,
  `compositeCapture`, `minorHumanEdits`, `humanEdits`, each with a one-line meaning in a
  `notes` map); `source` names ADR-0022.
- `irr_common/c2pa_trust.py`: `SOURCE_TYPE_SETS` gains `known_other`; `source_types_sha256()`.
- `irr_common/c2pa_read.py` `_actions`: a template whose `action` is not a string is counted in
  `dropped` and sets no default (its source type still enters the store's source types).
- `intake.py` / `intake_model.py`: `tools.source_types_sha256` recorded; `intake.md` names a
  `known_other` term with its meaning.
- `irr_common/gates/intake.py`: no tags from a record whose `tools.source_types_sha256` is
  missing or differs from the installed table.
- `docs/EVIDENCE-RULES.md` section 7 ("Intake tags": the sets, the template rule, the hash);
  `data/c2pa/README.md`; `docs/decisions/0017-intake-gate-revisions.md` gets an "Amended by
  ADR-0022" line.
- Tests in `tests/test_irr_common_c2pa.py`, `tests/test_gates_intake.py`, `tests/test_intake.py`
  on the synthetic signed fixtures (generated CA, as M2-03/M3-11).

## Interface

No CLI change. The new record field: `tools.source_types_sha256: str` (64 hex), required for
tags.

## Acceptance criteria

1. A trusted capture manifest with `digitalCapture` plus an action typed `minorHumanEdits`: no
   `C2PA_CAPTURE` (before this task: tag).
2. A trusted chain with a `c2pa.edited` action typed `compositeSynthetic`: `C2PA_AI_EDIT`, and
   no `C2PA_AI`, no `C2PA_CAPTURE`.
3. `composite` and `compositeCapture` typed actions: no `C2PA_CAPTURE`, no AI tag; `intake.md`
   names the term and its meaning.
4. A trusted manifest with a template of `action: 7` (or no `action`) and an AI-generated type,
   plus an untyped `c2pa.created`: `dropped` >= 1, the action stays untyped, and the record gives
   no tag at all (no `C2PA_AI`, `C2PA_AI_EDIT` or `C2PA_CAPTURE`; no `META_AI`, since no
   AI-generated `c2pa.created` is visible); the same template with `action: "*"` still types
   the action and gives `C2PA_AI` as before.
5. A record without `tools.source_types_sha256`, or with another value: no tags; changing the
   table under a board gives `GATES_CHANGED`.
6. Every existing intake gate test passes unchanged except those this ADR changes, each listed
   in "Decisions" with the reason.
7. `evidence-auditor` run; the PR stays open for the maintainer (EVIDENCE-RULES change).
8. Before the merge, the maintainer reads the IPTC Digital Source Type page from a local machine
   (cloud sessions cannot reach `cv.iptc.org`) and confirms in the PR the definitions and dates
   of `minorHumanEdits`, `humanEdits`, `composite`, `compositeCapture` and `compositeSynthetic`;
   the PR body lists them for that check. A `compositeSynthetic` definition that does not
   require generative AI moves it to `known_other` in the same PR (ADR-0022 decision 2); a
   reading that `minorHumanEdits` is not retired, or that its successor is not `humanEdits`,
   keeps it in `capture_compatible` and the PR goes back to the maintainer as an amendment of
   ADR-0022 decision 1.

## Out of scope

Reading the IPTC page from the cloud session (it does not answer; the maintainer does it,
criterion 8), the interim trust list (B-087), other C2PA reader questions
(B-086, B-140).

## Decisions

## Outcome

## Follow-ups
