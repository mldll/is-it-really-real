"""Declarations for `irr.keyframes/1` (ADR-0011 decisions 5 and 6, M2-07).

Keyframes are samples of a video subject, not measurements: the schema declares no predicates
and no families (it cannot be cited as `computed`), only that its evidence has origin
`subject` and counts in the `irr.intake/1` group, so a `read` item quoting `keyframes.json`
adds no second group to an intake measurement of the same video.
"""

from irr_common.board_gates import register_origin

SCHEMA = "irr.keyframes/1"

register_origin(SCHEMA, "subject", group="irr.intake/1")
