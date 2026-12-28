"""`SKILL.md` and `references/` (M6-01): frontmatter, links, tables of contents, every command
parses with its script's own parser, the checklist order, the one question, the skip notice,
the settings table and the placed backlog content (acceptance criteria 1-5, 8, 9)."""

import argparse
import contextlib
import importlib
import io
import re
import shlex
from pathlib import Path

import pytest
from irr_common import report_text, settings
from markdown_it import MarkdownIt

from tests.conftest import REPO_ROOT, SCRIPTS_DIR, SKILL_DIR

SKILL_MD = SKILL_DIR / "SKILL.md"
REFERENCES = SKILL_DIR / "references"
REFERENCE_FILES = sorted(p for p in REFERENCES.glob("*.md") if p.name != "README.md")
DOCS = [SKILL_MD, *REFERENCE_FILES]
ADR_0019 = REPO_ROOT / "docs" / "decisions" / "0019-reverse-search-browser-mode.md"
COMMAND_PREFIX = "uv run ${CLAUDE_SKILL_DIR}/scripts/"
FRONTMATTER_KEYS = ("name", "description", "license", "compatibility")
# ADR-0027 section 1: the scripts in the checklist's order (keyframes.py runs inside intake.py,
# doctor.py in "Before you start"). Since M6-17 (ADR-0030 section 9) `firstseen.py` runs in
# step 3, after each search stage (as the unrecorded stop test, B-242), so it comes before
# `factcheck.py`.
CHECKLIST_ORDER = (
    "board", "intake", "revsearch", "browsersearch", "fetch", "match", "firstseen",
    "factcheck", "forensics", "aigen", "crop", "context", "evidence", "report",
)  # fmt: skip
# textmatch.py and search.py are claims-mode scripts: the claims procedure names them, not the
# media checklist (M9-09, tests/test_claims_procedure.py).
NOT_IN_CHECKLIST = {"keyframes", "doctor", "textmatch", "search"}
# Values for the placeholders the docs use; an unknown placeholder fails the test.
PLACEHOLDERS = {
    "run": "irr-runs/20260101T000000Z-1a2b3c4d",
    "file": "photo.jpg",
    "claimed context": "Flood in Valencia on 29 October 2024",
    "mode": "strict",
    "sha8": "1a2b3c4d",
    "engine": "bing",
    "results.txt": "results.txt",
    "query": "Valencia flood cars",
    "name": "photo.jpg",
    "x": "10",
    "y": "20",
    "w": "300",
    "h": "200",
    "crop": "1a2b3c4d-10-20-300-200",
    "draft.md": "draft.md",
    "judgement": "open",
    "verdict": "OUT_OF_CONTEXT",
    "confidence": "medium",
    "sentence": "The picture was online years before the claimed day.",
    "note.txt": "note.txt",
    "reason": "declined",
    "url": "https://example.org/a.jpg",
    "manifest.json": "detector.json",
    "text.txt": "post.txt",
    "n": "12",
    "page.txt": "pages/1a2b3c4d.txt",
    "quote": "about 1,200 people had registered as evacuated",
    "claim reviewed": "About 1,200 people were evacuated from Riverton",
}
PLACEHOLDER_RE = re.compile(r"<([^<>]+)>")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """Whitespace runs as one space and `>` quote marks dropped, so wrapped lines compare."""
    text = re.sub(r"^\s*>\s?", "", text, flags=re.MULTILINE)
    return " ".join(text.split())


def _frontmatter(text: str) -> tuple[dict[str, str], str]:
    assert text.startswith("---\n"), "SKILL.md starts with YAML frontmatter"
    head, body = text[4:].split("\n---\n", 1)
    fields: dict[str, str] = {}
    for line in head.splitlines():
        key, sep, value = line.partition(": ")
        assert sep, f"frontmatter line is not 'key: value': {line!r}"
        fields[key] = value
    return fields, body


def _section(text: str, heading: str) -> str:
    """The text of a `##` section, up to the next `##` heading."""
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert match is not None, f"section {heading!r}"
    return match.group(1)


def _slug(heading: str) -> str:
    """GitHub's heading anchor: lower case, punctuation except hyphens dropped, spaces to -."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def _commands(path: Path) -> list[str]:
    """Every `uv run ${CLAUDE_SKILL_DIR}/scripts/...` line of the file's bash blocks."""
    return _commands_in(_text(path))


def _commands_in(text: str) -> list[str]:
    lines: list[str] = []
    for token in MarkdownIt().parse(text):
        if token.type != "fence" or token.info.strip() != "bash":
            continue
        joined = token.content.replace("\\\n", " ")
        lines += [ln.strip() for ln in joined.splitlines() if ln.strip().startswith("uv run")]
    return lines


ALL_COMMANDS = [(path, line) for path in DOCS for line in _commands(path)]


# --- 1. Frontmatter and size ------------------------------------------------------------------


def test_frontmatter_is_valid_and_within_the_limits() -> None:
    fields, body = _frontmatter(_text(SKILL_MD))
    assert tuple(fields) == FRONTMATTER_KEYS
    for key, value in fields.items():
        # A plain YAML scalar: no ": " or " #" inside, no indicator character first.
        assert value, key
        assert ": " not in value, key
        assert " #" not in value, key
        assert value[0] not in "[]{}>|*&!%@`'\",?:-#", key
    assert re.fullmatch(r"[a-z0-9-]{1,64}", fields["name"])
    assert fields["name"] == "is-it-really-real"
    description = fields["description"]
    assert 1 <= len(description) <= 1024
    assert "under development" not in description.lower()
    for phrase in ("photo", "video", '"is this real?"', '"is this AI?"',
                   '"is this really from <event>?"', '"where did this first appear?"',
                   "a text", '"is this true?"'):  # fmt: skip
        assert phrase in description
    assert not re.search(r"\b(I|you|your|we)\b", description), "third person"
    assert fields["license"] == "MIT"
    assert "network for search, fetch and archive steps" in fields["compatibility"]
    # ADR-0027 section 1 kept 300 for media mode alone and left the room up to the format's limit
    # of 500 lines for claims mode (M9-09).
    assert len(body.splitlines()) < 500
    assert "TODO" not in body


@pytest.mark.parametrize("path", REFERENCE_FILES, ids=lambda p: p.name)
def test_no_reference_has_a_todo(path: Path) -> None:
    assert "TODO" not in _text(path)


# --- 2. Links and tables of contents --------------------------------------------------------


@pytest.mark.parametrize("path", [*DOCS, REFERENCES / "README.md"], ids=lambda p: p.name)
def test_every_relative_link_resolves_inside_the_skill_folder(path: Path) -> None:
    for target in LINK_RE.findall(_text(path)):
        if target.startswith(("http://", "https://", "#")):
            continue
        resolved = (path.parent / target.split("#", 1)[0]).resolve()
        assert resolved.is_relative_to(SKILL_DIR.resolve()), (path.name, target)
        assert resolved.exists(), (path.name, target)


def test_every_reference_is_linked_from_skill_md() -> None:
    linked = {
        (SKILL_DIR / t.split("#", 1)[0]).resolve()
        for t in LINK_RE.findall(_text(SKILL_MD))
        if not t.startswith(("http://", "https://", "#"))
    }
    assert len(REFERENCE_FILES) >= 6
    for path in REFERENCE_FILES:
        assert path.resolve() in linked, path.name


@pytest.mark.parametrize("path", [*REFERENCE_FILES, REFERENCES / "README.md"], ids=lambda p: p.name)
def test_no_reference_links_another_reference(path: Path) -> None:
    for target in LINK_RE.findall(_text(path)):
        if target.startswith(("http://", "https://", "#")):
            continue
        resolved = (path.parent / target.split("#", 1)[0]).resolve()
        assert resolved.parent != REFERENCES.resolve(), (path.name, target)


@pytest.mark.parametrize("path", REFERENCE_FILES, ids=lambda p: p.name)
def test_a_long_reference_starts_with_its_table_of_contents(path: Path) -> None:
    text = _text(path)
    headings = re.findall(r"^## (.+)$", text, re.M)
    if len(text.splitlines()) <= 100:
        return
    assert headings[0] == "Contents", path.name
    entries = re.findall(r"^- \[(.+)\]\(#([^)]+)\)$", _section(text, "Contents"), re.M)
    assert [title for title, _ in entries] == headings[1:], path.name
    assert [anchor for _, anchor in entries] == [_slug(h) for h in headings[1:]], path.name


def test_detector_plugins_gained_a_table_of_contents() -> None:
    assert re.findall(r"^## (.+)$", _text(REFERENCES / "detector-plugins.md"), re.M)[0] == (
        "Contents"
    )


# --- 3. Every command parses with its script's parser ---------------------------------------


def _parse(line: str) -> None:
    def value(match: re.Match[str]) -> str:
        name = match.group(1)
        assert name in PLACEHOLDERS, f"unknown placeholder <{name}> in: {line}"
        return PLACEHOLDERS[name]

    words = shlex.split(line)
    assert words[:2] == ["uv", "run"], line
    script = words[2]
    assert script.startswith("${CLAUDE_SKILL_DIR}/scripts/"), line
    assert script.endswith(".py"), line
    name = script.removeprefix("${CLAUDE_SKILL_DIR}/scripts/").removesuffix(".py")
    assert (SCRIPTS_DIR / f"{name}.py").is_file(), f"no script {name}.py: {line}"
    args = [PLACEHOLDER_RE.sub(value, w) for w in words[3:]]
    parser: argparse.ArgumentParser = importlib.import_module(name).build_parser()
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            parser.parse_args(args)
    except SystemExit as exc:
        pytest.fail(f"{line}\n-> {args}\n{err.getvalue()} (exit {exc.code})")


def test_the_docs_hold_commands_of_every_kind() -> None:
    scripts = {re.sub(r"^uv run \$\{CLAUDE_SKILL_DIR\}/scripts/(\w+)\.py.*", r"\1", line)
               for _, line in ALL_COMMANDS}  # fmt: skip
    assert scripts >= set(CHECKLIST_ORDER) | {"doctor"}
    for path, line in ALL_COMMANDS:
        assert line.startswith(COMMAND_PREFIX), (path.name, line)


@pytest.mark.parametrize(
    ("path", "line"), ALL_COMMANDS, ids=[f"{p.name}:{i}" for i, (p, _) in enumerate(ALL_COMMANDS)]
)
def test_every_command_parses_with_its_scripts_parser(path: Path, line: str) -> None:
    _parse(line)


def test_a_wrong_command_is_caught() -> None:
    with pytest.raises(pytest.fail.Exception):
        _parse("uv run ${CLAUDE_SKILL_DIR}/scripts/match.py --run <run> --no-such-option")
    with pytest.raises(AssertionError, match="unknown placeholder"):
        _parse("uv run ${CLAUDE_SKILL_DIR}/scripts/match.py --run <somewhere>")
    with pytest.raises(AssertionError, match="no script"):
        _parse("uv run ${CLAUDE_SKILL_DIR}/scripts/nothing.py --run <run>")


def _shell_unsafe(line: str) -> list[str]:
    """What a shell would change inside the command's arguments: a `$` or a backtick."""
    return re.findall(r"[$`]", line.replace("${CLAUDE_SKILL_DIR}", ""))


def test_no_documented_command_holds_what_the_shell_replaces() -> None:
    """`--text "$85 million"` reaches the script as "5 million" (M9-12)."""
    for path, line in ALL_COMMANDS:
        assert not _shell_unsafe(line), (path.name, line)
    assert _shell_unsafe('uv run ${CLAUDE_SKILL_DIR}/scripts/board.py --text "$85 `x`"')


def _straight_quotes_in_single(line: str) -> list[str]:
    """The single-quoted arguments that hold a `"`: Windows PowerShell 5.1 drops it when it starts
    the script, so the words arrive changed or as several arguments (M11-11)."""
    return [words for words in re.findall(r"'([^']*)'|\"[^\"]*\"", line) if '"' in words]


def _inline_code(path: Path) -> list[str]:
    """Every inline code span of the file, a wrapped one as one line."""
    return [
        child.content
        for token in MarkdownIt().enable("table").parse(_text(path))
        for child in token.children or []
        if child.type == "code_inline"
    ]


def test_no_documented_command_holds_a_straight_double_quote_in_single_quotes() -> None:
    spans = [(path, span) for path in DOCS for span in _inline_code(path)]
    assert any(span.startswith("--quote '") for _, span in spans)
    for path, line in [*ALL_COMMANDS, *spans]:
        assert not _straight_quotes_in_single(line), (path.name, line)
    assert _straight_quotes_in_single("""--quote 'called it "the worst" on Monday'""")
    assert not _straight_quotes_in_single("""--why "the mayor's words" --quote 'on “Monday”'""")


def test_skill_md_names_the_shell_rule_where_it_says_how_to_run_the_scripts() -> None:
    intro = _flat(_text(SKILL_MD).split("## Which mode", 1)[0])
    assert "Type no `$`, backtick or double quote inside a double-quoted argument" in intro
    assert "85 million US dollars" in intro
    assert (
        "single-quote words that must stay as they are (with “ and ” for double quotes inside "
        "them). PowerShell takes “ and ” as double quotes too."
    ) in intro


# --- 4. The checklist and the questions at the start ----------------------------------------


def test_the_procedure_names_every_script_in_the_checklist_order() -> None:
    procedure = _section(_text(SKILL_MD), "Procedure")
    inventory = {p.stem for p in SCRIPTS_DIR.glob("*.py")}
    assert inventory - NOT_IN_CHECKLIST == set(CHECKLIST_ORDER)
    first = {}
    for name in CHECKLIST_ORDER:
        found = re.search(rf"(?<![\w-]){name}\.py\b", procedure)
        assert found is not None, f"{name}.py is not in the procedure"
        first[name] = found.start()
    assert sorted(CHECKLIST_ORDER, key=first.__getitem__) == list(CHECKLIST_ORDER)
    before = _section(_text(SKILL_MD), "Before you start")
    assert "doctor.py" in before


def test_the_questions_name_the_copy_the_apis_bing_the_google_check_and_the_browser() -> None:
    before = _section(_text(SKILL_MD), "Before you start")
    question = _flat("\n".join(ln for ln in before.splitlines() if ln.startswith(">")))
    for phrase in ("a copy of the picture without its metadata (no location, camera or C2PA data)",
                   "APIs", "Bing", "Google Lens", "Google check",
                   "own browser", "2 minutes", "several tries"):  # fmt: skip
        assert phrase in question, phrase
    # M8-04: the run does not exist when the questions are asked, so the copy has no path yet.
    assert "search/upload/" not in question
    assert "once per subject" in _flat(before)


def test_the_questions_at_the_start_come_in_order() -> None:
    """M8-04 (ADR-0035 section 1): the judgement, or the conflict warning in its place, then
    (1)-(3), all before step 1; the judgement question names `open` as the default."""
    before = _section(_text(SKILL_MD), "Before you start")
    question = _flat("\n".join(ln for ln in before.splitlines() if ln.startswith(">")))
    order = [
        "Should I give my own verdict, with the skill's rule-based verdict shown beside it "
        "(open, the default), or only the rule-based verdict (strict)?",
        "Your settings ask for a <noted|strict> report, but the open judgement needs my own "
        "report text: should I use the open judgement (the report becomes mine) or keep the "
        "strict one?",
        "(1) May I upload it to these services?",
        "(2) If Google Lens has to run in a browser window",
        "(3) May I search with my own browser tool",
    ]
    at = [question.index(phrase) for phrase in order]
    assert at == sorted(at)
    flat = _flat(before)
    for phrase in ("after `doctor.py` and before step 1",
                   "only when `doctor.py` shows `settings:judgement` (for a text: "
                   "`settings:claims.judgement`) with source `default`",
                   "When `doctor.py` shows `settings conflict` (for a text: `settings:claims "
                   "conflict`), ask this instead of (0)",
                   "Pass the answer to `board.py init --judgement <judgement>`"):  # fmt: skip
        assert phrase in flat, phrase
    checklist = _section(_text(SKILL_MD), "Procedure")
    assert "- [ ] 0 Questions              doctor.py; ask the questions at the start" in checklist
    assert "ask the one question" not in _text(SKILL_MD)


def test_skill_md_names_the_open_mode() -> None:
    """M8-04: the reference, the `--judgement` flag, the open `report.py` form, rule 9's own
    tools, the settings sentence, and both answers (strict rules, the open paragraph)."""
    text = _text(SKILL_MD)
    flat = _flat(text)
    for phrase in (
        "[references/open-mode.md](references/open-mode.md): read before step 3 in an open run",
        "--judgement <judgement>",
        "report.py --run <run> --text <draft.md> --verdict <verdict> --confidence <confidence> "
        '--verdict-sentence "<sentence>"',
        "In an open run steps 3-7 are your choice (`references/open-mode.md`); the other steps "
        "are fixed.",
    ):
        assert phrase in flat, phrase
    rules = _flat(_section(text, "Hard rules"))
    assert "in an open run, also your own read-only tools to find leads" in rules
    assert (
        "`judgement` chooses which verdict is the answer, never a rule, gate or the board's "
        "verdict."
    ) in _flat(_section(text, "Settings"))
    answer = _flat(_section(text, "Answer"))
    for phrase in ("In a strict run, after `report.py`, relay `report/answer.md`",
                   "use at most eight lines", "State the board's verdict and no other",
                   "In an open run the answer is yours, free in form and length",
                   "the rules' verdict line of `report/answer.md`, the skip notice"):  # fmt: skip
        assert phrase in answer, phrase


def test_review_pages_found_by_text_go_through_a_fact_check_record() -> None:
    """M8-07: `SKILL.md` step 4 and the references bring review pages found by text in with
    `factcheck.py import`, never as a reverse search import or a `fetch.py --url` lead (a page
    fetched that way gives no fact-check gate; a revsearch import counts as a search that ran)."""
    for path in (SKILL_MD, REFERENCES / "open-mode.md", REFERENCES / "search-strategy.md",
                 REFERENCES / "media-method.md"):  # fmt: skip
        flat = _flat(_text(path))
        assert "factcheck.py import" in flat, path.name
        assert "--engine manual` (untrusted data)" not in flat, path.name
        assert "review pages with `revsearch.py import" not in flat, path.name
        assert "review pages you find by text into the run with `fetch.py --url`" not in flat
        assert "found by hand go in a results file through `revsearch.py import" not in flat
        assert "into a results file and import it with `revsearch.py import" not in flat
        assert "pages it finds are imported with `revsearch.py import" not in flat
    step = _flat(_text(SKILL_MD).split("**4. Fact-check search**", 1)[1].split("**5.", 1)[0])
    assert "revsearch.py import --run <run> --engine manual" not in step
    assert "factcheck.py import --run <run> --results <results.txt>" in step


def test_bings_text_search_answer_is_named_where_the_outcomes_are() -> None:
    """M8-08: step 3 and the references name `text_search`, and say that the script has
    already searched again, so the agent does not retry it."""
    step3 = _flat(_text(SKILL_MD).split("**3. Reverse search**", 1)[1].split("**4.", 1)[0])
    assert "not after `text_search`" in step3
    for name in ("search-strategy.md", "media-method.md", "reading-results.md"):
        assert "`text_search`" in _flat(_text(REFERENCES / name)), name
    strategy = _flat(_text(REFERENCES / "search-strategy.md"))
    assert "do not call it again for the same picture and engine" in strategy


# --- 5. The skip notice ---------------------------------------------------------------------


def test_the_skip_notice_has_one_wording() -> None:
    reason = report_text.SKIP_REASONS["declined"]
    notice = report_text.skip_notice("declined").replace(f"({reason})", "(<reason>)")
    assert notice in _flat(_text(SKILL_MD))
    assert notice in _flat(_text(REFERENCES / "search-strategy.md"))
    assert notice in _flat(_text(ADR_0019))


def test_the_browser_only_sentence_is_the_reports() -> None:
    assert report_text.BROWSER_ONLY in _flat(_text(REFERENCES / "search-strategy.md"))


# --- 8. Settings ----------------------------------------------------------------------------


def test_the_settings_section_copies_the_settings_table() -> None:
    section = _section(_text(SKILL_MD), "Settings")
    lines = section.splitlines()
    assert "| Setting | Values | Default | Variable | What it does |" in lines
    for row in settings.documentation_rows():
        assert row in lines, row
    rows = [ln for ln in lines if ln.startswith("| `")]
    assert rows == settings.documentation_rows()
    flat = _flat(section)
    for source in ("board.py init --report <mode>", "/is-it-really-real <mode>",
                   "environment variable", settings.PROJECT_FILE,
                   "~/.config/is-it-really-real/config.toml", "$XDG_CONFIG_HOME",
                   "%APPDATA%", "the default"):  # fmt: skip
        assert source in flat, source
    assert "Never change a setting the person did not ask for" in flat


# --- 9. Placed backlog content --------------------------------------------------------------

PLACED: dict[str, list[tuple[str, str]]] = {
    "B-017, B-041, B-048": [
        ("SKILL.md", "never `other`"),
        ("SKILL.md", "cannot be `AUTHENTIC`"),
        ("SKILL.md", "neither a gate nor an independent origin"),
        ("SKILL.md", "`WIDE_CLAIM`"),
        ("evidence-for-agents.md", "never `other`"),
        ("evidence-for-agents.md", "`AUTHENTIC` is impossible"),
        ("evidence-for-agents.md", "neither a gate, nor an independent origin"),
        ("evidence-for-agents.md", "`WIDE_CLAIM`"),
        ("evidence-for-agents.md", "As precise as the context says"),
    ],
    # M8-04 moved the times from SKILL.md to media-method.md's table ("Time per step").
    "B-069": [
        ("media-method.md", "| `intake.py` | 2-3 s per photo, 5-6 s for a 30 s 1080p video |"),
        ("media-method.md", "15-23 s with Bing; 53-115 s with Google Lens"),
        ("media-method.md", "2-5 minutes for the candidates of two engines"),
        ("media-method.md", "| `match.py` | 10-65 s for 30-45 rows |"),
        ("media-method.md", "| `firstseen.py` | 5-50 s |"),
        ("media-method.md", "up to 1.5 minutes for `copy_move` on a 16-keyframe video"),
    ],
    # B-103 as amended by ADR-0030 section 9 (M6-17, B-242): the stop test is a copy that can
    # decide (`firstseen.py --stop-test` after each stage), and the run records one timeline.
    "B-103": [
        ("SKILL.md", "**Stop**\nwhen it prints `copies that can decide:` with a number"),
        ("SKILL.md", "The run's one recorded `firstseen.py` (without `--stop-test`)"),
        ("search-strategy.md", "The stop test is the summary line `copies that can decide:`"),
        ("search-strategy.md", "step 5 records the run's one timeline"),
    ],
    "B-114": [
        ("search-strategy.md", "The first 1,000 searches a month are free"),
        ("search-strategy.md", "a billing account is needed"),
        ("search-strategy.md", "`IRR_GOOGLE_VISION_API_KEY`"),
        ("search-strategy.md", "`IRR_TINEYE_API_KEY`"),
        ("search-strategy.md", "`IRR_FACTCHECK_API_KEY`"),
        ("search-strategy.md", "`api keys` line"),
    ],
    "B-115": [
        ("search-strategy.md", "the agent does not read the saved result page"),
        ("search-strategy.md", "only at the top of the screenshot"),
        ("search-strategy.md", "without its footer"),
    ],
    "B-147": [
        ("SKILL.md", "must be solved within 2 minutes"),
        ("search-strategy.md", "took 40-100 s and up to 5 tries"),
        ("search-strategy.md", "correct answers were rejected at first"),
        ("search-strategy.md", "`VERIFY_WAIT_S`, 120 s"),
    ],
    "B-148": [
        ("search-strategy.md", "found the copy the fact-check named in 1 of 5 cases"),
        (
            "search-strategy.md",
            "Use the agent's own browser tool (stages 3 and 4 of the procedure)",
        ),
    ],
    "B-180": [
        ("reading-results.md", "`unmatched_reason`"),
        ("reading-results.md", "A row decided near a limit decides nothing"),
        ("reading-results.md", "`NEAR_LIMIT_HOLD`"),
        ("evidence-for-agents.md", "Never name family `watermark` on an `observed` item"),
        ("evidence-for-agents.md", "stock-agency watermark"),
    ],
    "B-181": [
        ("media-method.md", "at most 400 candidate pictures (`MAX_MATCH_CANDIDATES`"),
        ("media-method.md", "every timeline made from one stays partial (`PARTIAL_TIMELINE`)"),
        ("media-method.md", "exits 2 as soon as one recorded fetch output changed"),
    ],
    "B-197": [
        ("search-strategy.md", "AFP and Africa Check answered 403"),
        ("search-strategy.md", "Use 3-5 words"),
        ("search-strategy.md", "Bing may ignore `site:` in a browser"),
        ("search-strategy.md", "The API and the Fact Check Explorer can list different reviews"),
    ],
    # M8-04 moved the weather terms from SKILL.md to media-method.md, step 7.
    "B-204": [
        (
            "media-method.md",
            "free for non-commercial use only (fewer than 10,000 calls a day, 5,000 an "
            "hour, 600 a minute, 300,000 a month; a site with ads or subscriptions is "
            "commercial)",
        ),
        ("media-method.md", '"Weather data by Open-Meteo.com"'),
        ("SKILL.md", "if the use is non-commercial, the weather"),
        (
            "reading-results.md",
            "fewer than 10,000 calls a day, 5,000 an hour, 600 a minute, 300,000 a month",
        ),
        ("reading-results.md", '"Weather data by Open-Meteo.com" (CC BY 4.0'),
    ],
    "B-273": [
        ("SKILL.md", "The verdict stays `UNVERIFIED` until `intake.py` has measured every subject"),
        ("SKILL.md", "a file Pillow cannot read (a video) needs exiftool"),
        ("SKILL.md", "a reading without exiftool does not count while the run holds one with it"),
        ("SKILL.md", "a skill update under a run asks for a new `intake.py` run (a new table)"),
    ],
    "I-017": [
        ("media-method.md", "look at the thumbnail or **every keyframe** intake made"),
        ("media-method.md", "there is no `--keyframe` option"),
    ],
    # M6-04: fixes found by the dogfooding sessions (task spec, "Decisions"), one entry per fix
    "M6-04 saved result page": [
        ("SKILL.md", "A search the person already ran comes first, since it uploads nothing"),
        ("SKILL.md", "Never open such a page or pick results out of it yourself"),
        ("search-strategy.md", "A result page **the person saved themselves**"),
        (
            "search-strategy.md",
            "imported with `revsearch.py import --engine <the engine they used>`",
        ),
    ],
    "M6-04 browser mode offline": [
        ("search-strategy.md", "then the script stops before searching and writes no record"),
    ],
    "M6-04 links record": [
        ("SKILL.md", "`fetch.py` refuses it (exit 2)"),
        ("SKILL.md", "the step ends with the links; say so in the report's limits"),
    ],
    "M6-04 timeline without a match record": [
        ("SKILL.md", "Skip the step when no match record exists"),
    ],
    "M6-04 sun check and crops": [
        ("SKILL.md", "cite the PNG named on `crop.py`'s `crop:` line"),
        ("SKILL.md", "on a crop that shows sky, sunlight or shadows"),
    ],
    "M11-09 a page that was not requested": [
        (
            "reading-results.md",
            "`robots_disallowed`: the site's rules do not let automated tools fetch this page. "
            "`robots_unreadable`: the site did not give its rules (it is down, slow, or answered "
            "with an error), so the page was not requested. This says nothing about what the site "
            "allows: report that the site could not be reached, never that it blocks or refuses.",
        ),
    ],
    "M6-04 printed paths": [
        ("SKILL.md", "the `<sha8>` in a name is not always the subject's"),
        ("media-method.md", "a timeline is named after its match record"),
    ],
    "M6-04 checklist and answer": [
        ("SKILL.md", "Keep this checklist in your working notes"),
        ("SKILL.md", "relay `report/answer.md` in the person's language"),
        ("SKILL.md", "Leave out the APIs when no key is set"),
    ],
    "M6-04 claims": [
        ("evidence-for-agents.md", '"this afternoon" 12:00-18:00'),
        (
            "evidence-for-agents.md",
            "The date a post was published is not a claim about the picture",
        ),
        ("evidence-for-agents.md", "**One claim per statement.**"),
        (
            "evidence-for-agents.md",
            "`EARLIER_COPY` is computed only for a target that is a `time` claim",
        ),
    ],
    "M6-04 round 2": [
        ("search-strategy.md", "`mkdir -p <run>/search/browser`"),
        ("search-strategy.md", "a new run has no `search/` yet"),
        ("search-strategy.md", "since `import` copies it into the run"),
        ("SKILL.md", "or in the answer (mode `strict`, which takes no text)"),
        ("evidence-for-agents.md", "a harbour, district or village 1-3 km"),
        ("evidence-for-agents.md", "an open generator watermark matched (`WATERMARK_AI`)"),
        ("evidence-for-agents.md", "unsigned metadata (EXIF time, GPS) agrees with a claim"),
    ],
    "M6-13 Git Bash pointer": [
        (
            "media-method.md",
            "On Windows Git Bash, prefix `board.py` calls with `MSYS_NO_PATHCONV=1`",
        ),
        ("media-method.md", "the board also reads the rewritten form and says so"),
    ],
    "M6-10 open notes and two-origin AI": [
        (
            "evidence-for-agents.md",
            "with supporting gate items from two distinct origins, at least one outside",
        ),
        (
            "evidence-for-agents.md",
            "Adding a supporting gate item never removes `AI_GENERATED`, except one carrying "
            "`NEAR_LIMIT_HOLD`",
        ),
        ("reading-results.md", "`open: C<n> (<kind>) is UNVERIFIED: ...` (every verdict)"),
        ("media-method.md", "each `missing:` and `open:` note of the verdict"),
        ("media-method.md", "The summary cuts each note at 400 characters"),
    ],
    "M6-15 answer and the one question": [
        ("SKILL.md", "keep the verdict word"),
        ("SKILL.md", "add no evidence and no other\nverdict"),
        ("SKILL.md", 'At most one line "Outside this check: ..."'),
        ("SKILL.md", "never contradicts the verdict"),
        ("SKILL.md", 'say "no reverse-search API key is set", never "no API\nkeys"'),
        ("SKILL.md", "I will also search the web for fact-checks by text; no picture is sent."),
        (
            "SKILL.md",
            "Only when `IRR_FACTCHECK_API_KEY` is set, say \"the web and Google's "
            'fact-check database"',
        ),
        ("evidence-for-agents.md", "board.py evidence withdraw"),
    ],
    "M6-14": [
        ("reading-results.md", "`archive_url_used`: the URL whose capture gave `archived_at`"),
        (
            "reading-results.md",
            "the earliest archived candidate that shows the subject, which can be a flagged row",
        ),
        ("reading-results.md", "To cite a copy, cite its own `/result/candidates/<i>` row"),
        (
            "evidence-for-agents.md",
            "to cite a copy, cite its own `/result/candidates/<i>` row "
            "and check its `class` and `near_threshold` first",
        ),
    ],
    "ADR-0027 sections 3, 6": [
        ("SKILL.md", "State the board's verdict and no other"),
        ("media-method.md", "{{quote:E<n>}}"),
        ("media-method.md", "negations included"),
        ("media-method.md", "at most 800 characters"),
        ("media-method.md", "What was checked"),
        ("media-method.md", "What the board decided and why"),
        ("media-method.md", "What is missing"),
        ("media-method.md", "The earliest copy"),
        ("media-method.md", "Limits"),
    ],
}


@pytest.mark.parametrize("item", sorted(PLACED))
def test_each_placed_backlog_item_is_where_it_is_named(item: str) -> None:
    for name, phrase in PLACED[item]:
        path = SKILL_MD if name == "SKILL.md" else REFERENCES / name
        assert _flat(phrase) in _flat(_text(path)), (item, name, phrase)
