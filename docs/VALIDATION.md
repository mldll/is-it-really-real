# Real-data validation

What the skill has been checked against outside the offline test suite: real photos and videos,
real services, and the platforms it runs on. Offline tests (`docs/TESTING.md`) prove the logic on
synthetic inputs; this page records how the tools behaved on real material.

Entries are added when a milestone closes (`docs/dev/WORKFLOW.md`, "Milestone close"). They link
published fact-checks rather than reproducing media, and never include material about private
individuals.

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
  Linux machine; `docs/dev/validation/README.md`).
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
