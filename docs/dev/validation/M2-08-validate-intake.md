# M2-08: Validate intake on real photos, AI images and a video

- Status: done
- Prepared by: Claude, 2026-10-29
- Run by: Maintainer with a local Claude session, 2026-10-30
- Windows check: `windows` workflow on `main` at `239070e`:
  [run 17](https://github.com/mldll/is-it-really-real/actions/runs/40921845282), green. The
  first run on `main` at `3746d50`
  ([run 15](https://github.com/mldll/is-it-really-real/actions/runs/40917869391)) was red
  (ffmpeg `-autorotate 1`, a `|` in a test file name) and was fixed by PR #49 before this
  runbook. The squash merge of #51 reverted #49 and this runbook; PR #52 restored them, and the
  `windows` workflow on its branch (the tree merged to `main`) is green:
  [run 18](https://github.com/mldll/is-it-really-real/actions/runs/40959551819).

## Purpose

Show that intake measures real media the way the synthetic fixtures say, on native Windows and
on Linux:

- metadata (capture time, GPS, camera, software), AI declarations, the JPEG fingerprint, the
  C2PA state and keyframes come out right on real files;
- the gate tags the board computes from them (M2-07) are the ones ADR-0013 expects;
- how many genuine signed files are **not** `Trusted` against the bundled trust lists (the
  false-negative cost of ADR-0013 section 1), and how many C2PA summaries are incomplete
  (`truncated` or values refused), which now costs the C2PA tags (M2-07 decision);
- what the Pillow fallback loses when exiftool is missing, and how long intake takes per file.

Verdicts on real cases are out of scope (M3 and M6 validations).

## Prerequisites

- The repository checked out on both machines, `uv sync` run once.
  - **Windows:** native Windows with Claude Code, Windows Python and `uv`.
  - **Linux:** a Cowork session or a cloud session with exiftool and ffmpeg.
- A fresh Windows machine (or a Windows user account) **without** exiftool and ffmpeg, for
  step 1.
- Input files. Use your own media, or files published by the generators' providers. Do not
  commit any of them, and in the results name only the kind of file and its source, never
  personal data.

  | ID | Input | How to obtain |
  |---|---|---|
  | P1 | Phone photo without C2PA, with location on | Your own phone camera (JPEG, not HEIC; on iPhone set Settings > Camera > Formats > Most Compatible) |
  | P2 | Photo with a C2PA capture manifest | A camera or phone that signs captures (Leica M11-P/SL3, Sony with C2PA licence, Nikon Z6III with C2PA firmware, Google Pixel 10 camera), or a sample file published by the maker. Skip if none is available |
  | A1, A2, ... | AI images with C2PA from at least two generators that sign their output | For example OpenAI (ChatGPT/DALL-E images), Adobe Firefly, Google (Gemini/Imagen, also SynthID), Microsoft Designer/Bing Image Creator: download the original file the service offers, not a screenshot |
  | D1 | PNG from a local diffusion front-end | AUTOMATIC1111/Forge (`parameters` chunk) or ComfyUI (`prompt` and `workflow` chunks); save the PNG as written |
  | D2 | Picture with IPTC `DigitalSourceType` written by an editing tool | For example a picture exported from Photoshop after a generative fill, or one tagged with `exiftool -XMP-iptcExt:DigitalSourceType=http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia file.jpg` |
  | S1 | Screenshot or re-saved copy of a signed image (A1 or P2) | Screenshot of A1 on screen, or A1 opened and saved again in an image viewer |
  | V1 | Phone video of at least 20 s with scene changes | Your own phone video (MP4 or MOV), panning across a few distinct scenes |

## Steps

The commands are given for PowerShell on Windows and for bash on Linux. `<run>` stands for the
run directory that `board.py init` prints on its `run:` line. Runs go under `irr-runs/`, which
git ignores.

### 1. `doctor.py` on a fresh Windows machine (backlog B-012)

```powershell
uv run skills\is-it-really-real\scripts\doctor.py
```

Follow the `winget install ...` hints it prints for exiftool and ffmpeg. Then open a **new**
terminal (PATH is read at start) and run it again:

```powershell
uv run skills\is-it-really-real\scripts\doctor.py
```

### 2. Intake of each input, on both platforms

Run these for each input file (`<file>` is its path, `<ID>` its ID from the table):

```powershell
uv run skills\is-it-really-real\scripts\board.py init --run irr-runs --subject <file> --context "<ID> validation"
Measure-Command { uv run skills\is-it-really-real\scripts\intake.py --run <run> | Out-Default }
```

```bash
uv run skills/is-it-really-real/scripts/board.py init --run irr-runs --subject <file> --context "<ID> validation"
time uv run skills/is-it-really-real/scripts/intake.py --run <run>
```

Then open `<run>/intake/intake.md`. For the gate tags, also add one evidence item and read the
`gates ...` the board prints after it:

```bash
uv run skills/is-it-really-real/scripts/board.py evidence add --run <run> --target H:authentic --direction supports --kind computed --strength 20 --family c2pa --file intake/intake.json --pointer /result/files/0 --origin subject --why "Intake record of the subject."
```

(Same command on Windows with `\` in the script path.) The line ends with `gates C2PA_CAPTURE`,
`gates C2PA_AI`, `gates META_AI` (several are possible), or nothing when the record shows none.

### 3. The same files without exiftool (Pillow fallback)

Hide exiftool for the current terminal only, check that it is gone, then write a second intake
output into the same runs:

```powershell
$env:PATH = ($env:PATH -split ';' | Where-Object { -not (Test-Path (Join-Path $_ 'exiftool.exe')) }) -join ';'
Get-Command exiftool   # must fail
uv run skills\is-it-really-real\scripts\intake.py --run <run> --out intake/intake-pillow.json
```

```bash
export PATH=$(printf '%s' "$PATH" | tr ':' '\n' | while read -r d; do [ -x "$d/exiftool" ] || printf '%s:' "$d"; done | sed 's/:$//')
command -v exiftool   # must print nothing
uv run skills/is-it-really-real/scripts/intake.py --run <run> --out intake/intake-pillow.json
```

If ffmpeg lives in the same directory as exiftool (winget's `Links` folder), it is hidden too.
In that case add `--no-keyframes` for the video, or skip V1 in this step. Compare
`intake/intake-pillow.md` with `intake/intake.md`.

### 4. Time per file

Note the time of each step-2 intake run (`Measure-Command` gives `TotalSeconds`; `time` gives
`real`). The first run after `uv sync` includes the package setup, so run the first file twice
and note the second time.

## What to check

In `<run>/intake/intake.md` (one table per file) and `<run>/intake/intake.json`
(`result.files[0]`):

- **P1 (phone photo):**
  - `capture time (metadata)` is the time the photo was taken (with its offset when the phone
    writes `OffsetTimeOriginal`);
  - `GPS (metadata)` is within a few metres of where it was taken;
  - `camera (metadata)` names the phone;
  - `JPEG` shows a plausible quality (phones write 80-97; the estimate is the nearest IJG
    quality, not the encoder's setting);
  - `C2PA` reads "no manifest store";
  - no gate tags.
- **P2 (signed capture):**
  - `C2PA state` and `C2PA signer (certificate text)`;
  - `capture time (signed)` and `GPS (signed)` when the device signs them;
  - `C2PA source types` holds `digitalCapture` or `computationalCapture`;
  - `C2PA summary` must not say "incomplete";
  - with `Trusted`, the gate is `C2PA_CAPTURE`; with `Valid`, no gate (the signer is not on the
    bundled lists).
- **A1, A2, ... (signed AI images):**
  - record for each generator its `C2PA state` (`Trusted` or only `Valid`), the signer, and the
    source types (expect `trainedAlgorithmicMedia`);
  - note whether `C2PA generative edit` appears;
  - check `C2PA failure codes` and `C2PA summary`;
  - the gate is `C2PA_AI` when `Trusted` with a complete summary, `META_AI` when only `Valid`.
- **D1 (diffusion PNG):** `AI declarations (metadata)` names `png-parameters` or
  `png-prompt-workflow`; gate `META_AI`.
- **D2 (IPTC source type):**
  - `XMP digital source types` lists the URI;
  - `AI declarations (metadata)` names `xmp-digital-source-type` when the type is
    `trainedAlgorithmicMedia`;
  - gate `META_AI` (none for `compositeWithTrainedAlgorithmicMedia`, which is an edit).
- **S1 (screenshot or re-save):** `C2PA` reads "no manifest store" (or the state changes); no
  C2PA gate. Note anything the copy kept.
- **V1 (video):**
  - `keyframes` gives a count and the path of `keyframes.json`;
  - open the PNGs under `<run>/intake/keyframes/`: one per distinct scene, no near-duplicates;
  - in `keyframes.json`, `pts_s` values are spread over the video;
  - `capped` is false for a 20-60 s video.
- **Both platforms:** the same file gives the same `intake.json` results apart from
  `created_at`, the run ID, `tools.exiftool` and `tools.ffmpeg` versions, and the keyframe
  bytes and hashes (ffmpeg builds differ). Any other difference is a finding.
- **Step 3:** list the fields that are missing or different in `intake-pillow.md`. Expected:
  - fewer metadata tags;
  - no XMP-only fields;
  - AI declarations from PNG chunks still found, XMP ones possibly not.
- **Step 1:** the first run prints the winget hints and exits 1; after installing, it exits 0.

## Results (filled in by the maintainer)

| Input | Platform | Expected | Observed | Pass? | Notes |
|---|---|---|---|---|---|
| doctor before install | Windows | winget hints for exiftool and ffmpeg, exit 1 | Tested by the maintainer: OK. Also simulated with both tools hidden from PATH: `exiftool` and `ffmpeg` MISSING, each with its winget hint, exit 1 | Pass | `winget show` finds both IDs (`OliverBetz.ExifTool` 13.59, `Gyan.FFmpeg` 9.0.2) |
| doctor after install | Windows | all required checks OK, exit 0 | Tested by the maintainer: OK. Also with the tools back on PATH in the simulation: all required checks OK, exit 0 (exiftool 13.59, ffmpeg 9.0.2) | Pass | |
| P1 phone photo (Xiaomi POCOPHONE F1) | Windows | time, GPS, camera, quality plausible; no C2PA; no gates | Capture time matches the file's modification time, no offset (the phone writes no `OffsetTimeOriginal`). GPS with altitude present, position confirmed by the maintainer. Camera `Xiaomi POCOPHONE F1`. IJG quality 98. `no manifest store`. No gates | Pass | Quality 98 is above the 80-97 the runbook expects, but it is an exact IJG table match, so the reading stands. Coordinates are personal data and are not recorded here |
| P1 phone photo | Linux | same as Windows | `intake.json` identical to Windows apart from the allowed fields, every tag included; no gates | Pass | Ubuntu 24.04 container on Docker Desktop (WSL2 kernel): exiftool 12.76, ffmpeg 6.1.1, uv 0.11.26, Python 3.14.6, code from `HEAD`, `--network none`, media mounted read-only |
| P2 signed capture (Google Pixel 10; Wikimedia Commons, CC BY-SA 4.0) | Windows | state, signer; `C2PA_CAPTURE` if `Trusted` | `Trusted`; signer `Pixel Camera`, issuer `Google LLC`; `computationalCapture`; no failure codes; C2PA summary complete; gate `C2PA_CAPTURE`. No signed time or GPS: the manifest has no EXIF assertion | Pass | [Source file](https://commons.wikimedia.org/wiki/File:Harbourside_Shopping_Centre_redevelopment,_November_2025.jpg). The certificate ended 2026-02-21; a Google time stamp keeps the file `Trusted`. Two more signed files are in the table below: a Pixel 10 Pro photo re-signed by Google Photos after a generative edit, and a Photoshop export |
| P2 signed capture | Linux | same as Windows | Same state, signer and gate `C2PA_CAPTURE`; `capture`, AI declarations, C2PA, JPEG and image records identical. `metadata/tags` differ: 20 tags only with exiftool 13.59, 3 only with 12.76 | Pass for everything the gates read; the tag difference is a finding | exiftool 13.59 reads 17 `Google:` tags that 12.76 does not, and names `XMP-GContainer` what 12.76 names `XMP-Container`. The re-signed Pixel 10 Pro photo differs the same way (5 and 4 tags); the Photoshop export matches fully |
| A1 AI image (Google; model not named in the file) | Windows | `Trusted` → `C2PA_AI`, `Valid` → `META_AI`; record which | `Trusted`; signer `Google Media Processing Services`, issuer `Google LLC`; `trainedAlgorithmicMedia`; no `C2PA generative edit`; no failure codes; C2PA summary complete; gate `C2PA_AI` | Pass | `metadata summary` reads "incomplete: 0 value(s) refused or cut": `CBOR:BoxesNames` is cut at 1000 characters and the count leaves out cut values. No effect on the C2PA tags |
| A1 AI image | Linux | same as Windows | Identical apart from the allowed fields; `Trusted`, gate `C2PA_AI` | Pass | |
| A2 AI image (OpenAI ChatGPT, `GPT-4o`) | Windows | as A1 | `Invalid`; signer `Truepic Lens CLI in Sora`, issuer `OpenAI`; `trainedAlgorithmicMedia`; no `C2PA generative edit`; failure codes `signingCredential.expired`, `signingCredential.untrusted`; 1 ingredient manifest; C2PA summary complete; gate `META_AI` | Pass for the gate; `Invalid` is not an expected state | `META_AI` is the rule for any store that is not `Trusted` (EVIDENCE-RULES section 7). The certificate was valid 2025-04-15 to 2026-04-15 and the manifest has no time stamp, so it is checked against the reading date: the state depends on when the file is read. The signature and hashes verify, so ADR-0013's description of `Invalid` (a broken signature or binding) does not fit this file |
| A2 AI image | Linux | same as Windows | Identical apart from the allowed fields; `Invalid`, gate `META_AI` | Pass | |
| D1 diffusion PNG (ComfyUI, AuraFlow example; source not recorded) | Windows | `png-parameters` or `png-prompt-workflow`; `META_AI` | `png-prompt-workflow` for `PNG:Prompt` and `PNG:Workflow`; `no manifest store`; gate `META_AI` | Pass | `metadata summary` reads "incomplete: 0 value(s) refused or cut": both values exceed 1000 characters; the declaration still counts. A second file, a solid-colour PNG with a `parameters` chunk (not front-end output), gave `png-parameters` and `META_AI` |
| D1 diffusion PNG | Linux | same as Windows | ComfyUI file identical apart from the allowed fields; gate `META_AI` | Pass | The second, solid-colour PNG has the `image/phash` difference of the D2 row |
| D2 IPTC source type (exiftool, on a solid-colour test picture) | Windows | XMP type listed; `META_AI` for `trainedAlgorithmicMedia` | `XMP digital source types` lists `trainedAlgorithmicMedia`; `xmp-digital-source-type`; gate `META_AI` | Pass | Tag written with exiftool, as the runbook allows (`XMP-x:XMPToolkit` shows it). `compositeWithTrainedAlgorithmicMedia` not tested |
| D2 IPTC source type | Linux | same as Windows | Same tags and gate `META_AI`, but `image/phash` differs: `d7d7288000d7d797` on Windows, `d7c728802893d7d7` on Linux | Fail: a difference outside the allowed list | Solid-colour pictures only. With numpy 2.5.4 on both, the DCT coefficients other than DC are rounding noise (about 1e-11 against a DC of about 4e5), so the hash bits are noise. Every picture with real content matched bit for bit |
| S1 screenshot / re-save of A1 | Windows | no manifest store; no C2PA gate | `no manifest store`; no gates; no EXIF or XMP; 527x905, IJG quality 94; dHash 1 bit and pHash 4 bits from A1 | Pass | The copy kept nothing of A1's provenance: `C2PA_AI` on A1, no gate on S1 |
| S1 screenshot / re-save | Linux | same as Windows | Identical apart from the allowed fields; `no manifest store`; no gates | Pass | |
| V1 phone video (28.5 s) | Windows | keyframes one per scene, spread, not capped | 4 keyframes at 0, 7.1, 14.3 and 21.4 s (`first`, then 3 `fill`); no scene change found; `capped` false; portrait rotation applied | Pass for spread and cap, accepted by the maintainer; one per scene not tested on real footage | The video is one continuous shot with no scene cut, so 4 similar frames are the expected `fill` result. A synthetic 21 s file with 3 hard cuts gave 3 keyframes at 0, 7 and 14 s, one per scene. A real pan across distinct scenes is left for a later test. `capture time (metadata)` reads none although the file has `QuickTime:CreateDate` (in `tags`, and as `creation_time` in `keyframes.json`) |
| V1 phone video | Linux | same as Windows | `intake.json` identical apart from the allowed fields. `keyframes.json` gives the same 4 times and reasons, `capped` false, frame hashes 0 bits apart | Pass, with the Windows limits | The synthetic file also matches (3 keyframes at 0, 7 and 14 s); only its solid red frame is 2 bits apart, the cause of the D2 row |
| Pillow fallback, all files | Windows | fields lost: raw tags outside EXIF, XMP and PNG text; every tag of a video | All 12 files exit 0 with the same gates as exiftool. `capture`, XMP source types, AI declarations, C2PA and JPEG records unchanged. Tags: P1 86 to 45, P2 188 to 61, Pixel 10 Pro 169 to 58, Photoshop export 105 to 3, A1 30 to 0, A2 42 to 0, D1 14 to 2, D2 17 to 1, S1 15 to 0, V1 81 to 0 (extractor `none`) | Pass | D2's XMP declaration survived, better than the runbook expected. Groups lost: File, Composite, ICC, Google, MPF, JUMBF, CBOR, Photoshop, QuickTime, tracks. ffmpeg stayed on PATH (separate folder), so the videos ran with keyframes |
| Pillow fallback, all files | Linux | fields lost: same as Windows | All 12 files exit 0 with the same gates as exiftool. `intake-pillow.json` identical to Windows, tags included, except the `image/phash` of the 2 solid-colour files | Pass | exiftool and ffmpeg share `/usr/bin`, so the videos ran with `--no-keyframes`, as the runbook allows; that flag explains their other differences from Windows |
| Intake time per file (photo / video) | Windows | seconds per file (no limit set) | Photos 1.75-3.12 s (the Pixel files take longest: 2.81 and 3.12 s). Videos 2.36 s (21 s, 640x360, 0.6 MB) and 5.45 s (28.5 s, 1080p, 73 MB) | Recorded | Warm-up run on P1 not counted (2.09 s). Native Windows `uv` and Python, started from Git Bash rather than a PowerShell prompt and timed with wall-clock timestamps rather than `Measure-Command` |
| Intake time per file (photo / video) | Linux | seconds per file (no limit set) | Photos 0.83-1.69 s. Videos 1.64 s (21 s, 640x360, 0.6 MB) and 5.68 s (28.5 s, 1080p, 73 MB) | Recorded | Warm-up run not counted (1.39 s). Measured inside the container on the same host, not on a native Linux machine |

Signed files, summarised (the ADR-0013 section 1 false-negative count):

| Source (generator or device) | Platform | C2PA state | Signer (issuer) | Summary complete? | Gate |
|---|---|---|---|---|---|
| Google Pixel 10 camera (P2) | Windows, Linux | `Trusted` | `Pixel Camera` (`Google LLC`) | Yes | `C2PA_CAPTURE` |
| Google Pixel 10 Pro photo, re-signed by Google Photos after a generative edit (Wikimedia Commons, category `Taken with Google Pixel 10 Pro`, CC BY 4.0) | Windows, Linux | `Trusted` | `Google Photos` (`Google LLC`); ingredient `Pixel Camera` | No: 1 value refused (`c2pa.adjustedColor`) | none |
| Google (A1) | Windows, Linux | `Trusted` | `Google Media Processing Services` (`Google LLC`) | Yes | `C2PA_AI` |
| OpenAI ChatGPT (A2) | Windows, Linux | `Invalid` (certificate expired, no time stamp; also untrusted) | `Truepic Lens CLI in Sora` (`OpenAI`) | Yes | `META_AI` |
| Adobe Photoshop (a street photo, cropped and resized; source not recorded) | Windows, Linux | `Valid` (untrusted; certificate ended 2026-10-07, kept valid by a trusted time stamp) | `Adobe C2PA` (`Adobe Inc.`) | No: 1 value refused (a manifest-less ingredient) | none |

## Follow-ups

Issues found and the tasks created for them. Task created: M2-13, for the two causes of a false
`incomplete` below. The other items are in the task spec's "Follow-ups" with the task they must be
done by, and M2-99 moves them to the backlog.

Questions already open for M2-08:

- B-012 (winget hints, step 1): answered. The maintainer tested it: OK, and `winget show` finds
  both IDs.
- M2-03 decision 1: the C2PA interim trust list. If several real signers are only `Valid`,
  bundling the ITL is reconsidered. Not clearly met, so the question stays open for the
  maintainer: all 3 `Trusted` sources are Google's (Pixel Camera, Google Photos, Google's AI
  images), but only Adobe reads `Valid`; OpenAI reads `Invalid`. Whether Adobe and Truepic are on
  the ITL was not checked. The ITL alone would not change A2, whose certificate expired without a
  time stamp.
- M2-03 follow-up: `ACTION_RE` is lowercase-only. Custom actions with capitals in real
  manifests raise `dropped`, which now costs the C2PA tags (M2-07). Confirmed on a real file:
  Google Photos writes `c2pa.adjustedColor`, which is refused, so a `Trusted` file reads
  `C2PA summary: incomplete`.

Found in this validation:

- `c2pa_read.py` line 396 counts the delta of a manifest-less ingredient as `dropped`, so the
  Photoshop export reads `incomplete` although every value was read (`dropped` is 0 with that
  delta removed).
- The cost of an incomplete summary, from this item and from `ACTION_RE`: `C2PA_AI` needs a whole
  summary and `META_AI` does not cover a `Trusted` store without failure codes, so a `Trusted` AI
  picture with such a value gets no AI tag at all. This is read from `gates/intake.py`; no real
  file has shown it yet.
- A manifest without a time stamp is checked against the reading date, so A2's state depends on
  when it is read: the expiry alone turns it `Invalid`, while its signature and hashes verify.
  ADR-0013 describes `Invalid` as a broken signature or binding, which does not cover this case.
  The gate is unaffected (`META_AI`).
- `capture time (metadata)` reads none for a phone video although `QuickTime:CreateDate` is in
  `tags` and `creation_time` in `keyframes.json`: `capture` reads `ExifIFD:DateTimeOriginal` only.
- `metadata summary` reads "incomplete: 0 value(s) refused or cut" when a value was cut, because
  the count leaves out cut values (A1, D1).
- `image/phash` differs across platforms on solid-colour pictures: the coefficients it compares
  are rounding noise. It breaks the deterministic-output rule on these inputs only, and M3 sets the
  matching thresholds that use the hash.
- `metadata/tags` depend on the exiftool version on Pixel files (17 `Google:` tags,
  `XMP-GContainer` against `XMP-Container`). The fields the gates read are identical.
- Runbook wording: the expected column of A1 and A2 does not list `Invalid`, "phones write 80-97"
  is too narrow (P1 is 98), and the allowed differences should also name
  `metadata.exiftool_version`, the `keyframes.json` hash in `inputs` and the tag set above.
- V1: repeat with a real pan across distinct scenes.
