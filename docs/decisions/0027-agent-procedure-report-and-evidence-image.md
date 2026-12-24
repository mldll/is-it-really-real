# 0027. Agent integration: `SKILL.md` as a checklist with one-level references, a report from a current verdict in three user-selectable modes, a settings file, an evidence image, and a crop tool

- Status: accepted
- Approved: maintainer, 2026-11-20 (M6-00, in the maintainer's session, group by group with a
  use case, the logic, options and the result before and after): sections 1, 2, 4, 5 and 6 and the
  current-verdict, intake, untrusted-text and search-notice parts of section 3 as recommended; the
  report's author changed from "templates only" to three modes with the agent's report as the
  default (section 3), selectable by the user through a general settings file (section 7)
- Amended: maintainer, 2026-12-08 (after the M7-06 runs; implemented by M7-10): section 6, the
  reply's length and the person rules
- Date: 2026-11-20
- Task: M6-00 (implemented by M6-01, M6-02, M6-03, M6-07, M6-08; exercised by M6-04 and M6-05)
- Stand: ADR-0001 (no model calls), ADR-0011 (output ledger), ADR-0019 section 9 (provider
  order, skip notice), ADR-0025 section 7 (uncited timelines), ADR-0026 section 5 (Open-Meteo
  credit); EVIDENCE-RULES sections 8 and 9
- Backlog: B-017, B-023, B-025, B-026 (with ADR-0028 Q1), B-034, B-041, B-046, B-048 (with
  ADR-0028 Q9), B-069, B-103, B-104, B-114, B-115, B-116, B-142, B-147, B-148, B-168, B-180,
  B-197, B-204, B-208

## Context

M0-M5 built every perceive-and-rank script and the board. Nothing yet tells an agent how to use
them in order, and nothing turns a verdict into something a person reads. `SKILL.md` is a
50-line stub with the hard rules; `references/` holds only `detector-plugins.md`; `report.py`
and `evidence.py` are planned (`docs/ARCHITECTURE.md`, "Script inventory").

Facts that shape the decision:

- **Agent Skills format** (Claude's skill authoring best practices, read 2026-11-20 at
  <https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices>; the open
  specification at `agentskills.io` did not resolve from the cloud session): `name` at most 64
  characters (lowercase letters, digits, hyphens), `description` at most 1,024 characters,
  written in the third person, saying what the skill does and when to use it; "Keep the SKILL.md
  body under 500 lines"; "Keep references one level deep from SKILL.md"; reference files over 100
  lines start with a table of contents; complex workflows give "a checklist that Claude can copy
  into its response and check off".
- **The procedure is long.** A full media run calls up to 13 scripts, and decisions sit between
  them: ADR-0019 section 9's provider order with its "found a copy" test, the split of a run that
  needs more than `MAX_MATCH_CANDIDATES` (B-181), the re-run of `match.py` and `firstseen.py`
  after every later fetch (B-099), and which evidence kind cites which file. In M3-08 and M5-07
  the maintainer drove these steps by hand; the misses were steps skipped or done out of order,
  not wrong script results.
- **The verdict file can be stale.** `board.py verdict` writes `report/verdict.json` only when
  `check` finds no violation; a refused `verdict` leaves the older file in place (B-034). Its
  `inputs` name `board.json` and every cited file with their sha256, but not the uncited
  timelines that the conflict check also reads (ADR-0025 section 7), so a hash comparison alone
  does not prove the file current.
- **External text reaches the report.** Claim texts and place names are the agent's words over
  untrusted context (B-023: control and format characters are accepted); `Evidence.quote` is page
  text (B-025); verdict notes quote fact-check pages (`FACTCHECK_MATCH`, B-208). Whoever reads
  `report.md`, a person or another agent, must not be steered by it (`CLAUDE.md` rule 6).
- **Crops have no tool.** `context.py sun --crop` and `observed` items need a picture of the area
  the agent looked at; today the agent cuts it however it can, and `observed` may cite any file
  (B-026).

## Decision

### 1. `SKILL.md` is a short checklist; the method lives in one-level references

`SKILL.md` stays under 300 lines (the 500-line limit leaves room for M8's claims mode, ADR-0002)
and holds, in this order:

1. Frontmatter: `name: is-it-really-real`; `description` (at most 1,024 characters, third person,
   with the trigger phrases of today's description, without "Under development" from M6-01 on);
   `license`; `compatibility` (Python 3.11+, uv, exiftool, ffmpeg; network for the search,
   fetch and archive steps, each allowed explicitly).
2. "Who does what" and "Hard rules" (kept; rule 6 gains the consent question of section 2).
3. "Before you start": `doctor.py` (what each line means for the run, the `api keys` line), the
   time to expect (B-069; per step, from `docs/VALIDATION.md`), and the one question of
   section 2.
4. "Procedure": a numbered checklist the agent copies into its answer and ticks, one line per
   step with the command and the condition to go on, each step pointing to the reference that
   explains it. The steps: (1) `board.py init` and the claims (B-017, B-041, B-048: every time,
   place and event statement of the claimed context becomes a claim of that kind, as precise as
   the context says, never `other`); (2) `intake.py`; (3) reverse search in ADR-0019 section 9's
   order (B-103), each provider followed by `fetch.py` and `match.py`, stopping at the first copy
   (B-116: `match.py`'s summary prints the number of copies); (4) fact-check search
   (`factcheck.py links`, `api` with a key, `fetch.py --candidates`, `match.py`); (5)
   `firstseen.py` once, after the last `match.py`; (6) `forensics.py` and `aigen.py`; (7) looking
   at the picture: crops with `crop.py` (section 5), `observed` items, `context.py sun` and
   `weather` when the context names a time and place; (8) the evidence items; (9) `board.py check`
   until it reports no violation, then `board.py verdict`; (10) `evidence.py`, then `report.py`;
   (11) the answer to the person (section 3).
5. "Recording evidence": the five kinds with their caps and what each may cite, and the strengths
   to use (a short table; the full rules in `references/evidence-for-agents.md`).
6. "Answer": what the reply in the conversation contains (section 3).
7. "References": one line per reference file, saying when to read it.

References, each linked from `SKILL.md` only (one level), each over 100 lines with a table of
contents:

| File | Content |
|---|---|
| `media-method.md` | every step of the checklist in full: commands with every option the agent needs, the decision between steps, what to do on each exit code, splitting a run over `MAX_MATCH_CANDIDATES` (B-181), when to re-run `match.py` and `firstseen.py` (B-099), keyframes (which frames to look at: all of intake's keyframes, I-017 stays parked) |
| `search-strategy.md` | the provider order and the consent question (B-103), the Google check and its tries (B-147), the agent's own browser tool, keys (B-114), what browser mode alone can and cannot show (B-148), saved result pages (B-115), fact-check search (B-197), crops and keyframes as search inputs |
| `reading-results.md` | what each script's result fields mean for the next step: copy classes, `unmatched_reason`, `near_threshold`, `NEAR_LIMIT_HOLD`, `PARTIAL_TIMELINE`, `archive_status`, the earliest copy, C2PA states, detector regions, sun rules, weather (B-180) |
| `evidence-for-agents.md` | kinds, caps, targets, origins, quotes, families, merges; the refusals and violations `board.py` gives and what each means; what never to do (an `observed` stock-agency watermark is not family `watermark`, B-180); claim precision (B-048) |
| `observation-checklist.md` | what to look at in the picture: dating, place and editing cues, the closed sun vocabulary, how to cut a crop, what an observation can and cannot show |
| `detector-plugins.md` | kept (M4-05); gains a table of contents (it is over 100 lines) |

`references/README.md` lists them. A test reads `SKILL.md` and every reference, checks the
frontmatter limits, the line counts, the tables of contents, that every linked file exists and no
reference links another reference, and that every `uv run ${CLAUDE_SKILL_DIR}/scripts/...`
command in them parses with that script's own argument parser (M6-01).

### 2. One question before any search

The consent question of ADR-0019 section 9 step 1 is asked once per subject, before step 3 of the
checklist, and is the only question of the run: the upload of `search/upload/<sha8>.jpg` (naming
the APIs whose keys are present and Bing), whether the person is at the screen for a Google check
(it may take several tries within 2 minutes, B-147), and whether the agent may search in the
person's own browser. `SKILL.md` gives the question's wording. A "no" to the upload skips
reverse search and the report says so (section 3).

### 3. The report is rendered from a current verdict, in one of three modes the user selects

`report.py --run RUN` writes `report/report.json` (`irr.report/1`) and `report/report.md` from
`board.json`, `report/verdict.json` and the files they cite.

**Modes** (setting `report`, section 7; recorded in `board.json` by `board.py init`, so one run
has one mode and the report states it):

| Mode | `report.md` | Default |
|---|---|---|
| `agent` | the fixed board header (below), then the agent's own report text (`report.py --text <draft.md>`; exit 2 without it), then the template sections 5-10 below as an appendix | yes |
| `noted` | the template report (sections 1-10), plus an "Agent's note" after section 4 (`--note <file>`, at most 800 characters, plain text, escaped like untrusted text, headed "The agent's reading; not part of the verdict") | |
| `strict` | the template report only: every sentence from a fixed template, the board, the verdict or a cited file (ADR-0004) | |

`report.json` is always the template report (with the agent's text or note, when given, as an
`agent` string), whatever the mode, so tools and the M7 benchmark read the same facts.

**Safeguards in `agent` mode** (decided by the maintainer on 2026-11-20):

- **Fixed board header**: the verdict, confidence, integrity status and every claim's status from
  `verdict.json`, followed by "The text below was written by the agent; the verdict above is the
  board's."
- **Wording check**: `report.py` refuses the draft (exit 1, nothing written, the offending words
  named) when it names another verdict than the board's: any canonical verdict or claim-status
  name other than the board's (`AUTHENTIC`, `AI_GENERATED`, `MANIPULATED`, `OUT_OF_CONTEXT`,
  `UNVERIFIED`; `SUPPORTED`, `CONTRADICTED` for a claim of another status), and any phrase of a
  closed per-verdict list (`data/report-verdict-terms.json`, English first: for example "verified
  authentic", "is genuine", "confirmed fake", "is AI-generated", "was manipulated", "is out of
  context", "is an old photo") that belongs to another verdict than the board's. A word list
  compared with the verdict, not a judgement of the text. Stated cost: a negated phrase of another
  verdict ("this is not AI-generated" under `UNVERIFIED`) is refused too, and the agent rephrases.
- **Page text in the draft**: the agent quotes page text only through placeholders
  `{{quote:E<n>}}`, which `report.py` replaces by the item's stored quote, escaped as untrusted
  text; raw HTML, images and links other than clean `http(s)` autolinks are removed from the
  draft, Unicode Cc and Cf stripped, the draft limited to 8,000 characters.

**Current verdict only (B-034).** `report.py` re-runs `check` and `derive_verdict` read-only (the
same functions `board.py verdict` uses) and compares the derived result with the stored
`report/verdict.json`: the `result` must be equal and every `inputs` hash must match the file
now. Missing, stale or different: exit 1, "run board.py verdict first", nothing written. The
uncited timelines are covered because they enter the derived result. `report.py` never writes
`verdict.json`: one writer per file.

**No intake re-run (B-046).** `report.py` and `verdict` do not re-run `intake.py`: the intake
record is a traced output whose bytes the ledger pins, and a re-run on another machine or skill
version would differ for reasons that are not tampering (exiftool version, the C2PA reading date,
SCRIPT-CONTRACT section 7). The remaining gap, a record made without exiftool (B-067), is closed
in the predicate (ADR-0028 Q2), not by re-running.

**Sections of `report.md`**, in this order (the JSON holds the same data):

1. **Verdict**: one sentence from a fixed template per verdict and confidence (for example
   `OUT_OF_CONTEXT`, medium: "The picture is real but older than claimed: the cited evidence
   meets the rules for a contradicted time claim."), then the integrity status and each claim's
   status. Every template ends with what the verdict does not mean (the `VerdictReport`
   docstring's wording).
2. **Claimed context**: the context as given (untrusted, quoted) and the claims `C<n>` with
   kind, text, value and status.
3. **Why**: the deciding gate uses (tag, items, origins, corroboration), then the notes
   (`conflict:`, `predicate error:`, `CONTEXT_CONTRA`, `FACTCHECK_MATCH`, `not counted:`), the
   secondary findings.
4. **What is missing** (for `UNVERIFIED`, and for any claim not `SUPPORTED`): the verdict's
   `missing:` notes, each followed by the fixed hint of what would settle it.
5. **Earliest copies**: for each cited `irr.firstseen/1` record, its `NEAR_DUP`-class
   candidates sorted by date (archived time, URL and domain, match class, whether it is the
   earliest copy, credits and AI statements as untrusted text), and the B-100 copies the verdict
   read.
6. **Evidence**: one row per item: ID, target, direction, kind, strength (requested and
   clamped), origin, family, gate tags (counted or `not counted` with the reason), the cited file
   (a relative link) and pointer, `why` (the agent's words, marked so), `quote` (untrusted). For
   a cited `irr.match/1` row: its class, `unmatched_reason` and `near_threshold`, with the fixed
   sentence "a row decided near a limit decides nothing" (B-180).
7. **Searches run** (B-104, B-148): every reverse-search record of the run (engine, mode
   `links`, `api`, `browser` or `import`, status, candidates, copies found among them) and every
   fact-check record. A search **ran** when a record of mode `api`, `browser` or `import` ended
   with a usable answer (candidates or `no_results`); a `links` record (search links only) and a
   failed search (`blocked`, `timeout`, `unavailable`, `parse_failed`, `consent`, an API error)
   are listed but did not run. When no search ran, ADR-0019 section 9's skip notice in its exact
   words, with the reason `report.py --search-skipped declined|no-provider|failed` gives; the
   flag is then required (exit 2 without it, so a forgotten flag cannot state a false reason),
   and `failed` is accepted only when the run holds a failed search. When every search that ran
   was browser mode and no copy was found, the fixed sentence "Only the engines' default views
   were searched; they show mostly similar pictures, so an earlier copy may exist that this search
   did not find." (B-148, ADR-0028 Q10).
8. **Evidence image**: `report/evidence.jpg` when `report/evidence.json` is a recorded output
   whose inputs are current (section 4), else a line saying it was not made.
9. **Credits and limits**: "Weather data by Open-Meteo.com" with the link to
   <https://open-meteo.com/> when the run holds an `irr.weather/1` record (B-204, ADR-0026
   section 5), the C2PA and IPTC data credits when cited, and the fixed limits paragraph.
10. **Run**: run ID, skill version, board revision, the sha256 of `verdict.json`.

**Untrusted text (B-023, B-025, B-142, B-208).** In `report.json` every string that is not the
skill's own (claimed context, claim texts and place names, `why`, quotes, page credits and
statements, URLs, notes that quote a page) is an object `{"text": ..., "untrusted": true}`, or
`{"text": ..., "agent": true}` for the agent's own words (`why`, claim texts). Before it is
stored, each has control and format characters (Unicode Cc and Cf) removed, whitespace collapsed
and length bounded as `board.py show` does. In `report.md` such text is never Markdown: it is
escaped (`\`, `` ` ``, `*`, `_`, `[`, `]`, `<`, `>`, `#`, `|`, and a leading `-`, `+`, `!` or
digit-dot), shown in a quote block or a table cell, and a URL is shown as an autolink only when
it is an `http`/`https` URL without whitespace, else as escaped text. The note texts of
`FACTCHECK_MATCH` and the conflict reasons are re-worded where they say more than the predicate
checks (B-142: "an attributed earliest copy says a person's capture" becomes "the earliest copy
carries a credit").

### 4. The evidence image is a recorded output of fixed panels

`evidence.py --run RUN` writes `report/evidence.jpg` and its record `report/evidence.json`
(`irr.evidence/1`, inputs: `verdict.json` and every file a panel shows, with their sha256). It
draws only what the board cites, in fixed panels, each labelled from the files, never from agent
text:

1. the subject (or the keyframe a cited match row compares) next to the earliest cited copy, with
   each one's date and domain, and the match class;
2. for a cited `edited` row, its difference mask over the copy, regions outlined;
3. a timeline strip: every `NEAR_DUP`-class copy of the cited timelines on a date axis, the
   claimed time interval shaded;
4. the forensic maps and regions of cited `detector` items, labelled "detector: not decisive"
   (`copy_move` boxes grown by the keypoints' sizes, B-168);
5. the crops cited by `observed` and `computed` (sun) items, with their box on the subject.

A panel without cited material is left out; with none at all, exit 1 "nothing to draw" and no
file. Text is drawn with Pillow's built-in bitmap font (`ImageFont.load_default_imagefont()`,
ASCII; other characters as `?`, URLs shown by domain), so no font file is needed; the size is
fixed (1600 px wide, height by panel count); JPEG quality 90. The image is for people: the board
never cites it (`irr.evidence/1` is a board-output schema, like `irr.verdict/1`).

*Amended in M6-16 (decided by the maintainer in M6-11, G7 and G16, from the M6-05 runs):* panels
are numbered 1..n in the order drawn, never by their fixed place; the subject panel comes first
whenever another panel is drawn (the board's first subject file when no match is cited), and
without a copy the subject is drawn at its fitted size with its labels beside it, never next to
an empty box; a claim's window is labelled in the offset the claim was given in
(`Claim.offset`), UTC in a note; two panels join after the subject: the **compared picture**
(a fetched picture under `pages/images/` that a cited crop was cut from, next to the subject,
with the crops' boxes) and the **signature** (text from the intake record of each C2PA tag that
decides the verdict or the integrity status: state, signer, signature time, source types; the
signer's names are certificate text, drawn but recorded in `irr.evidence/1` only as untrusted text).

### 5. `crop.py` cuts crops and zooms

`crop.py --run RUN --from FILE --box X,Y,W,H [--zoom N]` cuts a box from a picture in the run
(a subject copy, a keyframe, a fetched image; in the oriented pixels a person sees) into
`crops/<sha8 of source>-<x>-<y>-<w>-<h>[-z<N>].png` (metadata-free PNG, nearest-neighbour zoom
2-8) and records `crops/crop-<sha8>.json` (`irr.crop/1`: source path and sha256, box, zoom, the
crop's sha256 and size). `observed` items and `context.py sun --crop` cite the PNG; the evidence
image draws the box. A crop shows where the agent looked, not what is there.

### 6. The answer in the conversation

After `report.py`, the agent's reply gives: the verdict sentence and confidence as the report
states them, at most five lines of the deciding evidence and what is missing, the earliest copy
if any, the evidence image, and the paths of `report.md` and the run. It describes media, not
people (hard rule 7), and quotes no untrusted text outside a quote.

Amendment (maintainer, 2026-12-08, after the M7-06 runs, where 17 of 21 replies went past
`answer.md`'s five lines and one reply's "Outside this check" line reported what other sources said
about the person shown): the reply has at most eight lines besides the verdict line and the paths,
built from `answer.md` with no evidence beyond the board's (the detail is in the report), plus the
one optional "Outside this check" line, which is about the picture and its context, never about
what a person did, their reputation or legal matters, even when a source says it. Neither the reply nor the agent's report text
adds information about a private person (name, identity, account, other details) beyond what the
claim or post contains; a public figure may be named as the claim or the review names them, and a
person not clearly public counts as private. `answer.md` itself is unchanged (3 evidence and 2
missing lines). Wording: `SKILL.md`, "Answer"; `references/media-method.md`, "Writing the report".

### 7. One settings file for the skill, outside the skill folder

The Agent Skills format has no configuration mechanism (`metadata` and `compatibility` are
informational; Claude Code's skill docs and settings docs, read 2026-11-20 at
<https://code.claude.com/docs/en/skills> and <https://code.claude.com/docs/en/settings>, offer
arguments, `env` in `settings.json` and on/off overrides, all Claude Code only), and the skill
folder is replaced on every update (`npx skills add`, M7-03). The skill must work the same under
any agent, so the scripts read the settings, following "provide a default (with escape hatch)"
(Claude's skill authoring best practices):

- **File**: TOML (read with the standard library's `tomllib`), one table per mode (`[media]`,
  later `[claims]`), the first key `report` (`agent`, `noted`, `strict`); a general file for
  every later user setting, each key documented in `SKILL.md` with its default. Unknown keys and
  values are exit 2 naming the file and line, so a typo never silently falls back.
- **Sources, first found wins**: (1) the run's own choice, passed by the agent when the person
  says so in the conversation (`board.py init --report strict`) or, in Claude Code, given as an
  argument (`/is-it-really-real strict`); (2) the environment variable `IRR_REPORT` (per agent:
  each agent's own settings, e.g. `env` in Claude Code's `settings.json`); (3) the project file
  `irr.toml` in the working directory; (4) the user file `~/.config/is-it-really-real/config.toml`
  (`$XDG_CONFIG_HOME` when set; `%APPDATA%\is-it-really-real\config.toml` on Windows); (5) the
  default.
- **Recorded per run**: `board.py init` resolves the settings once and records each value with
  its source in `board.json`; later scripts read the run's values, never the files again, so a
  run's behaviour cannot change halfway.
- **Visible**: `doctor.py` prints each setting, its value and its source (`report: noted
  (IRR_REPORT)`).
- The settings choose presentation and procedure only, never a rule: no setting changes a cap,
  gate, tag or verdict (`docs/EVIDENCE-RULES.md` stays the only source).

## Consequences

- An agent follows one checklist, and the report can be compared across agents: the same board
  and `verdict.json` give the same `report.json` `result` (no wall-clock values in it; the
  verdict file's own hash changes with each `board.py verdict`).
- In the default `agent` mode the report reads as the agent wrote it, under the board's own
  header, and cannot name another verdict than the board's; `strict` gives the report that says
  nothing the board did not allow, for material that will be forwarded or published.
- A settings file and its loader (`irr_common/settings.py`, M6-08) become part of the skill; every
  later user setting goes there.
- `report.py` costs a full `check` (seconds on a large run) and refuses a stale verdict, which
  makes "re-run `board.py verdict`" a frequent hint.
- Two new schemas (`irr.report/1`, `irr.evidence/1`) are board outputs: never evidence. The
  list of board-output schemas in EVIDENCE-RULES section 4 changes, so M6-02's and M6-03's PRs
  wait for the maintainer.
- A new script (`crop.py`) and a new run folder (`crops/`).

## Alternatives considered

- **Templates only as the one mode** (recommended in the first draft): the safest, but formal;
  the maintainer chose the agent's report as the default with the safeguards of section 3 and
  kept templates as the `strict` mode.
- **The agent's report without safeguards**: the most readable, but a manipulated or mistaken
  agent could state another verdict than the board's in the file people forward.
- **Configuration through each agent's own features** (Claude Code arguments or settings only):
  would not work under other agents, and settings in the skill folder are lost on update.
- **`report.py` runs `verdict` itself** (B-034's second option): one command fewer, but then two
  scripts write `verdict.json`, and a refused verdict would be hidden inside `report.py`.
- **`report.py` re-runs `intake.py`** (B-046): see section 3; machine- and version-dependent, and
  slow.
- **One big `SKILL.md`** with every command: over 500 lines, loaded in full every time; the
  best-practice limit exists because long skills are followed worse.
- **An HTML report**: richer, but a second renderer to keep safe against untrusted text;
  Markdown with escaping and a picture is enough for M6. Reconsider in M7 with users.
- **Durable links in the report** (I-008, Save Page Now): stays parked. The report links the
  run's own copies and the original URLs; publishing every URL to a public archive is a privacy
  choice for the person, and nothing in the verdict needs it.

### Amendment (2026-12-14, M8-01): claims mode is milestone M9

The maintainer moved claims mode from milestone M8 to M9 on 2026-12-11. M8 is now the open
judgement mode (ADR-0035) and M10 the optional MCP server. "M8's claims mode" in section 1
reads M9's; the decision is otherwise unchanged.

### Amendment (2026-12-14, ADR-0035): the open judgement mode

Decided by the maintainer on 2026-12-14 ([ADR-0035](0035-open-judgement-mode.md), "Amendments to
earlier decisions"; implemented by M8-02 to M8-04).

- **Section 2:** every question is asked at the start, before `board.py init`: the judgement
  when nothing set it, then the upload question (ADR-0035 section 1).
- **Section 3:** the open header and wording check (ADR-0035 section 5).
- **Section 6:** the free answer (ADR-0035 section 5).
- **Section 7:** a setting chooses which verdict is the answer and still changes no rule.

### Amendment (2026-12-24): the optional MCP server is milestone M12

The first amendment of 2026-12-14 names M10 for the optional MCP server. The maintainer moved it to M12 on 2026-12-24.
The decision is otherwise unchanged.
