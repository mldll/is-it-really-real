# M4-08: Intake: retired and composite source types, malformed action templates

- Status: done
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
8. The `notes` of `known_other` quote the IPTC definitions recorded in ADR-0022's context
   table (read 2026-11-06); `source` in `source-types.json` names the vocabulary URL and that
   date. The M4-08 session re-reads the page (`cv.iptc.org` is on the `irr-dev` allow list) and
   stops for the maintainer if a definition differs from the table.

## Out of scope

Other IPTC terms (`virtualRecording`, `screenCapture`, film and print scans: they block capture
as today and stay unlisted), the interim trust list (B-087), other C2PA reader questions
(B-086, B-140).

## Decisions

- **IPTC re-read (AC8).** `cv.iptc.org/newscodes/digitalsourcetype/?format=json` was re-read on
  2026-11-10: the definitions of `minorHumanEdits` (retired 2024-09-17, note "Retired. Use
  *humanEdits* instead."), `humanEdits`, `composite`, `compositeCapture`, `compositeSynthetic`
  and `compositeWithTrainedAlgorithmicMedia` are word for word those of ADR-0022's table; no
  stop. `source.vocabulary` names both dates.
- **`notes` layout.** A top-level `notes` map (full URI to text) next to `sets`; its keys must be
  exactly `known_other`, and `known_other` must be disjoint from `ai_generated`, `ai_involved`
  and `capture_compatible`, else the table is a broken install (exit 70). Each note is the IPTC
  definition verbatim; the `minorHumanEdits` note adds "(retired by IPTC on 2024-09-17: use
  humanEdits instead)".
- **Hash and reload.** `source_types_sha256` is the sha256 of the file's bytes (as
  `ai_rules_sha256`). `c2pa_trust` parses the table once per (path, mtime, size) instead of once
  per process, so the sets in use always match the hash, and a test can replace
  `c2pa_trust.SOURCE_TYPES`.
- **`tools.source_types_sha256` is optional in the model** (`None` default): `ToolVersions` is
  `extra="forbid"`, and a required field would make every pre-M4-08 record a predicate error
  instead of "no tags" (AC5). `intake.py` always writes it.
- **Every template without a string `action` is refused,** also one without a source type (it
  can set other defaults; C2PA 2.x requires the field). This can only withhold tags.
- **Malformed templates are tested on raw SDK JSON** (`c2pa_read._summarise`), as the M3-11
  attacks do: c2pa 0.91 refuses to sign a template whose `action` is an integer or missing
  ("expected a string", "missing field `action`"), and also refuses an untyped `c2pa.created`
  typed only by a `*` template (`assertion.action.malformed`). AC1-AC3 also run end to end on
  signed fixtures (generated CA).
- **`compositeSynthetic` on a `c2pa.created`** gives `C2PA_AI_EDIT` (an AI-involved type that is
  not AI-generated, on any action), as `compositeWithTrainedAlgorithmicMedia` already did; never
  `C2PA_AI` or `META_AI`.
- **`intake.md`:** one row per `known_other` type of the store, "C2PA source type `<term>`" with
  the IPTC meaning and "(IPTC; not a plain capture, not an AI declaration)"; the Tools list adds
  the table hash.
- **Evidence-auditor findings (M4-08 audit, `tests/adversarial/test_board_m4_08_attacks.py`):**
  - Fixed (in scope, withhold-only): an actions assertion whose `templates` or `actions` is
    present but not an array, or whose data is not an object, was read as empty and could hide
    `minorHumanEdits` or `compositeSynthetic` beside a trusted capture (`C2PA_CAPTURE` kept). It
    now counts in `dropped`. A `null` container reads as absent (it holds nothing).
  - Fixed: the predicate read the table hash and the sets in two reads, so a table replaced
    between them paired one table's hash with the other's sets. `c2pa_trust.source_type_snapshot`
    gives both from one read.
  - Conflicting templates for one action were resolved by order (first wins). Raised as B-158;
    on 2026-11-10 the maintainer asked for a better option than the current behaviour if one
    existed. Implemented: templates giving one name (or `*`) different types set no default and
    count in `dropped` (order-independent, withhold-only). The container refusal was extended
    to `assertions` (not an array) and to assertions that are not objects or have no string
    label, which hid a component's types. Recorded in ADR-0022 "Implementation notes".
- **Existing tests changed (AC6), each by ADR-0022:**
  - `test_gates_intake.py::test_capture_needs_only_capture_compatible_types`: row `minor`
    `{C2PA_CAPTURE}` to none (decision 1); row `synthetic` none to `{C2PA_AI_EDIT}` (decision 2).
  - `test_irr_common_c2pa.py::test_source_type_sets_follow_adr_0013` renamed
    `..._adr_0013_0017_and_0022`: the new sets, `version` 2 and `source`.
  - `test_intake.py::test_source_type_sets_load_from_the_bundled_file`: `ai_involved` gains
    `compositeSynthetic`; `test_tool_hashes_match_the_bundled_files` also checks the new hash.
  - Helper `test_gates_intake.py::result` writes `tools.source_types_sha256` (the hash the
    predicate now requires); no test body changed for it.

## Outcome

`data/c2pa/source-types.json` version 2 (ADR-0022 sets, `known_other` with IPTC-quoted `notes`);
`c2pa_trust` reads it per file state and gives its hash (`source_types_sha256`,
`source_type_snapshot`); `c2pa_read._actions` refuses templates without a string `action` and,
beyond the spec (audit), malformed `actions`/`templates` containers; `intake.py` records
`tools.source_types_sha256` and names `known_other` terms in `intake.md`; the intake predicate
gives no tags without the installed hash. Rules in EVIDENCE-RULES section 7 and `data/c2pa/README.md`.

## Follow-ups

- (reviewer, non-blocking) `c2pa_read._actions` accepts a template with `action: ""` as a named
  default; only actions whose own `action` is not a string (refused anyway) could take it, and
  their type only enters `source_types` (blocks capture). Harmless; treating an empty string as
  malformed would be stricter.
- (reviewer, non-blocking) `c2pa_trust._table` caches by (path, mtime, size): a same-size rewrite
  keeping the modification time is not seen within one process (stated in the docstring;
  CLI processes are short-lived).
