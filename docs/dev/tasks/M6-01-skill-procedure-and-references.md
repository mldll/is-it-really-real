# M6-01: `SKILL.md` media procedure and references

- Status: done
- Tags: none
- Depends on: M6-00, M6-02, M6-03, M6-06, M6-07, M6-08
- Read first: `docs/decisions/0027-agent-procedure-report-and-evidence-image.md` sections 1, 2
  and 6; ADR-0019 section 9; ADR-0028 (as answered); `docs/ARCHITECTURE.md` (data flow, run
  directory, inventory); `docs/EVIDENCE-RULES.md` sections 2-5 and 8; `docs/VALIDATION.md` (times,
  what the engines found); `docs/DATA-SOURCES.md` (keys, Open-Meteo terms);
  `skills/is-it-really-real/SKILL.md`, `references/`; every script's `--help`;
  <https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices>

## Goal

An agent that has only the skill folder can take a picture or video and its claimed context
from intake to the report and its answer, asking the person one question, with every command and
decision written down. The method is a checklist in `SKILL.md` and one level of references, and a
test keeps every command in them valid.

## Deliverables

- `skills/is-it-really-real/SKILL.md` rewritten as ADR-0027 section 1 sets out (under 300 lines;
  the frontmatter `description` without "Under development"; the "Procedure" checklist; the one
  question of section 2 with its wording; the answer of section 6).
- `references/media-method.md`, `search-strategy.md`, `reading-results.md`,
  `evidence-for-agents.md`, `observation-checklist.md` (each with a table of contents);
  `references/README.md` (the file list, without "planned").
- Backlog content, each placed as named:
  - B-017, B-041, B-048 (`SKILL.md` step 1, `evidence-for-agents.md` "Claims"): turn every time,
    place and event statement into a claim of that kind (never `other`), as precise as the
    context says; without one, `AUTHENTIC` is impossible; an item of strength 1 is neither a gate
    nor an independent origin; the `WIDE_CLAIM` warning.
  - B-069 (`SKILL.md` "Before you start"): times per step from `docs/VALIDATION.md` (intake 2-3 s
    per photo, 5-6 s for a 30 s 1080p video; browser search 15-23 s Bing, 53-115 s Lens; fetch
    2-5 minutes for two engines; match 10-65 s; firstseen 5-50 s; forensics 2 s per method per
    photo, up to 1.5 minutes for `copy_move` on a 16-keyframe video).
  - B-103 (`SKILL.md` step 3, `search-strategy.md`): ADR-0019 section 9's order as amended, the
    "found a copy" test, `firstseen.py` once at the end, the skip notice.
  - B-114 (`search-strategy.md` "Keys"): getting a Google Cloud Vision key (first 1,000 searches
    a month free, a billing account needed, `IRR_GOOGLE_VISION_API_KEY`), a TinEye key
    (`IRR_TINEYE_API_KEY`, prepaid), the Fact Check Tools key (`IRR_FACTCHECK_API_KEY`), and
    `doctor.py`'s `api keys` line.
  - B-115 (`search-strategy.md`; `browsersearch.py`): the saved result page is not read by the
    agent; it reads the candidate list (the `irr.revsearch/1` record) and, if it must look, only
    the top of the screenshot. Code: `browsersearch.py` drops the page footer (Google's location
    line) and known session-token attributes from the saved HTML before writing it, as
    `scripts/dev/trim_result_page.py` does for fixtures; the recorded parser results stay equal
    on every saved fixture page (test).
  - B-116 (code, `match.py`): the stdout summary prints the number of copies (rows above
    `different`, per class) and "no copy found" when none, so the agent reads ADR-0019's
    trigger from the summary.
  - B-147 (`SKILL.md` question, `search-strategy.md`): the Google picture puzzle appeared on every
    visible search, took 40-100 s and up to 5 tries, and correct answers were rejected at first;
    the person is told before the Lens step. `VERIFY_WAIT_S` stays 120 s (the maintainer may
    decide otherwise at M6-05).
  - B-148 (`search-strategy.md`): what browser mode alone can show (ADR-0028 Q10).
  - B-180 (`reading-results.md`, `evidence-for-agents.md`): `unmatched_reason`, `near_threshold`,
    `NEAR_LIMIT_HOLD`; an `observed` item about a visible stock-agency watermark never names
    family `watermark`.
  - B-181 (`media-method.md`): more candidates than `MAX_MATCH_CANDIDATES`: split `match.py`
    calls, knowing every split timeline stays partial (`PARTIAL_TIMELINE`); `match.py` without
    `--fetch` exits 2 when a recorded fetch output changed.
  - B-197 (`search-strategy.md` "Fact-check search"): review pages behind bot protection (AFP and
    Africa Check answered 403) never reach `FACTCHECK_MATCH`; short queries (3-5 words) and
    several phrasings; Bing may ignore `site:` in a browser; the API and Fact Check Explorer can
    list different reviews.
  - B-204 (`SKILL.md` "Before you start", `reading-results.md`): Open-Meteo's terms (free for
    non-commercial use only: fewer than 10,000 calls a day, 5,000 an hour, 600 a minute; a site
    with ads or subscriptions is commercial) and the CC BY credit the report carries.
  - I-017 step 1: the agent looks at every keyframe intake made and runs `forensics.py` on all
    of them; no `--keyframe` option (the idea stays parked).
- Settings and the report (ADR-0027 sections 3 and 7): `SKILL.md` "Settings" lists every
  setting of `irr_common/settings.py` with its default and the five sources (the documentation
  lines copied from the setting table: one source, tested), and tells the agent to pass
  `board.py init --report <mode>` when the person names a mode in the conversation (in Claude Code
  also as the argument `/is-it-really-real <mode>`), and never to change a setting the person did
  not ask for. "Answer" and `references/media-method.md` "Writing the report" give, for `agent`
  mode, the draft's structure (what was checked, what the board decided and why, what is missing,
  the earliest copy, limits), the `{{quote:E<n>}}` placeholders for page text, and the rule that
  the draft states the board's verdict and no other (the wording check refuses a draft that names
  another, negations included); for `noted` mode, the note's purpose and 800-character limit.
- Tests `tests/test_skill_docs.py`.

## Interface

`SKILL.md` frontmatter: `name: is-it-really-real`; `description` at most 1,024 characters,
third person, naming photos and videos, "is this real", "is this AI", "is this really from
<event>", "where did this first appear"; `license: MIT`; `compatibility` as today plus "network
for search, fetch and archive steps".

Commands appear as `uv run ${CLAUDE_SKILL_DIR}/scripts/<name>.py <args>` in fenced `bash` blocks,
placeholders in angle brackets (`<run>`, `<sha8>`), which the test replaces with valid values.

## Acceptance criteria

1. `SKILL.md` has valid YAML frontmatter: `name` matches `^[a-z0-9-]{1,64}$`, `description` is
   1-1,024 characters and contains no "Under development"; the body is under 300 lines and has no
   `TODO`.
2. Every file under `references/` except `README.md` is linked from `SKILL.md`, no reference links
   another reference file, every reference over 100 lines starts with a table of contents whose
   entries are its `##` headings (`detector-plugins.md` gains one), and every relative link resolves inside the skill folder (nothing
   outside it, `CLAUDE.md` rule 8).
3. Every `uv run ${CLAUDE_SKILL_DIR}/scripts/<name>.py ...` line in `SKILL.md` and the references
   names an existing script and parses with that script's argument parser (placeholders replaced;
   the test imports each script's `build_parser`, or runs `--help`-free parsing through the
   module's parser function).
4. The checklist names every script of the inventory except `keyframes.py` (run by `intake.py`)
   and `doctor.py` (in "Before you start"), in the order of ADR-0027 section 1, and the consent question names the upload copy, the
   APIs, Bing, the Google check and the person's own browser.
5. The skip notice in `SKILL.md` equals ADR-0019 section 9's words and `report_text.py`'s (one
   source: the test compares them).
6. `match.py`'s summary prints the copy count per class and "no copy found" (B-116; summary
   tests).
7. A saved browser page loses its footer and session-token attributes; parsing every saved
   fixture page gives the same candidates as before (B-115).
8. Every setting of the settings table appears in `SKILL.md` "Settings" with its default and
   documentation line (generated text compared with the table).
9. Each placed backlog item above appears where it is named (a test searches for a key phrase of
   each, so the content cannot be dropped silently).

## Out of scope

Claims mode (M8); README and installation (M7); translations; new rules (ADR-0028 is M6-06).

## Decisions

- **Copy count (B-116).** `match.py` prints `copies: <n> (<class> <k>, ...; <m> near a limit)`
  or `copies: no copy found (no row above different)`, counted by class as ADR-0019 section 9's
  stopping test defines a copy; rows near a limit are counted and named, since the stopping
  test is by class, not by gate tag.
- **Saved page cleaning (B-115).** `irr_common/result_page.py` (stdlib) cuts `<footer>` and the
  trimmer's `DROP_IDS` containers with all they hold, and the closed list of token attributes
  `data-ved`, `data-ei`, `data-ig`, `ping`, `nonce`, out of the raw HTML; every other byte is
  kept, so the parsers see the page unchanged (tested on every fixture page, clean and with a
  footer added). An element never closed is kept rather than cutting to the end of the page
  (the Lens results sit in scripts after the footer). Scripts are not touched (the Lens parser
  reads them). The trimmer imports the container list (one source). The screenshot is kept as
  taken; `search-strategy.md` tells the agent to look only at its top.
- **`doctor.py`'s parser.** `--network`, `--json` and `--offline` moved from `main` into
  `build_parser`, so the docs test parses doctor commands like every other script's.
- **`detector-plugins.md`** runs its example as `uv run ${CLAUDE_SKILL_DIR}/scripts/aigen.py`
  (was `uv run scripts/aigen.py`), so the command test covers it.
- **Strengths.** `SKILL.md` and `evidence-for-agents.md` give ranges per kind (computed 10-20 for
  exact records, read 3-5, observed 2-3, inferred 1.5-2, detector 1.5-3), taken from the
  walkthrough and the regression case; M6-05 counts the strengths agents use (B-019).
- **Draft headings.** `media-method.md` "Writing the report" gives the agent-mode draft five
  headings in ADR-0027 section 3's order (what was checked, what the board decided and why,
  what is missing, the earliest copy, limits).
- **The one question** is asked after intake (step 2), before step 3, so `doctor.py`'s key line
  and the upload copy's name are known; its wording is in `SKILL.md`.
- **YAML frontmatter** is checked without a YAML library: each line `key: value`, a plain
  scalar with no `: ` or ` #` and no indicator character first (no PyYAML in the project).

## Outcome

`SKILL.md` is a 250-line checklist (frontmatter, hard rules, "Before you start" with times, the
Open-Meteo terms and the one question, the settings table from `settings.documentation_rows()`,
11 steps with commands, evidence kinds, the answer); five new references with tables of
contents, `detector-plugins.md` with one. Code: `match.py`'s `copies:` line (B-116),
`irr_common/result_page.py` used by `browsersearch.py` (B-115), `doctor.py`'s options in
`build_parser`. `tests/test_skill_docs.py` holds criteria 1-5, 8 and 9 (every command parsed by
its script's parser); `tests/test_result_page.py` criterion 7. No deviation from the spec.

## Follow-ups

- (M6-05) Check on live saved pages that `result_page.clean` loses no result: every fixture was
  trimmed, so no test shows that live Google Lens data never sits inside `#fbar` or `#sfooter`.
  Option: `browsersearch.py` compares `parse(raw)` with `parse(cleaned)` and warns on a
  difference (reviewer, non-blocking).
- (any) The references name each other in prose ("see `search-strategy.md`") without links;
  acceptance criterion 2 covers links only. Reconsider if M6-04's dogfooding shows agents
  reading nested references.
