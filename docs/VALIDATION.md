# Real-data validation

What the skill has been checked against outside the offline test suite: real photos and videos,
real services, and the platforms it runs on. Offline tests (`docs/TESTING.md`) prove the logic on
synthetic inputs; this page records how the tools behaved on real material.

Entries are added when a milestone closes (`docs/dev/WORKFLOW.md`, "Milestone close"). They link
published fact-checks rather than reproducing media, and never include material about private
individuals.

## Method

How the maintainer runs a validation. Each one follows a runbook with exact commands, kept with
the maintainer's planning; its results are summarised below when the milestone closes.

### Platforms and private inputs

- **Two platforms** ([ADR 0006](decisions/0006-windows-runtime-support.md)): every validation
  since M2-08 runs in Claude Code on native Windows and again on Linux, and its results name the
  platform.
- **Private inputs stay on the maintainer's machine.** Real inputs (the maintainer's own media,
  which can hold positions, dates and faces, and public samples downloaded for the task) are kept
  in the git-ignored `validation-media/` folder. They are never committed or attached to an issue
  or PR, and private ones are never copied into a cloud session (a Linux run with public inputs may
  use one). A Claude session runs the tools on them and opens a private
  picture or prints private values only on the maintainer's explicit instruction. Results name the
  kind of file and its source, never personal data.
- **The Linux run with private inputs** uses a local container: Ubuntu 24.04 with apt's exiftool
  and ffmpeg, as in CI, the committed code, no network, and the inputs mounted read-only.
- **A run that used the network is replayed** on Linux from the Windows run's HTTP cache
  (`IRR_OFFLINE=1`), so both platforms see the same web answers. Answers the cache does not keep
  (most 4xx and 5xx) are expected misses; any other difference is a finding.

### Comparing the platforms

The same file must give the same records on both platforms. Expected differences: creation times,
run IDs and tool versions; keyframe bytes and hashes (ffmpeg builds differ); keyframe times and
counts only for a video stored as RGB, or a frame at the deduplication distance from an earlier
one (M7-08); raw metadata tags that only one exiftool version reads; and for `match.py`, inliers,
rotation and PSNR of `similarity` copies (OpenCV builds differ). Anything else is a finding, and
a difference in a field a gate reads always is.

### End-to-end runs with a live agent

An end-to-end validation (M6-05, the benchmark of [`BENCHMARK.md`](BENCHMARK.md)) measures an agent
that has only the installed skill:

- one fresh session per item, in a work folder outside the repository that holds only the skill at
  the tested commit, so the agent cannot read the repository's docs or tests;
- neutral item IDs and file names, so a file name tells the agent nothing;
- `IRR_COMMAND_LOG` per run, for the call order and exit codes;
- the Linux replay works on a copy of each run and derives the verdict again from the copied
  board;
- **The answer check** counts the reply's lines against the eight-line limit of `SKILL.md`,
  "Answer" (a bullet or sentence line each, the skip notice included; the verdict line, the paths
  and the one "Outside this check" line are outside it), and reads it for the two person rules:
  nothing about a private person beyond the claim or post, and nothing about a person beyond the
  picture.

### Re-checking fixes on recorded runs

After fix tasks, the recorded runs show whether each fix does what it promises, without new live
sessions ("tier A"; live sessions, "tier B", only where a fix changes what the agent does). The
scripts run again on copies of the runs with the skill at the new commit, offline from each copy's
HTTP cache; only a timeline whose lookups the cache lacks runs again live, asking only the Wayback
Machine about public image addresses. New records go to new paths (since M7-05 a re-run timeline
too, and both count in the conflict check); the old items are withdrawn and added again on the new
records. "Unchanged" means an equal
verdict result. A run that a fix cannot re-measure (a table a gate pins by its hash changed, so
`check` reports `GATES_CHANGED`) is recorded apart with its earlier outcome and the reason.

### Release checks

Once per milestone, on one commit of `main`, the maintainer runs the full suite on Linux and the
offline suite on native Windows, both on Python 3.14 alone (from M9, ADR-0037; earlier milestones
also ran Windows on the oldest supported version) (`docs/dev/WORKFLOW.md`, "Checks"). The
milestone closes on those results when no file outside `docs/` changed since that commit.

## Results by milestone

### M0 Foundation (closed 2026-10-26)

- Cloud environment `irr-dev` and CI (M0-02, 2026-10-23): exiftool 12.76 and ffmpeg 6.1.1 present,
  `scripts/dev/verify.sh` green, `ci` workflow green on `main`.
- Native Windows (M0-09, ADR-0006): offline test suite green on the `windows` workflow
  (`windows-latest`, Python 3.11 and 3.14), last run at milestone close:
  <https://github.com/mldll/is-it-really-real/actions/runs/40319615429>. A local Windows run by
  the maintainer found one NUL-byte path issue, fixed in M0-09.
- `doctor.py --network` from the cloud environment: three of four probes reachable;
  `web.archive.org` resets the connection (B-009).

### M1 Evidence board (closed 2026-10-27)

- No real-data validation: the board works on files produced by later milestones' scripts.
- Rule sign-off (M1-08): the maintainer reviewed six worked cases on synthetic files and kept
  every current threshold, cap and gate (`docs/BOARD-WALKTHROUGH.md`, 2026-10-27). Open gaps are
  strict xfails: rule gaps B-018 and B-019, code gaps B-013 and B-024.
- Native Windows: offline test suite green on the `windows` workflow at milestone close:
  <https://github.com/mldll/is-it-really-real/actions/runs/40559923124>.

### M2 Intake (closed 2026-10-30)

- Intake on real media (M2-08, 2026-10-30): 12 files (a phone photo, three signed photos, two
  signed AI images, two PNGs with generation parameters, a picture tagged with an IPTC source
  type, a screenshot of a signed AI image, a phone video and a synthetic video with hard cuts).
  For each file the gate tags were read from one `evidence add`, without verdicts.
- Platforms: native Windows (exiftool 13.59, ffmpeg 9.0.2) and an Ubuntu 24.04 container
  (exiftool 12.76, ffmpeg 6.1.1, no network, inputs read-only; on a WSL2 kernel, not a native
  Linux machine; "Method" above).
- `doctor.py` on Windows: winget hints for exiftool and ffmpeg and exit 1 without them; all
  required checks OK and exit 0 after installing (the maintainer's test, plus a run with both
  tools hidden from PATH). B-012 closed.

| Input | Observed | Gate |
|---|---|---|
| Phone photo, no C2PA | capture time, GPS and camera read; IJG quality 98 (exact table match); no manifest store | none |
| Signed capture, Google Pixel 10 ([Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Harbourside_Shopping_Centre_redevelopment,_November_2025.jpg), CC BY-SA 4.0) | `Trusted`, signer `Pixel Camera`, `computationalCapture`; certificate ended, kept `Trusted` by a time stamp; no signed time or GPS | `C2PA_CAPTURE` |
| Pixel 10 Pro photo re-signed by Google Photos after a generative edit (Commons category `Taken with Google Pixel 10 Pro`, CC BY 4.0) | `Trusted`, `compositeWithTrainedAlgorithmicMedia`; summary incomplete (`c2pa.adjustedColor` refused, fixed in M2-13) | none |
| Photoshop export of a street photo | `Valid` (untrusted), kept valid by a time stamp; summary incomplete (manifest-less ingredient, fixed in M2-13) | none |
| AI image, Google | `Trusted`, `trainedAlgorithmicMedia` | `C2PA_AI` |
| AI image, OpenAI ChatGPT | `Invalid`: certificate expired and no time stamp (signature and hashes verify); also untrusted | `META_AI` |
| ComfyUI PNG; PNG with a `parameters` chunk | `png-prompt-workflow`; `png-parameters` | `META_AI` |
| IPTC `trainedAlgorithmicMedia` written with exiftool | `xmp-digital-source-type` | `META_AI` |
| Screenshot of the Google AI image | no manifest store, no provenance kept; dHash 1 bit and pHash 4 bits from the original | none |
| Phone video, 28.5 s, one continuous shot | 4 evenly spread keyframes (`first`, then 3 `fill`), not capped, rotation applied | none |
| Synthetic video, 21 s, 3 hard cuts | 3 keyframes, one per scene | none |

- False negatives of ADR-0013 section 1: 3 of 5 signed sources reach `Trusted`, all of them
  Google's; Adobe reads `Valid` and OpenAI `Invalid`. Incomplete summaries (M2-07): 2 of 5 had
  `dropped` above 0 and none was `truncated`; M2-13 fixed both causes.
- The platforms agree on every field the gates read. Expected differences: raw tags of Pixel
  files that only one exiftool version reads (17 `Google:` tags, `XMP-GContainer`). One failure:
  `image/phash` of solid-colour pictures differs (rounding noise, B-054).
- Pillow fallback (exiftool hidden): every file exits 0 with the same gates; capture, XMP source
  types, AI declarations, C2PA and JPEG records unchanged; raw tags drop sharply (86 to 45 on
  the phone photo, every tag of a video). The XMP declaration was kept.
- Intake time per file on Windows: photos 1.75-3.12 s; videos 2.36 s (21 s, 640x360) and
  5.45 s (28.5 s, 1080p). In the container (indicative only): photos 0.83-1.69 s, videos 1.64 s
  and 5.68 s (B-069).
- JPEG fingerprints: no `parse_error` on the real JPEGs (the padding between header segments
  that M2-04 worried about did not occur).
- Issues found: interim trust list (B-050); `Invalid` from expiry without a time stamp (B-051);
  an incomplete `Trusted` AI summary gets no AI tag (B-052); no capture time for videos (B-053);
  pHash of flat pictures (B-054); metadata summary wording (B-071); keyframes on a real pan
  (B-070); a real signed composite for B-049. Fixed in M2-13: capitalised action names and
  manifest-less ingredient deltas.
- Native Windows: offline test suite green on the `windows` workflow at milestone close:
  <https://github.com/mldll/is-it-really-real/actions/runs/41100670895>.

### M3 Provenance (closed 2026-11-05)

- Live provenance runs (M3-08, 2026-11-04, `main` at `3d92972`): six out-of-context cases chosen
  by the maintainer from published fact-checks (C1-C6 below), each run from search to verdict
  and checked by eye. Engine searches ran in the maintainer's own browser through Claude in
  Chrome (TinEye, Bing, Google Lens; Yandex not reachable without a VPN), uploading the run's
  metadata-free copy, with each page's picture picked by hand; API mode was not run (the Cloud Vision key did not work, no TinEye key).
- Browser mode (M3-16, 2026-11-05, `main` at `47451e6`): `browsersearch.py` on C1-C4 and C6 with
  a window, C1-C3 also headless (C5 and the other headless runs dropped by the maintainer during
  the run once the outcome was clear); then `fetch.py`, `match.py` and `firstseen.py` on the
  visible runs. API mode not run (no key).
- Platforms: native Windows 11 (Chrome 156.0.8078.80, OpenCV 4.14.0.94); every run replayed
  offline in an Ubuntu 24.04 container with the Windows HTTP cache as fixtures.
- Windows check before the runs: `windows` runs 25 and 26 green; at milestone close: see the
  last bullet.

| Case | Fact-check | Subject | M3-08 verdict (Windows) | Rests on | Browser mode alone (M3-16) |
|---|---|---|---|---|---|
| C1 | [Full Fact, 2025-01-21](https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/) | 918 px screenshot cropped from a 6616 px agency photo | `OUT_OF_CONTEXT` (high) | the named copy, `crop` 32.9 dB through the area-reduced fallback, archived 2021 | named copy found (Lens, rank 1); 1 row for `EARLIER_COPY` |
| C2 | [Snopes, 2016-10-07](https://www.snopes.com/fact-check/daytona-international-speedway-flooded/) | 474 px crop from a post | `OUT_OF_CONTEXT` (medium) | an engine copy archived 2011 (named copy not fetched: `robots.txt`) | no earlier copy |
| C3 | [Snopes, 2024-10-10](https://www.snopes.com/fact-check/hurricane-milton-from-space/) | the post's own file | `OUT_OF_CONTEXT` (high) | engine copies archived 2016 and 2024; both NASA named copies `different` (spread rule; a non-linear rendering) | 1 doubtful `crop` (31.2 dB, tone-mapped) |
| C4 | [Snopes, 2023-12-11](https://www.snopes.com/fact-check/indonesian-volcano-eruption/) | video, 29.9 s, 3 keyframes | `OUT_OF_CONTEXT` (medium) | an engine copy of keyframe 0 archived 2023 | no earlier copy |
| C5 | [Snopes, 2016-01-05](https://www.snopes.com/fact-check/six-flags-flooding-photo/) | copy turned 90 degrees | `UNVERIFIED` | the named copy is `crop` (`quarter_turns` 1, 51.9 dB) and archived 2010, but its page answers 403, so it has no origin (B-112) | not run |
| C6 | [Lead Stories, 2025-06-16](https://leadstories.com/hoax-alert/2025/06/fact-check-no-kings-san-francisco-golden-gate-david-attenborough.html) | 373 px crop from a post | `OUT_OF_CONTEXT` (medium) | an engine copy archived 2022 (named copy not archived as image bytes) | no earlier copy |

- Matching: no unrelated picture reached a pixel class, and no candidate was `edited` in M3-08.
  Genuine named copies classed `different` or below their threshold: 4 of 7 fetched (a
  watermarked preview, two NASA renderings, a video thumbnail far from every keyframe). M3-18's
  fallbacks carried C1 and C2; its safeguards rejected C3's named copies (B-134).
- Archives: 7 of 9 named copies had no digest-matched image capture; four of the five
  `OUT_OF_CONTEXT` verdicts rest on copies the engines found, not on the copy the fact-check
  names. Two named copies were not fetchable (`robots.txt`), one archived copy not citable (C5).
- Browser mode with a window: Bing `ok` in 5 of 5 searches (15-23 s, no checks), but 83 of 88
  fetched candidates were similar pictures, not copies; Google Lens `ok` in 5 of 5 (53-115 s)
  after a picture puzzle every time (2-5 attempts). Headless: Lens `blocked` in 3 of 3; Bing
  `parse_failed` in 2 of 3 on a tile variant without addresses (B-146). Against M3-08's manual
  search, browser mode found the named copy in 1 of 5 cases (B-148).
- Page pictures (ADR-0020): only 4 of 250 browser candidates were page-only; 19 of the 34
  hand-picked copies of M3-08 lie within the first 4 `image_urls`, 9 at index 8 or later and 2
  only in `srcset`/`data-src` (B-113). One candidate row was `edited`: a fact-checker's copy
  stamped "Fake", correctly located (B-139).
- Times on Windows per case (M3-16, visible runs): `fetch.py` 134-269 s for both engines,
  `match.py` 11-65 s (32-45 rows), `firstseen.py` 6-46 s; within or under ADR-0020's estimates.
- Linux replay: identical verdicts and candidates wherever the cache held the same answers
  (16 of 16 saved browser pages identical). Differences: hosts whose `robots.txt` answered
  400/403 are offline misses because those answers are not cached (C6's verdict, B-109); ORB
  and RANSAC results differ between the OpenCV builds (PSNR up to 1.3 dB, one class change in
  C1, B-106).
- Keyframes on a real pan (B-070): failed. A 35.6 s phone video across five scenes got 4
  keyframes covering 2 scenes (highest scene score 0.20, under 0.3), identical on both
  platforms (B-105).
- IPTC Digital Source Type terms (B-057, read 2026-11-04): every term is listed under the
  skill's spelling; `minorHumanEdits` was retired on 2024-09-17 and `composite` is not handled
  (B-110).
- Services: five "(snippet)" facts confirmed in `docs/DATA-SOURCES.md` (2026-11-05); the Cloud
  Vision Web Detection price still rests on a snippet (B-132); the manual-mode Bing address now
  lands on a Microsoft product page (B-111).
- Not run: API mode, the `LOCAL_EDIT` risk on an edited case with a fetchable original (none
  found), the TinEye fixture (B-129, B-139).
- Accepted limits of matching (ADR-0023 section 4.4, B-136; revisited with M6-05), each a missed
  copy or a missed edit, never a false copy: a tone-changed copy whose ORB inliers cluster in
  fewer than 4 cells of the overlap stays unmatched (`safeguard_rejected`); an edit hidden in
  highlights clipped in a brighter copy is not seen; the contrast-1.3 copy matches with a small
  margin (3 flagged blocks of 768); a large centre watermark together with corner logos, and a
  strong wide patterned border, are overlays the ORB support rules do not cover. Since M4-12 a
  `different` row says why it was not confirmed (`unmatched_reason`) and a row decided near a
  limit is marked (`near_threshold`; of the M3-08 rows cited with numbers, 1 of 5 would carry it:
  C1's third copy, `crop` at 29.69 dB through the tone fallback, the row that changed class on
  Linux). B-135 replaces only an aliasing-sized `edited` (at most 0.7 %), so a change of the
  finest detail of a much larger copy stays `edited` (ADR-0023 amendment of 2026-11-11).
- Mirror and low-contrast questions (B-137, other parts): a pure mirror of a picture symmetric
  left to right classed `edited`, and low-contrast pictures of different scenes reaching 30 dB,
  stay strict xfails in `tests/adversarial/test_match_m3_12_attacks.py` (ADR-0023 section 4.5;
  trigger: a real case). Neither was seen in M3-08 or M3-16.
- Native Windows: offline test suite on the `windows` workflow at milestone close:
  <https://github.com/mldll/is-it-really-real/actions/runs/42126992552> (run 27, green).

### M4 Forensics and AI-generation signals (closed 2026-11-13)

- False-positive rates (M4-06, 2026-11-12, `main` at `89c20c6`): `forensics.py` and `aigen.py`
  on 170 files, grouped by kind: 43 camera originals (24 from the public VISION smartphone
  dataset, six makes; Commons camera and night shots; the maintainer's own phone photos; a
  signed Pixel 10 photo, a screenshot and a scanned print, all JPEG), 46 re-shares (WhatsApp,
  Facebook, Telegram), 15 edited files (14 with an edit box: scripted clone, splice and label,
  three hand clone-stamp retouches from Commons, a phone AI erase; one signed generative edit),
  45 AI files (SDXL base and Turbo through Diffusers with the watermark, FLUX through Forge and
  through the reference save path, SD 1.5, hosted Google and OpenAI images) and 6 videos (phone,
  their WhatsApp and YouTube copies, Sora, Runway). No detector plugin was installed.
- Platforms: native Windows 11 (12 CPUs); every file again in an Ubuntu 24.04 container
  (exiftool 12.76, ffmpeg 6.1.1, no network). Release checks: the `windows` workflow on `main`
  at `1e1b170` (run 32, green, 2026-11-11, after a path-separator fix and a longer job timeout:
  <https://github.com/mldll/is-it-really-real/actions/runs/43072778910>). The maintainer
  confirmed at the close that the checks made during M4-06 stand, in place of a release-checks
  table (the runbook template gained that section only afterwards); the code merged after
  `1e1b170` (M4-14, M4-15, the M4-06 fixes, the CI tiers) passed each session's full verify.

| Method (threshold) | Originals with a region | Re-shares | Edits found (edit box under a top-3 region) | Decision |
|---|---|---|---|---|
| `ela` (z 6, 4 blocks) | 1/43 (the screenshot) | 0/46 | 1/14 (the label) | kept |
| `noise`, median estimator (z 3) | 36/43 | 37/46 | 4/14, two by regions over 46-75 % of the picture | estimator changed (M4-15) |
| `noise`, mean of \|r\| (z 6, M4-15) | 4/43 (9 %) | 10/46 (22 %) | 0/14 | adopted |
| `copy_move`, verified pair (8 inliers) | 3/43 (wallpaper print, sign text, screenshot) | 3/46 | 5/14; a hand clone found with 225 inliers | kept |
| `jpeg_dq` `periodic` (0.15) | 5/43 (3 of 4 iPhone 6 photos, a OnePlus, the scan) | 18/34 messaging, 10/12 social | 8/14 | kept (detector evidence; re-sharing is expected) |

- `noise` before M4-15: every region on an original came from a picture whose block sigmas
  shared one quantised value (the median of an integer residual moves in steps of 0.5), so no
  `z_min` from 3 to 10 brought the rate under 81 % (ADR-0021, amendment of 2026-11-13).
- `jpeg_dq`: iPhone 6 and OnePlus 3 originals score 0.165-0.21, just above the 0.15 threshold,
  so `periodic` on such a photo does not mean it was saved twice. At 0.22, 1 of 43 originals.
- Copy-move gate (I-011): 0 % of originals first at 32 inliers, where it finds 3 of the 7 clone
  edits (two hand clones are missed at every floor): stays parked. JPEG ghost redesign (I-016):
  false regions on 11 of 12 social re-shares: stays parked.
- Watermarks: no match on any of 104 real pictures and 72 keyframes (closest: 16 of 48 bits for
  SDXL, 17 of 46 for FLUX, both on a video keyframe; 57 of 136 for SD v1). `WATERMARK_AI` on all
  9 outputs that carry a payload (SDXL base 1, SDXL-Turbo 1, the FLUX reference save path 7 of
  9), each at 0 bit errors; no output fell in the 3-7 bit drift band seen on float-encoded test
  pictures (the near misses are 10 or more). WhatsApp copies of SDXL-Turbo outputs: 0 of 10.
  Limits kept (2, 2, 4). No SD v1 reference output was available.
- C2PA gate tags as ADR-0017 and ADR-0022 expect on every signed file: Pixel 10 capture
  `C2PA_CAPTURE`; Pixel 10 Pro generative edit `C2PA_AI_EDIT`; Google image `C2PA_AI`; OpenAI
  image `Invalid` (expired, untrusted credential) `META_AI`. Both ingredient manifests carry
  `validation_results` and no `validation_status` (B-140). No file declaring `composite`,
  `compositeCapture`, `compositeSynthetic`, `humanEdits` or `minorHumanEdits` was found, so the
  M4-08 rules for those terms are untested on real files.
- Run times on Windows (each a whole `uv run` call, about 1 s of it start-up): 1.5-1.9 s per
  method on a 12 Mpx photo; on a 1080p video with 16 keyframes `noise` 3.4 s and `copy_move`
  26-94 s over repeated calls, about 1 s SIFT and 2-4.7 s matching per keyframe on one thread.
  An exact vectorised match gave the same pairs but was not faster, so nothing changed (I-017).
- Linux against Windows: 154 of 155 files equal; the signed Pixel 10 photo has one unverified
  `copy_move` pair at 9 inliers (floor 8) on Windows only (RANSAC at the inlier floor, same
  OpenCV 4.14.0). A `\\?\` path returned by `Path.resolve()` on Python 3.14 on Windows while a
  worker created a folder failed one video intermittently (fixed in `RunDir`).
- Match safeguards (B-134, `scripts/dev/match_variants.py`): of 16 look-alike pairs (neighbouring
  ISS frames, grey sea and sky, fog, mist, flat walls) none reached a pixel class with either
  loosening, and none of 63 accepted copies changed class. Detail-only grid cells moved no copy;
  of the 8 fact-check copies compared (C2's AutoWeek copy was not available: its fetch was
  refused by `robots.txt` in M3-08), the monotone tone curve moved C1's Getty preview and C3's Earth Observatory picture from
  `different` to `crop`. It was not switched on (M4-14): it hides local changes the linear map
  keeps, and it decides the Earth Observatory copy differently on the two platforms (ORB support
  over 6 against 3 grid cells). I-015 keeps both parked.
- Rows near a limit (B-106): of the M3-08 cases' cited rows, C1's BBC copy still changed class
  between platforms with `near_threshold` false on both: `crop` 29.69 dB with no region through
  the tone map on Windows, 30.38 dB with two regions over 0.521 % (`edited`-sized, which a
  fallback may not give) and so `different` on Linux. Since M4-14 every row the tone map decided,
  refused or nearly reached is flagged and gives no gate tag (EVIDENCE-RULES, "Rows near a
  limit").
- Keyframes on the M3-08 pan video (B-105): the gap fill of M4-12 gave 8 keyframes over 4 of 5
  scenes (M3-08: 2), identical on both platforms, with the mirrored wardrobe between two fill
  frames and one frame blurred mid-pan. With M4-15's drift trigger (a `change` frame after a
  shift of 0.7 of the frame) and the sharpest sample within 0.5 s: 11 keyframes covering all 5
  scenes (Windows).

### M5 Context and existing fact-checks (closed 2026-11-19)

- Fact-check gates and context checks on real cases (M5-07, 2026-11-18 to 2026-11-19, `main` at
  643acbe). Platforms: native Windows 11 (Python 3.14.6, exiftool 13.59, ffmpeg 9.0.2), and every
  case again as an offline replay in an Ubuntu 24.04 container (`--network none`, the Windows HTTP
  cache as fixtures). The tables were identical; only F5 and F6 stopped at their uncached 403 pages.
- `FACTCHECK_MATCH` held on 1 of 8 real reviews:
  [BOOM](https://www.boomlive.in/fact-check/fake-news-old-photo-malabar-gold-showroom-boycott-call-online-factcheck-29769),
  a match by construction (the subject was cut from the review's own `.webp` picture).
  Verdict `OUT_OF_CONTEXT` (medium) on both platforms. No tag on a picture that is not the
  subject. Publishers 8, languages 4 (en, es, de, pt), regions 5.

| Stopped by | Cases |
|---|---|
| the lead picture | 3: [Full Fact](https://fullfact.org/online/palestinians-celebrating-ceasefire-old-photo-2021/) now leads with another photo; [Snopes](https://www.snopes.com/fact-check/hurricane-milton-from-space/) a collage; [CORRECTIV](https://correctiv.org/faktencheck/2021/08/20/afghanistan-altes-foto-zu-evakuierungsflug-der-bundeswehr-im-umlauf/) a composite (and no markup) |
| an unclassified rating | 1: [Aos Fatos](https://www.aosfatos.org/noticias/foto-antiga-da-rua-25-de-marco-cheia-circula-em-posts-como-se-fosse-recente/) "distorcido" (added in M5-08) |
| a row near a limit | 1: [Maldita](https://maldita.es/malditobulo/20220711/madrid-orgullo-lgtbi-2022-basura/) (its "Bulo", unclassified then, added in M5-08) |
| the page not fetched | 2: [Africa Check](https://africacheck.org/fact-checks/meta-programme-fact-checks/photo-flooded-nairobi-streets-2016-not-november-2021) and [AFP](https://factcheck.afp.com/doc.afp.com.D7DU7ZQ) answered 403 to plain HTTP (B-197) |

- Ratings: 8 strings seen. 2 were unclassified (`Bulo`, `distorcido`, both `false_context` since
  M5-08) and 0 misclassified. No genuine false-context rating was withheld by a negation word.
- Fact Check Tools API: a payment card was asked at Google Cloud sign-up (free tier, nothing
  charged). Four text searches and one image search ran; the `--image-url` policy refused an
  imported row and the subject path, and accepted an index-reported `crop` row. The five answers
  are committed as trimmed fixtures (M5-10), after a key scan.
- Sun (`CONTEXT_CONTRA`), on four public Wikimedia Commons photos whose EXIF gives the time and
  place: three run at a false and at the true time, the dusk case at the true time only.
  Mismatches 3 of 3 where expected; false mismatches 0 in 4 true-time runs (at dusk the sun
  was 0.3-4.9 degrees up).
- Weather: information only; nothing cited, no verdict changed. Both weather cases were recycled
  photos of the same kind of event, so the weather fit the false claim. I-019 (weather rules that
  decide) stays parked.
- Archive URL forms, checked against [archive.today's FAQ](https://archive.ph/faq) and
  [Archive-It's Wayback URL help](https://support.archive-it.org/hc/en-us/articles/208333963-About-Wayback-URLs):
  three documented forms gave no origin. Two are read since M5-08 (archive.today `:` dates,
  Archive-It `/org-<n>/`). `/newest/` and `/oldest/` stay out (ADR-0025 A6).
- Release checks on `main` c5379c7 (M5-11, after the M5-08 to M5-10 fixes), run one after
  another:

| Check | Result |
|---|---|
| Linux full suite (container, Ubuntu 24.04.5, Python 3.15.2) | 6728 passed, 7 skipped, 35 xfailed |
| Windows, Python 3.11.15 | 6635 passed, 100 skipped, 35 xfailed |
| Windows, Python 3.14.6 | 6658 passed, 77 skipped, 35 xfailed |

  An earlier run on 6397ec3 also passed, after #123 fixed an M5-02 test that failed on
  Python 3.11.
- Issues and where they went: N-1, N-3 to N-5 and N-7 were fixed in M5-08, and so were A-1 and
  A-3. N-2 led to the trimming tool (M5-09) and the real fixtures (M5-10). N-6 is B-197. B-198 to
  B-200 came from the M5-08 reviews, and the M5-06 echo and archive questions that no case met are
  B-210 to B-216.

### M6 Agent integration (closed 2026-11-30)

- **End-to-end runs (M6-05, 2026-11-24 to 2026-11-25, `main` at a4fed1a).** A Claude Code session
  with only the installed skill folder checked eight items, seven with a published fact-check and one
  genuine signed capture, each once without keys and once with the Fact Check key (16 runs). Platforms: native Windows 11 (Python 3.14.6, exiftool
  13.59, ffmpeg 9.0.2, Chrome 157-158) and an offline replay of every keyless run in an Ubuntu 24.04
  container. The items: three out of context
  ([Mimikama](https://www.mimikama.org/?p=429078),
  [Maldita](https://maldita.es/desinfo/20261028/imagen-muestra-un-el-tren-descarrilado-en-toledo-el-28-de-octubre-de-2026/),
  [Lead Stories](https://leadstories.com/hoax-alert/2026/07/fact-check-image-trump-posted-as-retribution-against-iran-does-not-show-july-2026-us-bombing-its-june-2025-israeli-attack.html)),
  two AI-generated
  ([Lead Stories](https://leadstories.com/hoax-alert/2026/08/fact-check-fake-before-and-after-images-of-nepal-flood-damage.html),
  [Lead Stories](https://leadstories.com/hoax-alert/2026/02/fact-check-plane-fire-picture-after-cartel-leader-killing-is-ai-generated.html)),
  one edited ([Lead Stories](https://leadstories.com/hoax-alert/2026/05/fact-check-its-an-edited-image-of-trump-not-original-ap-news-photo-showing-how-he-really-looked.html)),
  one video ([PolitiFact](https://politifact.com/article/2026/mar/02/these-videos-dont-show-us-strikes-in-iran-and-coun/))
  and one genuine signed capture (a Pixel 10 Pro camera original from Wikimedia Commons,
  CC BY-SA 4.0). Languages de, es, en, zh; six regions.
- **Result: 5 of 16 decided, 0 wrong** (no keys 2 pass, 6 miss; keys 3 pass, 5 miss). Every run
  took 7-21 minutes; no step took more than twice its expected range. The agent started the skill
  by itself in 16 of 16 runs and asked the one question once, after intake.

| Cause of the misses | Runs | Fixed in |
|---|---|---|
| the search stopped on a copy that cannot decide (a logo card, a later review copy, an undated short video) | R2, R6, R7 | M6-17 (the stop test) |
| a review's own copy gave no fact-check tag (no AI or edit tag; the lead picture only) | R3, R4, R6 | M6-18 (`FACTCHECK_AI`, `FACTCHECK_EDIT`, a review's own picture) |
| a PageSpeed picture name lost its archive date | keyed R5 | M6-14 |
| the earliest copy was a row near a limit | R4 | M6-14 (citing the copy's own row) |
| a signed capture's time was not used for the time claim | R8 | M6-20 |
| a frame between keyframes was never compared | R7 | M6-19 (sampled frames) |

- **Procedure departures:** Git Bash rewrote `--pointer` in 15 of 16 runs (M6-13); agents
  restarted runs to undo an item (M6-15, withdraw); answers ran to 13-16 lines and paraphrased the
  verdict (M6-15); a refused draft gave no visible reason (M6-15).
- **Linux replay:** equal verdicts in all eight runs. R1's deciding row was `crop` on Windows and
  `edited` on Linux without a near-limit flag (B-106 met on a deciding row; M6-19 refined the
  alignment and added the small-residual flag). An uncited row of R5 changed class too.
- **Baseline without the skill** (the same files and prompts, one fresh assistant each): Opus 5.5
  without tools agreed with the fact-check in 6 of 8, with web search in 7 of 8 (one mixed); Sonnet
  5.5 without tools in 2 of 8. Every fact-checked item has a published review, which a text search
  finds; the plain answers carry no file-backed evidence, and two called the edited picture genuine.
- **Deferred data (M6-05):** no evidence strength strictly between 1 and 1.5, every deciding gate
  at 10-20 (the floor 1.5, ADR-0030 section 7); the one signed file read `Trusted`; no unsigned
  generative-edit declaration; at most 128 match rows per call (no split needed); 17 Bing
  searches without a `parse_failed`; 13 Lens searches with 2-3 puzzle attempts and 40-60 s each
  (120 s `VERIFY_WAIT_S` kept); none of the M5-06 echo and archive forms met. Re-filed as B-228 to
  B-239.
- **Re-validation after the fixes (M6-12, 2026-11-28, `main` at f4250cf).** Tier A re-measured the
  16 runs offline from their own records (the copies re-cited on the new records): 13 of 16 reach
  the expected verdict, 2 are expected search misses (the keyed runs never fetched the deciding
  page), 1 is a miss, 0 wrong. Tier B, four live sessions (R2, R5, R7, R8): 3 of 4 pass, R7 a
  miss, 0 wrong; the search stop test, the fact-check step, withdraw instead of restart and the
  relayed answer all held. The Linux replay of the four live runs gave equal verdicts, rows and
  timelines.
- **Re-check of the M6-12 fixes (M6-28, 2026-11-30, `main` at 6459e7e), offline:** the five tier-A
  boards that refused a verdict give their projected verdict directly (M6-25); the other eleven
  give a verdict equal to M6-12's (M6-27); keyless R5's review copy gets `FACTCHECK_AI` (M6-27);
  R2's answer names its earliest dated cited copy (M6-26).
- **The video item stays a miss:** the footage a news or review page shows is another rendition
  (a 768x768 still, a three-panel composite, a pillarbox) of the circulating 320x564 re-encode,
  and aligns at 18-24 dB, under the copy limits (B-254, by M7-01); one review site refuses
  automated fetches (I-024).
- Release checks on `main` 6459e7e (M6-28, after the last code task), run one after another:

| Check | Result |
|---|---|
| Linux full suite (container, Ubuntu 24.04.5, Python 3.15.2) | 9102 passed, 9 skipped, 39 xfailed |
| Windows, Python 3.11.15 | 9005 passed, 106 skipped, 39 xfailed |
| Windows, Python 3.14.6 | 9028 passed, 83 skipped, 39 xfailed |

  The M6-05 release check on a4fed1a failed on Windows with Python 3.11 (a settings file nested too
  deeply; fixed in M6-13).
- Issues and where they went: the M6-05 findings were decided in M6-11 (ADR-0030) and fixed in
  M6-13 to M6-24; the M6-12 findings F1, F3 and F5 in M6-25 to M6-27 (ADR-0031); F2 and F4 are
  B-254 and I-024. Kept as known limits or parked: R6's colour-shifted agency original stays
  `different` (R6 now passes through `FACTCHECK_EDIT`; B-240, by M7-01), a timing test that fails under
  load (B-241), and a geolocation step (G10, I-018). The audits' open questions and the reviews' smaller follow-ups are B-260 to
  B-306.

### M7 Launch (closed 2026-12-11)

- **The benchmark (M7-06, runs 2026-12-03 to 2026-12-07, frozen build `a513128`).** Set `v1`: 12 held-out
  items (published fact-checks of the 12 months before selection; 4 out of context, 3 AI-generated,
  2 edited, 2 videos, 1 genuine; 4 languages, 8 regions) and 9 development items (the eight M6-05
  items and B-257's video). One fresh Claude Code session per item, keyless, on native Windows 11
  (Python 3.14.6, exiftool 13.59, ffmpeg 9.0.2, Chrome 158) with the maintainer at the screen; every
  skill copy equal to the frozen folder and every item file equal to its recorded SHA-256.
  Method, items, fact-check links and the scorer's tables: [`BENCHMARK.md`](BENCHMARK.md).
- **Result: held-out 3 of 12 decided and correct, 0 wrong** (25 %, 95 % interval 9-53 %);
  development 7 of 9, 0 wrong. The skill started by itself and asked the one question once in all
  21 runs; runs took 5-43 minutes (videos 25-43).

| Cause of the held-out misses | Items | Where it went |
|---|---|---|
| the review shows the picture marked up (a stamp, label, collage or a screenshot of the post), which matches as `different` | 0004, 0005, 0007, 0008, 0010, 0011 | B-313 (two of them also `review-refuses-fetch`) |
| the review's picture matched, but its rating label was not in the table ("Nothing New", "Predates It") | 0001, 0003 | M7-09 |
| the genuine item is an annotated screenshot: every claim supported, the clean copies match only as `crop` | 0012 | a stated limit ([`LIMITATIONS.md`](LIMITATIONS.md)); B-314 |

- **Departures and findings:** 17 of 21 replies ran past `answer.md`'s five lines, and one went
  beyond the picture to the person shown (M7-10: at most eight lines, no statements about a person
  beyond the picture); under Windows PowerShell 5.1 a JSON claim value lost its quotes (M7-07);
  agents' own scripts over result records failed in five runs (B-320); video `match.py` calls took
  5.5-10 minutes, one at the 600 s limit (B-319); logs written outside the run (B-321); Google Lens
  before the stop test once (B-322).
- **Linux replay** (Ubuntu 24.04, ffmpeg 6.1.1) of the 12 held-out runs: equal verdicts, match
  rows and timelines. The two videos' `change` and `fill` keyframes differed between the ffmpeg
  builds (the gray conversion and near-ties in the sharpness choice); M7-08 pinned the filter chain
  and added a 5 % sharpness margin (ADR-0023, amendment of 2026-12-09).
- **Install check:** Claude Code found and ran the installed skill in 21 of 21 runs; Codex
  (codex-cli 0.174.0) found it and ran it to a verdict and report; Gemini CLI installed and started
  but its free-tier quota ran out before a tool call. The GitHub listing shows one skill.
- **Data for open items:** the M6 audit questions on search echoes, redactions and proxies met
  nothing that changes a verdict (B-326 to B-332); a colour-shifted original (B-333) and other
  video renditions (B-334) were met as declared; overlay rows record no flagged area (B-318);
  unlisted verdict wording in drafts (B-317); unclassed rating labels (B-316); a "Falsch" rating
  of a fakery claim about a genuine photo, which with ClaimReview markup and a near-duplicate picture
  would tag `FACTCHECK_MATCH` (B-315); no
  TikTok AI label was set.
- **Re-measure after the fixes (M7-11, 2026-12-09, `main` at `b106cfa`)**, offline on copies of the
  runs: bench-held-0001 and -0003 now give `OUT_OF_CONTEXT` through `FACTCHECK_MATCH` (the M7-09
  labels), bench-held-0006 gains `FACTCHECK_AI`; every other re-measured copy is unchanged (one
  explained note). Six runs whose fact-check tag came from a record made under the earlier rating
  table cannot be re-measured and keep their recorded pass (B-339); a new match record of each
  gives the same tag. Scored: held-out 3 pass, 7 miss, 0 wrong, 2 not run; development 3 pass,
  2 miss, 0 wrong, 4 not run ([`BENCHMARK.md`](BENCHMARK.md#after-fixes-on-this-set)). Both videos
  now give equal keyframes on Windows and Linux.
- Release checks, run one after another:

| Check | `a513128` (M7-06) | `b106cfa` (M7-11) |
|---|---|---|
| Linux full suite (container, Ubuntu 24.04.5, Python 3.15.2) | 9,537 passed, 2 failed (README test false positives) | 9,707 passed, 9 skipped, 40 xfailed |
| Windows, Python 3.11 | 9,405 passed, 34 failed (uv cache warmed for 3.14 only) | 9,607 passed, 109 skipped, 40 xfailed |
| Windows, Python 3.14 | 9,462 passed | 9,630 passed, 86 skipped, 40 xfailed |
| Workflow `windows` | cancelled at its 40-minute limit; passed on `b8ca4f4` | success (3.14, 3.11) |

  The failures on `a513128` were in the test harness and were fixed in #185. After
  `b106cfa` only M7-13's move changed files outside `docs/`: tests, development tooling and four
  comments and docstrings in the skill, no code; the maintainer confirmed on 2026-12-11 that the
  `b106cfa` checks still hold.
- Issues and where they went: the four fixes M7-07 to M7-10 before the release; the rest is
  B-309 to B-340 (B-315 to be decided before the release).

### M8 Agent judgement (closed 2026-12-17)

- **The pilot of the open judgement mode (M8-06, runs 2026-12-15 and 2026-12-16, skill commit `677c38d`).** Eight
  items of set `v1`, which is no longer held out, so never a headline: four the first run passed and four strict
  misses. Each was run three times, unattended: open with `claude-opus-5-5` (`open-a`), open with
  `claude-sonnet-5-5` (`open-b`), and strict with `claude-opus-5-5` (`strict-a`). Each run was a fresh headless
  Claude Code session in its own work folder, with fixed answers to the opening questions: the upload allowed,
  nobody at the screen, so Bing in a window and no Google Lens. Two more runs were attended, open, with the real
  questions. Keyless, on native Windows 11 with Chrome; the screen was locked during the batch, and the Bing
  window still worked. Method, items and tables: [`BENCHMARK.md`](BENCHMARK.md#pilot-of-the-open-judgement-mode-m8-06).
- **Result:**
  - The agent's verdict was a pass in 18 of 18 runs, with both models and no new label.
  - The rules' verdict, `pass / miss / wrong`: `strict-a` 4 / 4 / 0, the same outcomes as in M7; `open-a` 2 / 6 / 0;
    `open-b` 3 / 5 / 0.
  - No verdict was wrong.
  - In all 13 disagreements the rules gave `UNVERIFIED` and the agent matched the fact-check.
  - The two models gave the same verdicts on all 8 items; only the confidence differed, on 3 items.
  - All 24 unattended runs finished within their limits (photos 4-9 minutes, the video 13-14). None asked a
    question, and none had a refused call.
- **Findings:**
  - The rules decided less often in open runs: `open-mode.md` sent review pages found by text through
    `fetch.py --url`, which gives no fact-check gate. Fixed by M8-07 (`factcheck.py import`).
  - Bing answered 14 of 35 uploads with images for a text search of its own label. M8-08 recognises the answer
    as `text_search` and searches again in a new profile, at most three searches a call.
  - The scorer's per-label Markdown is wide (B-345).
- **Linux:** every rules' verdict of the pilot (the 24 runs, the 2 attended runs and the lock check, a run made
  first with the screen locked) was derived again offline in a container from the pilot commit, with no
  network: all equal.
- **Re-check after the fixes (2026-12-16, `ba1843c`)**, instead of a second batch:
  - Offline replays of three open runs with the review imported by `factcheck.py import` decide by
    `FACTCHECK_AI` and `FACTCHECK_EDIT`, and a failed Bing search stays stated in the report.
  - The three Bing pages that had failed twice read as `text_search`; the other 24 saved pages give the same
    candidates as before.
  - Two new unattended open runs (`claude-sonnet-5-5`) imported the reviews, and the rules decided as the agent
    did.
  - Of eight direct Bing calls, six gave results on the first search and one on the second. One met a third
    answer, Bing's web search for its label, which still ends `parse_failed` (B-344).
  - Ending a search on the first poll that reads `text_search` was kept: no early reading was seen.
- Release checks, on `ba1843c` (`main` after M8-07 and M8-08), run one after another:

| Check | Result |
|---|---|
| Linux full suite (container, Ubuntu 24.04.5, Python 3.15.3) | 9,990 passed, 9 skipped, 43 xfailed |
| Windows, Python 3.11 | 9,888 passed, 111 skipped, 6 deselected, 43 xfailed |
| Windows, Python 3.14 | 9,911 passed, 88 skipped, 6 deselected, 43 xfailed |

  After `ba1843c`, the pilot section of `BENCHMARK.md` (#216) changed one test (the pin of the v1 "Results" section),
  and the close changed test docstrings and two comments in the skill, no code. On 2026-12-17 the maintainer
  confirmed that the recorded checks still hold.
- Issues and where they went: M8-07 and M8-08 before the close; the rest is B-344 to B-353 (B-344 and B-345
  from the pilot; the open questions of the open mode's wording and skipped searches, B-348 to B-350).

### M9 Claims mode (closed 2026-12-24)

- **The claims pilot (M9-11, 2026-12-23, skill commit `aab1ff9`).** Ten texts frozen before the first run: five that a
  fact-checker had rated, and five true statements of which four were words of the office that published the figure or
  decision. English, Spanish, German and French. Development items with unattended runs, so never a headline. Each text
  was run three times: open with `claude-opus-5-6` (`open-a`), open with `claude-sonnet-5-6` (`open-b`), and strict with
  `claude-opus-5-6` (`strict-a`). Each run was a fresh headless Claude Code session in its own work folder, keyless, on
  native Windows 11. One more run was attended, with a link and the real opening question. Method, items and tables:
  [`BENCHMARK.md`](BENCHMARK.md#pilot-of-claims-mode-m9-11).
- **Result:**
  - No verdict was wrong, by the rules or by an agent.
  - The agent's verdict was a pass in 20 of 20 open runs, the same with both models on every item.
  - The rules' verdict, `pass / miss / wrong`: `open-a` 7 / 3 / 0; `open-b` 8 / 2 / 0; `strict-a` 7 / 3 / 0.
  - 7 of the 8 misses are one case: a figure only one office produces, checked in that office's own text.
- **Findings:**
  - Whether sites that pass on one release are one source or several was left to the agent, and the runs did not agree.
    Six of the rules' 22 passes rest on such sites. M9-12 made the method say that they are one source; the runs were
    not repeated.
  - A `$` inside a double-quoted argument is changed by the shell before the script sees it. The method now says how to
    write such words (M9-12).
  - Seven fetches met a PDF, which `fetch.py` did not read then (B-381).
- **Linux:** the rules' verdict and the text comparisons of every unattended run were derived again offline in a
  container: all equal.
- **M9-12** was tried with fresh agent sessions on a recorded synthetic web, three rounds, each once open and once strict:
  the rules gave `UNVERIFIED` for a figure with one record in every run, and the open runs' own verdict was `SUPPORTED`
  (medium), with that record cited.
- **One Python version (M9-02, M9-03, ADR-0037).** On native Windows the offline suite took 589 s with
  `pytest -n auto` (12 workers), against 3,479 s in one process a few commits earlier, with the same tests collected as on
  Linux. The scripts and both platforms' checks are on Python 3.14 alone since then; the `windows` workflow passed on
  3.14.11 in 1,292 s.
- **Five tests of M9-06 and M9-08 failed on native Windows** when the full suite first ran there again, by mistakes in
  the tests (path separators, deleting a read-only file). Fixed in #240, before the release checks.
- Release checks, on `d29b6c8` (`main` after #245; its pull request head `7494015`, which they ran on, has the same
  files), one after another:

| Check | Result |
|---|---|
| Linux full suite (container, Ubuntu 24.04.5, Python 3.14.11) | 11,380 passed, 9 skipped, 49 xfailed |
| Windows, Python 3.14.6 (`pytest -n auto`) | 11,301 passed, 88 skipped, 49 xfailed |

- Issues and where they went: M9-12 before the close; the fixes left are M10 (B-357 to B-380); new functionality, very
  large runs and developer clean-ups are M11 (B-381 to B-385); a regression case of an open run waits for a way to replay
  one (B-355).

### M10 Fixes after claims mode (closed 2026-12-25)

No new functionality: the fixes of the open points of M9 (M10-01 to M10-06, ADR-0038). There was no new pilot: apart from
two dry runs of the instructions, the fixes were checked on recorded runs, on native Windows 11, as "Re-checking fixes on
recorded runs" describes (M10-90, 2026-12-25, skill commit `a541580`). The milestone's specs are in
`git show 29dc960:docs/dev/tasks/`.

- **Claims runs.** Copies of all 32 recorded runs of the M9-11 pilot (the 30 scored ones, the trial and the attended run)
  were checked and their verdicts derived again:
  - every verdict is the same, and every `board.py check` passes;
  - every recorded report draft passes the stricter wording check;
  - all 38 text comparisons are the same;
  - one note is worded anew: it now names the page's own site beside the publisher it counts as, as intended.
- **Media runs.** Copies of 26 recorded runs of the M8-06 pilot, with `match.py` run again for their 37 match records:
  - none of the 1,070 rows changed its class or its tags;
  - the 7 evidence items that rest on a fact-check tag, in 6 runs, get the same tag from the new record. On the old record
    `board.py check` reports `GATES_CHANGED` for these 6 runs, as expected: the rating table has a new hash (M10-02). So no new
    verdict can be written for them, and their recorded verdicts stand;
  - the verdict of the other 20 runs is the same under v0.3.0 and under the new skill.
- **What the replay cannot show.** No recorded run cites two sites of one listed agency, leaves a private statement
  unchecked, or has an origin from a name with `ß` or a hidden copy on a Google proxy. That these fixes work is shown by
  their tests only.
- **Dry runs of the instructions (M10-06).** Two fresh agent sessions, one strict and one open, checked a text of five
  claims on a recorded synthetic web. No command was refused for its form, and the strict answer kept its line limit and
  linked every source.
- **Search links.** The four addresses that `search.py links` writes (EUvsDisinfo, Google, Bing, DuckDuckGo) were opened
  from a local machine; each showed the results for the query.
- Release checks, on `29dc960` (`main` after #256; the Linux suite ran on the pull request's head `f8c5761`, which has the
  same files), one after another:

| Check | Result |
|---|---|
| Linux full suite (container, Ubuntu 24.04.5, Python 3.14.11) | 12,434 passed, 9 skipped, 51 xfailed |
| Windows, Python 3.14.6 (`pytest -n auto`) | 12,354 passed, 88 skipped, 51 xfailed, 1 failed; it passed when run alone |

- **The one failure on Windows** was an installed-folder test whose script never started. In three more runs of its file, two
  had the same failure for another script each. There uv reported `Access is denied. (os error 5)` on a file it had just
  written; for the first failure the message was not kept, so the same cause is assumed. No defect of the skill was found
  ([`TESTING.md`](TESTING.md#windows)).
- Issues and where they went: B-343, B-348, B-357 to B-380, B-386 and B-387 are done. Smaller points that the fixes and
  their reviews found are B-388 to B-397, and an addition to B-337.

### M11 Claims mode, extended (closed 2026-12-29)

What was left out of claims mode at first (ADR-0039): a listed statistics office's record supports its own figure alone,
PDFs are read, more archive and proxy addresses are credited to the site they copy, and large runs are faster (M11-01 to
M11-06). The pilot and its checks led to five fixes (M11-07 to M11-11). The milestone's specs are in
`git show 0d35d32:docs/dev/tasks/`.

- **The pilot (M11-90).** 14 unattended runs on seven new texts, on native Windows 11, 2026-12-27, with the skill at
  `0890a45`: no wrong verdict, and no false figure supported by an office's record. The rules decided 7 of the 14 runs, the
  agent all 7 of its open runs. The results, the misses and their causes are in
  [`BENCHMARK.md`](BENCHMARK.md#pilot-of-the-extended-claims-mode-m11-90); its rows are a pilot, never a rate.
- **Recorded claims runs.** Copies of the 32 runs of the M9-11 pilot were checked and their verdicts derived again three
  times: at `0890a45`, after M11-07, and on the release commit `0d35d32`:
  - at `0890a45` five verdicts went from `UNVERIFIED` to `SUPPORTED` (medium), each through the new exception, as intended;
    the other 27 stayed, every `board.py check` passed, and all 38 text comparisons were the same;
  - the two later replays gave the same results as the first;
  - `report.py` refuses the recorded drafts of 6 runs, which call a claim undecided that the rules now support.
- **The pilot's own 15 runs** (the trial included) were derived again on Linux, without a network, with equal verdicts,
  comparisons and PDF texts; and on Windows after M11-07 and on `0d35d32`. One claim gained the office's record ("67 million" on
  "67.0 million"), and no verdict changed.
- **PDFs.** Eight real files (five of statistics offices, three older TeX papers) were read beside their pages. The offices'
  figures were right, but two TeX papers were stored as signs without meaning and without a note, which M11-10 fixes. On 31
  files (548 pages; public offices in seven languages, and papers) the fix does what was measured before it: 18 texts are
  unchanged, 10 changed only in lines that now hold `�`, and 3 files whose fonts name no letters give no text and say so.
- **Windows.** A PDF reader that hangs leaves no process behind. PowerShell 5.1 drops the double quotes inside an argument,
  so the method now writes such quotes with “ and ” (M11-11); a test runs that example in `powershell.exe`.
- **Speed (M11-04).** `board.py check` on made-up runs with 30 items: 21.5 s before and 1.6 s after with 200 pages, 134.7 s and
  5.1 s with 500.
- **What the recorded runs cannot show.** None holds a copy on one of the newly listed services, or a private statement that
  is also a claim. That M11-03 and that part of M11-05 work is shown by their tests only.
- Release checks, on `0d35d32` (`main` after #275), as GitHub workflows started by the maintainer:

| Check | Result |
|---|---|
| Linux full suite ([`ci`, tier `full`](https://github.com/mldll/is-it-really-real/actions/runs/52404120379)) | 13,866 passed, 13 skipped, 71 xfailed |
| Windows, Python 3.14 ([`windows`](https://github.com/mldll/is-it-really-real/actions/runs/52404153872)) | 13,790 passed, 89 skipped, 71 xfailed |

- **The Windows suite had been red since M11-04** (30 failures, seen on 2026-12-27): 29 tests deleted a run whose input is
  read-only, which Windows refuses, and one showed a small defect, JSON nested 100 to 128 levels refused on Windows only.
  M11-08 fixed both.
- Issues and where they went: B-028, B-083, B-095, B-331, B-381 to B-385, B-391 and B-394 to B-397 are done. What the pilot,
  the fixes and their reviews left open is B-399 to B-420, and an addition to B-392.
