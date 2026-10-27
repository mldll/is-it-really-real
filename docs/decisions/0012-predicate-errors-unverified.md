# 0012. A failing gate predicate makes the verdict UNVERIFIED

- Status: proposed (direction approved by the maintainer on 2026-10-27, backlog B-020 option 2C)
- Date: 2026-10-27

## Context

When a gate predicate fails on a cited document (it raises, or returns something other than a
`frozenset[GateTag]`), the item gets no tags from that document and `check` reports the warning
`PREDICATE_ERROR` (ADR-0007, `irr_common/board_gates.py`). Dropping all tags of the document is
right for that item: a partial result could keep `C2PA_CAPTURE` and lose the `C2PA_AI` that
conflicts with it. But the verdict is then derived as if the document showed nothing. A lost
`ORIGIN_AI`, `META_AI`, `LOCAL_EDIT` or `EARLIER_COPY` can let a stronger verdict through: a
board whose `META_AI` item hits a predicate bug answers `AUTHENTIC` instead of `CONFLICT`.

From M2 the predicates are real code that parses real script outputs, so predicate errors
become possible on every board: a malformed or unexpected result object, a bug in a new
predicate, an output written by an older version of a script.

## Decision

- While any evidence item has a predicate error (a `PREDICATE_ERROR` warning from `check`), the
  verdict is `UNVERIFIED` with confidence `none`, whatever the statuses. Integrity and claim
  statuses are still derived and reported (from the tags that were computed) as secondary
  findings, so the reader sees what the board would say.
- The report carries one note per affected item:
  `predicate error: E<n> (<file>): gate tags unknown (<schema>); the verdict is UNVERIFIED until
  the error is fixed`.
- `check` still exits 0 for the error itself: a predicate error is a defect of the skill or of
  an output, not a violation by the board's content, and `verdict` still writes
  `report/verdict.json` so the report can show it. An item added while its predicate worked
  stores its tags; if the predicate fails later (a skill update under the run), the recomputed
  tags are empty and differ from the stored ones, which is the violation `GATES_CHANGED`
  (ADR-0009), so `verdict` refuses and the remedy is a new run. Only an error present since the
  item was added (stored tags empty too) reaches the `UNVERIFIED` rule above.
- `derive_verdict` receives the set of evidence IDs with predicate errors from `check_board`
  (a new argument; `board.py verdict` passes it through).
- `docs/EVIDENCE-RULES.md` section 8.3 gets a new step 0 before the precedence list, and a new
  invariant: *I12: a board with a predicate error on any item yields `UNVERIFIED`.*

Implemented by task M2-12, whose PR stays open until the maintainer approves.

## Consequences

- A predicate bug can no longer turn into a wrong verdict; it costs a verdict instead. That is
  the trade ADR-0004 asks for ("false confidence is worse than no verdict").
- An agent could cite a malformed object on purpose to force `UNVERIFIED`. That needs no
  defence: the agent can always reach `UNVERIFIED` by citing less.
- Production predicates must therefore raise only on output they cannot read, and return an
  empty set for objects they do not tag (for example a pointer at a part of the result the
  predicate does not cover, ADR-0013), or every unusual citation would block the verdict.

## Alternatives considered

- **Keep deriving the verdict from the remaining tags** (today). Lets a stronger verdict
  through, as described above.
- **`check` reports a violation and `verdict` refuses.** Equally safe, but the run produces
  no `verdict.json` at all and the report cannot explain what the board would have said.
- **Recompute the other predicates and drop only the failing one's tags.** The partial
  result is exactly what the all-or-nothing rule of ADR-0007 avoids.
