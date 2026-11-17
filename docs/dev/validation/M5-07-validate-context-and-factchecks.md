# M5-07: Validate context checks and fact-check gates on real cases; release checks

- Status: ready
- Prepared by: Claude, 2026-11-17
- Run by: (maintainer, date)

## Purpose

Run the M5 tools (`factcheck.py`, ClaimReview markup in `fetch.py`, `FACTCHECK_MATCH` in
`match.py` rows, `context.py sun`, `context.py weather`) on real fact-checks and real services,
on native Windows and on Linux, before M5 closes, and show:

- **`FACTCHECK_MATCH`** (ADR-0026 section 6): M3-08 C1 (Full Fact) gets it and reaches
  `OUT_OF_CONTEXT` from the review alone; C3 (Snopes, "Mixture") gets none; and on recycled-photo
  reviews of at least six more verified publishers (four or more languages, three or more
  regions), how often the gate holds and, when it does not, which condition stops it (the
  publisher, the rating, the review's own picture, a stamped or collaged lead picture);
- **the rating table** (`data/factcheck-ratings.json`): every real rating string seen, whether
  `classify_rating` placed it correctly, and how many genuine false-context ratings the negation
  words make `ambiguous` (M5-04 follow-up);
- **the publisher table** (`data/factcheckers.json`, review-domain map): Reuters on
  `reuters.com`, AP on `apnews.com` (never opened from the M5-03 session: 401 and 403);
- **the Fact Check Tools API with a key**: setup cost (billing account or not), the quota the
  console shows, text and image search on the same cases, the `--image-url` policy on real
  records (M5-03 follow-up), and real answers recorded to replace M5-03's written fixtures;
- **the Fact Check Explorer link** form `factcheck.py links` prints (one click);
- **`CONTEXT_CONTRA`** (ADR-0026 sections 1-4): the sun rules on at least three published cases
  where the time of day settles a recycled photo (or the maintainer's own photos with known time
  and place), one at dusk to see the margins; any false mismatch (expected none);
- **weather** (ADR-0026 section 5): what the grid cell shows against a flood and a snow case and
  the cases above, as information only (no tag expected);
- the archive URL forms of M5-06 against each archive's own documentation (M5-06 follow-up);
- the milestone's **release checks**.

Changing a rule, a margin, a pattern or a table entry is out of scope: new rating strings and
publisher findings go to a follow-up task with tests (`docs/dev/WORKFLOW.md`, "Real-data
validation").

## Prerequisites

- The repository at `main` with M5-01 to M5-06 merged (`git switch main && git pull`), on the
  Windows machine, `uv sync` run once, exiftool and ffmpeg as in M2-08 (`doctor.py` exits 0).
- Network on the Windows machine: `archive-api.open-meteo.com` (weather), the fact-checkers'
  sites, `toolbox.google.com` (Explorer, in a browser) and, for step 5,
  `factchecktools.googleapis.com`.
- Docker for the Linux replay (`docs/dev/validation/README.md`, "Linux run with private inputs"
  and "Replaying a run that used the network").
- Optional for step 5: a Google account to create a Fact Check Tools API key (free; step 5.1).
  Set it in the terminal only (step 5 reads it without echo), never in a file of the repository
  or a message to a Claude session.
- The helper `scripts/dev/factcheck_tables.py` (committed with this runbook; tested in
  `tests/test_factcheck_tables.py`). It reads runs and prints their result rows (`run`), classifies
  rating strings and looks up publishers (`lookup`), cuts a crop into a run (`crop`), and copies
  HTTP cache entries for recording (`record`). It writes nothing into a run except a crop.
- Inputs. C1 and C3 are the M3-08 folders, still on the machine; every other input goes to the
  git-ignored `validation-media/M5-07/<ID>/` (`docs/dev/validation/README.md`, "Local test media"):

  | ID | Input | How to obtain |
  |---|---|---|
  | C1, C3 | `validation-media/M3-08/C1/subject.png`, `validation-media/M3-08/C3/subject.jpg`, with their `case.md` (claim and dates) | already there (M3-08) |
  | F1 ... F6 (or more) | `validation-media/M5-07/F<n>/subject.<ext>` and `case.md` | One recycled-photo review (a real photo shared as showing another time, place or event) per publisher, from at least six verified publishers other than Full Fact and Snopes, in at least four languages and three regions, for example: AFP Fact Check (fr or en), Reuters Fact Check (en, on `reuters.com`), AP Fact Check (en, on `apnews.com`), PolitiFact (en, US), Africa Check (en or fr), Maldita or Newtral (es), CORRECTIV (de), Aos Fatos or Chequeado (pt, es; South America), BOOM (en or hi, India); a Ukrainian publisher (for example StopFake or VoxCheck, uk) may be one of them. Choose by topic, before looking at how the page shows the picture, so the results measure the gate's cost honestly. The subject is the circulating copy as in M3-08: the copy from the public post the review links, or the copy the review reproduces without its stamp or frame; never a screenshot of the review page, never a post by a private individual. No minors as the subject (crowds allowed), no graphic content |
  | S1 ... S3 | `validation-media/M5-07/S<n>/subject.<ext>` and `case.md` | Three cases where the time of day settles the claim: a published fact-check of a daylight photo shared as showing a night event (or the reverse), with the claimed time and place stated by the post; or the maintainer's own outdoor photos with a known time and place, given a false claimed time (private: not opened by a Claude session, results without coordinates or dates) |
  | S4 (dusk) | `validation-media/M5-07/S4/subject.<ext>` and `case.md` | An outdoor photo taken within about 30 minutes of sunset (the maintainer's own, or a published one with a stated time), claimed at its true time |
  | W1 (flood), W2 (snow) | `validation-media/M5-07/W<n>/subject.<ext>` and `case.md` | A published fact-check of a flood photo and one of a snow photo shared as showing a named event (claimed place and day), or the maintainer's own photos of a known flood or snowfall |

  `case.md` per case (not committed): the fact-check URL, the claim that circulated with its date,
  the claimed time and place, what the review says (rating as shown, the earlier source), and where
  the subject copy came from. For S, W: the claimed time interval and place circle to use in
  `claim add` (step 2.1).

## Conventions

- Commands are one line with forward slashes: they run unchanged in PowerShell, Git Bash and
  bash. `S` stands for `skills/is-it-really-real/scripts` (spelled out below), `<run>` for the run
  directory that `board.py init` prints, `<case>` for the case folder.
- In PowerShell 5 the `--value` JSON needs its inner quotes escaped
  (`'{\"start\": \"2025-01-15T00:00:00Z\", \"end\": \"2025-01-16T23:59:59Z\"}'`); PowerShell 7.3+
  and bash take it as written below.
- Runs go under `irr-runs/`; the HTTP cache is `irr-runs/.irr-cache/`. Keep it until the Linux
  replay (step 8) and the recording (step 9) are done, replay each case soon after its Windows run,
  and do not repeat a Windows run in between (cache lifetimes: weather 1 day, API answers 7 days).
- Every case ends with `factcheck_tables.py run <run> --out <case>/m5-tables-windows.md`; the
  file is the case's result and the input of the Linux comparison.

## Steps

### 1. Smoke test (Windows)

```powershell
uv run skills/is-it-really-real/scripts/doctor.py
uv run python scripts/dev/run_case.py cases/ooc-0001
uv run python scripts/dev/factcheck_tables.py lookup --url https://www.reuters.com/fact-check/ --url https://apnews.com/ap-fact-check --url https://fullfact.org/online/x --rating "This is an old photo." --rating "Mixture"
```

`doctor.py` exits 0; the case prints `ooc-0001 [main]: OUT_OF_CONTEXT: ok` and
`ooc-0001 [claim-after-capture]: UNVERIFIED: ok`; `lookup` lists Reuters, AP Fact Check and Full
Fact as `Verified Signatory` (or `In Renewal`) on `reuters.com`, `apnews.com`, `fullfact.org`, and
classes the two ratings `false_context` and `mixed`.

### 2. Review domains and the Explorer link (browser)

**2.1 Review domains.** Open <https://www.reuters.com/fact-check/> and
<https://apnews.com/ap-fact-check> in a browser. Note whether each is the publisher's fact-check
section, and copy the address of one recycled-photo review from each (they may serve as two of the
F cases). Then:

```powershell
uv run python scripts/dev/factcheck_tables.py lookup --url <the Reuters review URL> --url <the AP review URL>
```

Each must name its publisher. Fill in the review-domain table.

**2.2 Explorer link.** Done in step 3.2 for C1: click the `explorer:` link `factcheck.py links`
prints. It must open Google Fact Check Explorer with the claim's words as the search and the
interface in the language given (`;hl=<language>`). Fill in the Explorer table.

### 3. Fact-check cases without a key (Windows, live)

Repeat 3.1 to 3.6 for C1, C3 and each F case.

**3.1 Board, claims, intake.**

```powershell
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject validation-media/M3-08/C1/subject.png --context "M5-07 C1: <the claim that circulated, neutral>"
uv run skills/is-it-really-real/scripts/board.py claim add --run <run> --kind time --text "The picture was taken on <claimed day(s)>." --value '{"start": "<day>T00:00:00Z", "end": "<day>T23:59:59Z"}'
uv run skills/is-it-really-real/scripts/board.py claim add --run <run> --kind place --text "The picture was taken in <claimed place>." --value '{"lat": <lat>, "lon": <lon>, "radius_m": <radius>}'
uv run skills/is-it-really-real/scripts/intake.py --run <run>
```

- The time claim (`C1`) as in M3-08: the claimed day or days in UTC (C1:
  `{"start": "2025-01-15T00:00:00Z", "end": "2025-01-16T23:59:59Z"}` from its `case.md`). The
  place claim (`C2`) is the claimed place's centre and a radius that covers it (a city: 10000 m);
  it is needed for weather (step 7) only.
- F cases: `--subject validation-media/M5-07/F<n>/subject.<ext>`.

**3.2 Search links.**

```powershell
uv run skills/is-it-really-real/scripts/factcheck.py links --run <run> --language <xx> --query "<four to eight words of the claim>"
```

It prints the Explorer link and one `site:` search per listed fact-checker (the record has all of
them). For C1 do step 2.2. Use the links to reach the review (the case's fact-check URL is already
known: note whether the Explorer or the publisher's `site:` link lists it in the first page of
results).

**3.3 Review file.** Write `<case>/review.txt` (UTF-8): one line, the review page's URL alone.

```text
# review page, 2026-11-xx
https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/
```

`fetch.py` fetches the page and up to four pictures it names, the lead picture (`og:image`) first.

**3.4 Import, fetch, match, tables.**

```powershell
uv run skills/is-it-really-real/scripts/revsearch.py import --run <run> --engine manual --results <case>/review.txt --out search/revsearch-review.json
uv run skills/is-it-really-real/scripts/fetch.py --run <run> --candidates search/revsearch-review.json --out fetch/fetch-review.json
uv run skills/is-it-really-real/scripts/match.py --run <run> --fetch fetch/fetch-review.json --out match/match-review.json
uv run python scripts/dev/factcheck_tables.py run <run>
```

The helper prints:

- **Review pages**: per review of the page, the listed publisher, whether the review's own URL is
  on that publisher's entry, the rating (`alternateName`, else `name`) and its class; `none` when
  the page has lead pictures but no ClaimReview markup;
- **Match rows with page reviews**: class, `near_threshold`, basis, the predicate's answer
  (`yes: <publisher>`) and, when it is no, the first condition that fails (for example
  `class different`, `an excluding rating (mixed)`, `the picture is not the review's own`).

Look at the row's picture under `<run>/pages/images/` before accepting a `yes`: a `yes` on a
picture that is not the subject is a failure.

**3.5 Evidence and verdict.** Cite the row marked `yes`, else the row of the review's lead
picture (the first `og:image`; the one the page presents as its own), to record what it gives:

```powershell
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target C1 --direction contradicts --kind computed --family match --strength 10 --file match/match-review.json --pointer /result/candidates/<i> --why "<publisher>'s review page shows this picture and rates the claim."
uv run skills/is-it-really-real/scripts/board.py rank --run <run>
uv run skills/is-it-really-real/scripts/board.py verdict --run <run>
uv run python scripts/dev/factcheck_tables.py run <run> --out <case>/m5-tables-windows.md
```

The `evidence add` line ends with the item's gate tags (`gates FACTCHECK_MATCH,NEAR_DUP`, or
fewer). A refusal (exit 2) is recorded with its message. When no row has the lead picture (the
page was not fetched, `robots.txt`, no markup), record why and cite nothing.

**3.6 Fill in** the fact-check cases table and the ratings table. Every rating string the case
showed goes in the ratings table, with the class it should have by reading the review (false
context, altered, AI-generated, satire, mixed, true, or unclear). A rating seen only in a
browser (a page without markup, an API answer) is classified with
`factcheck_tables.py lookup --rating "<text>"`.

### 4. C1 and C3: what is expected

- **C1**: the Full Fact page's `og:image` is the picture, rated "This is an old photo. It shows
  Palestinians celebrating a ceasefire in May 2021."; the subject is a crop of it. Expected:
  `yes: Full Fact`, gates `FACTCHECK_MATCH,NEAR_DUP`, verdict `OUT_OF_CONTEXT`, deciding gate
  `FACTCHECK_MATCH`, and the verdict note `FACTCHECK_MATCH (E1): Full Fact rates "<claim
  reviewed>" ...`. Not yet seen on real bytes: the `og:image` is Full Fact's own 1200 x 630 cut
  (`fill-1200x630`) and the subject a 918 px screenshot of the agency photo, so the row may reach
  `crop` only through a fallback (then `near limit` is True and no tag is correct, B-106) or come
  out `different`. Either way record the class, `unmatched_reason` (in
  `match/match-review.json`) and the reason the helper gives: it is the gate's cost on this case,
  not a code failure.
- **C3**: Snopes rates "Mixture" (the review covers several pictures). Expected: no
  `FACTCHECK_MATCH`, verdict `UNVERIFIED`; the reason is `an excluding rating (mixed)` unless an
  earlier condition stops the row first (its class, `near limit`, incomplete reviews): record
  whichever the helper gives.

### 5. Fact Check Tools API with a key (Windows, live)

**5.1 Key.** In the Google Cloud console (<https://console.cloud.google.com/>): create a project
(or pick one), open "APIs & Services", "Library", search "Fact Check Tools API", "Enable"; then
"Credentials", "Create credentials", "API key"; edit the key, "API restrictions", "Restrict key",
select only "Fact Check Tools API", save. Record whether any step asked for a billing account or a
payment method, and the quota under "APIs & Services", "Fact Check Tools API", "Quotas & System
Limits" (requests per minute and per day, as shown).

Set the key for one terminal only:

```powershell
$k = Read-Host -AsSecureString "Fact Check key"; $env:IRR_FACTCHECK_API_KEY = [System.Net.NetworkCredential]::new('', $k).Password; Remove-Variable k
```

```bash
read -rs -p "Fact Check key: " IRR_FACTCHECK_API_KEY && export IRR_FACTCHECK_API_KEY && echo
```

**5.2 Live test.**

```powershell
uv run pytest -m live tests/test_factcheck.py -q
```

Expected: `test_live_text_search_answers` passes.

**5.3 Policy check first** (nothing is sent), on C1's run from step 3 **before** any API record
exists in it: the policy accepts a URL when any match record of the run has an index-reported
near-duplicate row with that URL, and the API path below fetches the same review page, so after it
the imported row's picture URL would be accepted for that reason.

```powershell
uv run skills/is-it-really-real/scripts/factcheck.py api --run <run> --image-url "<the image URL of the review-page row of match/match-review.json>" --out factcheck/api-policy.json
uv run skills/is-it-really-real/scripts/factcheck.py api --run <run> --image-url input/<subject file name> --out factcheck/api-policy.json
```

Both must exit 4 ("refusing to send this --image-url"): the first row comes from an imported list,
not an index; the second is the subject's path. Record both exit codes. The image URL is the full
`image URL` cell of the helper's match table (it is never cut).

**5.4 Text search, then the review page through the index, then image search.** On C1, C3 and at
least two F cases, in each case's run from step 3:

```powershell
uv run skills/is-it-really-real/scripts/factcheck.py api --run <run> --language <xx> --query "<four to eight words of the claim>" --limit 20 --out factcheck/api-text.json
uv run skills/is-it-really-real/scripts/fetch.py --run <run> --candidates factcheck/api-text.json --top 10 --out fetch/fetch-api.json
uv run skills/is-it-really-real/scripts/match.py --run <run> --fetch fetch/fetch-api.json --out match/match-api.json
uv run python scripts/dev/factcheck_tables.py run <run>
```

- Note the number of reviews, how many have a `listed publisher`, and whether the case's review
  is among them (its rank).
- The review pages fetched from the API record are pictures of an index's result, so their
  near-duplicate rows may be sent by `--image-url`. Take the image URL of a near-duplicate row of
  `match/match-api.json` (a `crop`, `resized`, ... row, `near limit` False) and run:

```powershell
uv run skills/is-it-really-real/scripts/factcheck.py api --run <run> --language <xx> --image-url "<that image URL>" --limit 20 --out factcheck/api-image.json
```

  Expected: exit 0 and a list of reviews (record the count and whether the case's review is in it).
- When `match/match-api.json` has a `yes:` row, cite it as in 3.5 with
  `--file match/match-api.json` in a **new run** of the case (3.1, then this step), so the verdict
  rests on the API path alone; expected the same verdict as 3.5.

**5.5 Record the API answers** in the same terminal, while the key is still set (the helper looks
for its value in every copied file, and refuses this host when the variable is unset):

```powershell
uv run python scripts/dev/factcheck_tables.py record --host factchecktools.googleapis.com --out irr-runs/recordings/factcheck-api
```

A line starting `REFUSED` is an entry that held a `key` parameter or the key's value: it is not
copied (exit 1). Then end the terminal session (or `Remove-Item Env:IRR_FACTCHECK_API_KEY`,
`unset IRR_FACTCHECK_API_KEY`).

Fill in the API tables.

### 6. Sun checks (Windows; no network)

For S1 to S4 (and C1 when its picture shows open sky or hard shadows):

```powershell
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject validation-media/M5-07/S1/subject.jpg --context "M5-07 S1: <the claim, neutral>"
uv run skills/is-it-really-real/scripts/board.py claim add --run <run> --kind time --text "The picture was taken at <claimed time>." --value '{"start": "<start>", "end": "<end>"}'
uv run skills/is-it-really-real/scripts/board.py claim add --run <run> --kind place --text "The picture was taken in <claimed place>." --value '{"lat": <lat>, "lon": <lon>, "radius_m": <radius>}'
uv run skills/is-it-really-real/scripts/intake.py --run <run>
uv run python scripts/dev/factcheck_tables.py crop <run> input/<subject file name> --box <x> <y> <w> <h> --out crops/sky.png
uv run skills/is-it-really-real/scripts/context.py sun --run <run> --time C1 --place C2 --shows <direct-sunlight or night-sky> --crop crops/sky.png
uv run python scripts/dev/factcheck_tables.py run <run>
```

- The time claim is what the post claims, as narrow as it says: an hour it names
  (`"2024-08-10T21:00:00+03:00"` to `"2024-08-10T22:00:00+03:00"`), else the evening or night as
  hours; a whole day never decides (the extremes then span day and night). The place is the
  claimed place with a radius that covers it.
- The box (stored pixels as a viewer shows them) is the part that shows the observation: sunlit
  ground with hard shadows for `direct-sunlight`, a dark outdoor sky for `night-sky`. Observations
  only from the closed list (`context.py sun --help`); `clear-sky`, `snow-lying` and others may be
  added (repeat `--shows`) and never decide.
- When a rule shows `MISMATCH`, cite it at its pointer (the helper's sun table prints
  `/result/rules/<i>` before each rule):

```powershell
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target C1 --direction contradicts --kind computed --family sun --strength 10 --file context/sun-<sha8>.json --pointer /result/rules/<i> --why "The crop shows <observation>; the sun was at <extreme> degrees at the claimed time and place."
uv run skills/is-it-really-real/scripts/board.py verdict --run <run>
uv run python scripts/dev/factcheck_tables.py run <run> --out validation-media/M5-07/S1/m5-tables-windows.md
```

  Expected: gates `CONTEXT_CONTRA`, verdict `OUT_OF_CONTEXT` with the note `CONTEXT_CONTRA (E1):
  the sun ...`. When no rule shows a mismatch, the same command is refused ("the sun check shows no
  mismatch ..."): record it.
- **Own photos with a true and a false time** (if used): run the check once with the true time
  (expected: no mismatch, a false mismatch is a failure) and once in a new run with the false
  claimed time (expected: mismatch when the false time is far enough past the margins).
- **S4 (dusk)**: the claim is the true time (a 30-minute interval around it). Record the elevation
  minimum and maximum: `direct-sunlight` mismatches only at or below -2 degrees, `night-sky` only
  at or above +10 degrees; expected no mismatch for either observation that the photo shows.

Fill in the sun table.

### 7. Weather (Windows, live)

For W1, W2, C1, C3, S1 to S4 and any F case with a place claim (each run needs a time claim with
a value and a place claim with coordinates; W1 and W2 as in 3.1 with the claimed place and day):

```powershell
uv run skills/is-it-really-real/scripts/context.py weather --run <run> --time C1 --place C2
uv run python scripts/dev/factcheck_tables.py run <run>
```

Record the grid cell, the precipitation and snowfall in the interval and the 72 hours before, the
maximum snow depth and the weather codes, and compare them with the event the case claims: does
the grid cell show the flood's rain or the snowfall? Weather gives no tag: do not cite it unless
the values clearly contradict the claim (for example no snow at all on a claimed blizzard day); in
that case cite it and record that the verdict did not change:

```powershell
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target C1 --direction contradicts --kind detector --family weather --strength 3 --file context/weather-<sha8>.json --why "The weather model shows <values> at the claimed place and time."
uv run skills/is-it-really-real/scripts/board.py verdict --run <run>
```

Fill in the weather table.

### 8. Linux replay (local container, no network)

Build the image of `docs/dev/validation/README.md` ("Linux run with private inputs") with this
warm-up step instead of the README's three `uv run` lines:

```dockerfile
RUN uv run skills/is-it-really-real/scripts/doctor.py \
 && for s in intake board revsearch fetch match factcheck context; do \
      uv run skills/is-it-really-real/scripts/$s.py --help > /dev/null || exit 1; done \
 && uv run python scripts/dev/factcheck_tables.py lookup --rating "warm-up"
```

and add `scripts/dev` to the `git archive` line (`git archive --format=tar -o "$ctx/repo.tar" HEAD
skills scripts/dev pyproject.toml uv.lock`) so the helper runs inside (its last warm-up line
installs the project environment it runs in, while the build still has network). Start it with the Windows
runs read-only and the HTTP cache as fixtures (Git Bash):

```bash
MSYS_NO_PATHCONV=1 docker run --rm -it --network none \
  --mount "type=bind,src=$(pwd -W)/validation-media,dst=/work/validation-media,readonly" \
  --mount "type=bind,src=$(pwd -W)/irr-runs,dst=/work/win-runs,readonly" \
  --mount "type=bind,src=$(pwd -W)/irr-runs/linux,dst=/work/irr-runs" \
  -e IRR_OFFLINE=1 -e IRR_HTTP_FIXTURES=/work/win-runs/.irr-cache \
  irr-validate:local bash
```

Inside, per case, the same commands as on Windows (bash quoting) with `--offline` on every
`fetch.py`, `factcheck.py api` and `context.py weather`; for `factcheck.py api` set a dummy key
first (`export IRR_FACTCHECK_API_KEY=offline-replay`: request headers are not part of the cache
key, and nothing is sent). Skip steps 5.2, 5.3 and 5.5. Use the same claims and evidence. Do not
cut the crops again (another zlib can give other PNG bytes, so another crop sha256 and another
`context/sun-<sha8>.json` name): copy the Windows crop into the Linux run instead,
`mkdir -p irr-runs/<run>/crops && cp win-runs/<Windows run>/crops/sky.png irr-runs/<run>/crops/`.
Then write the tables inside the container, where the run is:

```bash
uv run python scripts/dev/factcheck_tables.py run irr-runs/<run> --out irr-runs/<case ID>-m5-tables-linux.md
```

and compare on the host (Git Bash):

```bash
diff validation-media/M3-08/C1/m5-tables-windows.md irr-runs/linux/C1-m5-tables-linux.md
```

(`Compare-Object (Get-Content a) (Get-Content b)` in PowerShell; the tables name outputs by their
run-relative paths, which are the same on both platforms). Expected identical: review rows, ratings and classes, match classes,
`near_threshold`, the predicate's answers, sun elevations and rules, weather values, gate tags and
the verdict. Expected offline misses and differences: as in `docs/dev/validation/README.md`
("Replaying a run that used the network", "Comparing the platforms"); a match row whose class
or `near_threshold` differs is recorded as a B-106 finding. Fill in the Linux table.

### 9. Recording real review pages (Windows)

The API answers were recorded in step 5.5. After every Windows run and the Linux replay:

```powershell
uv run python scripts/dev/factcheck_tables.py record --host <publisher host> [--host <publisher host> ...] --out irr-runs/recordings/review-pages
```

with the hosts of the F cases' review pages (for example `factcheck.afp.com`, `www.reuters.com`,
`apnews.com`, `maldita.es`, `correctiv.org`). The written page fixtures of M5-03
(`tests/fixtures/http/factcheck/pages/written-*.html`: Maldita, AFP, CORRECTIV, Aos Fatos,
VoxUkraine, Reuters) are replaced by real pages of the same publishers where a case has one: note
in the fixtures table which written file each recorded page replaces.

Check each copied pair before handing it over: no key or account identifier in `request_url`,
`url` or the body; `recorded_at` plausible; bodies of a reasonable size. Review pages hold
bylines and author names: the follow-up task that commits them trims each page to its `<head>`,
its JSON-LD and its picture addresses and replaces every `Person` by a placeholder, as
`tests/fixtures/http/factcheck/README.md` describes. Nothing is committed by this runbook. Fill in
the fixtures table.

### 10. Archive URL forms (M5-06 follow-up; browser)

Open each archive's own documentation and compare the capture URL forms with those the board
reads (`docs/DATA-SOURCES.md`, rows archive.today, Archive-It, Ghostarchive;
`irr_common/origin.py`):

- archive.today: <https://archive.ph/faq> (expected forms `/<timestamp>/<URL>` and
  `/o/<id>/<URL>`, short links `/<id>`; hosts `archive.ph`, `.is`, `.li`, `.today`, `.vn`, `.md`,
  `.fo`);
- Archive-It: its Wayback help page (search "Archive-It Wayback URL"; expected
  `wayback.archive-it.org/<collection>/<timestamp>/<URL>`);
- Ghostarchive: <https://ghostarchive.org/> (expected `ghostarchive.org/archive/<id>`, the
  original URL not in the path).

Fill in the archive table with the documentation's link and any form that differs.

## What to check

- **Step 1**: both case lines `ok`, `doctor.py` exit 0, the three publishers listed, the two
  ratings classed as stated.
- **Review domains (2.1)**: each section address opens; each review URL is listed under its
  publisher. A review URL that `lookup` does not list is a finding (publisher table).
- **Explorer (2.2)**: the link opens a search for the query in the given language; any other
  behaviour (a redirect to another form, the query lost) is a finding for `factcheck.py links`.
- **C1 and C3 (step 4)**: as stated there (pass/fail).
- **F cases (step 3)**: per case whether `FACTCHECK_MATCH` held and, if not, the first failing
  condition; any `yes` on a picture that is not the subject is a failure. Counts: cases with
  ClaimReview markup; cases whose lead picture is stamped, collaged or framed (so not a
  near-duplicate); cases stopped by the rating class; by the publisher table; by the review's
  own picture.
- **Ratings (3.6)**: every string classed as the review means it. Count: strings with no class
  (`-`, a missing pattern), misclassed strings, and genuine false-context ratings made
  `ambiguous` by a negation word (M5-04 follow-up). A wrong class that would give the tag (a
  string about an altered or AI picture classed `false_context`) is a failure; one that withholds
  it is a cost.
- **API (step 5)**: billing asked or not; quota; the live test passes; `--image-url` refused
  (exit 4) for the imported row and the subject path (5.3, before any API record); the case's
  review among the text results; `--image-url` accepted for an index's near-duplicate row; the API
  path gives the same verdict as 3.5.
- **Sun (step 6)**: a mismatch on every case whose crop clearly shows the observation at a
  claimed time beyond the margins; no mismatch on any true-time case (a false mismatch is a
  failure); at dusk the margins hold.
- **Weather (step 7)**: what the grid cell shows against each event; no tag in any case.
- **Linux (step 8)**: identical tables, differences explained as in step 8 or recorded as
  findings.
- **Fixtures (steps 5.5 and 9)**: files present, no `REFUSED`, secrets check passed.
- **Archives (step 10)**: forms as documented, or a finding.

## Results (filled in by the maintainer)

Review domains (2.1):

| Publisher | Section address opened? | Review URL used | `lookup` publisher | ClaimReview markup on the page? | Notes |
|---|---|---|---|---|---|
| Reuters | <https://www.reuters.com/fact-check/> | | | | |
| AP Fact Check | <https://apnews.com/ap-fact-check> | | | | |

Explorer link (2.2):

| Link printed (`factcheck.py links`) | Opens Fact Check Explorer? | Query kept? | Language honoured? | Case's review listed (rank)? | Notes |
|---|---|---|---|---|---|
| | | | | | |

Fact-check cases (step 3; one row per case and platform):

| Case | Platform | Review (link) | Publisher, language, region | Markup? | Rating (as on the page) | Class | Listed? | Lead picture: stamped / collage / clean | Row class (near limit) | Predicate: yes / first failing condition | Gates on the item | Verdict (confidence) | Expected | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | Windows | [Full Fact](https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/) | Full Fact, en, Europe | | | | | | | | | | `FACTCHECK_MATCH`, `OUT_OF_CONTEXT` | | |
| C1 | Linux | | | | | | | | | | | | same | | |
| C3 | Windows | [Snopes](https://www.snopes.com/fact-check/hurricane-milton-from-space/) | Snopes, en, North America | | Mixture | | | | | | | | no tag, `UNVERIFIED` | | |
| C3 | Linux | | | | | | | | | | | | same | | |
| F1 | Windows | | | | | | | | | | | | | | |
| F1 | Linux | | | | | | | | | | | | | | |

Summary: cases with markup _ of _; `FACTCHECK_MATCH` _ of _; stopped by the lead picture _, the
rating _, the publisher _, the review's own picture _, other _. Languages _, regions _.

Ratings (every string seen in steps 3 and 5):

| Rating string | Language | Publisher | Seen in (page / API) | `classify_rating` | Class by reading the review | Correct? | Pattern needed (follow-up) |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

Summary: strings _; unclassed _; misclassed _ (of these, would give the tag _); genuine
false-context ratings made `ambiguous` by a negation _.

Fact Check Tools API, setup (5.1, 5.2):

| Billing account or payment asked? | Quota shown (per minute / per day) | Key restricted to the API? | Live test | Notes |
|---|---|---|---|---|
| | | | | |

Fact Check Tools API, searches (5.3):

| Case | Platform | Search | Query or image URL (domain) | Reviews | Listed publishers among them | Case's review (rank) | `--image-url` exit (index row / imported row / subject path) | Verdict, API path | Notes |
|---|---|---|---|---|---|---|---|---|---|
| C1 | Windows | policy (5.3) | imported row; subject path | - | - | - | | - | |
| C1 | Windows | text | | | | | - | | |
| C1 | Windows | image | | | | | | | |
| C1 | Linux (replay) | text, image | | | | | - | | |

Sun (step 6):

| Case | Platform | Source (fact-check link, or "own photo") | Claimed interval (local), radius | Observation | Elevation min / max (deg) | Rule result | Expected | `CONTEXT_CONTRA` | Verdict | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | Windows | | | | | | mismatch | | | | |
| S1 | Linux | | | | | | same | | | | |
| S2 | Windows | | | | | | mismatch | | | | |
| S2 | Linux | | | | | | same | | | | |
| S3 | Windows | | | | | | mismatch | | | | |
| S3 | Linux | | | | | | same | | | | |
| C1 (if the picture shows sky or shadows) | Windows | | | | | | as the crop shows | | | | |
| S4 (dusk) | Windows | | | | | | no mismatch | | | | |
| S4 (dusk) | Linux | | | | | | same | | | | |

Summary: mismatches where expected _ of _; false mismatches _.

Weather (step 7):

| Case | Platform | Event claimed | Grid cell (lat, lon, elevation) | Precipitation / snowfall in interval | 72 h before | Snow depth max | Weather codes | Shows the event? | Cited? Verdict changed? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| W1 (flood) | Windows | | | | | | | | | |
| W2 (snow) | Windows | | | | | | | | | |
| W1 (flood) | Linux | | | | | | | | | |

Linux replay (step 8):

| Case | Tables identical? | Differences | Explained by (offline miss, B-106, ...) | Finding? |
|---|---|---|---|---|
| | | | | |

Fixtures (step 9):

| Recording | Files (count) | Hosts | Date | Secrets check | Replaces (M5-03 written fixture) | Notes |
|---|---|---|---|---|---|---|
| Fact Check Tools API answers (5.5) | | `factchecktools.googleapis.com` | | | the written `tests/fixtures/http/factcheck/<key>.*` answers | |
| Review page, <publisher> | | | | | `pages/written-<...>.html`, or none | |

Archive URL forms (step 10):

| Archive | Documentation (link) | Forms documented | Same as the board reads? | Notes |
|---|---|---|---|---|
| archive.today | <https://archive.ph/faq> | | | |
| Archive-It | | | | |
| Ghostarchive | | | | |

Seen on the way (M5-06 follow-up, decided with real cases): copies of a case's picture on an
unlisted archive or proxy (Arquivo.pt, Wikiwix, `translate.goog`, an AMP cache), on a search
route outside the closed list, or behind an encoded redirect: _.

## Release checks (filled in by the maintainer)

Once per milestone, on one commit of `main` (`git switch main && git pull`), after the code
tasks of the milestone are merged. The milestone close reads this table and re-runs nothing
(`docs/dev/WORKFLOW.md`, "Checks").

1. Linux, full suite, in WSL2 (or the container of "Linux run with private inputs", or Run
   workflow `ci` with `tier=full` on `main`): `IRR_REQUIRE_TOOLS=1 bash scripts/dev/verify.sh`
2. Native Windows, offline suite with the pinned tools, in Git Bash (or Run workflow `windows`
   on `main`, about 100 included minutes):
   `IRR_REQUIRE_TOOLS=1 uv run --frozen --python 3.11 pytest -q` and the same with `--python 3.14`

| Check | Commit of `main` | Where (local / run link) | Result | Notes |
|---|---|---|---|---|
| Linux full suite | | | | |
| Windows, Python 3.11 | | | | |
| Windows, Python 3.14 | | | | |

## Follow-ups

Issues found and the tasks created for them.
