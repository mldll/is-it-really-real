# 0008. Unsigned AI metadata conflicts with a capture; AUTHENTIC needs a context claim; weightless items decide nothing

- Status: accepted
- Date: 2026-10-27
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md), 2026-11-25 (section 7, resolving Q3 / B-019 / B-228: an item of
  strength below 1.5 is neither a gate, nor an independent origin, nor corroboration; implemented
  by M6-20)

## Context

Task M1-05 implemented section 8 of `docs/EVIDENCE-RULES.md`. Its evidence-auditor and reviewer
runs found three places where the rules, implemented exactly, give a verdict that ADR-0004 ("false
confidence is worse than no verdict") does not intend. Each was reproduced on the M1-05 code.

1. **Unsigned AI metadata overrides a signed capture.** 8.1 step 1 makes `C2PA_AI` and
   `ORIGIN_AI` conflict with `C2PA_CAPTURE`, but not `META_AI`. A computed `C2PA_CAPTURE` item
   for `H:authentic`, a `META_AI` item for `H:ai_generated` and one corroborating read page gave
   `AI_GENERATED` with `high` confidence. The report did not mention the signed manifest.
   The strong AI tag (`C2PA_AI`) only stopped the verdict, while the weak unsigned one won. Unsigned
   metadata can be written by anyone (a "this is AI" label added to discredit a real photo) or
   set by an editing app by mistake.
2. **`AUTHENTIC` holds vacuously.** 8.3 step 5 needs every `time`, `place` and `event` claim
   `SUPPORTED`. On a board with no such claim the condition is true, so one `C2PA_CAPTURE` item
   gave `AUTHENTIC` with no note, although the claimed context (for example "flood in Valencia
   yesterday" on a genuine 2019 photo) was never tested. Real media in a false context is the
   most common case the project exists for (ADR-0004). Leaving claims out was the cheapest path
   to the most reassuring verdict.
3. **Weightless items count as independent sources.** Strength is the agent's likelihood ratio;
   1.0 means "this tells us nothing" and contributes ln 1 = 0. A strength-1.0 `computed` or
   `read` item still supplied the second canonical origin for `SUPPORTED`, the corroborating
   group for `META_AI`, the second origin for `high` confidence, and a gate tag. Examples:
   a place claim with a weather check (20) and a blog post (1.0) was `SUPPORTED`; the ADR-0007
   board (three `observed` items, score −3.30) plus a `computed` `EARLIER_COPY` item at 1.0 gave
   `OUT_OF_CONTEXT`, with all of the weight from observed items.

## Decision

1. **`META_AI` conflicts with `C2PA_CAPTURE`** (8.1 step 1): `C2PA_CAPTURE` together with any of
   `C2PA_AI`, `ORIGIN_AI` or `META_AI` on `computed` or `read` items is `CONFLICT`, so the verdict
   is `UNVERIFIED` with a conflict note. The AI finding stays visible as a secondary finding.
2. **`AUTHENTIC` needs at least one context claim** (8.3 step 5, I10): integrity
   `AUTHENTIC_CAPTURE`, **at least one** `time`, `place` or `event` claim, and every such claim
   `SUPPORTED`. Without one the verdict is `UNVERIFIED`; integrity `AUTHENTIC_CAPTURE` is still
   reported (secondary finding) and a `missing:` note asks for a context claim.
3. **Gate items have strength above 1** (8.0, I11): a gate item is a `computed` or `read` item
   for the target, in the direction, **with strength above 1**. Every rule built on gate items
   follows: gate tags, the two distinct origins for `SUPPORTED`, the corroborating group for
   `META_AI`, and the origins counted for `high` confidence. A tag on a strength-1 item is
   reported as not counted. The conflict check keeps considering every `computed` or `read`
   item whatever its strength, because a conflict only stops a verdict.

## Consequences

- A board whose subject carries both a signed capture and unsigned AI metadata, cited as
  `computed` or `read` evidence, answers `UNVERIFIED` (conflict). Whether the conflict check
  should see items of every kind is open (backlog B-018). The agent and the maintainer see
  both items and decide which file is wrong; the board does not pick the weaker signal.
- A user who asks only "is this AI-generated?" gets `UNVERIFIED` when the agent records no
  context claim. The integrity answer (`AUTHENTIC_CAPTURE`) is still in the report, and the
  `missing:` note says what to add. `SKILL.md` (M6-01) must tell the agent to turn the claimed
  context into claims; `board.py check` (M1-06) should warn when a board has no time, place or
  event claim.
- Strength stays the agent's judgement, so the strength floor is not a security boundary: the
  agent can type 1.5. It enforces consistency: an item cannot be rated as worthless and used as
  corroboration or as the carrier of a gate at the same time, and a raised strength is visible
  in the report.
- No new tunable number: "above 1" is the point at which an item adds weight at all.
  A strength just above 1 still counts; whether a floor or the Q3 alternative below is
  needed is left to real-data validation (backlog B-019).
- `C2PA_CAPTURE` alone can still make a `time` or `place` claim `SUPPORTED`; its predicate
  (M2-00) must compare the manifest's capture time or place with the claim's value.

## Alternatives considered

- **Q1, `META_AI` cannot satisfy the AI gate while a `C2PA_CAPTURE` gate item exists.** Same
  verdict (`UNVERIFIED`), but integrity becomes `UNKNOWN`, which hides the reason. Not chosen.
- **Q1, keep `AI_GENERATED` and add a note.** Leaves a high-confidence answer that rests on the
  weaker signal. Not chosen.
- **Q2, a new verdict such as `AUTHENTIC_CAPTURE_ONLY`.** More precise, but adds a verdict value
  to the report (M6) and the benchmark (M7) for a case the integrity status already covers.
  Not chosen.
- **Q2, keep `AUTHENTIC` with confidence capped at `medium`.** The label still says the media is
  what it claims to be. Not chosen.
- **Q3, a floor such as strength >= 2.** Stricter, but a new threshold with no principled value.
  Not chosen.
- **Q3, the gate items' groups alone must reach `T`** (observed, inferred and detector items only
  add on top). The strongest guarantee, but it changes how every status is scored, not only who
  may carry a gate. Not chosen; can be revisited with real-data validation (M6-05).
