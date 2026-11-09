"""Gate predicate and declarations for `irr.aigen/1`: `WATERMARK_AI` (ADR-0021 sections 1, 2 and
6; task M4-04).

The record measures only the subject (or a video subject's keyframes), so its evidence has
origin `subject` in its own group, `schema:irr.aigen/1` (detector plugins of `irr.detectors/1`
count there too, M4-05). It declares the `computed` family `watermark` and no detector families.

`watermark_tags` reads one watermark check, cited at `/result/pictures/<i>/watermarks/<j>`,
after validating the whole result as `AigenResult` (a record that does not validate is a
predicate error, ADR-0012). `WATERMARK_AI` when the check's `status` is `ok` and `matched` is
true, the record's subject is a subject input of the envelope (path and sha256 among its
`inputs`, under `input/`) and the picture is that subject or one of its keyframes, and the
record was measured with the installed rule table (`tools.watermark_rules_sha256`; a skill
update under a run gives `GATES_CHANGED`). Any other pointer, or none, yields nothing.

`WATERMARK_AI` counts exactly like `META_AI` (EVIDENCE-RULES 8.1): a payload anyone can embed
in any picture, so it decides `AI_GENERATED` only with an outside corroboration, and it
conflicts with `C2PA_CAPTURE` and `ORIGIN_TRACED`. Imports the pydantic models only, never
numpy, OpenCV or Pillow, so `board.py` loads it without them.
"""

import re
from collections.abc import Mapping
from typing import Any

from irr_common.aigen_model import SCHEMA, AigenResult, rules_sha256
from irr_common.board_gates import GateContext, register_families, register_gate, register_origin
from irr_common.board_model import GateTag

__all__ = ["FAMILIES", "SCHEMA", "watermark_tags"]

FAMILIES = ("watermark",)
_POINTER = re.compile(r"/result/pictures/(0|[1-9][0-9]*)/watermarks/(0|[1-9][0-9]*)")


def _thaw(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def watermark_tags(ctx: GateContext) -> frozenset[GateTag]:
    """`WATERMARK_AI` for a matched check of the installed rule table on the subject (see the
    module docstring); empty otherwise. Raises (a predicate error) when the result does not
    validate. An empty set says this check shows no known payload, not that the picture is
    real."""
    if ctx.pointer is None:
        return frozenset()
    found = _POINTER.fullmatch(ctx.pointer)
    if found is None:
        return frozenset()
    result = AigenResult.model_validate(_thaw(ctx.document["result"]))
    picture = result.pictures[int(found.group(1))]
    check = picture.watermarks[int(found.group(2))]
    subject = result.subject
    inputs = ctx.document["inputs"]
    if not subject.path.startswith("input/") or not any(
        ref["path"] == subject.path and ref["sha256"] == subject.sha256 for ref in inputs
    ):
        return frozenset()
    if picture.keyframe is None:
        own = (picture.path, picture.sha256) == (subject.path, subject.sha256)
    else:
        own = True  # a keyframe of the subject: the record lists it under the subject
    if not own or result.tools.watermark_rules_sha256 != rules_sha256():
        return frozenset()
    if check.status == "ok" and check.matched:
        return frozenset({GateTag.WATERMARK_AI})
    return frozenset()


register_gate(SCHEMA, watermark_tags)
register_families(SCHEMA, FAMILIES)
register_origin(SCHEMA, "subject")
