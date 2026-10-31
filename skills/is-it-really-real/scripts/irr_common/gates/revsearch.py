"""Declarations for `irr.revsearch/1` (ADR-0014 decision 5, M3-01).

Candidates are leads reported by an engine or a person, not measurements: the schema declares
no predicates and no families, so it cannot be cited as `computed`. Its origin resolver
(`service:<engine>`, or `agent` for an imported list) is added with the board rules of M3-09.
"""

from irr_common.board_gates import register_families

SCHEMA = "irr.revsearch/1"

register_families(SCHEMA, ())
