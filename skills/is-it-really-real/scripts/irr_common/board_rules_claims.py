"""Claim statuses and the verdict of a claims-mode board (EVIDENCE-RULES section 11, ADR-0036).

A claims board checks the claims of a text (a post, an article): it has no integrity
hypotheses, and its verdict is `SUPPORTED`, `CONTRADICTED` or `UNVERIFIED`. Scores, groups, kind
caps, gate items (8.0) and canonical origins are those of media mode (`board_rules`); only the
gates differ (ADR-0036 section 5):

- `CONTRADICTED`: score <= -T and either a contradicting gate item carrying `FACTCHECK_RATED`,
  or contradicting gate items carrying `SOURCE_QUOTED` or `FACTCHECK_RATED` from at least two
  canonical origins;
- `SUPPORTED`: score >= T and supporting gate items carrying `SOURCE_QUOTED` or
  `FACTCHECK_RATED` from at least two canonical origins;
- or, for a `number` claim (ADR-0039 section 1, M11-01), score >= T and a supporting gate item
  carrying `OFFICE_RECORD`, a listed statistics office's own record of the figure, while no gate
  item contradicts the claim (`_Origins.offices`): one source, so `medium` at most;
- otherwise `UNVERIFIED`.

Origins count as in section 5 (`board_rules.counted_origin`), except that in claims mode merges
apply to contradicting items too (11.5, decided by the maintainer on 2026-12-21): copies of one
denial are one origin against a claim, as copies of one report are one origin for it. Their
text merges are narrower (`TextFacts.contradicting`: no cluster passes through the input text
or a listed site's page), so a contradicting item is a network item only through a redirect or
a declared merge. Two origin rules of ADR-0036 section 4 (M9-05, EVIDENCE-RULES 11.5) then
narrow the gate items:

- an item of a listed influence network (its origin `network:<id>`, a `domain:` of a listed
  site, or any origin merged with its counted one of either form) is never a
  gate item and adds no weight to any score;
- a supporting item whose counted origin is the input's own (the domains of the input's URL
  and of the page its text came from, their canonical origins, their network) is not a gate
  item and adds no weight; a contradicting one still counts against a claim. An office's record
  that opens the path above keeps its weight and opens it, and is still no origin of the
  other path.

Both weight rules were decided by the maintainer on 2026-12-19 (M9-05). Rule 3 (M9-06):
near-identical page text is one origin. The clusters of every latest `irr.textmatch/1` output of
the run (`RunFacts.texts`, cited or not) are merged into the board's merges before anything is
counted, a cluster holding the input text into the input's origin (and its pages are the
input's own origin even for a pasted text without one); and `SUPPORTED` (`CONTRADICTED`) is
withheld from a claim until one readable comparison holds every page its supporting
(contradicting) items count, or while a latest comparison cannot be read as recorded, or while
one of them cites a fetched page without a text, which no comparison can hold (M9-07).

One entry of `data/factcheckers.json` is one origin too (ADR-0038 section 1, M10-01): where two or
more domains of one entry are present on the board, they are merged as well, in both directions,
in every read of the board and never stored (`_with_publisher_merges`). Where a merge joins one
of them to a listed site, all of them are the network's; `with_all_publishers` lets
`board_textmatch` leave their pages out of the contradicting clusters, as it does for that one.

`FACTCHECK_RATED` counts in one direction only (M9-07): against a claim when the review's rating
class is a false one (`false_context`, `altered`, `ai_generated`), for it when the class is
`true` (`RunFacts.rating_classes`); an item where the two disagree is listed as `not counted:`
and is no gate item; a false rating cited as support also adds no weight, as an item of a
listed network. Media-mode tags on a claims-mode item decide nothing and are listed as
`not counted: media-mode tag`.
Every function is pure, like `board_rules`.
"""

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Literal

from irr_common.board_gates import TEST_SCHEMA_PREFIX
from irr_common.board_model import (
    CLAIMS_GATE_TAGS,
    GATE_FLOOR,
    Board,
    Claim,
    Direction,
    Evidence,
    GateTag,
    OriginMerge,
    active_evidence,
)
from irr_common.board_rules import (
    _HUNDRED,
    _T_TEXT,
    _TEN,
    GATE_KINDS,
    ClaimStatus,
    ClaimsVerdict,
    Confidence,
    GateUse,
    RankResult,
    RunFacts,
    TargetScore,
    UndecidedReason,
    VerdictReport,
    _Check,
    _cited_text,
    _id_number,
    _is_text,
    _needs,
    _tag_notes,
    _uses_text,
    _View,
    board_view,
    canonical_origins,
    describe_run_error,
    likelihood_ratios,
    order_scores,
    score_targets,
    supporting_ratios,
)
from irr_common.factcheck_rules import factcheckers_sha256, publisher_domains
from irr_common.gates.fetch import FALSE_CLASSES, TRUE_CLASS
from irr_common.networks_model import NetworkSource
from irr_common.origin import NETWORK_PREFIX, domain_origin, network_origin
from irr_common.textmatch_model import PageRef, TextCluster, TextFacts

__all__ = [
    "ClaimsCounts",
    "OfficeAlone",
    "Uncounted",
    "Undecided",
    "claims_counts",
    "derive_claims_verdict",
    "with_all_publishers",
]

# The claims-mode gate tags that count origins, in the order notes name them. `OFFICE_RECORD` is
# always beside `SOURCE_QUOTED` and has a path of its own (`_Origins.offices`).
_GATE_TAGS: tuple[GateTag, ...] = (GateTag.SOURCE_QUOTED, GateTag.FACTCHECK_RATED)
_GATE_ITEM = "gate item (computed or read, strength at least 1.5)"
_TEXT_MERGE_WHY = (
    "near-identical page text: one cluster of a text comparison (textmatch.py, ADR-0036 "
    "section 4 rule 3)"
)
_PUBLISHER_MERGE_WHY = "domains of one entry of data/factcheckers.json (ADR-0038 section 1)"
_SHOWN_PAGES = 5  # page files a note names before "and <n> more"


def with_text_merges(board: Board, clusters: Sequence[TextCluster]) -> Board:
    """`board` with the merges of text clusters added (ADR-0036 section 4 rule 3): the origins
    of each cluster's pages are joined, and a cluster holding the input text joins the input's
    origin. The verdict counts supporting items over `TextFacts.clusters` and contradicting
    items over the narrower `TextFacts.contradicting` (11.5), so merges can only lower a count
    of origins, either way. The stored board is not changed.
    """
    if not clusters:
        return board
    input_origin = board.input.origin if board.input is not None else None
    merges = list(board.merges)
    for cluster in clusters:
        members = set(cluster.origins)
        if cluster.input and input_origin is not None:
            members.add(input_origin)
        ordered = sorted(members)
        merges.extend(
            OriginMerge(
                into=ordered[0],
                from_=other,
                file=cluster.file,
                file_sha256=cluster.sha256,
                pointer=cluster.pointer,
                why=_TEXT_MERGE_WHY,
            )
            for other in ordered[1:]
        )
    return board.model_copy(update={"merges": merges})


@dataclass(frozen=True)
class _Publisher:
    """A listed fact-checker two or more of whose domains are present on the board."""

    name: str
    domains: tuple[str, ...]  # the present ones, sorted

    @property
    def origins(self) -> tuple[str, ...]:
        return tuple(f"domain:{d}" for d in self.domains)

    def text(self) -> str:
        """`<name> publishes both <a> and <b>` (`<a>, <b> and <c>` for more)."""
        shown = f"{', '.join(self.domains[:-1])} and {self.domains[-1]}"
        return f"{self.name} publishes {'both ' if len(self.domains) == 2 else ''}{shown}"


def _publishers(board: Board, clusters: Sequence[TextCluster]) -> tuple[_Publisher, ...]:
    """The publishers of `publisher_domains` with two or more domains present: among the origins
    of the active items, of the merges, of the input (its origin and its URL's) and of the pages
    of `clusters` (a single page that holds the input text is in no merge)."""
    present = {e.origin for e in active_evidence(board)}
    present.update(o for m in board.merges for o in (m.into, m.from_))
    present.update(o for c in clusters for o in c.origins)
    if board.input is not None:
        present.update(
            o for o in (board.input.origin, domain_origin(board.input.url)) if o is not None
        )
    found = []
    for name, domains in publisher_domains():
        here = tuple(d for d in domains if f"domain:{d}" in present)
        if len(here) > 1:
            found.append(_Publisher(name, here))
    return tuple(found)


def _with_publisher_merges(board: Board, publishers: Sequence[_Publisher]) -> Board:
    """`board` with the present domains of each publisher merged (ADR-0038 section 1). Joining
    origins can only lower a count of them. The stored board is not changed."""
    if not publishers:
        return board
    merges = [
        OriginMerge(
            into=p.origins[0],
            from_=other,
            file="data/factcheckers.json",  # of the skill, not of the run
            file_sha256=factcheckers_sha256(),
            why=_PUBLISHER_MERGE_WHY,
        )
        for p in publishers
        for other in p.origins[1:]
    ]
    return board.model_copy(update={"merges": [*board.merges, *merges]})


def with_all_publishers(board: Board) -> Board:
    """`board` with the domains of every publisher merged, present or not: for asking which
    origins a merge joins to a listed site (`board_textmatch`), where an absent domain changes
    nothing."""
    return _with_publisher_merges(
        board, [_Publisher(name, domains) for name, domains in publisher_domains()]
    )


def _pages_text(pages: Sequence[PageRef]) -> str:
    shown = ", ".join(p.path for p in pages[:_SHOWN_PAGES])
    more = len(pages) - _SHOWN_PAGES
    return shown + (f" and {more} more" if more > 0 else "")


def comparison_gap(
    view: _View,
    texts: TextFacts,
    claim: str,
    direction: Direction = "supports",
    skip: Collection[str] = (),
) -> str | None:
    """Why `SUPPORTED` (`direction` "supports") or `CONTRADICTED` ("contradicts") is withheld
    from `claim` for want of a text comparison (ADR-0036 section 4 rule 3), as the condition
    its `missing:` note names, or None.

    The pages counted are those of the claim's active `computed` and `read` items of that
    direction (`TextFacts.item_pages`: the fetched `.txt` an item quotes, the page of the fetch
    item it cites), whatever their strength or tags, since any of them may add weight or be a
    gate item; less the items in `skip`: the verdict passes the network items for
    `contradicts`, which add nothing and whose pages join no contradicting part, so comparing
    them changes nothing (decided by the maintainer on 2026-12-21). One latest comparison must
    hold them all, by path and sha256, so every pair of them was compared. An item in
    `texts.textless` cites a fetched page without a visible text: no comparison can hold that
    page, so the claim waits while the item is active (M9-07). While any latest comparison
    cannot be read as recorded, what it merged is unknown and every claim waits."""
    if texts.errors:
        files = ", ".join(e.file for e in texts.errors)
        return (
            f"text comparisons that can be read as recorded: {files} cannot be read as "
            "recorded; run textmatch.py again onto it, or start a new run"
        )
    counted = {
        item.id
        for item in view.evidence
        if item.target == claim and item.direction == direction and item.id not in skip
    }
    textless = [t for t in texts.textless if t.evidence in counted]
    if textless:
        shown = ", ".join(f"{t.evidence} ({t.url})" for t in textless[:_SHOWN_PAGES])
        more = len(textless) - _SHOWN_PAGES
        return (
            "a text comparison of every page it counts: the fetched page of "
            f"{shown}{f' and {more} more' if more > 0 else ''} has no visible text to compare; "
            "fetch it again and cite the new record, or withdraw the item"
        )
    by_item = {p.evidence: p.page for p in texts.item_pages}
    pages = sorted(
        {page for eid in counted if (page := by_item.get(eid)) is not None},
        key=lambda p: (p.path, p.sha256),
    )
    if not pages:
        return None
    held = [set(c.pages) for c in texts.comparisons]
    if any(set(pages) <= comparison for comparison in held):
        return None
    missing = [p for p in pages if not any(p in comparison for comparison in held)]
    if missing:
        verb = "is" if len(missing) == 1 else "are"
        return (
            f"a text comparison of every page it counts: {_pages_text(missing)} {verb} in none; "
            "run textmatch.py"
        )
    return (
        f"a text comparison of every page it counts in one record: no textmatch output holds "
        f"all of {_pages_text(pages)}; run textmatch.py with every fetch output of the run"
    )


@dataclass(frozen=True)
class PublisherReason:
    """Why an item counts as the input's own origin, or as a listed network's, through one
    publisher's several domains (ADR-0038 section 1): `text`, who publishes which; `alone`,
    whether that is the whole reason (the item's own site and the input's are the publisher's),
    or a text match or a recorded merge is needed as well."""

    text: str
    alone: bool


@dataclass(frozen=True)
class _OfficePath:
    """The way one statistics office's record supports a `number` claim alone (11.6, ADR-0039
    section 1, M11-01): `items`, the supporting gate items with `OFFICE_RECORD`; `against`, the
    gate items that contradict the claim, whatever they carry. One of them closes the path: the
    office's page is then an ordinary source, or the text's own when the text comes from it. A
    listed network's item is in neither, since it counts for nothing."""

    items: tuple[Evidence, ...]
    against: tuple[Evidence, ...]


@dataclass(frozen=True)
class _Origins:
    """The claims-mode origin rules of ADR-0036 section 4 over a board (11.5).

    `networks`: the items of a listed influence network, each with its listed domain when known
    (`NetworkSource`) or the network's id alone (an item stored as `network:<id>` that `check`
    did not trace to a listed domain). `own_input`: the supporting items whose counted origin is
    the input's own, by origin. Neither is a gate item (`own_input` for `SUPPORTED` only).
    `shared`: which of those facts (`network`, `input_origin`) an item has through a merge only,
    its own site being neither on a list nor the input's: a page whose text a listed site or the
    input shares, or that a recorded merge joins to one. It changes no count; the report must not
    say of such a site that it is listed (M9-08). `publishers`: the listed fact-checkers whose
    domains the board joined (M10-01). `publisher_reasons`: for an item of `networks` or
    `own_input` that would not be one without them, those that join it to the listed site or the
    input. `offices`: per claim, the statistics offices' records that support it (`_OfficePath`,
    M11-01). `own_office`: the items with `OFFICE_RECORD` on a claim whose office path is open that
    would be of `own_input` otherwise. They keep their weight, and are no gate item of the ordinary
    path."""

    networks: Mapping[str, NetworkSource | str]
    own_input: Mapping[str, str]
    shared: Mapping[str, frozenset[str]] = field(default_factory=dict)
    # The rating class behind an item's FACTCHECK_RATED (`RunFacts.rating_classes`, M9-07).
    ratings: Mapping[str, str] = field(default_factory=dict)
    publishers: tuple[_Publisher, ...] = ()
    publisher_reasons: Mapping[str, PublisherReason] = field(default_factory=dict)
    offices: Mapping[str, _OfficePath] = field(default_factory=dict)
    own_office: frozenset[str] = frozenset()

    def office_open(self, claim: str) -> bool:
        path = self.offices.get(claim)
        return path is not None and not path.against

    def excluded(self, item: Evidence) -> bool:
        return item.id in self.networks or item.id in self.own_input or item.id in self.own_office

    def rating_counts(self, item: Evidence) -> bool:
        """Whether `item`'s `FACTCHECK_RATED` counts in the item's direction: a false rating
        against the claim, a true one for it (M9-07). Without a known class it counts for
        nothing, except on a test schema, whose tags name no rating."""
        rating = self.ratings.get(item.id)
        if rating is None:
            return (item.cited_schema or "").startswith(TEST_SCHEMA_PREFIX)
        if item.direction == "contradicts":
            return rating in FALSE_CLASSES
        return rating == TRUE_CLASS

    def misread(self, item: Evidence) -> bool:
        """Whether `item` cites a false rating as support: it adds no weight (M9-07), so it
        cannot lift weak sources over the threshold. A true rating cited as a contradiction
        keeps its weight: a true rating of the opposite statement does speak against the claim,
        and dropping it could only help `SUPPORTED`."""
        return item.direction == "supports" and self.ratings.get(item.id) in FALSE_CLASSES

    def gate_tags(self, view: _View, item: Evidence) -> frozenset[GateTag]:
        """The claims-mode gate tags of `item` that count in its direction."""
        tags = view.tags_of(item) & CLAIMS_GATE_TAGS
        return tags if self.rating_counts(item) else tags - {GateTag.FACTCHECK_RATED}


def _listed(origin: str, evidence: str) -> NetworkSource | str | None:
    """The network of one origin key: `network:<id>` gives the id, a `domain:` key of a listed
    site its listed domain (`NetworkSource`), any other key None."""
    if origin.startswith(NETWORK_PREFIX):
        return origin.removeprefix(NETWORK_PREFIX)
    match = network_origin(origin)
    return None if match is None else match.source(evidence)


def _network_of(
    view: _View,
    item: Evidence,
    known: Mapping[str, NetworkSource],
    merged: Mapping[str, list[str]],
) -> NetworkSource | str | None:
    """The listed network of `item`: what `check` traced (`RunFacts.network_sources`), else its
    own origin (`network:<id>`, or a `domain:` key of a listed site that the agent typed where
    the board derives none), else any origin merged with its counted one (a site that serves a
    listed site's page is the network's copy). `merged` holds the sets of the item's direction:
    for a contradicting item no text cluster passes through a listed site's page
    (`TextFacts.contradicting`), so only a redirect or a declared merge makes it a network item
    (11.5, decided by the maintainer on 2026-12-21), of its own site or of another domain of its
    publisher (M10-01)."""
    found = known.get(item.id)
    if found is not None:
        return found
    own = _listed(item.origin, item.id)
    if own is not None:
        return own
    for origin in merged.get(view.origin_of(item), ()):
        in_set = _listed(origin, item.id)
        if in_set is not None:
            return in_set
    return None


def _input_keys(board: Board, view: _View, texts: TextFacts) -> frozenset[str]:
    """The counted origins that are the input's own (ADR-0036 section 4 rule 2): the domain of
    the input's URL as given and of the page its text was taken from (`input.origin`, the
    fetch's final URL; they differ after a domain move), the origins of the pages a text
    comparison clusters with the input text (rule 3, M9-06: a page that holds the input text,
    also for a pasted text without a URL), their canonical origins after merges, and their
    network's origin when a site is listed; none for a pasted text that no page holds."""
    claims_input = board.input
    if claims_input is None:
        return frozenset()
    copies = [o for c in texts.clusters if c.input for o in c.origins]
    keys: set[str] = set()
    for origin in (claims_input.origin, domain_origin(claims_input.url), *copies):
        if origin is None:
            continue
        keys.update((origin, view.canon.get(origin, origin)))
        match = network_origin(origin)
        if match is not None:
            keys.add(match.origin)
    return frozenset(keys)


def _input_sites(board: Board) -> frozenset[str]:
    """The input's own site alone, without copies or merges: the origins of its URL as given and
    of the page its text was taken from, and their network's when the site is listed."""
    claims_input = board.input
    if claims_input is None:
        return frozenset()
    sites = {o for o in (claims_input.origin, domain_origin(claims_input.url)) if o is not None}
    return frozenset(sites | {m.origin for o in sites if (m := network_origin(o)) is not None})


def _merged_sets(canon: Mapping[str, str]) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {}
    for origin, root in sorted(canon.items()):  # each set in a stable order
        merged.setdefault(root, []).append(origin)
    return merged


def _origin_rules(board: Board, view: _View, facts: RunFacts) -> _Origins:
    known = {source.evidence: source for source in facts.network_sources}
    supporting = _merged_sets(view.canon)
    contradicting = _merged_sets(view.canon if view.contra_canon is None else view.contra_canon)
    networks: dict[str, NetworkSource | str] = {}
    for item in view.evidence:
        merged = supporting if item.direction == "supports" else contradicting
        found = _network_of(view, item, known, merged)
        if found is not None:
            networks[item.id] = found
    keys = _input_keys(board, view, facts.texts)
    own_input: dict[str, str] = {}
    for item in view.evidence:
        if item.direction != "supports":
            continue
        counted = view.origin_of(item)
        network = networks.get(item.id)
        if isinstance(network, NetworkSource):
            network = network.network
        candidates = [counted, item.origin]
        if network is not None:
            candidates.append(f"{NETWORK_PREFIX}{network}")
        hit = next((c for c in candidates if c in keys), None)
        if hit is not None:
            own_input[item.id] = counted if counted in keys else hit
    offices = _offices(board, view, networks)
    own_office = frozenset(
        e.id
        for e in view.evidence
        if e.id in own_input
        and e.id not in networks
        and e.target in offices
        and not offices[e.target].against
        and GateTag.OFFICE_RECORD in view.tags_of(e)
    )
    for eid in own_office:
        del own_input[eid]
    sites = _input_sites(board)
    shared: dict[str, frozenset[str]] = {}
    for item in view.evidence:
        listed = network_origin(item.origin)
        own = {item.origin} if listed is None else {item.origin, listed.origin}
        through = set()
        if item.id in networks and item.id not in known and _listed(item.origin, item.id) is None:
            through.add("network")
        if item.id in own_input and not own & sites:
            through.add("input_origin")
        if through:
            shared[item.id] = frozenset(through)
    return _Origins(
        networks=networks,
        own_input=own_input,
        shared=shared,
        ratings=dict(facts.rating_classes),
        offices=offices,
        own_office=own_office,
    )


def _offices(board: Board, view: _View, networks: Collection[str]) -> dict[str, _OfficePath]:
    """`_Origins.offices`: the `number` claims that a statistics office's record supports."""
    offices: dict[str, _OfficePath] = {}
    for claim in board.claims:
        if claim.kind != "number":
            continue
        records = view.carrying(view.gate_items(claim.id, "supports"), GateTag.OFFICE_RECORD)
        items = tuple(e for e in records if e.id not in networks)
        against = view.gate_items(claim.id, "contradicts")
        if items:
            offices[claim.id] = _OfficePath(
                items, tuple(e for e in against if e.id not in networks)
            )
    return offices


def _weightless(view: _View, rules: _Origins) -> frozenset[str]:
    """The active items 11.5 leaves no weight: an item of a listed network, a supporting item of
    the input's own origin and an item that cites a false rating as support (M9-07)."""
    misread = {e.id for e in view.evidence if rules.misread(e)}
    return frozenset({*rules.networks, *rules.own_input, *misread})


def _scored(board: Board, weightless: Collection[str]) -> Board:
    """`board` with the items that add weight only, as if the others were withdrawn."""
    if not weightless:
        return board
    return board.model_copy(
        update={"evidence": [e for e in board.evidence if e.id not in weightless]}
    )


def _weighed(board: Board, view: _View, rules: _Origins) -> _View:
    """`view` with the scores and ratios of the items 11.5 leaves weight to: a `_weightless` item
    adds nothing to any score, as a withdrawn item adds nothing. Everything else of the view is
    unchanged."""
    return _without(board, view, _weightless(view, rules))


def _without(board: Board, view: _View, weightless: Collection[str]) -> _View:
    """`view` with the scores and ratios of `board` without the `weightless` items."""
    if not weightless:
        return view
    scored = _scored(board, weightless)
    return replace(
        view,
        scores={t: s.score for t, s in score_targets(scored, view.contra_canon).items()},
        ratios=likelihood_ratios(scored, view.contra_canon),
        support=supporting_ratios(scored),
    )


def _read_board(
    board: Board, tags: Mapping[str, frozenset[GateTag]], facts: RunFacts
) -> tuple[Board, _View, _Origins]:
    """The board as claims mode counts it: with its text merges, its view (scores before 11.5's
    weight rules, `_weighed`) and its origin rules. The verdict, `board.py rank` and `show` and
    the report all read it here, so none of them can count differently."""
    # Rule 3 (M9-06): counted, never stored; contradicting items over the narrower clusters.
    against = with_text_merges(board, facts.texts.contradicting)
    joined = with_text_merges(board, facts.texts.clusters)
    # One fact-checker entry is one origin (M10-01), in both maps.
    contra = canonical_origins(
        _with_publisher_merges(against, _publishers(against, facts.texts.contradicting))
    )
    publishers = _publishers(joined, facts.texts.clusters)
    merged = _with_publisher_merges(joined, publishers)
    view = board_view(merged, tags, facts, contra)
    rules = _origin_rules(merged, view, facts)
    if publishers:
        plain = board_view(joined, tags, facts, canonical_origins(against))
        without = _origin_rules(joined, plain, facts)
        reasons = _publisher_reasons(board, view, rules, without, publishers)
        rules = replace(rules, publishers=publishers, publisher_reasons=reasons)
    return merged, view, rules


def _publisher_reasons(
    board: Board,
    view: _View,
    rules: _Origins,
    without: _Origins,
    publishers: Sequence[_Publisher],
) -> dict[str, PublisherReason]:
    """`_Origins.publisher_reasons`: the items the rules take out by their origin with the
    publishers' merges and not `without` them, each with the publishers joined to its counted
    origin. For a listed network one publisher is never the whole reason: a merge joins one of
    its domains to a listed site."""
    sites = _input_sites(board)
    reasons: dict[str, PublisherReason] = {}
    for item in view.evidence:
        network = item.id in rules.networks
        if item.id in (without.networks if network else without.own_input):
            continue
        if not network and item.id not in rules.own_input:
            continue
        joined = _joined_to(view, item)
        named = [p for p in publishers if p.origins[0] in joined]
        alone = [
            p for p in named if not network and item.origin in p.origins and sites & set(p.origins)
        ]
        if named:
            reasons[item.id] = PublisherReason(
                text="; ".join(p.text() for p in alone or named), alone=bool(alone)
            )
    return reasons


def _gate_items(view: _View, rules: _Origins, target: str, direction: Direction) -> list[Evidence]:
    """8.0's gate items for `target` in `direction`, less those 11.5 excludes: an item of a
    listed network, and for `supports` an item of the input's own origin."""
    items = view.gate_items(target, direction)
    if direction == "supports":
        return [e for e in items if not rules.excluded(e)]
    return [e for e in items if e.id not in rules.networks]


def _tag_uses(view: _View, rules: _Origins, target: str, direction: Direction) -> list[GateUse]:
    items = _gate_items(view, rules, target, direction)
    return [
        view.use(target, tag, c) for tag in _GATE_TAGS if (c := _carrying(view, rules, items, tag))
    ]


def _gate_origins(view: _View, items: Iterable[Evidence]) -> list[str]:
    """The counted origins of `items` (section 5 and 11.5: in claims mode merges apply to both
    directions)."""
    return view.origins(items)


def _carrying(
    view: _View, rules: _Origins, items: Iterable[Evidence], tag: GateTag
) -> list[Evidence]:
    """The items on which `tag` counts in their direction (`_Origins.gate_tags`)."""
    return [e for e in items if tag in rules.gate_tags(view, e)]


def _carrying_any(view: _View, rules: _Origins, items: Iterable[Evidence]) -> list[Evidence]:
    """The items on which a claims-mode gate tag counts in their direction."""
    return [e for e in items if rules.gate_tags(view, e)]


# The conditions of a claim's status in 11.6, as `_Check.failed` names those that do not hold:
# the score, two canonical origins (or one rating against it), the text comparison.
Condition = Literal["weight", "sources", "comparison"]


def _check(missing: Sequence[tuple[Condition, str]], uses: Sequence[GateUse]) -> _Check:
    """A status condition that holds when nothing is `missing`, with its gate uses then."""
    return _Check(
        holds=not missing,
        uses=() if missing else tuple(uses),
        missing=tuple(text for _, text in missing),
        failed=tuple(condition for condition, _ in missing),
    )


def _contradicted(view: _View, rules: _Origins, claim: Claim, gap: str | None = None) -> _Check:
    """11.6: score(C) <= -T and a contradicting gate item with `FACTCHECK_RATED`, or contradicting
    gate items with `SOURCE_QUOTED` or `FACTCHECK_RATED` from two canonical origins (11.5: no
    item of a listed network), and no missing text comparison of the pages its contradicting
    items count (`gap`, `comparison_gap`; decided by the maintainer on 2026-12-21: merges join
    contradicting origins in claims mode, so a contradiction waits for them as support does)."""
    items = _gate_items(view, rules, claim.id, "contradicts")
    rated = _carrying(view, rules, items, GateTag.FACTCHECK_RATED)
    origins = _gate_origins(view, _carrying_any(view, rules, items))
    missing: list[tuple[Condition, str]] = []
    if not rated and len(origins) < 2:
        text = (
            f"missing: CONTRADICTED needs a contradicting {_GATE_ITEM} carrying FACTCHECK_RATED, "
            "or contradicting gate items carrying SOURCE_QUOTED or FACTCHECK_RATED from two "
            f"distinct canonical origins (it has {len(origins)}), for claim {claim.id}"
        )
        missing.append(("sources", text))
    if view.ratio(claim.id) > 1 / _TEN:
        text = (
            f"missing: CONTRADICTED needs score({claim.id}) <= -{_T_TEXT} "
            f"(likelihood ratio <= 1/10); {_is_text(view, claim.id)}"
        )
        missing.append(("weight", text))
    if gap is not None:
        text = f"missing: CONTRADICTED needs {gap}, for claim {claim.id}"
        missing.append(("comparison", text))
    return _check(missing, _tag_uses(view, rules, claim.id, "contradicts"))


def _score_missing(view: _View, claim: Claim, what: str = "") -> list[tuple[Condition, str]]:
    if view.ratio(claim.id) >= _TEN:
        return []
    is_ = _is_text(view, claim.id)
    text = f"score({claim.id}) >= {_T_TEXT}, likelihood ratio >= 10 ({is_}){what}"
    return [("weight", text)]


def _office_alone(view: _View, path: _OfficePath, claim: Claim, gap: str | None) -> _Check:
    """11.6's open path for one statistics office's record (ADR-0039 section 1, M11-01): score(C)
    >= T and no missing text comparison. It says that the office publishes the figure, not that
    anybody else confirmed it."""
    records = ", ".join(e.id for e in path.items)
    missing = _score_missing(view, claim, f" for a statistics office's own record ({records})")
    if gap is not None:
        missing.append(("comparison", gap))
    return _check(missing, [view.use(claim.id, GateTag.OFFICE_RECORD, path.items)])


def _closed_text(path: _OfficePath | None) -> str:
    """What the count of origins adds for a claim whose office path a gate item closes."""
    if path is None or not path.against:
        return ""
    records, against = (
        ", ".join(sorted((e.id for e in items), key=_id_number))
        for items in (path.items, path.against)
    )
    return (
        f"; a statistics office's own record, {records}, is not enough alone while {against} "
        f"{'contradicts' if len(path.against) == 1 else 'contradict'} the claim"
    )


def _supported(view: _View, rules: _Origins, claim: Claim, gap: str | None = None) -> _Check:
    """11.6: score(C) >= T and supporting gate items with `SOURCE_QUOTED` or `FACTCHECK_RATED`
    from two canonical origins (11.5: no item of a listed network or of the input's own
    origin), and no missing text comparison (`gap`, `comparison_gap`, M9-06). Missing texts are
    fragments, as in media mode."""
    items = _gate_items(view, rules, claim.id, "supports")
    origins = _gate_origins(view, _carrying_any(view, rules, items))
    missing = _score_missing(view, claim)
    if len(origins) < 2:
        text = (
            f"supporting gate items (computed or read, strength at least 1.5) carrying "
            f"SOURCE_QUOTED or FACTCHECK_RATED from two distinct canonical origins (it has "
            f"{len(origins)}{_closed_text(rules.offices.get(claim.id))})"
        )
        missing.append(("sources", text))
    if gap is not None:
        missing.append(("comparison", gap))
    return _check(missing, _tag_uses(view, rules, claim.id, "supports"))


@dataclass(frozen=True)
class _Support:
    """What supports a claim (11.6): `check` with what the notes say of it, `ratio` the likelihood
    ratio its confidence is read from (the ordinary path's, without `_Origins.own_office`) and
    `alone`, whether it rests on one statistics office's record alone (M11-01)."""

    check: _Check
    ratio: Fraction
    alone: bool = False


def _support(board: Board, view: _View, rules: _Origins, claim: Claim, gap: str | None) -> _Support:
    """Both paths of `SUPPORTED` for `claim`, over the weighed `view`. The ordinary one is that of
    a board where the text's own office has no exception; it decides the confidence when it holds.
    On an open office path what is missing is what that path misses: the ordinary one needs the
    same and a second origin."""
    strict = view
    if rules.own_office:
        strict = _without(board, view, _weightless(view, rules) | rules.own_office)
    ordinary = _supported(strict, rules, claim, gap)
    if ordinary.holds or not rules.office_open(claim.id):
        return _Support(ordinary, strict.ratio(claim.id))
    office = _office_alone(view, rules.offices[claim.id], claim, gap)
    return _Support(office, view.ratio(claim.id), alone=office.holds)


def _supports(board: Board, view: _View, rules: _Origins, facts: RunFacts) -> dict[str, _Support]:
    """`_support` of every claim."""
    return {
        c.id: _support(board, view, rules, c, comparison_gap(view, facts.texts, c.id))
        for c in board.claims
    }


def _contradictions(
    board: Board, view: _View, rules: _Origins, facts: RunFacts
) -> dict[str, _Check]:
    """`_contradicted` of every claim, over the weighed `view`."""
    networks = frozenset(rules.networks)
    return {
        c.id: _contradicted(
            view, rules, c, comparison_gap(view, facts.texts, c.id, "contradicts", networks)
        )
        for c in board.claims
    }


def _confidence(view: _View, uses: Sequence[GateUse], ratio: Fraction) -> Confidence:
    """8.4 in claims mode: `high` when the gate items of `uses` come from two canonical origins
    and the deciding likelihood ratio is at least 100 or at most 1/100, else `medium`."""
    ids = {i for use in uses for i in use.evidence_ids}
    origins = _gate_origins(view, (e for e in view.evidence if e.id in ids))
    strong = ratio >= _HUNDRED or ratio <= 1 / _HUNDRED
    return "high" if len(origins) >= 2 and strong else "medium"


UncountedReason = Literal[
    "network",  # an item of a listed influence network
    "input_origin",  # a supporting item of the input's own origin
    "media_tag",  # a media-mode tag, which decides nothing on a claims board
    "false_support",  # a false rating cited as support: no gate item, no weight
    "rating",  # any other rating that does not go the item's way: no gate item
    "weak_kind",  # a kind that counts for no gate
    "no_claim",  # a target that is not a claim of the board
    "weak_strength",  # a strength below the gate floor
]


@dataclass(frozen=True)
class Uncounted:
    """One item a `not counted:` note of a claims-mode verdict names, and why, for a reader who
    needs more than the note's words (the report, M9-08). `tag`: the tag that decides nothing
    (None for the two origin reasons, which take the whole item out); `network`: who lists the
    site when known; `origin`: the network's or the input's origin; `rating`: the rating's class,
    None when unknown; `shared`: an origin reason that comes through a merge only, the item's own
    site being neither listed nor the input's (`_Origins.shared`); `publisher`: the
    publisher whose several domains are behind a `network` or `input_origin` reason (M10-01). It
    says how the rules count an item, never that its page is wrong."""

    item: Evidence
    reason: UncountedReason
    tag: GateTag | None = None
    network: NetworkSource | None = None
    origin: str | None = None
    rating: str | None = None
    shared: bool = False
    publisher: PublisherReason | None = None


def _uncounted_tags(view: _View, rules: _Origins) -> Iterator[tuple[Uncounted, str]]:
    """The tags that count for nothing where they are (8.0, 11.5), each with its note's text: a
    media-mode tag on any item (it decides nothing on a claims board), and a claims-mode tag on
    an item that is not a gate item (a weak kind, a strength below 1.5, a target that is not a
    claim of the board) or whose rating does not go the item's way (`_Origins.rating_counts`,
    M9-07)."""
    for item in view.evidence:
        for tag in sorted(view.shown_tags_of(item)):
            if tag == GateTag.OFFICE_RECORD:
                continue  # beside SOURCE_QUOTED, whose note says why the item does not count
            where = f"{tag} for {item.target} ({item.direction})"
            reason: UncountedReason
            if tag not in CLAIMS_GATE_TAGS:
                if tag == GateTag.NEAR_DUP:
                    continue  # it decides no status in either mode (as in media mode)
                reason = "media_tag"
                key = (
                    f"media-mode tag: {{ids}} {{verb}} {where}, which decides nothing in "
                    "claims mode"
                )
            elif rules.misread(item) and item.target in view.claims:
                reason = "false_support"
                key = (
                    f"the rating {rules.ratings[item.id]} does not support the claim: {{ids}} "
                    f"{{verb}} {where}, which adds no weight"
                )
            elif item.kind not in GATE_KINDS:
                reason = "weak_kind"
                key = (
                    f"{{ids}} {{verb}} {where} as {item.kind} evidence, which counts for no gate; "
                    "cite the file as computed or read evidence"
                )
            elif item.target not in view.claims:
                reason = "no_claim"
                key = f"{{ids}} {{verb}} {where}, which is not a claim on the board"
            elif item.strength < GATE_FLOOR:
                reason = "weak_strength"
                weight = (
                    "adds no weight"
                    if item.strength == 1.0
                    else f"is below the gate floor {GATE_FLOOR:g}"
                )
                key = f"{{ids}} {{verb}} {where} at strength {item.strength:g}, which {weight}"
            elif tag == GateTag.FACTCHECK_RATED and not rules.rating_counts(item):
                reason = "rating"
                rating = rules.ratings.get(item.id, "(unknown)")
                does = "support" if item.direction == "supports" else "contradict"
                key = f"the rating {rating} does not {does} the claim: {{ids}} {{verb}} {where}"
            else:
                continue
            yield Uncounted(item, reason, tag=tag, rating=rules.ratings.get(item.id)), key


def _not_counted(view: _View, rules: _Origins) -> list[str]:
    """The `not counted:` notes of `_uncounted_tags`. Items with the same text share one note."""
    groups: dict[str, list[str]] = {}
    for found, key in _uncounted_tags(view, rules):
        groups.setdefault(key, []).append(found.item.id)
    notes: list[str] = []
    for key, ids in groups.items():
        ordered = sorted(set(ids), key=_id_number)
        verb = "carries" if len(ordered) == 1 else "carry"
        notes.append("not counted: " + key.format(ids=", ".join(ordered), verb=verb))
    return notes


def _attribution(source: NetworkSource) -> str:
    """Who places the site in the network, in the list's words, never the skill's (ADR-0036
    section 4): `<list> lists <domain> as part of <network>`, with the reports a
    project-written entry cites."""
    listed = " and ".join(source.lists)
    text = f"{listed} {'list' if len(source.lists) > 1 else 'lists'} {source.domain} as part of "
    text += source.network_name
    if source.cited:
        cites = "; ".join(f'{c.publisher}, "{c.title}", {c.date}' for c in source.cited)
        text += f" (from {cites})"
    return text


def _uncounted_origins(view: _View, rules: _Origins) -> Iterator[tuple[Uncounted, str]]:
    """The items 11.5 takes out by their origin, each with its note's text: those of a listed
    network, by who listed the site, then the supporting items of the input's own origin, by
    origin. An item that is both has the network's note alone (M10-01): it takes the item out in
    both directions, which says more."""
    for item in view.evidence:
        network = rules.networks.get(item.id)
        if network is None:
            continue
        source = network if isinstance(network, NetworkSource) else None
        name = network.network if isinstance(network, NetworkSource) else network
        if isinstance(network, NetworkSource):
            key = f"{_attribution(network)}: {{ids}} {{add}} no weight and {{count}} for no gate"
        else:
            key = (
                f"{{ids}} {{carry}} origin {NETWORK_PREFIX}{network}, a listed influence "
                "network, and {add} no weight and {count} for no gate"
            )
        shared = "network" in rules.shared.get(item.id, ())
        origin = f"{NETWORK_PREFIX}{name}"
        by = rules.publisher_reasons.get(item.id)
        yield (
            Uncounted(item, "network", network=source, origin=origin, shared=shared, publisher=by),
            key,
        )
    for item in view.evidence:
        own = rules.own_input.get(item.id)
        if own is None or item.id in rules.networks:
            continue
        key = (
            f"{{ids}} {{come}} from the input's own origin {own}, which does not support its "
            "own claims: {it} {add} no weight and {count} for no gate (an item of it that "
            "contradicts a claim still counts)"
        )
        shared = "input_origin" in rules.shared.get(item.id, ())
        by = rules.publisher_reasons.get(item.id)
        yield Uncounted(item, "input_origin", origin=own, shared=shared, publisher=by), key


def _origin_notes(view: _View, rules: _Origins) -> list[str]:
    """The `not counted:` notes of `_uncounted_origins`. Items with the same text share one
    note."""
    groups: dict[str, list[str]] = {}
    for found, key in _uncounted_origins(view, rules):
        groups.setdefault(key, []).append(found.item.id)
    notes: list[str] = []
    for key, ids in groups.items():
        ordered = sorted(set(ids), key=_id_number)
        one = len(ordered) == 1
        notes.append(
            "not counted: "
            + key.format(
                ids=", ".join(ordered),
                count="counts" if one else "count",
                carry="carries" if one else "carry",
                come="comes" if one else "come",
                add="adds" if one else "add",
                it="it" if one else "they",
            )
        )
    return notes


def _joined_to(view: _View, item: Evidence) -> frozenset[str]:
    """The origins merged with `item`'s counted one, in the map of its direction."""
    contra = view.canon if view.contra_canon is None else view.contra_canon
    canon = view.canon if item.direction == "supports" else contra
    counted = view.origin_of(item)
    return frozenset(o for o, root in canon.items() if root == counted)


def _publisher_notes(view: _View, rules: _Origins) -> list[str]:
    """One `one source:` note per listed fact-checker whose domains the board joined and an active
    item's counted origin goes through (ADR-0038 section 1): who publishes the sites, and the
    items on them. It says why the board counts one origin where the pages name several sites."""
    notes: list[str] = []
    for p in rules.publishers:
        if not any(p.origins[0] in _joined_to(view, e) for e in view.evidence):
            continue
        sides: dict[tuple[str, str], list[Evidence]] = {}
        for e in view.evidence:
            if e.origin in p.origins:
                sides.setdefault((e.target, e.direction), []).append(e)
        # Named where the rule joins them: on both domains, on one side of one claim.
        groups = [
            ", ".join(sorted((e.id for e in side), key=_id_number))
            for side in sides.values()  # in the order of their first item
            if len({e.origin for e in side}) > 1
        ]
        who = " and ".join(groups) + (" each count" if len(groups) > 1 else " count")
        if not groups:
            who = "they count"
        notes.append(f"one source: {p.text()}, so {who} as one origin")
    return notes


def _network_sources(view: _View, rules: _Origins) -> list[NetworkSource]:
    """The items of a listed network whose listed domain is known, sorted by evidence ID."""
    found = [
        source
        for item in view.evidence
        if isinstance(source := rules.networks.get(item.id), NetworkSource)
    ]
    return sorted(found, key=lambda s: _id_number(s.evidence))


def _missing(
    view: _View,
    claims: Sequence[Claim],
    errors: Sequence[str],
    contradicted: Mapping[str, _Check],
    supported: Mapping[str, _Check],
) -> list[str]:
    """`missing:` notes of an `UNVERIFIED` verdict: predicate errors first; with no claim,
    `missing: no claim`; otherwise what the closer of `CONTRADICTED` (the claim nearest to
    -T) and `SUPPORTED` (the weakest claim) lacks, both on a tie."""
    notes: list[str] = []
    if errors:
        notes.append(
            "missing: every verdict needs the predicate errors fixed: the gate tags of "
            f"{', '.join(errors)} are unknown (see the PREDICATE_ERROR warnings of board.py check)"
        )
    if not claims:
        notes.append(
            "missing: no claim: SUPPORTED and CONTRADICTED need at least one claim; turn the "
            "input's statements into claims (board.py claim add --span)"
        )
        return notes
    against = max(1 / view.ratio(c.id) for c in claims)
    weakest = min(view.ratio(c.id) for c in claims)
    contra_notes = [
        text
        for c in claims
        if 1 / view.ratio(c.id) == against
        for text in contradicted[c.id].missing
    ]
    support_notes = [
        f"missing: SUPPORTED needs claim {c.id} ({c.kind}) SUPPORTED: "
        + "; ".join(supported[c.id].missing)
        for c in claims
        if supported[c.id].missing
    ]
    if against >= weakest:
        notes.extend(contra_notes)
    if weakest >= against:
        notes.extend(support_notes)
    if not notes:  # pragma: no cover - an UNVERIFIED verdict always misses a condition
        notes.append("missing: no verdict's conditions are met")
    return notes


def _open_notes(
    view: _View,
    claims: Sequence[Claim],
    statuses: Mapping[str, ClaimStatus],
    contradicted: Mapping[str, _Check],
    supported: Mapping[str, _Check],
) -> list[str]:
    """`open:` notes (ADR-0029) for every claim left `UNVERIFIED`, of any kind (ADR-0036
    section 3): what `SUPPORTED` and `CONTRADICTED` need, and the items that cite it. They
    decide nothing."""
    notes: list[str] = []
    for claim in claims:
        if statuses[claim.id] != "UNVERIFIED":
            continue
        for_it = "; ".join(supported[claim.id].missing) or "nothing more"
        against = "; ".join(_needs(contradicted[claim.id].missing)) or "nothing more"
        notes.append(
            f"open: {claim.id} ({claim.kind}) is UNVERIFIED: SUPPORTED needs {for_it}; "
            f"CONTRADICTED needs {against}; {_cited_text(view, claim.id)}"
        )
    return notes


@dataclass(frozen=True)
class OfficeAlone:
    """A claim that only the office path of 11.6 supports (M11-01): `items`, the records that open
    it; `sole`, whether they are the only evidence with weight for the claim, from one office's
    site. Without `sole`, others support it too, but not enough without the records."""

    items: tuple[str, ...]
    sole: bool


def _alone(view: _View, path: _OfficePath, claim: str, weightless: Collection[str]) -> OfficeAlone:
    records = tuple(e.id for e in path.items)
    others = any(
        e.target == claim
        and e.direction == "supports"
        and e.id not in records
        and e.id not in weightless
        and e.strength > 1  # 1 is no weight: a page that only passes the record on
        and e.origin != path.items[0].origin
        for e in view.evidence
    )
    return OfficeAlone(records, sole=not others and len({e.origin for e in path.items}) == 1)


@dataclass(frozen=True)
class Undecided:
    """Why a claim is `UNVERIFIED` (11.6), for the strict answer (M11-05): the first condition that
    fails, in the order of `UndecidedReason`, for the status its evidence leans to (`direction`:
    `supports` for `SUPPORTED`, also when nothing is counted). Two reasons come before the
    conditions: `unknown_tags`, since no count is complete while the gate tags of an item on the
    claim, or of a latest output of the run, are unknown; then `against`, since a source against the
    claim is then all that keeps it undecided. It names a condition of the rules, not whether the
    claim is right, nor all that is missing (the notes list that)."""

    reason: UndecidedReason
    direction: Direction


_FAILED: tuple[tuple[Condition, UndecidedReason], ...] = (
    ("weight", "weight"),
    ("sources", "one_source"),
    ("comparison", "no_comparison"),
)


def _held_by_a_denial(
    board: Board,
    tags: Mapping[str, frozenset[GateTag]],
    facts: RunFacts,
    claim: Claim,
    against: Collection[str],
) -> bool:
    """Whether `claim` would be `SUPPORTED` on `board` (as stored) without the items `against`."""
    if not against:
        return False
    rest = board.model_copy(update={"evidence": [e for e in board.evidence if e.id not in against]})
    merged, view, rules = _read_board(rest, tags, facts)
    gap = comparison_gap(view, facts.texts, claim.id)
    return _support(merged, _weighed(merged, view, rules), rules, claim, gap).check.holds


def _undecided(
    view: _View,
    rules: _Origins,
    claim: Claim,
    origins: Mapping[tuple[str, Direction], Sequence[str]],
    supported: _Check,
    contradicted: _Check,
) -> Undecided:
    """`Undecided` of an `UNVERIFIED` claim that no denial alone keeps so, over the weighed
    `view`. An open office path (11.6) is a source for the claim, though the text's own office is
    no counted origin."""
    for_ = bool(origins[(claim.id, "supports")]) or rules.office_open(claim.id)
    against = bool(origins[(claim.id, "contradicts")])
    if not for_ and not against:
        return Undecided("no_source", "supports")
    leans_for = for_ and (not against or view.ratio(claim.id) >= 1)
    failed = (supported if leans_for else contradicted).failed
    reason = next(reason for condition, reason in _FAILED if condition in failed)
    return Undecided(reason, "supports" if leans_for else "contradicts")


@dataclass(frozen=True)
class ClaimsCounts:
    """How the verdict counts a claims-mode board (`claims_counts`), for `board.py rank` and
    `show` and the report: `scores` per target with their groups, equal to the verdict's;
    `weightless`, the active items that add nothing to them (11.5); `origins`, per claim and
    direction, the counted origins of the gate items a claims-mode tag counts on (what `SUPPORTED`
    and `CONTRADICTED` need two of); `groups`, for each item of a listed network, the origins merged
    with its counted one; `rated`, the claims a counted `FACTCHECK_RATED` item contradicts, which
    needs no second origin (11.6); `uncounted`, every item the `not counted:` notes name, in
    their order; `office_open`, the claims whose office path is open (11.6, M11-01), which need no
    second origin; `office_alone`, those of them that only this path supports. A text's own office
    is no origin in `origins`; `undecided`, why each `UNVERIFIED` claim is so (M11-05). No count is
    a status or a verdict."""

    scores: dict[str, TargetScore]
    weightless: frozenset[str]
    origins: dict[tuple[str, Direction], list[str]]
    uncounted: tuple[Uncounted, ...]
    groups: dict[str, tuple[str, ...]] = field(default_factory=dict)
    rated: frozenset[str] = frozenset()
    office_open: frozenset[str] = frozenset()
    office_alone: dict[str, OfficeAlone] = field(default_factory=dict)
    undecided: dict[str, Undecided] = field(default_factory=dict)

    def one_origin(self, claim: str) -> bool:
        """Whether `claim` has one counted origin, for and against it together, where a second is
        needed: for a claim left `UNVERIFIED`, the case where a second source may not exist
        (M10-05). A claim that only a rating contradicts lacks weight, not an origin, and so does
        one that a statistics office's own record may support alone (M11-01). It says how many
        origins count, not whether another one can be found."""
        supporting = self.origins[(claim, "supports")]
        if claim in self.office_open or (claim in self.rated and not supporting):
            return False
        return len({*supporting, *self.origins[(claim, "contradicts")]}) == 1

    def rank(self) -> RankResult:
        """The scores as `board.py rank` orders them."""
        return order_scores(self.scores)


def claims_counts(
    board: Board,
    tags: Mapping[str, frozenset[GateTag]],
    facts: RunFacts = RunFacts(),  # noqa: B008 - frozen, never mutated
    predicate_errors: frozenset[str] = frozenset(),
) -> ClaimsCounts:
    """What `derive_claims_verdict` counts on the same inputs, without a status or verdict. Pure.
    With violations in `check` the inputs are incomplete (a changed file gives no tag and no
    rating), so the counts then say only what the unchanged files give. An item in
    `predicate_errors` satisfies no gate, though its strength still counts in the score;
    `undecided` then says that its tags are unknown."""
    merged, view, rules = _read_board(board, tags, facts)
    weightless = _weightless(view, rules)
    weighed = _weighed(merged, view, rules)
    supported = _supports(merged, weighed, rules, facts)
    contradicted = _contradictions(merged, weighed, rules, facts)
    directions: tuple[Direction, ...] = ("supports", "contradicts")
    origins = {
        (claim.id, direction): _gate_origins(
            view, _carrying_any(view, rules, _gate_items(view, rules, claim.id, direction))
        )
        for claim in board.claims
        for direction in directions
    }
    unknown = {e.target for e in board.evidence if e.id in predicate_errors}
    undecided: dict[str, Undecided] = {}
    for claim in board.claims:
        support, contra = supported[claim.id].check, contradicted[claim.id]
        if support.holds or contra.holds:
            continue
        denials = {e.id for e in _gate_items(view, rules, claim.id, "contradicts")}
        if claim.id in unknown or facts.timeline_errors:
            undecided[claim.id] = Undecided("unknown_tags", "supports")
        elif _held_by_a_denial(board, tags, facts, claim, denials):
            undecided[claim.id] = Undecided("against", "supports")
        else:
            undecided[claim.id] = _undecided(weighed, rules, claim, origins, support, contra)
    return ClaimsCounts(
        scores=score_targets(_scored(merged, weightless), view.contra_canon),
        weightless=weightless,
        origins=origins,
        uncounted=tuple(
            found
            for source in (_uncounted_tags(view, rules), _uncounted_origins(view, rules))
            for found, _ in source
        ),
        groups={
            item.id: tuple(sorted(_joined_to(view, item)))
            for item in view.evidence
            if item.id in rules.networks
        },
        rated=frozenset(
            claim.id
            for claim in board.claims
            if _carrying(
                view,
                rules,
                _gate_items(view, rules, claim.id, "contradicts"),
                GateTag.FACTCHECK_RATED,
            )
        ),
        office_open=frozenset(cid for cid in rules.offices if rules.office_open(cid)),
        office_alone={
            cid: _alone(view, rules.offices[cid], cid, weightless)
            for cid, found in supported.items()
            if found.alone
        },
        undecided=undecided,
    )


def derive_claims_verdict(
    board: Board,
    tags: Mapping[str, frozenset[GateTag]],
    predicate_errors: frozenset[str] = frozenset(),
    facts: RunFacts = RunFacts(),  # noqa: B008 - frozen, never mutated
) -> VerdictReport:
    """Claim statuses, verdict and confidence of a claims-mode board (EVIDENCE-RULES section
    11), with the same inputs as `board_rules.derive_verdict`, which calls it for a claims board.

    Step 0 of 8.3 first: while an item's tags are unknown (`predicate_errors`, or a run error
    in `facts`) the verdict is `UNVERIFIED` with confidence `none`, and what the computed tags
    alone would give is a secondary finding. Then `CONTRADICTED` if any claim is; `SUPPORTED`
    if there is at least one claim and every claim is; else `UNVERIFIED`. Confidence (8.4): for
    `CONTRADICTED` from the contradicted claim with the largest magnitude, for `SUPPORTED` from
    the weakest supported claim. The report's `integrity` is None. A verdict says the cited
    evidence meets the rules for every claim (or contradicts one), not that the text as a whole
    is true or false, nor anything about its author.
    """
    board, view, rules = _read_board(board, tags, facts)
    view = _weighed(board, view, rules)
    claims = sorted(board.claims, key=lambda c: _id_number(c.id))
    contradicted = _contradictions(board, view, rules, facts)
    support = _supports(board, view, rules, facts)
    supported = {cid: found.check for cid, found in support.items()}
    statuses: dict[str, ClaimStatus] = {}
    for claim in claims:
        if contradicted[claim.id].holds:
            statuses[claim.id] = "CONTRADICTED"
        elif supported[claim.id].holds:
            statuses[claim.id] = "SUPPORTED"
        else:
            statuses[claim.id] = "UNVERIFIED"
    contradicted_ids = [c.id for c in claims if statuses[c.id] == "CONTRADICTED"]

    verdict: ClaimsVerdict = "UNVERIFIED"
    confidence: Confidence = "none"
    deciding: list[GateUse] = []
    if contradicted_ids:
        verdict = "CONTRADICTED"
        for cid in contradicted_ids:
            deciding.extend(contradicted[cid].uses)
        largest = min(view.ratio(cid) for cid in contradicted_ids)
        levels = [
            _confidence(view, contradicted[cid].uses, largest)
            for cid in contradicted_ids
            if view.ratio(cid) == largest
        ]
        confidence = "high" if "high" in levels else "medium"
    elif claims and all(statuses[c.id] == "SUPPORTED" for c in claims):
        verdict = "SUPPORTED"
        for claim in claims:
            deciding.extend(supported[claim.id].uses)
        weakest = min(support[c.id].ratio for c in claims)
        levels = [
            _confidence(view, supported[c.id].uses, weakest)
            for c in claims
            if support[c.id].ratio == weakest
        ]
        # One office's record alone is `medium` whatever its weight, and so is the verdict (11.6).
        alone = any(found.alone for found in support.values())
        confidence = "medium" if alone or "medium" in levels else "high"

    errors = sorted(predicate_errors & {e.id for e in board.evidence}, key=_id_number)
    run_errors = sorted(set(facts.timeline_errors), key=lambda t: (t.file, t.reason))
    unknown = [*errors, *sorted({t.file for t in run_errors})]
    secondary: list[str] = []
    if unknown and verdict != "UNVERIFIED":
        secondary.append(
            f"the computed tags alone give {verdict} ({confidence} confidence) by "
            f"{_uses_text(deciding)}; the gate tags of {', '.join(unknown)} are unknown"
        )
        verdict, confidence, deciding = "UNVERIFIED", "none", []
    if verdict != "CONTRADICTED":
        secondary.extend(
            f"{cid} CONTRADICTED by {_uses_text(contradicted[cid].uses)}"
            for cid in contradicted_ids
        )

    notes: list[str] = []
    by_id = {e.id: e for e in board.evidence}
    for eid in errors:
        item = by_id[eid]
        notes.append(
            f"predicate error: {eid} ({item.file}): gate tags unknown "
            f"({item.cited_schema or 'no schema'}); the verdict is UNVERIFIED until the error is "
            "fixed"
        )
    notes.extend(
        f"predicate error: {t.file} ({describe_run_error(t)}): {t.reason}; the verdict is "
        "UNVERIFIED until the error is fixed"
        for t in run_errors
    )
    notes.extend(_not_counted(view, rules))
    notes.extend(_origin_notes(view, rules))
    notes.extend(_publisher_notes(view, rules))
    notes.extend(_tag_notes(facts.tag_notes, [*contradicted.values(), *supported.values()]))
    if verdict == "UNVERIFIED":
        notes.extend(_missing(view, claims, unknown, contradicted, supported))
    notes.extend(_open_notes(view, claims, statuses, contradicted, supported))
    return VerdictReport(
        mode="claims",
        verdict=verdict,
        confidence=confidence,
        integrity=None,
        claims=statuses,
        scores=dict(view.scores),
        deciding_gates=deciding,
        secondary_findings=secondary,
        notes=notes,
        network_sources=_network_sources(view, rules),
    )
