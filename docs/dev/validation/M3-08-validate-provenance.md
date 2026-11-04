# M3-08: Live validation on published out-of-context cases

- Status: done
- Prepared by: Claude, 2026-11-02
- Run by: maintainer with a local Claude session, 2026-11-04 (`main` at `3d92972`)
- Windows check: `windows` workflow on `main` at `3d92972` (M3-12, M3-13, M3-18 and PR #72
  merged): [run 25](https://github.com/mldll/is-it-really-real/actions/runs/41818109094),
  green, 2026-11-04. Earlier: [run 20](https://github.com/mldll/is-it-really-real/actions/runs/41439518089)
  on `e04afe8`, green; [run 21](https://github.com/mldll/is-it-really-real/actions/runs/41684469114)
  on `080ea40`, red on a test defect fixed by PR #72.

## Purpose

Run the M3 pipeline (`revsearch.py`, `fetch.py`, `match.py`, `firstseen.py`, `board.py`) on real
recycled media from published fact-checks, on native Windows and on Linux, and show:

- the cases a fact-check calls recycled reach `OUT_OF_CONTEXT` through `EARLIER_COPY` when the
  earlier copy it names was archived as an image, and what happens when it was not;
- whether the provisional match thresholds of ADR-0016 section 1 (30 dB for `recompressed` and
  `resized`, 28 dB for `crop` and `edited`, at least 25 inliers, a local difference of
  0.5-50 %, pHash at most 8 and dHash at most 10) hold on real copies;
- the cost of the archive-only rule (ADR-0016, "Consequences"): how many named earlier copies
  have no image capture with a matching digest, how many have only a page capture or a declared
  date, and how many cannot be cited because their page was not fetched;
- how often an original picture gets `LOCAL_EDIT` from an archived edited variant (ADR-0016
  section 3, known risk);
- keyframes of a real phone video panning across distinct scenes (B-070, left from M2-08).

It also records one real CDX answer and, with a key, one TinEye answer as fixtures (cloud
sessions cannot reach `web.archive.org` or `api.tineye.com`), and checks the IPTC terms the
skill uses against the published vocabulary (B-057, not reachable from M3-11's session).

Changing a threshold is out of scope: the numbers go to M4-00 (or a rules task) as input.

## Prerequisites

- The repository at `main` on the Windows machine, with `uv sync` run once and these merged:
  - M3-12: quarter turns and mirrors in `match.py`;
  - M3-13: the provenance rule fixes B-097, B-100, B-101, B-102;
  - M3-18: area resampling and a tone-mapped fallback in `match.py`;
  - PR #72: the key-fragment test fix (the `windows` workflow is red without it).

  exiftool and ffmpeg installed as in M2-08 (`doctor.py` exits 0). The `windows` workflow
  re-run on that `main` and linked under "Windows check" above (Claude triggers it after
  M3-18 merges).
- Network on the Windows machine. The Wayback Machine (`web.archive.org`) must be reachable:
  open <https://web.archive.org/cdx/search/cdx?url=example.com&limit=1&output=json> in a
  browser; it should show a small JSON list.
- Docker for the Linux run (`docs/dev/validation/README.md`, "Linux run with private inputs").
  The Linux run replays the Windows run's recorded responses with no network (step 4), so the
  two platforms compare the code on the same web answers, not two moments of a changing web.
- Optional for step 3: a TinEye API key (prepaid, about USD 200 per 5,000 searches) or a Google
  Cloud Vision key (first 1,000 a month free, then about USD 3.50 per 1,000). Set it in the
  terminal only (step 3 reads it without echo, so it stays out of the shell history), never in
  a file of the repository or a message to a Claude session.
- Inputs, all in the git-ignored `validation-media/M3-08/` (`docs/dev/validation/README.md`,
  "Local test media"):

  | ID | Input | How to obtain |
  |---|---|---|
  | C1 ... C5 (to C10) | One folder per case, `validation-media/M3-08/C<n>/`, holding the circulating copy as `subject.<ext>`, and later the results files (step 2.3) | Five to ten published fact-checks of recycled media (AFP Fact Check, Full Fact, Reuters Fact Check, or similar). Each must name an **earlier copy with a URL and a date** (a news agency picture, a news article, Flickr, Wikimedia Commons, a stock site). Take the copy the fact-check itself reproduces (without its "false" stamp or frame), or the circulating copy from a public post by a public account the fact-check links; never a screenshot of the fact-check page, and never a post by a private individual (the results link only the fact-check). Prefer at least: one copy the fact-check says is cropped or resized; one whose earlier page is old (before 2015); one video (step 2 works on its keyframes; the earlier copy must be a picture: a news photo, or the earlier video's thumbnail); one edited picture whose original the fact-check links (used again in step 5). No minors as the subject (crowd scenes are allowed), no graphic content |
  | O1 (optional) | `validation-media/M3-08/O1/subject.<ext>`: the **original** of the edited case, as published by its source | The original the fact-check links (step 5) |
  | V2 | `validation-media/M3-08/V2.mp4` (or `.mov`): a phone video of 30-60 s panning across 3-5 clearly distinct scenes, with a short pause on each | The maintainer's own phone. It is private: Linux only through the local container, and Claude sessions do not open its frames |

  Note for each case, in a local file next to the inputs (not committed): the fact-check URL,
  the claim that circulated (with its date or "posted on <date>" when it claims to be new), the
  earlier copy the fact-check names (page URL, picture URL if known, date), and what the
  fact-check says about the relation (same picture, crop, mirrored, edited).

## Conventions

- Commands are written on one line with forward slashes: they run unchanged in PowerShell, Git
  Bash and bash. Where the shells differ, both forms are given.
- `<run>` is the run directory that `board.py init` prints on its `run:` line, `<case>` the
  case folder (`validation-media/M3-08/C1`), `S` the scripts folder
  `skills/is-it-really-real/scripts`, spelled out in full below.
- Runs go under `irr-runs/` (git-ignored). The HTTP cache of every run is `irr-runs/.irr-cache/`;
  keep it until the Linux run (step 4) has replayed it. Cache entries are replaced once older
  than their lifetime (7 days for archive answers, 24 hours for `robots.txt`), so a case run
  again on Windows days later changes what the earlier run replays: replay each case on Linux
  soon after its Windows run, and do not repeat a Windows run in between.
- Two helpers are saved once from the blocks in the appendix: `irr-runs/m3_08_tables.py`
  (read-only: prints the result rows of a run) and `irr-runs/m3_08_record.py` (step 7: sends
  the recording requests and writes `irr-runs/recordings/`).
- `irr-runs/m3_08_tables.py` changed in M3-18 (a `tone` column in the match table): save it
  again from the appendix before the run, even if an older copy exists.

## Steps

### 1. Smoke test on Windows

```powershell
uv run skills/is-it-really-real/scripts/doctor.py
uv run python scripts/dev/run_case.py cases/ooc-0001
```

`doctor.py` exits 0; the case prints `ooc-0001 [main]: OUT_OF_CONTEXT: ok` and
`ooc-0001 [claim-after-capture]: UNVERIFIED: ok`.

### 2. Each case in manual mode (Windows, live)

Repeat 2.1 to 2.8 for each case.

**2.1 Board, claim, intake.**

```powershell
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject validation-media/M3-08/C1/subject.jpg --context "M3-08 C1: <the claim that circulated, neutral>"
uv run skills/is-it-really-real/scripts/board.py claim add --run <run> --kind time --text "The picture was taken on <claimed date>." --value '{"start": "<date>T00:00:00Z", "end": "<date>T23:59:59Z"}'
uv run skills/is-it-really-real/scripts/intake.py --run <run>
```

- The claim is the time the circulating post claims, as a whole day in UTC; when the post says
  "today" or "yesterday", use the date of the post. For a claimed event of several days, use
  the first and last day. The claim prints `C1`.
- In PowerShell, the `--value` JSON needs its inner quotes escaped:
  `--value '{\"start\": \"2024-05-17T00:00:00Z\", \"end\": \"2024-05-17T23:59:59Z\"}'`
  (PowerShell 5) or as above (PowerShell 7.3 and later, and bash).

**2.2 Search links.**

```powershell
uv run skills/is-it-really-real/scripts/revsearch.py links --run <run>
```

It prints `file to upload (no metadata): search/upload/<sha8>.jpg` and the engines' pages.
Upload **that** file (inside `<run>`), not the subject, to Google Lens, Bing Visual Search,
Yandex Images (where it is reachable) and TinEye in a browser. For a video, it is the first
keyframe.

**2.3 Results files.** One file per engine in the case folder, `<case>/google-lens.txt`,
`<case>/bing.txt`, `<case>/yandex.txt`, `<case>/tineye.txt`, and one more,
`<case>/factcheck.txt`, for the copies the fact-check names. UTF-8, one result per line,
`PAGE_URL<TAB>IMAGE_URL`, in the engine's order, **at most 25 lines per file**: `fetch.py` takes
at most 50 URLs per call, and each line is two.

```text
# google-lens, searched 2026-11-03
https://www.example-news.org/2016/article	https://cdn.example-news.org/photos/2016/flood.jpg
https://...	https://...
```

- The image URL is the address of the picture on that page (right-click on the picture, "Copy
  image address"). `fetch.py` downloads only image URLs given here; a line with a page and no
  image URL gives no match. Prefer the publisher's own image address over a resized CDN preview
  when the page offers both.
- Up to ten results per engine are enough. `factcheck.txt` holds every copy the fact-check
  names, whether or not an engine returned it; the results record which engines returned it.
- An engine with no usable result gets no file (skip its import and fetch below).
- Skip result pages of social networks that need a login (they give no picture to fetch).

**2.4 Import, fetch, match, first-seen.**

Import and fetch each results file on its own (`<engine>` is `google-lens`, `bing`, `yandex`,
`tineye`, and `manual` for `factcheck.txt`), then match every fetch output in one call:

```powershell
uv run skills/is-it-really-real/scripts/revsearch.py import --run <run> --engine google-lens --results validation-media/M3-08/C1/google-lens.txt --out search/revsearch-google-lens.json
uv run skills/is-it-really-real/scripts/fetch.py --run <run> --candidates search/revsearch-google-lens.json --top 25 --out fetch/fetch-google-lens.json
uv run skills/is-it-really-real/scripts/revsearch.py import --run <run> --engine manual --results validation-media/M3-08/C1/factcheck.txt --out search/revsearch-factcheck.json
uv run skills/is-it-really-real/scripts/fetch.py --run <run> --candidates search/revsearch-factcheck.json --top 25 --out fetch/fetch-factcheck.json
uv run skills/is-it-really-real/scripts/match.py --run <run> --fetch fetch/fetch-google-lens.json --fetch fetch/fetch-bing.json --fetch fetch/fetch-yandex.json --fetch fetch/fetch-tineye.json --fetch fetch/fetch-factcheck.json --out match/match.json
uv run skills/is-it-really-real/scripts/firstseen.py --run <run> --match match/match.json --out timeline/firstseen.json
```

(the first pair repeated for `bing`, `yandex` and `tineye`; pass `match.py` only the
fetch outputs that exist: a missing one is an error, exit 2). A copy that several files list is fetched and matched once per file; that
is expected.

Note the wall-clock time of each `fetch.py` and of `firstseen.py` (one request per second per
host). `firstseen.py`'s summary shows `archive: cdx`; `availability_only` means the CDX
server failed for at least one candidate (rerun later; if it persists, record it).

**2.5 Result rows.**

```powershell
uv run python irr-runs/m3_08_tables.py <run>
```

It prints the match rows (class, relation, PSNR, tone map, inliers, overlap, local difference,
hash distances), the timeline rows with their pointers (`/result/candidates/<i>`, sorted by
`archived_at`, so not in match order), the earliest copy, and once evidence exists, the
evidence items with their gate tags and the verdict.

**2.6 Evidence.** Identify the copy (or copies) the fact-check names among the match and
timeline rows: find its image URL in the match table, then its `id` in the timeline
table. Cite each timeline row whose class is `identical`,
`recompressed`, `resized`, `crop` or `near_duplicate`, whose `archive_status` is `found` and
whose `archived_at` is more than 24 hours before the claim's start (the `EARLIER_COPY` margin,
`docs/EVIDENCE-RULES.md` section 7), and the named copy's row in any case. A named
copy of class `different` or `undecodable` has no timeline row (`firstseen.py` dates only the
other classes) and cannot be cited: record its class.

```powershell
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target C1 --direction contradicts --kind computed --strength 20 --family firstseen --file timeline/firstseen.json --pointer /result/candidates/<i> --why "<page domain> holds this picture, archived <archived_at>."
```

The line it prints ends with the gate tags of the item (`gates EARLIER_COPY,NEAR_DUP`, or
fewer). A refusal (exit 2) that says the evidence "has no derivable origin: no source at
/result/candidates/<i>" is a copy whose page was not fetched (ADR-0016, "Consequences"): note it
in the archive-cost table ("citable" = no).

When the named copy has no digest-matched capture but its page states a date, also add the
date as `read` evidence, quoting the date line from the page's visible text (the `.txt` under
`<run>/pages/` named by the `text` field of the page's item in its `fetch/fetch-<engine>.json`):

```powershell
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target C1 --direction contradicts --kind read --strength 10 --file pages/<name>.txt --quote "<the date as written on the page>" --why "The page states it was published on <date>."
```

**2.7 Verdict.**

```powershell
uv run skills/is-it-really-real/scripts/board.py rank --run <run>
uv run skills/is-it-really-real/scripts/board.py verdict --run <run>
uv run python irr-runs/m3_08_tables.py <run> validation-media/M3-08/C1/tables-windows.md
```

The helper writes the file itself, in UTF-8 (a PowerShell 5 redirect would write UTF-16 and
make the step 4 comparison fail on every line).

**2.8 Fill in** the cases, thresholds and archive-cost tables for this case.

**2.9 Backlog questions (B-096, B-098, B-099, B-101).** The helper's last sections print what
B-096, B-098 and B-101 need. For B-099, when the case has two or more fetch outputs, date the copies again
without the fetch output that holds the earliest copy (the `fetch` path of its match row):

```powershell
uv run skills/is-it-really-real/scripts/match.py --run <run> --fetch <every fetch output except that one> --out match/match-b099.json
uv run skills/is-it-really-real/scripts/firstseen.py --run <run> --match match/match-b099.json --out timeline/firstseen-b099.json
uv run python irr-runs/m3_08_tables.py <run>
```

The helper then prints the earliest copy of both timeline files. When `timeline/firstseen.json`
has none (`-`), or its copy is in every fetch output, skip the rerun and note why. When the copy is in
several outputs, leave out all of them. Cite nothing from these two files, and do not repeat
this step on Linux. Fill in the backlog table.

### 3. API mode on at least two cases (optional, needs a key)

Only on cases already run in step 2, in a **new** run each (repeat 2.1, then):

```powershell
$env:IRR_TINEYE_API_KEY = Read-Host -MaskInput "TinEye key"
uv run skills/is-it-really-real/scripts/revsearch.py api --run <run> --engine tineye --allow-upload --limit 25 --out search/revsearch-tineye.json
Remove-Item Env:IRR_TINEYE_API_KEY
```

```bash
read -rs -p "TinEye key: " IRR_TINEYE_API_KEY && export IRR_TINEYE_API_KEY && echo
uv run skills/is-it-really-real/scripts/revsearch.py api --run <run> --engine tineye --allow-upload --limit 25 --out search/revsearch-tineye.json
unset IRR_TINEYE_API_KEY
```

(`Read-Host -MaskInput` needs PowerShell 7. In PowerShell 5, read the key as a secure string
instead, or use Git Bash:
`$k = Read-Host -AsSecureString "TinEye key"; $env:IRR_TINEYE_API_KEY = [System.Net.NetworkCredential]::new('', $k).Password; Remove-Variable k`.)
`--limit 25` keeps one fetch call within its 50 URLs.

For Cloud Vision, set `IRR_GOOGLE_VISION_API_KEY` and use `--engine vision --out
search/revsearch-vision.json`. `--allow-upload` sends the metadata-free copy
`search/upload/<sha8>.jpg` to the engine: give it knowingly, only for published media. Then 2.4
from `fetch.py` on, with `--candidates search/revsearch-tineye.json` (or `-vision`), `--top 25`
and `--out fetch/fetch-api.json`, `match.py` with that one `--fetch`, and 2.5 to 2.7. Note the searches used and their cost.

### 4. Linux replay of every run (local container, no network)

Build the image of `docs/dev/validation/README.md` ("Linux run with private inputs") with this
warm-up instead of the README's three `uv run` lines, because the M3 scripts have their own
dependencies (OpenCV for `match.py`) and the container has no network. `doctor.py` still runs
for real, so the build checks exiftool and ffmpeg:

```dockerfile
RUN uv run skills/is-it-really-real/scripts/doctor.py \
 && for s in intake board revsearch fetch match firstseen keyframes; do \
      uv run skills/is-it-really-real/scripts/$s.py --help > /dev/null || exit 1; done
```

Start it with the Windows runs mounted read-only as well (Git Bash; elsewhere `$PWD` for
`$(pwd -W)`):

```bash
MSYS_NO_PATHCONV=1 docker run --rm -it --network none \
  --mount "type=bind,src=$(pwd -W)/validation-media,dst=/work/validation-media,readonly" \
  --mount "type=bind,src=$(pwd -W)/irr-runs,dst=/work/win-runs,readonly" \
  --mount "type=bind,src=$(pwd -W)/irr-runs/linux,dst=/work/irr-runs" \
  -e IRR_OFFLINE=1 -e IRR_HTTP_FIXTURES=/work/win-runs/.irr-cache \
  irr-validate:local bash
```

Inside, for each case, the commands of 2.1 (bash quoting), 2.4 with `--offline` added to every
`fetch.py` and to `firstseen.py`, and 2.6 and 2.7 (without 2.7's helper line, which runs on
the host) with the same evidence. Step 2.2 and the
manual search are not repeated: `import` reads the same results files. For API runs, run
`revsearch.py api` with `--offline` and the same arguments; it still asks for a key before it
looks at the cache, so set a dummy one first (`export IRR_TINEYE_API_KEY=offline-replay`;
request headers are not part of the cache key and nothing is sent offline). Then, on the host:

```bash
uv run python irr-runs/m3_08_tables.py irr-runs/linux/<run> validation-media/M3-08/C1/tables-linux.md
diff validation-media/M3-08/C1/tables-windows.md validation-media/M3-08/C1/tables-linux.md
```

(`Compare-Object (Get-Content a) (Get-Content b)` in PowerShell.)

- Expected identical: every class, relation, PSNR, inlier count, overlap, local-difference area,
  hash distance, `archive_status`, `archived_at`, gate tag and the verdict. Expected to differ:
  the `wayback:` value on the helper's firstseen line (always `offline` in a replay), and keyframe-based
  numbers of a video, slightly (ffmpeg builds differ; M2-08).
- A difference that follows from an answer the cache does not keep is expected, not a finding.
  Only 2xx, 3xx, 404 and 410 answers are cached, so:
  - a page or image that answered 403, 429 or 5xx on Windows is an offline miss on Linux;
  - a `robots.txt` that answered 401, 403 or another uncached 4xx on Windows counted as "no
    rules" there, but is an offline miss on Linux, so **every** URL of that host reads
    `unavailable` on Linux; a `robots.txt` that answered 5xx or a persistent 429, or whose
    request failed (a network or TLS error), gives `robots_disallowed` on Windows and
    `unavailable` on Linux.

  Before calling a fetch difference a finding, look up the host's `robots.txt` and the item's
  own URL in `network.requests` (`status`) of the Windows `fetch/fetch-<engine>.json`, and
  compare the item's `outcome` in both files.
- An offline miss of `revsearch.py api` on Linux for a still image means the upload copy's bytes
  differ between the platforms (the cache key includes the request body): a finding. Record the
  Pillow version of the script environment on both platforms (the `revsearch` envelope does not
  record it): `uv export --script skills/is-it-really-real/scripts/revsearch.py` lists it as
  `pillow==<version>`. That is a fresh resolution, which can differ from the cached environment
  the run used; when the two platforms disagree, say so in the notes rather than as a finding.
  For a video it is expected: the upload copy is the first keyframe, whose bytes differ between
  ffmpeg builds.

### 5. `LOCAL_EDIT` risk (the edited case, if available)

No edited case with a fetchable original was found when the inputs were prepared (2026-11-02):
every candidate's original was gone, behind a login, or on a host that fails TLS. Record step 5
as not run unless one turns up.

For the case whose circulating copy is an edit of an original the fact-check links:

- **5a, the circulating edit as subject** (already run in step 2): if the archived original is
  matched as `edited` and archived earlier than any unedited copy, and no unedited copy is
  `unavailable` (M3-13: a failed lookup withholds `LOCAL_EDIT`), cite its row with `--target
  H:manipulated --direction supports` (same command as 2.6, `--why` adapted). Expected: gate
  `LOCAL_EDIT`, verdict `MANIPULATED` (EVIDENCE-RULES 8.3: integrity `MANIPULATED` comes before a
  contradicted claim, so an `EARLIER_COPY` on C1 shows as a secondary finding).
- **5b, the original as subject (O1)**: a new run with `O1/subject.<ext>`, the same results
  file, steps 2.1 and 2.4 to 2.7, citing each `edited` row with `--target H:manipulated
  --direction supports`. A `LOCAL_EDIT` gate here tags a genuine original as manipulated: that
  is the risk ADR-0016 names. Record it in the `LOCAL_EDIT` risk table whatever the outcome.

Also note any pair the fact-check calls edited that `match.py` classes `different` with two or
more changed regions (ADR-0016 section 1: two separate pastes are never `edited`).

### 6. Keyframes repeat (B-070)

```powershell
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject validation-media/M3-08/V2.mp4 --context "M3-08 V2 keyframes"
uv run skills/is-it-really-real/scripts/intake.py --run <run>
```

Open `<run>/intake/intake.md` (line `keyframes`) and `<run>/intake/keyframes/<sha8>/keyframes.json`
(`frames[*].pts_s`, `frames[*].reason`, `capped`), and the maintainer looks at the PNGs in that folder (a Claude session does not open them: the video is private). In the 2026-11-04 run the maintainer allowed the local Claude session to process the video and view its frames; it stays off public access.
On Linux, the same two commands inside the container (videos keep keyframes there; ffmpeg is in
the image).

### 7. Fixture recording (Windows, network)

Pick a case whose named copy is `found`, and the index of its **image** item in the fetch
output that holds it, `<run>/fetch/fetch-<engine>.json` (`result.items[<i>]`, `kind` `image`;
the command below uses `fetch-factcheck.json`). Then:

```powershell
uv run python irr-runs/m3_08_record.py <run>/fetch/fetch-factcheck.json <i>
```

To also record one TinEye answer for that picture's URL, set the key as in step 3 (a sandbox
key if TinEye offers one, else one paid search) and add `--tineye` after `<i>`: without that
argument the helper sends nothing to TinEye, even with a key in the environment. It writes
`irr-runs/recordings/cdx/` (two answers: the digest-filtered query `firstseen.py` sends, and the
unfiltered one) and `irr-runs/recordings/tineye/`. To record again, delete
`irr-runs/recordings/` first (a cached answer is not re-recorded).

Check each `.json` and `.body` before handing them over: no key or account identifier in
`request_url`, `url` or the body; no links to posts or pages of private individuals in the
TinEye body (trim those matches, or pick another picture); `recorded_at` plausible; bodies
small. They are committed by
the task that adds tests reading them, not by this runbook (`tests/fixtures/http/README.md`,
"Recording").

### 8. IPTC term check (B-057)

Open <https://cv.iptc.org/newscodes/digitalsourcetype/> in a browser and fill in the IPTC table
below: for each term the skill uses, whether the vocabulary lists it (and under exactly this
spelling), whether it is retired, and its definition in a few words when it differs from the
skill's reading. Also note any term on the page that the table lacks and that mentions AI or
"trained", "algorithmic" or "synthetic".

## What to check

- **Step 1:** both lines `ok`; `doctor.py` exit 0.
- **Cases (step 2):**
  - a case whose named copy is `found` with `archived_at` more than 24 hours before the claim's
    start, and of a `NEAR_DUP` class, gives `gates EARLIER_COPY,NEAR_DUP` on its item and
    `verdict OUT_OF_CONTEXT`, deciding gate `EARLIER_COPY` (pass);
  - a case where no cited row gets `EARLIER_COPY` (the named copy not `found`, and no other
    copy archived early enough) gives `UNVERIFIED`: the expected cost of the archive-only
    rule, not a failure. Record why the named copy did not give it (`none`,
    `digest_mismatch`, `unavailable`, page not fetched, class `different`), and whether another
    copy gave `EARLIER_COPY` instead;
  - any `OUT_OF_CONTEXT` resting on a copy that is not the picture (a wrong match) is a failure:
    look at the candidate picture under `<run>/pages/images/` before accepting it;
  - whether the engines returned the named copy at all (compare `factcheck.txt` with the
    engines' files).
- **Thresholds (step 2.5):** for every copy the fact-check names, class and numbers. Count the
  genuine copies (same picture by the fact-check) that are `different`, or below 30 dB with
  relation `same_size`/`scaled`, or below 28 dB with relation `similarity`, and why (mirrored, a frame or caption added,
  heavy crop, colour filter, a video thumbnail). Note the PSNR of genuine copies to see how far
  they sit above the thresholds, and any unrelated picture classed above `different` (a false
  match). A copy turned by a quarter turn or mirrored is aligned since M3-12 (`quarter_turns`
  1-3, `mirrored` true): record each one, and any such genuine copy still
  `different`. Since M3-18 a pair without a pixel class is compared again after area
  resampling and with a global tone map (`tone` column: gain/offset, `-` when no map was used):
  record each genuine copy matched through a fallback (a tone map, or a relation `similarity`
  with scale below 0.75), and any unrelated picture that reaches a pixel class.
- **Backlog questions (step 2.9):**
  - B-096: rows whose image URL is not listed in their page's `image_urls`, for genuine copies
    (the cost of requiring it) and for unrelated pictures (the risk of not requiring it);
  - B-098 (videos): near-duplicate candidates of different keyframes in one match record;
  - B-099: whether the earliest copy changes when one fetch output is left out;
  - B-101 (ADR-0018): a tie for the earliest copy between copies that differ (often one image
    embedded on several pages) leaves no earliest copy, hence no `ORIGIN_TRACED` or
    `ORIGIN_AI`; count such ties.
- **Archive cost (step 2.5):** for every named copy: image capture with a matching digest
  (`archive_status found`), only another digest (`digest_mismatch`: the archive stored other
  bytes under that URL), none, or unavailable; `page first archived`; the declared date and its
  source; whether its page was fetched (citable).
- **API mode (step 3):** whether the API returned the named copy, how many candidates, the cost,
  the verdict, and whether the TinEye crawl dates are earlier or later than `archived_at`.
- **Linux (step 4):** identical rows; differences explained as in step 4 or recorded as
  findings.
- **`LOCAL_EDIT` (step 5):** 5a gives `LOCAL_EDIT`; 5b's outcome recorded either way.
- **Keyframes (step 6):** every distinct scene has a keyframe (`first` for the opening one,
  `scene` for each later one, `pts_s` near the change); `fill` frames between scenes are
  allowed (they sample a long scene) and are counted, but a scene seen only through a `fill`
  frame, or two near-identical keyframes, is a finding; `capped` false; the same count and
  times on Linux. B-070 passes when each scene change yields a `scene` keyframe.
- **Fixtures (step 7):** files present, secrets check passed.
- **IPTC (step 8):** every term listed under the skill's spelling; any difference is a finding.

## Results (filled in by the maintainer)

Run on 2026-11-04 by the maintainer with a local Claude session, `main` at `3d92972`. Engine
searches (step 2.2) were done in the maintainer's Chrome by Claude in Chrome, uploading the
run's metadata-free copy: TinEye, Bing Visual Search and Google Lens; Yandex was not searched (it
was not reachable without a VPN). Results files list page and picture addresses as
the engines and pages gave them; social posts (login, private accounts) were left out. The
maintainer checked every cited copy by eye against the subject.

Cases:

| Case | Platform | Fact-check (link) | Media | Claimed time (C1) | Named copy: class | Named copy: `archive_status` (`archived_at`) | `EARLIER_COPY`? | Verdict (confidence) | Deciding gates | Engines found the named copy? | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | Windows | [Full Fact, 2025-01-21](https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/) | image, 918x508 screenshot, a crop of a 6616 px agency photo | 2025-01-15 to 2025-01-16 | `crop` 32.86 dB (area-reduced fallback; 26.4 dB before M3-18); the agency's watermarked preview `different` | `found` (2021-05-21T08:08:46Z) | yes (2 sites) | `OUT_OF_CONTEXT` (high) | `EARLIER_COPY` | TinEye yes (1st), Lens yes (1st), Bing no | yes | 21 candidates: 13 `crop`, 8 `different`; 3 copies matched only through the tone fallback (gain about 1.17, offset about 16) |
| C1 | Linux | | | | same | same | yes (1 site) | `OUT_OF_CONTEXT` (medium) | `EARLIER_COPY` | | yes | The third cited copy is `crop` on Windows (tone fallback, 29.69 dB) and `different` on Linux (19.12 dB): see "Linux" below |
| C2 | Windows | [Snopes, 2016-10-07](https://www.snopes.com/fact-check/daytona-international-speedway-flooded/) | image, 474x246, a crop from a post | 2016-10-06 to 2016-10-07 | not fetched: the picture host's `robots.txt` disallows the project (pre-screen without it: `near_duplicate`) | no row (pre-screen: found only from 2026-01-18) | yes, through an engine copy archived 2011-01-28 | `OUT_OF_CONTEXT` (medium) | `EARLIER_COPY` | all three | yes | Expected `UNVERIFIED`. The named page's date added as `read`. 10 of 11 `crop` rows (9 pictures; one is listed under http and https) through the tone fallback (gains 0.51-0.93: the circulating rendering lifts the blacks) |
| C2 | Linux | | | | same | same | yes | `OUT_OF_CONTEXT` (medium) | `EARLIER_COPY` | | yes | 2 copies are offline misses (expected) |
| C3 | Windows | [Snopes, 2024-10-10](https://www.snopes.com/fact-check/hurricane-milton-from-space/) | image, 816x1280, the post's own file | 2024-10-07 to 2024-10-09 | nasa.gov `different` (tone map 31.2 dB, rejected: ORB inliers in 3 of 4 grid cells); Earth Observatory `different` (12.5 dB, a non-linear rendering); its old address not fetched (`robots.txt`) | no rows | yes, through engine copies archived 2016-08-16 and 2024-08-25 | `OUT_OF_CONTEXT` (high) | `EARLIER_COPY` | no | yes | Expected `UNVERIFIED` on merged code. The earliest copy (archived 2015-04-02, turned 180 degrees, tone-mapped) is on a page that refuses the fetch: not citable. Both NASA pages' dates added as `read` |
| C3 | Linux | | | | same | same | yes | `OUT_OF_CONTEXT` (high) | `EARLIER_COPY` | | yes | 1 copy is an offline miss (expected) |
| C4 | Windows | [Snopes, 2023-12-11](https://www.snopes.com/fact-check/indonesian-volcano-eruption/) | video, 576x720, 29.9 s, 3 keyframes | 2023-12-03 to 2023-12-04 | YouTube thumbnail `different` (no keyframe near its frame); the other named pictures `different` (other photos) | no rows | yes, through an engine copy of keyframe 0 (`resized` 35.6 dB) archived 2023-05-12 | `OUT_OF_CONTEXT` (medium) | `EARLIER_COPY` | no | yes | Expected `UNVERIFIED`. Engines searched with the first keyframe; Bing returned only video pages, no picture (no file) |
| C4 | Linux | | | | same | same | yes | `OUT_OF_CONTEXT` (medium) | `EARLIER_COPY` | | yes | 1 copy is an offline miss (expected) |
| C5 | Windows | [Snopes, 2016-01-05](https://www.snopes.com/fact-check/six-flags-flooding-photo/) | image, 678x469, turned 90 degrees | 2016-01-01 to 2016-01-05 | `crop`, `quarter_turns` 1, 51.85 dB | `found` (2010-09-28T17:17:42Z) | no: the page answers 403, so the copy has no derivable origin | `UNVERIFIED` | - | no (TinEye 1 page reusing the fact-check's image, `robots.txt` disallows it; Bing and Lens only the fact-check) | yes | As expected: an archived image that cannot be cited |
| C5 | Linux | | | | same | same | no | `UNVERIFIED` | - | | yes | TinEye's file: every URL an offline miss, and `fetch.py` stops with an error; replayed with `factcheck.txt` only: identical |
| C6 | Windows | [Lead Stories, 2025-06-16](https://leadstories.com/hoax-alert/2025/06/fact-check-no-kings-san-francisco-golden-gate-david-attenborough.html) | image, 373x447, a crop from a post | 2025-06-14 | `crop` 31.76 dB | `none` | yes, through an engine copy archived 2022-10-02 | `OUT_OF_CONTEXT` (medium) | `EARLIER_COPY` | Lens yes (2nd); TinEye and Bing no | yes | Expected `UNVERIFIED` unless an engine found an archived copy: Bing did. The named page's caption date added as `read` |
| C6 | Linux | | | | same | same | no | `UNVERIFIED` | - | | expected difference | The cited copy's host answered 400 to `robots.txt` on Windows (counted as no rules), which the cache does not keep: an offline miss on Linux |

API mode:

| Case | Platform | Engine | Searches (cost) | Candidates | Named copy among them? | Verdict | Notes |
|---|---|---|---|---|---|---|---|
| - | Windows | - | - | - | - | - | Not run: the maintainer's Cloud Vision key did not work on 2026-11-04, and there is no TinEye key |
| - | Linux (replay) | - | - | - | - | - | Not run |

Thresholds (every copy a fact-check names; one row per copy, Windows numbers; Linux only where
it differs):

| Case | Copy (domain) | Relation (fact-check) | Class | Relation (match) | PSNR dB | Tone (gain/offset) | Inliers | Overlap | Local diff area | pHash / dHash | Below threshold or `different`? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | aljazeera.com | same photo, cropped | `crop` | similarity | 32.86 | - | 749 | 0.8144 | - | 12 / 10 | no | area-reduced fallback (scale below 0.75) |
| C1 | media.gettyimages.com | same photo | `different` | similarity | 18.79 | - | 564 | 0.6601 | - | 24 / 24 | yes | watermarked preview |
| C2 | hips.hearstapps.com | same photo, cropped | not fetched | - | - | - | - | - | - | - | - | `robots.txt` |
| C3 | nasa.gov | same photo, turned 180 degrees and cropped | `different` | - | - | - | - | - | - | 28 / 42 | yes | tone map `crop` 31.2 dB rejected by the ORB spread rule (3 of 4 cells) |
| C3 | assets.science.nasa.gov | same photo, other rendering | `different` | similarity | 12.48 | - | 426 | 0.3229 | - | 26 / 17 | yes | non-linear rendering, 8.8 % clipped: the trimmed tone fit leaves 4 regions |
| C3 | eoimages.gsfc.nasa.gov | same bytes as above | not fetched | - | - | - | - | - | - | - | - | `robots.txt` |
| C4 | i.ytimg.com | a frame of the same video | `different` | - | - | - | - | - | - | 28 / 24 | yes | no keyframe near the thumbnail's frame |
| C5 | i.dailymail.co.uk | same photo (circulating copy turned 90 degrees) | `crop` | similarity | 51.85 | - | 1344 | 0.9756 | - | 30 / 43 | no | `quarter_turns` 1 |
| C6 | ca-times.brightspotcdn.com | same photo | `crop` | similarity | 31.76 | - | 478 | 0.8014 | - | 16 / 12 | no | |

Summary: genuine named copies `different` or below their PSNR threshold: 4 of 7 fetched (C1
watermarked preview, C3 both NASA copies, C4 thumbnail); 2 more named copies were not fetched
(`robots.txt`). Unrelated pictures classed above `different`: 0. Engine copies of the same photo
classed `different` (not named; input for M4-00): C1 7 (13.2-19.7 dB; some recoloured or
recropped), C3 5 (about 22.5 dB with a 0.4-1 degree rotation: possibly a neighbouring frame of
the same ISS sequence), C6 1 (no alignment although ORB at any angle finds about 800 inliers).

Archive cost (every named copy):

| Case | Copy (domain) | Image capture with matching digest (`archive_status`, `archived_at`) | Page first archived | Declared date (source) | Page fetched (citable)? | Notes |
|---|---|---|---|---|---|---|
| C1 | aljazeera.com | `found`, 2021-05-21T08:08:46Z | 2021-05-20T06:12:05Z | 2021-05-20 (jsonld_date_published) | yes | |
| C1 | gettyimages.co.uk | no row (`different`) | - | - | no (http_error) | |
| C2 | hips.hearstapps.com | no row (not fetched) | - | 2009-05-21 (page text and jsonld) | page yes, picture no | `read` evidence |
| C3 | nasa.gov | no row (`different`) | - | 2015-04-01 (page text) | yes | `read` evidence |
| C3 | Earth Observatory (both addresses) | no row (`different`; old address not fetched) | - | 2015-03-31 (caption) | yes | `read` evidence |
| C4 | i.ytimg.com | no row (`different`) | - | - | yes | |
| C5 | i.dailymail.co.uk | `found`, 2010-09-28T17:17:42Z | - | - | no (page 403) | not citable |
| C6 | ca-times.brightspotcdn.com | `none` (from a `firstseen.py` run that stayed `availability_only`) | 2023-04-24T20:13:27Z | 2014-03-25 (jsonld; the URL and the text say May 2012); caption "May 24, 1987" | yes | `read` evidence |

Summary: named copies without a digest-matched image capture: 7 of 9. Of these, 1 has a known
page capture (C6; the others have no timeline row, so their pages were not looked up), 5 have a
declared date, and 6 were not fetched (2, `robots.txt`) or classed `different` (4). Not citable because the
page was not fetched: 2 of the 9 (C1's preview, and C5, whose capture from 2010 is lost that way).
Four of the five `OUT_OF_CONTEXT` verdicts rest on copies the engines found, not on the copy the
fact-check names.

Backlog questions (step 2.9; Windows only):

| Case | B-096: rows not on their page (genuine / unrelated) | B-098: near-duplicates of different keyframes | B-099: earliest copy, all fetch outputs / one left out | B-101: tie for the earliest copy | Notes |
|---|---|---|---|---|---|
| C1 | genuine 3 of 13 (among them the named copy: its page lists only resized variants of the address); unrelated 0 | - | aljazeera.com 2021-05-21 / none | no (one copy listed twice) | Left without it, the archived copies left are partial crops (`covers_subject` false); `EARLIER_COPY` would still hold |
| C2 | genuine 4 of 11; unrelated 0 | - | none (tie) / not rerun | **yes**: one picture under http and https, archived in the same second | B-101 compares the URLs as written |
| C3 | genuine 5 (2 `crop`, 3 `different`); unrelated 0 | - | dailymail.co.uk 2015-04-02 / none | no | |
| C4 | genuine 2 (an image page); unrelated 0 | none: near-duplicates only from keyframe 0 | imgur.com 2023-05-12 / none | no | |
| C5 | 1 (page refused) | - | dailymail.co.uk 2010-09-28 / not rerun (one output with candidates) | no | |
| C6 | genuine 7 (5 `crop`, and one picture classed `different` listed twice); unrelated 0 | - | globo.com 2022-10-02 / a 2026 copy (after the claim) | no | `EARLIER_COPY` rested on one engine's results |

`LOCAL_EDIT` risk:

| Case | Subject | Edited variant (domain, `archived_at`) | Earliest unedited copy (`archived_at`) | `LOCAL_EDIT`? | Verdict | Notes |
|---|---|---|---|---|---|---|
| - | circulating edit (5a) | - | - | - | - | Not run: no edited case with a fetchable original (2026-11-02) |
| - | original O1 (5b) | - | - | - | - | Not run |

No candidate in the six cases was classed `edited`.

Keyframes (B-070):

| Input | Platform | Duration, scenes | Keyframes (count) | `pts_s` | Reasons | `capped` | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|
| V2 phone video | Windows | 35.6 s, 5 scenes joined by pans | 4 | 0.0, 8.889, 17.777, 26.666 | first, fill, fill, fill | false | **no** | 2 of 5 scenes have a keyframe; one keyframe repeats scene 1 and one is a motion-blurred wall mid-pan. The highest scene score in the video is 0.20, under the 0.3 threshold, so no `scene` keyframe |
| V2 phone video | Linux | same | 4 | same | same | false | no | identical `pts_s`, reasons, pHash and dHash (ffmpeg 6.1.1 against 9.0.2); the PNG files' SHA-256 differ, as expected between ffmpeg builds |

Fixtures:

| Recording | Files | Service, date | Secrets check | Notes |
|---|---|---|---|---|
| CDX (digest and any) | `irr-runs/recordings/cdx/`, 2 answers of 99 bytes | web.archive.org, 2026-11-04 | passed | C1's named copy, earliest capture 2021-05-21 |
| TinEye | - | - | - | not recorded: no TinEye key |

IPTC terms (B-057), <https://cv.iptc.org/newscodes/digitalsourcetype/> (read as JSON on
2026-11-04, 20 concepts):

| Term | Used in | Listed under this spelling? | Retired? | Notes |
|---|---|---|---|---|
| `trainedAlgorithmicMedia` | `ai-metadata.json`, `source-types.json` (`ai_generated`, `ai_involved`) | yes | no | |
| `compositeWithTrainedAlgorithmicMedia` | `source-types.json` (`ai_involved`) | yes | no | |
| `digitalCapture` | `source-types.json` (`capture`, `capture_compatible`) | yes | no | |
| `computationalCapture` | `source-types.json` (`capture`, `capture_compatible`) | yes | no | |
| `minorHumanEdits` | `source-types.json` (`capture_compatible`) | yes | **yes, 2024-09-17** | finding: files written before then can still carry it |
| `algorithmicMedia` | ADR-0017 "Context" | yes | no | |
| `compositeSynthetic` | ADR-0017 "Context" | yes | no | |
| `compositeCapture` | ADR-0017 "Context" | yes | no | |
| `humanEdits` | ADR-0017 "Context" | yes | no | |
| `dataDrivenMedia` | ADR-0017 "Context" | yes | no | |
| `virtualRecording` | ADR-0017 "Context" | yes | no | the definition mentions generative AI |
| `screenCapture` | ADR-0017 "Context" | yes | no | |
| `negativeFilm` | ADR-0017 "Context" | yes | no | |
| `positiveFilm` | ADR-0017 "Context" | yes | no | |
| `print` | ADR-0017 "Context" | yes | no | |
| `algorithmicallyEnhanced` | ADR-0017 "Context" | yes | no | |
| `digitalCreation` | ADR-0017 "Context" | yes | no | |
| (terms on the page not listed above) | | | | `composite` (active; "any of which may or may not be generative AI"); `softwareImage` (retired 2022-06-14); `digitalArt` (retired 2024-09-17) |

Times (Windows, per case): `fetch.py` C1 77 s, C2 60 s, C3 114 s, C4 155 s, C5 4 s, C6 90 s (all
calls); `firstseen.py` C1 56 s, C2 47 s, C3 28 s, C4 12 s, C5 3 s, C6 101 s. In C2 and C6 the
first `firstseen.py` run reported `availability_only` (some CDX lookups failed); one rerun gave
`cdx` in C2 and fewer failures in C6.

Linux (step 4): the six cases replayed offline in the container (Ubuntu 24.04, no network,
`IRR_OFFLINE=1`, the Windows cache as fixtures).

- Every copy missing on Linux is on a host whose `robots.txt` answered 400 or 403 on Windows:
  counted as no rules there, but not cached, so an offline miss (expected, step 4). This is the
  whole C6 difference.
- **Finding:** `match.py`'s ORB and RANSAC results are not identical between the Windows and
  Linux builds of OpenCV 4.14.0. Inlier counts, residual rotation and PSNR drift (up to 1.3 dB)
  on most `similarity` copies, and one class changes: C1's third cited copy (`crop` through the
  tone fallback on Windows, `different` on Linux), which lowers C1's confidence. `scaled` and
  `same_size` copies are identical.
- When every URL of a results file is an offline miss, `fetch.py` stops with an error instead of
  writing `unavailable` items (C5).

Other observations:

- Picture addresses for Bing and Lens: their result views give page addresses but no picture
  addresses, so each page was opened and its picture picked by hand (C1 Bing: by the size Bing
  lists; C1 Lens and C2: by `match.py` itself, which drops pages whose picture it cannot class;
  C3-C6: by ORB feature matching alone, at least 25 inliers at any angle). Browser mode
  (ADR-0019) has the same gap: M3-19.
- In Git Bash, `--pointer /result/...` is rewritten into a Windows path: use PowerShell, or set
  `MSYS_NO_PATHCONV=1`.
- `firstseen.py`'s summary says "earliest copy: none archived" also when archived copies exist
  but none covers the whole subject.
- Engine addresses (`data/search-engines.json`, re-checked as M3-01 asked): Google Lens and
  TinEye open their upload forms; `https://www.bing.com/visualsearch` now redirects to a
  Microsoft product page, and the upload form is at `https://www.bing.com/images` (camera
  icon); Yandex was not opened.

## Follow-ups

Issues found and the tasks created for them (details in the spec's follow-ups):

- M3-19 [ARCH]: pictures for browser-mode hits that name only a page (before M3-17).
- B-105 keyframes on pans; B-106 cross-platform ORB results; B-107 http/https ties; B-109
  offline replay misses; B-110 IPTC terms; B-111 the Bing upload address - by: M4-00 or as
  each item says.
- B-108 `firstseen.py`'s summary wording - by: any.
- Not run here: API mode, the TinEye fixture and step 5 (`LOCAL_EDIT` risk); targets in the
  spec's follow-ups.

## Appendix: helper scripts

Save these two files once under `irr-runs/` (git-ignored). The first reads files only; the
second sends the requests of step 7 and writes `irr-runs/recordings/`.

`irr-runs/m3_08_tables.py`:

```python
"""Print the M3-08 result rows of one run, or write them (UTF-8) to the file given second.
Reads files only; standard library only."""

import json
import sys
from pathlib import Path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def cell(value: object) -> str:
    return "-" if value is None else str(value)


run = Path(sys.argv[1])
if len(sys.argv) > 2:
    sys.stdout = open(sys.argv[2], "w", encoding="utf-8", newline="\n")  # noqa: SIM115
else:
    sys.stdout.reconfigure(encoding="utf-8")  # URLs may hold non-ASCII text
match = load(run / "match" / "match.json").get("result", {})
timeline = load(run / "timeline" / "firstseen.json").get("result", {})
board = load(run / "board.json").get("result", {})
verdict = load(run / "report" / "verdict.json").get("result", {})

print("## match.py (threshold table)")
print(
    "| id | class | relation | rotation | turns | mirrored | PSNR dB | tone | inliers | overlap"
    " | covers | local diff area | pHash | dHash | keyframe | image URL |"
)
print("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
for c in match.get("candidates", []):
    a = c.get("alignment") or {}
    d = c.get("local_difference") or {}
    gain, offset = a.get("tone_gain", 1.0), a.get("tone_offset", 0.0)
    tone = "-" if (gain, offset) == (1.0, 0.0) else f"{gain}/{offset}"  # M3-18
    print(
        f"| {c['id']} | {c['class']} | {cell(a.get('relation'))} | {cell(a.get('rotation_deg'))} "
        f"| {cell(a.get('quarter_turns'))} | {cell(a.get('mirrored'))} | {cell(a.get('psnr_db'))} "
        f"| {tone} "
        f"| {cell(a.get('inliers'))} | {cell(a.get('overlap'))} | {cell(a.get('covers_subject'))} "
        f"| {cell(d.get('area'))} | {cell(c.get('phash_distance'))} | {cell(c.get('dhash_distance'))} "
        f"| {cell(c.get('keyframe'))} | {c['image_url'][:100]} |"
    )

print()
print(f"## firstseen.py (archive-cost table); wayback: {cell(timeline.get('wayback'))}")
print(f"earliest copy: {cell((timeline.get('earliest') or {}).get('candidate'))}")
print(
    "| pointer | id | class | archive_status | archived_at | page first archived"
    " | declared date (source) | page fetched |"
)
print("|---|---|---|---|---|---|---|---|")
for i, c in enumerate(timeline.get("candidates", [])):
    date = c.get("declared_published_at") or {}
    declared = f"{date['value']} ({date['source']})" if date else "-"
    print(
        f"| /result/candidates/{i} | {c['id']} | {c['class']} | {c['archive_status']} "
        f"| {cell(c.get('archived_at'))} | {cell(c.get('page_first_archived_at'))} "
        f"| {declared} | {'yes' if c.get('page_url') else 'no'} |"
    )
for path in sorted((run / "timeline").glob("firstseen*.json")):  # B-099 (step 2.9)
    first = load(path).get("result", {}).get("earliest") or {}
    print(
        f"earliest in {path.name}: {cell(first.get('candidate'))} {cell(first.get('archived_at'))}"
    )

print()
print("## backlog questions (step 2.9)")
fetches: dict = {}
print(
    "B-096, image URL listed on its page (yes / no / no page; capped: the page names more than 50; 50 are listed):"
)
for c in match.get("candidates", []):
    path = c["fetch"]["path"]
    fetched = fetches.setdefault(path, load(run / path).get("result", {}))
    items = [i for i in fetched.get("items", []) if i.get("candidate") == c.get("candidate")]
    pages = [  # the candidate's own page, found as match.py finds it
        i
        for i in items
        if i.get("kind") == "page"
        and i.get("found_on") is None
        and i.get("outcome") == "fetched"
        and i.get("final_url")
    ]
    urls = {c["image_url"]} | {
        u
        for i in items
        if i.get("kind") == "image"
        for u in (i.get("requested_url"), i.get("final_url"))
        if u
    }
    if not pages:
        listed = "no page"
    else:
        listed = "yes" if urls & set(pages[0].get("image_urls") or []) else "no"
        if listed == "no" and any("more image URLs" in str(n) for n in pages[0].get("notes") or []):
            listed = "no (capped)"
    print(f"- {c['id']} {c['class']}: {listed}")
near_dup = ("identical", "recompressed", "resized", "crop", "near_duplicate")
by_keyframe: dict = {}
for c in match.get("candidates", []):
    if c["class"] in near_dup and c.get("keyframe") is not None:
        by_keyframe.setdefault(c["keyframe"], []).append(c["id"])
print(f"B-098, near-duplicates by keyframe: {by_keyframe or '-'}")
whole = [  # copies that can be the earliest copy (ADR-0016 section 2)
    c
    for c in timeline.get("candidates", [])
    if c.get("archived_at")
    and c["class"] in ("identical", "recompressed", "resized", "crop")
    and (c["class"] != "crop" or c.get("covers_subject"))
]
if whole:
    first_at = min(c["archived_at"] for c in whole)
    tied = [c for c in whole if c["archived_at"] == first_at]
    copies = {
        json.dumps([c.get("page_url"), c["image_url"], c["attributions"], c["ai_statements"]])
        for c in tied
    }
    ids = ", ".join(c["id"] for c in tied)
    print(f"B-101, tie for the earliest copy: {'yes' if len(copies) > 1 else 'no'} ({ids})")
else:
    print("B-101, tie for the earliest copy: - (no dated whole copy)")

print()
print("## board evidence")
for e in board.get("evidence", []):
    print(
        f"- {e['id']} {e['kind']} {e['direction']} {e['target']} {e['file']}{e.get('pointer') or ''}"
        f" origin={e['origin']} gates={','.join(e.get('gate_tags') or []) or '-'}"
    )
if verdict:
    gates = [g["tag"] for g in verdict.get("deciding_gates") or []]
    print(
        f"verdict: {verdict.get('verdict')} ({verdict.get('confidence')}), deciding gates: {gates}"
    )
```

`irr-runs/m3_08_record.py` (run from the repository root):

```python
"""Record the CDX queries firstseen.py sends for one fetched image, and with `--tineye` one
TinEye answer (paid, sends the picture's URL), in the replay format of
tests/fixtures/http/README.md (M3-08 step 7). Usage: FETCH_JSON INDEX [--tineye]"""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path("skills/is-it-really-real/scripts").resolve()))

from irr_common.engines import tineye  # noqa: E402
from irr_common.http import HttpClient  # noqa: E402
from irr_common.wayback import cdx_query_url  # noqa: E402

fetch_json, index = Path(sys.argv[1]), int(sys.argv[2])
item = json.loads(fetch_json.read_text(encoding="utf-8"))["result"]["items"][index]
if item["kind"] != "image" or not item["sha1_base32"]:
    sys.exit(f"item {index} is not a fetched image")
url = item["final_url"]
out = Path("irr-runs/recordings")
# A fresh cache of its own: a cache hit is never written to record_dir.
cdx = HttpClient(out / "cache-cdx", record_dir=out / "cdx")
for n, digest in enumerate((item["sha1_base32"], None)):
    if n:
        time.sleep(1)  # one request per second per host, as firstseen.py does
    response = cdx.get(cdx_query_url(url, digest=digest))
    label = "digest" if digest else "any digest"
    print(f"CDX ({label}): HTTP {response.status}, {response.content[:300]!r}")
key = os.environ.get("IRR_TINEYE_API_KEY")
if "--tineye" in sys.argv[3:]:
    if not key:
        sys.exit("--tineye needs IRR_TINEYE_API_KEY in the environment")
    engine = HttpClient(out / "cache-tineye", record_dir=out / "tineye")
    hits = tineye.search(engine, key, image=None, image_url=url, limit=10)
    print(f"TinEye: {len(hits)} hit(s)")
else:
    print("TinEye: not asked (no --tineye)")
```
