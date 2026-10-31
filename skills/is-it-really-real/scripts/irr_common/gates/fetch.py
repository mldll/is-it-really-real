"""Declarations for `irr.fetch/1` (ADR-0015 section 1, M3-02).

A fetch output lists what servers returned and the files written from it; it is not a
measurement of the subject: the schema declares no predicates and no families, so it cannot be
cited as `computed`. Its origin resolver (the final URL's domain) and merge links come with the
board rules of M3-09.
"""

from irr_common.board_gates import register_families

SCHEMA = "irr.fetch/1"

register_families(SCHEMA, ())
