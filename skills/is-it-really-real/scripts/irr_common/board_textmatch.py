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
  the input text, the pages of a listed site or of a site a recorded merge joins to one (or
  joins another domain of the site's publisher to one, M10-01), and
  the pages whose origin no longer derives; a pair touching a page that pairs with the input
  text (the input's own page, a repost, a debunk quoting it) counts only when the two texts
  still match outside the input (the texts are read again, as recorded); each part of two
  pages or more (11.5, decided by the maintainer on 2026-12-21: two denials that each quote
  the input, or that a listed site republished, are not joined by that);
- the page texts it compared, by path and sha256.

An output that cannot be read so is an error: what it merged is unknown. Separately, for every
active `computed` or `read` item it finds the page the item counts: the fetched `.txt` it
quotes, or the visible text of the `irr.fetch/1` item its pointer is inside (the page of a
ClaimReview, M9-07); an item whose fetch item lists no visible text is listed apart
(`TextFacts.textless`). The rules that use these facts are in `board_rules_claims`; nothing here
decides a status. Media boards get no text facts: media mode ignores `irr.textmatch/1`.
"""

import re

from pydantic import ValidationError

from irr_common.board_evidence import required_origin
from irr_common.board_model import Board
from irr_common.board_rules import canonical_origins
from irr_common.board_rules_claims import with_all_publishers
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import InputRef, parse_any_envelope
from irr_common.hashing import sha256_bytes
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
    TextlessItem,
    TextmatchError,
    TextmatchResult,
)
from irr_common.textnorm import MAX_TEXT_BYTES
from irr_common.textshingles import holds, match_outside, text_shingles

__all__ = ["paired_origins", "text_facts"]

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


def _read_text(run: RunDir, rel: str, sha256: str | None) -> str | None:
    """The UTF-8 text at run-relative `rel` with bytes `sha256`, or None (missing, reached
    through a link, outside the run, changed, too large, not UTF-8)."""
    if sha256 is None:
        return None
    try:
        path = run.resolve_inside(rel)
    except BadInputError, RefusedError:  # PathOutsideRunError included
        return None
    if run.relative(path) != rel or not path.is_file() or path.stat().st_size > MAX_TEXT_BYTES:
        return None
    data = path.read_bytes()
    if sha256_bytes(data) != sha256:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _pairs_outside_input(
    run: RunDir, result: TextmatchResult, pairs: list[tuple[str, str]], listed: dict[str, str]
) -> list[tuple[str, str]] | None:
    """The pairs that join contradicting items (11.5, decided by the maintainer on 2026-12-21):
    no pair with the input text, and a pair touching a page that holds the input text only when
    the two texts still match outside it (`textshingles.match_outside`), so a quote or a repost
    of the input joins no two denials while two copies of one debunk that quotes it stay one.
    A page holds the input when it pairs with it, or when it has at least the near-identical
    share of the input's own shingles (`textshingles.holds`): this finds the pages holding an
    input under 40 words too, which `textmatch.py` does not compare. Every text in a pair is
    read again as recorded; None when one cannot be (`listed`: the comparison's inputs, path to
    sha256)."""
    plain = [(a, b) for a, b in pairs if INPUT_ID not in (a, b)]
    if not plain:
        return plain
    files = {text.id: text.file for text in result.texts}
    needed = sorted({t for pair in plain for t in pair})
    sets: dict[str, frozenset[int]] = {}
    for tid in [INPUT_ID, *needed]:
        text = _read_text(run, files[tid], listed.get(files[tid]))
        if text is None:
            return None
        sets[tid] = text_shingles(text)
    paired = {b if a == INPUT_ID else a for a, b in pairs if INPUT_ID in (a, b)}
    holders = paired | {tid for tid in needed if holds(sets[tid], sets[INPUT_ID])}
    return [
        (a, b)
        for a, b in plain
        if (a not in holders and b not in holders)
        or match_outside(sets[a], sets[b], sets[INPUT_ID])
    ]


def _listed_roots(canon: dict[str, str]) -> frozenset[str]:
    """The canonical origins of the sets of `canon` that hold a listed site's key or a `network:`
    key."""
    return frozenset(
        root
        for origin, root in canon.items()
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
    # The board's own merges (redirects and declared ones) and the publishers' (M10-01): where
    # one domain of a publisher is joined to a listed site, a page of its other one is left out.
    canon = canonical_origins(with_all_publishers(board))
    listed_roots = _listed_roots(canon)
    pairs = [(pair.a, pair.b) for pair in result.pairs]
    left_out = {
        tid
        for tid, keys in origins.items()
        if not keys  # no derivable origin: no item counts it, and it could be anything
        or len(keys) > 1  # [domain:, network:]: a listed site's page
        or any(canon.get(key, key) in listed_roots for key in keys)  # merged with one
    }
    left_out.add(INPUT_ID)
    outside = _pairs_outside_input(run, result, pairs, listed)
    if outside is None:
        return TextmatchError(
            file=record.path, reason="a text it compared with the input cannot be read as recorded"
        )
    contradicting = [
        TextCluster(
            file=record.path,
            sha256=record.sha256,
            pointer=f"/result/clusters/{number}",
            origins=sorted({o for tid in part for o in origins.get(tid, [])}),
            input=False,
        )
        for number, cluster in enumerate(result.clusters)
        for part in _parts(cluster, outside, left_out)
    ]
    compared = TextComparison(
        file=record.path, pages=sorted(pages.values(), key=lambda p: (p.path, p.sha256))
    )
    return clusters, contradicting, compared


def _fetch_item_page(
    run: RunDir, file: str, sha256: str, pointer: str | None
) -> PageRef | str | None:
    """The visible text of the `irr.fetch/1` item a pointer of a recorded fetch output lies
    in (`/result/items/<i>` or below); the item's address when it lists no visible text or an
    empty one (`fetch.py` writes 0 bytes for a page that shows nothing, such as one drawn by a
    script: it cannot be compared, M9-07); None for no such item."""
    found = _FETCH_ITEM_RE.match(pointer or "")
    if found is None:
        return None
    for record, result in recorded_fetch_results(run):
        if record.path != file or record.sha256 != sha256:
            continue
        index = int(found.group(1))
        if index >= len(result.items):
            return None
        item = result.items[index]
        if item.text is None or item.text.bytes == 0:
            return item.final_url or item.requested_url
        return PageRef(path=item.text.path, sha256=item.text.sha256)
    return None


def _item_pages(board: Board, run: RunDir) -> tuple[list[ItemPage], list[TextlessItem]]:
    """The page each active `computed` or `read` item counts, and the items that count a page
    without a visible text (`_fetch_item_page`), by evidence number."""
    pages: list[ItemPage] = []
    textless: list[TextlessItem] = []
    for item in board.evidence:
        if item.withdrawn is not None or item.kind not in ("computed", "read"):
            continue
        page: PageRef | str | None = None
        try:
            if item.file.casefold().endswith(".txt"):
                if fetched_file(run, item.file, item.file_sha256) is not None:
                    page = PageRef(path=item.file, sha256=item.file_sha256)
            elif item.cited_schema == FETCH_SCHEMA:
                page = _fetch_item_page(run, item.file, item.file_sha256, item.pointer)
        except BadInputError, RefusedError:  # malformed fetch outputs: check reports them
            page = None
        if isinstance(page, str):
            textless.append(TextlessItem(evidence=item.id, url=page))
        elif page is not None:
            pages.append(ItemPage(evidence=item.id, page=page))
    return (
        sorted(pages, key=lambda p: int(p.evidence[1:])),
        sorted(textless, key=lambda t: int(t.evidence[1:])),
    )


def paired_origins(
    board: Board, run: RunDir, texts: TextFacts
) -> tuple[dict[str, frozenset[str]], list[InputRef]]:
    """For each item of `texts.item_pages`, the origins of the pages that a latest text comparison
    pairs with the item's own page (the input's origin for the input text), and the comparisons
    read (M10-05, for the report). A cluster joins pages through others too; a pair says that
    these two texts are near-identical, not which copied the other. An output that cannot be read
    as recorded gives nothing: `check` reports it."""
    found: dict[str, set[str]] = {}
    read: list[InputRef] = []
    given = board.input.origin if board.input is not None else None
    for record in sorted(latest_records(run).values(), key=lambda r: r.path):
        if record.schema_ != SCHEMA or (data := recorded_bytes(run, record)) is None:
            continue
        try:
            doc = parse_any_envelope(data, record.path)
            result = TextmatchResult.model_validate(doc["result"])
            inputs = [InputRef.model_validate(item) for item in doc["inputs"]]
        except BadInputError, ValidationError:
            continue
        read.append(InputRef(path=record.path, sha256=record.sha256))
        hashes = {ref.path: ref.sha256 for ref in inputs}
        pages = {
            text.id: PageRef(path=text.file, sha256=hashes[text.file])
            for text in result.texts
            if text.id != INPUT_ID and text.file in hashes
        }
        origins = {tid: _page_origins(run, page) for tid, page in pages.items()}
        origins[INPUT_ID] = [given] if given is not None else []
        for item in texts.item_pages:
            own = {tid for tid, page in pages.items() if page == item.page}
            for pair in result.pairs:
                for a, b in ((pair.a, pair.b), (pair.b, pair.a)):
                    if a in own:
                        found.setdefault(item.evidence, set()).update(origins.get(b, []))
    return {eid: frozenset(others) for eid, others in found.items()}, read


def text_facts(board: Board, run: RunDir) -> TextFacts:
    """The text comparisons of a claims run as the verdict reads them (`TextFacts`): every
    latest `irr.textmatch/1` output's clusters and compared pages, the outputs that cannot be
    read as recorded, and the page each active `computed` or `read` item counts. Empty for a
    media board. Reads files, writes nothing; a ledger that cannot be read is one error (the
    comparisons are then unknown)."""
    if board.mode != "claims":
        return TextFacts()
    item_pages, textless = _item_pages(board, run)
    try:
        latest = latest_records(run)
    except BadInputError, RefusedError:
        return TextFacts(
            errors=[TextmatchError(file=".irr/outputs.jsonl", reason="the ledger cannot be read")],
            item_pages=item_pages,
            textless=textless,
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
        item_pages=item_pages,
        textless=textless,
        errors=errors,
    )
