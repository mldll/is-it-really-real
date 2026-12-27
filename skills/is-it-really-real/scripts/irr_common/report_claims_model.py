"""Result model of `report.py` for a claims-mode run (`irr.report/1`, task M9-08; ADR-0036).

A media-mode record (`report_model.ReportResult`) names a picture's integrity, copies and
searches, which a run on a text does not have, so a claims-mode record has its own `result` under
the same schema. A reader tells them apart by `board_mode` (`claims`), which a media-mode record
does not hold: `mode` was already the report mode (`agent`, `noted`, `strict`) in both. The
sections both share (evidence, why, missing, credits, run) are `report_model`'s.

Like it, a claims report is a board output, never evidence: it repeats what the board, the
verdict and the cited files say and adds no finding. Text from outside is marked `untrusted`,
the agent's words `agent`. Pydantic and the pydantic-only `irr_common` models only.
"""

from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
    model_validator,
)

from irr_common.board_model import Direction, NotCheckedReason
from irr_common.board_rules import ClaimStatus, ClaimsVerdict, Confidence, UndecidedReason
from irr_common.envelope import InputRef, UntrustedText
from irr_common.networks_model import NetworkSource
from irr_common.report_model import (
    AgentText,
    Credit,
    EvidenceRow,
    MissingRow,
    RunSection,
    WhySection,
)
from irr_common.report_text import CLAIMS_VERDICTS, ReportMode

__all__ = [
    "ClaimItem",
    "ClaimsAgentVerdict",
    "ClaimsClaimRow",
    "ClaimsEvidenceRow",
    "ClaimsReportResult",
    "ClaimsVerdictSection",
    "InputSection",
    "NetworkOriginRow",
    "NetworkRow",
    "NotCheckedRow",
    "TextSearchRow",
    "UndecidedBy",
]


class InputSection(BaseModel):
    """The checked text: where it came from (`url` as given, untrusted, with its `origin`; None
    for a pasted text without one), whether it was `fetched` from that URL or `transcribed` from a
    screenshot, and the cleaned file it was checked as."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: UntrustedText | None
    origin: str | None
    fetched: bool
    transcribed: bool
    text: InputRef


class ClaimsVerdictSection(BaseModel):
    """The rules' verdict and confidence from `verdict.json`, with the template sentence for them
    and what the verdict is not about."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: ClaimsVerdict
    confidence: Confidence
    sentence: str
    not_meaning: str


class NetworkRow(NetworkSource):
    """A verdict's `NetworkSource`, with `shared`: the item's own site is not the listed one; its
    page only counts as one source with a page of `domain` (near-identical text or a recorded
    merge), so nothing is said to list the item's site. `publisher`: who publishes both the
    item's site and the one so joined to the listed one (M10-01); absent when that is not so.

    `domain` of a shared item is the listed site its own page is joined with directly (M10-05).
    When it is joined through other pages only, `through` holds the origins of its group, its own
    among them, and `domain` is a listed site of that group: the item's page need not resemble
    it."""

    shared: bool
    publisher: str | None = None
    through: list[str] = Field(default_factory=list)

    @model_serializer(mode="wrap")
    def _without_absent_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """A row without a publisher or a group reads as it did before the fields existed."""
        data: dict[str, Any] = handler(self)
        for name in ("publisher", "through"):
            if not data.get(name):
                data.pop(name, None)
        return data


class NetworkOriginRow(BaseModel):
    """An item that shows a network's origin although the verdict names no listed domain for it:
    a withdrawn one, or one whose page was not traced to a domain. `lists`: the published lists
    of that network, so that its name never stands without them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence: Annotated[str, Field(pattern=r"^E[1-9][0-9]*$")]
    withdrawn: bool
    network: str
    network_name: str
    lists: list[str]


class ClaimItem(BaseModel):
    """An evidence item that cites a claim: its direction, and whether the agent withdrew it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=r"^E[1-9][0-9]*$")]
    direction: Direction
    withdrawn: bool


class UndecidedBy(BaseModel):
    """The first condition of the rules that an `UNVERIFIED` claim fails, for the status its
    evidence leans to (`board_rules_claims.Undecided`, M11-05)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    reason: UndecidedReason
    direction: Direction


class ClaimsClaimRow(BaseModel):
    """One claim: its words (the agent's), its span of the checked text (untrusted), its status by
    the rules, the origins that count for and against it (independent sources after merges, less
    those the rules leave out; a status needs two, or one fact-checker's rating against it) and
    the items that cite it. `office_alone`: the statistics offices' records without which the
    rules do not support the claim (EVIDENCE-RULES 11.6, M11-01), and `office_sole`, whether they
    are its only evidence with weight, from one office; both absent when there is none.
    `undecided`: why an `UNVERIFIED` claim is so, absent for any other (M11-05)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    kind: str
    text: AgentText
    span: UntrustedText
    status: ClaimStatus
    origins_for: list[str]
    origins_against: list[str]
    items: list[ClaimItem]
    office_alone: list[str] = Field(default_factory=list)
    office_sole: bool = False
    undecided: UndecidedBy | None = None

    @model_serializer(mode="wrap")
    def _without_absent_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """A decided claim that rests on no office alone reads as it did before the fields
        existed."""
        data: dict[str, Any] = handler(self)
        if not self.office_alone:
            data.pop("office_alone", None)
            data.pop("office_sole", None)
        if self.undecided is None:
            data.pop("undecided", None)
        return data


class ClaimsEvidenceRow(EvidenceRow):
    """An evidence item of a claims run, with `page`: the address the page it quotes or cites was
    fetched from (`final_url` of the fetch record; untrusted, cut like other addresses), None for
    an item that cites no fetched page (M11-05). A withdrawn item keeps it here; an answer leaves
    it out. It says where the words were read, not that they are true."""

    page: UntrustedText | None = None


class NotCheckedRow(BaseModel):
    """Words of the text the agent made no claim of, and why: a choice, never a finding. `span`
    is None for a statement about a private person: its words stay in `board.json` (M10-05)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    span: UntrustedText | None
    reason: NotCheckedReason


class TextSearchRow(BaseModel):
    """One latest record of a search by text (M10-05): `search.py` (`irr.search/1`) or
    `factcheck.py` without a picture (`irr.factcheck/1`), by the `tool` that recorded it. `engine`
    is the one the agent named for an import; `query` and `language` are None where the record holds
    none. `withheld` (left out when false) marks a query not shown, and then None, because it holds
    words of a statement about a private person. `results` counts the addresses or reviews recorded,
    None for `links`, which holds addresses of search pages and no result. A count of 0 says the
    search returned nothing, not that nothing exists."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    record: str
    tool: Literal["search", "factcheck"]
    mode: Literal["links", "api", "import"]
    engine: str | None
    query: UntrustedText | None
    language: str | None
    results: int | None
    withheld: bool = False

    @model_serializer(mode="wrap")
    def _without_false_withheld(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if not self.withheld:
            data.pop("withheld", None)
        return data


class ClaimsAgentVerdict(BaseModel):
    """The agent's own verdict in an open claims run (ADR-0035 section 2, ADR-0036 section 3), as
    `report_model.AgentVerdict` for a media run: one of the three verdicts, or a new label (such
    as `MISLEADING`) with its `nearest` and why none of the three fits. The agent's judgement of
    the evidence; the board did not derive it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]{2,39}$")]
    nearest: ClaimsVerdict
    new_label: bool
    why_new: AgentText | None
    confidence: Literal["low", "medium", "high"] | None
    sentence: AgentText
    cited: list[Annotated[str, Field(pattern=r"^E[1-9][0-9]*$")]]
    differs: bool

    @model_validator(mode="after")
    def _consistent(self) -> ClaimsAgentVerdict:
        """The fields agree, as `AgentVerdict`'s do."""
        if self.new_label:
            if self.value in CLAIMS_VERDICTS or self.why_new is None or not self.differs:
                raise ValueError("a new label is not a verdict value, has why_new and differs")
        elif self.nearest != self.value or self.why_new is not None:
            raise ValueError("a verdict value is its own nearest and has no why_new")
        if (self.confidence is None) != (self.nearest == "UNVERIFIED"):
            raise ValueError("confidence is set exactly when the nearest verdict is decided")
        return self


class ClaimsReportResult(BaseModel):
    """The report on a text (ADR-0036, M9-08): `mode` is the report mode, `board_mode` says the
    run is a claims run. `network_sources` are the verdict's: who lists a cited site as part of an
    influence network, never a finding about one page. `text_searches` are the recorded searches
    by text, by record and query; a search outside the scripts is in none.
    `agent_verdict` is set exactly when `judgement` is `open`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: ReportMode
    board_mode: Literal["claims"] = "claims"
    judgement: Literal["strict", "open"]
    input: InputSection
    verdict: ClaimsVerdictSection
    agent_verdict: ClaimsAgentVerdict | None
    claims: list[ClaimsClaimRow]
    not_checked: list[NotCheckedRow]
    network_sources: list[NetworkRow]
    network_origins: list[NetworkOriginRow]
    evidence: list[ClaimsEvidenceRow]
    text_searches: list[TextSearchRow]
    why: WhySection
    missing: list[MissingRow]
    credits: list[Credit]
    limits: str
    run: RunSection
    agent_text: AgentText | None
    tools: dict[str, Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]]

    @model_validator(mode="after")
    def _agent_verdict_when_open(self) -> ClaimsReportResult:
        if (self.judgement == "open") != (self.agent_verdict is not None):
            raise ValueError("agent_verdict is set exactly when the judgement is open")
        return self
