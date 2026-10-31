"""Production gate predicates, one module per output schema (EVIDENCE-RULES section 7).

Importing this package imports every predicate module, and each module registers its
predicates, families and origin with `irr_common.board_gates` when imported. `board_gates`
imports this package before it evaluates any evidence. Modules are added by the milestones that
create their schemas: `intake` and `keyframes` (M2-07), `revsearch` (M3-01); later M3 tasks
and M5-04 add theirs. Test-only
predicates (`irr.test/1`) never live here.
"""

from irr_common.gates import intake, keyframes, revsearch

__all__ = ["intake", "keyframes", "revsearch"]
