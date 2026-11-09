"""Declarations for `irr.forensics/1` (ADR-0021 sections 1-3; M4-01).

A forensic record measures only the subject (or a video subject's keyframes), so its evidence
has origin `subject` and every item citing it counts in one group, `schema:irr.forensics/1`,
per target and direction (the four methods read the same compression history and are not
independent). It declares the detector families `ela`, `noise`, `jpeg-dq` and `copy-move` and
no `computed` families, so it is detector-only: only `detector` items may cite it, and only to
support `H:manipulated` (`DETECTOR_TARGET`, enforced by `board_gates.detector_targets`). It
registers no predicate: forensic evidence never yields a gate tag (ADR-0021 section 3).
"""

from irr_common.board_gates import register_detector_families, register_families, register_origin

SCHEMA = "irr.forensics/1"
FAMILIES = ("ela", "noise", "jpeg-dq", "copy-move")

register_origin(SCHEMA, "subject")
register_families(SCHEMA, ())
register_detector_families(SCHEMA, FAMILIES)
