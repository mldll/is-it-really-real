# M3-08: Live validation on published out-of-context cases

- Status: ready
- Prepared by: Claude, 2026-11-02
- Run by: (maintainer, date)
- Windows check: `windows` workflow on `main` at `e04afe8`:
  [run 20](https://github.com/mldll/is-it-really-real/actions/runs/41439518089), WINDOWS_RESULT.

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

- The repository at `main` (this runbook's merge or later) on the Windows machine, `uv sync` run
  once. exiftool and ffmpeg installed as in M2-08 (`doctor.py` exits 0).
- Network on the Windows machine. The Wayback Machine (`web.archive.org`) must be reachable:
  open <https://web.archive.org/cdx/search/cdx?url=example.com&limit=1&output=json> in a
  browser; it should show a small JSON list.
- Docker for the Linux run (`docs/dev/validation/README.md`, "Linux run with private inputs").
  The Linux run replays the Windows run's recorded responses with no network (step 4), so the
  two platforms compare the code on the same web answers, not two moments of a changing web.
- Optional for step 3: a TinEye API key (prepaid, about USD 200 per 5,000 searches) or a Google
  Cloud Vision key (first 1,000 a month free, then about USD 3.50 per 1,000). Set it in the
  terminal only, never in a file of the repository or a message to a Claude session.
- Inputs, all in the git-ignored `validation-media/M3-08/` (`docs/dev/validation/README.md`,
  "Local test media"):

  | ID | Input | How to obtain |
  |---|---|---|
  | C1 ... C5 (to C10) | One folder per case, `validation-media/M3-08/C<n>/`, holding the circulating copy as `subject.<ext>`, and later `results.txt` (step 2.3) | Five to ten published fact-checks of recycled media (AFP Fact Check, Full Fact, Reuters Fact Check, or similar). Each must name an **earlier copy with a URL and a date** (a news agency picture, a news article, Flickr, Wikimedia Commons, a stock site). Take the circulating copy from a public post the fact-check links, or the copy the fact-check reproduces without its "false" stamp or frame; never a screenshot of the fact-check page. Prefer at least: one copy the fact-check says is cropped or resized; one whose earlier page is old (before 2015); one video (step 2 works on its keyframes; the earlier copy must be a picture: a news photo, or the earlier video's thumbnail); one edited picture whose original the fact-check links (used again in step 5). No posts by private individuals, no minors, no graphic content |
  | O1 (optional) | `validation-media/M3-08/O1/subject.<ext>`: the **original** of the edited case, as published by its source | The original the fact-check links (step 5) |
  | V2 | `validation-media/M3-08/V2.mp4` (or `.mov`): a phone video of 30-60 s panning across 3-5 clearly distinct scenes, with a short pause on each | Your own phone. It is private: Linux only through the local container, and Claude sessions do not open its frames |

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
  keep it until the Linux run (step 4) has replayed it.
- Two read-only helpers are saved once from the blocks in the appendix:
  `irr-runs/m3_08_tables.py` (prints the result rows of a run) and `irr-runs/m3_08_record.py`
  (step 7).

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
Yandex Images and TinEye in a browser. For a video, it is the first keyframe.

**2.3 Results file.** Write `<case>/results.txt`, UTF-8, one result per line,
`PAGE_URL<TAB>IMAGE_URL`, in the engine's order, at most 200 lines:

```text
# google-lens
https://www.example-news.org/2016/article	https://cdn.example-news.org/photos/2016/flood.jpg
# bing
...
# from the fact-check (not found by any engine)
https://...	https://...
```

- The image URL is the address of the picture on that page (right-click on the picture, "Copy
  image address"). `fetch.py` downloads only image URLs given here; a line with a page and no
  image URL gives no match. Prefer the publisher's own image address over a resized CDN preview
  when the page offers both.
- Up to ten results per engine are enough, plus every copy the fact-check names. Lines under
  `# from the fact-check` are the named copies no engine returned: record that in the results.
- Skip result pages of social networks that need a login (they give no picture to fetch).

**2.4 Import, fetch, match, first-seen.**

```powershell
uv run skills/is-it-really-real/scripts/revsearch.py import --run <run> --engine manual --results validation-media/M3-08/C1/results.txt --out search/revsearch-manual.json
uv run skills/is-it-really-real/scripts/fetch.py --run <run> --candidates search/revsearch-manual.json --top 50 --out fetch/fetch-candidates.json
uv run skills/is-it-really-real/scripts/match.py --run <run> --fetch fetch/fetch-candidates.json --out match/match.json
uv run skills/is-it-really-real/scripts/firstseen.py --run <run> --match match/match.json --out timeline/firstseen.json
```

Note the wall-clock time of `fetch.py` and `firstseen.py` (one request per second per host).
`firstseen.py` prints `wayback: cdx`; `availability_only` means the CDX server failed for at
least one candidate (rerun later; if it persists, record it).

**2.5 Result rows.**

```powershell
uv run python irr-runs/m3_08_tables.py <run>
```

It prints the match rows (class, relation, PSNR, inliers, overlap, local difference, hash
distances), the timeline rows with their pointers (`/result/candidates/<i>`, sorted by
`archived_at`, so not in match order), the earliest copy, and once evidence exists, the
evidence items with their gate tags and the verdict.

**2.6 Evidence.** Identify the copy (or copies) the fact-check names among the timeline rows by
page or image URL. For each row whose class is `identical`, `recompressed`, `resized`, `crop`
or `near_duplicate` and whose `archive_status` is `found`, and for the named copy in any case:

```powershell
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target C1 --direction contradicts --kind computed --strength 20 --family firstseen --file timeline/firstseen.json --pointer /result/candidates/<i> --why "<page domain> holds this picture, archived <archived_at>."
```

The line it prints ends with the gate tags of the item (`gates EARLIER_COPY, NEAR_DUP`, or
fewer). A refusal (exit 2) that says the evidence "has no derivable origin: no source at
/result/candidates/<i>" is a copy whose page was not fetched (ADR-0016, "Consequences"): note it
in the archive-cost table ("citable" = no).

When the named copy has no digest-matched capture but its page states a date, also add the
date as `read` evidence, quoting the date line from the page's visible text (the `.txt` under
`<run>/pages/` whose `final_url` in `fetch/fetch-candidates.json` is the page):

```powershell
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target C1 --direction contradicts --kind read --strength 10 --file pages/<name>.txt --quote "<the date as written on the page>" --why "The page states it was published on <date>."
```

**2.7 Verdict.**

```powershell
uv run skills/is-it-really-real/scripts/board.py rank --run <run>
uv run skills/is-it-really-real/scripts/board.py verdict --run <run>
uv run python irr-runs/m3_08_tables.py <run> > validation-media/M3-08/C1/tables-windows.md
```

**2.8 Fill in** the cases, thresholds and archive-cost tables for this case.

### 3. API mode on at least two cases (optional, needs a key)

Only on cases already run in step 2, in a **new** run each (repeat 2.1, then):

```powershell
$env:IRR_TINEYE_API_KEY = "<key>"
uv run skills/is-it-really-real/scripts/revsearch.py api --run <run> --engine tineye --allow-upload --limit 50 --out search/revsearch-tineye.json
```

```bash
export IRR_TINEYE_API_KEY=<key>
uv run skills/is-it-really-real/scripts/revsearch.py api --run <run> --engine tineye --allow-upload --limit 50 --out search/revsearch-tineye.json
```

For Cloud Vision, set `IRR_GOOGLE_VISION_API_KEY` and use `--engine vision --out
search/revsearch-vision.json`. `--allow-upload` sends the metadata-free copy
`search/upload/<sha8>.jpg` to the engine: give it knowingly, only for published media. Then 2.4
from `fetch.py` on, with `--candidates search/revsearch-tineye.json` (or `-vision`), and 2.5 to
2.7. Note the searches used and their cost.

### 4. Linux replay of every run (local container, no network)

Build the image of `docs/dev/validation/README.md` ("Linux run with private inputs") with this
warm-up instead of the README's three `uv run` lines, because the M3 scripts have their own
dependencies (OpenCV for `match.py`) and the container has no network:

```dockerfile
RUN for s in doctor intake board revsearch fetch match firstseen keyframes; do \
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

Inside, for each case, the commands of 2.1 (bash quoting), 2.4 with `--offline` added to
`fetch.py` and `firstseen.py`, and 2.6 and 2.7 with the same evidence. Step 2.2 and the manual
search are not repeated: `import` reads the same `results.txt`. For API runs, run `revsearch.py
api` with `--offline` and the same arguments (no key is needed offline). Then, on the host:

```bash
uv run python irr-runs/m3_08_tables.py irr-runs/linux/<run> > validation-media/M3-08/C1/tables-linux.md
diff validation-media/M3-08/C1/tables-windows.md validation-media/M3-08/C1/tables-linux.md
```

(`Compare-Object (Get-Content a) (Get-Content b)` in PowerShell.)

- Expected identical: every class, relation, PSNR, inlier count, overlap, local-difference area,
  hash distance, `archive_status`, `archived_at`, gate tag and the verdict. Keyframe-based
  numbers of a video may differ slightly (ffmpeg builds differ; M2-08).
- A difference that follows from an answer the cache does not keep is expected, not a finding:
  responses other than 2xx, 3xx, 404 and 410 are not cached, so a page that answered 403 or 5xx
  on Windows is an offline miss on Linux. Check the item's `outcome` in both
  `fetch/fetch-candidates.json` files before calling it a finding.
- An offline miss of `revsearch.py api` on Linux means the upload copy's bytes differ between
  the platforms (the cache key includes the request body): a finding.

### 5. `LOCAL_EDIT` risk (the edited case, if available)

For the case whose circulating copy is an edit of an original the fact-check links:

- **5a, the circulating edit as subject** (already run in step 2): if the archived original is
  matched as `edited` and archived earlier than any unedited copy, cite its row with `--target
  H:manipulated --direction supports` (same command as 2.6, `--why` adapted). Expected: gate
  `LOCAL_EDIT`, verdict `MANIPULATED` (with `EARLIER_COPY` too, the verdict follows EVIDENCE-RULES
  8.1; record it).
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
(`frames[*].pts_s`, `frames[*].reason`, `capped`), and look at the PNGs in that folder yourself.
On Linux, the same two commands inside the container (videos keep keyframes there; ffmpeg is in
the image).

### 7. Fixture recording (Windows, network)

Pick a case whose named copy is `found`, and the index of its **image** item in
`<run>/fetch/fetch-candidates.json` (`result.items[<i>]`, `kind` `image`). Then:

```powershell
uv run python irr-runs/m3_08_record.py <run>/fetch/fetch-candidates.json <i>
```

With a TinEye key set (a sandbox key if TinEye offers one, else one paid search), the same
command also records one TinEye answer for that picture's URL. It writes
`irr-runs/recordings/cdx/` (two answers: the digest-filtered query `firstseen.py` sends, and the
unfiltered one) and `irr-runs/recordings/tineye/`. To record again, delete
`irr-runs/recordings/` first (a cached answer is not re-recorded).

Check each `.json` and `.body` before handing them over: no key or account identifier in
`request_url`, `url` or the body; `recorded_at` plausible; bodies small. They are committed by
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
    start, and of a `NEAR_DUP` class, gives `gates EARLIER_COPY, NEAR_DUP` on its item and
    `verdict OUT_OF_CONTEXT`, deciding gate `EARLIER_COPY` (pass);
  - a case whose named copy is not `found` gives `UNVERIFIED` (the expected cost of the
    archive-only rule, not a failure): record why (`none`, `digest_mismatch`, `unavailable`,
    page not fetched, class `different`);
  - any `OUT_OF_CONTEXT` resting on a copy that is not the picture (a wrong match) is a failure:
    look at the candidate picture under `<run>/pages/images/` before accepting it;
  - whether the engines returned the named copy at all (the lines under `# from the
    fact-check`).
- **Thresholds (step 2.5):** for every copy the fact-check names, class and numbers. Count the
  genuine copies (same picture by the fact-check) that are `different`, or below 30 dB with
  `same_size`/`scaled`, or below 28 dB as `crop`, and why (mirrored, a frame or caption added,
  heavy crop, colour filter, a video thumbnail). Note the PSNR of genuine copies to see how far
  they sit above the thresholds, and any unrelated picture classed above `different` (a false
  match).
- **Archive cost (step 2.5):** for every named copy: image capture with a matching digest
  (`archive_status found`), only another digest (`digest_mismatch`: the archive stored other
  bytes under that URL), none, or unavailable; `page first archived`; the declared date and its
  source; whether its page was fetched (citable).
- **API mode (step 3):** whether the API returned the named copy, how many candidates, the cost,
  the verdict, and whether the TinEye crawl dates are earlier or later than `archived_at`.
- **Linux (step 4):** identical rows; differences explained as in step 4 or recorded as
  findings.
- **`LOCAL_EDIT` (step 5):** 5a gives `LOCAL_EDIT`; 5b's outcome recorded either way.
- **Keyframes (step 6):** one keyframe per distinct scene (`reason` `scene` after the
  `first`), no two near-identical keyframes, `pts_s` near the scene changes, `capped` false;
  the same count and times on Linux.
- **Fixtures (step 7):** files present, secrets check passed.
- **IPTC (step 8):** every term listed under the skill's spelling; any difference is a finding.

## Results (filled in by the maintainer)

Cases:

| Case | Platform | Fact-check (link) | Media | Claimed time (C1) | Named copy: class | Named copy: `archive_status` (`archived_at`) | `EARLIER_COPY`? | Verdict (confidence) | Deciding gates | Engines found the named copy? | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 | Windows | | | | | | | | | | | |
| C1 | Linux | | | | | | | | | | | |

API mode:

| Case | Platform | Engine | Searches (cost) | Candidates | Named copy among them? | Verdict | Notes |
|---|---|---|---|---|---|---|---|
| | Windows | | | | | | |
| | Linux (replay) | | | | | | |

Thresholds (every copy a fact-check names; one row per copy, Windows numbers; Linux only where
it differs):

| Case | Copy (domain) | Relation (fact-check) | Class | Relation (match) | PSNR dB | Inliers | Overlap | Local diff area | pHash / dHash | Below threshold or `different`? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | | | |

Summary: genuine named copies `different` or below their PSNR threshold: _ of _. Unrelated
pictures classed above `different`: _.

Archive cost (every named copy):

| Case | Copy (domain) | Image capture with matching digest (`archive_status`, `archived_at`) | Page first archived | Declared date (source) | Page fetched (citable)? | Notes |
|---|---|---|---|---|---|---|
| | | | | | | |

Summary: named copies without a digest-matched image capture: _ of _; of these with a page
capture: _; with a declared date: _; not citable (page not fetched): _.

`LOCAL_EDIT` risk:

| Case | Subject | Edited variant (domain, `archived_at`) | Earliest unedited copy (`archived_at`) | `LOCAL_EDIT`? | Verdict | Notes |
|---|---|---|---|---|---|---|
| | circulating edit (5a) | | | | | |
| | original O1 (5b) | | | | | |

Keyframes (B-070):

| Input | Platform | Duration, scenes | Keyframes (count) | `pts_s` | Reasons | `capped` | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|
| V2 phone video | Windows | | | | | | | |
| V2 phone video | Linux | | | | | | | |

Fixtures:

| Recording | Files | Service, date | Secrets check | Notes |
|---|---|---|---|---|
| CDX (digest and any) | | | | |
| TinEye | | | | |

IPTC terms (B-057), <https://cv.iptc.org/newscodes/digitalsourcetype/>:

| Term | Used in | Listed under this spelling? | Retired? | Notes |
|---|---|---|---|---|
| `trainedAlgorithmicMedia` | `ai-metadata.json`, `source-types.json` (`ai_generated`, `ai_involved`) | | | |
| `compositeWithTrainedAlgorithmicMedia` | `source-types.json` (`ai_involved`) | | | |
| `digitalCapture` | `source-types.json` (`capture`, `capture_compatible`) | | | |
| `computationalCapture` | `source-types.json` (`capture`, `capture_compatible`) | | | |
| `minorHumanEdits` | `source-types.json` (`capture_compatible`) | | | |
| `algorithmicMedia` | ADR-0017 "Context" | | | |
| `compositeSynthetic` | ADR-0017 "Context" | | | |
| `compositeCapture` | ADR-0017 "Context" | | | |
| `humanEdits` | ADR-0017 "Context" | | | |
| `dataDrivenMedia` | ADR-0017 "Context" | | | |
| `virtualRecording` | ADR-0017 "Context" | | | |
| `screenCapture` | ADR-0017 "Context" | | | |
| `negativeFilm` | ADR-0017 "Context" | | | |
| `positiveFilm` | ADR-0017 "Context" | | | |
| `print` | ADR-0017 "Context" | | | |
| (terms on the page not listed above) | | | | |

Times (Windows, per case): `fetch.py` _ s, `firstseen.py` _ s.

## Follow-ups

Issues found and the tasks created for them.

## Appendix: helper scripts

Save these two files once under `irr-runs/` (git-ignored). Both read files only; the second
sends the requests of step 7.

`irr-runs/m3_08_tables.py`:

```python
"""Print the M3-08 result rows of one run (read-only; standard library only)."""

import json
import sys
from pathlib import Path


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def cell(value: object) -> str:
    return "-" if value is None else str(value)


run = Path(sys.argv[1])
match = load(run / "match" / "match.json").get("result", {})
timeline = load(run / "timeline" / "firstseen.json").get("result", {})
board = load(run / "board.json").get("result", {})
verdict = load(run / "report" / "verdict.json").get("result", {})

print("## match.py (threshold table)")
print(
    "| id | class | relation | PSNR dB | inliers | overlap | covers | local diff area"
    " | pHash | dHash | keyframe | image URL |"
)
print("|---|---|---|---|---|---|---|---|---|---|---|---|")
for c in match.get("candidates", []):
    a = c.get("alignment") or {}
    d = c.get("local_difference") or {}
    print(
        f"| {c['id']} | {c['class']} | {cell(a.get('relation'))} | {cell(a.get('psnr_db'))} "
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
"""Record the CDX queries firstseen.py sends for one fetched image, and with a key one TinEye
answer, in the replay format of tests/fixtures/http/README.md (M3-08 step 7)."""

import json
import os
import sys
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
for digest in (item["sha1_base32"], None):
    response = cdx.get(cdx_query_url(url, digest=digest))
    label = "digest" if digest else "any digest"
    print(f"CDX ({label}): HTTP {response.status}, {response.content[:300]!r}")
key = os.environ.get("IRR_TINEYE_API_KEY")
if key:
    engine = HttpClient(out / "cache-tineye", record_dir=out / "tineye")
    hits = tineye.search(engine, key, image=None, image_url=url, limit=10)
    print(f"TinEye: {len(hits)} hit(s)")
else:
    print("TinEye: skipped (no IRR_TINEYE_API_KEY)")
```
