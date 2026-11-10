# 0022. Intake: retired and composite source types, malformed action templates

- Status: accepted
- Approved: maintainer, 2026-11-06 (M4-00 review: decisions 1-3 as proposed)
- Date: 2026-11-06
- Task: M4-00 (implemented by M4-08)
- Amends: ADR-0017 section 1 (`capture_compatible`), ADR-0013 section 2 (source-type sets)
- Backlog: B-110, B-153

## Context

**IPTC terms (B-110).** M3-08 read the IPTC Digital Source Type vocabulary on 2026-11-04
(`docs/VALIDATION.md`, M3): every term the skill uses is listed under its spelling, but
`minorHumanEdits` was retired on 2024-09-17 and `composite` is not handled. The vocabulary
(<https://cv.iptc.org/newscodes/digitalsourcetype/>, CC BY 4.0, read from the cloud session on
2026-11-06 after `cv.iptc.org` was allowed) defines:

| Term | Definition (IPTC, en-GB) | Retired |
|---|---|---|
| `minorHumanEdits` | "Minor augmentation or correction by a human, such as a digitally-retouched photo used in a magazine"; note: "Retired. Use "humanEdits" instead." | 2024-09-17 |
| `humanEdits` | "Augmentation, correction or enhancement by one or more humans using non-generative tools" | no |
| `composite` | "Mix or composite of several elements, any of which may or may not be generative AI" | no |
| `compositeCapture` | "Mix or composite of several elements that are all captures of real life" | no |
| `compositeSynthetic` | "Mix or composite of several elements, at least one of which is Generative AI" | no |
| `compositeWithTrainedAlgorithmicMedia` | "Edited using Generative AI": "Augmentation, correction or enhancement using a Generative AI model, such as with inpainting or outpainting operations" | no |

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
   `compositeWithTrainedAlgorithmicMedia` does; it never gives `C2PA_AI` (its definition
   requires at least one generative AI element). `known_other` also lists the retired `minorHumanEdits` and its successor
   `humanEdits` (both block capture, no AI tag), so every term that blocks capture without an AI
   tag is named in one place.
3. **A template whose `action` is not a string is refused.** It is counted in the summary's
   `dropped` and sets no default; its source type still goes into the store's source types (so
   it still blocks `C2PA_CAPTURE` when not capture-compatible). A summary with `dropped` above
   0 gives no C2PA tag, and an AI-generated `c2pa.created` visible in it gives `META_AI`
   (EVIDENCE-RULES section 7), so a malformed template can only withhold tags.

### Implementation notes (M4-08, approved by the maintainer on 2026-11-10)

- **Conflicting templates (B-158).** Templates of one actions assertion that give one action
  name (or `*`) different source types set no default for that name (it does not fall back to
  `*`), and the conflict counts in
  `dropped`. Before, the first template won, so the same signed declarations gave
  `C2PA_AI_EDIT` or no tag by their order (c2pa 0.91 signs both orders). Refusing the conflict
  makes the result order-independent and, like decision 3, can only withhold tags. Rejected:
  preferring the generative type (it would create a tag from an ambiguous declaration).
- **Unreadable structures.** Decision 3's rule is applied to every structure that may hold
  actions: an `assertions` value that is not an array, an assertion that is not an object or has
  no string label, actions data that is not an object, and an `actions` or `templates` value
  that is present but not an array count in `dropped` instead of reading as empty (which hid,
  for example, a component's `minorHumanEdits` beside a trusted capture). A `null` container
  reads as absent. All of these are raw-only: c2pa 0.91 neither signs nor decodes them.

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
