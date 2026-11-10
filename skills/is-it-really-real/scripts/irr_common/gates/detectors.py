"""Declarations for `irr.detectors/1`, the detector plugin results of `aigen.py` (ADR-0021
sections 1, 2 and 7; M4-05).

A plugin reads a copy of the subject (or of a video subject's keyframes) and nothing outside
it, so its evidence has origin `subject` and counts in the group of `irr.aigen/1`: the
watermark checks and every plugin of one subject are one group per target and direction. It
declares the detector families `ai-detector:*` (any plugin name) and no `computed` families, so
it is detector-only: only `detector` items may cite it (cap 3, aggregate ln 5), and only to
support `H:ai_generated` (`DETECTOR_TARGET`, enforced by `board_gates.detector_targets`). It
registers no predicate: a plugin score never yields a gate tag (ADR-0021 section 7).
"""

from irr_common.aigen_model import DETECTORS_SCHEMA as SCHEMA
from irr_common.board_gates import register_detector_families, register_families, register_origin

FAMILIES = ("ai-detector:*",)

register_origin(SCHEMA, "subject", group="irr.aigen/1")
register_families(SCHEMA, ())
register_detector_families(SCHEMA, FAMILIES)
