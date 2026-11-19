# M5-07: Validate context checks and fact-check gates on real cases; release checks

- Status: done
- Prepared by: Claude, 2026-11-17
- Run by: the maintainer with a local Claude session, 2026-11-18 to 2026-11-19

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

Run on 2026-11-18 and 2026-11-19 on Windows 11 (`main` at 643acbe; Python 3.14.6, uv 0.11.26,
exiftool 13.59, ffmpeg 9.0.2) by the maintainer with a local Claude session: the maintainer ran
steps 1, 2, 3 (C1), 5, 6 (S1 run A), 7 (W1) and 9; the session ran the other cases of steps 3, 6
and 7 on request with the runbook's commands, the Linux replay (step 8) and the Linux release
check in local containers, read the archive pages (step 10) in the maintainer's browser, and ran
the Windows release checks. Inputs, logs and per-case tables stay in
`validation-media/M5-07/` (not committed).

**Smoke test (step 1):** pass. `doctor.py` exit 0; `ooc-0001 [main]: OUT_OF_CONTEXT: ok` and
`[claim-after-capture]: UNVERIFIED: ok`; `lookup` lists Reuters, AP Fact Check and Full Fact
(Verified Signatory) on `reuters.com`, `apnews.com`, `fullfact.org`; "This is an old photo." ->
`false_context`, "Mixture" -> `mixed`.

Review domains (2.1):

| Publisher | Section address opened? | Review URL used | `lookup` publisher | ClaimReview markup on the page? | Notes |
|---|---|---|---|---|---|
| Reuters | <https://www.reuters.com/fact-check/> yes (fact-check section, 20 items and "Load More") | [Reuters review](https://www.reuters.com/fact-check/footage-does-not-show-discovery-new-covid-strain-english-town-2026-11-16/) | Reuters (Verified Signatory; reuters.com) | not checked | domain check only: no recycled-photo review among the items loaded, so no Reuters F case |
| AP Fact Check | <https://apnews.com/ap-fact-check> yes (fact-check section, `?p=2` for page 2) | [AP review](https://apnews.com/article/election-voting-results-rigged-facts-trump-f8e70e3d60186ae969629644e64a2df6) | AP Fact Check (Verified Signatory; apnews.com) | not checked | domain check only: pages 1-2 hold no recycled-photo review, so no AP F case |
| AFP Fact Check (F6) | <https://factcheck.afp.com/list> yes | [AFP review](https://factcheck.afp.com/doc.afp.com.D7DU7ZQ) | AFP Fact Check (Verified Signatory; afp.com) | yes (`False`, seen in the browser) | `factcheck.afp.com` maps to the listed domain `afp.com` |

Explorer link (2.2):

| Link printed (`factcheck.py links`) | Opens Fact Check Explorer? | Query kept? | Language honoured? | Case's review listed (rank)? | Notes |
|---|---|---|---|---|---|
| `https://toolbox.google.com/factcheck/explorer/search/<query>;hl=en` (C1) | yes | yes | yes (`hl=en`) | no (another review of the same photos, "circulated since at least 2019", was listed) | some result pages showed a bot check (not passed) |

Fact-check cases (step 3; one row per case and platform). Lead picture = the page's `og:image`.
Linux = the offline replay of step 8 (tables identical unless noted).

| Case | Platform | Review (link) | Publisher, language, region | Markup? | Rating (as on the page) | Class | Listed? | Lead picture: stamped / collage / clean | Row class (near limit) | Predicate: yes / first failing condition | Gates on the item | Verdict (confidence) | Expected | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | Windows | [Full Fact](https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/) | Full Fact, en, Europe | yes | This is an old photo. It shows Palestinians celebrating a ceasefire in May 2021. | `false_context` | yes | clean, but **another photo** (a tent camp at dusk) | `different` (False; `not_aligned`, pHash 30) | `class different` (the column reads `yes: Full Fact`: the predicate column ignores the class) | none | `UNVERIFIED` (none) | `FACTCHECK_MATCH`, `OUT_OF_CONTEXT` | no: the page changed | the page's lead picture is no longer the reviewed photo, so the step 4 premise failed; withholding the tag is correct. Explorer: not on page 1; Full Fact `site:` link: Bing ignored `site:` in one session, applied it in another, review not listed either time |
| C1 | Linux | same | same | yes | same | same | yes | same | same | same | none | `UNVERIFIED` | same | same as Windows | tables identical |
| C3 | Windows | [Snopes](https://www.snopes.com/fact-check/hurricane-milton-from-space/) | Snopes, en, North America | yes | Mixture | `mixed` | yes | collage (four pictures) | 4 rows `different` (False) | `class different` (the excluding rating is never reached) | none | `UNVERIFIED` (none) | no tag, `UNVERIFIED` | yes | Explorer: no results for the 6-word query; `site:`: 1st |
| C3 | Linux | same | same | yes | same | same | yes | same | same | same | none | `UNVERIFIED` | same | yes | tables identical |
| F1 | Windows | [Maldita](https://maldita.es/malditobulo/20220711/madrid-orgullo-lgtbi-2022-basura/) | Maldita.es (In Renewal), es, Europe | yes | Bulo | - (unclassified) | yes | stamped collage (lead `different`); the subject comes from the review's image | review image `crop` (**True**); lead `different` | review image: `near a limit (near_threshold)`; the rating would stop it next | none | `UNVERIFIED` (none) | no tag (rating not in the table) | yes | Explorer 1st; `site:` 1st. The subject was cut from the review's image, so the match is by construction |
| F1 | Linux | same | same | yes | same | - | yes | same | same | same | none | `UNVERIFIED` | same | yes | tables identical |
| F2 | Windows | [CORRECTIV](https://correctiv.org/faktencheck/2021/08/20/afghanistan-altes-foto-zu-evakuierungsflug-der-bundeswehr-im-umlauf/) | CORRECTIV, de, Europe | **no** | Teilweise falsch (page text) | `mixed` (`lookup`) | yes | composite (a C-17 photo beside the subject's photo) | lead `edited` (False); screenshots `different` | `class edited` (no markup anyway) | none | `UNVERIFIED` (none) | no tag (no markup) | yes | a genuine copy inside a side-by-side composite reads as a local edit (see the observations) |
| F2 | Linux | same | same | no | same | same | yes | same | same | same | none | `UNVERIFIED` | same | yes | tables identical |
| F3 | Windows | [Aos Fatos](https://www.aosfatos.org/noticias/foto-antiga-da-rua-25-de-marco-cheia-circula-em-posts-como-se-fosse-recente/) | Aos Fatos, pt, South America | yes | distorcido | - (unclassified) | yes | stamped card (`opengraph-image`) | in-article image `crop` (False); card rows `different`, not joined to the page | in-article image: `no false_context rating` | none | `UNVERIFIED` (none) | no tag (rating not in the table) | yes | the card rows carry no page reviews: fetched as `.../opengraph-image/?<token>=`, named `.../opengraph-image?<token>` (N-3). Explorer: only result; `site:` 1st |
| F3 | Linux | same | same | yes | same | - | yes | same | same | same | none | `UNVERIFIED` | same | yes | tables identical |
| F4 | Windows | [BOOM](https://www.boomlive.in/fact-check/fake-news-old-photo-malabar-gold-showroom-boycott-call-online-factcheck-29769) | BOOM, en, Asia (India) | yes | False | `false_context` | yes | clean | lead `.jpg` `crop` (False); named `.webp` `crop` (False) | `.webp`: **yes: BOOM**; `.jpg`: `the picture is not the review's own` | `FACTCHECK_MATCH,NEAR_DUP` | `OUT_OF_CONTEXT` (medium), deciding `FACTCHECK_MATCH (E1)` | tag on the review's picture | yes | the markup names only the `.webp`, so the same photo as `og:image` `.jpg` gives no tag. Subject cut from the review's picture. Explorer 1st (The Quint too); `site:`: one unrelated result |
| F4 | Linux | same | same | yes | same | same | yes | same | same | same | same | `OUT_OF_CONTEXT` (medium) | same | yes | tables identical |
| F5 | Windows | [Africa Check](https://africacheck.org/fact-checks/meta-programme-fact-checks/photo-flooded-nairobi-streets-2016-not-november-2021) | Africa Check, en, Africa | not fetched | - | - | yes | - | none | page not fetched (HTTP 403) | nothing cited | `UNVERIFIED` (none) | tag if fetched | yes | 403 to plain HTTP (bot protection). Explorer: no results for the 6-word query; `site:` 1st |
| F5 | Linux | same | same | - | - | - | yes | - | none | `fetch.py` exit 3 (403 not cached: offline miss) | nothing cited | `UNVERIFIED` | same | yes | tables identical |
| F6 | Windows | [AFP](https://factcheck.afp.com/doc.afp.com.D7DU7ZQ) | AFP Fact Check, en, Africa (Chad) | yes (browser) | False (browser) | `false_context` | yes | - | none | page not fetched (HTTP 403) | nothing cited | `UNVERIFIED` (none) | tag if fetched | yes | 403 to plain HTTP (plain curl too; the images answer 200). Explorer: only result; `site:` 1st |
| F6 | Linux | same | same | - | - | - | yes | - | none | `fetch.py` exit 3 (offline miss) | nothing cited | `UNVERIFIED` | same | yes | tables identical |

Summary: cases with markup 5 of the 6 fetched pages (F6's markup seen in the browser; F2 has
none); lead picture stamped, collaged or framed 4 of the 6 fetched (C3 collage, F1 stamped collage,
F2 composite, F3 stamped card; C1's lead is another photo); `FACTCHECK_MATCH` 1 of 8 (F4, a match
by construction: the subject was cut from the review's picture); no tag on a picture that is not
the subject (the predicate column read `yes` on three such rows, all stopped by the class: C1,
Newtral's template, The Quint's `different` row; N-4). Stopped by
the lead picture 3 (C1 another photo, C3 collage, F2 composite), the rating 1 (F3; F1's
unclassified rating sits behind a near-limit row), the publisher 0, the review's own picture 0
(F4's `.jpg` row, but its `.webp` row held), other 3 (F1 near a limit; F5, F6 HTTP 403).
Languages 4 (en, es, de, pt), regions 5 (Europe, North America, South America, Asia, Africa),
publishers 8 (Full Fact, Snopes, Maldita, CORRECTIV, Aos Fatos, BOOM, Africa Check, AFP).

Ratings (every string seen in steps 3 and 5):

| Rating string | Language | Publisher | Seen in (page / API) | `classify_rating` | Class by reading the review | Correct? | Pattern needed (follow-up) |
|---|---|---|---|---|---|---|---|
| This is an old photo. It shows Palestinians celebrating a ceasefire in May 2021. | en | Full Fact | page, API | `false_context` | false context | yes | - |
| Mixture | en | Snopes | page, API | `mixed` | mixed | yes | - |
| True | en | Snopes (another review) | API | `true` | true | yes | - |
| Bulo | es | Maldita | page | - | false (a hoax; here an old photo shown as recent) | unclassed | yes: `bulo` -> `false_context`, like the English `false` |
| Engañoso | es | Newtral | API | `false_context` | false context (old photos without context) | yes | - |
| Teilweise falsch | de | CORRECTIV | page text (no markup) | `mixed` | false context for the photo; "partly" covers another claim of the post | yes by the string (withholds the tag: a cost) | - |
| distorcido | pt | Aos Fatos | page | - | false context (old photo shown as recent) | unclassed | yes: `distorcido` -> `false_context` |
| False | en | BOOM, The Quint, AFP | page, API (AFP: browser) | `false_context` | false context (old photos) | yes | - |

Summary: strings 8; unclassed 2 (`Bulo`, `distorcido`); misclassed 0 (of these, would give the
tag 0); genuine false-context ratings made `ambiguous` by a negation 0 (no rating seen carried a
negation word).

Fact Check Tools API, setup (5.1, 5.2):

| Billing account or payment asked? | Quota shown (per minute / per day) | Key restricted to the API? | Live test | Notes |
|---|---|---|---|---|
| a payment card at Google Cloud sign-up (free tier, nothing charged); for the key itself not re-observed (created earlier) | one limit, value 300 (unit not labelled); usage 0.44 %, peak 0.67 % | not re-observed | pass (`1 passed, 69 deselected`, 16.6 s) | the key was set with `Read-Host -AsSecureString` and removed after step 5.5 |

Fact Check Tools API, searches (5.3):

| Case | Platform | Search | Query or image URL (domain) | Reviews | Listed publishers among them | Case's review (rank) | `--image-url` exit (index row / imported row / subject path) | Verdict, API path | Notes |
|---|---|---|---|---|---|---|---|---|---|
| C1 | Windows | policy (5.3) | imported row; subject path | - | - | - | - / refused / refused | - | both refused ("refusing to send this --image-url"), before any API record; the exit code was not printed (the message is `RefusedError`'s, exit 4) |
| C1 | Windows | text | Palestinians celebrating ceasefire old photo (en) | 1 | 1 | yes (1) | - | no tag (lead `different`) | |
| C3 | Windows | text | Hurricane Milton from space (en) | 2 | 2 | yes (2) | - | no tag (8 rows `different`) | the other is Snopes "True" (a time-lapse review) |
| F1 | Windows | text | calles de Madrid basura después del Orgullo (es) | 1 | 1 | **no** | - | no tag | only Newtral 2021 ("Engañoso"); Explorer listed Maldita first for the same query. Newtral's lead is a template background (`fake-536-background.png`) and the predicate column reads `yes: Newtral` on it (class `different` stops the tag) |
| F4 | Windows | text | Malabar Gold showroom empty boycott photo (en) | 2 | 2 | yes (2) | - | `OUT_OF_CONTEXT` (medium) in a new API-only run (`yes: BOOM` on the `.webp` row) | The Quint's picture: `different`, and `edited` near a limit (a collage) |
| F4 | Windows | image | BOOM's `.webp` (`www.boomlive.in`) | 2 | 2 | yes (1) | 0 / - / - | as above | the index-reported `crop` row is accepted |
| C1, C3, F1, F4 | Linux (replay) | text, image | same, `--offline` | same | same | same | - | same | tables identical, F4 API-only run included |

Sun (step 6). Sources: public Wikimedia Commons photos whose EXIF gives the time and place (no
published fact-check among F1-F6 had a sun-decidable photo); run A claims a false time, run B the
true one.

| Case | Platform | Source (fact-check link, or "own photo") | Claimed interval (local), radius | Observation | Elevation min / max (deg) | Rule result | Expected | `CONTEXT_CONTRA` | Verdict | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | Windows | Commons photo (Budapest, night crowd) | A: 15:00-16:00 on 12 April 2026 (+02:00), 2 km | night-sky | 33.507 / 41.876 | mismatch | mismatch | yes | `OUT_OF_CONTEXT` (medium) | yes | B (true time 22:15-22:45): -27.678 / -24.562, no mismatch, citation refused (exit 2), `UNVERIFIED` |
| S1 | Linux | same | same | same | same | same | same | yes | `OUT_OF_CONTEXT` (medium) | yes | A and B tables identical |
| S2 | Windows | Commons photo (Zabrze, lit building at night, snow) | A: 12:00-13:00 on 8 January 2019 (+01:00), 5 km | night-sky, snow-lying | 15.836 / 17.467 | mismatch | mismatch | yes | `OUT_OF_CONTEXT` (medium) | yes | B (18:25-18:55): -26.947 / -22.096, no mismatch, refused, `UNVERIFIED` |
| S2 | Linux | same | same | same | same | same | same | yes | `OUT_OF_CONTEXT` (medium) | yes | tables identical |
| S3 | Windows | Commons photo (Oslo, sunlit square) | A: 23:00-23:59 on 24 April 2026 (+02:00), 1 km | direct-sunlight | -15.403 / -12.108 | mismatch | mismatch | yes | `OUT_OF_CONTEXT` (medium) | yes | B (09:00-09:45): 24.117 / 29.37, no mismatch, refused, `UNVERIFIED` |
| S3 | Linux | same | same | same | same | same | same | yes | `OUT_OF_CONTEXT` (medium) | yes | tables identical |
| C1 (if the picture shows sky or shadows) | Windows | - | - | - | - | - | - | - | - | - | not run: no open sky or hard shadows judged decisive |
| S4 (dusk) | Windows | Commons photo (Portland cemetery, low sun) | 20:17-20:47 on 17 July 2013 (-07:00), 500 m | direct-sunlight only | 0.272 / 4.932 | no mismatch | no mismatch | no | `UNVERIFIED` | yes | the sun stays 2.3 degrees or more above the -2 degree line; citation refused (exit 2) |
| S4 (dusk) | Linux | same | same | same | same | same | same | no | `UNVERIFIED` | yes | tables identical |

Summary: mismatches where expected 3 of 3; false mismatches 0 (4 true-time runs). The UTC
offsets were converted as expected (S4's local evening is the next UTC day).

Weather (step 7). Open-Meteo reanalysis, no key; place rounded to 0.1 degree before the request.
Nothing cited, no verdict changed.

| Case | Platform | Event claimed | Grid cell (lat, lon, elevation) | Precipitation / snowfall in interval | 72 h before | Snow depth max | Weather codes | Shows the event? | Cited? Verdict changed? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| W1 (flood) | Windows | flood at Daytona during Hurricane Matthew, 6-7 October 2016 | 29.209, -81.093, 12 m | 152 mm / 0 | 28.2 mm / 0 | 0 | 1-3, 51-55, 61-65 | yes: heavy rain in the cell | no / no | the claim is false (the photo is another flood), but the weather fits: weather cannot see a recycled photo of the same kind of event |
| W2 (snow) | Windows | snow in Saint Catherine, South Sinai, 20 December 2021 | 28.576, 34.032, 1602 m | 0.6 mm / 0.42 cm | 0 / 0 | 0 | 0-3, 71, 73 | yes: light snowfall that day | no / no | the claim is false (another place), but it did snow in the cell |
| W1 (flood) | Linux | same | same | same | same | same | same | same | no / no | weather row identical (the Windows weather-only run has no `verdict`, so its Board section is shorter) |
| C1, F1-F3, F5, F6 (C3, F4: no place claim, no weather) | Windows, Linux | the case's event | per case | dry to 6 mm | 0 to 19.2 mm | 0 | - | neutral (F5 flood claim: 5.7 mm and 19.2 mm before, too little to show a flood, not none) | no / no | identical on Linux |
| S1-S4 (true times) | Windows, Linux | - | per case | 0 | 0 to 8.3 mm, S2 snowfall 5.67 cm before | S2 0.14 m | per case | S2 shows the snow lying; S3, S4 clear skies | no / no | intervals starting mid-hour have a 71 h "before" window (the helper's header says 72 h); S3's cell is on the fjord at 0 m, about 6 km from the claim |

Linux replay (step 8). Image of `docs/dev/validation/README.md` with the step 8 warm-up and
`scripts/dev`; `--network none`, `IRR_OFFLINE=1`, the Windows HTTP cache as fixtures, a dummy key;
the commands of each Windows run (claims, evidence, options as recorded in its outputs) with
`--offline`; crops copied from the Windows runs; 5.2, 5.3 and 5.5 skipped.

| Case | Tables identical? | Differences | Explained by (offline miss, B-106, ...) | Finding? |
|---|---|---|---|---|
| C1, C3, F1, F2, F3, F4 (both paths) | yes | - | - | no |
| F5, F6 | yes | `fetch.py` exit 3, no fetch or match output | offline miss: the 403 answers are not cached | no |
| S1-S3 (A and B), S4 | yes | - (the B and S4 citations refused again, exit 2) | - | no |
| W1, W2 | weather rows yes | the Linux tables carry `verdict` lines; the Windows weather-only runs never ran `verdict` | not a platform difference | no |

`intake.json` equal on all 17 runs with an intake apart from the expected fields (run ID,
`created_at`, tool versions, raw exiftool tags); no match class or `near_threshold` change
(no B-106 finding).

Fixtures (step 9):

| Recording | Files (count) | Hosts | Date | Secrets check | Replaces (M5-03 written fixture) | Notes |
|---|---|---|---|---|---|---|
| Fact Check Tools API answers (5.5) | 5 entries | `factchecktools.googleapis.com` | 2026-11-18 | passed: no `REFUSED`, no `key=`, no key-shaped string | the written `tests/fixtures/http/factcheck/<key>.*` answers | 4 text searches, 1 image search |
| Review page, Full Fact | 4 (1 page) | `fullfact.org` | 2026-11-18 | passed | none (`fullfact-ceasefire-photo.html` is already real) | the lead picture is now another photo |
| Review page, Snopes | 14 (4 pages) | `www.snopes.com`, `mediaproxy.snopes.com` | 2026-11-04, -05, -18 | passed | none (`snopes-hurricane-milton.html` is already real) | 2 pages of M3 runs came along by host |
| Review page, Maldita | 7 (1 page) | `maldita.es`, `files.maldita.es` | 2026-11-18 | passed | `pages/written-es-maldita.html` | |
| Review page, CORRECTIV | 8 (1 page) | `correctiv.org`, `matomo.correctiv.org` | 2026-11-18 | passed | `pages/written-de-correctiv.html` | holds an analytics pixel response (N-5): drop it |
| Review page, Aos Fatos | 7 (1 page) | `www.aosfatos.org`, `static.aosfatos.org` | 2026-11-18 | passed | `pages/written-pt-aosfatos.html` | two entries under the page path are its `opengraph-image` and `twitter-image` pictures |
| Review page, BOOM | 10 (1 page) | `www.boomlive.in` | 2026-11-18 | passed | none (new publisher) | |
| Review page, The Quint | 2 (1 page) | `www.thequint.com` | 2026-11-18 | **flag**: the page embeds The Quint's own client keys (`firebaseConfig.apiKey`, `youtube_api_key`) | none (new publisher) | not the maintainer's key; must be trimmed before any commit (N-2) |
| Review page, Newtral | 9 (1 page) | `www.newtral.es` | 2026-11-18 | passed | none (new publisher) | |
| Review pages, AFP, Africa Check | 0 | - | - | - | `written-fr-afp.html` stays written | 403 to plain HTTP; Reuters and VoxUkraine stay written too (no case) |

61 entries in `irr-runs/recordings/review-pages` (not committed): stored headers are only
`content-type` and `date`; no `key`, token or session parameter in any URL; every body's size
equals its `bytes`; 9.4 MB in all.

Archive URL forms (step 10). Each documented form was run through `irr_common.origin`
(`archived_url`, `hides_archived_url`); no CAPTCHA was met.

| Archive | Documentation (link) | Forms documented | Same as the board reads? | Notes |
|---|---|---|---|---|
| archive.today | <https://archive.ph/faq> ("How to refer to the saved page?") | short `/<id>`; `/<yyyy[mm[dd[hh[mm[ss]]]]]>/<URL>` with `.`, `-` or `:` between the parts; `/newest/<URL>`, `/oldest/<URL>`; lists `/<URL>`, `/<domain>`, `/*.<domain>` | partly | read: digit-only, `.` and `-` dates and the share panel's long link (`archive.today/2026.11.18-183431/https://www.bbc.com/`). Not read: a date with `:`, `/newest/`, `/oldest/` (findings A-1, A-2). Lists give no origin, correctly. `/o/<id>/<URL>` is not in the FAQ (seen in captures' rewritten links). The FAQ names `archive.is` only |
| Archive-It | <https://support.archive-it.org/hc/en-us/articles/208333963-About-Wayback-URLs> | `wayback.archive-it.org/<collection>/<yyyymmddhhmmss>/<URL>`; `/org-<number>/<timestamp>/<URL>`; calendars `/<collection>/*/<URL>`, `/<collection>-test/*/<URL>`, `/all/*/<URL>`; date queries `/<collection>/2007*/<URL>` | partly | not read: `/org-<number>/...` (finding A-3). Calendars and queries give no origin, correctly |
| Ghostarchive | <https://ghostarchive.org/about.html> (no URL forms documented; forms from the site's search) | pages `/archive/<id>`; videos `/varchive/<YouTube video id>`; search `/search?term=...` | yes | every form gives no origin (ADR-0025 section 4) |

Seen on the way (M5-06 follow-up, decided with real cases): copies of a case's picture on an
unlisted archive or proxy (Arquivo.pt, Wikiwix, `translate.goog`, an AMP cache), on a search
route outside the closed list, or behind an encoded redirect: none. The cases imported their
review URLs and ran no reverse image search, so none of these could come up; they stay open for
M6-05.

Observations (no action):

- Review pages change: C1's Full Fact page now leads with another photo, so the step 4
  expectation no longer holds on the live page; the M5-03 fixture `fullfact-ceasefire-photo.html`
  keeps the earlier page.
- F1, F3 and F4's subjects were cut from the reviews' own pictures (the circulating copies were
  not reachable), so their matches are by construction; the subject rule allows the review's
  reproduction.
- A genuine copy inside a side-by-side composite (CORRECTIV's lead picture) comes out `edited`
  against the subject. This row cannot give `LOCAL_EDIT`: that tag comes only from a dated
  `irr.firstseen/1` candidate without `page_image_index`, and a picture `fetch.py` takes from a
  page's own list never gives it (EVIDENCE-RULES, `LOCAL_EDIT`). The same picture met as an
  index's own image result stays the B-139 risk that ADR-0023 decided.
- When a review names no picture, the predicate takes the page's lead picture as the review's
  own, a site-wide template included (Newtral's `fake-536-background.png`); the class stops such
  a row, as it did here.
- archive.today's own listings link captures by their short link `/<id>`, which names no
  original URL, so most archive.today copies met in search results will get no origin (by design,
  ADR-0025). One bbc.com capture had a 2030 date in its address while the page says it was saved
  on 4 June 2026, and held another site reached by redirect: the board reads no date from
  archive.today addresses, and its origin would name the requested site.
- Weather: the place is rounded to 0.1 degree before the request (ADR-0026 section 5), so the
  grid point can be several km away (S3: about 6 km, a cell on the fjord at 0 m).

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
| Linux full suite | 6397ec3 | local container (Ubuntu 24.04, `git archive` of the commit, `uv sync --frozen`, Python 3.15.2, uv 0.13.9, apt exiftool 12.76, ffmpeg 6.1.1) | pass: `verify: all checks passed (full)` | pytest 6454 passed, 7 skipped (Windows-only directory junctions), 33 xfailed; 4 min 36 s. Also passed on 643acbe before the fix |
| Windows, Python 3.11 | 6397ec3 | local, Windows 11, Git Bash (CPython 3.11.15) | pass | 6359 passed, 102 skipped, 6 deselected, 33 xfailed; 30 min 31 s. On 643acbe it failed 2 cases of `test_a_record_nested_too_deeply_for_the_rule_is_refused[*-3000]` (the JSON parser stops at about 1,000 levels on 3.11); fixed in #123, the 2 cases now skip |
| Windows, Python 3.14 | 6397ec3 | local, Windows 11, Git Bash (CPython 3.14.6) | pass | 6384 passed, 77 skipped, 6 deselected, 33 xfailed; 30 min 27 s. Also passed on 643acbe |
| Linux full suite | c5379c7 | local container (Ubuntu 24.04.5, `git archive` of the commit, `git init`, `uv sync --frozen`, Python 3.15.2, uv 0.13.9, apt exiftool 12.76, ffmpeg 6.1.1) | pass: `verify: all checks passed (full)` | M5-11, after M5-08 to M5-10: pytest 6728 passed, 7 skipped, 35 xfailed; 3 min 42 s. `git init` because `test_gitattributes_keep_lf_and_binary_fixtures` runs `git check-attr` |
| Windows, Python 3.11 | c5379c7 | local, Windows 11, Git Bash (CPython 3.11.15), a worktree of the commit | pass | M5-11: 6635 passed, 100 skipped, 6 deselected, 35 xfailed; 32 min 30 s |
| Windows, Python 3.14 | c5379c7 | local, Windows 11, Git Bash (CPython 3.14.6), a worktree of the commit | pass | M5-11: 6658 passed, 77 skipped, 6 deselected, 35 xfailed; 42 min 43 s. The three checks ran one after another: in parallel with other work on the machine, two timing tests (`test_detector_clamp_loop_terminates`, `test_results_that_never_settle_are_read_at_the_deadline`) had failed during M5-09 and passed alone |

The c5379c7 rows (M5-11) are the release checks the milestone close reads: M5-08 to M5-10 changed code and tests after 6397ec3, whose rows are kept as the earlier run.

## Follow-ups

Issues found and the tasks created for them. No gate gave a wrong tag: no tag on a picture that
is not the subject, no false sun mismatch, no weather tag, no platform difference. The follow-ups
below withhold a tag or an origin, concern guidance, or (N-5) are a privacy cost; none blocks the
milestone close. Their IDs are N-<n>, not to be confused with the cases F1-F6.

Placed by the maintainer on 2026-11-19: N-1, N-3, N-4, N-5, N-7 and A-1 to A-3 in M5-08; N-2 in
M5-09 (the trimming tool and privacy check) and M5-10 (the fixtures); N-6 as B-197 for M6-01; the
release checks run again in M5-11. The `by` targets below are superseded by these placements.

- N-1 (placed: see above) Two ratings are missing from `data/factcheck-ratings.json`: `Bulo` (Maldita, es:
  a hoax, here an old photo shown as recent; `false_context`, like the English `false`) and
  `distorcido` (Aos Fatos, pt: `false_context`). Add them with tests, using the recorded Maldita
  and Aos Fatos pages.
- N-2 (placed: see above) Commit the recorded answers and pages as fixtures in place of M5-03's written
  ones: the API answers (`irr-runs/recordings/factcheck-api`, 5 entries) and the Maldita,
  CORRECTIV and Aos Fatos pages (`irr-runs/recordings/review-pages`), plus BOOM's page as the one
  real page where the tag held, trimmed as `tests/fixtures/http/factcheck/README.md` says. Drop
  the Matomo entry, and scan for key-shaped strings (`AIza...`, `apiKey`, `*_api_key`), not only
  `IRR_FACTCHECK_API_KEY`: The Quint's page holds its own client keys in an inline app config.
  The recordings are on the maintainer's machine only (git-ignored), and recorded answers of a
  keyed service are `[MAINTAINER]` work (`docs/dev/WORKFLOW.md`, "API keys"): a `[MAINTAINER]`
  task, or a local session the maintainer runs.
- N-3 (placed: see above) The page/image join misses a picture fetched as
  `.../opengraph-image/?<token>=` that the page names as `.../opengraph-image?<token>` (Aos
  Fatos): its rows carry no page reviews (compare B-096, `tie_url`).
- N-4 (placed: see above) `factcheck_tables.py`: the "FACTCHECK_MATCH (predicate)" column reads `yes` on
  rows that the class stops (C1; Newtral's template picture; The Quint's `different` row), so it
  reads like a tag; show the class condition in the same cell. The weather column says "72 h
  before" when the window is 71 h (an interval starting mid-hour).
- N-5 (placed: see above) `fetch.py` fetched CORRECTIV's analytics pixel (`matomo.php?idsite=5&rec=1`)
  as one of the pictures the page names: a request to a tracker for the user. Skip known
  tracker paths (`matomo.php`, `piwik.php`) and 1x1 beacons when collecting page pictures.
- N-6 (placed: B-197, by M6-01; agent guidance) Reasons a real review did not reach the gate, for the skill's
  references: review pages behind bot protection (AFP and Africa Check answered 403 to plain
  HTTP on 2026-11-18); Fact Check Explorer found nothing for three of the 5-6 word queries (C3,
  F2, F5; whether shorter queries find them was not tried); Bing ignored `site:` in one browser
  session and honoured it in another; the API returned Newtral, not Maldita, for the query that
  Explorer answered with Maldita first.
- N-7 (placed: see above) The same deeply nested file gets a different board outcome per interpreter: where
  the JSON parser stops first (Python 3.11 at about 1,000 levels, 3.12 and 3.13 on Windows at
  about 3,000) it is no envelope and an `observed` item citing it is admitted as an agent note
  (cap 3); on 3.14 it is an envelope and refused. A fixed nesting limit in `parse_json_bytes`
  would make `cited_schema` the same everywhere (reviewer of the release-check fix, #123).
- A-1 to A-3 (placed: see above) Archive URL forms that the archives document and the board does not
  read (the origin is withheld, never wrong): archive.today dates with `:`
  (`/2013.04.17-12:08:20/<URL>`), archive.today `/newest/<URL>` and `/oldest/<URL>`, and
  Archive-It `/org-<number>/<timestamp>/<URL>`. Extend `_ARCHIVE_TODAY_PATH_RE` and
  `_ARCHIVE_IT_PATH_RE` in `irr_common/origin.py` with tests; `evidence-auditor` (origin rules).
- Still open, unchanged: the M5-06 questions to decide with real cases (copies on unlisted
  archives or proxies, off-list search routes, encoded redirects) met no case here and stay for
  M6-05; the `astral` parity check for 1840-1950 stays a code follow-up for the milestone close.

Fixed during this task: the Windows release check on Python 3.11 failed two cases of M5-02's
`test_a_record_nested_too_deeply_for_the_rule_is_refused` (the test assumed every interpreter
parses JSON nested 3000 levels); fixed in #123 (the test probes the parser and skips where the
file is no envelope), and every release check was then re-run on the fixed commit.
