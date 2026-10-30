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
