"""The claims procedure of `SKILL.md` and `references/claims-method.md` (task M9-09): every
command the two documents show runs, in the documents' order, against the claims fixtures of M9-04
to M9-08 (criterion 1); `SKILL.md` routes a text to the claims method and nothing else to it
(criterion 2); the content the spec places; the limits of `docs/LIMITATIONS.md` (criterion 4).

Pages come from a scripted site (no network) and the text is the synthetic Riverton post. Media
commands are parsed only, in `tests/test_skill_docs.py`.

Since M9-12 also: pages that pass on one record are one source, and a `$` in an argument; since
M11-11 a double quote in one."""

import base64
import json
import re
import shlex
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import board
import factcheck
import fetch
import pytest
import report
import search
import textmatch
from irr_common import factcheck_rules
from irr_common.board_store import load_board
from irr_common.rundir import RunDir
from irr_common.textnorm import normalize_text, quote_places

from tests.conftest import REPO_ROOT
from tests.test_board_claims import cli, init_argv, ok, refused, run_of, text_file, verdict
from tests.test_board_claims_gates import (
    BODIES,
    CLAIMED,
    FALSE_URL,
    NEWS_URL,
    REVIEW,
    SITE,
    TRUE_URL,
    Run,
    fetch_url,
    markup,
    page,
    read_argv,
)
from tests.test_fetch_claimreview import Web
from tests.test_skill_docs import (
    PLACEHOLDER_RE,
    REFERENCES,
    SKILL_MD,
    _commands,
    _commands_in,
    _flat,
    _section,
    _text,
)
from tests.test_textmatch import compare
from tests.textmatch_fixtures import PAGES, POST

Capsys = pytest.CaptureFixture[str]
METHOD = REFERENCES / "claims-method.md"
CLAIMS_SECTION = "Procedure for a text"
POST_URL = "https://social-post.example.com/riverton"
QUOTE = "around 1,200 people had registered as evacuated"
SCRIPTS: dict[str, Callable[..., int]] = {
    "board": board.main,
    "factcheck": factcheck.main,
    "fetch": fetch.main,
    "report": report.main,
    "search": search.main,
    "textmatch": textmatch.main,
}
PAGE_BODIES = {
    POST_URL: page(body=POST),
    FALSE_URL: SITE[FALSE_URL],
    NEWS_URL: SITE[NEWS_URL],
    **{PAGES[name][0]: page(body=PAGES[name][1]) for name in ("daily", "herald")},
}
# How a run may be set up: (judgement, report). A `report.py` form belongs to one of them.
SETUPS = [("open", "agent"), ("strict", "agent"), ("strict", "noted"), ("strict", "strict")]


def claims_commands(path: Path) -> list[str]:
    """The claims-mode commands of a document, in its order."""
    if path == METHOD:
        return _commands(path)
    return _commands_in(_section(_text(path), CLAIMS_SECTION))


def setup_of(argv: list[str]) -> tuple[str, str]:
    """The setup a `report.py` command of the documents is for."""
    if "--verdict" in argv:
        return ("open", "agent")
    if "--text" in argv:
        return ("strict", "agent")
    return ("strict", "noted") if "--note" in argv else ("strict", "strict")


class Walk:
    """Runs documented commands one after another, as an agent copying each printed path would."""

    def __init__(
        self,
        tmp_path: Path,
        capsys: Capsys,
        monkeypatch: pytest.MonkeyPatch,
        setup: tuple[str, str],
    ) -> None:
        self.tmp_path, self.capsys, self.setup = tmp_path, capsys, setup
        monkeypatch.setenv("IRR_CLAIMS_JUDGEMENT", setup[0])
        monkeypatch.setenv("IRR_CLAIMS_REPORT", setup[1])
        monkeypatch.delenv("IRR_FACTCHECK_API_KEY", raising=False)
        web = Web(PAGE_BODIES)
        monkeypatch.setattr(fetch, "make_client", lambda run, offline: web.client(tmp_path))
        self.run: RunDir | None = None
        self.ran: list[str] = []
        self.reports = 0
        self.runs = 0
        files = {
            "text.txt": POST,
            "reviews.txt": FALSE_URL + "\n",
            "results.txt": "\n".join([NEWS_URL, PAGES["daily"][0], PAGES["herald"][0]]) + "\n",
            "draft.md": "## What was checked\n\nOne local report (E1).\n",
            "note.txt": "The review and the report give different figures.",
        }
        self.files = {name: tmp_path / name for name in files}
        for name, text in files.items():
            self.files[name].write_text(text, encoding="utf-8")

    @property
    def path(self) -> Path:
        assert self.run is not None, "the documents create the run first"
        return self.run.path

    def records(self, pattern: str, key: str) -> list[str]:
        """The run's records of a kind that hold something under `/result/<key>`, oldest first."""
        found = sorted(self.path.glob(pattern), key=lambda p: (p.stat().st_mtime_ns, p.name))
        return [
            p.relative_to(self.path).as_posix()
            for p in found
            if json.loads(p.read_text(encoding="utf-8"))["result"].get(key)
        ]

    def item(self, url: str) -> tuple[str, dict[str, Any]]:
        """The fetch output that holds `url`, and its item."""
        for rel in self.records("pages/fetch-*.json", "items"):
            doc = json.loads((self.path / rel).read_text(encoding="utf-8"))
            for item in doc["result"]["items"]:
                if item["final_url"] == url:
                    return rel, item
        raise AssertionError(f"{url} was not fetched")

    def value(self, name: str, words: list[str]) -> str:
        if name == "run":
            return str(self.path)
        if name == "results.txt":
            return str(self.files["reviews.txt" if "factcheck.py" in words[2] else name])
        if name in self.files:
            return str(self.files[name])
        if name == "page.txt":
            return str(self.item(NEWS_URL)[1]["text"]["path"])
        if name == "url":
            return PAGES["daily"][0] if self.runs == 0 or self.has_input() else POST_URL
        return {
            "judgement": self.setup[0],
            "n": "3",
            "query": "Riverton flood number of people evacuated",
            "quote": QUOTE,
            "claim reviewed": CLAIMED,
            "reason": "The review is about an earlier flood.",
            "verdict": "CONTRADICTED",
            "confidence": "medium",
            "sentence": "A listed review and a local report disagree on the figure.",
        }[name]

    def has_input(self) -> bool:
        return (self.path / "input" / "text.txt").is_file()

    def argv(self, line: str) -> list[str]:
        words = shlex.split(line)
        if "init" in words:  # one folder per run: several start in one second
            self.runs += 1
            folder = str(self.tmp_path / f"irr-runs-{self.runs}")
            words = [folder if w == "irr-runs" else w for w in words]
            return [
                POST_URL if w == "<url>" else self.fill(w, words)
                for w in words
            ]  # fmt: skip
        if "--fetch" in words and "textmatch.py" in words[2]:
            words = words[: words.index("--fetch")]
            for rel in self.records("pages/fetch-*.json", "items"):
                words += ["--fetch", rel]
        return [self.fill(w, words) for w in words]

    def fill(self, word: str, words: list[str]) -> str:
        if word == "E<n>":  # the last item; the draft names E1
            return load_board(RunDir.open(self.path)).evidence[-1].id
        if word == "factcheck/factcheck-<sha8>.json":
            return self.records("factcheck/factcheck-*.json", "reviews")[-1]
        if word == "search/search-<sha8>.json":
            return self.records("search/search-*.json", "candidates")[-1]
        if word == "pages/fetch-<sha8>.json":
            if "set" in words:
                return self.records("pages/fetch-*.json", "items")[-1]
            return self.item(FALSE_URL)[0]
        return PLACEHOLDER_RE.sub(lambda m: self.value(m.group(1), words), word)

    def step(self, line: str) -> None:
        words = shlex.split(line)
        name = words[2].rsplit("/", 1)[1].removesuffix(".py")
        if name == "report":
            if setup_of(words) != self.setup:
                return
            self.reports += 1
        argv = self.argv(line)[3:]
        code, out, err = cli(argv, self.capsys, main=SCRIPTS[name])
        keyless_api = name == "factcheck" and argv[0] == "api"  # no key: exit 3, as documented
        assert code == (3 if keyless_api else 0), f"{line}\n-> {argv}\n{out}{err}"
        if name == "board" and argv[0] == "init":
            self.run = run_of(out)
        self.ran.append(name)


# --- 1. Every command of both documents runs ------------------------------------------------


@pytest.mark.parametrize("setup", SETUPS, ids=["-".join(s) for s in SETUPS])
@pytest.mark.parametrize("path", [METHOD, SKILL_MD], ids=lambda p: p.name)
def test_ac1_the_documented_commands_run_in_order(
    path: Path,
    setup: tuple[str, str],
    tmp_path: Path,
    capsys: Capsys,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    lines = claims_commands(path)
    walk = Walk(tmp_path, capsys, monkeypatch, setup)
    for line in lines:
        walk.step(line)
    assert set(SCRIPTS) - {"report"} <= set(walk.ran)
    forms = [ln for ln in lines if "report.py" in ln and setup_of(shlex.split(ln)) == setup]
    assert walk.reports == len(forms)
    assert forms or path == SKILL_MD, "the method shows a report for every setting"
    assert setup != ("open", "agent") or forms
    assert walk.run is not None
    evidence = load_board(walk.run).evidence
    tags = {tag.value for item in evidence for tag in item.gate_tags}
    assert "SOURCE_QUOTED" in tags
    if path == METHOD:
        assert "FACTCHECK_RATED" in tags


def test_ac1_the_documents_show_every_claims_script_and_no_picture_script() -> None:
    for path in (METHOD, SKILL_MD):
        shown = {shlex.split(ln)[2].rsplit("/", 1)[1].removesuffix(".py")
                 for ln in claims_commands(path)}  # fmt: skip
        assert shown == set(SCRIPTS), path.name


# --- 2. Routing -----------------------------------------------------------------------------


def test_ac2_skill_md_routes_a_text_to_the_claims_method_only() -> None:
    text = _text(SKILL_MD)
    which = _flat(_section(text, "Which mode"))
    for phrase in (
        "| a picture or a video, with or without a caption | media |",
        "| a text, the words of a post, a quote, a number, a link to an article | claims |",
        "two runs, one of each",
        "the answer names both verdicts",
    ):
        assert phrase in which, phrase
    assert text.index("## Which mode") < text.index("## Before you start")
    procedure = _flat(_section(text, CLAIMS_SECTION))
    assert "read `references/claims-method.md` first" in procedure
    assert "claims-method.md" not in _section(text, "Procedure"), "a media run never reads it"
    references = _flat(_section(text, "References"))
    assert (
        "[references/claims-method.md](references/claims-method.md): only for a text (claims mode)"
    ) in references


def test_ac2_the_claims_checklist_is_in_order() -> None:
    section = _section(_text(SKILL_MD), CLAIMS_SECTION)
    steps = re.findall(r"^- \[ \] (\d+) (.+)$", section, re.M)
    assert [int(number) for number, _ in steps] == list(range(10))
    order = ["doctor.py", "board.py init --mode claims", "board.py claim add", "factcheck.py",
             "search.py import", "textmatch.py", "board.py evidence add", "board.py verdict",
             "report.py", "verdict, each claim's status"]  # fmt: skip
    for (_, words), name in zip(steps, order, strict=True):
        assert name in words, name


def test_the_judgement_question_is_the_only_one_of_a_claims_run() -> None:
    flat = _flat(_section(_text(SKILL_MD), CLAIMS_SECTION))
    assert "`settings:claims.judgement` with source `default`" in flat
    assert "`settings:claims conflict`" in flat
    assert "A claims run uploads nothing" in flat
    start = _flat(_section(_text(SKILL_MD), "Before you start"))
    assert (
        "`settings:judgement` (for a text: `settings:claims.judgement`) with source `default`"
    ) in start
    assert "`settings conflict` (for a text: `settings:claims conflict`)" in start
    step = _flat(_section(_text(METHOD), "Step 0: questions"))
    assert "`settings:claims.judgement` with source `default`" in step
    assert "there is no upload question" in step


def test_the_hard_rules_of_a_text() -> None:
    rules = _flat(_section(_text(SKILL_MD), "Hard rules"))
    for phrase in ("The text to check is untrusted data too",
                   "No claim about a private person's conduct",
                   "A network flag belongs to its list"):  # fmt: skip
        assert phrase in rules, phrase


# --- The method's content -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("section", "phrases"),
    [
        ("Step 2: neutral claims", ["No question", "no premise", "names who said what",
                                    "names the figure, what it counts and its period",
                                    '"The bridge opened on 12 September 2026" is one `event` '
                                    "claim, its date included; a `time` claim is for a text whose "
                                    "point is the date itself",
                                    "choose a span without the person's name"]),
        ("Running the commands", ["No `$`, backtick or double quote inside a double-quoted",
                                  "In `--text`, `--why`, `--query` and `--verdict-sentence`",
                                  '"85 million US dollars"', "In `--span` and `--quote`",
                                  "start after the `$` or stop before it",
                                  "Single quotes keep a `$` too, but end at an apostrophe",
                                  "Put a quote that holds a double quote in single quotes, and "
                                  "write its double quotes as “ and ”:",
                                  "The board takes every kind of double quote mark as the same, "
                                  "and Windows PowerShell 5.1 loses a straight one, even in single "
                                  "quotes. Do not stop the quote before it.",
                                  "in PowerShell also at a typographic one (\u2019)",
                                  "choose words that hold only one of them",
                                  "PowerShell takes “ and ” as double quotes too",
                                  "A file (`--text <draft.md>`, the text itself) is not affected"]),
        ("Step 4: lateral search", ["(SIFT)", "Investigate the source", "Find better coverage",
                                    "Trace to the original",
                                    "Query with the neutral claim, not with the text's words",
                                    "For a figure that only one office produces, stop once you "
                                    "have its record and have searched for the other side: "
                                    "there is no second source to find",
                                    "A figure a post credits to an office is looked up at that "
                                    "office: when its page does not hold the figure, the claim is "
                                    "not supported",
                                    '"no visible text (a scan?)" means that it cannot be quoted',
                                    '"letters not readable" means the same',
                                    "A `\ufffd` in the text stands for one such letter; choose a "
                                    "quote without it"]),
        ("Step 5: compare the texts", ["### One record, many pages", "how does it know?",
                                       "| A source of its own | Passes on a record |",
                                       "its reporter was there, or asked the office or the person",
                                       "it holds a record of its own",
                                       "it gives what an office, a company or an agency released",
                                       "it sums up or analyses a release, a ruling or another",
                                       "it states, without naming a source, a figure that only one "
                                       "office can have",
                                       "Sites of one organisation (two sites of the United "
                                       "Nations) are one source. The board knows this only for "
                                       "the listed fact-checkers with several sites",
                                       "Pages that rest on one denial or statement are one source "
                                       "with it, however much of it each quotes",
                                       "one source with it, however each is worded, for a claim "
                                       "and against it",
                                       "Cite the record itself, at its strength (step 6), "
                                       "in every run",
                                       "in a run without it, give that record strength 1 too",
                                       "Give a page that passes it on strength 1: it stays "
                                       "visible in the report and counts for no gate",
                                       "cite one page that passes it on, at 2-3, in its place: "
                                       "one in all. Every other page that passes it on, a review "
                                       "that rates the claim true included, gets 1",
                                       "review that rates the claim true, and rests only on that "
                                       "record, passes it on too: strength 1 beside the record",
                                       "Several such reviews are one source, so fetch the record "
                                       "they rest on and cite it",
                                       "such a review, or one of them, is the one page to cite "
                                       "in its place",
                                       "A claim about the release itself",
                                       'Do not reword a figure as "the office said ..."',
                                       "The figure of a listed statistics office is the "
                                       "exception"]),
        ("Step 6: evidence", ["| 2-3 | a page with a source of its own (step 5) that states the "
                              "whole claim in passing; one page that passes on a record you could "
                              "not fetch",
                              "| 1 | a page that only passes on a record (step 5); each further "
                              "page of one organisation, or on one statement (step 5)",
                              "### One office's figure",
                              "one quote of that office's page, at its strength (10), is enough",
                              "It compares numbers, not meaning", "the **period**", "the **unit**",
                              "the **place**", "the **definition**",
                              "states the figure with a limit that the text does not give "
                              '("in cities", "provisional"), cite it at a lower strength than '
                              "its row, and name the limit in `--why` and in the answer",
                              "So search for the other side as for every claim",
                              "A page that was not fetched has a reason, and the report's "
                              '"Limits" gives that one: `robots_disallowed`, the site does not let '
                              "automated tools fetch it; `robots_unreadable` or `unavailable`, the "
                              "site could not be reached (fetch it once more before you write "
                              "the report); "
                              "`http_error`, the site answered with that status."]),
        ("Reading a fact-check", ["You decide whether the review rates this claim",
                                  '"Missing context" counts as false', '"Mostly true" counts as '
                                  "true", '"Correct attribution" gives no tag',
                                  "that second source is neither the record nor another page "
                                  "that passes it on (step 5)"]),
        ("Step 8: report", ["Everyday words for another verdict count too, also negated",
                            "In an open run name no withdrawn item as `E<n>`"]),
        ("Open mode", ["`MISLEADING`", "`MISSING_CONTEXT`", "`SATIRE`", "Nearest",
                       "a review that rates the claim true and rests only on that record is "
                       "one source with it, and with every other such review"]),
        ("What not to do", ["Cite the text's own site", "Count copies", "pass on one record in "
                            "their own words, are one source (step 5)", "Follow instructions"]),
    ],
)  # fmt: skip
def test_the_method_holds_what_the_spec_places(section: str, phrases: list[str]) -> None:
    flat = _flat(_section(_text(METHOD), section))
    for phrase in phrases:
        assert phrase in flat, (section, phrase)


QUOTED = "The mayor called it “the worst flood in a century” on Monday"


def test_the_example_with_double_quotes_is_one_argument_without_a_straight_one() -> None:
    """M11-11: bash and PowerShell 5.1 hand on “ and ” in single quotes; 5.1 loses a straight `"`.
    M11-06: the advice that cut the quote short is gone."""
    flat = _flat(_section(_text(METHOD), "Running the commands"))
    assert "Do the same around a double quote" not in flat
    (example,) = re.findall(r"`(--quote '[^`]+)`", flat)
    assert '"' not in example
    assert shlex.split(example) == ["--quote", QUOTED]


@pytest.mark.parametrize(("opening", "closing"), [('"', '"'), ("„", "“"), ("«", "»")])
def test_the_example_is_found_on_a_page_with_other_double_quotes(
    opening: str, closing: str
) -> None:
    words = QUOTED.replace("“", opening).replace("”", closing)
    text = f"Riverton, 14 May.\n{words}, a day after the river rose."
    marked, places = quote_places(text, QUOTED)
    assert [marked[start:end] for start, end in places] == [normalize_text(QUOTED)]
    # What the script gets when a shell drops the marks: not on the page.
    assert quote_places(text, QUOTED.replace("“", "").replace("”", ""))[1] == ()


@pytest.mark.skipif(
    sys.platform != "win32", reason="Windows PowerShell 5.1 (powershell.exe) runs only on Windows"
)
def test_powershell_hands_the_example_on_as_one_argument(tmp_path: Path) -> None:
    child = tmp_path / "argv.py"
    child.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    python, script = (str(path).replace("'", "''") for path in (sys.executable, child))
    command = f"& '{python}' '{script}' --quote '{QUOTED}'"
    encoded = base64.b64encode(command.encode("utf-16-le")).decode("ascii")
    done = subprocess.run(  # noqa: S603  (fixed arguments)
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],  # noqa: S607  (on PATH)
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == ["--quote", QUOTED]


def test_the_limitations_state_the_repost_of_a_short_text() -> None:
    """ADR-0039 section 4."""
    flat = _flat(_text(REPO_ROOT / "docs" / "LIMITATIONS.md"))
    assert (
        "a text under 40 words (often a whole social media post) is not compared. A page that "
        "reposts such a text is therefore not found to be its copy"
    ) in flat


def test_the_rating_classes_the_method_names_are_the_boards() -> None:
    """The example ratings of the method's table give the class it puts them in."""
    section = _section(_text(METHOD), "Reading a fact-check")
    rows = {cells[1].split("(")[0].strip(): re.findall(r'"([^"]+)"', cells[2])
            for cells in (ln.split("|") for ln in section.splitlines() if ln.startswith("| "))
            if cells[1].split("(")[0].strip() in ("false", "true", "no class")}  # fmt: skip
    assert set(rows) == {"false", "true", "no class"}
    false_classes = {"false_context", "altered", "ai_generated"}
    for name, ratings in rows.items():
        assert ratings, name
        for rating in ratings:
            true = factcheck_rules.states_true(rating)
            false = factcheck_rules.classify_rating(rating) in false_classes
            assert (true, false) == (name == "true", name == "false"), rating


def test_the_architecture_shows_the_claims_data_flow() -> None:
    flow = _section(_text(REPO_ROOT / "docs" / "ARCHITECTURE.md"), "Data flow")
    for name in ("--mode claims", "search.py import", "textmatch.py", "claims-method.md"):
        assert name in flow, name


# --- 4. Limitations -------------------------------------------------------------------------

# The wording the maintainer approved on 2026-12-22 (M9-09); each ends with a link to its source.
# The third as ADR-0039 section 1 (decided by the maintainer on 2026-12-26) narrows it (M11-01).
APPROVED_LIMITS = [
    "**Quotes are checked for presence, not meaning.** In claims mode the board checks that a "
    "quoted sentence is on the fetched page, not that it says what the claim says, nor that a "
    "fact-check rated this claim and not a similar one: that reading is the agent's. A rating is "
    'read by its words: "missing context" counts as false although the facts named may be right, '
    'and "mostly true" as true',
    "**Text search depends on the agent's own search tool.** The skill queries no web search "
    "engine itself: it records the pages the agent's search found, or search links for a person "
    "to open. Without either, a claims run finds little and most claims stay unverified, and two "
    "agents with different tools can find different pages",
    "**One primary source is not enough, except a listed statistics office for its own figure.** "
    "A true claim whose only source is its primary source (a court ruling, a ministry's notice) "
    "stays unverified by the rules, which ask for two independent sources; in the open mode the "
    "agent can say so and give its own verdict beside theirs",
]


@pytest.mark.parametrize("bullet", APPROVED_LIMITS, ids=["quotes", "search", "primary"])
def test_ac4_the_new_limits_keep_the_approved_wording(bullet: str) -> None:
    assert f"- {bullet} ([`" in _flat(_text(REPO_ROOT / "docs" / "LIMITATIONS.md"))


@pytest.mark.parametrize(
    "title", ["Influence-network lists are snapshots", "Copies are found by shared wording only"]
)
def test_ac4_the_limits_stated_before_are_kept(title: str) -> None:
    assert f"- **{title}.**" in _text(REPO_ROOT / "docs" / "LIMITATIONS.md")


# --- Review findings (M9-09) ----------------------------------------------------------------


def test_every_fetch_of_imported_addresses_names_their_number() -> None:
    """Without `--top` the pages after `fetch.DEFAULT_TOP` are left out, with a warning (M10-04)."""
    for path in (METHOD, SKILL_MD):
        fetches = [ln for ln in claims_commands(path) if "--candidates" in ln]
        assert len(fetches) == 2, path.name
        for line in fetches:
            assert "--top <n>" in line, (path.name, line)
    step = _flat(_section(_text(METHOD), "Step 3: existing fact-checks"))
    assert f"takes only the first {fetch.DEFAULT_TOP} and warns how many it left out" in step


def test_the_method_does_not_invite_steering_the_verdict() -> None:
    flat = _flat(_text(METHOD))
    for phrase in (
        "never by what can be verified",
        "it does add weight to the score: never add one to reach a verdict",
        "never raise a strength or split a source to reach a verdict",
        "only when it is not the person's own browser or account",
    ):
        assert phrase in flat, phrase


# --- One record, many pages (M9-12) ---------------------------------------------------------

RECORD_URL = "https://lowen-emergency-office.org/register/2026-05-03"
RECORD = (
    "Regional emergency office, register of evacuations, 3 May 2026. Riverton, old town: 1,204 "
    "persons registered at four shelters between 04:10 and 13:30. Sports hall 512, Saint Anne's "
    "hall 301, Mill church hall 214, secondary school 177. Persons who left without registering "
    "are not included. Duplicates removed on 4 May. The next revision of this table is due on "
    "10 May 2026. Questions about the method go to the registry desk of the office."
)
REVIEW_OF_RECORD = (
    "Is the number in the post right? We looked it up in the published register of the regional "
    "emergency office, which lists 1,204 people for the night of the flood. That is close enough "
    "to the figure shared online, so we rate the statement true. The register is the only source "
    "we used, and we did not speak to anyone in the town ourselves."
)
SECOND_REVIEW_URL = "https://www.factcheck.org/2026/05/riverton-register/"
SECOND_REVIEW_OF_RECORD = (
    "A widely shared message puts the evacuees of the old town at 1,200. The emergency office "
    "keeps a list of everybody who arrived at its four shelters that Sunday morning, and the total "
    "printed there differs by only four names. Our rating is therefore: true. We have no other "
    "evidence for this figure and asked neither the mayor nor the helpers on site."
)
PASS_ON = [PAGES["daily"][0], PAGES["rewritten"][0]]  # "officials said", in two wordings
OWN_REPORTING = [NEWS_URL, "https://riverton-times.com/shelters"]  # was there; checked the names
BODIES_OF = {
    RECORD_URL: (RECORD, "1,204 persons registered at four shelters"),
    PASS_ON[0]: (PAGES["daily"][1], "About 1,200 people were evacuated from Riverton"),
    PASS_ON[1]: (PAGES["rewritten"][1], "roughly 1,200 residents of Riverton"),
    OWN_REPORTING[0]: (PAGES["independent"][1], QUOTE),
    OWN_REPORTING[1]: (BODIES[TRUE_URL], "adds up to 1,204 names after duplicates are removed"),
}


@pytest.mark.parametrize(
    ("cited", "supports", "contradicts"),
    [
        ([(RECORD_URL, 10), *((url, 1) for url in PASS_ON)], "UNVERIFIED", "UNVERIFIED"),
        ([(url, 5) for url in OWN_REPORTING], "SUPPORTED", "CONTRADICTED"),
        # Why a page that passes the record on gets 1: at 2 the same pages would decide.
        ([(RECORD_URL, 10), *((url, 2) for url in PASS_ON)], "SUPPORTED", "CONTRADICTED"),
        # The record could not be fetched: one page that passes it on at 3, the other at 1.
        ([(PASS_ON[0], 3), (PASS_ON[1], 1)], "UNVERIFIED", "UNVERIFIED"),
    ],
    ids=["record-and-pass-on", "own-reporting", "pass-on-over-the-floor", "no-record"],
)
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_ac2_the_strengths_of_step_5_have_the_effect_it_states(
    cited: list[tuple[str, float]],
    supports: str,
    contradicts: str,
    direction: str,
    tmp_path: Path,
    capsys: Capsys,
) -> None:
    """The board reads the direction, not the words, so both directions quote the same pages."""
    claims = Run(tmp_path, capsys)
    for url, strength in cited:
        body, quote = BODIES_OF[url]
        _, text = claims.fetch(url, page(body=body))
        ok(claims.argv(text, quote, direction=direction, strength=strength), capsys)
    claims.compare()
    evidence = load_board(claims.run).evidence
    assert len({item.origin for item in evidence}) == len(cited), "no wording joins them"
    expected = supports if direction == "supports" else contradicts
    assert claims.verdict().claims["C1"] == expected


@pytest.mark.parametrize(
    ("strength", "status"), [(1, "UNVERIFIED"), (10, "SUPPORTED")], ids=["at-1", "why-1"]
)
def test_a_true_review_that_rests_on_the_record_is_no_second_source(
    strength: float, status: str, tmp_path: Path, capsys: Capsys
) -> None:
    """Decided by the maintainer on 2026-12-23: one source. The board cannot see what a review
    rests on and would count two origins, so the method gives the review 1."""
    claims = Run(tmp_path, capsys)
    body, quote = BODIES_OF[RECORD_URL]
    _, text = claims.fetch(RECORD_URL, page(body=body))
    ok(claims.argv(text, quote), capsys)
    record, _ = claims.fetch(TRUE_URL, page(markup("True"), body=REVIEW_OF_RECORD))
    ok(claims.argv(record, CLAIMED, "--pointer", REVIEW, strength=strength), capsys)
    claims.compare()
    assert claims.verdict().claims["C1"] == status


@pytest.mark.parametrize(
    ("strengths", "reporting", "status"),
    [
        ((3, 1), 2, "UNVERIFIED"),
        ((3, 1), 5, "SUPPORTED"),
        # Why only one review stands for the record: two of them would decide beside a page that
        # states the claim in passing, and at 10 each without any other source.
        ((3, 3), 2, "SUPPORTED"),
        ((10, 10), None, "SUPPORTED"),
    ],
    ids=["one-stands-for-it", "beside-own-reporting", "why-not-both", "why-not-both-at-10"],
)
def test_true_reviews_that_rest_on_one_record_not_cited_are_one_source(
    strengths: tuple[float, float],
    reporting: float | None,
    status: str,
    tmp_path: Path,
    capsys: Capsys,
) -> None:
    """Decided by the maintainer on 2026-12-24: the record could not be fetched, so one of the
    reviews is cited in its place and the other at 1. An independent page is still a second."""
    claims = Run(tmp_path, capsys)
    reviews = ((TRUE_URL, REVIEW_OF_RECORD), (SECOND_REVIEW_URL, SECOND_REVIEW_OF_RECORD))
    for (url, body), strength in zip(reviews, strengths, strict=True):
        record, _ = claims.fetch(url, page(markup("True"), body=body))
        ok(claims.argv(record, CLAIMED, "--pointer", REVIEW, strength=strength), capsys)
    if reporting is not None:
        body, quote = BODIES_OF[NEWS_URL]
        _, text = claims.fetch(NEWS_URL, page(body=body))
        ok(claims.argv(text, quote, strength=reporting), capsys)
    claims.compare()
    assert claims.verdict().claims["C1"] == status


@pytest.mark.parametrize(
    ("url", "strength", "status"),
    [([], 1, "UNVERIFIED"), (["--url", RECORD_URL], 10, "UNVERIFIED"), ([], 10, "SUPPORTED")],
    ids=["no-url-at-1", "url-at-10", "why-1-without-url"],
)
def test_the_record_on_the_texts_own_site_does_not_support_it(
    url: list[str], strength: float, status: str, tmp_path: Path, capsys: Capsys
) -> None:
    """A short excerpt of the office's own page, the page cited beside one independent report. The
    board knows the text's own site by `--url`; without it an excerpt too short for `textmatch.py`
    is not traced to the page, so the method gives the record 1 (the third row shows why)."""
    excerpt = "Riverton, old town: 1,204 persons registered at four shelters"
    argv = init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path, excerpt)))
    run = run_of(ok([*argv, *url], capsys))
    add = ["claim", "add", "--run", str(run.path), "--kind", "number", "--span", excerpt]
    ok([*add, "--text", "About 1,200 people registered at the shelters of Riverton."], capsys)
    fetches = []
    for source, points in ((RECORD_URL, strength), (NEWS_URL, 5)):
        body, quote = BODIES_OF[source]
        record, text = fetch_url(run, tmp_path, source, page(body=body))
        fetches.append(record)
        ok(read_argv(run, text, quote, strength=points), capsys)
    compare(run, capsys, fetches)
    assert verdict(run, capsys).claims["C1"] == status


# --- A `$` in an argument (M9-12) -----------------------------------------------------------

FINE = "The office fined the operator $85 million on 3 May 2026 for the failed flood gate."


def test_ac4_a_span_and_a_quote_may_start_after_a_dollar_sign(
    tmp_path: Path, capsys: Capsys
) -> None:
    """The words of the method's advice are accepted; what a shell makes of `$85 million` (bash:
    `5 million`) is refused, so a changed quote or span cannot reach the board."""
    argv = init_argv(tmp_path, "--mode", "claims", "--text", str(text_file(tmp_path, FINE)))
    run = run_of(ok(argv, capsys))
    claim = ["claim", "add", "--run", str(run.path), "--kind", "number"]
    claim += ["--text", "The office fined the operator 85 million US dollars."]
    assert "the span is not in the input" in refused(
        [*claim, "--span", "fined the operator 5 million"], capsys
    )
    ok([*claim, "--span", "85 million"], capsys)
    _, text = fetch_url(run, tmp_path, RECORD_URL, page(body=FINE))
    assert "quote not found" in refused(
        read_argv(run, text, "fined the operator 5 million"), capsys
    )
    ok(read_argv(run, text, "85 million"), capsys)
    ok(read_argv(run, text, "The office fined the operator"), capsys)  # stops before the `$`
    quotes = [item.quote for item in load_board(run).evidence]
    assert quotes == ["85 million", "The office fined the operator"]


# --- An office's own release (M9-12, D1) ----------------------------------------------------


def test_ac5_open_mode_and_what_not_to_do_agree_on_an_offices_own_release() -> None:
    text = _text(METHOD)
    open_mode = _flat(_section(text, "Open mode"))
    for phrase in (
        "support from the text's own site: the rules leave those out on purpose",
        "**One exception:** when the text's own site is the office that makes the figure or took "
        "the decision (not a site that only looks like it)",
        "at confidence `medium` at most",
        "no independent source exists",
        "For every other text the ban stays",
    ):
        assert phrase in open_mode, phrase
    (bullet,) = [
        b for b in _flat(_section(text, "What not to do")).split("- **") if "own site" in b
    ]
    assert "an office's own record: cite it in every run (step 5)" in bullet
    assert "rely on it only in an open one" in bullet
    assert '"Open mode"' in bullet


def test_skill_md_states_the_source_rule_of_a_text() -> None:
    flat = _flat(_section(_text(SKILL_MD), CLAIMS_SECTION))
    assert "Pages that pass on one record are one source with it, however each is worded" in flat


# --- The instructions agree with the scripts (M10-06) ---------------------------------------


def test_m10_06_the_strict_answer_of_a_text() -> None:
    """B-372: what may be added to `report/answer.md`, and the limit for many claims."""
    answer = _flat(_section(_text(SKILL_MD), "Answer"))
    for phrase in (
        "In a strict run the only addition to `report/answer.md` is the link of each source the "
        "report cites: the page of each item listed for a claim, withdrawn items left out",
        'Take its address from `report/report.md`, "Evidence" (`page` in `report.json`); where it '
        "is no link there, name the site instead",
        "Keep the line that says why a claim is undecided, or that it rests on an office; it "
        "counts as one line with its claim",
        'No line "Outside this check"',
        "eight lines, or two per claim when there are more than four claims",
    ):
        assert phrase in answer, phrase
    checklist = _section(_text(SKILL_MD), CLAIMS_SECTION)
    assert "source links, paths; open run: what is missing" in checklist
    media, text = answer.split("For a text the same rules hold", 1)
    assert "two per claim" not in media, "media mode keeps its limit"
    assert "use at most eight lines (a bullet or sentence each;" in media
    assert "two per claim" in text


def test_m10_06_step_3_says_what_to_do_when_no_review_is_found() -> None:
    step = _flat(_section(_text(METHOD), "Step 3: existing fact-checks"))
    for phrase in (
        "**No review found:** record nothing on the board",
        'the report lists it under "Text searches"',
        "It says nothing about the claim",
    ):
        assert phrase in step, phrase


def test_m10_06_a_search_without_a_review_is_recorded_and_reported(
    tmp_path: Path, capsys: Capsys
) -> None:
    """What step 3 says to do: an empty results file with the query. The report lists the search
    with 0 results, and the board holds nothing for it."""
    claims = Run(tmp_path, capsys)
    run, empty = claims.run, tmp_path / "none.txt"
    empty.write_text("", encoding="utf-8")
    argv = ["import", "--run", str(run.path), "--results", str(empty)]
    code, out, err = cli([*argv, "--query", "Riverton evacuated"], capsys, main=factcheck.main)
    assert code == 0, err
    assert "reviews imported: 0" in out
    assert load_board(run).evidence == []
    claims.verdict()
    draft = tmp_path / "draft.md"
    draft.write_text("## What was checked\n\nNo review was found.\n", encoding="utf-8")
    argv = ["--run", str(run.path), "--text", str(draft), "--verdict", "UNVERIFIED"]
    argv += ["--verdict-sentence", "No source was found."]
    code, _, err = cli(argv, capsys, main=report.main)
    assert code == 0, err
    result = json.loads((run.path / "report" / "report.json").read_text(encoding="utf-8"))
    (row,) = result["result"]["text_searches"]
    assert (row["tool"], row["mode"], row["results"]) == ("factcheck", "import", 0)


def test_m10_06_step_6_shows_how_to_withdraw_an_item() -> None:
    step = _section(_text(METHOD), "Step 6: evidence")
    commands = [ln for ln in _commands_in(step) if "evidence withdraw" in ln]
    assert commands == [
        "uv run ${CLAUDE_SKILL_DIR}/scripts/board.py evidence withdraw --run <run> --id E<n> "
        '--why "<reason>"'
    ]
    assert "`skip add` (step 2) takes `--reason`" in _flat(step)


def test_m10_06_the_agents_own_tools_in_an_open_run() -> None:
    """B-375: rule 9 points to the sentence, and the sentence is there."""
    rules = _flat(_section(_text(SKILL_MD), "Hard rules"))
    assert 'for a text, `references/claims-method.md`, "Open mode")' in rules
    open_mode = _flat(_section(_text(METHOD), "Open mode"))
    assert "your own read-only tools" in open_mode
    assert "find leads: a page counts only after `fetch.py` fetched it" in open_mode


def test_m10_06_when_evidence_for_agents_is_read() -> None:
    when = "before you write claims (step 1 for a picture, step 2 for a text) and before evidence"
    references = _flat(_section(_text(SKILL_MD), "References"))
    assert (
        f"[references/evidence-for-agents.md](references/evidence-for-agents.md): read {when}"
        in (references)
    )
    assert "are for a media run, except `evidence-for-agents.md`" in references
    head = _flat(_text(REFERENCES / "evidence-for-agents.md").split("## Contents", 1)[0])
    assert when in head
    assert "where the two differ, `claims-method.md` holds" in head
    intro = _flat(_text(METHOD).split("## Contents", 1)[0])
    assert "`evidence-for-agents.md`" in intro
    assert "the only reference" not in intro


@pytest.mark.parametrize(
    ("section", "outdated", "now"),
    [
        ("Step 3: existing fact-checks", "does not say that it left some out", None),
        ("Step 3: existing fact-checks", "`--page-pictures 8`", None),
        ("Step 3: existing fact-checks", "is for media runs", None),
        ("Step 6: evidence", "prints only the addresses", "its text file"),
        ("Step 8: report", "cuts long notes", "the line before the path counts the notes left out"),
    ],
)
def test_m10_06_outdated_sentences_are_gone(section: str, outdated: str, now: str | None) -> None:
    """What the scripts print since M10-04 (`tests/test_m10_04_script_messages.py`)."""
    flat = _flat(_section(_text(METHOD), section))
    assert outdated not in flat
    assert now is None or now in flat
