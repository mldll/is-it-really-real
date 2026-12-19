# ruff: noqa: N802 - test names carry the invariant IDs I1-I12 of EVIDENCE-RULES section 10
"""Property tests for the invariants I1-I12 of docs/EVIDENCE-RULES.md section 10 (tasks M1-07,
M2-12).

One test per invariant (`test_I<n>_...`), each with 200 generated examples. Boards come from
`scenarios()`: claims of every kind (boards without a time, place or event claim included),
evidence of every kind at strength 1, at the cap and in between, several origins with merges
between them, and cited files of several forms: `irr.test/1` envelopes with and without gate
tags (the whole result, or one object under a pointer next to an object with other tags), an
envelope of a schema with a declared origin (`irr.test/2`, which stands in for `irr.intake/1`),
an envelope of a schema without a predicate, an envelope of another run, a recorded envelope
that does not trace to the subject (no tags, never cited as `computed`), and plain text. Every
other envelope lists the subject among its inputs and is recorded in the output ledger, so it
is a traced output (ADR-0011). Tags are
drawn freely, so items of weak kinds, items of strength 1 and items for another target or
direction carry tags too (ADR-0007, ADR-0008). Each scenario starts from a template that meets
one verdict and then adds random items, so every verdict occurs
(`test_generated_boards_reach_every_verdict`); the random items may keep or break it.

Gate tags reach `derive_verdict` as `check` passes them: recomputed from the cited bytes by
`evaluate_gate_bytes` in a temporary run (`tests.conftest.gate_tags_in_temp_run`), with a test
predicate that returns the tags listed in the cited object.
I5, I6 and I8 go through intake (`add_evidence`), `check_board` and `board.py verdict` on real
run directories. The expected outcomes are written from the rules here, not taken from the
implementation's helpers.
"""

import hashlib
import itertools
import json
import math
import re
import tempfile
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal, get_args
from unittest import mock

import board as board_cli
import pytest
from hypothesis import HealthCheck, assume, find, given, settings
from hypothesis import strategies as st
from irr_common import board_evidence
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence, add_merge, envelope_schema
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    detector_targets,
    register_gate,
    register_origin,
    register_origin_resolver,
)
from irr_common.board_model import (
    GATE_FLOOR,
    KIND_CAPS,
    MEDIA_CLAIM_KINDS,
    Board,
    Claim,
    ClaimKind,
    Direction,
    Evidence,
    EvidenceKind,
    OriginMerge,
    PlaceValue,
    Subject,
    TimeValue,
    add_claim,
)
from irr_common.board_rules import (
    VerdictReport,
    canonical_origins,
    derive_verdict,
    likelihood_ratios,
    score_targets,
)
from irr_common.board_store import save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.origin import domain_origin, normalize_origin
from irr_common.rundir import RunDir
from irr_common.textnorm import normalize_text, quote_letters
from pydantic import ValidationError

from tests.conftest import gate_tags_in_temp_run, record_fetch, record_test_file

RUN_ID = "20260304T050607Z-0123abcd"
OTHER_RUN_ID = "20260101T000000Z-ffffffff"
TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"  # declared origin subject, like irr.intake/1
NO_PREDICATE_SCHEMA = "irr.test/9"  # a test schema: any family, no predicate
SUBJECT_BYTES = b"fake jpeg bytes"
SUBJECT_REF = InputRef(path="input/subject.jpg", sha256=hashlib.sha256(SUBJECT_BYTES).hexdigest())
QUOTE = "the photo was taken on 1 March 2026"
PAGE_TEXT = f"Local news. Residents said {QUOTE} near the bridge.\n"
HYPOTHESES = ("H:authentic", "H:manipulated", "H:ai_generated")
KINDS: tuple[EvidenceKind, ...] = get_args(EvidenceKind)
# The kinds of a media board (these invariants are about media boards; M9-04 adds quote and
# number for claims mode, tests/test_board_claims.py).
CLAIM_KINDS: tuple[ClaimKind, ...] = tuple(k for k in get_args(ClaimKind) if k in MEDIA_CLAIM_KINDS)
WEAK_KINDS: tuple[EvidenceKind, ...] = ("observed", "inferred", "detector")
GATE_KINDS = frozenset({"computed", "read"})
CONTEXT_KINDS = frozenset({"time", "place", "event"})
ORIGINS = (
    "subject",
    "agent",
    "domain:a.com",
    "domain:b.com",
    "domain:c.org",
    "service:x",
    "account:x/someone",
)
COMPUTED_FAMILIES = ("c2pa", "exif", "match", "wayback")
DETECTOR_FAMILIES = ("ela", "noise", "match", "ai-detector:x", "ai-detector:y")
EXAMPLES = settings(max_examples=200, deadline=None, suppress_health_check=[HealthCheck.too_slow])

C = GateTag
CONTRA_TAGS = frozenset({C.EARLIER_COPY, C.CONTEXT_CONTRA, C.FACTCHECK_MATCH})
# 8.1 step 1: the tags the conflict check reads on items of every kind, wherever they are.
CONFLICT_TAGS = frozenset(
    {
        C.C2PA_CAPTURE,
        C.ORIGIN_TRACED,
        C.C2PA_AI,
        C.ORIGIN_AI,
        C.META_AI,
        C.WATERMARK_AI,
        C.FACTCHECK_AI,  # M6-18 (ADR-0030 section 3): as ORIGIN_AI
        C.LOCAL_EDIT,
        C.FACTCHECK_EDIT,  # M6-18 (ADR-0030 section 3): as LOCAL_EDIT
        C.NEAR_LIMIT_HOLD,  # M4-14: on the AI and edit side of every pair
        C.TRACED_HOLD,  # M6-23 (ADR-0030 section 13): on the capture side, as ORIGIN_TRACED
        # M6-06 (ADR-0028 Q3 (b) 3, EVIDENCE-RULES 8.1 step 5): a C2PA_AI_EDIT on an item of any
        # kind, target, direction or strength withholds AUTHENTIC
        C.C2PA_AI_EDIT,
    }
)
AI_TAGS = frozenset({C.C2PA_AI, C.ORIGIN_AI, C.META_AI, C.WATERMARK_AI, C.FACTCHECK_AI})
# 8.1 step 2: the AI tags that decide alone (FACTCHECK_AI: ADR-0030 section 3).
STRONG_AI_TAGS = frozenset({C.C2PA_AI, C.FACTCHECK_AI})
EDIT_TAGS = frozenset({C.LOCAL_EDIT, C.FACTCHECK_EDIT})
# 8.1 step 2: the AI tags that decide only with an outside corroboration (ADR-0021 section 6).
CORROBORATED_TAGS = frozenset({C.ORIGIN_AI, C.META_AI, C.WATERMARK_AI})
OUTSIDE = ("domain:", "account:", "service:")


def shows_conflict(shown: frozenset[GateTag]) -> bool:
    """8.1 step 1 written out (ADR-0016 section 4): C2PA_CAPTURE, ORIGIN_TRACED or TRACED_HOLD
    with an AI tag or NEAR_LIMIT_HOLD, or C2PA_CAPTURE with LOCAL_EDIT or FACTCHECK_EDIT (M4-14:
    the hold sits on the AI and edit side of every pair; ADR-0030 section 3; TRACED_HOLD forms
    ORIGIN_TRACED's pairs, ADR-0030 section 13)."""
    against = AI_TAGS | {C.NEAR_LIMIT_HOLD}
    capture_tags = {C.C2PA_CAPTURE, C.ORIGIN_TRACED, C.TRACED_HOLD}
    capture = bool(shown & capture_tags) and bool(shown & against)
    return capture or (C.C2PA_CAPTURE in shown and bool(shown & EDIT_TAGS))


# Section 8: the tags a supporting gate item for each hypothesis can satisfy a gate with.
SUPPORT_GATES: Mapping[str, frozenset[GateTag]] = {
    "H:ai_generated": AI_TAGS,
    # C2PA_AI_EDIT: ADR-0017; FACTCHECK_EDIT: ADR-0030 section 3
    "H:manipulated": frozenset({C.LOCAL_EDIT, C.C2PA_AI_EDIT, C.FACTCHECK_EDIT}),
    "H:authentic": frozenset({C.C2PA_CAPTURE, C.ORIGIN_TRACED}),
}


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    target = ctx.target_object
    if not isinstance(target, Mapping):
        return frozenset()
    return frozenset(GateTag(t) for t in target.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(SUBJECT_SCHEMA, tags_from_file)
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


# --- Generated boards ---------------------------------------------------------------------------

Form = Literal[
    "result",
    "pointer",
    "untagged",
    "subject",
    "no-predicate",
    "other-run",
    "untraced",
    "text",
    "picture",
]
# "picture" is what every observed item cites (ADR-0028 Q1); it is chosen by kind, not drawn.
FORMS: tuple[Form, ...] = tuple(f for f in get_args(Form) if f != "picture")
# A computed item must cite a traced output envelope of this run (section 4).
COMPUTED_FORMS: tuple[Form, ...] = ("result", "pointer", "untagged", "subject", "no-predicate")


@dataclass(frozen=True)
class Cited:
    """An evidence item and the content of the file it cites."""

    evidence: Evidence
    data: bytes


@dataclass(frozen=True)
class Scenario:
    claims: tuple[Claim, ...]
    items: tuple[Cited, ...]
    merges: tuple[OriginMerge, ...]
    merge_files: tuple[bytes, ...]

    def board(self) -> Board:
        return Board(
            mode="media",
            run_id=RUN_ID,
            revision=1,
            subject=Subject(
                files=[SUBJECT_REF],
                claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
            ),
            claims=list(self.claims),
            evidence=[c.evidence for c in self.items],
            merges=list(self.merges),
        )


def envelope(
    result: object, *, schema: str = TEST_SCHEMA, run_id: str = RUN_ID, traced: bool = True
) -> bytes:
    return json.dumps(
        {
            "schema": schema,
            "tool": "test",
            "tool_version": "0.0.0",
            "created_at": "2026-03-04T05:06:07Z",
            "run_id": run_id,
            "inputs": [SUBJECT_REF.model_dump()] if traced else [],
            "params": {},
            "result": result,
        },
        sort_keys=True,
    ).encode()


def cited_file(
    number: int, form: Form, tags: Sequence[GateTag], decoy: Sequence[GateTag]
) -> tuple[str, str | None, bytes]:
    """(path, pointer, content) of the file item `number` cites; every form holds `QUOTE`.

    Each envelope holds `number`, so two items never cite the same output by accident: one
    output takes one family (section 5), and intake would refuse a second."""
    shown = sorted(str(t) for t in tags)
    if form == "text":
        return f"pages/e{number}.txt", None, PAGE_TEXT.encode()
    if form == "picture":  # a crop: the PNG signature is what the board sniffs
        return f"crops/e{number}.png", None, b"\x89PNG\r\n\x1a\n" + str(number).encode()
    path = f"out/e{number}.json"
    if form == "pointer":
        result: object = {
            "n": number,
            "candidates": [
                {"tags": sorted(str(t) for t in decoy), "text": "an unrelated picture"},
                {"tags": shown, "text": QUOTE},
            ],
        }
        return path, "/result/candidates/1", envelope(result)
    if form == "untagged":
        return path, None, envelope({"n": number, "text": QUOTE})
    if form == "subject":
        return (
            path,
            None,
            envelope({"n": number, "tags": shown, "text": QUOTE}, schema=SUBJECT_SCHEMA),
        )
    if form == "no-predicate":
        return (
            path,
            None,
            envelope({"n": number, "tags": shown, "text": QUOTE}, schema=NO_PREDICATE_SCHEMA),
        )
    if form == "untraced":  # recorded, but no subject file among its inputs: no tags
        return path, None, envelope({"n": number, "tags": shown, "text": QUOTE}, traced=False)
    if form == "other-run":
        return (
            path,
            None,
            envelope({"n": number, "tags": shown, "text": QUOTE}, run_id=OTHER_RUN_ID),
        )
    return path, None, envelope({"n": number, "tags": shown, "text": QUOTE})


def detector_place(family: str | None) -> tuple[str, Direction] | None:
    """The only (target, direction) an item of a detector family may have (ADR-0021 sections 3
    and 7): generated items keep to it, as intake would refuse anything else."""
    targets = detector_targets("detector", family, None, "")
    return None if not targets else (min(targets), "supports")


def make_item(
    number: int,
    target: str,
    direction: Direction = "supports",
    *,
    kind: EvidenceKind = "computed",
    strength: float = 20.0,
    origin: str = "subject",
    family: str | None = None,
    form: Form = "result",
    tags: Sequence[GateTag] = (),
    decoy: Sequence[GateTag] = (),
) -> Cited:
    if family is None and kind in ("computed", "detector"):
        family = "match"
    place = detector_place(family)
    if place is not None:
        target, direction = place
    elif kind == "detector" and target not in ("H:manipulated", "H:ai_generated"):
        # ADR-0025 section 1 and amendment A1 (M5-05): intake refuses a detector item on
        # H:authentic or on a claim (no generated schema declares an item rule).
        target = "H:manipulated"
    if kind in ("observed", "inferred"):
        origin = "agent"  # the agent's own items, whatever they cite (B-088, ADR-0023 1.1)
    elif form == "subject":
        origin = "subject"  # the schema's declared origin (section 5)
    elif form == "text":  # a fetched page: its origin is derived from the final URL (ADR-0015)
        origin = origin if origin.startswith("domain:") else "domain:a.com"
    if kind == "read" and form == "other-run":
        form = "untraced"  # read cites only recorded outputs of this run (ADR-0015 section 2)
    if kind == "observed":
        form = "picture"  # an observed item cites a picture (ADR-0028 Q1, M6-06)
    path, pointer, data = cited_file(number, form, tags, decoy)
    evidence = Evidence.model_validate(
        {
            "id": f"E{number}",
            "target": target,
            "direction": direction,
            "kind": kind,
            "strength": strength,
            "file": path,
            "file_sha256": hashlib.sha256(data).hexdigest(),
            "cited_schema": envelope_schema(data, path),
            "pointer": pointer,
            "quote": QUOTE if kind == "read" else None,
            "origin": origin,
            "family": family,
            "why": f"generated item {number}",
        }
    )
    return Cited(evidence, data)


def _strengths(kind: EvidenceKind) -> st.SearchStrategy[float]:
    cap = KIND_CAPS[kind]
    return st.one_of(
        st.just(1.0),
        st.just(cap),
        # The gate floor of ADR-0030 section 7 and its neighbours.
        st.sampled_from([1.4, math.nextafter(GATE_FLOOR, 1.0), GATE_FLOOR]),
        st.sampled_from([s for s in (2.0, 5.0, 9.99, 10.0) if s <= cap]),
        st.floats(min_value=1.0, max_value=cap),
    )


def _families(kind: EvidenceKind) -> st.SearchStrategy[str | None]:
    if kind == "computed":
        return st.sampled_from(COMPUTED_FAMILIES)
    if kind == "detector":
        return st.sampled_from(DETECTOR_FAMILIES)
    # Intake keeps a family on other kinds too; grouping ignores it (`group_label`).
    return st.one_of(st.none(), st.sampled_from(COMPUTED_FAMILIES))


# Strategies are built once: building them on every draw costs more than the rules they test.
STRENGTHS = {kind: _strengths(kind) for kind in KINDS}
FAMILIES = {kind: _families(kind) for kind in KINDS}
DIRECTIONS: st.SearchStrategy[Direction] = st.sampled_from(["supports", "contradicts"])
ANY_ORIGIN = st.sampled_from(ORIGINS)
TAG_SETS = st.lists(st.sampled_from(list(GateTag)), max_size=3, unique=True)
ItemRow = tuple[
    EvidenceKind, int, Direction, float, str, str | None, Form, list[GateTag], list[GateTag]
]
ITEM_ROWS: st.SearchStrategy[ItemRow] = st.one_of(
    *(
        st.tuples(
            st.just(kind),
            st.integers(min_value=0, max_value=63),  # the target, modulo the board's targets
            DIRECTIONS,
            STRENGTHS[kind],
            ANY_ORIGIN,
            FAMILIES[kind],
            st.sampled_from(COMPUTED_FORMS if kind == "computed" else FORMS),
            TAG_SETS,
            TAG_SETS,
        )
        for kind in KINDS
    )
)


def random_item(row: ItemRow, number: int, targets: Sequence[str]) -> Cited:
    kind, target, direction, strength, origin, family, form, tags, decoy = row
    return make_item(
        number,
        targets[target % len(targets)],
        direction,
        kind=kind,
        strength=strength,
        origin=origin,
        family=family,
        form=form,
        tags=tags,
        decoy=decoy,
    )


Template = Literal[
    "none",
    "ai-c2pa",
    "ai-meta",
    "ai-origin",
    "manipulated",
    "out-of-context",
    "out-of-context-sun",
    "out-of-context-factcheck",
    "authentic",
]


def template_items(template: Template, claims: Sequence[Claim]) -> list[Cited]:
    """Items that alone meet one verdict (given suitable claims), numbered from E1."""
    items: list[Cited] = []

    def add(target: str, direction: Direction = "supports", **fields: Any) -> None:
        items.append(make_item(len(items) + 1, target, direction, **fields))

    if template == "ai-c2pa":
        add("H:ai_generated", family="c2pa", tags=[C.C2PA_AI])
    elif template == "ai-meta":
        add("H:ai_generated", strength=5.0, family="exif", tags=[C.META_AI])
        add("H:ai_generated", kind="read", strength=5.0, origin="domain:a.com", form="text")
    elif template == "ai-origin":
        add("H:ai_generated", kind="read", strength=10.0, origin="domain:b.com", tags=[C.ORIGIN_AI])
        # ORIGIN_AI needs a corroboration from another outside origin (ADR-0016 section 3).
        add("H:ai_generated", kind="read", strength=5.0, origin="domain:c.org", form="text")
    elif template == "manipulated":
        add("H:manipulated", tags=[C.LOCAL_EDIT])
    elif template == "out-of-context" and claims:
        add(
            claims[0].id, "contradicts", origin="service:x", family="wayback", tags=[C.EARLIER_COPY]
        )
    elif template == "out-of-context-sun" and claims:  # M5-04: any claim kind, as 8.2 reads it
        add(claims[0].id, "contradicts", origin="subject", family="sun",
            tags=[C.CONTEXT_CONTRA])  # fmt: skip
    elif template == "out-of-context-factcheck" and claims:
        # M5-04: on the first claim, whatever its kind; 8.2 counts it for context claims only.
        add(claims[0].id, "contradicts", origin="domain:a.com", family="match",
            tags=[C.NEAR_DUP, C.FACTCHECK_MATCH])  # fmt: skip
    elif template == "authentic":
        add("H:authentic", family="c2pa", tags=[C.C2PA_CAPTURE])
        for claim in claims:
            if claim.kind in CONTEXT_KINDS:
                for origin in ("domain:a.com", "domain:b.com"):
                    add(claim.id, kind="read", strength=10.0, origin=origin, form="text")
    return items


TIME_VALUES = st.integers(min_value=1, max_value=28).map(
    lambda day: TimeValue.model_validate(
        {"start": f"2026-03-{day:02d}T00:00Z", "end": f"2026-03-{day:02d}T23:59Z"}
    )
)
PLACE_VALUES = st.sampled_from([PlaceValue(name="X"), PlaceValue(name="Y")])
CLAIM_VALUES: dict[ClaimKind, st.SearchStrategy[TimeValue | PlaceValue | None]] = {
    kind: st.one_of(st.none(), TIME_VALUES)
    if kind == "time"
    else st.one_of(st.none(), PLACE_VALUES)
    if kind == "place"
    else st.none()
    for kind in CLAIM_KINDS
}
CLAIM_ROWS = st.lists(
    st.one_of(*(st.tuples(st.just(kind), CLAIM_VALUES[kind]) for kind in CLAIM_KINDS)),
    max_size=3,
)
TEMPLATES: st.SearchStrategy[Template] = st.sampled_from(get_args(Template))
# Merges join outside sites linked by a fetch that redirected (ADR-0015 section 5).
DOMAINS = st.sampled_from([o for o in ORIGINS if o.startswith("domain:")])
MERGE_PAIRS = st.lists(st.tuples(DOMAINS, DOMAINS).filter(lambda p: p[0] != p[1]), max_size=2)


def redirect_envelope(into: str, from_: str, number: int) -> bytes:
    """An `irr.fetch/1` output whose one item was requested on `from_` and served by `into`."""
    item = {
        "requested_url": f"https://{from_.removeprefix('domain:')}/m{number}",
        "final_url": f"https://{into.removeprefix('domain:')}/m{number}",
        "outcome": "fetched", "status": 200, "content_type": "text/html", "kind": "page",
        "body": None, "text": None, "text_truncated": False, "sha1_base32": None,
        "title": None, "dates": [], "attributions": [], "ai_statements": [], "image_urls": [],
        "candidate": None, "found_on": None, "notes": [],
    }  # fmt: skip
    result = {"items": [item], "rules_sha256": "0" * 64, "user_agent": "test"}
    return envelope(result, schema="irr.fetch/1", traced=False)


@st.composite
def scenarios(draw: st.DrawFn, *, max_noise: int = 6) -> Scenario:
    claims = tuple(
        Claim(id=f"C{n}", kind=kind, text=f"Claim {n}.", value=value)
        for n, (kind, value) in enumerate(draw(CLAIM_ROWS), start=1)
    )
    items = template_items(draw(TEMPLATES), claims)
    targets = [*(c.id for c in claims), *HYPOTHESES]
    for row in draw(st.lists(ITEM_ROWS, max_size=max_noise)):
        items.append(random_item(row, len(items) + 1, targets))
    pairs = draw(MERGE_PAIRS)
    # A requested domain that redirects to two sites is a redirect hub whose redirects merge
    # nothing (B-091); keep one redirect target per requested domain.
    finals: dict[str, set[str]] = {}
    for a, b in pairs:
        finals.setdefault(b, set()).add(a)
    pairs = [(a, b) for a, b in pairs if len(finals[b]) == 1]
    merge_files = tuple(redirect_envelope(a, b, n) for n, (a, b) in enumerate(pairs, start=1))
    merges = tuple(
        OriginMerge.model_validate(
            {
                "into": a,
                "from": b,
                "file": f"fetch/m{n}.json",
                "file_sha256": hashlib.sha256(data).hexdigest(),
                "pointer": "/result/items/0",
                "why": "copy",
            }
        )
        for n, ((a, b), data) in enumerate(zip(pairs, merge_files, strict=True), start=1)
    )
    return Scenario(claims, tuple(items), merges, merge_files)


def recomputed_tags(board: Board, items: Sequence[Cited]) -> dict[str, frozenset[GateTag]]:
    """The tags `check` hands to `derive_verdict`: computed from each item's cited bytes, recorded
    in a temporary run."""
    return gate_tags_in_temp_run(board, [(c.evidence, c.data) for c in items])


def report_of(scenario: Scenario) -> VerdictReport:
    board = scenario.board()
    return derive_verdict(board, recomputed_tags(board, scenario.items))


def outcome(report: VerdictReport) -> dict[str, Any]:
    """Everything a verdict decides, without the notes (which name evidence IDs)."""
    return {
        "verdict": report.verdict,
        "confidence": report.confidence,
        "integrity": report.integrity,
        "claims": report.claims,
        "scores": report.scores,
        "deciding_gates": [g.model_dump() for g in report.deciding_gates],
        "secondary_findings": report.secondary_findings,
    }


def with_evidence(scenario: Scenario, items: Sequence[Cited]) -> Scenario:
    return replace(scenario, items=tuple(items))


def recast(cited: Cited, number: int | None = None, **fields: Any) -> Cited:
    """`cited` with some fields changed, validated as a new item; the cited file is the same."""
    data = cited.evidence.model_dump()
    data.update(fields)
    if number is not None:
        data["id"] = f"E{number}"
    place = detector_place(data["family"])
    if place is not None:
        data["target"], data["direction"] = place
    if data["kind"] != "read":
        data["quote"] = None
    elif data["quote"] is None:
        data["quote"] = QUOTE
    return Cited(Evidence.model_validate(data), cited.data)


@pytest.mark.parametrize(
    "verdict", ["AUTHENTIC", "OUT_OF_CONTEXT", "MANIPULATED", "AI_GENERATED", "UNVERIFIED"]
)
def test_generated_boards_reach_every_verdict(verdict: str) -> None:
    """The properties below are not vacuous: the generator produces every verdict."""
    found = find(
        scenarios(),
        lambda s: report_of(s).verdict == verdict,
        settings=settings(max_examples=2000, database=None, derandomize=True),
    )
    assert report_of(found).verdict == verdict


@pytest.mark.parametrize("tag", [C.EARLIER_COPY, C.CONTEXT_CONTRA, C.FACTCHECK_MATCH])
def test_generated_boards_reach_out_of_context_through_every_contra_tag(tag: GateTag) -> None:
    """M5-04: the generator reaches `OUT_OF_CONTEXT` decided by each tag of 8.2, so I1, I2, I7
    and I9 run over boards that include `CONTEXT_CONTRA` and `FACTCHECK_MATCH`."""

    def decided_by(s: Scenario) -> bool:
        report = report_of(s)
        return report.verdict == "OUT_OF_CONTEXT" and any(
            u.tag == tag for u in report.deciding_gates
        )

    found = find(scenarios(), decided_by,
                 settings=settings(max_examples=2000, database=None, derandomize=True))  # fmt: skip
    assert decided_by(found)


# --- I1, I2: weak evidence alone ----------------------------------------------------------------


@EXAMPLES
@given(scenarios(), st.data())
def test_I1_only_weak_kinds_never_give_a_verdict(scenario: Scenario, data: st.DataObject) -> None:
    """I1: a board with only observed, inferred and detector items is UNVERIFIED, whatever
    the cited files show and however strong the items are."""
    weak: list[Cited] = []
    for cited in scenario.items:
        kind = data.draw(st.sampled_from(WEAK_KINDS))
        family = data.draw(FAMILIES[kind]) if kind == "detector" else None
        strength = min(cited.evidence.strength, KIND_CAPS[kind])
        weak.append(recast(cited, kind=kind, family=family, strength=strength))
    report = report_of(with_evidence(scenario, weak))
    assert report.verdict == "UNVERIFIED"
    assert report.confidence == "none"
    # Weak items satisfy no gate; the conflict check reads them (8.0 exception, ADR-0013).
    tags = recomputed_tags(with_evidence(scenario, weak).board(), weak)
    shown = frozenset().union(*tags.values())
    assert report.integrity == ("CONFLICT" if shows_conflict(shown) else "UNKNOWN")
    assert set(report.claims.values()) <= {"UNVERIFIED"}
    assert report.deciding_gates == []


@EXAMPLES
@given(scenarios(), st.data())
def test_I2_detector_only_never_gives_ai_generated_or_manipulated(
    scenario: Scenario, data: st.DataObject
) -> None:
    """I2: detector items alone never make AI_GENERATED or MANIPULATED: the aggregate cap
    keeps every target's likelihood ratio within [1/5, 5], below the threshold of 10."""
    detectors = [
        recast(
            cited,
            kind="detector",
            family=data.draw(st.sampled_from(DETECTOR_FAMILIES)),
            origin=data.draw(ANY_ORIGIN),
            strength=min(cited.evidence.strength, KIND_CAPS["detector"]),
        )
        for cited in scenario.items
    ]
    only = with_evidence(scenario, detectors)
    report = report_of(only)
    assert report.verdict not in ("AI_GENERATED", "MANIPULATED")
    assert report.integrity not in ("AI_GENERATED", "MANIPULATED")
    for ratio in likelihood_ratios(only.board()).values():
        assert Fraction(1, 5) <= ratio <= 5


# --- I3: one group counts once -------------------------------------------------------------------


def group_label(item: Evidence) -> str:
    """Section 5: items of any kind citing a schema with a declared origin group by that
    schema, computed and detector items by family, other kinds by kind."""
    if item.cited_schema == SUBJECT_SCHEMA:
        return f"schema:{SUBJECT_SCHEMA}"
    if item.kind in ("computed", "detector") and item.family is not None:
        return item.family
    return item.kind


def plain_scores(board: Board) -> dict[str, float]:
    return {target: s.score for target, s in score_targets(board).items()}


@EXAMPLES
@given(scenarios(), st.data())
def test_I3_items_of_an_existing_group_never_add_beyond_its_maximum(
    scenario: Scenario, data: st.DataObject
) -> None:
    """I3: items added to an existing group (same target, direction and group label: cited
    schema of a declared origin, else family or kind; from the group's origin or one merged
    with it when they support) count only through the group's maximum: up to
    it they change no score; above it they count as one item at their own maximum."""
    assume(scenario.items)
    board = scenario.board()
    base = data.draw(st.sampled_from(scenario.items))
    canon = canonical_origins(board)

    def counted(e: Evidence) -> str:  # merges apply to supporting items only (ADR-0015)
        return canon[e.origin] if e.direction == "supports" else e.origin

    same_origin = (
        sorted(o for o in canon if canon[o] == canon[base.evidence.origin])
        if base.evidence.direction == "supports"
        else [base.evidence.origin]
    )
    key = (
        base.evidence.target,
        base.evidence.direction,
        counted(base.evidence),
        group_label(base.evidence),
    )
    n = len(scenario.items)
    count = data.draw(st.integers(min_value=1, max_value=3))

    def copies(strength: st.SearchStrategy[float]) -> list[Cited]:
        return [
            recast(
                base,
                n + i,
                origin=data.draw(st.sampled_from(same_origin)),
                strength=data.draw(strength),
            )
            for i in range(1, count + 1)
        ]

    # Items of several kinds can share a group (a subject schema's), so its maximum may lie above
    # the base item's own cap: copies stay within both. They also stay within the strongest
    # item of their own class (detector or not): a non-detector copy that reaches a maximum a
    # detector item set is new non-detector evidence, which the detector cap no longer reduces
    # (EVIDENCE-RULES I3, section 4; `test_a_computed_item_at_a_detector_maximum_leaves_the_cap`).
    is_detector = base.evidence.kind == "detector"
    top_same = max(
        e.strength
        for e in board.evidence
        if (e.target, e.direction, counted(e), group_label(e)) == key
        and (e.kind == "detector") == is_detector
    )
    below = st.floats(1.0, min(top_same, KIND_CAPS[base.evidence.kind]))
    weaker = with_evidence(scenario, [*scenario.items, *copies(below)]).board()
    assert plain_scores(weaker) == plain_scores(board)
    assert likelihood_ratios(weaker) == likelihood_ratios(board)

    added = copies(STRENGTHS[base.evidence.kind])
    new_top = max(c.evidence.strength for c in added)
    many = with_evidence(scenario, [*scenario.items, *added]).board()
    one = with_evidence(scenario, [*scenario.items, recast(base, n + 1, strength=new_top)])
    assert plain_scores(many) == plain_scores(one.board())
    assert likelihood_ratios(many) == likelihood_ratios(one.board())
    # Every group counts once, through its strongest item.
    strength_of = {e.id: e.strength for e in many.evidence}
    for score in score_targets(many).values():
        for group in score.groups:
            assert group.strength == max(strength_of[i] for i in group.evidence_ids)
            assert abs(group.contribution) <= math.log(group.strength) + 1e-12


# --- I4: order independence ----------------------------------------------------------------------

ID_LIST = re.compile(r"E[1-9][0-9]*(?:, E[1-9][0-9]*)*")


def number(evidence_id: str) -> int:
    return int(evidence_id[1:])


def renamed(text: str, names: Mapping[str, str]) -> str:
    """`text` with every evidence ID renamed and each list of IDs sorted again."""
    return ID_LIST.sub(
        lambda m: ", ".join(sorted((names[i] for i in m.group(0).split(", ")), key=number)), text
    )


def flipped(merge: OriginMerge) -> OriginMerge:
    """The same merge declared from the other side."""
    data = merge.model_dump(by_alias=True)
    data["into"], data["from"] = merge.from_, merge.into
    return OriginMerge.model_validate(data)


@EXAMPLES
@given(scenarios(), st.data())
def test_I4_order_of_evidence_and_merges_never_changes_the_result(
    scenario: Scenario, data: st.DataObject
) -> None:
    """I4: verdict, statuses and scores do not depend on the order in which evidence and
    merges were added: neither on the order of the board's lists (the report is identical)
    nor on the IDs that another order of adding gives the items (the same report, IDs aside)."""
    reference = report_of(scenario)

    merge_order = data.draw(st.permutations(range(len(scenario.merges))))
    merges = tuple(
        flipped(scenario.merges[i]) if data.draw(st.booleans()) else scenario.merges[i]
        for i in merge_order
    )
    reordered = replace(
        scenario,
        claims=tuple(data.draw(st.permutations(scenario.claims))),
        items=tuple(data.draw(st.permutations(scenario.items))),
        merges=merges,
        merge_files=tuple(scenario.merge_files[i] for i in merge_order),
    )
    assert report_of(reordered).model_dump_json() == reference.model_dump_json()

    order = data.draw(st.permutations(range(len(scenario.items))))
    readded = [recast(scenario.items[i], n) for n, i in enumerate(order, start=1)]
    names = {f"E{n}": scenario.items[i].evidence.id for n, i in enumerate(order, start=1)}
    report = report_of(replace(reordered, items=tuple(readded)))
    assert (report.verdict, report.confidence, report.integrity) == (
        reference.verdict,
        reference.confidence,
        reference.integrity,
    )
    assert report.claims == reference.claims
    assert report.scores == reference.scores
    gates = [
        g.model_copy(
            update={
                "evidence_ids": sorted((names[i] for i in g.evidence_ids), key=number),
                "corroborated_by": sorted((names[i] for i in g.corroborated_by), key=number),
            }
        )
        for g in report.deciding_gates
    ]
    assert gates == reference.deciding_gates
    assert [renamed(s, names) for s in report.secondary_findings] == reference.secondary_findings
    assert sorted(renamed(n, names) for n in report.notes) == sorted(reference.notes)


# --- I5: changed or deleted files ----------------------------------------------------------------

Mutation = Literal["delete", "append", "flip", "truncate", "directory", "grow", "symlink"]
# A lowered size limit for checked files, so that a file grown past it stays small.
SIZE_LIMIT = 1 << 16


def _symlinks_work() -> bool:
    with tempfile.TemporaryDirectory() as tmp:
        try:
            (Path(tmp) / "link").symlink_to(Path(tmp) / "target")
        except OSError:  # Windows without Developer Mode
            return False
    return True


MUTATIONS: tuple[Mutation, ...] = tuple(
    m for m in get_args(Mutation) if m != "symlink" or _symlinks_work()
)


def materialise(scenario: Scenario, root: Path) -> tuple[RunDir, Board, list[str]]:
    """Build the scenario's board through intake in a new run; return the run, the saved
    board and every cited path (evidence and merges, a merge that already holds left out)."""
    subject = root / "subject.jpg"
    subject.write_bytes(SUBJECT_BYTES)
    run = RunDir.create(root / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(
            files=[run.copy_input(subject)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
    )
    for claim in scenario.claims:
        board, _ = add_claim(board, claim.kind, claim.text, claim.value)
    cited: list[str] = []
    for item in scenario.items:
        e = item.evidence
        record_test_file(run, e.file, item.data)
        if e.file.endswith(".txt"):  # a fetched page (ADR-0015 section 1)
            record_fetch(run, f"https://{e.origin.removeprefix('domain:')}/{e.id}", rel=e.file)
        spec = EvidenceSpec(
            target=e.target,
            direction=e.direction,
            kind=e.kind,
            strength=e.strength,
            file=e.file,
            pointer=e.pointer,
            quote=e.quote,
            origin=e.origin,
            family=e.family,
            why=e.why,
        )
        board, _ = add_evidence(board, run, spec)
        cited.append(e.file)
    for merge, content in zip(scenario.merges, scenario.merge_files, strict=True):
        record_test_file(run, merge.file, content)
        try:
            board, _ = add_merge(
                board,
                run,
                into=merge.into,
                from_=merge.from_,
                file=merge.file,
                pointer=merge.pointer,
                why=merge.why,
            )
        except BadInputError:  # the merge already holds through earlier ones
            continue
        cited.append(merge.file)
    return run, save_board(run, board, expected_revision=0), cited


def mutate(path: Path, mutation: Mutation, data: st.DataObject, outside: Path) -> None:
    content = path.read_bytes()
    if mutation == "delete":
        path.unlink()
    elif mutation == "append":
        path.write_bytes(content + data.draw(st.binary(min_size=1, max_size=8)))
    elif mutation == "flip":
        at = data.draw(st.integers(0, len(content) - 1))
        path.write_bytes(content[:at] + bytes([content[at] ^ 1]) + content[at + 1 :])
    elif mutation == "truncate":
        path.write_bytes(content[: data.draw(st.integers(0, len(content) - 1))])
    elif mutation == "directory":
        path.unlink()
        path.mkdir()
    elif mutation == "grow":
        path.write_bytes(content + b" " * SIZE_LIMIT)
    else:  # an identical copy outside the run, reached through a symlink at the cited path
        copy = outside / f"{path.name}.copy"
        copy.write_bytes(content)
        path.unlink()
        path.symlink_to(copy)


@EXAMPLES
@given(scenarios(max_noise=4), st.sampled_from(MUTATIONS), st.data())
def test_I5_changing_or_deleting_a_cited_file_fails_check_and_refuses_verdict(
    scenario: Scenario, mutation: Mutation, data: st.DataObject
) -> None:
    """I5: after any cited file (of evidence or of an origin merge) is changed, replaced or
    deleted, `check` reports a violation and `board.py verdict` refuses (exit 1) and writes
    nothing."""
    with (
        tempfile.TemporaryDirectory() as tmp,
        mock.patch.object(board_evidence, "MAX_TEXT_BYTES", SIZE_LIMIT),
    ):
        run, board, cited = materialise(scenario, Path(tmp))
        assume(cited)
        tags = recomputed_tags(board, scenario.items)
        assert [e.gate_tags for e in board.evidence] == [sorted(tags[e.id]) for e in board.evidence]
        before, _ = check_board(board, run)
        assert before.violations == []

        target = data.draw(st.sampled_from(cited))
        mutate(run.path / target, mutation, data, Path(tmp))
        after, after_tags = check_board(board, run)
        assert after.violations
        assert any(target in v.message for v in after.violations)
        for e in board.evidence:
            if e.file == target:
                assert after_tags[e.id] == frozenset()  # nothing in a changed file counts
        assert board_cli.main(["verdict", "--run", str(run.path)]) == 1
        assert not (run.path / "report").exists()


# --- I6: quotes ----------------------------------------------------------------------------------

WORDS = (
    "flood",
    "bridge",
    "River",
    "MARCH",
    "2026",
    "\uff12\uff10\uff12\uff16",  # fullwidth digits: 2026 after NFKC
    "photo",
    "taken",
    "near",
    "the",
    "on",
    "authentic",
    "inauthentic",
    "in\u00adauthentic",  # a soft hyphen keeps the word whole
    "x-ray",
    "o\u2019clock",
    "o'clock",
    "\u201cquoted\u201d",
)
SEPARATORS = (" ", "  ", "\n", ", ", ". ", " \u2013 ")
QuoteMode = Literal["slice", "words", "span"]


@dataclass(frozen=True)
class Document:
    """A cited text file: its name and bytes, the texts a quote may come from (with the span
    of every word in them), and text in the file that can never back a quote."""

    name: str
    data: bytes
    texts: tuple[str, ...]
    spans: tuple[tuple[tuple[int, int], ...], ...]
    hidden: str


def joined(words: Sequence[str], seps: Sequence[str]) -> tuple[str, tuple[tuple[int, int], ...]]:
    text, spans = words[0], [(0, len(words[0]))]
    for sep, word in zip(seps, words[1:], strict=True):
        text += sep
        spans.append((len(text), len(text) + len(word)))
        text += word
    return text, tuple(spans)


@st.composite
def documents(draw: st.DrawFn) -> Document:
    """A `.txt`, `.md` or `.json` document of random words. In a `.json` envelope the words
    are split over two string values of `result`, and `params` holds other words."""
    words = draw(st.lists(st.sampled_from(WORDS), min_size=3, max_size=12))
    seps = [draw(st.sampled_from(SEPARATORS)) for _ in words[1:]]
    suffix = draw(st.sampled_from([".txt", ".md", ".json"]))
    if suffix != ".json":
        text, spans = joined(words, seps)
        return Document(f"pages/doc{suffix}", text.encode(), (text,), (spans,), "")
    cut = draw(st.integers(1, len(words) - 1))
    first, first_spans = joined(words[:cut], seps[: cut - 1])
    second, second_spans = joined(words[cut:], seps[cut:])
    hidden = " ".join(draw(st.lists(st.sampled_from(WORDS), min_size=2, max_size=5)))
    data = envelope({"a": first, "b": second}).replace(
        b'"params": {}', json.dumps({"params": {"query": hidden}})[1:-1].encode()
    )
    return Document("out/doc.json", data, (first, second), (first_spans, second_spans), hidden)


def occurs_as_words(text: str, needle: str) -> bool:
    """Oracle for section 3 (`quote`) written out: `needle` occurs in `text` (both normalised)
    and neither end of the occurrence touches a word character beyond it, where the needle's
    own end is a word character. Word characters are letters, digits and the characters that
    join them without a visible gap (format characters, combining marks)."""

    def word(ch: str) -> bool:
        return (
            ch.isalnum() or unicodedata.category(ch)[0] == "M" or unicodedata.category(ch) == "Cf"
        )

    for match in re.finditer(f"(?={re.escape(needle)})", text):
        start, end = match.start(), match.start() + len(needle)
        if word(needle[0]) and start > 0 and word(text[start - 1]):
            continue
        if word(needle[-1]) and end < len(text) and word(text[end]):
            continue
        return True
    return False


@pytest.fixture(scope="module")
def intake_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[RunDir, Board]:
    """A run whose (unsaved) board has claim C1, with a page and an envelope to cite."""
    root = tmp_path_factory.mktemp("intake")
    subject = root / "subject.jpg"
    subject.write_bytes(SUBJECT_BYTES)
    run = RunDir.create(root / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[run.copy_input(subject)], claimed_context=UntrustedText(text="X")),
    )
    board, _ = add_claim(board, "event", "A flood in X.", None)
    for rel, content in (("pages/page.txt", PAGE_TEXT.encode()), ("out/e.json", envelope({}))):
        record_test_file(run, rel, content)
    record_fetch(run, "https://a.com/page", rel="pages/page.txt")
    return run, board


def read_spec(file: str, quote: str) -> EvidenceSpec:
    return EvidenceSpec(
        target="C1",
        direction="supports",
        kind="read",
        strength=4.0,
        file=file,
        quote=quote,
        origin="domain:a.com",
        why="The page says so.",
    )


@settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(documents(), st.sampled_from(get_args(QuoteMode)), st.data())
def test_I6_read_item_whose_quote_is_absent_is_rejected_at_add_time(
    intake_run: tuple[RunDir, Board], doc: Document, mode: QuoteMode, data: st.DataObject
) -> None:
    """I6: a `read` item is accepted only if its quote occurs in the cited file (normalised,
    whole words, within one string value of an envelope's `result`); a quote that does not
    occur there as whole words, also one found only in `params`, across two values or inside a
    longer word, is rejected at add time and the board is not changed; a quote that does occur
    is accepted; a Markdown file never backs a quote (markup)."""
    run, board = intake_run
    record_test_file(run, doc.name, doc.data)  # an envelope is a recorded output
    if doc.name.endswith(".txt"):  # a page's text is quoted from a fetch (ADR-0015 section 2)
        record_fetch(run, "https://a.com/doc", rel=doc.name)
    if mode == "slice":
        which = data.draw(st.integers(0, len(doc.texts) - 1))
        spans = doc.spans[which]
        i = data.draw(st.integers(0, len(spans) - 1))
        j = data.draw(st.integers(i, len(spans) - 1))
        quote = doc.texts[which][spans[i][0] : spans[j][1]]
        quote = data.draw(st.sampled_from([quote, quote.upper(), quote.lower()]))
    elif mode == "words":
        quote = " ".join(data.draw(st.lists(st.sampled_from(WORDS), min_size=2, max_size=5)))
    else:  # across the two values of an envelope, or words only `params` holds
        assume(len(doc.texts) == 2)
        last, first = doc.spans[0][-1], doc.spans[1][0]
        across = f"{doc.texts[0][last[0] : last[1]]} {doc.texts[1][first[0] : first[1]]}"
        quote = data.draw(st.sampled_from([across, doc.hidden]))
    needle = normalize_text(quote)
    found = any(occurs_as_words(normalize_text(t), needle) for t in doc.texts)
    if mode == "slice":
        assert found  # the generator cut whole words
    if doc.name.endswith(".md"):  # markup: cited through its extracted text, never quoted
        with pytest.raises(BadInputError, match="Markdown"):
            add_evidence(board, run, read_spec(doc.name, quote))
    elif quote_letters(quote) < 8 or not found:
        with pytest.raises(BadInputError, match="quote"):
            add_evidence(board, run, read_spec(doc.name, quote))
    else:
        updated, result = add_evidence(board, run, read_spec(doc.name, quote))
        assert result.evidence.quote == quote
        assert updated.evidence == [*board.evidence, result.evidence]


# --- I13, I14: read cites fetched files or allowed outputs; derived origins (ADR-0015) ----------

SOURCE_SCHEMA = "irr.test/3"  # an origin resolver, as irr.match/1 will have (M3-03)
CitedForm = Literal[
    "fetched", "hand-txt", "edited-fetched", "recorded", "unrecorded", "other-run",
    "fetch-output", "revsearch-output", "match-output", "firstseen-output", "source",
]  # fmt: skip
CITED_FORMS: tuple[CitedForm, ...] = get_args(CitedForm)
FINAL_URLS = (
    "https://a.com/p",
    "https://www.a.com/q",
    "https://b.com/p",
    "https://web.archive.org/web/2020/https://a.com/p",
)
_counter = itertools.count()


def source_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """Test resolver: a candidate at `/result/candidates/<i>` names its page's domain."""
    if pointer is None or not re.fullmatch(r"/result/candidates/[0-9]+", pointer):
        return None
    domain = target.get("domain") if isinstance(target, Mapping) else None
    return f"domain:{domain}" if isinstance(domain, str) else None


def cite(run: RunDir, form: CitedForm, url: str) -> tuple[str, str | None, str | None]:
    """Write a file of `form` holding QUOTE; return (path, pointer, derived origin or None)."""
    n = next(_counter)
    if form in ("fetched", "hand-txt", "edited-fetched"):
        rel = f"pages/i{n}.txt"
        if form == "hand-txt":
            (run.path / "pages").mkdir(exist_ok=True)
            (run.path / rel).write_text(PAGE_TEXT, encoding="utf-8")
            return rel, None, None
        record_fetch(run, url, PAGE_TEXT, rel=rel)
        if form == "edited-fetched":
            (run.path / rel).write_text(PAGE_TEXT + "edited\n", encoding="utf-8")
            return rel, None, None
        return rel, None, domain_origin(url)  # a Wayback capture: the archived site (B-090)
    rel = f"out/i{n}.json"
    if form == "unrecorded":
        (run.path / "out").mkdir(exist_ok=True)
        (run.path / rel).write_bytes(envelope({"n": n, "text": QUOTE}))
        return rel, None, None
    if form == "other-run":
        record_test_file(run, rel, envelope({"n": n, "text": QUOTE}, run_id=OTHER_RUN_ID))
        return rel, None, None
    if form == "source":
        result = {"n": n, "candidates": [{"domain": "c.org", "text": QUOTE}]}
        record_test_file(run, rel, envelope(result, schema=SOURCE_SCHEMA))
        return rel, "/result/candidates/0", "domain:c.org"
    schema = {
        "recorded": TEST_SCHEMA,
        "fetch-output": "irr.fetch/1",
        "revsearch-output": "irr.revsearch/1",
        "match-output": "irr.match/1",
        "firstseen-output": "irr.firstseen/1",
    }[form]
    record_test_file(run, rel, envelope({"n": n, "text": QUOTE}, schema=schema))
    return rel, None, None


@pytest.fixture(scope="module")
def origin_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[RunDir, Board]:
    root = tmp_path_factory.mktemp("origins")
    subject = root / "subject.jpg"
    subject.write_bytes(SUBJECT_BYTES)
    run = RunDir.create(root / "runs", subject, run_id=RUN_ID)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[run.copy_input(subject)], claimed_context=UntrustedText(text="X")),
    )
    board, _ = add_claim(board, "event", "A flood in X.", None)
    return run, board


@pytest.fixture
def source_resolver() -> None:
    register_origin_resolver(SOURCE_SCHEMA, source_origin)  # cleared by `registry`


@settings(
    max_examples=150,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(st.sampled_from(CITED_FORMS), st.sampled_from(FINAL_URLS), st.sampled_from(ORIGINS))
def test_I13_read_items_cite_fetched_files_or_allowed_recorded_outputs(
    origin_run: tuple[RunDir, Board], source_resolver: None, form: CitedForm, url: str,
    typed: str,
) -> None:  # fmt: skip
    """I13: a `read` item is accepted (and then passes `check`) only when it cites a fetched
    `.txt` (listed with its current bytes by a recorded fetch output of this run) or a recorded
    `.json` output of this run whose schema is neither the board's own nor one of the four M3
    schemas; anything else is refused at add time as `READ_NOT_FETCHED`."""
    run, board = origin_run
    rel, pointer, derived = cite(run, form, url)
    spec = EvidenceSpec(target="C1", direction="supports", kind="read", strength=4.0, file=rel,
                        pointer=pointer, quote=QUOTE, origin=derived or typed,
                        why="I13")  # fmt: skip
    if form not in ("fetched", "recorded", "source"):
        with pytest.raises(board_evidence.OriginRuleError) as caught:
            add_evidence(board, run, spec)
        assert caught.value.violation == "READ_NOT_FETCHED"
        return
    updated, result = add_evidence(board, run, spec)
    issues, _ = check_board(updated, run)
    assert not {"READ_NOT_FETCHED", "ORIGIN_MISMATCH"} & {i.code for i in issues.issues}
    assert result.evidence.origin == (derived or normalize_origin(typed))


@settings(
    max_examples=150,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(
    st.sampled_from(("fetched", "source")),
    st.sampled_from(KINDS),
    st.sampled_from(FINAL_URLS),
    st.one_of(st.none(), st.sampled_from(ORIGINS)),
)
def test_I14_items_citing_fetched_files_or_resolver_schemas_carry_the_derived_origin(
    origin_run: tuple[RunDir, Board], source_resolver: None, form: CitedForm,
    kind: EvidenceKind, url: str, typed: str | None,
) -> None:  # fmt: skip
    """I14: an item of any kind but `observed` and `inferred` citing a fetched file, or an object
    of a schema with an origin resolver, is stored with the derived origin (`domain:` of the
    fetch item's final URL, of the archived URL for a Wayback capture, or the resolver's result);
    the agent's own items carry `agent` (B-088); a typed origin is accepted only when it equals
    it."""
    run, board = origin_run
    rel, pointer, derived = cite(run, form, url)
    assert derived is not None
    if kind in ("observed", "inferred"):
        derived = "agent"  # B-088: the agent's own items, whatever they cite
    if form == "fetched" and kind == "computed":
        return  # a page is not a measurement: computed is refused for its own reasons
    family = "match" if kind in ("computed", "detector") else None
    target = "H:manipulated" if kind == "detector" else "C1"  # M5-05: amendment A1
    spec = EvidenceSpec(target=target, direction="supports", kind=kind, strength=2.0, file=rel,
                        pointer=pointer, quote=QUOTE if kind == "read" else None,
                        origin=typed, family=family, why="I14")  # fmt: skip
    if typed is not None and normalize_origin(typed) != derived:
        with pytest.raises(board_evidence.OriginRuleError) as caught:
            add_evidence(board, run, spec)
        assert caught.value.violation == "ORIGIN_MISMATCH"
        return
    if kind == "observed":  # ADR-0028 Q1 (M6-06): an observed item cites a picture
        with pytest.raises(board_evidence.CitationRuleError) as refused:
            add_evidence(board, run, spec)
        assert refused.value.violation == "OBSERVED_NOT_PICTURE"
        return
    updated, result = add_evidence(board, run, spec)
    assert result.evidence.origin == derived
    issues, _ = check_board(updated, run)
    assert not {"ORIGIN_MISMATCH", "ORIGIN_UNRESOLVED"} & {i.code for i in issues.issues}


# --- I7: OUT_OF_CONTEXT needs a contradicting gate -----------------------------------------------


def contra_tags_for(board: Board, claim_id: str) -> frozenset[GateTag]:
    """8.2 written out: FACTCHECK_MATCH counts only against a time, place or event claim
    (M5-04, ADR-0026 section 6)."""
    (claim,) = [c for c in board.claims if c.id == claim_id]
    if claim.kind in CONTEXT_KINDS:
        return CONTRA_TAGS
    return CONTRA_TAGS - {C.FACTCHECK_MATCH}


def contradicting_gate_items(
    board: Board, tags: Mapping[str, frozenset[GateTag]], claim_id: str
) -> list[Evidence]:
    """Section 8.0 and 8.2 written out: contradicting computed or read items of strength at
    least 1.5 (ADR-0030 section 7) for the claim that carry EARLIER_COPY, CONTEXT_CONTRA or
    (for a time, place or event claim) FACTCHECK_MATCH."""
    return [
        e
        for e in board.evidence
        if e.target == claim_id
        and e.direction == "contradicts"
        and e.kind in GATE_KINDS
        and e.strength >= GATE_FLOOR
        and tags[e.id] & contra_tags_for(board, claim_id)
    ]


@EXAMPLES
@given(scenarios())
def test_I7_out_of_context_needs_a_contradicting_gate_item(scenario: Scenario) -> None:
    """I7: OUT_OF_CONTEXT (and every CONTRADICTED claim) rests on a contradicting gate item
    for that claim carrying EARLIER_COPY, CONTEXT_CONTRA or FACTCHECK_MATCH, with the claim's
    likelihood ratio at most 1/10; without those tags no claim is contradicted."""
    board = scenario.board()
    tags = recomputed_tags(board, scenario.items)
    report = derive_verdict(board, tags)
    ratios = likelihood_ratios(board)
    contradicted = [c for c, status in report.claims.items() if status == "CONTRADICTED"]
    if report.verdict == "OUT_OF_CONTEXT":
        assert contradicted
    for claim_id in contradicted:
        assert contradicting_gate_items(board, tags, claim_id)
        assert ratios[claim_id] <= Fraction(1, 10)
    without = {eid: t - CONTRA_TAGS for eid, t in tags.items()}
    stripped = derive_verdict(board, without)
    assert stripped.verdict != "OUT_OF_CONTEXT"
    assert "CONTRADICTED" not in stripped.claims.values()
    # 8.2 (M5-04): FACTCHECK_MATCH alone never contradicts a source or other claim.
    only_factcheck = {eid: (t - CONTRA_TAGS) | ({C.FACTCHECK_MATCH} if t & CONTRA_TAGS else set())
                      for eid, t in tags.items()}  # fmt: skip
    for claim in board.claims:
        if claim.kind not in CONTEXT_KINDS:
            assert derive_verdict(board, only_factcheck).claims[claim.id] != "CONTRADICTED"


# --- I8: strength caps ---------------------------------------------------------------------------

any_strength = st.one_of(
    st.floats(),
    st.floats(min_value=0.5, max_value=30.0),
    st.sampled_from(
        [*KIND_CAPS.values(), 1.0, math.nextafter(1.0, 0.0), -0.0, math.inf, -math.inf, math.nan]
    ),
    st.sampled_from(list(KIND_CAPS.values())).map(lambda cap: math.nextafter(cap, math.inf)),
)


@settings(
    max_examples=200,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
)
@given(st.sampled_from(KINDS), any_strength)
def test_I8_strength_is_clamped_to_the_cap_and_invalid_strengths_are_rejected(
    intake_run: tuple[RunDir, Board], kind: EvidenceKind, strength: float
) -> None:
    """I8: at add time a strength above the kind's cap is stored as the cap (the requested
    value kept and the clamp reported), a strength that is not finite or below 1 is rejected;
    a stored item above its cap or not finite never loads (a hand-edited board)."""
    run, board = intake_run
    cap = KIND_CAPS[kind]
    crop = run.path / "crops" / "c.png"  # an observed item cites a picture (ADR-0028 Q1)
    if not crop.exists():
        crop.parent.mkdir(exist_ok=True)
        crop.write_bytes(b"\x89PNG\r\n\x1a\n crop")
    spec = EvidenceSpec(
        # ADR-0025 section 1 (M5-05): a detector item never has target H:authentic.
        target="H:manipulated" if kind == "detector" else "H:authentic",
        direction="supports",
        kind=kind,
        strength=strength,
        file={"computed": "out/e.json", "observed": "crops/c.png"}.get(kind, "pages/page.txt"),
        quote=QUOTE if kind == "read" else None,
        # A fetched page's origin is derived (ADR-0015 section 3); the test schema's is free.
        origin="subject" if kind == "computed" else None,
        family="match" if kind in ("computed", "detector") else None,
        why="Generated strength.",
    )
    valid = math.isfinite(strength) and strength >= 1.0
    if not valid:
        with pytest.raises(BadInputError, match="strength"):
            add_evidence(board, run, spec)
    else:
        _, result = add_evidence(board, run, spec)
        stored = result.evidence
        if strength > cap:
            assert (stored.strength, stored.strength_requested, result.clamped) == (
                cap,
                strength,
                True,
            )
        else:
            assert (stored.strength, stored.strength_requested, result.clamped) == (
                strength,
                None,
                False,
            )
        assert Evidence.model_validate_json(stored.model_dump_json()) == stored
    hand_edited = {
        "id": "E1",
        "target": "H:authentic",
        "direction": "supports",
        "kind": kind,
        "strength": strength,
        "file": "out/e.json" if kind == "computed" else "pages/page.txt",
        "file_sha256": "a" * 64,
        "cited_schema": TEST_SCHEMA if kind == "computed" else None,
        "quote": QUOTE if kind == "read" else None,
        "origin": "subject",
        "family": "match" if kind in ("computed", "detector") else None,
        "why": "Hand-edited.",
    }
    if valid and strength <= cap:
        assert Evidence.model_validate(hand_edited).strength == strength
    else:
        with pytest.raises(ValidationError):
            Evidence.model_validate(hand_edited)


# --- I9: tags come from the file -----------------------------------------------------------------

ALL_TAGS = list(GateTag)
VALUE_FREE_KINDS: st.SearchStrategy[ClaimKind] = st.sampled_from(CLAIM_KINDS)


def everything_visible(ctx: GateContext) -> frozenset[GateTag]:
    """A predicate whose tags depend on every value the context exposes."""
    digest = hashlib.sha256(repr(ctx).encode()).digest()
    return frozenset(tag for tag, byte in zip(ALL_TAGS, digest, strict=False) if byte % 2)


@EXAMPLES
@given(scenarios(), st.data())
def test_I9_tags_depend_only_on_file_pointer_and_target_claim(
    scenario: Scenario, data: st.DataObject
) -> None:
    """I9: an item's tags do not change when its why, family, origin, strength, direction or
    kind change, nor with the target claim's wording (or its kind, where it has no value) or
    the rest of the board (other items, merges, other claims), even for a predicate that
    reacts to everything it is shown."""
    assume(scenario.items)
    register_gate(TEST_SCHEMA, everything_visible)
    cited = data.draw(st.sampled_from(scenario.items))
    # Only an envelope can be cited as computed (the model needs its schema).
    kinds = [k for k in KINDS if k != "computed" or cited.evidence.cited_schema is not None]
    kind = data.draw(st.sampled_from(kinds))
    varied = recast(
        cited,
        kind=kind,
        direction=data.draw(DIRECTIONS),
        strength=data.draw(STRENGTHS[kind]),
        origin=data.draw(ANY_ORIGIN),
        # A detector family fixes the target (ADR-0021), and tags may depend on the target:
        # vary the family only among those that leave it where it is.
        family=data.draw(FAMILIES[kind].filter(lambda f: detector_place(f) is None)),
        why=data.draw(st.text(alphabet="abc XYZ.,!", min_size=1, max_size=40).filter(str.strip)),
    )
    target = cited.evidence.target
    claims = tuple(
        Claim(
            id=c.id,
            kind=c.kind if c.value is not None else data.draw(VALUE_FREE_KINDS),
            text="The target, reworded: an earlier copy exists.",
            value=c.value,
        )
        if c.id == target
        else Claim(
            id=c.id, kind=c.kind, text="Another text.", value=data.draw(CLAIM_VALUES[c.kind])
        )
        for c in scenario.claims
    )
    others = [c for c in scenario.items if c is not cited and data.draw(st.booleans())]
    elsewhere = replace(scenario, claims=claims, items=(varied, *others), merges=())
    eid = cited.evidence.id
    expected = gate_tags_in_temp_run(scenario.board(), [(cited.evidence, cited.data)])[eid]
    varied_tags = gate_tags_in_temp_run(elsewhere.board(), [(varied.evidence, varied.data)])
    assert varied_tags[eid] == expected


# --- I10: AUTHENTIC needs every context claim SUPPORTED ------------------------------------------


@EXAMPLES
@given(scenarios(), st.sampled_from(sorted(CONTEXT_KINDS)))
def test_I10_authentic_needs_every_context_claim_supported(
    scenario: Scenario, extra_kind: ClaimKind
) -> None:
    """I10: AUTHENTIC only with at least one time, place or event claim and every such claim
    SUPPORTED (ratio at least 10 and supporting gate items from two canonical origins, or
    C2PA_CAPTURE for time and place); a new untested context claim, or removing the context
    claims, takes AUTHENTIC away."""
    board = scenario.board()
    tags = recomputed_tags(board, scenario.items)
    report = derive_verdict(board, tags)
    context = [c for c in scenario.claims if c.kind in CONTEXT_KINDS]
    ratios, canon = likelihood_ratios(board), canonical_origins(board)
    for claim in context:
        if report.claims[claim.id] != "SUPPORTED":
            continue
        gate_items = [
            e
            for e in board.evidence
            if e.target == claim.id
            and e.direction == "supports"
            and e.kind in GATE_KINDS
            and e.strength >= GATE_FLOOR
        ]
        assert ratios[claim.id] >= 10
        assert len({canon[e.origin] for e in gate_items}) >= 2 or (
            claim.kind in ("time", "place")
            and any(C.C2PA_CAPTURE in tags[e.id] for e in gate_items)
        )
    if report.verdict == "AUTHENTIC":
        assert context
        assert all(report.claims[c.id] == "SUPPORTED" for c in context)
        assert report.integrity == "AUTHENTIC_CAPTURE"

    new_id = f"C{len(scenario.claims) + 1}"
    untested = replace(
        scenario, claims=(*scenario.claims, Claim(id=new_id, kind=extra_kind, text="New claim."))
    )
    assert report_of(untested).verdict != "AUTHENTIC"
    context_ids = {c.id for c in context}
    no_context = replace(
        scenario,
        claims=tuple(c for c in scenario.claims if c.id not in context_ids),
        items=tuple(c for c in scenario.items if c.evidence.target not in context_ids),
    )
    assert report_of(no_context).verdict != "AUTHENTIC"


# --- I11: tags count only on gate items ----------------------------------------------------------


def counting_tags(
    item: Evidence, tags: frozenset[GateTag], claims: Mapping[str, Claim]
) -> frozenset[GateTag]:
    """Section 8.0 written out: the tags of `item` that can satisfy a gate where it is, plus
    those the conflict check reads (on any item, ADR-0013 section 6)."""
    keep = tags & CONFLICT_TAGS
    if item.kind not in GATE_KINDS or item.strength < GATE_FLOOR:
        return keep
    claim = claims.get(item.target)
    if item.direction == "contradicts":
        return keep | (tags & CONTRA_TAGS if claim is not None else frozenset())
    if item.target in SUPPORT_GATES:
        return keep | (tags & SUPPORT_GATES[item.target])
    if claim is not None and claim.kind in ("time", "place"):
        return keep | (tags & {C.C2PA_CAPTURE})
    return keep


@EXAMPLES
@given(scenarios())
def test_I11_tags_off_gate_items_satisfy_no_gate(scenario: Scenario) -> None:
    """I11: tags on observed, inferred or detector items, on items of strength below 1.5, or on
    items for a target or direction where they decide nothing change no status, verdict, confidence
    or deciding gate other than through the conflict check: removing them (keeping the conflict
    tags of every item) gives the same result."""
    board = scenario.board()
    tags = recomputed_tags(board, scenario.items)
    claims = {c.id: c for c in scenario.claims}
    only_gates = {e.id: counting_tags(e, tags[e.id], claims) for e in board.evidence}
    assert outcome(derive_verdict(board, only_gates)) == outcome(derive_verdict(board, tags))


# --- I15: ORIGIN_AI, META_AI and WATERMARK_AI need two origins, one outside (ADR-0029) ------


@EXAMPLES
@given(scenarios())
def test_I15_corroborated_tags_need_two_origins(scenario: Scenario) -> None:
    """I15 (ADR-0029, replacing ADR-0016 section 3, ADR-0015 section 6, ADR-0021 section 6):
    AI_GENERATED rests on C2PA_AI or FACTCHECK_AI (ADR-0030 section 3) on a supporting gate
    item for H:ai_generated, or on
    ORIGIN_AI, META_AI or WATERMARK_AI on one, with supporting gate items from at least two
    distinct canonical origins, at least one outside (domain:, account:, service:); an item of
    origin `agent`, and every item of an origin some item carrying NEAR_LIMIT_HOLD has, counts
    as no origin."""
    board = scenario.board()
    tags = recomputed_tags(board, scenario.items)
    report = derive_verdict(board, tags)
    if report.integrity != "AI_GENERATED":
        return
    canon = canonical_origins(board)
    gate = [
        e
        for e in board.evidence
        if e.target == "H:ai_generated"
        and e.direction == "supports"
        and e.kind in GATE_KINDS
        and e.strength >= GATE_FLOOR
    ]
    if any(tags[e.id] & STRONG_AI_TAGS for e in gate):
        return
    held = {canon[e.origin] for e in board.evidence if C.NEAR_LIMIT_HOLD in tags[e.id]}
    counted = [e for e in gate if canon[e.origin] not in held and canon[e.origin] != "agent"]
    origins = {canon[e.origin] for e in counted}
    assert any(tags[e.id] & CORROBORATED_TAGS for e in counted), report.deciding_gates
    assert len(origins) >= 2, report.deciding_gates
    assert any(o.startswith(OUTSIDE) for o in origins), report.deciding_gates


# --- I12: a predicate error on any item gives UNVERIFIED -----------------------------------------


@EXAMPLES
@given(scenarios(), st.data())
def test_I12_a_predicate_error_gives_unverified(scenario: Scenario, data: st.DataObject) -> None:
    """I12: with a predicate error on at least one item (any item, also one that decides
    nothing) the verdict is UNVERIFIED with confidence none and no deciding gate; integrity,
    claim statuses and scores are those derived from the computed tags (ADR-0012)."""
    assume(scenario.items)
    board = scenario.board()
    ids = [c.evidence.id for c in scenario.items]
    errors = frozenset(data.draw(st.lists(st.sampled_from(ids), min_size=1, unique=True)))
    tags = recomputed_tags(board, scenario.items)
    # The failing items have no tags, as `check` passes them (all-or-nothing, ADR-0007).
    lost = {eid: (frozenset() if eid in errors else t) for eid, t in tags.items()}
    report = derive_verdict(board, lost, errors)
    plain = derive_verdict(board, lost)
    assert (report.verdict, report.confidence, report.deciding_gates) == ("UNVERIFIED", "none", [])
    assert (report.integrity, report.claims, report.scores) == (
        plain.integrity,
        plain.claims,
        plain.scores,
    )
    noted = {n.split(" ")[2] for n in report.notes if n.startswith("predicate error: ")}
    assert noted == errors
    assert any(
        n.startswith("missing: every verdict needs the predicate errors") for n in report.notes
    )
