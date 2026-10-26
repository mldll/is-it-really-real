"""Production gate predicates, one module per output schema (EVIDENCE-RULES section 7).

Importing this package imports every predicate module, and each module registers its
predicates with `irr_common.board_gates.register_gate` when imported. `board_gates` imports this
package before it evaluates any evidence. Modules are added by the milestones that create their
schemas (M2-07, M3-06, M5-04); none exist yet. Test-only predicates (`irr.test/1`) never live
here.
"""
