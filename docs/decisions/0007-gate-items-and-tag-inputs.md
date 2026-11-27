# 0007. Gate tags count only on gate items; predicates see no agent-chosen fields

- Status: accepted
- Date: 2026-10-26
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md), 2026-11-25 (section 7: a gate item needs strength at least 1.5,
  not above 1; implemented by M6-20)

## Context

Gate tags (EVIDENCE-RULES section 7) are the only route to a verdict other than `UNVERIFIED`
(ADR-0004). Task M1-03 built the predicate registry, and its evidence-auditor review found two
gaps in the rules as written.

1. **Tags on weak evidence.** Predicates compute tags for items of every kind, and section 8
   counted a tag as "present" or "carried" on any item. Three `observed` items (cap 3) from
   three origins, each citing a real `firstseen.json` that shows an earlier copy, add up to
   −3 × ln 3 ≈ −3.30, beyond −T. Each carries `EARLIER_COPY`, so the claim is `CONTRADICTED`
   and the verdict `OUT_OF_CONTEXT`. That breaks I1 (observed, inferred and detector evidence
   alone never decides). Without tags, weak evidence cannot reach a verdict, so the tag was the
   only way around the kind caps. "Present" also did not say on which item: a capture manifest
   cited for claim C2 would satisfy the `AUTHENTIC_CAPTURE` gate of `H:authentic`.
2. **Agent-chosen inputs to predicates.** The M1-03 spec gave predicates the evidence's
   `direction` and `kind`. Both are chosen by the agent, and I9 allows tags to depend only on
   file content, pointer and claim values. A predicate such as "`EARLIER_COPY` only when the
   direction is contradicts" would let the agent switch a tag on and off.

## Decision

- **Gate items** (new section 8.0): a gate is satisfied only by a tag carried by an item of
  kind `computed` or `read`, with the status's target, in the gate's direction. Other tags are
  reported with the reason they did not count. The conflict check is the exception: it
  considers tags on every `computed` or `read` item, whatever the target and direction, because
  a conflict only stops a verdict.
- **Predicate inputs:** the cited envelope (read-only), the object at the pointer, the target
  and the board's claims. Never `why`, `family`, `origin`, `strength`, `direction` or `kind`.
  I9 is reworded to say so, and a new invariant I11 states the gate-item rule.
- **Extended by ADR-0012 and ADR-0013 (task M2-12):** the conflict check reads items of every
  kind; predicates see the target claim's value (`GateContext.claim_value`), not the board's
  claims (that wording is superseded); a pointer outside `/result` yields no tags; a failing
  predicate makes the verdict `UNVERIFIED`.

## Consequences

- The kind caps stay binding for verdicts: a measured file must be cited as a measurement
  (`computed`, or `read` with a quote) to decide anything. Legitimate use loses nothing: the
  same `firstseen.json` cited as `computed` (cap 20, ln 20 ≈ 3.0 > T) decides as before.
- M1-05 implements section 8.0 and explains uncounted tags in its notes. M1-07 adds a property
  test for I11 and includes tagged weak items in the I1 test.
- A tag that needs a second evidence item cannot be computed by a single-item predicate.
  `ORIGIN_AI` ("the earliest copy's own page states ... (read evidence citing that page's
  text)") is such a tag; M3-00 decides how (backlog B-015).
- Predicates cannot tailor a tag to the direction. Section 8 already checks direction where it
  matters, so no planned tag needs it.

## Alternatives considered

- **Compute no tags for weak kinds.** Equally safe, but it hides useful information (an
  observed item that cites a file showing an earlier copy) and gives the agent no explanation.
- **Count tags on strong kinds whatever their target and direction.** It still lets a tag
  satisfy the gate of a target its item is not about.
- **Keep `direction` and `kind` in the predicate context and amend I9.** No planned tag needs
  them, and every predicate author would have to remember not to branch on them.
