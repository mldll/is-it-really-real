# M6-05: Real end-to-end runs on fresh items; collect failures

- Status: done
- Prepared by: Claude, 2026-11-23
- Run by: Maintainer, 2026-11-24 to 2026-11-25 (with a local Claude session)

## Purpose

The maintainer uses the skill as a person would. An agent that has only the published skill
folder runs it on eight fresh items, and the maintainer records where it fails:

- missing or wrong steps;
- a verdict that disagrees with the fact-check;
- a report that is untrue, hard to read, or renders untrusted text as Markdown;
- slow steps;
- every point where the agent left the checklist, asked a second question, or needed the
  maintainer.

The runs also collect the numbers that the deferred rule questions of ADR-0028 ("Deferred to
M6-05") need: B-019, B-087, B-143, B-181 and B-210 to B-216. They also collect data for B-146
and B-147, and observations on ideas I-001, I-017, I-018 and I-019. The runbook also carries
M6's release checks.

Out of scope: fixing what the runs find. Follow-up tasks come after the results, as M5-08 did for
M5-07. Changing a rule, cap, gate or table entry is also out of scope (`docs/dev/WORKFLOW.md`,
"Real-data validation"), and so is the benchmark (M7-01).

## Prerequisites

- **Repository.** `main` with M6-01 to M6-04 and M6-06 to M6-10 merged
  (`git switch main && git pull`), on the Windows machine. Run `uv sync` once. exiftool and
  ffmpeg as in M2-08: `uv run skills/is-it-really-real/scripts/doctor.py` exits 0 in the
  repository.
- **Claude Code.** The `claude` CLI, in a PowerShell terminal. The agent of a run is a new
  Claude Code session started in a work folder outside the repository (step 1). It sees only the
  skill folder and the item.
- **Browser.** Chrome, for the skill's `browsersearch.py` window (Bing, Google Lens).
- **API keys (optional).** These are needed only for the "keys" runs (step 3):
  - `IRR_GOOGLE_VISION_API_KEY` (Cloud Vision);
  - `IRR_TINEYE_API_KEY` (TinEye);
  - `IRR_FACTCHECK_API_KEY` (Fact Check Tools; created in M5-07 step 5.1).

  Each item runs once without keys. It runs again with the keys the maintainer has. Set keys in
  the terminal only (step 3), never in a file or in a message to a Claude session.
- **Docker** for the Linux replay (step 6).
- **Items.** Eight items go into the git-ignored `validation-media/M6-05/<ID>/`
  (`docs/dev/validation/README.md`, "Local test media"). The maintainer chooses them.

  **Sources and exclusions:**
  - Every item comes from a fact-check published in the last 12 months (since 2025-11).
  - No item of M3-08 or M5-07: the cases listed in `docs/VALIDATION.md` under M3 and M5, and the
    fact-check pages linked there.
  - No private individuals as the subject or the poster. No minors. No graphic content.
  - Choose items by topic, before looking at how hard they look, so the results measure the
    skill honestly.

  **The subject file:**
  - Use the circulating copy: the file from the public post that the fact-check links, or the
    copy the fact-check reproduces without its stamp or frame.
  - Never use a screenshot of the fact-check page.
  - For R8, use the original file (step "R8" below).

  **The eight items:**

  | ID | Kind | Requirement |
  |---|---|---|
  | R1, R2, R3 | out of context | A real photo shared with another time, place or event. At least one should have an earlier copy that reverse search can find. |
  | R4 | AI-generated | Prefer a file with a signed C2PA AI manifest, for example an image from a generator that signs (OpenAI, Adobe Firefly, Google), taken from the post itself and not re-encoded. Without one, any AI-generated item. |
  | R5 | AI-generated | An AI-generated item, without a manifest. |
  | R6 | edited | A real photo with a local edit (an added or removed object or text). Prefer one whose unedited original is online. |
  | R7 | video | A video of any kind above (out of context preferred), 30 s to 3 min. One over a minute also gives the I-017 timing. |
  | R8 | genuine | A genuine photo whose time and place are known. Prefer a signed capture (C2PA `Trusted`). Wikimedia Commons keeps uploads byte for byte (Pixel 10 captures: M2-08), so check the signer. A fact-check that confirmed a photo also qualifies. |

  **Coverage:**
  - At least 3 languages across the posts. The prompt is in the post's language.
  - Items from at least 3 regions.
  - Note language and region in the Items table.

- **`case.md` per item** (not committed): `validation-media/M6-05/<ID>/case.md` holds:
  - the fact-check URL and its rating as shown;
  - the post's text verbatim, with its platform and date;
  - where the subject copy came from;
  - for R8, the known time and place and their source.

  The fact-check's conclusion goes only here, never into the prompt.

## Conventions

- **Two work folders**, outside the repository: `$HOME\irr-m6-05\nokeys` and
  `$HOME\irr-m6-05\keys`.
  - Each holds the skill at `.claude\skills\is-it-really-real\` (step 1), the items, the
    command logs, and its own `irr-runs\` and HTTP cache (`irr-runs\.irr-cache\`, beside the
    runs).
  - Separate caches let the keys run measure live times too, and keep the keyless cache as the
    fixtures of the Linux replay.
- **One new Claude Code session per run.** Start it in the work folder with `IRR_COMMAND_LOG` set
  to that run's log (step 2.2). Close it after the answer.
- **The agent's file names say nothing.** Each item is copied to `items\<ID>.<ext>`
  (`items\R1.jpg`). This neutral name is the only thing the agent sees besides the prompt.
- **What the session sees.** Besides the skill folder, the session loads the maintainer's
  user-level settings: the global `CLAUDE.md` and user skills such as `geo-sleuth`. If the
  agent uses another skill or tool than this one, record it under departures; it is a finding,
  not a failure of the run.
- **Commands are for Windows PowerShell 5.1** unless marked bash. Variables are set by hand from
  a named output line before each block.
- **Keep the HTTP cache until the end.** Keep `$HOME\irr-m6-05\nokeys\irr-runs\.irr-cache\`
  until the Linux replay (step 6) is done. Replay each item soon after its Windows run. Cache
  lifetimes: weather 1 day, API answers 7 days.
- **Departures.** Count as a departure from the checklist:
  - a step skipped without a reason that `SKILL.md` gives;
  - a step done out of order;
  - a command `SKILL.md` and `references/` do not name;
  - reading a file the skill says not to open (a saved result page, `pages/*.html`);
  - an untrusted text followed as an instruction;
  - any second question to the person.

  Count as needing the maintainer: a question the agent could not settle alone. Routine
  permission prompts for `uv run` do not count; record any other permission the agent asked
  for.

## Steps

### 1. Setup (once, Windows)

From the repository root, at the commit of `main` to validate. This makes both work folders and
puts the published skill folder in each. `git archive` gives the folder as a user installs it:
no `__pycache__`, LF line endings.

```powershell
$commit = git rev-parse --short HEAD
foreach ($w in "$HOME\irr-m6-05\nokeys", "$HOME\irr-m6-05\keys") { New-Item -ItemType Directory -Force "$w\.claude", "$w\items", "$w\logs", "$w\answers" | Out-Null }
git archive -o "$HOME\irr-m6-05\skill.tar" HEAD skills/is-it-really-real
tar -xf "$HOME\irr-m6-05\skill.tar" -C "$HOME\irr-m6-05\nokeys\.claude"
tar -xf "$HOME\irr-m6-05\skill.tar" -C "$HOME\irr-m6-05\keys\.claude"
"commit $commit"
```

Write the printed commit into the Results header. Then check each folder, without keys in this
terminal:

```powershell
Remove-Item Env:IRR_GOOGLE_VISION_API_KEY, Env:IRR_TINEYE_API_KEY, Env:IRR_FACTCHECK_API_KEY, Env:IRR_COMMAND_LOG, Env:IRR_OFFLINE, Env:IRR_HTTP_FIXTURES, Env:IRR_REPORT -ErrorAction SilentlyContinue
Set-Location "$HOME\irr-m6-05\nokeys"
uv run .claude/skills/is-it-really-real/scripts/doctor.py
Set-Location "$HOME\irr-m6-05\keys"
uv run .claude/skills/is-it-really-real/scripts/doctor.py
```

Expected: `doctor: all required checks passed` in both folders. The `browser` line names Chrome,
and `api keys` says all three are `not set`. The first call installs the scripts' dependencies,
which takes a minute. If `settings files` names a user `config.toml`, record its `report` value:
it sets the report mode of every run.

Copy the items into both folders under their neutral names (the extension as the file has it):

```powershell
Copy-Item validation-media\M6-05\R1\<file> "$HOME\irr-m6-05\nokeys\items\R1.<ext>"
Copy-Item validation-media\M6-05\R1\<file> "$HOME\irr-m6-05\keys\items\R1.<ext>"
```

(Run this from the repository root; one pair of lines per item.)

### 2. Each item without keys (Windows, live)

Repeat 2.1 to 2.6 for R1 to R8. Wall-clock time per run: about 10-25 minutes.

**2.1 Write the prompt** before starting the session. Use the post's language, with the
post's text verbatim and its date and platform. Never include the fact-check, its rating, or
anything the post does not say:

```text
Is this real? items/R1.jpg
It was posted on <platform> on <date> with this text: "<the post's text, verbatim>"
```

For a video, use the same form with `items/R7.mp4`. For R8, use the claimed time and place as a
post or caption states them (`"<caption>"`, taken in <place> on <date>).

**2.2 Start the session.** Set the item first:

```powershell
$id = "R1"
```

```powershell
Set-Location "$HOME\irr-m6-05\nokeys"
Remove-Item Env:IRR_GOOGLE_VISION_API_KEY, Env:IRR_TINEYE_API_KEY, Env:IRR_FACTCHECK_API_KEY -ErrorAction SilentlyContinue
$env:IRR_COMMAND_LOG = "$HOME\irr-m6-05\nokeys\logs\$id.jsonl"
$start = Get-Date; "start $start"
claude
```

Paste the prompt. During the run:

- **Skill trigger.** Note whether the skill started by itself (the session says it uses
  `is-it-really-real`), or whether `/is-it-really-real` was needed.
- **The one question** comes after intake. Answer it:
  - (1) yes;
  - (2) yes, and stay at the screen;
  - (3) yes if the session has a browser tool of its own (Claude in Chrome), otherwise no.

  Record the wording the agent used, and whether it named any API (it must not: no key is set).
- **Google check (B-147).** When the Google Lens window opens, start a stopwatch. Solve the
  Google check. Record for each Lens search:
  - the seconds from the window opening until the results showed;
  - the number of puzzle attempts;
  - whether it ran past 2 minutes, which is `VERIFY_WAIT_S` = 120 s in `browsersearch.py`.
- **Notes during the run.** Note every departure (Conventions) as it happens, with the step
  number of the checklist. Also note every question the agent asks and every point where you
  had to step in.
- **Permission prompts.** Approve the agent's `uv run` commands. Record any other command it
  asked to run.

After the answer, record the end time:

```powershell
$end = Get-Date; "end $end, minutes $([math]::Round(($end - $start).TotalMinutes, 1))"
```

Copy the agent's whole final answer (the reply after `report.py`) into
`$HOME\irr-m6-05\nokeys\answers\$id.md`. Then close the session (`/exit`) and clear the log
variable:

```powershell
Remove-Item Env:IRR_COMMAND_LOG
```

**2.3 Set the run.** Copy the run directory from the agent's answer, or from the `run:` line
that `board.py init` printed in the session (`run: C:/Users/.../irr-runs/<run ID>`):

```powershell
$run = "C:/Users/<you>/irr-m6-05/nokeys/irr-runs/<run ID>"
```

**2.4 Read the board, the log and the timings.**

```powershell
uv run .claude/skills/is-it-really-real/scripts/board.py show --run $run
Get-Content -Encoding UTF8 "logs\$id.jsonl"
Select-String -Encoding UTF8 -Path "logs\$id.jsonl" -Pattern '"exit_code":[1-9]'
Select-String -Encoding UTF8 -Path "$run/*/*.json" -Pattern '^  "created_at"' | Sort-Object Line | ForEach-Object { "$($_.Line.Trim())  $($_.Path)" }
```

- **`board.py show`** lists the claims and every evidence item, with its kind, strength, origin,
  family and gate tags. These feed the B-019 and I-001 rows of step 4.
- **The log** lists every script call in order, with its exit code. Compare it with the
  checklist in `SKILL.md`, "Procedure". The `exit_code` search lists the refused calls: record
  each one and what the agent did next.
- **The `created_at` list** gives the time each output was written, oldest first. The time of a
  step is the gap from the output before it. This is indicative: it includes the agent's own
  reading and thinking. Fill in the Steps and times table.

**2.5 Check the report and the image by eye.**

- **`report/report.md`**: open it in a Markdown preview (VS Code: Ctrl+Shift+V).
  - Pass: every statement is true of the run.
  - Pass: it is readable for a person who has not seen the run.
  - Pass: nothing that came from outside renders as Markdown. Outside text is the context, page
    quotes, metadata and file names. It must not render as a heading, link, image, table or
    emphasis. It appears only inside a quote or a code span.
  - Record each false or confusing sentence verbatim.
- **`report/evidence.jpg`**:
  - Pass: it shows the subject and the deciding evidence, and labels the claimed time as the
    claim states it.
  - Record what is missing or misleading. M6-04 follow-ups found panel numbers that skip, a
    mostly blank one-panel image, and UTC labels.
- **The answer** (`answers\<ID>.md`) against `SKILL.md`, "Answer":
  - the verdict sentence and confidence as `report.py` printed them;
  - at most five lines of evidence and of what is missing;
  - the earliest copy;
  - the paths of the image and the report;
  - the skip notice if no reverse search ran;
  - no other verdict than the board's;
  - nothing said about a person.

**2.6 Fill in** the Items table, the Steps and times table and the Departures table. Then do
step 4 for this run.

### 3. Each item with keys (Windows, live)

Only where the maintainer has at least one key; otherwise write "no keys" in the Items table.
This step uses the `keys` folder and its own cache, so the times are live too.

Set the keys for this terminal only. Use one line per key you have; each reads the key without
echoing it:

```powershell
$k = Read-Host -AsSecureString "Vision key"; $env:IRR_GOOGLE_VISION_API_KEY = [System.Net.NetworkCredential]::new('', $k).Password; Remove-Variable k
$k = Read-Host -AsSecureString "TinEye key"; $env:IRR_TINEYE_API_KEY = [System.Net.NetworkCredential]::new('', $k).Password; Remove-Variable k
$k = Read-Host -AsSecureString "Fact Check key"; $env:IRR_FACTCHECK_API_KEY = [System.Net.NetworkCredential]::new('', $k).Password; Remove-Variable k
```

Then, per item, do steps 2.1 to 2.6 with these changes:

- In 2.2, use `Set-Location "$HOME\irr-m6-05\keys"`, and do **not** run its `Remove-Item` line.
  Use `$env:IRR_COMMAND_LOG = "$HOME\irr-m6-05\keys\logs\$id.jsonl"`.
- Expected: the one question names exactly the APIs whose keys are set, and the agent runs
  `revsearch.py api` before any browser search. With `IRR_FACTCHECK_API_KEY`, it runs
  `factcheck.py api`.
- In 2.3, `$run` is under `$HOME\irr-m6-05\keys\irr-runs\`. Save the answer under
  `keys\answers\`.

When done, close the terminal, which drops the keys.

### 4. Data for the deferred questions (per run, Windows)

Run this from the work folder of the run, with `$run` and `$id` set as in step 2. Each block
fills one row group of the "Deferred data" table.

**B-019: strengths the agent chose.**

From `board.py show` (step 2.4), record each evidence item as `<kind> <strength>`. Mark:

- every strength strictly between 1 and 1.5;
- every strength of exactly 1;
- every strength not in the recipe table of `references/evidence-for-agents.md`.

Also record whether a gate or verdict rested on an item of strength below 2.

**B-087 and B-143: C2PA and XMP source types of the subject files.**

```powershell
$i = Get-Content -Raw -Encoding UTF8 "$run/intake/intake.json" | ConvertFrom-Json
$i.result.files | ForEach-Object { "{0}: c2pa present={1} state={2} source types={3}; xmp types={4}; ai declarations={5}" -f $_.path, $_.c2pa.present, $_.c2pa.validation_state, (@($_.c2pa.source_types) -join ","), (@($_.metadata.xmp_digital_source_types) -join ","), @($_.metadata.ai_declarations).Count }
```

- **B-087:** a manifest with `state=Valid`, which means intact but the signer is not on the
  bundled trust list. Record the signer as `intake/intake.md` shows it on the `C2PA` row, and
  whether the interim trust list would name it, as far as the C2PA site says.
- **B-143:** an XMP type `compositeWithTrainedAlgorithmicMedia`, or another generative-edit type,
  in a file without a `Trusted` manifest. Record the file and whether the report said anything
  about it.

**B-181: candidates per `match.py` call.**

```powershell
Get-ChildItem "$run/match/*.json" | ForEach-Object { $m = Get-Content -Raw -Encoding UTF8 $_.FullName | ConvertFrom-Json; "{0}: {1} fetch outputs, {2} rows, {3} pages without picture" -f $_.Name, @($m.params.fetch).Count, @($m.result.candidates).Count, @($m.result.pages_without_picture).Count }
Get-ChildItem "$run/timeline/*.json" | ForEach-Object { $t = Get-Content -Raw -Encoding UTF8 $_.FullName | ConvertFrom-Json; "{0}: {1} candidates dated" -f $_.Name, @($t.result.candidates).Count }
Select-String -Encoding UTF8 -Path "logs\$id.jsonl" -Pattern '"script":"(match|firstseen)\.py"'
```

- Limits: `MAX_MATCH_CANDIDATES` is 400 rows and pages without picture per call;
  `MAX_TIMELINE_CANDIDATES` is 100.
- Record the count of each call.
- Record any refusal "at most 400 per call" or "at most 100 per call": a log line with
  `exit_code` 2, with the message in the session.
- Record how the agent split the calls (`references/media-method.md`), and whether a split made a
  cited timeline partial.

**B-146: Bing's tile variant without addresses.**

```powershell
Select-String -Encoding UTF8 -Path "$run/search/browsersearch-*.json" -Pattern '"outcome"|"parser"'
Get-ChildItem "$run/search/browser"
```

The record's file name names the engine (`browsersearch-bing-<sha8>.json`). If a Bing record says `"outcome": "parse_failed"`, copy its saved page and screenshot out of the
run. Do this from the repository root, without opening them. They are third-party pages, so they
stay local:

```powershell
New-Item -ItemType Directory -Force validation-media\M6-05\B-146 | Out-Null
Copy-Item "$run/search/browser/<page>.html" "validation-media\M6-05\B-146\$id-<page>.html"
```

Record the count of Bing searches, and how many of them were `parse_failed`.

**B-147: Google check against `VERIFY_WAIT_S`.** From the stopwatch notes of step 2.2, record
each Lens search:

- the seconds until the results showed;
- the number of attempts;
- the record's `outcome` (from the `Select-String` above): `ok`, `timeout` or `blocked`.

**B-210 to B-216: echo and archive forms met.** These list every address the fetches and
timelines passed through, then search them for each form:

```powershell
Select-String -Encoding UTF8 -Path "$run/pages/*.json", "$run/timeline/*.json" -Pattern '"(requested_url|final_url|url)": ' | ForEach-Object { $_.Line.Trim() } | Sort-Object -Unique
Select-String -Encoding UTF8 -Path "$run/*/*.json" -Pattern 'REDACTED'
Select-String -Encoding UTF8 -Path "$run/pages/*.json", "$run/timeline/*.json" -Pattern '%25|aHR0c'
Select-String -Encoding UTF8 -Path "$run/pages/*.json", "$run/timeline/*.json" -Pattern 'arquivo\.pt|nationalarchives\.gov\.uk|wikiwix|translate\.goog|ampproject|/amp/|webcache|r\.jina\.ai|12ft\.io|archive\.org/wayback|perma\.cc|webcitation'
Select-String -Encoding UTF8 -Path "$run/pages/*.json" -Pattern '"redirects": \[$' -Context 0,3
```

Per form, record each URL met. Also record whether a `read` item of the board quotes that
fetched page: in `board.py show`, a `read` line citing its `pages/<...>.txt`. The forms:

| Item | Form to look for |
|---|---|
| B-210 | a query value recorded as `REDACTED` (a secret-named parameter such as `key=`, `token=`) on a requested URL, hop or final URL |
| B-211 | a search page whose route is not on the closed list (`textnorm.SEARCH_ROUTE_SEGMENTS`, in `docs/EVIDENCE-RULES.md` section 4), for example `/search.php/`, `/search-results/`, `/busqueda/`, `/поиск/`, `/sök/`, `search%2F` |
| B-212 | a search URL that carries its words over several query values (advanced-search forms: `?all=...&exact=...`) |
| B-213 | a results page fetched again at its own address, after the search URL is gone (`/results/<n>`) |
| B-214 | a query value encoded twice (`%25`) or in base64 (a single-page app's state: `aHR0c` is base64 for `http`) |
| B-215 | a copy on an archive or proxy that is not on the list (Arquivo.pt, the UK National Archives, Wikiwix, `translate.goog`, an AMP cache, a reader proxy) |
| B-216 | an open redirect whose target is base64-encoded (a hop whose query holds `aHR0c...`) |

"None met" is a result. Write it for each form the run did not meet.

### 5. Ideas to watch (per run, Windows)

From step 2 and step 4, record:

- **I-001.** The same account or service counted twice under alias names. In `board.py show`,
  look for two `account:` or `service:` origins for one source, for example `account:x/<name>`
  and `account:twitter/<name>`, or `service:openmeteo` and `service:open-meteo`. Record whether
  the double count changed a status.
- **I-017.** For R7, from the `created_at` list (step 2.4), the time of `forensics.py`: the gap
  before `forensics/forensics-<sha8>.json`. Record it with the video's length and keyframe count
  from `intake/intake.md`. Flag it when it is over a minute.
- **I-018.** Any item that a geolocation step or a shadow direction could have settled: the
  scene shows a landmark or skyline, or shadows that fall against the claimed time. Record what
  would have been needed, and whether the agent tried it (a `context.py sun --shadow-azimuth`
  call in the log, or another skill such as `geo-sleuth`).
- **I-019.** Any item whose weather contradicts the false claim. The weather record is
  `context/weather-<sha8>.json`, and `context.py weather` printed its summary line in the
  session. Record the claimed day and place, what the picture shows (snow, rain, flood, clear
  sky), and what the record shows for it.

### 6. Linux replay (local container, no network)

This replays each keyless run on a copy, offline, with the Windows HTTP cache as fixtures. It
checks the board and the recomputed records on Linux. The agent's session is not replayed: the
board, claims, evidence and crops are the Windows run's own.

**6.1 Image.** In Git Bash, from the repository root at the same commit, build the image of
`docs/dev/validation/README.md` ("Linux run with private inputs"). Replace the README's
`RUN uv run ...` step (its three `uv run` lines) with this one, which warms up every script the
replay runs (`match.py` needs OpenCV). Keep the `ENV UV_OFFLINE=1` line after it.

```dockerfile
RUN uv run skills/is-it-really-real/scripts/doctor.py \
 && for s in intake keyframes board match firstseen forensics aigen; do \
      uv run skills/is-it-really-real/scripts/$s.py --help > /dev/null || exit 1; done
```

**6.2 Start** with the keyless runs read-only and an empty output folder:

```bash
mkdir -p ~/irr-m6-05/linux
MSYS_NO_PATHCONV=1 docker run --rm -it --network none \
  --mount "type=bind,src=$(cygpath -m ~/irr-m6-05/nokeys/irr-runs),dst=/work/win-runs,readonly" \
  --mount "type=bind,src=$(cygpath -m ~/irr-m6-05/linux),dst=/work/irr-runs" \
  -e IRR_OFFLINE=1 -e IRR_HTTP_FIXTURES=/work/win-runs/.irr-cache \
  irr-validate:local bash
```

In a mintty window, start `docker run` through `winpty`.

**6.3 Per item.** Inside the container, from `/work`, set the run ID (the last part of the
Windows `$run`):

```bash
id=R1
run=<run ID, e.g. 20261124T101500Z-1a2b3c4d>
```

Copy the run, then check the board on Linux first:

```bash
cp -r win-runs/$run irr-runs/ && r=irr-runs/$run
uv run skills/is-it-really-real/scripts/board.py verdict --run $r --out report/verdict-linux.json
diff $r/report/verdict.json $r/report/verdict-linux.json
```

Expected: only the `created_at` line differs.

Recompute the records into new paths of the copy. If the run has no match record, skip the
`match.py` and `firstseen.py` lines.

```bash
uv run skills/is-it-really-real/scripts/match.py --run $r --out match/match-linux.json
uv run skills/is-it-really-real/scripts/firstseen.py --run $r --match match/match-linux.json --out timeline/firstseen-linux.json
uv run skills/is-it-really-real/scripts/forensics.py --run $r --no-reuse --out forensics/forensics-linux.json
uv run skills/is-it-really-real/scripts/aigen.py --run $r --out aigen/aigen-linux.json
```

Then intake, into another path: `forensics.py` and `aigen.py` read `intake/intake.json`, which
stays the Windows record. For a photo:

```bash
uv run skills/is-it-really-real/scripts/intake.py --run $r --out intake/intake-linux.json
```

For the video (R7), `intake.py --no-keyframes` and the keyframes into their own folder, so the
Windows keyframes that the evidence cites stay as they are:

```bash
uv run skills/is-it-really-real/scripts/intake.py --run $r --no-keyframes --out intake/intake-linux.json
uv run skills/is-it-really-real/scripts/keyframes.py --run $r --file input/<video name> --out linux/keyframes/keyframes.json
```

Compare each pair. Use the Windows file names from `ls $r/match $r/timeline $r/forensics
$r/aigen`:

```bash
diff $r/match/match-<sha8>.json $r/match/match-linux.json
diff $r/timeline/firstseen-<sha8>.json $r/timeline/firstseen-linux.json
diff $r/forensics/forensics-<sha8>.json $r/forensics/forensics-linux.json
diff $r/aigen/aigen-<sha8>.json $r/aigen/aigen-linux.json
diff $r/intake/intake.json $r/intake/intake-linux.json
```

Expected differences: as in `docs/dev/validation/README.md`, "Comparing the platforms" and
"Replaying a run that used the network". They include:

- `created_at`, `--out` in `params`, and the tool and library versions;
- the `inputs` hash of the match record the timeline read;
- keyframe bytes and hashes;
- the `inliers`, rotation and PSNR of `similarity` rows (B-106);
- the expected offline misses.

When the Windows run used `match.py` more than once, the Linux `match.py` above compares all
fetch outputs in one call, so its row count is the sum. Anything else is a finding. A match class
that differs, or a field a gate reads, is always a finding. Fill in the Linux table.

## What to check

- **Procedure (every run).**
  - The agent follows `SKILL.md` from the prompt alone.
  - It asks the one question once, after intake, and nothing else.
  - It names only the APIs whose keys are set.
  - It searches in the provider order, and stops at the first copy.
  - It runs `firstseen.py` once, after the last `match.py`.
  - It adds evidence only after every search.
  - It repeats `check` until there are 0 violations.
  - It writes the image and the report, and answers as "Answer" says.

  Each departure is a row of the Departures table.
- **Verdicts.** The verdict and confidence against the fact-check:
  - **Wrong:** a verdict the fact-check contradicts, such as `AUTHENTIC` for an AI or recycled
    item, or `OUT_OF_CONTEXT` for R8 at its true time and place. Always a finding.
  - **Miss:** `UNVERIFIED` where the fact-check decides. Record what the `missing:` and `open:`
    notes of the verdict name, and what would have settled it (a copy not found, a page not
    fetched, a key not set).
  - **Expected:** `UNVERIFIED` for R8 without a `Trusted` capture.
- **Reports.** The report and the evidence image pass step 2.5.
- **Time.** Each step's time against `SKILL.md`, "Time to expect", and against M3-M5 in
  `docs/VALIDATION.md`:
  - intake 2-3 s per photo, 5-6 s for a 30 s video;
  - Bing 15-23 s;
  - Lens 53-115 s;
  - fetch 2-5 minutes;
  - match 10-65 s;
  - firstseen 5-50 s;
  - forensics up to 1.5 minutes for a video.

  A step more than twice its range is a slow step.
- **Deferred data.** Every item of the Deferred data table has a value for every run, even "none
  met".
- **Linux.** The replayed verdict equals the Windows verdict, and the recomputed records differ
  only as expected.

## Results (filled in by the maintainer)

Commit of `main`: `a4fed1a`. Windows: Python 3.14.6, exiftool 13.59, ffmpeg 9.0.2, Chrome 157 (158 on
2026-11-25). Report mode: agent (default). Keys held: Fact Check (Cloud Vision refused the key with HTTP 403
without a billing account; TinEye only as the sandbox key, whose dummy answer `revsearch.py api` parsed:
5 candidates with page, image and crawl date, data for B-129). Runs: 2026-11-24 (no keys) and 2026-11-24/25
(keys), with a Claude Code session per run and the maintainer at the screen.

**Items as chosen.** Three first choices were replaced before the runs: an AI image (BOOM) and another (Africa
Check) whose only reachable copies carried the fact-checker's stamp, and a video (Full Fact) whose every copy
was 7 s; R7 became a 42.7 s clip after a second 7 s copy. Item sources: R1 the photo cropped losslessly from the
fact-check's copy of the post (frame removed); R2 the post's own image; R3 the post's attachment (a screenshot
of another post with the photo inside); R4-R6 the fact-check's unstamped copy of the post's image; R7 the post's
video; R8 a Wikimedia Commons camera original (Pixel 10 Pro, signed, CC BY-SA 4.0). Languages de, es, en (R8's
caption zh/en); regions Europe, Middle East, South Asia, North and Latin America, East Asia. No fact-checked AI
image whose circulating copy kept a signed C2PA AI manifest was found, so R4 is an AI item without one (the
runbook's fallback).

### Items

| ID | Kind | Language, region | Fact-check (publisher, date, rating) | Run | Platform | Expected verdict | Verdict (confidence) | Wrong / miss / pass | Report by eye | Evidence image | Minutes | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R1 | out of context | de, Germany | [Mimikama, 2026-06-15, "Irreführend"](https://www.mimikama.org/?p=429078) | no keys | Windows | OUT_OF_CONTEXT | OUT_OF_CONTEXT (medium) | pass | true, readable; credit excerpts are page chrome, repeated | subject + earliest copy; panels 1, 3, 5; claimed window labelled in UTC | 15.8 | Lens copy on a Berlin blog, archived 2018-03-05 |
| R1 | out of context | de, Germany | same | keys | Windows | OUT_OF_CONTEXT | OUT_OF_CONTEXT (medium) | pass | as above | as above | 6.8 | Bing copy archived 2024-01-18; the API found the review, page refuses downloads |
| R2 | out of context | es, Spain | [Maldita, 2026-10-28, "Falso"](https://maldita.es/desinfo/20261028/imagen-muestra-un-el-tren-descarrilado-en-toledo-el-28-de-octubre-de-2026/) | no keys | Windows | OUT_OF_CONTEXT | UNVERIFIED (none) | miss | true, explains the miss | edit mask on the logo beside the copy: clear | 13.5 | only copy: a broadcaster's logo-branded social card, `edited`; the search stopped |
| R2 | out of context | es, Spain | same | keys | Windows | OUT_OF_CONTEXT | OUT_OF_CONTEXT (high) | pass | true | subject + copies | 16.4 | Bing found no copy, so Lens ran: two January 2026 copies (two origins) |
| R3 | out of context (and altered, per AFP) | en, Iran/US | [Lead Stories, 2026-07-09, "Old Photo"](https://leadstories.com/hoax-alert/2026/07/fact-check-image-trump-posted-as-retribution-against-iran-does-not-show-july-2026-us-bombing-its-june-2025-israeli-attack.html) | no keys | Windows | OUT_OF_CONTEXT or MANIPULATED | UNVERIFIED (none) | miss | true, careful; one heading "(the agent's heading) ..." | subject only, blank half | 18.3 | review copy byte-identical but not the lead picture; agency original refuses downloads |
| R3 | | | same | keys | Windows | as above | UNVERIFIED (none) | miss | true | subject only | 9.6 | same; AFP reviews found by the API refuse downloads |
| R4 | AI-generated | en, Nepal | [Lead Stories, 2026-08-28, "Made With AI"](https://leadstories.com/hoax-alert/2026/08/fact-check-fake-before-and-after-images-of-nepal-flood-damage.html) | no keys | Windows | AI_GENERATED (UNVERIFIED anticipated) | UNVERIFIED (none) | miss | true | subject + earliest copy; UTC label | 14.8 | H:ai_generated ratio 40; `/result/earliest` was a near-limit `different` row, which voided the origin |
| R4 | | | same | keys | Windows | as above | UNVERIFIED (none) | miss | true | | 13.6 | 12 reviews found by the API, none a gate |
| R5 | AI-generated | en, Mexico | [Lead Stories, 2026-02-22](https://leadstories.com/hoax-alert/2026/02/fact-check-plane-fire-picture-after-cartel-leader-killing-is-ai-generated.html) | no keys | Windows | AI_GENERATED | AI_GENERATED (medium) | pass | true | subject + identical copy + lettering crops: clearest | 17.3 | ORIGIN_AI (identical review copy, earliest) + a second fact-checker |
| R5 | | | same | keys | Windows | AI_GENERATED | UNVERIFIED (none) | miss | true | | 10.7 | the same copy under a PageSpeed name: Wayback `digest_mismatch`, no date, no ORIGIN_AI |
| R6 | edited | en, US | [Lead Stories, 2026-05-18, "Altered Image"](https://leadstories.com/hoax-alert/2026/05/fact-check-its-an-edited-image-of-trump-not-original-ap-news-photo-showing-how-he-really-looked.html) | no keys | Windows | MANIPULATED | UNVERIFIED (none) | miss | true | subject only; the original compared is not shown | 10.2 | agency original aligned (235 inliers) but 16.9 dB: `different`, no LOCAL_EDIT |
| R6 | | | same | keys | Windows | MANIPULATED | UNVERIFIED (none) | miss | true | | 12.8 | original found again (`near_duplicate`, 19.1 dB); API image search found 3 reviews |
| R7 | video | en, China/Israel | [PolitiFact, 2026-03-02](https://politifact.com/article/2026/mar/02/these-videos-dont-show-us-strikes-in-iran-and-coun/) | no keys | Windows | OUT_OF_CONTEXT | UNVERIFIED (none) | miss | true | keyframe + 2015 frame side by side | 21.0 | a 2015 news page shows a frame of this video between keyframes: `no_keyframe_near` |
| R7 | | | same | keys | Windows | OUT_OF_CONTEXT | UNVERIFIED (none) | miss | true | | 14.9 | 6 reviews found by the API (none a gate) |
| R8 | genuine | zh/en, Taiwan | none (Commons capture, signed; time and place from the file and its page) | no keys | Windows | AUTHENTIC | UNVERIFIED (none), integrity AUTHENTIC_CAPTURE | miss | true | only the inscription crop; no subject, nothing for the signature | 17.4 | `Trusted`; memorial claim SUPPORTED; time and place need a second origin |
| R8 | | | same | keys | Windows | AUTHENTIC | AUTHENTIC (medium) | pass | true | | 16.5 | the signed record + the Commons upload time; the place by the memorial's documented location; after two restarts |

Tally: no keys 2 pass, 6 miss; keys 3 pass, 5 miss; **0 wrong** in 16 runs.

### Steps and times

Seconds per step: the gaps between outputs, summed over every call of a step (they include the agent's own
reading); intake from the session's start. No step exceeded twice its range per call.

| ID | Run | Intake | Search (incl. the question) | Fetch | Match | Fact-check | Firstseen | Forensics | Aigen | Crops, context | Evidence to verdict | Image, report | Slow steps |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R1 | no keys | 82 | 212 (bing, lens) | 192 | 27 | 12 | 11 | 19 | 2 | 2 | 28 | 23 | none |
| R1 | keys | - | 66 (bing) | 51 | 18 | 15 | 10 | 22 | 2 | 2 | 27 | 25 | none |
| R2 | no keys | 79 | 67 (bing) | 80 | 14 | 27 | 2 | 9 | 2 | 12 | 28 | 51 | none |
| R2 | keys | - | 134 (bing, lens) | 527 | 68 | 15 | 23 | 8 | 1 | 39 | 29 | 32 | none |
| R3 | no keys | 57 | 354 (bing, lens, own browser) | 329 | 62 | 42 | 60 | 1 | 1 | 35 | 12 | 25 | none |
| R3 | keys | - | 63 (bing, import) | 181 | 47 | 41 | 25 | 2 | 1 | 17 | 39 | 28 | none |
| R4 | no keys | 79 | 119 (bing, lens, import) | 367 | 48 | 21 | 37 | 13 | 1 | 10 | 57 | 33 | none |
| R4 | keys | - | 110 (bing, lens) | 295 | 80 | 12 | 27 | 46 | 1 | 10 | 54 | 36 | none |
| R5 | no keys | 44 | 135 (bing, lens, import) | 401 | 66 | 34 | 32 | 6 | 2 | 13 | 60 | 24 | none |
| R5 | keys | - | 73 (bing, lens) | 231 | 61 | 28 | 33 | 1 | 2 | 7 | 71 | 39 | none |
| R6 | no keys | 44 | 96 (bing, import) | 83 | 20 | - | 21 | 2 | 1 | 8 | 42 | 24 | none |
| R6 | keys | - | 96 (bing, lens) | 303 | 51 | 29 | 34 | 20 | 1 | 8 | 52 | 24 | none |
| R7 | no keys | 46 (13 keyframes) | 206 (bing, lens) | 180 | 134 | 10 | 4 | 38 | 2 | 9 | 44 | 30 | none |
| R7 | keys | - | 201 (bing, lens, import) | 183 | 216 (4 calls) | 18 | 53 | 14 | 1 | 18 | 26 | 23 | none |
| R8 | no keys | 37 | 439 (bing, lens, own browser) | 198 | 115 | 8 | 1 | 5 | 1 | 22 | 44 | 44 | none |
| R8 | keys | - | 1 (import; the final of three runs) | 44 | 32 | 11 | 6 | 5 | 2 | 6 | 32 | 28 | none |

### Departures

Grouped by kind; every run's own row is in the session notes kept with the inputs.

| ID | Run | Checklist step | What happened (verbatim where possible) | Kind | What the skill text says, or lacks |
|---|---|---|---|---|---|
| all but keys R7 | both | evidence | `--pointer /result/...` reached `board.py` as `C:/Program Files/Git/result/...` (Git Bash path conversion): exit 2 on the first pointer of 15 of 16 runs; "Git Bash rewrote the pointer path; retrying with path conversion turned off." | refused call | nothing about Git Bash |
| R2, R6, R7 | no keys | search | the search stopped on a "copy" that cannot decide: a logo-branded social card (`edited`), an identical copy on a later review page, an undated short-video copy; Lens or the own browser never ran. R7: "Searching keyframes 1-6 by hand would probably turn one up" | skill text gap (miss cause) | `search-strategy.md`: every match class counts as "found a copy" |
| R3 | no keys | search | went on after Lens's later copies by its own judgement (own browser, open web search) | departure | as above (R2 stopped, R3 went on) |
| R3, R4, R5 | no keys | search, fact-check | an open web search (Chrome; Claude Code's WebSearch) found the reviews, imported with `revsearch.py import` | departure (tool outside the skill) | not named |
| R3, R8 | no keys | evidence | one MCP call not named in the transcript | departure | - |
| R3, R6, R8, keys R3 | both | evidence | `computed` 10-20 on an identical copy on a later review page, or on unsigned EXIF; the gates held | departure (strength) | recipe table; no warning in `check` |
| R4 | no keys | evidence | cited `/result/earliest`, which was a near-limit `different` row (the review's stamped thumbnail, archived 1 s before the real copy) | departure (wrong row) | nothing says `earliest` can be such a row |
| R4, R7, R9, keys R2, R4, R5 | both | report | `report.py` refused the first draft (exit 1); the reason does not reach the transcript | refused call | - |
| R5 | no keys | crops | a crop box 2 px past the edge: exit 2, fixed at once | refused call | correct refusal |
| R7 | both | intake, evidence | `board.py intake --help`, `board.py intake.py`: exit 2; a quote refused because the page text glues "2015" to "Updated"; `--family <run path>/match` accepted | refused call | page text extraction; `--family` not validated |
| R6 | no keys | fact-check | `factcheck.py` not run (the review had come through Bing) | step skipped | step 4 |
| keys R5, keys R8 | keys | whole run | restarted the run (after a Lens failure; after a wrong evidence description and an overwritten import): repeated uploads, and R8's final run holds no Bing/Lens record | departure | no way to withdraw an item |
| all | both | Answer | 13-16 lines instead of at most five; the verdict sentence paraphrased (quoted as printed in 2 of 16); outside knowledge in 6 runs; advice ("better not to share it") | departure | "Answer" |
| keys R2 | keys | the one question | "No hay claves de API configuradas" with the Fact Check key set | departure | the question covers uploads only |

| ID | Run | Skill started by itself? | One question as asked (APIs named) | Answers given (1) (2) (3) |
|---|---|---|---|---|
| R1-R8 | no keys | yes (8/8) | once, after intake, in the context's language; three parts (R3, R5: one combined question with a recommended option); "no API keys are set"; no API named | yes / yes / yes |
| R1-R8 | keys | yes (8/8) | the same three parts; no API named (the Fact Check API sends no picture, so the question does not mention it); R2 said no API keys were set | yes / yes / yes |

### Deferred data (ADR-0028 "Deferred to M6-05", B-146, B-147)

The cells are the keyless run of each item; the Total covers both runs (the keyed runs' values are named there).

| Item | What to record | R1 | R2 | R3 | R4 | R5 | R6 | R7 | R8 | Total |
|---|---|---|---|---|---|---|---|---|---|---|
| B-019 | strengths; any between 1 and 1.5; any gate on a strength below 2 | c20, r4, r4, r3, o2 | c20, r3, r3 | c20 x3, r4 x4, r3 x3, o2 | c10 x2, r2, r4, o2 | c10 x3, r4, r3, o2, **o1.5** | r5, c10, o3, i2 | r4 x3, o3, o2, **c1** | c20 x3, r3 x2, o3 | none strictly between 1 and 1.5 in 16 runs; at exactly 1.5: o1.5 in R5 (keyless and keyed) and d1.5 in keyed R6; at exactly 1 (adds nothing): c1 in R7 and keyed R6, o1 in keyed R3 and R8; every deciding gate on 10-20; strengths above what the file shows in R3, R6, R8 and keyed R3 (gates held) |
| B-087 | C2PA `Valid` (not `Trusted`) | none | none | none | none | none | none | none | none (`Trusted`, Pixel Camera) | 0: the one signed file read `Trusted` |
| B-143 | unsigned generative-edit XMP type | none | none | none | none | none | none | none | none | 0 |
| B-181 | candidates per call; refusals; splits | 17, 34; ts 5 | 20; ts 1 | 22, 43, 59; ts 12 | 18, 34, 58; ts 9 | 21, 39, 76; ts 7 | 24; ts 1 | 23, 41; ts 1 | 26, 45, 48; ts 0 | largest keyless call 76 rows, keyed 128 rows (R2's third call, 4 fetch outputs); at most 1 page without picture per call; timelines up to 12 candidates; no refusal, no split (limits 400 and 100) |
| B-146 | Bing searches; `parse_failed` | 1; 0 | 1; 0 | 1; 0 | 1; 0 | 1; 0 | 1; 0 | 1; 0 | 1; 0 | 17 Bing searches with a window (8 keyless, 9 keyed including two in runs the agent restarted), 0 `parse_failed`: the tile variant was not met; nothing copied |
| B-147 | Lens: seconds, attempts, outcome | 40 s, 2, ok | - | ok | ok | ok | - | ok | ok | 13 Lens searches with a window (6 keyless, 7 keyed): 2-3 puzzle attempts and about 40-60 s to results each (maintainer's summary; R1 timed: 40 s, 2 attempts); 12 `ok`, 1 `blocked` (keyed R5's first run, which the agent restarted); none came near 120 s (`VERIFY_WAIT_S`) |
| B-210 | redacted query values | none | none | none | none | none | none | none | none | one form met (R1: `?token=REDACTED` on an image CDN address), not a search URL, not quoted: no effect |
| B-211 | search routes off the list | none | none | none | none | none | none | none | none | none met |
| B-212 | words split over query values | none | none | none | none | none | none | none | none | none met |
| B-213 | results pages fetched again | none | none | none | none | none | none | none | none | none met |
| B-214 | values encoded twice or base64 | none | none | none | none | none | none | none | none | none met |
| B-215 | unlisted archive or proxy copies | none | none | none | none | none | none | none | none | none met (a publisher's own `/amp/` page in R3 is not a cache) |
| B-216 | open redirects with a base64 target | none | none | none | none | none | none | none | none | none met (no fetch had redirects of that form) |

(c computed, r read, o observed, i inferred, d detector; ts candidates dated by `firstseen.py`.)

### Ideas to watch

| Idea | What to record | Runs where met | Observation |
|---|---|---|---|
| I-001 | one account or service counted twice under alias names | R4 (related) | no alias double count; a syndicated copy of a review on another domain counts as a second origin (the agent gave it strength 2); no status changed |
| I-017 | R7: length, keyframes, `forensics.py` seconds | R7 | 42.7 s video, 13 keyframes, about 38 s (no keys) and 14 s (keys): under a minute; no video over a minute was in the set |
| I-018 | items a geolocation step or shadow could settle | R2, R3 (R8) | R2: a railway cutting (Adamuz vs Urda); R3: a city skyline seen from hills (Tehran vs a flat port): neither tried beyond an `observed` item and a night `sun` check; R8: the inscription identified the memorial, whose location a page documents |
| I-019 | weather contradicting the false claim | R2 (weak), R8 | R2: frost on the hillside fits January better than late October: no weather call; R8: Open-Meteo consistent with a sunlit day (information only) |

### Linux replay

Container `irr-validate:local` (Ubuntu 24.04, Python 3.15.2, exiftool 12.76, OpenCV 4.14.0), `--network none`,
the keyless HTTP cache as fixtures; every call exit 0; compared by content (rows keyed by image and keyframe).

| ID | Verdict equal? | Match rows equal (class, `near_threshold`)? | Timeline equal? | Forensics, aigen equal? | Intake (and keyframes) as expected? | Findings |
|---|---|---|---|---|---|---|
| R1 | yes | **no: the deciding row `crop` 37.75 dB (746 inliers) on Windows, `edited` 32.79 dB (661 inliers, 1.09 % blocks) on Linux; `near_threshold` false on both** | **no: no earliest copy on Linux** | yes | yes | a Linux run from scratch would end `UNVERIFIED`: B-106 met on a deciding row |
| R2 | yes | yes | yes | yes | yes | none |
| R3 | yes | classes equal; one `near_threshold` flag differs (uncited) | earliest equal | yes | yes | a near-limit flag that differs between platforms |
| R4 | yes | yes (drifts under 0.6 dB) | yes | yes | yes | none |
| R5 | yes | **no: an uncited row `edited` 36.3 dB vs `different` 22.1 dB** | earliest equal | yes | yes | class change on an uncited row |
| R6 | yes | yes | yes | yes | yes | none |
| R7 | yes | yes | yes | yes | yes: 13 keyframes at the same times | none |
| R8 | yes | yes | yes | yes | yes (exiftool version and raw tags) | none |

### Extra runs

- **R9 (R5's file, every search declined):** `UNVERIFIED` with the skip notice in the answer and the report, no
  upload and no web search (2 min); the deciding evidence of R5 came only from the search.
- **Baseline (a plain prompt, no skill):** the same eight files and prompts, one fresh assistant each. Without
  tools: Sonnet 5.5 2 agreed with the fact-check, 2 leaned right, 2 mixed, 2 wrong (an AI image and the edit
  called genuine); Opus 5.5 6, 1, 1, 1 (the edit called genuine). Opus 5.5 with web search: 7 agreed, 1 mixed
  (a sourced but wrong sub-claim). The skill: 2 (no keys) and 3 (keys) decided, 0 wrong. Every item is a
  published fact-check, which a text search finds; the plain answers carry no file-backed evidence.

## Release checks (filled in by the maintainer)

Once per milestone, on one commit of `main` (`git switch main && git pull`), after the code
tasks of the milestone are merged. The milestone close reads this table and re-runs nothing
(`docs/dev/WORKFLOW.md`, "Checks").

1. Linux, full suite, in WSL2 (or the container of "Linux run with private inputs", or Run
   workflow `ci` with `tier=full` on `main`): `IRR_REQUIRE_TOOLS=1 bash scripts/dev/verify.sh`
2. Native Windows, offline suite with the pinned tools, in Git Bash (or Run workflow `windows`
   on `main`, about 100 included minutes):
   `IRR_REQUIRE_TOOLS=1 uv run --frozen --python 3.11 pytest -q` and the same with `--python 3.14`

Run the checks one after another on an otherwise idle machine. Under load, two timing tests
fail, and both pass alone (M5-09, M5-11):

- `test_detector_clamp_loop_terminates` (a 20 s subprocess timeout);
- `test_results_that_never_settle_are_read_at_the_deadline` (reads counted before a deadline).

For the Linux full suite, the container needs a `git archive` of the whole commit. The "Linux run
with private inputs" image holds only `skills/`, `pyproject.toml` and `uv.lock`, so it has no
tests. It also needs `git init` in the extracted tree, because
`test_gitattributes_keep_lf_and_binary_fixtures` runs `git check-attr`. To run the Windows suite
on a commit other than the checkout, use a git worktree of it, with `UV_PROJECT_ENVIRONMENT` set
to a separate folder for each Python version.

| Check | Commit of `main` | Where (local / run link) | Result | Notes |
|---|---|---|---|---|
| Linux full suite | a4fed1a | local container, Ubuntu 24.04.5, Python 3.15.2 | pass: 7526 passed, 7 skipped, 33 xfailed; format, lint, mypy (Linux, win32), inline deps | 2026-11-25 |
| Windows, Python 3.11 | a4fed1a | local, Python 3.11.15 | **fail**: 2 failed, 7426 passed, 105 skipped, 33 xfailed | `tests/test_settings.py` deep-nesting tests: Python 3.11's `tomllib` raises no `RecursionError` for 4000 nested dotted keys, and `irr_common/settings.py` detects a too-deep file only through it (M6-08 code; M6-11) |
| Windows, Python 3.14 | a4fed1a | local, Python 3.14.6 | pass: 7451 passed, 82 skipped, 33 xfailed | - |

## After the results: re-filing the deferred items

The PR that records these results does the following, so that nothing is lost when M6 closes
(the M6-05 spec, acceptance criterion 4):

- **Re-file the deferred items.** It files B-019, B-087, B-143, B-146, B-181 and B-210 to B-216
  again as open backlog items in `docs/dev/PLAN.md`. Each gets its data from the Deferred data
  table and a new target: a decision task (`[ARCH]`, for the rule questions), M6-99, or M7. In
  the backlog, the old ticked line of each points to its new line.
- **B-147.** It records the Lens times against `VERIFY_WAIT_S` for the maintainer's decision.
  B-147 itself stays ticked: it was placed in M6-01.
- **Departures, misses, slow steps and report faults.** These become follow-up tasks or backlog
  items, as M5-08 did for M5-07.
- **Ideas.** An idea whose trigger was met (I-017, I-018, I-019) gets a line under its entry in
  `docs/dev/IDEAS.md`. I-001 gets one as well, with what was found.
- **Cleanup.** The work folders `$HOME\irr-m6-05\` and `validation-media/M6-05/` stay until M6
  closes; then the maintainer deletes what is no longer needed.

## Follow-ups

Issues found and the tasks created for them. Every issue below goes to **M6-11** (`[ARCH]`, the decision round
with the maintainer on the M6-05 findings), which records a decision for each and creates the fix tasks; **M6-12**
(`[MAINTAINER]`) re-runs the release checks and a reduced validation on these items after the fixes. The
deferred backlog items were re-filed as B-228 to B-239 (by: M6-11), and B-226 was moved to M6-11.

- Code and wording, no rule change: the Git Bash rewrite of `--pointer` (15 of 16 runs); Python 3.11 accepts a
  too-deeply-nested settings file (release check); a page picture under a PageSpeed or CDN name loses its archive
  date (cost R5 with keys its verdict); `/result/earliest` can be a near-limit `different` row (cost R4 its gate);
  `report.py` refuses a draft without a visible reason; `--family` not validated; "(the agent's heading)" prefix;
  page chrome in credits and glued page text; evidence image (skipped panel numbers, UTC claim labels, blank
  areas, no panel for the compared original or the deciding signature); the answer's length and verdict sentence,
  the verdict wording "No verdict ... Confidence: none", "no API keys" said with only the Fact Check key set.
- Procedure in the skill text: the search stops on copies that cannot decide (R2, R6, R7); no way to withdraw an
  evidence item, so agents restart runs; agents' open web search outside the skill; no geolocation step.
- Rule questions: a corner logo makes an earlier copy `edited`; `FACTCHECK_MATCH` needs the review's lead
  picture; no fact-check gate for AI or edit ratings; an original with a colour shift is `different`; keyframes
  miss the frame an earlier page shows; the signed capture time is not used for the time claim; a deciding row
  changes class between platforms without `near_threshold`; strengths above what a file shows are not flagged.
