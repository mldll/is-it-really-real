"""Adversarial tests for task M3-13: the provenance rule fixes of ADR-0018 (EVIDENCE-RULES
sections 5 and 7; `irr_common/gates/fetch.py`, `irr_common/gates/firstseen.py`, `firstseen.py`).

The decisions under attack: (1) items citing `irr.fetch/1` count in the `irr.match/1` group, and
an image item of a candidate whose own page was fetched in the same output takes that page's
origin; (2) `/result/earliest` gives no `ORIGIN_TRACED` when the record shows a later edit;
(3) no earliest copy when copies that differ tie for it, while one copy listed twice keeps its
lowest ID; (4) no `LOCAL_EDIT` while a near-duplicate candidate is `unavailable`.

Each docstring names the rule under attack. A strict `xfail` is an attack the rules as written
allow but that defeats the stated purpose of an ADR-0018 decision; its reason names it as an
`[ARCH]` question for the maintainer. Every other test is an attack that failed ("Holds.").

Known and not re-reported: B-096, B-098, B-099, the `EARLIER_COPY` part of B-100, and an image
file cited directly (`pages/images/...`) keeping the image host's origin and kind label
(ADR-0018 consequences, decided in M4-00).

Fetch outputs are recorded as `fetch.py` writes them (with the installed statement-rules hash),
match records are written by `match.py` and firstseen records by `firstseen.py` against an
`httpx.MockTransport` archive, except in the predicate-level tests, which record
`irr.firstseen/1` results directly (`tests/gate_records.py`). No ledger line is forged.
"""

import json
import math
import random
from pathlib import Path
from typing import Any

import firstseen
import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import GateTag
from irr_common.board_rules import score_targets
from irr_common.board_store import load_board
from irr_common.firstseen_model import EARLIEST_CLASSES, FirstseenResult, TimelineCandidate
from irr_common.gates import firstseen as gate
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import (
    CROP_SITE,
    FakeArchive,
    cdn,
    image_item,
    page_item,
    ref,
    run_firstseen,
    run_match,
)
from tests.adversarial.test_board_m3_06_attacks import (
    AI_B,
    CREDIT,
    CREDIT_A,
    EDIT_SITE,
    NEAR_SITE,
    SITE_A,
    SITE_B,
    FlakyArchive,
    add,
    at,
    candidate,
    fetch_output,
    make_run,
    record,
    support_context,
    tags_at,
    timeline,
    verdict,
)
from tests.fixtures.make_fixtures import MediaFixtures
from tests.gate_records import RUN_ID, evaluate
from tests.gate_records import make_run as make_gate_run

C = GateTag
T2015, T2019 = "2015-01-01T00:00:00Z", "2019-01-01T00:00:00Z"
AI = {"rule": "ai-generated", "excerpt": {"text": "Made with an AI tool", "untrusted": True}}


@pytest.fixture(scope="module")
def gate_run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_gate_run(tmp_path_factory.mktemp("m313") / RUN_ID)


def credited_copy(media: MediaFixtures) -> tuple[str, Path, str, list[Any]]:
    """a.jpg, a recompressed copy on site A whose page names a photographer (candidate K1)."""
    return ("a.jpg", media.recompressed, SITE_A,
            [page_item(ref(1), SITE_A, attributions=[CREDIT_A])])  # fmt: skip


# --- [ARCH] questions (strict xfail) ------------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-138: "
    "ADR-0018 decision 4 applies 'a failed lookup is not no capture' to LOCAL_EDIT "
    "only: ORIGIN_TRACED is still given while a copy whose date would withhold it is "
    "unavailable (an edited variant: the later-edit guard of decision 2 reads only dated edited "
    "candidates; a whole copy: it may be the earliest copy, here one labelled as AI), so a CDX "
    "outage, a rate limit or an --offline cache miss on that one URL releases AUTHENTIC; "
    "option: no ORIGIN_TRACED while an edited or a whole-copy candidate is unavailable",
)
@pytest.mark.parametrize("hidden", ["edited", "ai-labelled"])
def test_origin_traced_waits_for_every_lookup_that_could_withhold_it(
    tmp_path: Path, media: MediaFixtures, hidden: str
) -> None:
    """ORIGIN_TRACED row (section 7), ADR-0018 decisions 2 and 4 together. The archive holds the
    credited copy a.jpg from 2019 and either the edited variant e.jpg from 2011 (the record then
    shows a later edit: no ORIGIN_TRACED) or the AI-labelled copy b.jpg from 2015 (the earliest
    copy: ORIGIN_AI). When the lookup of that one image fails, the record holds only a.jpg's
    date, a.jpg is the earliest copy, and citing it for H:authentic gives AUTHENTIC."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    answered: frozenset[GateTag]
    if hidden == "edited":
        other: tuple[str, Path, str, list[Any]] = ("e.jpg", media.edited, EDIT_SITE, [])
        times = {"a.jpg": "20190501120000", "e.jpg": "20110101000000"}
        name, answered = "e.jpg", frozenset()
    else:
        other = ("b.jpg", media.resized, SITE_B,
                 [page_item(ref(2), SITE_B, ai_statements=[AI_B])])  # fmt: skip
        times = {"a.jpg": "20190501120000", "b.jpg": "20150101000000"}
        name, answered = "b.jpg", frozenset({C.ORIGIN_AI})
    archive = FakeArchive()
    match_rel, rel, _ = timeline(run, [credited_copy(media), other], archive, times)
    assert tags_at(run, rel, "/result/earliest", "H:authentic") == answered  # every lookup ran
    flaky = FlakyArchive(captures=archive.captures)
    flaky.down = frozenset({cdn(name)})
    rel, doc = run_firstseen(run, match_rel, flaky, out="timeline/flaky.json")
    statuses = {c["image_url"]: c["archive_status"] for c in doc["result"]["candidates"]}
    assert statuses[cdn(name)] == "unavailable"
    assert doc["result"]["wayback"] == "availability_only"
    assert tags_at(run, rel, "/result/earliest", "H:authentic") == {C.ORIGIN_TRACED}
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1")
    assert verdict(run).verdict != "AUTHENTIC"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-138: "
    "ADR-0018 decision 2 withholds ORIGIN_TRACED when the record shows a later "
    "edit but reuses the LOCAL_EDIT test 'no NEAR_DUP candidate archived earlier': a "
    "near_duplicate (edits undetectable) or a crop that does not cover the subject, copies "
    "that ADR-0016 section 2 says cannot speak for the whole subject, archived before the "
    "edited variant switch the guard off, so ORIGIN_TRACED and AUTHENTIC come from an earliest "
    "copy archived 8 years after the edit; what rightly withholds LOCAL_EDIT releases "
    "ORIGIN_TRACED; option: no ORIGIN_TRACED when an edited candidate was archived no later "
    "than the earliest copy",
)
@pytest.mark.parametrize("early", ["near_duplicate", "partial-crop"])
def test_a_copy_that_cannot_be_the_earliest_does_not_switch_off_the_later_edit_guard(
    tmp_path: Path, media: MediaFixtures, early: str
) -> None:
    """ORIGIN_TRACED row (section 7), ADR-0018 decision 2, ADR-0016 section 2. The record holds
    the edited variant e.jpg (2011), the credited earliest copy a.jpg (2019), and one more
    copy archived in 2010 that cannot be the earliest copy: a near_duplicate n.jpg, or a crop
    c.jpg that does not cover the subject (it may lack the edited region). Adding that one
    candidate turns a record that shows a later edit into one that gives ORIGIN_TRACED, and
    AUTHENTIC."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    if early == "near_duplicate":
        extra: tuple[str, Path, str, list[Any]] = ("n.jpg", media.stretched_blur, NEAR_SITE, [])
    else:
        extra = ("c.jpg", media.crop_rotated, CROP_SITE, [])
    copies = [credited_copy(media), ("e.jpg", media.edited, EDIT_SITE, []), extra]
    times = {"a.jpg": "20190501120000", "e.jpg": "20110101000000", extra[0]: "20100101000000"}
    _, rel, doc = timeline(run, copies, FakeArchive(), times)
    row = doc["result"]["candidates"][int(at(doc, extra[0]).rsplit("/", 1)[1])]
    if early == "near_duplicate":
        assert row["class"] == "near_duplicate"
    else:
        assert (row["class"], row["covers_subject"]) == ("crop", False)
    assert doc["result"]["earliest"]["image_url"] == cdn("a.jpg")  # archived after the edit
    assert C.LOCAL_EDIT not in tags_at(run, rel, at(doc, "e.jpg"), "H:manipulated")
    assert tags_at(run, rel, "/result/earliest", "H:authentic") == {C.ORIGIN_TRACED}
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1")
    assert verdict(run).verdict != "AUTHENTIC"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-138: "
    "ADR-0018 decision 3 treats copies archived in the same second as of unknown "
    "order (no earliest copy), but the LOCAL_EDIT row needs a strictly earlier archived_at to "
    "withhold the tag: an edited variant archived in the same second as the only unedited "
    "copy (both shown side by side on a fact-check page, say) gives LOCAL_EDIT and "
    "MANIPULATED, the board settling the tie against the subject; option: a NEAR_DUP copy "
    "archived no later than the edited variant withholds LOCAL_EDIT (the decision 2 guard "
    "already counts the tie as a later edit and withholds ORIGIN_TRACED)",
)
def test_an_edited_variant_tied_with_a_copy_gives_no_local_edit(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """LOCAL_EDIT row (section 7), 8.1 step 3, ADR-0018 decision 3. The credited copy a.jpg and
    the edited variant e.jpg were archived in the same second; nothing in the record says which
    came first. The earliest-copy guard reads the tie as a later edit (no ORIGIN_TRACED), and
    the edited candidate cited for H:manipulated gives LOCAL_EDIT and MANIPULATED."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    copies = [credited_copy(media), ("e.jpg", media.edited, EDIT_SITE, [])]
    same = "20190501120000"
    _, rel, doc = timeline(run, copies, FakeArchive(), {"a.jpg": same, "e.jpg": same})
    assert doc["result"]["earliest"]["image_url"] == cdn("a.jpg")
    assert tags_at(run, rel, "/result/earliest", "H:authentic") == frozenset()
    assert C.LOCAL_EDIT in tags_at(run, rel, at(doc, "e.jpg"), "H:manipulated")
    add(run, target="H:manipulated", file=rel, pointer=at(doc, "e.jpg"))
    assert verdict(run).verdict != "MANIPULATED"


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] B-138: "
    "ADR-0018 decision 1 gives an image fetch item its page's origin only when its "
    "own candidate's page was fetched in the same output; the same picture (same URL, same "
    "bytes) listed again without a page (a second imported candidate naming only the image "
    "URL, or a fetch.py --url output) keeps the image host's domain in the irr.match/1 group, "
    "so the candidate's match row and that fetch item count as two sources (B-097 again); "
    "extends the M4-00 question on fetched image files (ADR-0018 consequences); option: an "
    "image item takes the page origin of every candidate whose fetched image has its bytes",
)
@pytest.mark.parametrize("listed", ["second-candidate", "url-fetch"])
def test_one_picture_counts_once_however_it_was_fetched(
    tmp_path: Path, media: MediaFixtures, listed: str
) -> None:
    """Section 5 grouping with ADR-0018 decision 1 ("one picture counts once"; "an agent cannot
    double a source by citing the fetch item beside the match row"). a.jpg is fetched as
    candidate K1 with its page on site A; the same bytes from the same URL are listed again as
    candidate K2 of the same output (an imported entry naming the image URL only), or by a
    `fetch.py --url` call (no candidate). The match row of K1 (`domain:site-a.com`) and the
    second image item (`domain:example.org`) are two groups: ln 20 + ln 3."""
    run = make_run(tmp_path, media.camera, [("event", None)])
    items = [page_item(ref(1), SITE_A),
             image_item(run, media.recompressed, "a.jpg", ref(1), found_on=SITE_A)]  # fmt: skip
    if listed == "second-candidate":
        items.append(image_item(run, media.recompressed, "a.jpg", ref(2)))
        fetch = fetch_output(run, items, "pages/fetch-1.json")
        cited, index = fetch, 2
    else:
        fetch = fetch_output(run, items, "pages/fetch-1.json")
        url_only = [image_item(run, media.recompressed, "a.jpg", None)]
        cited, index = fetch_output(run, url_only, "pages/fetch-url.json"), 0
    match_rel = run_match(run, fetch)
    rows = json.loads((run.path / match_rel).read_text(encoding="utf-8"))["result"]["candidates"]
    row = next(i for i, c in enumerate(rows) if c["page_url"] == SITE_A)
    assert rows[row]["class"] == "recompressed"
    add(run, file=match_rel, pointer=f"/result/candidates/{row}", family="match")
    second = add(run, kind="observed", family=None, strength=3.0, file=cited,
                 pointer=f"/result/items/{index}")  # fmt: skip
    assert second.origin == "domain:example.org"
    result, _ = check_board(load_board(run), run)
    assert not result.violations, [i.message for i in result.violations]
    assert score_targets(load_board(run))["C1"].score == pytest.approx(math.log(20.0))


# --- Holds ------------------------------------------------------------------------------------


def _random_timeline(rng: random.Random) -> list[TimelineCandidate]:
    classes = ["identical", "recompressed", "resized", "crop", "edited", "near_duplicate"]
    cands = []
    for n in range(1, rng.randint(1, 5) + 1):
        cls = rng.choice(classes)
        cands.append(TimelineCandidate.model_validate(candidate(
            f"M{n}", cls, rng.choice(["2019-01-01T00:00:00Z", "2019-01-01T00:00:01Z", None]),
            covers_subject=cls != "crop" or rng.random() < 0.5,
            page_url=rng.choice(["https://a-site.com/p", "https://b-site.org/p", None]),
            image_url=rng.choice(["https://a-site.com/x.jpg", "https://cdn.example/x.jpg"]),
            attributions=rng.choice([[], [CREDIT]]), ai_statements=rng.choice([[], [AI]]),
        )))  # fmt: skip
    return sorted(cands, key=lambda c: (c.archived_at or "~", int(c.id[1:])))


def test_firstseen_and_the_predicate_agree_on_every_tie() -> None:
    """Holds. ADR-0018 decision 3 (`firstseen.earliest` and the predicate's recomputation must
    agree, else `/result/earliest` is a predicate error): for 3,000 random timelines (two
    times, pages, image URLs, credits and AI statements; every class; crops covering or not;
    copies listed twice), the earliest copy `firstseen.py` would write passes the predicate's
    check after a JSON round trip, and `tie()` is true exactly when eligible copies exist but
    no earliest copy is written."""
    rng = random.Random(1318)
    ties = 0
    for _ in range(3000):
        cands = _random_timeline(rng)
        top = firstseen.earliest(cands)
        doc = FirstseenResult(candidates=cands, earliest=top, rules_sha256="0" * 64,
                              wayback="cdx")  # fmt: skip
        parsed = FirstseenResult.model_validate_json(doc.model_dump_json(by_alias=True))
        gate._check_earliest(parsed)  # raises when the two disagree
        eligible = [c for c in cands if c.archived_at and c.cls in EARLIEST_CLASSES
                    and (c.cls != "crop" or c.covers_subject)]  # fmt: skip
        assert firstseen.tie(cands) == (top is None and bool(eligible))
        ties += firstseen.tie(cands)
    assert ties > 100  # the generator does produce ties


def test_a_tie_never_falls_back_to_a_later_copy(gate_run: RunDir) -> None:
    """Holds. ADR-0018 decision 3: a credited and an AI-labelled copy tie in 2015, a credited copy
    follows in 2019. There is no earliest copy (the 2019 copy is not promoted), so neither
    ORIGIN_TRACED nor ORIGIN_AI, and no predicate error."""
    cands = [candidate("M1", "recompressed", T2015, attributions=[CREDIT]),
             candidate("M2", "resized", T2015, ai_statements=[AI]),
             candidate("M3", "identical", T2019, attributions=[CREDIT])]  # fmt: skip
    assert firstseen.earliest([TimelineCandidate.model_validate(c) for c in cands]) is None
    found = evaluate(gate_run, "irr.firstseen/1", record(*cands, top=None),
                     pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert (found.tags, found.warnings) == (frozenset(), ())


@pytest.mark.parametrize("named", ["M1", "M3"])
def test_a_record_that_settles_a_tie_is_a_predicate_error(gate_run: RunDir, named: str) -> None:
    """Holds. ADR-0018 decision 3, ADR-0012: a record that names an earliest copy despite a tie
    (by candidate ID, as `firstseen.py` did before M3-13, or the 2019 copy after the tie) gives
    no tag at `/result/earliest` and a predicate error, so the verdict is UNVERIFIED."""
    cands = [candidate("M1", "recompressed", T2015, attributions=[CREDIT]),
             candidate("M2", "resized", T2015, ai_statements=[AI]),
             candidate("M3", "identical", T2019, attributions=[CREDIT])]  # fmt: skip
    archived = T2015 if named == "M1" else T2019
    top = {"candidate": named, "archived_at": archived, "page_url": "https://a-site.com/p",
           "image_url": f"https://a-site.com/{named}.jpg", "attributions": [CREDIT],
           "ai_statements": []}  # fmt: skip
    found = evaluate(gate_run, "irr.firstseen/1", record(*cands, top=top),
                     pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert found.tags == frozenset()
    assert found.warnings != ()


def test_one_copy_listed_twice_beside_a_different_copy_is_still_a_tie(gate_run: RunDir) -> None:
    """Holds. ADR-0018 decision 3: two equal copies (one copy listed twice) and an AI-labelled
    copy tie; the equal pair does not outvote the third copy: no earliest copy, no tag."""
    same = {"image_url": "https://a-site.com/M1.jpg", "attributions": [CREDIT]}
    cands = [candidate("M1", "recompressed", T2015, **same),
             candidate("M2", "recompressed", T2015, **same),
             candidate("M3", "resized", T2015, ai_statements=[AI])]  # fmt: skip
    assert firstseen.earliest([TimelineCandidate.model_validate(c) for c in cands]) is None
    found = evaluate(gate_run, "irr.firstseen/1", record(*cands, top=None),
                     pointer="/result/earliest", target="H:authentic",
                     family="firstseen")  # fmt: skip
    assert (found.tags, found.warnings) == (frozenset(), ())


def test_a_failed_lookup_of_a_partial_copy_still_withholds_local_edit(gate_run: RunDir) -> None:
    """Holds. ADR-0018 decision 4 covers every NEAR_DUP class: a near_duplicate or a crop that
    does not cover the subject whose lookup failed also withholds LOCAL_EDIT (either could have
    been archived before the edited variant)."""
    for cls, covers in (("near_duplicate", False), ("crop", False)):
        cands = [candidate("M1", "edited", "2011-01-01T00:00:00Z"),
                 candidate("M2", cls, None, archive_status="unavailable",
                           covers_subject=covers)]  # fmt: skip
        found = evaluate(gate_run, "irr.firstseen/1", record(*cands, top=None),
                         pointer="/result/candidates/0", target="H:manipulated",
                         family="firstseen")  # fmt: skip
        assert (found.tags, found.warnings) == (frozenset(), ())
