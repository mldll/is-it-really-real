# Media method

Every step of the `SKILL.md` checklist in full: the commands with the options an agent needs,
the decision between steps, and what to do on each exit code. Read it once before step 1.

## Contents

- [Running the scripts](#running-the-scripts)
- [Time per step](#time-per-step)
- [Step 1: board and claims](#step-1-board-and-claims)
- [Step 2: intake](#step-2-intake)
- [Step 3: reverse search](#step-3-reverse-search)
- [Step 4: fact-check search](#step-4-fact-check-search)
- [Step 5: timeline](#step-5-timeline)
- [Re-running match and timeline](#re-running-match-and-timeline)
- [More candidates than one match call takes](#more-candidates-than-one-match-call-takes)
- [Step 6: pixel signals](#step-6-pixel-signals)
- [Step 7: looking at the picture](#step-7-looking-at-the-picture)
- [Step 8: evidence](#step-8-evidence)
- [Step 9: check and verdict](#step-9-check-and-verdict)
- [Step 10: evidence image and report](#step-10-evidence-image-and-report)
- [Writing the report](#writing-the-report)
- [Exit codes](#exit-codes)

## Running the scripts

- Run each script as `uv run ${CLAUDE_SKILL_DIR}/scripts/<name>.py`; the first call of a
  script installs its dependencies, later calls start in about a second.
- Only `board.py init` creates a run; every other script takes `--run <run>`, the folder `init`
  printed (`run: .../irr-runs/<timestamp>-<sha8>`). Paths in arguments and records are relative
  to it.
- Each script prints a short summary and its output path last (`-> <path>`); the full result
  is the JSON envelope there. Read the summary first and the JSON only where the summary points.
  Copy that path into the next command: the `<sha8>` in a name is not always the subject's (a
  timeline is named after its match record, a fact-check record after its query).
- `--out` chooses another output path inside the run. Never point it at `board.json`, under
  `.irr/`, `report/` (except `report.py` and `evidence.py`) or at another script's output: it
  is refused (exit 4).
- `--offline` (or `IRR_OFFLINE=1`) uses cached and recorded answers only.
- Network: `revsearch.py api`, `browsersearch.py`, `fetch.py`, `firstseen.py`, `factcheck.py
  api` and `context.py weather` use it; ask for network access before step 3 if the agent's
  sandbox needs it. Nothing else does.

## Time per step

Measured on real files (Windows, visible runs; a container was faster for intake):

| Step | Time |
|---|---|
| `intake.py` | 2-3 s per photo, 5-6 s for a 30 s 1080p video |
| `browsersearch.py` | 15-23 s with Bing; 53-115 s with Google Lens, mostly the Google check |
| `fetch.py` | 2-5 minutes for the candidates of two engines (one request per second per host) |
| `match.py` | 10-65 s for 30-45 rows |
| `firstseen.py` | 5-50 s |
| `forensics.py` | 2 s per method per photo; up to 1.5 minutes for `copy_move` on a 16-keyframe video |

Tell the person before a step that takes minutes.

## Step 1: board and claims

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/board.py init --run irr-runs --subject <file> --context "<claimed context>"
uv run ${CLAUDE_SKILL_DIR}/scripts/board.py init --run irr-runs --subject <file> --context "<claimed context>" --report <mode>
uv run ${CLAUDE_SKILL_DIR}/scripts/board.py init --run irr-runs --subject <file> --context "<claimed context>" --judgement <judgement>
```

- `--subject` is the picture or video as the person gave it. Give a second `--subject` only for
  another file of the same picture (a screenshot and the full-size original); a post with two
  pictures is two runs. The files are copied read-only into `input/`.
- `--context` is the text the media was shared with, verbatim (at most 2,000 characters). It is
  stored as untrusted text.
- `--report <mode>` only when the person named a mode in this conversation (or as the skill's
  argument); otherwise the settings decide (`SKILL.md`, "Settings").
- `--judgement <judgement>` only when the person answered the judgement question, or the
  settings-conflict question, at the start. On `open` with a `report` setting of `noted` or
  `strict`, `init` makes the run's report `agent` and prints the value it overrode. Exit 2:
  `--judgement open` with `--report noted` or `strict`, or a conflict of the settings that the run
  did not settle (ask the question at the start). When the person names the report mode `noted`
  or `strict` in the conversation while the judgement is `open` (also by default), that is the
  same conflict: ask the settings-conflict question at the start, and pass `--judgement strict`
  with `--report <mode>` when they keep the strict judgement.
- Then one `board.py claim add` per statement (`evidence-for-agents.md` gives the rules,
  `SKILL.md` step 1 the examples). `board.py show --run <run>` prints the board.

Exit 2: the run already has a board, an unreadable file, a context over the limit.

## Step 2: intake

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/intake.py --run <run>
```

Measures every subject file: hashes, type, size, metadata and AI declarations (exiftool, else
Pillow with fewer fields), the C2PA store validated offline, the JPEG fingerprint, a thumbnail,
and for a video its keyframes (`intake/keyframes/<sha8>/kf-NNNN.png`). Read `intake/intake.md`
(untrusted strings are marked) and look at the thumbnail or **every keyframe** intake made:
they are the pictures every later step compares.

- Run it once on all files. Never re-run it with `--file` onto the same output: a narrower
  record cannot replace the one of every file (exit 4); write it to another `--out`.
- Exit 3 without ffmpeg for a video (`--no-keyframes` measures without keyframes, but then
  match, forensics and the watermark check have nothing to read).

Nothing is asked here: the questions were asked at the start (`SKILL.md`, "Before you start").
In an open run, read `open-mode.md` before step 3.

## Step 3: reverse search

The stages, the stop test ("copies that can decide") and the agent's own browser are in
`search-strategy.md`, "The procedure". Each stage is followed by `fetch.py` on its records and
`match.py` over every fetch output, and the Bing and Google Lens stages by
`firstseen.py --stop-test` on that match record (it records nothing):

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/revsearch.py api --run <run> --engine tineye --allow-upload
uv run ${CLAUDE_SKILL_DIR}/scripts/fetch.py --run <run> --candidates search/revsearch-tineye-<sha8>.json
uv run ${CLAUDE_SKILL_DIR}/scripts/fetch.py --run <run> --candidates search/browsersearch-bing-<sha8>.json --top 25
uv run ${CLAUDE_SKILL_DIR}/scripts/match.py --run <run>
uv run ${CLAUDE_SKILL_DIR}/scripts/firstseen.py --run <run> --match match/match-<sha8>.json --stop-test
```

- `fetch.py --candidates` fetches the top 20 candidates (`--top`, at most 50) and, for a
  candidate that names only a page, up to 4 of that page's pictures (`--page-pictures`, 0-8).
  Each call writes a new `pages/fetch-<sha8>.json` (a repeated call `-2`, `-3`); it never
  replaces one.
- `match.py` without `--fetch` compares every recorded fetch output of the run, so its record
  covers the run. Its `copies:` line counts copies by class; it is not the stop test.
- `firstseen.py --stop-test` on that record prints `copies that can decide:`. A number (a
  near-duplicate copy, not near a limit, archived more than 24 hours before the claimed time):
  the search stops. Without a time claim value it is always "none". "none": the next stage runs (Google Lens in the person's own browser or in the
  window, then the own browser's further views).
- A stage that failed (exit 3) is retried once in the same run when a retry can help (not for
  a missing key or browser); never start a new run for it.
- A video is searched by its first keyframe; when the claimed scene is in a later one, crop it
  (`crop.py --from intake/keyframes/<sha8>/kf-0003.png ...`) and say so in the report: the
  search providers take the subject's upload copy, so a later keyframe is searched through the
  agent's own browser tool or by hand (`revsearch.py import`).

## Step 4: fact-check search

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/factcheck.py links --run <run> --query "<query>" --language en
uv run ${CLAUDE_SKILL_DIR}/scripts/factcheck.py api --run <run> --query "<query>"
uv run ${CLAUDE_SKILL_DIR}/scripts/factcheck.py api --run <run> --image-url <url>
uv run ${CLAUDE_SKILL_DIR}/scripts/factcheck.py import --run <run> --results <results.txt>
uv run ${CLAUDE_SKILL_DIR}/scripts/fetch.py --run <run> --candidates factcheck/factcheck-<sha8>.json
uv run ${CLAUDE_SKILL_DIR}/scripts/match.py --run <run>
```

Step 4 runs in every run, also when a review came through reverse search. `links` writes
search links (no key, no network) for a person or the agent's browser tool; `api` asks Google's
Fact Check Tools index with `IRR_FACTCHECK_API_KEY`. The agent's own web search tool also
searches for reviews of the claim by text (3-5 word queries in the claim's language and in
English; `search-strategy.md`, "Fact-check search"), and the addresses of the review pages it
finds are recorded with `factcheck.py import` (a fact-check record, not a reverse search).
`--image-url` takes
only the image URL of a copy a search engine found (a `NEAR_DUP`-class row of a match record);
any other URL is refused (exit 4), since it could be a private link to the subject. Review
pages found by hand go in a results file through `factcheck.py import` and the same `fetch.py`
and `match.py` calls. A review counts through its page's pictures, including a
picture only its ClaimReview markup names. Query advice: `search-strategy.md`, "Fact-check
search".

## Step 5: timeline

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/firstseen.py --run <run> --match match/match-<sha8>.json
```

The run's one recorded `firstseen.py` (without `--stop-test`), after the last `match.py` of
steps 3 and 4, on the record that call printed; it is the timeline to cite. Step 3's stop tests
record nothing. Never record a stage's timeline: every recorded timeline stays a latest record
of its own path, and its conflict-side tags count in the conflict check, so one made over fewer
copies can withhold a verdict the full timeline allows. It asks the Wayback Machine when each copy's exact bytes were first archived and picks the earliest copy
that shows the whole subject. Exit 2: the match record is not recorded, a fetch output changed
since, or the record holds over 100 copies to date (`MAX_TIMELINE_CANDIDATES`: run `match.py`
on fewer fetch outputs, below).

## Re-running match and timeline

`ORIGIN_TRACED`, `ORIGIN_AI` and `LOCAL_EDIT` count only from a timeline whose match record
compared every fetch output of the run that holds a fetched picture. Any `fetch.py` call after
the timeline (a fact-check page, a page found while looking) makes it partial: `check` warns
`PARTIAL_TIMELINE` and those tags count for the conflict check only. Then run `match.py`
(without `--fetch`) and `firstseen.py` again and cite the new timeline. `EARLIER_COPY` and
`NEAR_DUP` count from any timeline. `match.py` writes `match/match-<subject sha8>.json` each
time; when an item already cites that record, write the re-run elsewhere
(`--out match/match-2.json`) so the cited file does not change. Such a late re-run is the one
exception to one recorded timeline per run: each timeline is named after its match record
(`timeline/firstseen-<match sha8>.json`), so the earlier one stays a latest record of its own
path; it decides nothing uncited, but its conflict-side tags still count
(`evidence-for-agents.md`). Fetch everything before step 5 to avoid it.

`match.py` without `--fetch` exits 2 as soon as one recorded fetch output changed (a file edited
or deleted under `pages/`): the run's record is then broken for good, and the remedy is a new
run.

## More candidates than one match call takes

One `match.py` call compares at most 400 candidate pictures (`MAX_MATCH_CANDIDATES`; exit 2
"split the --fetch outputs over several calls"). With more:

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/match.py --run <run> --fetch pages/fetch-<sha8>.json --out match/match-part1.json
uv run ${CLAUDE_SKILL_DIR}/scripts/match.py --run <run> --fetch pages/fetch-<sha8>-2.json --out match/match-part2.json
```

Know the cost: every split record compares only part of the run's fetch outputs, so every
timeline made from one stays partial (`PARTIAL_TIMELINE`) and never gives `ORIGIN_TRACED`,
`ORIGIN_AI` or `LOCAL_EDIT`; `EARLIER_COPY` still counts. Prefer fewer candidates: lower
`fetch.py --top` and `--page-pictures` for the providers that ran last. Record the candidate
counts in the report's limits.

## Step 6: pixel signals

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/forensics.py --run <run>
uv run ${CLAUDE_SKILL_DIR}/scripts/aigen.py --run <run>
uv run ${CLAUDE_SKILL_DIR}/scripts/aigen.py --run <run> --detector <manifest.json>
```

`forensics.py` runs every method (`ela`, `noise`, `jpeg_dq`, `copy_move`) on the picture, or on
**every keyframe** of a video: there is no `--keyframe` option, and none is needed, since all of
intake's keyframes are measured (in parallel, `--jobs`; exit 3 "out of memory": `--jobs 1`).
Look at every region it ranks on the picture before you cite one. `aigen.py` checks the open
generator watermarks; `--detector` only with a manifest the person installed and named (never
write or download one, `detector-plugins.md`). Exit 2 for both: intake has not run.

## Step 7: looking at the picture

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/crop.py --run <run> --from input/<name> --box <x>,<y>,<w>,<h> --zoom 4
uv run ${CLAUDE_SKILL_DIR}/scripts/context.py sun --run <run> --time C1 --place C2 --shows night-sky --crop crops/<crop>.png
uv run ${CLAUDE_SKILL_DIR}/scripts/context.py sun --run <run> --time C1 --place C2 --shows direct-sunlight --shadow-azimuth 120 --crop crops/<crop>.png
uv run ${CLAUDE_SKILL_DIR}/scripts/context.py weather --run <run> --time C1 --place C2
```

- `crop.py` cuts a box in the pixels a person sees (orientation applied) from the subject, a
  keyframe, a fetched picture or an earlier crop, optionally zoomed 2-8 times, into
  `crops/<source sha8>-<x>-<y>-<w>-<h>[-z<N>].png`. Sides at least 8 px. What to crop:
  `observation-checklist.md`.
- `context.py sun` needs a time claim with a value (at most 7 days) and a place claim with
  coordinates; `--shows` takes the closed vocabulary (`observation-checklist.md`, "Sun
  vocabulary"). Only `direct-sunlight` and `night-sky` can rule a claim out.
- `context.py weather` needs the same claims (at most 31 days, from 1940); information only.
  **Weather data** comes from Open-Meteo, free for non-commercial use only (fewer than 10,000
  calls a day, 5,000 an hour, 600 a minute, 300,000 a month; a site with ads or subscriptions is
  commercial). The report carries its CC BY credit, "Weather data by Open-Meteo.com". Skip
  `context.py weather` for commercial use.

## Step 8: evidence

After every search, timeline and context record is final, add one item per finding
(`evidence-for-agents.md`, "Recipes"). Read the record at the pointer before you cite it, and
write `--why` as what the file shows, in your own words (at most 500 characters).

On Windows Git Bash, prefix `board.py` calls with `MSYS_NO_PATHCONV=1` (it turns `/result/...`
into `C:/Program Files/Git/result/...`); the board also reads the rewritten form and says so.

## Step 9: check and verdict

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/board.py check --run <run>
uv run ${CLAUDE_SKILL_DIR}/scripts/board.py rank --run <run>
uv run ${CLAUDE_SKILL_DIR}/scripts/board.py verdict --run <run>
```

`check` exits 1 on a violation (`evidence-for-agents.md`, "Refusals and violations"); items
cannot be removed, so withdraw an item that a new call cannot repair
(`board.py evidence withdraw --run <run> --id <E> --why <text>`) instead of starting a new run. `rank` shows
each target's score (not a verdict). `verdict` writes `report/verdict.json` and prints the
verdict, the statuses and every `missing:` and `open:` note: those notes say what would settle
the case. The summary cuts each note at 400 characters; the full text is in
`report/verdict.json` (`/result/notes`).
Any later change to the board makes this verdict stale; run `verdict` again before step 10.

## Step 10: evidence image and report

```bash
uv run ${CLAUDE_SKILL_DIR}/scripts/evidence.py --run <run>
uv run ${CLAUDE_SKILL_DIR}/scripts/report.py --run <run> --text <draft.md>
uv run ${CLAUDE_SKILL_DIR}/scripts/report.py --run <run> --note <note.txt>
uv run ${CLAUDE_SKILL_DIR}/scripts/report.py --run <run>
uv run ${CLAUDE_SKILL_DIR}/scripts/report.py --run <run> --text <draft.md> --search-skipped no-provider
uv run ${CLAUDE_SKILL_DIR}/scripts/report.py --run <run> --text <draft.md> --verdict <verdict> --confidence <confidence> --verdict-sentence "<sentence>"
```

- `evidence.py` draws only what the board cites (`report/evidence.jpg`), the subject first; a
  cited crop of a fetched picture also shows that picture next to the subject, and a deciding
  C2PA tag adds the signature as text; exit 1 "nothing to draw" when no item cites a picture, a
  match row, a timeline or a forensic map: the report then says the image was not made.
- `report.py` writes `report/report.json`, `report/report.md` and `report/answer.md` (the
  answer to relay, SKILL.md "Answer") in the run's mode: `agent` needs `--text`, `noted` takes
  `--note`, `strict` neither (exit 2 for a wrong one).
- `--search-skipped declined|no-provider|failed` is required when no reverse search ran (and
  refused when one did): `declined` the person said no to the upload, `no-provider` no key, no
  browser and no browser tool, `failed` every provider ended with an error. An open run may also
  give `chosen` (the agent left the search out) with `--search-skipped-why "<reason>"`, required
  with it and refused otherwise (`open-mode.md`, "Choosing steps"); a strict run refuses `chosen`.
- Exit 1 "run board.py verdict first": the verdict is missing or older than the board. Exit 1
  also when `board.json` was edited by hand (its settings or withdrawals differ from what
  `board.py` recorded): start a new run.
- **An open run** (`judgement` `open`, `open-mode.md`) needs your verdict as well as `--text`:
  `--verdict` (one of the five, or a new label with `--nearest` and `--why-new`),
  `--confidence` (`low`, `medium` or `high`; not for `UNVERIFIED`) and `--verdict-sentence`. A
  strict run refuses each of these flags (exit 2). In an open run, exit 2 means one of these:
  - a flag is missing, contradicts another, or is given where it does not belong;
  - a new label is an integrity or claim-status name, or names a verdict or status other than its
    nearest;
  - `--verdict-sentence` or `--why-new` is empty or over 300 characters once cleaned;
  - the draft names an item that is not on the board or is withdrawn;
  - a decided verdict names no item.

  Exit 1: the draft, the sentence or the reason names a verdict other than your nearest and the
  rules', gives the rules a verdict that is not theirs, or states a confidence other than the
  recorded one (yours beside your verdict, the rules' beside theirs). A strict run refuses a wrong
  confidence and a denial of the board's verdict in the same way.

## Writing the report

**Mode `agent`** (the default). Write the draft as Markdown, at most 8,000 characters, under
these headings:

1. **What was checked**: the steps that ran, the providers searched, what was skipped and why.
2. **What the board decided and why**: the board's verdict and confidence, then the deciding
   items by ID (`E1`, `E2`) and what each file shows.
3. **What is missing**: each `missing:` and `open:` note of the verdict in plain words, and
   what would settle it (`open:` notes name the claims a decided verdict left open).
4. **The earliest copy**: its archived date, site and match class, or that none was found.
   Without one, `answer.md` names the earliest dated copy a cited item shows (a
   near-duplicate, or a crop that does not cover the subject): when the archive first held
   that copy, not the earliest copy of the whole picture.
5. **Limits**: what the run could not show (an engine's default view, a page behind bot
   protection, a partial timeline, detectors that do not decide).

The two person rules of `SKILL.md`, "Answer", hold in your own text of the report too: nothing
about a private person beyond what the claim or post holds, and nothing about a person beyond the
picture (what they did elsewhere, their reputation or legal matters), even when a source says it.

In an open run (`open-mode.md`) your draft also gives your own verdict and the items it rests on
under heading 2, and the wording rule below allows your nearest verdict and label beside the
board's.

Rules the script enforces:

- **State the board's verdict and no other.** The draft is refused (exit 1; stderr names each
  phrase with its line in the draft and the rule)
  when it names another verdict or claim status than the board's (`AUTHENTIC`,
  `AI_GENERATED`, `MANIPULATED`, `OUT_OF_CONTEXT`, `UNVERIFIED`; `SUPPORTED`, `CONTRADICTED`)
  or a phrase of another verdict ("is genuine", "is AI-generated", "was manipulated", "is an
  old photo"), negations included: under `UNVERIFIED`, "this is not AI-generated" is refused
  too. Rephrase ("no AI declaration or watermark was found").
- **Page text only through placeholders.** Write `{{quote:E<n>}}` where a `read` item's quote
  belongs; `report.py` puts in the stored quote, escaped and marked as page text. An unknown
  placeholder is exit 2.
- Raw HTML, images and links are removed, except addresses written as autolinks
  (`<https://example.org/page>`, `http` or `https` only).

The board's header (verdict, confidence, integrity, every claim's status) comes before the
draft and the template sections after it; never repeat them by hand. A draft heading that
equals one of the report's own headings exactly ("6. Evidence", "From the board and the cited
files") is shown as "(the agent's heading) ..."; other headings stay as written.

**Mode `noted`**: the template report with your note after its "What is missing" section:
plain text, at most 800 characters, headed as the agent's reading and not part of the verdict.
Use it for the one thing the templates cannot say (why a search was cut short, which keyframe
shows the claimed scene).

**Mode `strict`**: templates only; write nothing.

## Exit codes

Every script: 0 done (also an empty result: "no results" is an answer); 1 `board.py check` or
`verdict` found violations, or `report.py` and `evidence.py` refused a stale verdict or a draft;
2 bad input (fix the call: the message and its `hint:` say how); 3 a missing tool, a service
that cannot be reached or refused, a browser outcome `blocked`, `consent`, `timeout`,
`parse_failed`, `unavailable` or `text_search` (go to the next provider; the record is still
written; after `text_search` the script has already searched again, up to three times); 4 a
policy refusal: a path outside the rules, an upload without `--allow-upload`, a file over a
size limit, a URL the fact-check policy refuses.
