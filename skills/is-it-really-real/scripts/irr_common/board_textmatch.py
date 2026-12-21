"""The run's text comparisons as the claims-mode board reads them (task M9-06; ADR-0036 section 4
rule 3, EVIDENCE-RULES 11.5).

`board.py check` calls `text_facts` for a claims board and passes the result to the verdict in
`RunFacts.texts`. It reads every **latest** `irr.textmatch/1` output of the run (the last ledger
line of each path), cited or not, as recorded: current bytes equal to the ledger's, this run's
ID, a result that validates, every compared page listed among the envelope's inputs. From each
it takes

- the clusters, with the origin the board derives for each page text (section 5 step 3, as for
  a `read` item quoting that `.txt`: `board_evidence.required_origin`; for a listed site both
  its `domain:` key and the network's `network:<id>`, 11.5), never the origin the record
  states, and whether the cluster holds the input text;
- for contradicting items, the parts of each cluster that stay connected by its pairs without
  the input text, the pages that pair with it (the input's own page, a repost), the pages of a
  listed site or of a site a recorded merge joins to one, and the pages whose origin no longer
  derives (11.5, decided by the maintainer on 2026-12-21: two denials that each quote the
  input, or that a listed site republished, are not joined by that), each of two pages or
  more;
- the page texts it compared, by path and sha256.

An output that cannot be read so is an error: what it merged is unknown. Separately, for every
active `computed` or `read` item it finds the page the item counts: the fetched `.txt` it
quotes, or the visible text of the `irr.fetch/1` item its pointer is inside (the page of a
ClaimReview, M9-07). The rules that use these facts are in `board_rules_claims`; nothing here
decides a status. Media boards get no text facts: media mode ignores `irr.textmatch/1`.
"""

import re

from pydantic import ValidationError

from irr_common.board_evidence import required_origin
from irr_common.board_model import Board
from irr_common.board_rules import canonical_origins
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import InputRef, parse_any_envelope
from irr_common.origin import NETWORK_PREFIX, network_origin
from irr_common.outputs import (
    FETCH_SCHEMA,
    OutputRecord,
    fetched_file,
    latest_records,
    recorded_bytes,
    recorded_fetch_results,
)
from irr_common.rundir import RunDir
from irr_common.textmatch_model import (
    INPUT_ID,
    SCHEMA,
    ItemPage,
    PageRef,
    TextCluster,
    TextComparison,
    TextFacts,
    TextmatchError,
    TextmatchResult,
)

__all__ = ["text_facts"]

_FETCH_ITEM_RE = re.compile(r"^/result/items/(0|[1-9][0-9]*)(?:/.*)?$")
_UNREADABLE = "it cannot be read as recorded (missing, changed, malformed or of another run)"


def _page_origins(run: RunDir, page: PageRef) -> list[str]:
    """The origins a cluster merges for this page text: the `domain:` key of a `read` item
    quoting it, and for a listed site also the network's `network:<id>` key that item carries
    on a claims board (11.5), so the merge says which listed domain it came through (the
    verdict attributes it to its list). Empty when none derives (the text is no longer listed
    by a recorded fetch output, or its final URL has no registrable domain): then no item can
    count it either."""
    try:
        origin = required_origin(
            run,
            kind="read",
            canonical=page.path,
            sha256=page.sha256,
            data=None,
            schema=None,
            pointer=None,
        )
    except BadInputError, RefusedError:  # OriginRuleError included
        return []
    if origin is None:  # pragma: no cover - a fetched .txt always derives one or raises
        return []
    listed = network_origin(origin)
    return [origin] if listed is None else [origin, listed.origin]


def _parts(cluster: list[str], pairs: list[tuple[str, str]], left_out: set[str]) -> list[list[str]]:
    """The connected parts of `cluster` by `pairs` once the texts `left_out` are removed, each
    of two texts or more, in text order (union-find, the smallest member the root)."""
    kept = [tid for tid in cluster if tid not in left_out]
    parent = {tid: tid for tid in kept}

    def find(tid: str) -> str:
        while parent[tid] != tid:
            tid = parent[tid]
        return tid

    for a, b in pairs:
        if a in parent and b in parent:
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[max(ra, rb, key=kept.index)] = min(ra, rb, key=kept.index)
    parts: dict[str, list[str]] = {}
    for tid in kept:
        parts.setdefault(find(tid), []).append(tid)
    return [part for part in parts.values() if len(part) > 1]


def _listed_roots(board: Board) -> frozenset[str]:
    """The canonical origins (after the board's own merges: redirects and declared ones) of the
    sets that hold a listed site's key or a `network:` key."""
    return frozenset(
        root
        for origin, root in canonical_origins(board).items()
        if origin.startswith(NETWORK_PREFIX) or network_origin(origin) is not None
    )


def _comparison(
    board: Board, run: RunDir, record: OutputRecord
) -> tuple[list[TextCluster], list[TextCluster], TextComparison] | TextmatchError:
    """One latest output's clusters, its clusters for contradicting items and its compared
    pages, or why it cannot be read."""
    data = recorded_bytes(run, record)
    if data is None:
        return TextmatchError(file=record.path, reason=_UNREADABLE)
    try:
        doc = parse_any_envelope(data, record.path)
        result = TextmatchResult.model_validate(doc["result"])
        inputs = [InputRef.model_validate(item) for item in doc["inputs"]]
    except BadInputError, ValidationError:
        return TextmatchError(file=record.path, reason=_UNREADABLE)
    if doc["schema"] != SCHEMA or doc["run_id"] != run.run_id:
        return TextmatchError(file=record.path, reason=_UNREADABLE)
    listed = {ref.path: ref.sha256 for ref in inputs}
    pages: dict[str, PageRef] = {}
    for text in result.texts:
        if text.id == INPUT_ID:
            continue
        sha256 = listed.get(text.file)
        if sha256 is None:
            return TextmatchError(
                file=record.path, reason=f"its text {text.id} is not among its inputs"
            )
        pages[text.id] = PageRef(path=text.file, sha256=sha256)
    origins = {tid: _page_origins(run, page) for tid, page in pages.items()}
    clusters = [
        TextCluster(
            file=record.path,
            sha256=record.sha256,
            pointer=f"/result/clusters/{number}",
            origins=sorted({o for tid in cluster for o in origins.get(tid, [])}),
            input=INPUT_ID in cluster,
        )
        for number, cluster in enumerate(result.clusters)
    ]
    canon = canonical_origins(board)
    listed_roots = _listed_roots(board)
    pairs = [(pair.a, pair.b) for pair in result.pairs]
    left_out = {
        tid
        for tid, keys in origins.items()
        if not keys  # no derivable origin: no item counts it, and it could be anything
        or len(keys) > 1  # [domain:, network:]: a listed site's page
        or any(canon.get(key, key) in listed_roots for key in keys)  # merged with one
    }
    left_out |= {b if a == INPUT_ID else a for a, b in pairs if INPUT_ID in (a, b)}
    left_out.add(INPUT_ID)
    contradicting = [
        TextCluster(
            file=record.path,
            sha256=record.sha256,
            pointer=f"/result/clusters/{number}",
            origins=sorted({o for tid in part for o in origins.get(tid, [])}),
            input=False,
        )
        for number, cluster in enumerate(result.clusters)
        for part in _parts(cluster, pairs, left_out)
    ]
    compared = TextComparison(
        file=record.path, pages=sorted(pages.values(), key=lambda p: (p.path, p.sha256))
    )
    return clusters, contradicting, compared


def _fetch_item_page(run: RunDir, file: str, sha256: str, pointer: str | None) -> PageRef | None:
    """The visible text of the `irr.fetch/1` item a pointer of a recorded fetch output lies
    in (`/result/items/<i>` or below), or None."""
    found = _FETCH_ITEM_RE.match(pointer or "")
    if found is None:
        return None
    for record, result in recorded_fetch_results(run):
        if record.path != file or record.sha256 != sha256:
            continue
        index = int(found.group(1))
        text = result.items[index].text if index < len(result.items) else None
        return None if text is None else PageRef(path=text.path, sha256=text.sha256)
    return None


def _item_pages(board: Board, run: RunDir) -> list[ItemPage]:
    pages: list[ItemPage] = []
    for item in board.evidence:
        if item.withdrawn is not None or item.kind not in ("computed", "read"):
            continue
        page: PageRef | None = None
        try:
            if item.file.casefold().endswith(".txt"):
                if fetched_file(run, item.file, item.file_sha256) is not None:
                    page = PageRef(path=item.file, sha256=item.file_sha256)
            elif item.cited_schema == FETCH_SCHEMA:
                page = _fetch_item_page(run, item.file, item.file_sha256, item.pointer)
        except BadInputError, RefusedError:  # malformed fetch outputs: check reports them
            page = None
        if page is not None:
            pages.append(ItemPage(evidence=item.id, page=page))
    return sorted(pages, key=lambda p: int(p.evidence[1:]))


def text_facts(board: Board, run: RunDir) -> TextFacts:
    """The text comparisons of a claims run as the verdict reads them (`TextFacts`): every
    latest `irr.textmatch/1` output's clusters and compared pages, the outputs that cannot be
    read as recorded, and the page each active `computed` or `read` item counts. Empty for a
    media board. Reads files, writes nothing; a ledger that cannot be read is one error (the
    comparisons are then unknown)."""
    if board.mode != "claims":
        return TextFacts()
    try:
        latest = latest_records(run)
    except BadInputError, RefusedError:
        return TextFacts(
            errors=[TextmatchError(file=".irr/outputs.jsonl", reason="the ledger cannot be read")],
            item_pages=_item_pages(board, run),
        )
    clusters: list[TextCluster] = []
    contradicting: list[TextCluster] = []
    comparisons: list[TextComparison] = []
    errors: list[TextmatchError] = []
    for record in sorted(latest.values(), key=lambda r: r.path):
        if record.schema_ != SCHEMA:
            continue
        found = _comparison(board, run, record)
        if isinstance(found, TextmatchError):
            errors.append(found)
            continue
        clusters.extend(found[0])
        contradicting.extend(found[1])
        comparisons.append(found[2])
    return TextFacts(
        clusters=clusters,
        contradicting=contradicting,
        comparisons=comparisons,
        item_pages=_item_pages(board, run),
        errors=errors,
    )
