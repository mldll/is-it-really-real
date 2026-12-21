"""Production gate predicates, one module per output schema (EVIDENCE-RULES section 7).

Importing this package imports every predicate module, and each module registers its
predicates, families and origin with `irr_common.board_gates` when imported. `board_gates`
imports this package before it evaluates any evidence. Modules are added by the milestones that
create their schemas: `intake` and `keyframes` (M2-07), `revsearch` (M3-01), `fetch`
(M3-02), `match` (M3-03), `firstseen` (M3-04), `forensics` (M4-01), `aigen`
(M4-04), `detectors` (M4-05), `context` (M5-01: `irr.weather/1`; M5-02: `irr.context/1`),
`factcheck` (M5-03: `irr.factcheck/1`, a resolver and no predicate); M5-04 adds `CONTEXT_CONTRA`
to `context` and `FACTCHECK_MATCH` to `match`; M9-07 adds `FACTCHECK_RATED` (claims mode only)
to `fetch` and `search` (`irr.search/1`, an origin and no predicate).
Test-only predicates (`irr.test/1`) never live here.
"""

from irr_common.gates import (
    aigen,
    context,
    detectors,
    factcheck,
    fetch,
    firstseen,
    forensics,
    intake,
    keyframes,
    match,
    revsearch,
    search,
)

__all__ = [
    "aigen",
    "context",
    "detectors",
    "factcheck",
    "fetch",
    "firstseen",
    "forensics",
    "intake",
    "keyframes",
    "match",
    "revsearch",
    "search",
]
