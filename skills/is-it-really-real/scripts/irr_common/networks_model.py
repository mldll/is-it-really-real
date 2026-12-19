"""The influence-network lists of claims mode (`data/influence-networks.json`,
`irr.influence-networks/1`; ADR-0036 section 4 rule 1, task M9-05), and what the board reports
about an item of a listed network (`NetworkSource`).

Pydantic only, so `origin.py` and the board can load it. A list names domains that a published
source places in an influence network, with the source, its licence and the day it was read.
Listed means that source said so on its date: it says nothing about one page's content, and a
network's domain missing from the lists is unknown to the skill, not cleared by it.
"""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "NETWORKS_SCHEMA",
    "PROJECT_LIST",
    "Citation",
    "InfluenceNetworks",
    "Network",
    "NetworkDomain",
    "NetworkList",
    "NetworkSource",
]

NETWORKS_SCHEMA = "irr.influence-networks/1"
# The project-written list (decided by the maintainer on 2026-12-18): every domain on it is
# written by hand from a public report that names it, and cites that report.
PROJECT_LIST = "project"
_ID_RE = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
_HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
_DATE = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
_TEXT = Annotated[str, Field(min_length=1, max_length=200)]
_URL = Annotated[str, Field(pattern=r"^https://[^\s]+$", max_length=2048)]

Id = Annotated[str, Field(pattern=_ID_RE, max_length=64)]


class Citation(BaseModel):
    """The public report a project-written domain comes from: its address, title, publisher and
    date. It names the domain as part of the network; the project copied nothing else."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: _URL
    title: _TEXT
    publisher: _TEXT
    date: _DATE


class NetworkList(BaseModel):
    """One source list of a network: `name` is how the board attributes a flag ("<name> lists
    <domain> as part of <network>"); `url`, `published`, `attribution` and `retrieved` name the
    published source (null for the project-written list, whose sources are its citations);
    `licence` is the one the list is bundled under."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Id
    name: _TEXT
    licence: _TEXT
    url: _URL | None = None
    title: _TEXT | None = None
    published: _DATE | None = None
    attribution: _TEXT | None = None
    retrieved: _DATE | None = None

    @model_validator(mode="after")
    def _sourced(self) -> NetworkList:
        published = (self.url, self.title, self.published, self.attribution, self.retrieved)
        if self.id == PROJECT_LIST:
            if any(v is not None for v in published):
                raise ValueError("the project list's sources are its domains' citations")
        elif any(v is None for v in published):
            raise ValueError(f"list {self.id} needs url, title, published, attribution, retrieved")
        return self


class NetworkDomain(BaseModel):
    """A listed domain: a registrable domain (every host under it), lowercase ASCII (`xn--` for
    an internationalised name). The lookup in `origin.py` refuses a table holding an exact host
    on a shared host (decided by the maintainer on 2026-12-19); this model checks the spelling.
    `lists` are the ids of the lists that name it; `cited` the reports of a project-written
    entry, and only of one."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    domain: Annotated[str, Field(min_length=3, max_length=253)]
    lists: Annotated[list[Id], Field(min_length=1)]
    cited: list[Citation] = Field(default_factory=list)

    @model_validator(mode="after")
    def _shape(self) -> NetworkDomain:
        if not _HOST_RE.fullmatch(self.domain) or "." not in self.domain:
            raise ValueError(f"{self.domain!r} is not a lowercase ASCII domain")
        if self.lists != sorted(set(self.lists)):
            raise ValueError(f"the lists of {self.domain} are not sorted and unique")
        if (PROJECT_LIST in self.lists) != bool(self.cited):
            raise ValueError(
                f"{self.domain}: a project-written domain cites a report, and only one does"
            )
        return self


class Network(BaseModel):
    """One influence network: its id (the origin `network:<id>`), its name, its source lists and
    its domains (sorted, unique, each naming known lists)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Id
    name: _TEXT
    lists: Annotated[list[NetworkList], Field(min_length=1)]
    domains: Annotated[list[NetworkDomain], Field(min_length=1)]

    @model_validator(mode="after")
    def _consistent(self) -> Network:
        ids = [entry.id for entry in self.lists]
        if ids != sorted(set(ids)):
            raise ValueError(f"the lists of network {self.id} are not sorted and unique")
        names = [entry.domain for entry in self.domains]
        if names != sorted(set(names)):
            raise ValueError(f"the domains of network {self.id} are not sorted and unique")
        for entry in self.domains:
            unknown = sorted(set(entry.lists) - set(ids))
            if unknown:
                raise ValueError(f"{entry.domain} names unknown lists {unknown}")
        return self


class InfluenceNetworks(BaseModel):
    """`data/influence-networks.json`: the networks, sorted by id; a domain belongs to one
    network only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_: Literal["irr.influence-networks/1"] = Field(alias="schema")
    version: Literal[1]
    networks: Annotated[list[Network], Field(min_length=1)]

    @model_validator(mode="after")
    def _unique(self) -> InfluenceNetworks:
        ids = [n.id for n in self.networks]
        if ids != sorted(set(ids)):
            raise ValueError("the networks are not sorted and unique")
        seen: dict[str, str] = {}
        for network in self.networks:
            for entry in network.domains:
                other = seen.setdefault(entry.domain, network.id)
                if other != network.id:
                    raise ValueError(f"{entry.domain} is in networks {other} and {network.id}")
        return self


class NetworkSource(BaseModel):
    """An item of a claims-mode board whose origin is a listed network (`board.py verdict
    --json`, `network_sources`): the evidence ID, the listed domain its page is on, the
    network's id and name, the names of the lists that name the domain, and the reports a
    project-written entry cites. It says who placed the site in the network, never that the
    page is false."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence: Annotated[str, Field(pattern=r"^E[1-9][0-9]*$")]
    domain: str
    network: Id
    network_name: str
    lists: list[str]
    cited: list[Citation] = Field(default_factory=list)
