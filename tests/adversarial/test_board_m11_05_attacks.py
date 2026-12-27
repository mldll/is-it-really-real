"""Adversarial tests for task M11-05 (EVIDENCE-RULES 11.2, 11.3 and 11.6; ADR-0039 section 5): the
refusal of a claim over a private statement, and the reason an undecided claim is given.

The evidence-auditor's attacks: get two overlapping spans onto a board, have two separate ones
refused, or read a word of the statement in a refusal; get an `UNVERIFIED` claim without a reason,
a decided one with a reason, or a reason that the board does not bear out. A passing test is an
attack that held; a failing test is a hole. Each docstring names the rule it attacks. No test
opens a connection.
"""

import math
import random
import re
import unicodedata
from pathlib import Path
from typing import Any

import board as board_cli
import pytest
from irr_common.board_evidence import check_private_overlap
from irr_common.board_model import Board, GateTag, add_not_checked
from irr_common.board_rules import RunFacts, TimelineError, derive_verdict
from irr_common.board_rules_claims import ClaimsCounts, Undecided, claims_counts
from irr_common.board_store import load_board, save_board
from irr_common.origin import domain_origin, network_origin
from irr_common.report_render import page_link
from irr_common.rundir import RunDir
from irr_common.textmatch_model import (
    ItemPage,
    PageRef,
    TextCluster,
    TextComparison,
    TextFacts,
    TextlessItem,
    TextmatchError,
)
from irr_common.textnorm import normalize_text, quote_in_bytes, spans_overlap
from irr_common.untrusted import strip_invisible

from tests.test_board_claims import (
    cli,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    init_argv,
    ok,
    refused,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    run_of,
    snapshot,
    text_file,
)

Capsys = pytest.CaptureFixture[str]

# --- 11.2 and 11.3: overlapping spans ---------------------------------------------------------

ALPHABET = (
    *("a", "b", "A", "aa", "ab", " ", "  ", "\n", ".", ",", "-", "\u2014", "'", "\u2019", "1"),
    *("\u2026", "\u00bd", "\u00b2", "\u00df", "\ufb01", "\u00e9", "e\u0301", "\u0130", "\uff21"),
    *("\u00a0", "\u0345", "\u0627", "\u3164", "\uac00"),
)


def places(haystack: str, needle: str) -> list[set[int]]:
    """Every whole-word occurrence of `needle`, as the characters it covers: 11.2 read literally."""

    def joins(ch: str) -> bool:
        return (
            ch.isalnum() or unicodedata.category(ch)[0] == "M" or unicodedata.category(ch) == "Cf"
        )

    found = []
    for at in range(len(haystack) - len(needle) + 1) if needle else ():
        end = at + len(needle)
        cut_before = at > 0 and joins(needle[0]) and joins(haystack[at - 1])
        cut_after = end < len(haystack) and joins(needle[-1]) and joins(haystack[end])
        if haystack[at:end] == needle and not cut_before and not cut_after:
            found.append(set(range(at, end)))
    return found


def test_spans_overlap_is_the_rule_read_literally() -> None:
    """11.2 ("some occurrence of one shares a character with some occurrence of the other"): on
    random texts, with repeated and self-overlapping words and characters that normalisation
    changes, the answer is that of comparing every pair of places, in both orders."""
    rng = random.Random(1105)
    outcomes = {True: 0, False: 0}
    for _ in range(12000):
        letters = ALPHABET[: rng.randint(4, len(ALPHABET))]
        text = strip_invisible("".join(rng.choices(letters, k=rng.randint(3, 18))), multiline=True)
        starts = [rng.randrange(len(text) + 1) for _ in range(2)]
        a, b = (text[at : at + rng.randint(1, 9)] for at in starts)
        first, second = (places(normalize_text(text), normalize_text(s)) for s in (a, b))
        assert quote_in_bytes(text.encode(), "text.txt", a) == bool(first)
        expected = any(p & q for p in first for q in second)
        assert spans_overlap(text, a, b) is expected, (text, a, b)
        assert spans_overlap(text, b, a) is expected, (text, a, b)
        if first and second:
            outcomes[expected] += 1
    assert min(outcomes.values()) > 500


# "over and over and over" holds "over and over" twice, each sharing a word with the other.
STATEMENT = "Neighbour Quillon\u2019s \u201csecret\u201d \ufb01ling \u2014 over and over and over"
TEXT = (
    f"Wardens closed both bridges. {STATEMENT}. Crews left the harbour, then came back. "
    "Nobody was hurt; the filing cabinet of the town hall stayed dry.\n"
)


@pytest.fixture
def run(tmp_path: Path, capsys: Capsys) -> RunDir:
    source = str(text_file(tmp_path, "\ufeff" + TEXT.replace("Quillon", "Quil\u200blon")))
    return run_of(ok(init_argv(tmp_path, "--mode", "claims", "--text", source), capsys))


def claim_argv(run: RunDir, span: str, *extra: str) -> list[str]:
    argv = ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "It happened."]
    return [*argv, "--span", span, *extra]


def skip_argv(run: RunDir, span: str, reason: str = "private") -> list[str]:
    return ["skip", "add", "--run", str(run.path), "--span", span, "--reason", reason]


def assert_silent(message: str) -> None:
    """No word of the statement, as the text or the normalised form writes it."""
    said = set(re.findall(r"\w+", normalize_text(message)))
    assert not said & (set(re.findall(r"\w+", normalize_text(STATEMENT))) - {"and", "over", "s"})
    assert "over and over" not in normalize_text(message)


@pytest.mark.parametrize(
    "span",
    [
        'NEIGHBOUR QUILLON\'S "SECRET" FILING - OVER',  # other quotes, dashes, case, no ligature
        "\uff2e\uff45\uff49\uff47\uff48\uff42\uff4f\uff55\uff52 Quillon's",  # full-width letters
        "Neighbour\u00a0\n Quillon's",
        "over and over",
        "over. Crews left",
        "both bridges. Neighbour",
        TEXT.strip(),
    ],
)
@pytest.mark.parametrize("claim_first", [False, True])
def test_no_spelling_of_the_span_brings_the_statement_onto_the_board(
    run: RunDir, capsys: Capsys, span: str, claim_first: bool
) -> None:
    """11.2 and 11.3 ("both found as above"): the span is compared as a quote is, whatever its
    quotes, dashes, case, width or spaces; the refusal names an ID, repeats nothing and writes
    nothing, in either order."""
    first, then = claim_argv(run, span), skip_argv(run, STATEMENT)
    if not claim_first:
        first, then = then, first
    ok(first, capsys)
    before = snapshot(run.path)
    err = refused(then, capsys)
    assert ("C1" if claim_first else "N1") in err
    assert_silent(err)
    assert snapshot(run.path) == before


@pytest.mark.parametrize(
    "span", ["Wardens closed both bridges.", ". Crews left the harbour", "the filing cabinet"]
)
def test_words_beside_or_like_the_statement_can_be_claimed(
    run: RunDir, capsys: Capsys, span: str
) -> None:
    """11.2 ("spans that only stand side by side do not"): neighbours, and a sentence that shares a
    word with the statement but no place, pass."""
    ok(skip_argv(run, STATEMENT), capsys)
    ok(claim_argv(run, span), capsys)
    ok(skip_argv(run, "Nobody was hurt"), capsys)


@pytest.mark.parametrize("extra", [("--value", "{Quillon"), ("--value", "[]")])
def test_a_second_fault_of_the_command_does_not_bring_the_words_back(
    run: RunDir, capsys: Capsys, extra: tuple[str, ...]
) -> None:
    """11.2 ("repeats none of its words"): the overlap is refused before anything else that the
    command got wrong is quoted."""
    ok(skip_argv(run, STATEMENT), capsys)
    err = refused(claim_argv(run, STATEMENT, *extra), capsys)
    assert "N1" in err
    assert_silent(err)


def test_a_private_entry_added_meanwhile_is_not_overtaken(
    run: RunDir, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """11.2: a `skip add` of another process between the check and the write of a `claim add` does
    not leave both on the board; the board's revision has moved, so the claim is not saved."""
    check = check_private_overlap

    def overtaken(board: Board, run: RunDir, span: str, **kw: Any) -> None:
        check(board, run, span, **kw)
        save_board(
            run, add_not_checked(board, STATEMENT, "private")[0], expected_revision=board.revision
        )

    monkeypatch.setattr(board_cli, "check_private_overlap", overtaken)
    code, _, _ = cli(claim_argv(run, STATEMENT), capsys)
    assert code != 0
    stored = load_board(run)
    assert (len(stored.claims), len(stored.not_checked)) == (0, 1)


# --- 11.6: the reason of an undecided claim ----------------------------------------------------

Case = tuple[Board, dict[str, frozenset[GateTag]], RunFacts]
QUOTED, RATED, OFFICE = GateTag.SOURCE_QUOTED, GateTag.FACTCHECK_RATED, GateTag.OFFICE_RECORD
OFFICES = ("domain:ssb.no", "domain:europa.eu")
SITES = (*OFFICES, "domain:a.org", "domain:b.org", "domain:c.org", "domain:ap.org",
         "domain:apnews.com", "domain:pravda-fr.com")  # fmt: skip
TAGS = ((QUOTED,), (QUOTED,), (QUOTED,), (RATED,), (QUOTED, RATED), (), (GateTag.CONTEXT_CONTRA,))
PAGES = [PageRef(path=f"pages/{n}.txt", sha256=f"{n:064x}") for n in range(4)]


def random_texts(rng: random.Random, ids: list[str]) -> TextFacts:
    clusters, parts = [], []
    for n in range(rng.choice((0, 0, 1, 2))):
        origins = sorted(rng.sample(SITES, rng.randint(1, 3)))
        made = {"file": "textmatch/t.json", "sha256": "a" * 64, "pointer": f"/result/clusters/{n}"}
        clusters.append(TextCluster(**made, origins=origins, input=rng.random() < 0.3))
        if kept := [o for o in origins if network_origin(o) is None]:
            parts.append(TextCluster(**made, origins=kept, input=False))
    held = [PAGES] if rng.random() < 0.5 else []
    held += [rng.sample(PAGES, 3) for _ in range(rng.randint(0, 2))]
    return TextFacts(
        clusters=clusters,
        contradicting=parts,
        comparisons=[
            TextComparison(file=f"textmatch/{n}.json", pages=p) for n, p in enumerate(held)
        ],
        item_pages=[
            ItemPage(evidence=e, page=rng.choice(PAGES)) for e in ids if rng.random() < 0.3
        ],
        textless=[
            TextlessItem(evidence=e, url="https://a.org/x") for e in ids if rng.random() < 0.03
        ],
        errors=[TextmatchError(file="textmatch/z.json", reason="r")] if rng.random() < 0.05 else [],
    )


def random_case(rng: random.Random) -> Case:
    """A random claims board: weak and withdrawn items, tags that count and tags that do not,
    offices, listed sites, one publisher's two domains, merges, ratings and text comparisons."""
    kinds = {f"C{n}": rng.choice(("number", "event")) for n in range(1, rng.randint(2, 4))}
    evidence: list[dict[str, Any]] = []
    tags: dict[str, frozenset[GateTag]] = {}
    ratings = []
    for n in range(1, rng.randint(1, 11)):
        eid, origin, target = f"E{n}", rng.choice(SITES), rng.choice(sorted(kinds))
        item: dict[str, Any] = {
            "id": eid, "target": target, "kind": "computed", "origin": origin, "why": "w",
            "direction": rng.choice(("supports", "supports", "supports", "contradicts")),
            "strength": rng.choice((1.0, 1.4, 1.5, 3.0, 5.0, 10.0, 12.5, 20.0)),
            "file": f"test/{n}.json", "file_sha256": f"{n:064x}", "family": "test",
            "cited_schema": rng.choice(("irr.test/1", "irr.fetch/1")),
        }  # fmt: skip
        if rng.random() < 0.08:
            item["withdrawn"] = {"why": "w", "at": "2026-03-04T05:06:07Z"}
        evidence.append(item)
        given = rng.choice(TAGS)
        if origin in OFFICES and kinds[target] == "number" and rng.random() < 0.7:
            given = (QUOTED, OFFICE)
        tags[eid] = frozenset(given)
        if RATED in given and rng.random() < 0.8:
            ratings.append((eid, rng.choice(("false_context", "altered", "true", "mixed"))))
    merges = []
    if rng.random() < 0.3:
        into, from_ = rng.sample(SITES, 2)
        merges = [{"into": into, "from": from_, "file": "test/1.json", "file_sha256": f"{1:064x}",
                   "pointer": "/result", "why": "w"}]  # fmt: skip
    checked: dict[str, Any] = {"text": {"path": "input/text.txt", "sha256": "0" * 64}}
    if rng.random() < 0.6:
        url = f"https://{rng.choice(SITES).removeprefix('domain:')}/a"
        checked |= {"url": url, "origin": domain_origin(url)}
    board = Board.model_validate(
        {"mode": "claims", "run_id": "20260304T050607Z-c500f9e5", "revision": 1, "input": checked,
         "claims": [{"id": c, "kind": k, "text": "t", "span": "the river flooded the old town"}
                    for c, k in kinds.items()],
         "evidence": evidence, "merges": merges}
    )  # fmt: skip
    texts = random_texts(rng, list(tags))
    broken = [TimelineError(file="fetch/x.json", reason="r")] if rng.random() < 0.03 else []
    return (
        board,
        tags,
        RunFacts(texts=texts, rating_classes=tuple(ratings), timeline_errors=tuple(broken)),
    )


def supported_without_its_denials(case: Case, counts: ClaimsCounts, claim: str) -> bool:
    """Whether the verdict itself supports `claim` once the gate items against it are gone."""
    board, tags, facts = case
    listed = {u.item.id for u in counts.uncounted if u.reason == "network"}
    rest = [
        e for e in board.evidence
        if e.target != claim or e.direction == "supports" or e.strength < 1.5
        or e.withdrawn is not None or e.id in listed
    ]  # fmt: skip
    if len(rest) == len(board.evidence):
        return False
    found = derive_verdict(board.model_copy(update={"evidence": rest}), tags, frozenset(), facts)
    return found.claims[claim] == "SUPPORTED"


def expected_reason(
    case: Case, counts: ClaimsCounts, claim: str, unread: frozenset[str]
) -> Undecided:
    """Unknown tags first (step 0), then the first condition of 11.6 that fails, from the scores
    and origins `rank` shows."""
    if case[2].timeline_errors or any(
        e.id in unread for e in case[0].evidence if e.target == claim
    ):
        return Undecided("unknown_tags", "supports")
    if supported_without_its_denials(case, counts, claim):
        return Undecided("against", "supports")
    for_ = len(counts.origins[(claim, "supports")])
    against = len(counts.origins[(claim, "contradicts")])
    office = claim in counts.office_open
    if not for_ and not against and not office:
        return Undecided("no_source", "supports")
    score = counts.scores[claim].score
    if (for_ or office) and (not against or score >= -1e-9):
        if score < math.log(10) - 1e-9:
            return Undecided("weight", "supports")
        one = for_ < 2 and not office
        return Undecided("one_source" if one else "no_comparison", "supports")
    if score > -math.log(10) + 1e-9:
        return Undecided("weight", "contradicts")
    one = against < 2 and claim not in counts.rated
    return Undecided("one_source" if one else "no_comparison", "contradicts")


@pytest.mark.parametrize("seed", range(4))
def test_every_undecided_claim_has_one_true_reason(seed: int) -> None:
    """11.6 and M11-05 ("which condition failed"): on random boards a claim has a reason exactly
    when the verdict leaves it `UNVERIFIED`, the reason is the first condition that fails by the
    scores and origins shown, "against" is said only where the verdict supports the claim without
    the items against it, and the order of the items changes none."""
    rng = random.Random(seed)
    seen: dict[tuple[str, str], int] = {}
    for _ in range(700):
        case = random_case(rng)
        board, tags, facts = case
        unread: frozenset[str] = frozenset()
        if tags and rng.random() < 0.15:  # a predicate error: the item's tags are unknown
            unread = frozenset({rng.choice(sorted(tags))})
            tags.update(dict.fromkeys(unread, frozenset()))
        found = derive_verdict(board, tags, unread, facts)
        counts = claims_counts(board, tags, facts, unread)
        assert found.scores == {k: s.score for k, s in counts.scores.items()}
        assert set(counts.undecided) == {c for c, s in found.claims.items() if s == "UNVERIFIED"}
        for claim, why in counts.undecided.items():
            assert why == expected_reason(case, counts, claim, unread), (board, claim)
            if why.reason == "unknown_tags":
                assert (found.verdict, found.confidence) == ("UNVERIFIED", "none")
            seen[(why.reason, why.direction)] = seen.get((why.reason, why.direction), 0) + 1
        mixed = rng.sample(board.evidence, len(board.evidence))
        again = claims_counts(board.model_copy(update={"evidence": mixed}), tags, facts, unread)
        assert again.undecided == counts.undecided
    assert len(seen) == 9  # every reason in every direction it can have


# --- the page address of an evidence row -------------------------------------------------------


@pytest.mark.parametrize(
    "tail",
    [
        "&#47;_www.evil.example.net",
        "[x]_www.evil.example.net/p",
        "*_WWW.evil.example.net",
        "it's_www.evil.example.net",
        "a|_www.evil.example.net",
        "o'brien@evil.example.net",
    ],
    ids=["entity", "brackets", "star", "apostrophe", "pipe", "mail"],
)
def test_an_address_shown_as_text_holds_no_bare_link(tail: str) -> None:
    """M11-05, criterion 1 (an address with Markdown is "shown as escaped, cut text and never as a
    link"). GitHub links a bare `www.` after `_` (GFM 6.9, "any of the delimiting characters `*`,
    `_`, `~`, and `(`"), and `escape` takes `_` for a part of the word, so it leaves that `www.`
    alone: the text links to a site that is not the page's."""
    shown = page_link(f"https://a.org/{tail}")
    assert not shown.startswith("<")
    assert not re.search(r"(?i)(?<![a-z0-9])www\.", shown), shown
    assert "@" not in re.sub(r"`@+`", "", shown), shown  # GitHub links a mail address too
