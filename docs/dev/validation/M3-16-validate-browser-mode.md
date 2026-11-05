# M3-16: Browser-mode validation on the M3-08 cases

- Status: done
- Prepared by: Claude, 2026-11-05
- Run by: maintainer with a local Claude session, 2026-11-05 (`main` at `47451e6`)
- Windows check: `windows` workflow on `main` at `3ce780a` (M3-17 and the ADR-0019 section 9
  amendment merged): [run 26](https://github.com/mldll/is-it-really-real/actions/runs/42025171733),
  green, 2026-11-05.

## Purpose

Run browser mode (`browsersearch.py`, ADR-0019 with the M3-17 amendment and the amended
section 9) on the six M3-08 cases, on native Windows (live) and on Linux (replay of the saved
pages), and show:

- whether Bing and Google Lens in the browser find what the manual search of M3-08 found, and
  the copy the fact-check names;
- how often an engine shows a verification page or a consent dialog when searches are spaced as
  a person would use the skill, and whether a visible window or `--headless` makes a difference;
- how long a search takes, and how long `fetch.py`, `match.py` and `firstseen.py` take with page
  pictures (ADR-0020 section 5's estimates);
- what the page pictures of ADR-0020 give: how many page-only candidates reach a class above
  `different`, why the others did not (`pages_without_picture`), where M3-08's hand-picked
  pictures sit in their pages' `image_urls` (this sets `K`), unrelated page pictures above
  `different`, `edited` rows from page pictures (the `LOCAL_EDIT` risk M4-00 decides), and ties
  for the earliest copy;
- how many default-view candidates `match.py` classes `different` (similar pictures, not
  copies), per engine, and against API mode where a key is present;
- that a saved result page parses to the same candidates on Linux;
- what `doctor.py` reports as `browser` on both platforms.

Changing a parser, an engine, `K` or a rule is out of scope: the numbers go to a fix task,
M4-00 or M6-01 (`SKILL.md`).

## Prerequisites

- The repository at `main` on the Windows machine with `uv sync` run once, at `3ce780a` or
  later (M3-17's parsers and the ADR-0019 section 9 amendment). exiftool and ffmpeg as in
  M2-08 (`doctor.py` exits 0).
- **Google Chrome** (or Microsoft Edge) installed. `doctor.py` prints the browser it would use on
  its `browser` line. Playwright for Python is installed into the script's environment by the
  first `browsersearch.py` call (it is in the script's PEP 723 header); with Chrome or Edge
  installed no separate Chromium download is needed.
- Network on the Windows machine. `web.archive.org` reachable (as in M3-08).
- The maintainer at the screen for every visible-window search: a verification page may appear,
  and the window waits 120 s for it to be solved (ADR-0019 section 4, step 5). Have a clock or
  stopwatch at hand to note how long a challenge took.
- Time: 24 browser searches spaced at least 5 minutes apart (step 2), plus `fetch.py`,
  `match.py` and `firstseen.py` per case. Plan for about half a day; the cases may run on
  different days (note the first Lens search of each day).
- Docker for the Linux replay (`docs/dev/validation/README.md`, "Linux run with private
  inputs").
- Optional, for API mode (step 4): a Google Cloud Vision key (first 1,000 searches a month free)
  or a TinEye key. Set it in the terminal only (step 4 reads it without echo), never in a file
  of the repository or a message to a Claude session.
- Inputs: the M3-08 case folders `validation-media/M3-08/C1` to `C6` (git-ignored, on the
  maintainer's machine; `docs/dev/validation/README.md`, "Local test media"), unchanged:
  `subject.<ext>`, `factcheck.txt` (the copies the fact-check names), the engines' manual
  results files `bing.txt` and `google-lens.txt` where they exist (C4 and C5 have no `bing.txt`,
  C5 no `google-lens.txt`), and `case.md`. The outputs of this runbook go to
  `validation-media/M3-16/C<n>/` (create the folders).

  | Case | Subject | Claimed start (`--before`) | M3-08 verdict (Windows, manual search) |
  |---|---|---|---|
  | C1 | `subject.png` | 2025-01-15 | `OUT_OF_CONTEXT` (high) |
  | C2 | `subject.png` | 2016-10-06 | `OUT_OF_CONTEXT` (medium) |
  | C3 | `subject.jpg` | 2024-10-07 | `OUT_OF_CONTEXT` (high) |
  | C4 | `subject.mp4` (3 keyframes; the engines get the first) | 2023-12-03 | `OUT_OF_CONTEXT` (medium) |
  | C5 | `subject.png` | 2016-01-01 | `UNVERIFIED` |
  | C6 | `subject.png` | 2025-06-14 | `OUT_OF_CONTEXT` (medium) |

## Conventions

- Commands are written on one line with forward slashes: they run unchanged in PowerShell, Git
  Bash and bash. `S` stands for `skills/is-it-really-real/scripts`, spelled out in full below.
- `<run>` is the run directory that `board.py init` prints on its `run:` line, `<sha8>` the
  first 8 hex digits of the subject's SHA-256 (the suffix of the run ID and of the default
  output names; `browsersearch.py` prints its saved page as `search/browser/<engine>-<sha8>.html`).
- **Two runs per case.** `browsersearch.py` saves its page at a fixed path per engine and
  subject, so a second search of the same engine in the same run replaces the first one's page.
  Each case therefore has a **visible run** (both engines with a window, then the fetch, match
  and first-seen steps) and a **headless run** (both engines with `--headless`, searches only).
  API mode, where a key is present, gets a third run (step 4), so the browser-mode match record
  holds browser candidates only.
- **Timing.** The envelopes record when a call ended, not how long it took. Time each call with
  this PowerShell function (define it once per terminal):

  ```powershell
  function Timed { $s = Get-Date; uv run @args; $code = $LASTEXITCODE; "{0:N0} s, exit {1}" -f ((Get-Date) - $s).TotalSeconds, $code }
  ```

  and call `Timed skills/is-it-really-real/scripts/<script>.py ...` instead of `uv run
  skills/...`. In Git Bash, put `time` in front of `uv run`. A visible-window search's time
  includes the time a person took to solve a verification page: note that separately.
- **Spacing.** At least 5 minutes between any two browser searches (not back to back as in
  M3-17), one case at a time. The fetch, match and first-seen steps of the visible run usually
  fill that gap before the headless searches. Note the clock time (UTC) of each search; the
  helper prints each envelope's `created_at`.
- Exit 3 from `browsersearch.py` with outcome `blocked`, `consent`, `timeout` or `parse_failed`
  is a result to record, not a failure of the runbook: the envelope, the saved page and the
  screenshot are still written. Continue with the next step.
- The helper `irr-runs/m3_16_tables.py` (appendix; read-only, standard library only) prints the
  result rows of a run. Save it once from the appendix.
- A local Claude session may run the commands and the helper. The maintainer solves
  verification pages and looks at candidate pictures by eye. The inputs are public fact-check
  media, but a saved Google verification page and its screenshot show the machine's IP address:
  they stay local, and a Claude session does not open the `search/browser/` page or screenshot
  of a search that showed a verification page (what a session reads goes to the model
  provider, `docs/dev/validation/README.md`, "Claude sessions"). The helper reads only the
  envelopes and the fetched pages.

## Steps

### 1. Smoke test and `doctor.py` (Windows)

```powershell
uv run skills/is-it-really-real/scripts/doctor.py
uv run python scripts/dev/run_case.py cases/ooc-0001
uv run skills/is-it-really-real/scripts/browsersearch.py --help
uv run skills/is-it-really-real/scripts/fetch.py --help
uv run skills/is-it-really-real/scripts/match.py --help
uv run skills/is-it-really-real/scripts/firstseen.py --help
```

The `--help` calls fill each script's environment once (Playwright, OpenCV), so the timed calls
below do not include an install. `doctor.py` exits 0. Note the browser channel and version of
its `browser` line (for example `chrome 156.0.8078.80`; not the path, which can hold the Windows
user name) and its `api keys` line in the doctor table. The case prints `ooc-0001 [main]: OUT_OF_CONTEXT: ok` and
`ooc-0001 [claim-after-capture]: UNVERIFIED: ok`.

### 1b. `K` and B-113 from the M3-08 runs (Windows, no network)

Browser mode's default views mostly give the picture's own address, so few of its candidates
are page-only, and `K` is then rarely exercised. The M3-08 runs fetched the page of every
hand-picked picture, and their page items list the page's `image_urls`. The helper reports,
for each hand-picked picture, its index there, or where the saved HTML holds it when the list
lacks it. Find each case's M3-08 run (Git Bash; the latest if several):

```bash
grep -l '"M3-08 C1:' irr-runs/2026*/board.json
```

and, for each case:

```powershell
uv run python irr-runs/m3_16_tables.py report <M3-08 run> validation-media/M3-08/C1 --out validation-media/M3-16/C1/tables-m3-08.md
```

Fill in table 2b from its "pictures M3-08 picked by hand" section. A picture at index 0 to 3 is
within the default `K` when the pictures before it pass the size floor; 4 to 7 needs `K` = 8;
`not listed` is B-113's case, with where the HTML holds it.

### 2. Each case, Windows, live

Repeat 2.1 to 2.6 for C1 to C6, one case at a time.

**2.1 Visible run: board and intake.**

```powershell
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject validation-media/M3-08/C1/subject.png --context "M3-16 C1 visible"
uv run skills/is-it-really-real/scripts/intake.py --run <run>
```

(`subject.jpg` for C3, `subject.mp4` for C4. No claim is needed: this runbook gives no
verdict. For C4, intake extracts the keyframes, and the engines get the first one.)

**2.2 Visible run: Bing, then Google Lens, each in a window.**

```powershell
Timed skills/is-it-really-real/scripts/browsersearch.py --run <run> --engine bing --allow-upload --out search/browsersearch-bing.json
```

At least 5 minutes later:

```powershell
Timed skills/is-it-really-real/scripts/browsersearch.py --run <run> --engine google-lens --allow-upload --out search/browsersearch-google-lens.json
```

Watch the window. For each search note in the results table:

- whether a verification page appeared (Google's "unusual traffic" page, `google.com/sorry/`;
  Bing's "One last step" page), whether it was a checkbox or a picture puzzle, and how many
  seconds solving it took. Solve it within the 120 s the window waits; if it cannot be solved,
  let it time out (outcome `blocked`);
- whether a consent dialog appeared (none did on the maintainer's network in M3-17). If one did,
  copy the saved page `search/browser/<engine>-<sha8>.html` and its `.png` from the run to
  `validation-media/M3-16/consent/<case>-<engine>.html` (and `.png`): a later task trims it into
  a parser fixture. Do not commit or attach it;
- the outcome and the number of candidates (`browsersearch.py` prints both), and the time from
  `Timed`.

**2.3 Visible run: fetch, match, first-seen.** One `fetch.py` call per engine that gave
candidates (skip an engine whose outcome was not `ok`; skip the whole step when neither was),
then one `match.py` call over the fetch outputs that exist (a missing `--fetch` file exits 2),
then `firstseen.py`:

```powershell
Timed skills/is-it-really-real/scripts/fetch.py --run <run> --candidates search/browsersearch-bing.json --top 25 --out fetch/fetch-bing.json
Timed skills/is-it-really-real/scripts/fetch.py --run <run> --candidates search/browsersearch-google-lens.json --top 25 --out fetch/fetch-google-lens.json
Timed skills/is-it-really-real/scripts/match.py --run <run> --fetch fetch/fetch-bing.json --fetch fetch/fetch-google-lens.json --out match/match.json
Timed skills/is-it-really-real/scripts/firstseen.py --run <run> --match match/match.json --out timeline/firstseen.json
```

- `fetch.py` uses the default `--page-pictures 4` (ADR-0020). Its summary counts page pictures
  and `too_small` items.
- `match.py` takes at most 400 fetched images per call. If it exits 2 with "candidate images;
  at most 400 per call", run it once per fetch output (`--out match/match-bing.json`,
  `match/match-google-lens.json`) and `firstseen.py` on each, and note it.
- `firstseen.py` takes at most 100 rows above `different`; if it exits 2 for that, the same
  split applies. Its summary shows `archive: cdx`; `availability_only` means some CDX lookups
  failed (rerun once later, as in M3-08).

**2.4 Result rows.**

```powershell
uv run python irr-runs/m3_16_tables.py report <run> validation-media/M3-08/C1 --before 2025-01-15 --out validation-media/M3-16/C1/tables-visible.md
```

(`--before` is the case's claimed start from the prerequisites table.) Open the file. It holds:

- **searches:** per envelope the outcome, the candidates (with a picture address, page-only),
  the number of `POST`s (a second one is a verification page that was solved) and whether a
  `google.com/sorry/` page was opened, whether a copy the fact-check names
  (`factcheck.txt`, by page or picture address) is among the candidates, and how many of the
  pages of the engine's M3-08 results file are among them;
- **rows by class,** per search, apart for the engine's own candidates and for page pictures:
  the `different` count of the candidate rows is the "similar pictures, not copies" number
  (page pictures are other pictures their pages name, such as related articles);
- **named copies among the rows:** the match rows whose page or picture address is one that
  `factcheck.txt` names, with their class;
- **page-only candidates,** per search: how many got at least one page-picture row above
  `different`, and `pages_without_picture` by reason;
- **page-picture rows above `different`:** look at each file under `<run>/pages/images/` against
  the subject. Count those that do not show the subject's picture (unrelated pictures above
  `different`; expected 0);
- **`edited` rows:** for each, open the mask (`match/diffs/`) and the picture, and note what
  differs (for a page picture, typically a publisher's overlay on an `og:image`: a logo, a
  caption bar);
- **pictures M3-08 picked by hand:** for each line of the engine's M3-08 results file, whether
  its page is among the browser candidates and how the candidate reached `match.py`:
  - `names a picture`: the engine gave the picture's address (same as hand-picked, or another);
  - `page-only`: the hand-picked picture's index in the page's `image_urls` and the outcome of
    its page-picture item (`fetched`, `too_small`, or `not requested` when it lies beyond the
    first `K` pictures that passed the floor);
  - `not listed`: where the saved page HTML holds it instead (`srcset`, `data-src`, other
    attributes, script or JSON text, or not at all: loaded by script). This is B-113's number;
- **first-seen:** archive statuses, the earliest copy, whether the earliest copy is a tie and of
  which kind (`one page, N picture URLs`, `one picture URL, N pages`, `mixed`), and other
  same-second ties;
- **rows that could give `EARLIER_COPY`:** near-duplicate rows found in the archive with
  matching bytes more than 24 hours before the claimed start, on a fetched page. An indicator of
  what browser mode alone would let the agent cite, not a verdict.

Fill in tables 1 to 3 and 5 for the visible run.

**2.5 `K` = 8 rerun (only when needed).** When the hand-picked table shows a picture `not
requested` (listed in `image_urls`, but beyond the first 4 that passed the floor), fetch that
engine's candidates again with `K` = 8 into a folder of their own, and match them alone (a
picture `not listed` is not found by a larger `K`: it is B-113's case):

```powershell
Timed skills/is-it-really-real/scripts/fetch.py --run <run> --candidates search/browsersearch-bing.json --top 25 --page-pictures 8 --out fetch/k8/fetch-bing.json
Timed skills/is-it-really-real/scripts/match.py --run <run> --fetch fetch/k8/fetch-bing.json --out match/match-k8-bing.json
uv run python irr-runs/m3_16_tables.py report <run> validation-media/M3-08/C1 --fetch-dir fetch/k8 --match match/match-k8-bing.json --timeline none --out validation-media/M3-16/C1/tables-k8-bing.md
```

(the same for `google-lens`). Fill in table 4.

**2.6 Headless run.** At least 5 minutes after the visible run's last search:

```powershell
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject validation-media/M3-08/C1/subject.png --context "M3-16 C1 headless"
uv run skills/is-it-really-real/scripts/intake.py --run <run>
Timed skills/is-it-really-real/scripts/browsersearch.py --run <run> --engine bing --allow-upload --headless --out search/browsersearch-bing.json
```

At least 5 minutes later:

```powershell
Timed skills/is-it-really-real/scripts/browsersearch.py --run <run> --engine google-lens --allow-upload --headless --out search/browsersearch-google-lens.json
uv run python irr-runs/m3_16_tables.py report <run> validation-media/M3-08/C1 --out validation-media/M3-16/C1/tables-headless.md
```

No window opens: a verification page ends the search at once with `blocked` (exit 3). Fill in
the headless rows of table 1 from the helper's searches table. In the notes, compare the
candidates with the visible run's (same pages, same order?). The page-picture numbers cover the
visible run only; when the headless candidates differ much, say so.

### 3. Linux replay of every saved page (local container, no network)

Copy each run of step 2 (visible and headless) into the Linux runs folder, in Git Bash on the
host:

```bash
mkdir -p irr-runs/linux
cp -r irr-runs/<run> irr-runs/linux/
```

Build the image of `docs/dev/validation/README.md` ("Linux run with private inputs") with this
warm-up instead of the README's three `uv run` lines (the container has no network, so the
script environments must be filled during the build):

```dockerfile
RUN uv run skills/is-it-really-real/scripts/doctor.py \
 && uv run skills/is-it-really-real/scripts/browsersearch.py --help > /dev/null
```

(`doctor.py` checks exiftool and ffmpeg for real; a missing browser leaves its exit code 0.) Start
it with only the Linux runs folder mounted (Git Bash; elsewhere `$PWD` for `$(pwd -W)`):

```bash
MSYS_NO_PATHCONV=1 docker run --rm -it --network none \
  --mount "type=bind,src=$(pwd -W)/irr-runs/linux,dst=/work/irr-runs" \
  -e IRR_OFFLINE=1 irr-validate:local bash
```

Inside, first `doctor.py`, then for each copied run and each engine whose saved page exists
(`ls irr-runs/<run>/search/browser/`):

```bash
uv run skills/is-it-really-real/scripts/doctor.py
uv run skills/is-it-really-real/scripts/browsersearch.py --run irr-runs/<run> --engine bing --from-page search/browser/bing-<sha8>.html --out search/replay-bing.json
uv run skills/is-it-really-real/scripts/browsersearch.py --run irr-runs/<run> --engine google-lens --from-page search/browser/google-lens-<sha8>.html --out search/replay-google-lens.json
```

Note `doctor.py`'s `browser` line (expected: `none`, with the install hint; the image has no
browser) in the doctor table. A replay of a `blocked` or `parse_failed` page exits 3 with the
same outcome; that is expected. Then, on the host, per copied run:

```bash
uv run python irr-runs/m3_16_tables.py compare irr-runs/linux/<run>
```

Each replay line must read `identical` (same outcome, same candidates as the Windows envelope
that saved the page); the helper exits 1 otherwise. Fill in the Linux rows of table 1.

### 4. API mode (optional, needs a key)

On at least two cases, in a **new** run each (2.1 with `--context "M3-16 C1 api"`), for each
engine whose key is present:

```powershell
$env:IRR_GOOGLE_VISION_API_KEY = Read-Host -MaskInput "Vision key"
Timed skills/is-it-really-real/scripts/revsearch.py api --run <run> --engine vision --allow-upload --limit 25 --out search/revsearch-vision.json
Remove-Item Env:IRR_GOOGLE_VISION_API_KEY
```

```bash
read -rs -p "Vision key: " IRR_GOOGLE_VISION_API_KEY && export IRR_GOOGLE_VISION_API_KEY && echo
uv run skills/is-it-really-real/scripts/revsearch.py api --run <run> --engine vision --allow-upload --limit 25 --out search/revsearch-vision.json
unset IRR_GOOGLE_VISION_API_KEY
```

(`Read-Host -MaskInput` needs PowerShell 7; in PowerShell 5 use
`$k = Read-Host -AsSecureString "Vision key"; $env:IRR_GOOGLE_VISION_API_KEY = [System.Net.NetworkCredential]::new('', $k).Password; Remove-Variable k`,
or Git Bash. For TinEye: `IRR_TINEYE_API_KEY`, `--engine tineye`,
`--out search/revsearch-tineye.json`.) Then 2.3 with `--candidates search/revsearch-vision.json`
(or `-tineye`) and `--out fetch/fetch-vision.json`, `match.py` with the API fetch outputs, and
2.4 with `--out validation-media/M3-16/C1/tables-api.md`. Cloud Vision's
`pagesWithMatchingImages` can name pages without a picture: their page pictures are fetched as
for browser mode. Fill in the API rows of tables 1 and 2 and note the searches used and their
cost.

### 5. Facts left from M3-08 (Windows, a browser)

M3-08 left two checks for a local session with a browser (its spec, "Follow-ups"). Open each
page in the maintainer's own browser and fill in the facts table:

- **B-111:** where `https://www.bing.com/visualsearch` (the Bing address in
  `data/search-engines.json`, printed by `revsearch.py links`) lands, and where
  `https://www.bing.com/visualsearch?setlang=en` (`browsersearch.py`'s start address) lands.
  If the first lands on a Microsoft product page and the second on Bing's upload page, B-111
  stays a fix of the manual-mode address only.
- **Facts marked "(snippet)" in `docs/DATA-SOURCES.md`** (taken from search snippets in a cloud
  session, never opened): for each, whether the source page says what the row says.

## What to check

- **Step 1:** both `ok` lines; `doctor.py` exit 0 with a browser on its `browser` line.
- **Searches (table 1):**
  - Bing with a window: outcome `ok` and candidates in every case is the expected result
    (M3-17 saw no challenge on Bing's default view). Each `blocked` is recorded with its kind
    of challenge.
  - Lens with a window: how many searches showed a verification page, and how long solving it
    took; whether the first Lens search of a day differs from later ones.
  - Headless: the same per engine; a verification page ends a headless search at once.
  - Consent: any consent dialog is a finding (its page is kept for a parser fixture). An
    outcome `consent` means the "Reject all" label did not match.
  - Named copy: whether the browser candidates include a copy `factcheck.txt` names, against
    M3-08's manual search of the same engine (prefilled column).
  - `parse_failed` or `timeout` on a page that shows results in the screenshot is a parser
    finding (fix task, with the saved page).
- **Page pictures (table 2):** per case and engine the numbers of deliverable 1 of the spec.
  Expected: unrelated page pictures above `different`: 0 (any other count goes to M4-00).
  Every `edited` row from a page picture is recorded with what differs (input for M4-00's
  `LOCAL_EDIT` decision).
- **Times (table 3):** against ADR-0020 section 5 (`fetch.py` about 3 to 5 minutes for both
  engines; `match.py` about 1 to 1.5 minutes for a still subject, 3 to 4 for a video) and
  M3-08's times.
- **`K` (tables 2b and 4):** how many hand-picked pictures lie within the first 4, within the
  first 8, or outside `image_urls`, and where the HTML holds the latter (B-113).
- **Outcome per case (table 5):** whether browser mode alone gives rows that could give
  `EARLIER_COPY` where M3-08's manual search reached `OUT_OF_CONTEXT`.
- **Linux (table 1, step 3):** every replay `identical`. A difference is a finding, except
  for a live search that ended `timeout` or `unavailable` with a partial page saved: `--from-page`
  never gives those outcomes, so its replay reads `DIFFERENT` (expected; note it). A search
  whose page was not saved has no replay.
- **`doctor.py` (doctor table):** Windows names the browser `browsersearch.py` used (the
  envelopes' `browser` and `browser_version` agree with it); Linux in the container `none`.
- **Facts (step 5):** each row confirmed or corrected; a correction goes to `docs/DATA-SOURCES.md`
  in a follow-up commit, and B-111 stays open until its fix.

## Results (filled in by the maintainer)

Run on 2026-11-05, 15:49-17:35 UTC, by the maintainer with a local Claude session, on Windows 11
with Chrome 156.0.8078.80 and `main` at `47451e6`. Claude ran the commands and the helper. The
maintainer watched the windows, solved the verification pages, and compared the flagged
pictures with the subjects by eye. By the maintainer's decision during the run, C5 was not run,
and only C1 to C3 got a headless run (spec, "Decisions"). API mode was not run: no key.

Summary:

- **Bing with a window** gave `ok` in 5 of 5 searches, 15-23 s each, with no verification page
  and no consent dialog. Its default view holds similar pictures: of 88 fetched candidates,
  83 are `different`, and only 5 are copies (C2, C3, C6).
- **Google Lens with a window** gave `ok` in 5 of 5 searches, 53-115 s each, but showed a
  picture puzzle every time.
  - Solving took 2 to 5 attempts and about 40 to 100 s.
  - The maintainer's answers were sometimes rejected although correct (C6: 5 attempts).
  - One search started 3 minutes after the previous one instead of 5 (C1). The first Lens
    search of the day (C1) did not differ from the later ones.
  - Of 86 fetched candidates, 63 are `different` and 23 are copies.
- **Headless:** Lens was `blocked` at once in 3 of 3. Bing gave `parse_failed` in 2 of 3: a tile
  variant without page or picture addresses (`istk` keys; finding). Two Bing searches of the
  same picture shared only 4 of 25 pages (C2).
- **Against M3-08's manual search:** the named copy was among the browser candidates in 1 of 5
  cases (C1, Lens rank 1); M3-08's manual search had found it in 3 of these 5.
  - Rows that could give `EARLIER_COPY`: C1 1 (aljazeera.com, the copy M3-08 cited), C3 1 (a
    doubtful match, see table 5), C2, C4 and C6 none.
  - M3-08 reached `OUT_OF_CONTEXT` in all five through copies that browser mode did not return.
  - Browser mode alone, as it is now, does not stand in for M3-08's manual search.
- **Page pictures (ADR-0020):**
  - Browser candidates mostly name their picture (only 4 of the 250 candidates of the visible searches were page-only), so `K` was
    rarely exercised. The 4 page-only pages gave 16 page pictures, 2 of them copies (C1).
  - Unrelated page pictures above `different`: 0. `pages_without_picture`: none. No `edited`
    row from a page picture.
  - On the M3-08 runs (table 2b), 19 of the 34 hand-picked copies lie within the first 4
    `image_urls`, 3 more within 8, and 9 at index 8 or later; 2 are only in `srcset` or
    `data-src` (B-113), and 1 page was not fetched.
- **`LOCAL_EDIT` risk:** one candidate row (not a page picture) is `edited`: a fact-checker's
  copy with an added "Fake" label (C2), correctly located by the mask.
- **Times:** `fetch.py` for both engines 134-269 s (ADR-0020: 180-300 s); `match.py` 11-65 s for
  32-45 rows (estimate 60-90 s; 38 s for the video); `firstseen.py` 6-46 s.
- **Linux:** 16 of 16 saved pages replay to identical outcomes and candidates. `doctor.py` reports
  `chrome 156.0.8078.80` on Windows and `none` in the container.
- **Facts (step 5):** five of the six "(snippet)" facts are confirmed and updated in
  `docs/DATA-SOURCES.md`; the Cloud Vision Web Detection price still rests on a snippet. B-111:
  both Bing addresses land on a Microsoft product page that still carries Bing's upload box.

Table 1, searches (one row per search on Windows; one row per run on Linux):

| Case | Platform | Engine | Window | Time (UTC) | Outcome | Candidates | Named copy among candidates | M3-08 manual: named copy found | M3-08 pages among candidates | Seconds | Challenge (none, checkbox, puzzle; s to solve) | Consent dialog | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | Windows | bing | visible | 15:49:28 | `ok` | 25 (25 with a picture) | no | no | 1 of 9 | 23 | none | no | - | |
| C1 | Windows | google-lens | visible | 15:52:44 | `ok` | 25 (24 with a picture, 1 page-only) | yes (K1, rank 1, aljazeera.com) | yes (1st) | 5 of 6 | 85 | puzzle, solved at the second try; about 70 | no | - | first Lens search of the day; started 3 min after the Bing search, not 5 |
| C1 | Windows | bing | headless | 16:04:01 | `parse_failed` | 0 | no | no | 0 of 9 | 58 | none | no | - | **finding:** the upload went through and Bing answered a results page (1.1 MB, the same tabs and about 87 tiles), but its tiles carry no page address (`purl`) and no picture address (`mediaurl`): another tile layout for a headless browser. Saved page kept in the run |
| C1 | Windows | google-lens | headless | 16:10:01 | `blocked` | 0 | no | yes (1st) | 0 of 6 | 9 | verification page at once (`google.com/sorry/`) | no | - | |
| C2 | Windows | bing | visible | 16:15:10 | `ok` | 25 (25 with a picture) | no | yes | 0 of 4 | 17 | none | no | - | |
| C2 | Windows | google-lens | visible | 16:20:28 | `ok` | 25 (25 with a picture) | no | yes | 4 of 7 | 55 | puzzle, 2 attempts, about 40 | no | - | |
| C2 | Windows | bing | headless | 16:29:31 | `ok` | 25 (22 with a picture, 3 page-only) | no | yes | 0 of 4 | 19 | none | no | - | only 4 of its 25 pages are among the visible search's 25, in another order: Bing's default view varies between searches. The page has the usual tile layout (unlike C1's headless search) |
| C2 | Windows | google-lens | headless | 16:34:54 | `blocked` | 0 | no | yes | 0 of 7 | 9 | verification page at once (`google.com/sorry/`) | no | - | |
| C3 | Windows | bing | visible | 16:43:43 | `ok` | 25 (24 with a picture, 1 page-only) | no | no | 0 of 1 | 19 | none | no | - | |
| C3 | Windows | google-lens | visible | 16:49:03 | `ok` | 25 (25 with a picture) | no | no | 3 of 8 | 53 | puzzle, 2 tries, about 40 | no | - | |
| C3 | Windows | bing | headless | 17:03:35 | `parse_failed` | 0 | no | no | 0 of 1 | 60 | none | no | - | the same tile variant as C1's headless search (`istk` keys, no `purl` or `mediaurl`) |
| C3 | Windows | google-lens | headless | 17:09:39 | `blocked` | 0 | no | no | 0 of 8 | 9 | verification page at once (`google.com/sorry/`) | no | - | |
| C4 | Windows | bing | visible | 17:14:52 | `ok` | 25 (25 with a picture) | no | no (video pages only, no file) | - (no M3-08 file) | 18 | none | no | - | searched with the first keyframe |
| C4 | Windows | google-lens | visible | 17:20:14 | `ok` | 25 (25 with a picture) | no | no | 1 of 1 | 96 | puzzle, 3 attempts, about 80 | no | - | |
| C4 | Windows | bing | headless | | not run (maintainer's decision during the run: spec, "Decisions") | | | no (video pages only, no file) | - (no M3-08 file) | | | | | |
| C4 | Windows | google-lens | headless | | not run (maintainer's decision during the run: spec, "Decisions") | | | no | | | | | | |
| C5 | Windows | bing | visible | | not run (maintainer's decision during the run: spec, "Decisions") | | | no (only the fact-check, no file) | - (no M3-08 file) | | | | | |
| C5 | Windows | google-lens | visible | | not run (maintainer's decision during the run: spec, "Decisions") | | | no (only the fact-check, no file) | - (no M3-08 file) | | | | | |
| C5 | Windows | bing | headless | | not run (maintainer's decision during the run: spec, "Decisions") | | | no (only the fact-check, no file) | - (no M3-08 file) | | | | | |
| C5 | Windows | google-lens | headless | | not run (maintainer's decision during the run: spec, "Decisions") | | | no (only the fact-check, no file) | - (no M3-08 file) | | | | | |
| C6 | Windows | bing | visible | 17:27:58 | `ok` | 25 (23 with a picture, 2 page-only) | no | no | 1 of 5 | 15 | none | no | - | |
| C6 | Windows | google-lens | visible | 17:33:16 | `ok` | 25 (25 with a picture) | no | yes (2nd) | 4 of 9 | 115 | puzzle, 5 attempts, about 100 | no | - | the maintainer's answers looked right from the first attempt but were not accepted: the check seems to reject an automated browser's answers at first, whatever they are; close to the 120 s limit |
| C6 | Windows | bing | headless | | not run (maintainer's decision during the run: spec, "Decisions") | | | no | | | | | | |
| C6 | Windows | google-lens | headless | | not run (maintainer's decision during the run: spec, "Decisions") | | | yes (2nd) | | | | | | |
| - | Windows | vision / tineye (API, step 4) | - | - | not run: neither key is set (`doctor.py`), as in M3-08 | - | - | - | - | - | - | - | - | |
| C1 | Linux (replay) | both | visible and headless | - | identical in 4 of 4 replays | the same as Windows | - | - | - | - | - | - | yes | including the `parse_failed` and `blocked` pages |
| C2 | Linux (replay) | both | visible and headless | - | identical in 4 of 4 replays | the same as Windows | - | - | - | - | - | - | yes |  |
| C3 | Linux (replay) | both | visible and headless | - | identical in 4 of 4 replays | the same as Windows | - | - | - | - | - | - | yes | including the `parse_failed` and `blocked` pages |
| C4 | Linux (replay) | both | visible and headless | - | identical in 2 of 2 replays | the same as Windows | - | - | - | - | - | - | yes | visible run only |
| C5 | Linux (replay) | both | visible and headless | - | not run (no Windows run) | - | - | - | - | - | - | - | - | |
| C6 | Linux (replay) | both | visible and headless | - | identical in 2 of 2 replays | the same as Windows | - | - | - | - | - | - | yes | visible run only |

(Notes: mark the first Lens search of each day. Pass: Windows searches have no pass
condition, write `-`; a Linux row passes when every replay is `identical` or an expected
difference of step 3. Linux rows: Outcome "identical in N of N replays", Candidates the same as
Windows or the differences.)

Table 2, page pictures and classes (visible run; Windows; one row per case and provider):

| Case | Provider | Rows (of them page pictures) | Candidate rows `different` | Page-only candidates (with a row above `different`) | `pages_without_picture` by reason | M3-08 hand-picked pages among candidates | Hand-picked pictures: how reached (names a picture / page picture at index / not listed: where) | Unrelated page pictures above `different` | `edited` page-picture rows (what differs) | Earliest-copy tie (kind) | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | bing | 22 (0) | 22 | 0 | none | 1 of 9 | 1: names a picture (the hand-picked one), index 0, `different` | 0 | none | no | no copy among Bing's default view; 3 of 25 candidates gave no fetched picture |
| C1 | google-lens | 23 (4) | 13 | 1 (1) | none | 5 of 6 | 5: each names a picture (2 the hand-picked one, 3 another address of the same page), index 0 or 5 | 0 (the 2 page pictures above `different` show the subject's photo, checked by eye) | none | no | 6 candidate rows and 2 page-picture rows `crop` |
| C2 | bing | 16 (0) | 15 | 0 | none | 0 of 4 | - | 0 | none | no | 1 `crop` copy; 9 of 25 candidates gave no compared picture |
| C2 | google-lens | 16 (0) | 8 | 0 | none | 4 of 7 | 4: each names a picture; 3 the hand-picked one (indexes 21 and 1; one not listed: `data-src`), 1 another address with no compared row | 0 | none from page pictures; 1 candidate row `edited` (8 %): a fact-checker's copy with an added "Fake" label, checked by eye | no | 6 `crop`, 1 `near_duplicate`, 1 `edited` |
| C3 | bing | 20 (4) | 13 | 1 (0) | none | 0 of 1 | - | 0 | none | no | 3 candidate rows `crop` (2 turned 180 degrees); the page-only candidate's 4 page pictures (3 more under the floor) all `different` |
| C3 | google-lens | 19 (0) | 18 | 0 | none | 3 of 8 | 3: each names a picture (1 the hand-picked one, index 16; 2 another address, indexes 3 and 14), all `different` | 0 | none | no | 1 `crop` (turned 180 degrees) |
| C4 | bing | 18 (0) | 18 | 0 | none | - (no M3-08 file) | - | 0 | none | no | no copy |
| C4 | google-lens | 18 (0) | 17 | 0 | none | 1 of 1 | 1: names the hand-picked picture, index 0, `different` (as in M3-08) | 0 | none | no | 1 `crop`, not archived |
| C5 | bing | - | - | - | - | - (no M3-08 file) | - | - | - | - | not run (maintainer's decision during the run: spec, "Decisions") |
| C5 | google-lens | - | - | - | - | - (no M3-08 file) | - | - | - | - | not run (maintainer's decision during the run: spec, "Decisions") |
| C6 | bing | 24 (8) | 15 | 2 (0) | none | 1 of 5 | 1: names the hand-picked picture, index 9, `crop` | 0 | none | no | 1 `crop`; the 2 page-only candidates' 8 page pictures all `different` |
| C6 | google-lens | 14 (0) | 7 | 0 | none | 4 of 9 | 4: each names a picture (1 the hand-picked one, index 2; 3 another address: indexes 2 and 10, and one not listed: `data-src`, `data-srcset`), all `crop` | 0 | none | no | 7 `crop` |
| - | vision / tineye (API) | - | - | - | - | - | - | - | - | - | not run: no key |

(The earliest-copy tie is per match record, so it is the same in both rows of a case.)

Table 2b, where M3-08's hand-picked pictures sit in their pages (step 1b, from the M3-08 runs;
one row per case and engine file):

| Case | Engine file | Hand-picked pictures | Index 0-3 | Index 4-7 | Index 8 or later | Not listed: `srcset` / `data-src` / other attribute / script or JSON / not in HTML | Page not fetched | Notes |
|---|---|---|---|---|---|---|---|---|
| C1 | bing | 9 (4 copies) | 8 (4) | 1 (0) | 0 | 0 | 0 | |
| C1 | google-lens | 6 (6) | 5 (5) | 1 (1) | 0 | 0 | 0 | |
| C2 | bing | 4 (3) | 2 (1) | 0 | 2 (2) | 0 | 0 | one at index 0 matched by file name only (autoweek.com, no row class) |
| C2 | google-lens | 7 (6) | 3 (2) | 1 (1) | 2 (2) | 1 (1): `data-src` | 0 | one by file name only, as in bing |
| C3 | bing | 1 (1) | 1 (1) | 0 | 0 | 0 | 0 | matched by file name (other URL) |
| C3 | google-lens | 8 (2) | 2 (0) | 2 (0) | 3 (1) | 0 | 1 (1) | the page-not-fetched copy is dailymail.com (no page item) |
| C4 | google-lens | 1 (0) | 1 (0) | 0 | 0 | 0 | 0 | |
| C6 | bing | 5 (4) | 1 (1) | 1 (1) | 2 (2) | 1 (0): `srcset` | 0 | |
| C6 | google-lens | 9 (8) | 5 (5) | 0 | 2 (2) | 2 (1): `srcset`; `data-src` | 0 | |

(Read 2026-11-05 from the M3-08 Windows runs. Numbers in brackets count only the
copies, the rows whose class is above `different`. The index is the position in `image_urls`.
A picture at index 4 or later is still within `K` = 4 when the pictures before it fall under the
size floor. Totals, all / copies: 50 / 34; index 0-3: 28 / 19; 4-7: 6 / 3; 8 or later: 11 / 9;
not listed: 4 / 2; page not fetched: 1 / 1.)

Table 3, times per case (Windows, visible run, seconds):

| Case | `fetch.py` bing | `fetch.py` google-lens | `match.py` (rows) | `firstseen.py` | ADR-0020 estimate | M3-08 (`fetch.py` all calls / `firstseen.py`) | Notes |
|---|---|---|---|---|---|---|---|
| C1 | 82 | 187 | 23 (45) | 44 | fetch 180-300 (both), match 60-90 | 77 / 56 | fetch 269 s for both engines, within the estimate; match faster |
| C2 | 70 | 64 | 11 (32) | 25 | fetch 180-300, match 60-90 | 60 / 47 | no page-only candidates, so no page pictures were fetched |
| C3 | 68 | 70 | 65 (39) | 46 | fetch 180-300, match 60-90 | 114 / 28 | |
| C4 | 50 | 183 | 38 (36) | 6 | fetch 180-300, match 180-240 (video) | 155 / 12 | match well under the video estimate |
| C5 | - | - | - | - | fetch 180-300, match 60-90 | 4 / 3 | not run (maintainer's decision during the run: spec, "Decisions") |
| C6 | 186 | 41 | 33 (38) | 27 | fetch 180-300, match 60-90 | 90 / 101 | |

Table 4, `K` = 8 reruns (step 2.5; only cases where `K` = 4 missed a hand-picked picture):

| Case | Engine | Hand-picked pictures missed at `K` = 4 | Found at `K` = 8 (index) | Rows `K` = 4 / `K` = 8 | `fetch.py` s | `match.py` s | Notes |
|---|---|---|---|---|---|---|---|
| - | - | - | - | - | - | - | not needed: no hand-picked picture was `not requested` in any visible run |

Table 5, outcome per case (Windows, visible run):

| Case | Rows that could give `EARLIER_COPY` (count; domains) | M3-08 verdict and the copy it rested on | Browser mode alone would have found that copy? | Notes |
|---|---|---|---|---|
| C1 | 1 (aljazeera.com, archived 2021-05-21T17:24:57Z) | `OUT_OF_CONTEXT` (high), aljazeera.com and an engine copy | aljazeera.com yes (another picture address of the same page than M3-08's); M3-08's second site no | Lens only; Bing found no copy |
| C2 | 0 (the earliest copy was archived 2020-11-12, after the claim) | `OUT_OF_CONTEXT` (medium), an engine copy archived 2011-01-28 | no: that copy is not among the browser candidates | browser mode alone gives no `EARLIER_COPY` here |
| C3 | 1 (prosoundweb.com, archived 2021-07-26T09:49:42Z; `crop` 31.2 dB with a tone map, gain 0.93) | `OUT_OF_CONTEXT` (high), engine copies archived 2016-08-16 and 2024-08-25 | no: neither of those copies is among the browser candidates | **doubtful match:** by eye the maintainer sees the same object but not clearly the same photo (possibly another frame or rendering; M3-08 saw neighbouring ISS frames for this case). The other 3 copies (mirror.co.uk, strongwell.com, morningagclips.com) are the same photo by eye. Input for M4-00 |
| C4 | 0 | `OUT_OF_CONTEXT` (medium), an imgur.com copy of keyframe 0 archived 2023-05-12 | no: that copy is not among the browser candidates | |
| C5 | - | `UNVERIFIED` (the archived copy's page answers 403) | - | not run (maintainer's decision during the run: spec, "Decisions") |
| C6 | 0 | `OUT_OF_CONTEXT` (medium), a globo.com copy archived 2022-10-02 | no: that copy is not among the browser candidates | two Reddit pictures (`i.redd.it`, `thumbs.redditmedia.com`) are archived before the claim (2023-04-16, 2024-12-06) but came without a fetched page, so they have no derivable origin (as C5 in M3-08); they are also partial crops |

`doctor.py`:

| Platform | `browser` line (channel and version) | `api keys` line | Browser in the envelopes (`browser`, `browser_version`) | Pass? | Notes |
|---|---|---|---|---|---|
| Windows | `chrome 156.0.8078.80` | neither key set | `chrome`, `156.0.8078.80` in every live envelope | yes | |
| Linux (container) | `none: browsersearch.py cannot run` (a warning; exit 0) | neither key set | - (replay only) | yes | Ubuntu 24.04, no network |

Facts (step 5):

| Fact | Where (`docs/DATA-SOURCES.md` row) | Source to open | Confirmed? | Notes |
|---|---|---|---|---|
| B-111: `https://www.bing.com/visualsearch` lands on `https://explore.microsoft.com/en-us/bing/visual-search/` (3 redirects) | `data/search-engines.json` (manual mode) | the address itself (`curl -L`, 2026-11-05) | yes: a Microsoft product page, as M3-08 saw | the product page carries Bing's own upload box, which posts to `bing.com/images/search` (C1's network log), so a person can still upload there; `https://www.bing.com/images` answers directly (camera icon). B-111 stays open: the manual-mode address names a product page |
| `https://www.bing.com/visualsearch?setlang=en` lands on the same product page (`setlang` dropped) | Bing visual search (browser mode) | the address itself (`curl -L`, 2026-11-05) | yes | browser mode works through that page's upload box (every visible Bing search here ended `ok`); `setlang=en` has no effect on where the page lands |
| The Internet Archive answers high-volume automated traffic with HTTP 429 since 2026-09 (blog post 2026-09-15) | Wayback Machine | <https://blog.archive.org/2026/09/15/an-update-on-wayback-machine-access/> | yes | the post, by the Wayback Machine's director, names protections against waves of high-volume automated traffic and a reworded 429 message; news coverage (2026-09-17) reports real users blocked by mistake |
| Google sued SerpApi (a Lens scraping service) on 2025-12-19 | Google Lens / Google Images | news reports (for example Search Engine Roundtable, IPWatchdog 2025-12-26) | yes | DMCA anti-circumvention ("SearchGuard") and terms-of-service claims; SerpApi moved to dismiss on 2026-02-20; outcome not found |
| Bing Search APIs retired on 2025-08-11 | Bing visual search | <https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement> | yes | "Bing Search APIs will be retired on August 11, 2025"; replacement named: Grounding with Bing Search (Azure AI Agents) |
| TinEye API: prepaid, about USD 200 per 5,000 searches | TinEye API | <https://blog.tineye.com/new-image-search-pricing/> (the developer page shows no prices) | yes | 5,000 searches USD 200; 10,000 USD 300; bundles valid two years; credit card only (help pages) |
| Cloud Vision: first 1,000 units a month free, then USD 3.50 per 1,000 | Google Cloud Vision | <https://cloud.google.com/vision/pricing> | partly | the free first 1,000 units a month are on Google's page; the Web Detection rate of USD 3.50 per 1,000 (units 1,001 to 5,000,000) came only from third-party listings, because the page's table is drawn by script and did not render for the fetch. Keep "(snippet)" on the price until someone reads the table in a browser |
| Cloud Vision: synchronous requests are not persisted | Google Cloud Vision | <https://cloud.google.com/vision/docs/data-usage> (now redirects to `docs.cloud.google.com`) | yes | "For online (immediate response) operations ... the image data is processed in memory and not persisted to disk"; request metadata (time, size) is logged temporarily |

## Follow-ups

Issues found, with where each goes (harvested into the backlog at M3-99):

- **Bing tile variant (`istk`).** Bing sometimes answers with tiles that carry neither page nor
  picture address, which ends `parse_failed`. It was seen in 2 of 3 headless searches (C1, C3),
  and whether it can also reach a window is not known. The saved pages are in those runs. A
  fix task should check whether the variant holds the addresses elsewhere (another attribute
  or a script block), and if so add a parser version with a trimmed fixture - by: any (before
  M6-01).
- **Lens checks every visible search** (5 of 5, 40-100 s, up to 5 attempts, correct answers
  rejected at first). ADR-0019 section 9 already puts Lens last. `SKILL.md` should tell the person
  to expect a puzzle and that it may take several tries. Whether `VERIFY_WAIT_S` (120 s) should
  grow is the maintainer's call (C6 needed about 100 s) - by: M6-01.
- **Browser mode finds far fewer earlier copies than M3-08's manual search** (named copy 1 of
  5; `EARLIER_COPY` rows 1 clear and 1 doubtful against 5 `OUT_OF_CONTEXT` cases in M3-08). Most
  default-view candidates are similar pictures (Bing 83 of 88 `different`). Input for the
  provider order and for how much `SKILL.md` may rely on browser mode alone; API mode with a key
  was not measured - by: M6-00.
- **`K` and B-113** (table 2b): with `K` = 4, 19 of 34 hand-picked copies are reached by index;
  9 sit at index 8 or later and 2 only in `srcset`/`data-src` - by: M4-00 (with B-113).
- **`LOCAL_EDIT` from a fact-checker's stamped copy** (C2, a "Fake" label, classed `edited`): the
  general case of ADR-0020 section 3's `og:image` risk, from a candidate row - by: M4-00.
- **Doubtful `crop` at 31.2 dB with a tone map** (C3, prosoundweb.com): by eye the same object,
  not clearly the same photo; it would be the only `EARLIER_COPY` row of the case - by: M4-00
  (thresholds and M3-18's tone fallback).
- **Picture-only candidates archived early but without a page** (C6: two Reddit pictures
  archived before the claim, no derivable origin; as C5 in M3-08) - by: M4-00 (archive cost).
- **Consent dialogs** did not appear on the maintainer's network, so M3-17's synthetic consent
  fixtures stay unverified - by: any session on an EU network.
- **B-111** stays open: the manual-mode address should be `https://www.bing.com/images` - by: any.
- The helper's label for a candidate that names a picture without a compared row was fixed
  during the run (appendix).

## Appendix: helper script

Save this file once as `irr-runs/m3_16_tables.py` (git-ignored). It reads files only.
`report` prints the result rows of one run (the M3-08 case folder gives `factcheck.txt` and the
engines' results files); `compare` checks the replay envelopes of a copied run against the
envelopes whose saved pages they read.

```python
"""M3-16 result rows of one run, or the Linux replay check of a copied run.
Reads files only; standard library only.

  python irr-runs/m3_16_tables.py report RUN CASE_DIR [--before YYYY-MM-DD] [--match PATH]
                                         [--timeline PATH] [--fetch-dir DIR] [--out FILE]
  python irr-runs/m3_16_tables.py compare RUN
"""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import unquote, urlsplit

CLASSES = (
    "identical", "recompressed", "resized", "crop", "edited",
    "near_duplicate", "different", "undecodable",
)  # fmt: skip
NEAR_DUP = ("identical", "recompressed", "resized", "crop", "near_duplicate")
NOT_ABOVE = ("different", "undecodable")
MANUAL_FILES = {"bing": "bing.txt", "google-lens": "google-lens.txt", "tineye": "tineye.txt"}


def load(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    except (OSError, ValueError):
        return {}


def cell(value: object) -> str:
    return "-" if value is None or value == "" else str(value)


def key(url: str | None) -> tuple[str, str, str] | None:
    """Compare URLs without scheme, `www.` or a trailing slash (http and https count as one)."""
    if not url:
        return None
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    return host, unquote(parts.path).rstrip("/") or "/", parts.query


def basename(url: str | None) -> str:
    return unquote(urlsplit(url or "").path).rstrip("/").rsplit("/", 1)[-1].lower()


def domain(url: str | None) -> str:
    return (urlsplit(url or "").hostname or "-").lower().removeprefix("www.")


def results_lines(path: Path) -> list[tuple[str | None, str | None]]:
    """PAGE<TAB>IMAGE lines of an M3-08 results file (comments and blank lines skipped)."""
    if not path.is_file():
        return []
    out = []
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        page, _, image = raw.partition("\t")
        out.append((page.strip() or None, image.strip() or None))
    return out


def searches(run: Path) -> list[dict]:
    """Every irr.revsearch/1 envelope directly under search/, with its label."""
    found = []
    for path in sorted((run / "search").glob("*.json")):
        doc = load(path)
        if not str(doc.get("schema", "")).startswith("irr.revsearch/"):
            continue
        result = doc["result"]
        browser = result.get("browser") or {}
        headless = browser.get("headless")
        window = {True: "headless", False: "visible"}.get(headless, "replay" if browser else "-")
        found.append(
            {
                "path": path,
                "name": path.relative_to(run).as_posix(),
                "sha": hashlib.sha256(path.read_bytes()).hexdigest(),
                "doc": doc,
                "engine": result.get("engine") or "-",
                "mode": result.get("mode") or "-",
                "window": window,
                "label": f"{result.get('engine') or '-'}/{window}",
            }
        )
    return found


def named_hits(candidates: list[dict], named: list[tuple[str | None, str | None]]) -> str:
    hits = []
    for page, image in named:
        for c in candidates:
            if page and key(c.get("page_url")) == key(page):
                hits.append(f"{c['id']} (rank {c['rank']}, page)")
            elif image and key(c.get("image_url")) == key(image):
                hits.append(f"{c['id']} (rank {c['rank']}, picture)")
    return "yes: " + ", ".join(dict.fromkeys(hits)) if hits else "no"


def search_table(run: Path, case: Path, found: list[dict]) -> None:
    named = results_lines(case / "factcheck.txt")
    print("## searches")
    print(
        "| file | engine | mode | window | created_at (UTC) | outcome | candidates | with picture"
        " | page-only | POSTs | /sorry/ seen | named copy among candidates | M3-08 pages found |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for s in found:
        doc, result = s["doc"], s["doc"]["result"]
        cands = result.get("candidates") or []
        requests = (doc.get("network") or {}).get("requests") or []
        posts = sum(1 for r in requests if r.get("method") == "POST")
        sorry = any("/sorry/" in (r.get("url") or "") for r in requests)
        manual = results_lines(case / MANUAL_FILES.get(s["engine"], "-"))
        pages = {key(c.get("page_url")) for c in cands}
        in_results = sum(1 for page, _ in manual if page and key(page) in pages)
        outcome = (result.get("browser") or {}).get("outcome", "-")
        print(
            f"| {s['name']} | {s['engine']} | {s['mode']} | {s['window']} | {doc.get('created_at')}"
            f" | {outcome} | {len(cands)} | {sum(1 for c in cands if c.get('image_url'))}"
            f" | {sum(1 for c in cands if c.get('page_url') and not c.get('image_url'))}"
            f" | {posts} | {'yes' if sorry else 'no'} | {named_hits(cands, named)}"
            f" | {f'{in_results} of {len(manual)}' if manual else '-'} |"
        )


def fetch_items(run: Path, fetch_dir: str) -> list[tuple[str, dict]]:
    items = []
    for path in sorted((run / fetch_dir).glob("*.json")):
        doc = load(path)
        if str(doc.get("schema", "")).startswith("irr.fetch/"):
            name = path.relative_to(run).as_posix()
            items.extend((name, item) for item in doc["result"]["items"])
    return items


def ref(candidate: dict | None) -> tuple[str, str] | None:
    return (candidate["revsearch_sha256"], candidate["id"]) if candidate else None


def where_in_html(run: Path, page_item: dict, image: str) -> str:
    """Where a picture the page does not list shows up in the saved HTML (B-113)."""
    body = page_item.get("body") or {}
    path = run / body["path"] if body.get("path") else None
    if path is None or not path.is_file():
        return "page HTML not kept"
    html = path.read_text(encoding="utf-8", errors="replace")
    name = basename(image)
    if not name or name not in html.lower():
        return "not in the saved HTML (loaded by script?)"
    attrs = set()
    for m in re.finditer(r"([\w:-]+)\s*=\s*[\"'][^\"']*" + re.escape(name), html, re.I):
        attrs.add(m.group(1).lower())
    return "in HTML: " + (", ".join(sorted(attrs)) if attrs else "script or JSON text")


def picture_tables(
    run: Path, case: Path, found: list[dict], match_path: Path, fetch_dir: str
) -> list[dict]:
    match = load(match_path).get("result", {})
    rows = match.get("candidates") or []
    by_sha = {s["sha"]: s for s in found}
    items = fetch_items(run, fetch_dir)

    def label(candidate: dict | None) -> str:
        r = ref(candidate)
        return by_sha[r[0]]["label"] if r and r[0] in by_sha else "url"

    print()
    print(f"## {match_path.relative_to(run).as_posix()}: rows by class (per search)")
    print("Candidate rows are the engine's own results; page pictures are other pictures their")
    print("pages name. The `different` count of candidate rows is the default view's number.")
    print("| search | rows of | rows | " + " | ".join(CLASSES) + " |")
    print("|---|---|---|" + "---|" * len(CLASSES))
    labels = sorted({label(r.get("candidate")) for r in rows})
    for lab in labels:
        mine = [r for r in rows if label(r.get("candidate")) == lab]
        for kind, part in (
            ("candidates", [r for r in mine if r.get("page_image_index") is None]),
            ("page pictures", [r for r in mine if r.get("page_image_index") is not None]),
        ):
            counts = Counter(r["class"] for r in part)
            print(
                f"| {lab} | {kind} | {len(part)} | "
                + " | ".join(str(counts[c]) for c in CLASSES)
                + " |"
            )

    print()
    print("## page-only candidates (per search that was fetched)")
    print(
        "| search | page-only candidates | with a row above `different` | pages_without_picture by reason |"
    )
    print("|---|---|---|---|")
    fetched_shas = {i["candidate"]["revsearch_sha256"] for _, i in items if i.get("candidate")}
    pwp = match.get("pages_without_picture") or []
    for s in found:
        if s["sha"] not in fetched_shas:
            continue
        cands = s["doc"]["result"].get("candidates") or []
        only = [c for c in cands if c.get("page_url") and not c.get("image_url")]
        above = {
            r["candidate"]["id"]
            for r in rows
            if ref(r.get("candidate"))
            and r["candidate"]["revsearch_sha256"] == s["sha"]
            and r.get("page_image_index") is not None
            and r["class"] not in NOT_ABOVE
        }
        reasons = Counter(
            p["reason"] for p in pwp if p["candidate"]["revsearch_sha256"] == s["sha"]
        )
        shown = ", ".join(f"{k} {v}" for k, v in sorted(reasons.items())) or "none"
        print(
            f"| {s['label']} | {len(only)} | {sum(1 for c in only if c['id'] in above)} | {shown} |"
        )

    named = results_lines(case / "factcheck.txt")
    hits = [
        f"{r['id']} {label(r.get('candidate'))} {r['class']}"
        + (
            f" (page picture {r['page_image_index']})"
            if r.get("page_image_index") is not None
            else ""
        )
        for r in rows
        if any(
            (image and key(r["image_url"]) == key(image))
            or (page and key(r.get("page_url")) == key(page))
            for page, image in named
        )
    ]
    print()
    print("named copies (factcheck.txt) among the rows: " + ("; ".join(hits) or "none"))

    print()
    print("## page-picture rows above `different` (look at each file: copy or unrelated?)")
    print("| row | search | candidate | page_image_index | class | PSNR dB | page domain | file |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        if r.get("page_image_index") is not None and r["class"] not in NOT_ABOVE:
            a = r.get("alignment") or {}
            print(
                f"| {r['id']} | {label(r.get('candidate'))} | {r['candidate']['id']}"
                f" | {r['page_image_index']} | {r['class']} | {cell(a.get('psnr_db'))}"
                f" | {domain(r.get('page_url'))} | {r['image']['path']} |"
            )

    print()
    print(
        "## `edited` rows (page pictures marked; look at the mask and the picture: what differs?)"
    )
    print("| row | search | page picture? | area | bbox | blocks | mask | file |")
    print("|---|---|---|---|---|---|---|---|")
    for r in rows:
        if r["class"] == "edited":
            d = r.get("local_difference") or {}
            pic = (
                "yes, index " + str(r["page_image_index"])
                if r.get("page_image_index") is not None
                else "no"
            )
            print(
                f"| {r['id']} | {label(r.get('candidate'))} | {pic} | {cell(d.get('area'))}"
                f" | {cell(d.get('bbox'))} | {cell(d.get('blocks'))}"
                f" | {cell((d.get('mask') or {}).get('path'))} | {r['image']['path']} |"
            )

    print()
    print("## pictures M3-08 picked by hand (per engine file of the case)")
    print(
        "| search | M3-08 page (domain) | page among candidates | candidate | how | index in image_urls"
        " | page-picture outcome | row class |"
    )
    print("|---|---|---|---|---|---|---|---|")
    for s in found:
        if s["sha"] not in fetched_shas or s["engine"] not in MANUAL_FILES:
            continue
        cands = s["doc"]["result"].get("candidates") or []
        for page, image in results_lines(case / MANUAL_FILES[s["engine"]]):
            mine = [c for c in cands if page and key(c.get("page_url")) == key(page)]
            if not mine:
                print(f"| {s['label']} | {domain(page)} | no | - | - | - | - | - |")
                continue
            c = next((m for m in mine if key(m.get("image_url")) == key(image)), mine[0])
            r_of = [r for r in rows if ref(r.get("candidate")) == (s["sha"], c["id"])]
            if c.get("image_url"):
                same = "same as hand-picked" if key(c["image_url"]) == key(image) else "another"
                how = f"names a picture ({same})"
                own = [r["class"] for r in r_of if r.get("page_image_index") is None] or ["no row"]
            else:
                how, own = "page-only", []
            page_items = [
                i
                for _, i in items
                if ref(i.get("candidate")) == (s["sha"], c["id"])
                and i.get("kind") == "page"
                and i.get("found_on") is None
            ]
            if not page_items or page_items[0].get("outcome") != "fetched":
                state = page_items[0].get("outcome") if page_items else "no page item"
                print(
                    f"| {s['label']} | {domain(page)} | yes | {c['id']} | {how} | page {state}"
                    f" | - | {', '.join(own) or '-'} |"
                )
                continue
            listed = page_items[0].get("image_urls") or []
            index = next((n for n, u in enumerate(listed) if key(u) == key(image)), None)
            shown = cell(index)
            if index is None and image:
                index = next(
                    (n for n, u in enumerate(listed) if basename(u) == basename(image)), None
                )
                shown = f"{index} (same file name, other URL)" if index is not None else shown
            if index is None:
                where = where_in_html(run, page_items[0], image) if image else "none hand-picked"
                print(
                    f"| {s['label']} | {domain(page)} | yes | {c['id']} | {how}"
                    f" | not listed ({where}) | - | {', '.join(own) or '-'} |"
                )
                continue
            pics = [
                i
                for _, i in items
                if ref(i.get("candidate")) == (s["sha"], c["id"])
                and i.get("page_image_index") == index
            ]
            outcome = (
                pics[0]["outcome"] if pics else ("not requested" if how == "page-only" else "-")
            )
            cls = own + [r["class"] for r in r_of if r.get("page_image_index") == index]
            print(
                f"| {s['label']} | {domain(page)} | yes | {c['id']} | {how} | {shown}"
                f" | {outcome} | {', '.join(cls) or '-'} |"
            )
    return rows


def timeline_tables(run: Path, rows: list[dict], timeline_path: Path, before: str | None) -> None:
    timeline = load(timeline_path).get("result", {})
    if not timeline:
        return
    pic = {r["id"]: r.get("page_image_index") for r in rows}
    cands = timeline.get("candidates") or []
    print()
    print(
        f"## {timeline_path.relative_to(run).as_posix()} (wayback: {cell(timeline.get('wayback'))})"
    )
    status = Counter(c["archive_status"] for c in cands)
    print("archive_status: " + (", ".join(f"{k} {v}" for k, v in sorted(status.items())) or "-"))
    first = timeline.get("earliest") or {}
    print(
        f"earliest copy: {cell(first.get('candidate'))} {cell(first.get('archived_at'))} {domain(first.get('page_url'))}"
    )
    whole = [
        c
        for c in cands
        if c.get("archived_at")
        and c["class"] in ("identical", "recompressed", "resized", "crop")
        and (c["class"] != "crop" or c.get("covers_subject"))
    ]
    groups: dict[str, list[dict]] = {}
    for c in whole:
        groups.setdefault(c["archived_at"], []).append(c)

    def tie_kind(tied: list[dict]) -> str | None:
        copies = {
            json.dumps([c.get("page_url"), c["image_url"], c["attributions"], c["ai_statements"]])
            for c in tied
        }
        if len(copies) < 2:
            return None
        pages = {c.get("page_url") for c in tied}
        images = {c["image_url"] for c in tied}  # as written, as firstseen.py compares
        if len(pages) == 1:
            return f"one page, {len(images)} picture URLs"
        if len(images) == 1:
            return f"one picture URL, {len(pages)} pages"
        return "mixed"

    if whole:
        first_at = min(groups)
        kind = tie_kind(groups[first_at])
        ids = ", ".join(f"{c['id']} (index {cell(pic.get(c['id']))})" for c in groups[first_at])
        print(f"tie for the earliest copy: {kind or 'no'} ({ids})")
        others = [tie_kind(g) for at, g in sorted(groups.items()) if at != first_at]
        print(
            f"other same-second ties among whole copies: {Counter(k for k in others if k) or 'none'}"
        )
    else:
        print("tie for the earliest copy: - (no dated whole copy)")
    if before:
        limit = datetime.fromisoformat(before + "T00:00:00+00:00") - timedelta(hours=24)
        print()
        print(
            f"## rows that could give EARLIER_COPY (claim start {before}; an indicator, not a verdict)"
        )
        print("| row | class | archived_at | page domain | page_image_index |")
        print("|---|---|---|---|---|")
        for c in cands:
            at = c.get("archived_at")
            if (
                at
                and c["class"] in NEAR_DUP
                and c["archive_status"] == "found"
                and c.get("page_url")
                and datetime.fromisoformat(at.replace("Z", "+00:00")) < limit
            ):
                print(
                    f"| {c['id']} | {c['class']} | {at} | {domain(c['page_url'])} | {cell(pic.get(c['id']))} |"
                )


def compare(run: Path) -> int:
    """Each replay envelope (browser, no window) against the live one whose saved page it read."""
    found = searches(run)
    live = {
        ((s["doc"]["result"]["browser"] or {}).get("page") or {}).get("sha256"): s
        for s in found
        if s["window"] in ("visible", "headless")
    }
    bad = 0
    for s in found:
        if s["window"] != "replay":
            continue
        page = s["doc"]["result"]["browser"]["page"] or {}
        origin = live.get(page.get("sha256"))
        if origin is None:
            print(f"{s['name']}: no live envelope saved this page ({page.get('path')})")
            bad += 1
            continue
        a = origin["doc"]["result"]["candidates"]
        b = s["doc"]["result"]["candidates"]
        same = json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
        outcome = (
            origin["doc"]["result"]["browser"]["outcome"],
            s["doc"]["result"]["browser"]["outcome"],
        )
        print(
            f"{s['name']} vs {origin['name']}: outcome {outcome[0]} / {outcome[1]}, "
            f"candidates {len(a)} / {len(b)}, {'identical' if same and outcome[0] == outcome[1] else 'DIFFERENT'}"
        )
        bad += 0 if same and outcome[0] == outcome[1] else 1
    return 1 if bad else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    rep = sub.add_parser("report")
    rep.add_argument("run", type=Path)
    rep.add_argument("case", type=Path)
    rep.add_argument("--before", help="claim start, YYYY-MM-DD")
    rep.add_argument("--match", default="match/match.json")
    rep.add_argument("--timeline", default="timeline/firstseen.json")
    rep.add_argument("--fetch-dir", default="fetch", help="the fetch outputs to read (one folder)")
    rep.add_argument("--out", type=Path)
    cmp_ = sub.add_parser("compare")
    cmp_.add_argument("run", type=Path)
    args = parser.parse_args()
    if args.command == "compare":
        sys.stdout.reconfigure(encoding="utf-8")
        return compare(args.run)
    if args.out:
        sys.stdout = open(args.out, "w", encoding="utf-8", newline="\n")  # noqa: SIM115
    else:
        sys.stdout.reconfigure(encoding="utf-8")  # URLs may hold non-ASCII text
    found = searches(args.run)
    search_table(args.run, args.case, found)
    rows = []
    if (args.run / args.match).is_file():
        rows = picture_tables(args.run, args.case, found, args.run / args.match, args.fetch_dir)
    timeline_tables(args.run, rows, args.run / args.timeline, args.before)
    return 0


if __name__ == "__main__":
    sys.exit(main())
```
