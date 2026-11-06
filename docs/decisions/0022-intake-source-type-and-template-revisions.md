# 0022. Intake: retired and composite source types, malformed action templates

- Status: proposed
- Date: 2026-11-06
- Task: M4-00 (implemented by M4-08)
- Amends: ADR-0017 section 1 (`capture_compatible`), ADR-0013 section 2 (source-type sets)
- Backlog: B-110, B-153

## Context

**IPTC terms (B-110).** M3-08 read the IPTC Digital Source Type vocabulary on 2026-11-04
(`docs/VALIDATION.md`, M3): every term the skill uses is listed under its spelling, but
`minorHumanEdits` was retired on 2024-09-17 and `composite` is not handled. Search snippets of
<https://cv.iptc.org/newscodes/digitalsourcetype/> read on 2026-11-06 (the host does not answer
from cloud sessions) add: the successor of `minorHumanEdits` is `humanEdits`; `composite` is
"mix or composite of several elements, any of which may or may not be generative AI";
`compositeCapture` covers composites of captures of real life only, and `compositeSynthetic`
composites with at least one generative AI element. The maintainer re-reads them from a local
machine while reviewing M4-08's PR, which waits for the maintainer anyway (it changes
`docs/EVIDENCE-RULES.md`), so the data change merges only after that reading.

Today `data/c2pa/source-types.json` keeps `minorHumanEdits` in `capture_compatible` (ADR-0017
section 1), so a trusted capture whose manifest also declares it still gives `C2PA_CAPTURE`. Its
successor `humanEdits` blocks `C2PA_CAPTURE`. The three composite terms are outside every set:
they block `C2PA_CAPTURE` (every type outside `capture_compatible` does) and give no AI tag.

**Action templates (B-153).** `c2pa_read._actions` reads an action template whose `action` is
not a string as a `*` default, which then types every action of that assertion without its own
source type. In C2PA 2.x an action template's `action` is a required string (an action name or
`*`). A signed but malformed template can so type an untyped `c2pa.created` as AI-generated
(`C2PA_AI`) or an untyped edit as a generative edit (`C2PA_AI_EDIT`).

## Decision

1. **`minorHumanEdits` leaves `capture_compatible`.** It was retired in favour of `humanEdits`,
   which blocks capture; a manifest that still declares it says a person retouched the picture.
   Only a false negative can follow (no `C2PA_CAPTURE`), and M2-08 and M3-08 saw no real file
   declaring it. The capture-compatible set becomes the capture set (`digitalCapture`,
   `computationalCapture`).
2. **Composite terms.** `composite` and `compositeCapture` stay outside every set and are
   listed in a new informational set `known_other` of `source-types.json` with their meaning, so
   `intake.md` names them: they block `C2PA_CAPTURE` and give no AI tag (a composite of real
   captures, or one that may or may not involve AI, is not evidence of AI).
   `compositeSynthetic` joins `ai_involved` (not `ai_generated`): on the provenance chain of a
   trusted store it is a generative edit and gives `C2PA_AI_EDIT`, as
   `compositeWithTrainedAlgorithmicMedia` does; it never gives `C2PA_AI`. If the maintainer's
   reading of the vocabulary during M4-08's review shows a definition that does not require
   generative AI, it goes to `known_other` instead (a one-line data change in that PR before it
   merges). `known_other` also lists the retired `minorHumanEdits` and its successor
   `humanEdits` (both block capture, no AI tag), so every term that blocks capture without an AI
   tag is named in one place.
3. **A template whose `action` is not a string is refused.** It is counted in the summary's
   `dropped` and sets no default; its source type still goes into the store's source types (so
   it still blocks `C2PA_CAPTURE` when not capture-compatible). A summary with `dropped` above
   0 gives no C2PA tag, and an AI-generated `c2pa.created` visible in it gives `META_AI`
   (EVIDENCE-RULES section 7), so a malformed template can only withhold tags.

## Consequences

- Files declaring `minorHumanEdits` lose `C2PA_CAPTURE` (false negative, none seen so far).
- A trusted picture declaring `compositeSynthetic` on its chain becomes a `MANIPULATED` gate
  (`C2PA_AI_EDIT`) and no longer a silent non-capture.
- `source-types.json` is not covered by any recorded hash today (`tools.trust_list_sha256`
  hashes the anchor lists only), so a record made before the update is re-tagged with the new
  sets. `check` still reports the difference (`GATES_CHANGED`, stored against recomputed tags),
  but ADR-0013 section 8 wants a record made with other tables to give no tags. M4-08 therefore
  also records `tools.source_types_sha256` in `intake.json` and the predicate gives no tags from
  a record whose value differs from the installed table (a record without the field, made
  before M4-08, likewise).
- EVIDENCE-RULES section 7 ("Intake tags", source-type sets) changes; the PR waits for the
  maintainer.

## Alternatives considered

- **Keep `minorHumanEdits` capture-compatible for manifests signed before 2024-09-17.** Reads
  the signing time for one retired term; rejected as complexity for a term no real file showed.
- **`composite` as a generative edit.** Rejected: "may or may not be generative AI".
- **`compositeSynthetic` as AI-generated (`C2PA_AI`).** Rejected: a composite with one
  generated element is an edited picture, as ADR-0013 section 2 decided for
  `compositeWithTrainedAlgorithmicMedia`.
- **Keep reading a non-string template `action` as `*`.** Rejected (B-153): a malformed signed
  field should withhold tags, not create them.
