"""Result model of `report.py` (`irr.report/1`, task M6-02; ADR-0027 section 3).

Pydantic and the pydantic-only `irr_common` models only. `report/report.json` is the template
report in every mode: the verdict with its fixed sentence, the claimed context and claims, the
deciding gates and notes, what is missing with a fixed hint, the earliest copies of the cited
timelines, the evidence items, the searches the run holds, the evidence image, the credits and
the run. Strings that are not the skill's own are marked: `{"text", "untrusted": true}` for text
from outside (the claimed context, place names, quotes, page credits and statements, URLs,
fact-check notes), `{"text", "agent": true}` for the agent's words (claim texts, `why`, the
draft or note). Both had control and format characters removed, whitespace collapsed (the
agent's draft keeps its line breaks) and their length bounded before they were stored.

It is a board output like `irr.verdict/1`: never evidence (`BOARD_OUTPUT_CITED`). A report
repeats what the board, the verdict and the cited files say; it adds no finding. In an open run
(ADR-0035, M8-03) it also holds the agent's own verdict beside the rules' (`agent_verdict`): the
agent's reading, marked as such, never the board's.
"""

from typing import Annotated, Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from irr_common.board_model import Direction, EvidenceKind, GateTag
from irr_common.board_rules import ClaimStatus, Confidence, GateUse, IntegrityStatus, Verdict
from irr_common.envelope import InputRef, RunRelativePath, Sha256Hex, UntrustedText
from irr_common.report_text import ReportMode, SkipReason

SCHEMA = "irr.report/1"
REPORT_FILE = "report/report.json"

NoteKind = Literal[
    "conflict",
    "predicate_error",
    "context_contra",
    "factcheck_match",
    "factcheck_ai",  # ADR-0030 section 3 (M6-18)
    "factcheck_edit",
    "factcheck_rated",  # claims mode (M9-07, M9-08)
    "not_counted",
    "one_source",  # claims mode (M10-01)
    "missing",
    "open",
]
SearchStatus = Literal[
    "ok",
    "no_results",
    "links",
    "blocked",
    "consent",
    "timeout",
    "parse_failed",
    "unavailable",
    "text_search",
]


class AgentText(BaseModel):
    """Words the agent wrote (claim texts, `why`, the draft or note): its reading, not the
    board's."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    agent: Literal[True] = True


class VerdictSection(BaseModel):
    """Section 1: the verdict, its confidence and integrity status from `verdict.json`, the
    template sentence for them, a fixed sentence per deciding gate tag (`details`, what the
    verdict rests on) and what the verdict does not mean."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Verdict
    confidence: Confidence
    sentence: str
    details: list[str]
    integrity: IntegrityStatus
    not_meaning: str


class ClaimValueRow(BaseModel):
    """A claim's value as the board holds it: a time interval (RFC 3339 UTC) or a place
    (circle and/or name; the name is untrusted)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    start: str | None = None
    end: str | None = None
    lat: float | None = None
    lon: float | None = None
    radius_m: float | None = None
    name: UntrustedText | None = None


class ClaimRow(BaseModel):
    """One claim with its status. `width` says how precise the value is (B-048): the length of
    a time interval in days (`width_unit` "days"), the radius of a place circle in km ("km");
    None without such a value. A wide value is easy to support and says little."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    kind: str
    text: AgentText
    value: ClaimValueRow | None
    status: ClaimStatus
    width: float | None
    width_unit: Literal["days", "km"] | None


class ContextSection(BaseModel):
    """Section 2: the claimed context as given (untrusted) and the claims."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claimed: UntrustedText
    claims: list[ClaimRow]


class Note(BaseModel):
    """One note of the verdict, by its kind; `untrusted` for a note that quotes a page
    (`FACTCHECK_MATCH`, B-208; `FACTCHECK_AI` and `FACTCHECK_EDIT`, ADR-0030 section 3;
    `FACTCHECK_RATED`, M9-07)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: NoteKind
    text: str
    untrusted: bool


class WhySection(BaseModel):
    """Section 3: the deciding gate uses, every note of the verdict and the secondary
    findings, in the verdict's order."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    deciding: list[GateUse]
    notes: list[Note]
    secondary: list[str]


class MissingRow(BaseModel):
    """Section 4: a `missing:` note of the verdict and the fixed hint of what would settle it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    note: str
    hint: str


class CopyRow(BaseModel):
    """A `NEAR_DUP`-class candidate of a cited timeline: when the archive first held its bytes
    (None: not dated), its URL (the page's, else the picture's; untrusted) and the domain its
    origin names, its match class, whether it is the record's earliest copy, and the credits and
    AI statements of its pages (untrusted excerpts). Earliest in the archive, not necessarily
    the original."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate: str
    archived_at: str | None
    url: UntrustedText
    domain: str
    match_class: str
    earliest: bool
    credits: list[UntrustedText]
    ai_statements: list[UntrustedText]


class TimelineCopies(BaseModel):
    """The copies of one cited `irr.firstseen/1` record, by date (undated last)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: RunRelativePath
    copies: list[CopyRow]


class VerdictCopy(BaseModel):
    """A copy the verdict read for B-100 (EVIDENCE-RULES 8.3 step 5): `archived_at` None when
    its archive lookup failed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: RunRelativePath
    candidate: str
    archived_at: str | None


class CopiesSection(BaseModel):
    """Section 5: the earliest copies of the cited timelines and the copies the verdict
    read."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    timelines: list[TimelineCopies]
    verdict_copies: list[VerdictCopy]


class TagRow(BaseModel):
    """A gate tag of an item as `check` recomputed it: whether it can count for a gate where it
    is, and why not (from the verdict's `not counted:` note, or a fixed reason)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tag: GateTag
    counted: bool
    reason: str | None


class MatchRow(BaseModel):
    """The match row a cited item points at (an `irr.match/1` or `irr.firstseen/1` candidate):
    its class, why a `different` row was not confirmed, whether it was decided near a limit,
    and the fixed sentences for both (B-180); `sentence` None when neither applies."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    candidate: str
    match_class: str
    unmatched_reason: str | None
    near_threshold: bool
    sentence: str | None


class WithdrawnRow(BaseModel):
    """When and why the agent withdrew an item (`board.py evidence withdraw`, ADR-0030 section
    8); the reason is the agent's words."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at: str
    why: AgentText


class EvidenceRow(BaseModel):
    """One evidence item as the board holds it, with its recomputed tags and, for a cited match
    or timeline row, that row. `withdrawn` is set for an item the agent withdrew: it adds no
    score, gate, origin or corroboration, and its tags count for the conflict check only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    target: str
    direction: Direction
    kind: EvidenceKind
    strength: float
    strength_requested: float | None
    # Why a strength was clamped to 2 (ADR-0030 section 7); None for a kind-cap clamp.
    clamp: Literal["no_earlier_copy", "unsigned_value"] | None = None
    origin: str
    family: str | None
    tags: list[TagRow]
    file: RunRelativePath
    pointer: str | None
    why: AgentText
    quote: UntrustedText | None
    match: MatchRow | None
    withdrawn: WithdrawnRow | None = None


class RevsearchRow(BaseModel):
    """One `irr.revsearch/1` record of the run (latest per path). `ran`: a record of mode
    `api`, `browser` or `import` with a usable answer (candidates or `no_results`); a `links`
    record and a failed search are listed but did not run. `copies`: rows above `different`
    among the record's candidates in the run's latest match records."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: RunRelativePath
    engine: str | None
    mode: Literal["links", "import", "api", "browser"]
    status: SearchStatus
    candidates: int
    copies: int
    ran: bool


class FactcheckRow(BaseModel):
    """One `irr.factcheck/1` record of the run: its mode and the number of reviews (`import`,
    M8-07: review pages found by text; never a reverse search)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: RunRelativePath
    mode: Literal["links", "api", "import"]
    reviews: int


class SearchesSection(BaseModel):
    """Section 7: the searches the run holds; the skip notice of ADR-0019 section 9 when no
    reverse search ran (with the reason given), and the B-148 sentence when every search that
    ran was browser mode and no copy was found."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reverse: list[RevsearchRow]
    factchecks: list[FactcheckRow]
    skip_reason: SkipReason | None
    skip_notice: str | None
    browser_only_notice: str | None
    skip_why: AgentText | None = None  # the agent's reason, with skip reason `chosen` only

    @model_serializer(mode="wrap")
    def _without_skip_why(self, handler: SerializerFunctionWrapHandler) -> Any:
        # A record without the agent's reason is written as before M9-01: no `skip_why` key.
        data = handler(self)
        if isinstance(data, dict) and data.get("skip_why") is None:
            data.pop("skip_why", None)
        return data

    @model_validator(mode="after")
    def _skip_why_with_chosen(self) -> SearchesSection:
        if (self.skip_why is not None) != (self.skip_reason == "chosen"):
            raise ValueError("skip_why is given exactly when skip_reason is chosen")
        return self


class Credit(BaseModel):
    """A data credit the report must show: the text and the link."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    url: str


class RunSection(BaseModel):
    """Section 10: the run, the skill version, the board revision and the sha256 of the
    verdict the report was made from."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: str
    skill_version: str
    board_revision: int
    verdict_sha256: Sha256Hex


class AgentVerdict(BaseModel):
    """The agent's own verdict in an open run (ADR-0035 section 2, M8-03): one of the five
    verdict values, or a new label with its `nearest` value and why none of the five fits; its
    confidence (None for `UNVERIFIED`), its sentence, the active items the agent's text names
    (`cited`, in order of first mention) and whether it `differs` from the rules' verdict (the
    nearest is another value, or a new label). It is the agent's judgement of the evidence: the
    board did not derive it, and the rules' verdict beside it is unchanged."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{2,39}$")]
    nearest: Verdict
    new_label: bool
    why_new: AgentText | None
    confidence: Literal["low", "medium", "high"] | None
    sentence: AgentText
    cited: list[Annotated[str, Field(pattern=r"^E[1-9][0-9]*$")]]
    differs: bool

    @model_validator(mode="after")
    def _consistent(self) -> AgentVerdict:
        """The fields agree: a value of the five is its own nearest and has no reason; a new
        label has a reason and differs; a confidence exactly when the nearest is decided."""
        if self.new_label:
            if self.value in get_args(Verdict) or self.why_new is None or not self.differs:
                raise ValueError("a new label is not a verdict value, has why_new and differs")
        elif self.nearest != self.value or self.why_new is not None:
            raise ValueError("a verdict value is its own nearest and has no why_new")
        if (self.confidence is None) != (self.nearest == "UNVERIFIED"):
            raise ValueError("confidence is set exactly when the nearest verdict is decided")
        return self


class ReportResult(BaseModel):
    """The template report (ADR-0027 section 3), the same in every mode apart from `mode` and
    `agent_text` (the draft in `agent` mode, the note in `noted`). `evidence_image` is the
    picture of a current `report/evidence.json`, None when none was made from this verdict.
    `tools`: the sha256 of the verdict terms the wording check used. `judgement` is the run's
    judgement mode and `agent_verdict` the agent's verdict, set exactly when it is `open`; at
    their defaults neither is written, so a strict record is as it was before M8-03."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: ReportMode
    verdict: VerdictSection
    claims: dict[str, ClaimStatus]
    context: ContextSection
    why: WhySection
    missing: list[MissingRow]
    copies: CopiesSection
    evidence: list[EvidenceRow]
    searches: SearchesSection
    evidence_image: InputRef | None
    credits: list[Credit]
    limits: str
    run: RunSection
    agent_text: AgentText | None
    tools: dict[str, Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]]
    judgement: Literal["strict", "open"] = "strict"
    agent_verdict: AgentVerdict | None = None

    @model_serializer(mode="wrap")
    def _strict_as_before(self, handler: SerializerFunctionWrapHandler) -> Any:
        # A strict record is written as before M8-03: no `judgement`, no `agent_verdict` key.
        data = handler(self)
        if isinstance(data, dict) and data.get("judgement") == "strict":
            data.pop("judgement", None)
            if data.get("agent_verdict") is None:
                data.pop("agent_verdict", None)
        return data

    @model_validator(mode="after")
    def _agent_verdict_when_open(self) -> ReportResult:
        if (self.judgement == "open") != (self.agent_verdict is not None):
            raise ValueError("agent_verdict is set exactly when the judgement is open")
        return self
