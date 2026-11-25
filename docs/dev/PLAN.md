# Plan

Single source of progress. Tick a task only when its spec says `Status: done`.

- Tags: `[ARCH]` = the maintainer approves the deliverable; `[MAINTAINER]` = the maintainer
  performs it (runbook in `docs/dev/validation/`). Untagged tasks are implemented and merged by
  Claude per `docs/dev/WORKFLOW.md`.
- Specs: `docs/dev/tasks/<ID>-<slug>.md`. Specs marked `Status: outline` are expanded by the
  milestone's `-00` task before implementation. Dependencies are listed in each spec under
  "Depends on".
- Every milestone ends with `Mx-99 Close milestone` (`/close-milestone`): decisions and follow-ups
  are harvested into durable docs and the backlog below, then the milestone's specs and runbooks
  are deleted (`docs/dev/WORKFLOW.md`, "Document lifecycle").

## M0 Foundation - done 2026-10-26

Shared library `irr_common` (envelope, run directory, hashing, CLI helpers, cached HTTP client
with offline replay), synthetic media fixtures, `doctor.py`, the inline-dependency check, and
native Windows support ([ADR 0006](../decisions/0006-windows-runtime-support.md)). Rules and
layout: `docs/ARCHITECTURE.md`, `docs/SCRIPT-CONTRACT.md`, `docs/TESTING.md`; validation:
`docs/VALIDATION.md`.
Task specs and runbooks: `git show 9d5783a:docs/dev/tasks/` and
`git show 9d5783a:docs/dev/validation/` (archived at milestone close).

- [x] M0-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M1 Evidence board - done 2026-10-27

`board.py` and `irr_common/board*`: claims, evidence intake with file hashing, pointers and
quote checks, gate predicate registry, canonical origins and scoring, verdict derivation, and
`check`/`rank`/`verdict` (`report/verdict.json`), held by property tests for every invariant
and adversarial audits. Rules: `docs/EVIDENCE-RULES.md` (ADR-0007 to ADR-0009); worked cases
and the maintainer's rule decisions: `docs/BOARD-WALKTHROUGH.md`; layout: `docs/ARCHITECTURE.md`.
Task specs and runbooks: `git show f848765:docs/dev/tasks/` and
`git show f848765:docs/dev/validation/` (archived at milestone close).

- [x] M1-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M2 Intake - done 2026-10-30

`intake.py` (`intake.json` + `intake.md`) with `irr_common` readers for hashes and thumbnails,
EXIF/XMP/IPTC metadata (exiftool, Pillow fallback), C2PA manifests validated offline against
bundled trust lists, JPEG fingerprints, and `keyframes.py` for video; every output is recorded
in the run's output ledger and the board accepts only traced outputs with declared families and
origins (ADR-0011). Gate predicates `C2PA_CAPTURE`, `C2PA_AI` and `META_AI` (ADR-0013), predicate
errors give `UNVERIFIED` (ADR-0012), exiftool and ffmpeg in CI (ADR-0010). Real-file results:
`docs/VALIDATION.md`; layout: `docs/ARCHITECTURE.md`; services: `docs/DATA-SOURCES.md`.
Task specs and runbooks: `git show 6b99bd6:docs/dev/tasks/` and
`git show 6b99bd6:docs/dev/validation/` (archived at milestone close).

- [x] M2-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M3 Provenance - done 2026-11-05

Reverse image search (`revsearch.py`: links, imported result lists, TinEye and Cloud Vision APIs;
`browsersearch.py`: Bing and Google Lens in a local browser), safe fetching of pages and their
pictures (`fetch.py`), pixel matching with alignment, turned and mirrored copies, area and tone
fallbacks (`match.py`), and Wayback dating of the exact image bytes (`firstseen.py`), with the
gate predicates `NEAR_DUP`, `LOCAL_EDIT`, `EARLIER_COPY`, `ORIGIN_TRACED`, `ORIGIN_AI` and
`C2PA_AI_EDIT`, derived origins and merges by linking objects (ADR-0014 to ADR-0020) and the
first offline regression case (`cases/ooc-0001`). Rules: `docs/EVIDENCE-RULES.md`; real-case
results: `docs/VALIDATION.md`; services: `docs/DATA-SOURCES.md`; layout: `docs/ARCHITECTURE.md`.
Task specs and runbooks: `git show ed1fba2:docs/dev/tasks/` and
`git show ed1fba2:docs/dev/validation/` (archived at milestone close).

- [x] M3-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M4 Forensics and AI-generation signals - done 2026-11-13

Pixel forensics as capped `detector` evidence of the subject that only supports
`H:manipulated` (`forensics.py`: error level analysis, noise residual, JPEG double compression,
copy-move), open generator watermarks (`aigen.py`, tag `WATERMARK_AI`) and optional local
detector plugins (ADR-0021); detector families and declared origins for every schema, the IPTC
source-type revisions (ADR-0022) and the provenance rule decisions carried over from M3 (ADR-0023:
origins and merges, the earliest copy over the whole run, rows near a limit give no gate tag,
keyframes per scene). Thresholds measured on a real mixed set: `docs/VALIDATION.md`; rules:
`docs/EVIDENCE-RULES.md`; layout: `docs/ARCHITECTURE.md`; parked options: `docs/dev/IDEAS.md`
I-011 to I-017.
Task specs and runbooks: `git show 54f5813:docs/dev/tasks/` and
`git show 54f5813:docs/dev/validation/` (archived at milestone close).

- [x] M4-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M5 Context and existing fact-checks - done 2026-11-19

The skill checks a claim's time and place against the sun's position (`context.py sun`,
`CONTEXT_CONTRA`) and the weather (`context.py weather`, information only), and finds existing
fact-checks (`factcheck.py`, ClaimReview markup in `fetch.py`, `FACTCHECK_MATCH` on a review
page's own picture), with ADR-0025 and ADR-0026 implemented in the board
(`docs/EVIDENCE-RULES.md`, `docs/ARCHITECTURE.md`). It was validated on real cases and
recordings (`docs/VALIDATION.md`), and real fact-check fixtures were committed through a
privacy-checked trimming tool (`docs/TESTING.md`). Task specs and runbooks:
`git show dfc0cee:docs/dev/tasks/` (archived at milestone close).

- [x] M5-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M6 Agent integration

- [x] M6-00 [ARCH] Expand M6 specs (SKILL.md structure, report format)
- [x] M6-06 Board rules and output guards of ADR-0028
- [x] M6-07 `crop.py` (crops and zooms of pictures in the run)
- [x] M6-08 The skill's settings file and the report mode
- [x] M6-09 Every board's subject files measured by intake (ADR-0028 Q3 (b) 1, without the M6-06 condition)
- [x] M6-03 `evidence.py` evidence image
- [x] M6-02 `report.py` (report.md, report.json from the board)
- [x] M6-01 `SKILL.md` media procedure and references
- [x] M6-04 Dogfooding setup and three recorded end-to-end runs
- [x] M6-10 Open notes in every verdict and two-origin AI corroboration (decided by the maintainer on 2026-11-23, from M6-04)
- [x] M6-05 [MAINTAINER] Real end-to-end runs on fresh items; collect failures
- [x] M6-11 [ARCH] Decisions on the M6-05 findings with the maintainer; create the fix tasks
- [x] M6-13 Windows and portability fixes from M6-05 (Git Bash pointer, Python 3.11 settings depth)
- [x] M6-14 Timeline: rewritten picture names (mod_pagespeed) and citing the earliest copy
- [x] M6-15 Board and report input checks; evidence withdraw (ADR-0030 section 8); answer and verdict wording
- [ ] M6-16 Page text and the evidence image
- [ ] M6-17 Search procedure and run hygiene (Lens in the person's browser, no stop on undecidable copies)
- [ ] M6-18 Fact-check and overlay rules (ADR-0030 sections 1-3)
- [ ] M6-19 Video frames and alignment stability (ADR-0030 sections 4-5)
- [ ] M6-20 C2PA signature time, strength floor and clamps (ADR-0030 sections 6-7)
- [ ] M6-21 An archive outage never eases an AI verdict (ADR-0030 section 10; decided by the maintainer on 2026-11-25, from M6-14)
- [ ] M6-12 [MAINTAINER] Release checks and a reduced re-validation after the M6-05 fixes
- [ ] M6-99 Close milestone (harvest decisions and follow-ups, archive specs)

## M7 Launch

- [ ] M7-00 [ARCH] Expand M7 specs (benchmark design, release checklist)
- [ ] M7-01 Benchmark set from published fact-checks + scorer
- [ ] M7-02 README with demo, case studies, limitations
- [ ] M7-03 Installation via `npx skills add` and multi-agent compatibility check
- [ ] M7-99 Close milestone (harvest decisions and follow-ups, archive specs)
- [ ] M7-04 [MAINTAINER] Audit the full history, make the repository public, release v0.1.0 (runs after M7-99, on a clean tree)

## M8 Claims mode (text fact-checking)

- [ ] M8-00 [ARCH] Design claims mode from `docs/research/verification-landscape.md`

## M9 Optional MCP server

- [ ] M9-00 [ARCH] Decide whether to add an MCP interface over the same functions

## Backlog

Open follow-ups moved here at milestone close (and decisions taken between tasks). One line
each, with the task or milestone they must be done by; milestone kickoff tasks (`-00`) read
the items targeted at their milestone.

Format: `- [ ] B-<NNN> (<origin task>) <description> - by: <milestone, task ID, or "any">`

- [ ] B-003 (M0-03) `envelope.load_json` (was `_load_json`): add a size limit (recursion and digit-limit errors exit 2 since M1-01) - by: any
- [x] B-007 (M0-04) Extend `SECRET_PARAMS` (and header redaction) for each data source's key names, starting with the Fact Check Tools API key - by: M5-00 (placed in M5-03: the key is sent in the `X-goog-api-key` header and never in a URL, envelope, log or cache key; `SECRET_PARAMS` still redacts `key`; no Open-Meteo key, ADR-0026 amendment, I-020)
- [ ] B-008 (M0-06) `doctor.py`: probe answers refused by policy (oversized body, refused redirect) show as "unreachable"; reword as "answered, refused by policy" - by: any
- [ ] B-010 (M0-07) `check_inline_deps.py`: recognise namespace packages in the scripts directory if one is ever added - by: any
- [x] B-017 (ADR-0008) `SKILL.md` tells the agent to turn the claimed context into time, place and event claims before asking for a verdict (without one, `AUTHENTIC` is impossible), and that an item of strength 1 is neither a gate nor an independent origin - by: M6-01 (placed in M6-01)
- [x] B-019 (ADR-0008) [ARCH] "Strength above 1" has no margin: `nextafter(1, 2)` adds 2e-16 yet makes an item a gate, an origin and a corroboration. Decide on a floor or the Q3 alternative "gate items alone reach T" with real data. Strict xfail `test_strength_just_above_one_adds_no_weight_and_decides_nothing` - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-228 with the M6-05 data
- [ ] B-021 (M1-01) `save_board` checks the revision and writes without a lock, so two writers that read the same revision can both pass (last one wins); add an exclusive lock file if concurrent agents on one run become realistic - by: any
- [x] B-023 (M1-01) Claim text and `PlaceValue.name` accept control and format characters (`show` strips them on output); `report.py` must strip them too, or intake rejects Unicode Cc - by: M6-02 (placed in M6-02)
- [x] B-025 (M1-02) `Evidence.quote` is external text stored as a plain string; mark it untrusted in report outputs - by: M6-02 (placed in M6-02)
- [x] B-026 (M1-02) `observed` evidence may cite any file; require an image (crop or zoom) - by: M6-00 (placed in M6-06 (ADR-0028))
- [ ] B-028 (M1-02) Junctions inside the run are not detected on Python 3.11 on Windows (`os.path.isjunction` is 3.12+); junctions leading out are still refused - by: any
- [ ] B-031 (M1-04) `FAMILY_RE` could refuse kind names (`read`, `observed`, `inferred`) as families; today such a family joins that kind's group, which can only undercount - by: any
- [ ] B-032 (M1-04) `check` could report self-merges and duplicate merges in a hand-edited `board.json` (intake refuses them; scoring handles them harmlessly) - by: any
- [x] B-034 (M1-06) `report.py` must not render a `report/verdict.json` whose `inputs` hashes no longer match the run (a refused `verdict` leaves an older one in place), or must run `verdict` itself - by: M6-02 (placed in M6-02)
- [x] B-041 (M1-07) [ARCH] A time, place or event statement filed as a claim of kind `other` escapes the `AUTHENTIC` requirement (I10); only `SKILL.md` can steer this (with B-017) - by: M6-01 (placed in M6-01)
- [ ] B-045 (M1-08) `board.py rank` lists each detector group at its own strength but does not show that the detector cap reduced their total (two groups of 3 count as `ln 5`, not `ln 9`); show it in the summary (`detector_contribution` is already in `rank --json`) - by: any
- [x] B-046 (M2-00, ADR-0011) Decide whether `report.py` re-runs `intake.py` and compares the gate-relevant fields (C2PA state and source types, AI declarations) with the cited `intake.json`; `verdict` does not re-run intake - by: M6-00 (placed in M6-06 (ADR-0028))
- [x] B-048 (M2-00 review) A time claim with a very long interval or a place claim with a very large radius is trivially `SUPPORTED` by one `C2PA_CAPTURE` item; consider a `check` warning or a `SKILL.md` rule on claim precision - by: M6-00 (placed in M6-06 (ADR-0028 Q9), M6-01 and M6-02)
- [x] B-067 (M2-07) [ARCH] An agent can cite an intake record made without exiftool (Pillow fallback, fewer fields, possibly no XMP declaration) and so avoid the `META_AI` that would conflict with a signed capture; option: no `C2PA_CAPTURE` from a record with `metadata.extractor != "exiftool"`, or `verdict`/`report.py` re-runs intake (B-046). Strict xfail `test_conflict_escaped_by_citing_the_measurement_without_exiftool` - by: M6-00 (placed in M6-06 (ADR-0028))
- [x] B-068 (M2-07) [ARCH] A board with several subject files: citing one file's capture record gives `AUTHENTIC` while another file's record declares AI (EVIDENCE-RULES section 1 defines one image or one video); decide whether `init` refuses several images or the conflict check reads every subject file's record; the same holds for a capture in one file and `C2PA_AI_EDIT` in another (M3-10, M3-11), and `match/diffs/<candidate sha8>.png` is shared by all subjects, so a second subject's `match.py` run overwrites the first one's mask (M3-03). Strict xfail `test_conflict_escaped_in_a_two_file_subject` - by: M6-00 (placed in M6-06 (ADR-0028))
- [x] B-069 (M2-08) `SKILL.md` sets time expectations for intake from M2-08 (about 2-3 s per photo, 5-6 s for a 30 s 1080p video; `docs/VALIDATION.md`, M2 Intake) - by: M6-01 (placed in M6-01)
- [ ] B-071 (M2-08) `intake.md` "metadata summary" reads "incomplete: 0 value(s) refused or cut" when a value was only cut (`truncated`, `dropped` 0); word it from both fields - by: any
- [ ] B-072 (M2-02, M2-08) `run_tool` on Windows kills only the direct child on timeout (with a Chocolatey shim, exiftool's launcher and perl an inner process may survive), and the kill path has not run on a real tool on native Windows; use a Job object or `taskkill /T /F` if leftovers are seen, and exercise it in a Windows runbook or test - by: any
- [ ] B-073 (M2-08) `test_generated_boards_reach_every_verdict[OUT_OF_CONTEXT]` failed once in a full local Windows run (message not kept), then passed in full runs, 3 reruns and 40 `PYTHONHASHSEED` values; keep the output if it recurs and find the cause - by: any
- [ ] B-074 (M2-01) `media`: `ImageOps.exif_transpose` copies the decoded frame (a 200 Mpx RGB image peaks at about 1.2 GB); transpose in place if memory matters for intake or keyframes - by: any
- [ ] B-075 (M2-02) `irr_common.tools`: the output-limit kill runs on the reader thread and could, in a very small window, signal a reaped and reused process group; move it to the main thread if the limit is ever hit routinely - by: any
- [ ] B-076 (M2-02) The Pillow fallback misses the text chunks of an animated PNG after the pixel data (exiftool reads them) - by: any
- [ ] B-077 (M2-05, M2-06) `keyframes.py --out` into a directory holding another video's `irr.keyframes/1` envelope overwrites its `kf-NNNN.png` (intake always uses `intake/keyframes/<sha8>/` and refuses sha8 collisions, so only a direct call can), and a failure after frames were moved into an existing directory leaves them there; refuse such an `--out` and clean up on failure - by: any
- [ ] B-078 (M2-05) `doctor.py` reports ffmpeg as OK whatever its release; report one older than 5.1 (`keyframes.ffmpeg_version` refuses it with exit 3) - by: any
- [ ] B-079 (M2-06) A failure while measuring a later subject file (an undecodable image, exit 2) leaves the earlier files' thumbnails and keyframes in `intake/` with no envelope naming them (not outputs; a rerun replaces them); consider removing them on failure - by: any
- [ ] B-080 (M2-06) `board_store.subject_file` error messages echo the `--file` argument uncleaned (the caller's own argument, not file text); clean it like `intake._shown` if such messages ever carry untrusted text - by: any
- [ ] B-081 (M2-10) `RunDir.output_path` does not refuse `board.json` (only `board.py verdict` and `intake.py` guard it), so a script without its own guard given `--out board.json` replaces the board through `write_output`; refuse it in `output_path`, case-insensitively - by: any
- [ ] B-082 (M2-10) On case-insensitive or normalising file systems (macOS, Windows) one file can have two ledger keys (`resolve()` keeps the given case on macOS), and Windows names such as `.irr.` or an 8.3 short name may reach `.irr/` past `output_path`'s case-folded check; a stale line only re-accepts bytes a script really wrote; not reproducible on Linux (related: B-028) - by: any
- [ ] B-083 (M2-11) `untraced_reason` reads the ledger twice per item and `check` calls it up to twice per `computed` item (O(items x ledger), ledger capped at 16 MiB); cache the latest records per `check` if boards grow - by: any
- [ ] B-084 (M2-11) `declared_families` accepts any family for `irr.test/*` in production too (harmless without a forged ledger line); a production guard could refuse test schemas outright - by: any
- [ ] B-085 (M2-12) An envelope with a UTF-8 BOM or under a non-`.json` name yields no tags and no `UNTRACED_ENVELOPE` note (warnings only; the verdict is unaffected); add the note - by: any
- [ ] B-086 (M2-13) `c2pa_read._status_lists` reads a malformed status list as empty for a delta taken by an ingredient with a manifest and for `activeManifest.failure`; count it as refused (`dropped`) - by: any
- [x] B-087 (M3-00, ADR-0017 section 7) [ARCH] Revisit bundling the C2PA interim trust list with the M6-05 counts of real signed files that read `Valid` only - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-229 with the M6-05 data
- [ ] B-092 (M3-09 audit) [ARCH] Only category `No` is exempt from NFKC in quotes; superscript letters (`Lm`, e.g. U+207F) still fold, so "2ⁿ" matches "2n"; decide whether to exempt superscript and subscript letters too. Strict xfail `test_a_superscript_letter_exponent_matches_a_plain_letter` - by: any
- [ ] B-095 (M3-09 review) `outputs.fetched_file` re-reads and validates every recorded fetch output for each cited item at add and `check` time; cache it per `check` if runs hold many fetches (with B-083) - by: any
- [x] B-103 (M3-14, amended after M3-17 and M3-16) `SKILL.md` runs reverse search in the order of ADR-0019 section 9 as amended on 2026-11-06: API mode for each key present; then, while no copy has been found (`fetch.py` for the provider, then `match.py` over every fetch output so far; a copy is a row above `different`), Bing in the browser, then Google Lens in the browser (the person at the screen warned that a Google check may appear and must be solved within 2 minutes), then the agent's own browser tool (only if the person agreed); `firstseen.py` once at the end; else the fixed skip notice. It asks one question per subject, before any search: consent to the upload, whether the person is at the screen for a Google check, and whether the agent may search in the person's own browser - by: M6-01 (placed in M6-01)
- [x] B-104 (M3-14) The report says which reverse-search providers ran and, when none could, gives the skip notice of ADR-0019 section 9 - by: M6-02 (placed in M6-02)
- [ ] B-108 (M3-08) `firstseen.py`'s summary says "earliest copy: none archived" when archived copies exist but none covers the whole subject; say which - by: any
- [ ] B-111 (M3-08, M3-01) `data/search-engines.json`: `https://www.bing.com/visualsearch` now redirects to a Microsoft product page; the upload form is at `https://www.bing.com/images` (camera icon). Update the address and its test (M3-16 confirmed on 2026-11-05: both Bing addresses land on the product page, which still carries an upload box; manual mode should name `https://www.bing.com/images`) - by: any
- [x] B-114 (M3-17) `SKILL.md` explains how to get a Google Cloud Vision key (first 1,000 searches a month free, billing account needed; `IRR_GOOGLE_VISION_API_KEY`) and, optionally, a TinEye key (`IRR_TINEYE_API_KEY`), and points to `doctor.py`'s `api keys` line: with a key, reverse search runs without a window or a challenge (ADR-0019 section 9) - by: M6-01 (placed in M6-01)
- [x] B-115 (M3-17) A saved result page in a run (`search/browser/<engine>-<sha8>.html`) holds Google's footer with the person's approximate location from their IP address, and session tokens; whatever the agent reads from it goes to the model provider (`CLAUDE.md` rule 7). Options: drop the footer when saving (as `scripts/dev/trim_result_page.py` does for fixtures), and have `SKILL.md` tell the agent to read the candidate list rather than the saved page, and only the top of the screenshot - by: M6-01 (placed in M6-01)
- [x] B-116 (ADR-0019 section 9, amended 2026-11-06) `match.py`'s summary prints the number of copies (rows above `different`, per class), so the agent reads the fallback trigger from the summary instead of the JSON - by: M6-01 (placed in M6-01)
- [ ] B-117 (M3-01) EXIF orientation of the upload copy is applied by `media.open_image` (covered by the media tests) but not tested through `revsearch.py links` or `browsersearch.py`; add one end-to-end check - by: any
- [ ] B-118 (M3-02) With a proxy configured, hosts matched by `NO_PROXY` (and `http://` URLs when only `HTTPS_PROXY` is set) go direct through httpx's transport without address pinning; pin them too, or document it in `http.py` - by: any
- [ ] B-119 (M3-02) `doctor.py` decides proxy versus pinning from `os.environ`, not from its injectable `Environment.environ` - by: any
- [ ] B-120 (M3-02, M3-08) Visible-text limits not yet measured on real pages (M3-08 only quoted dates, all found): closed `<details>` content and MathML text show; `p`/`li` are not implicitly closed through inline wrappers (text can be lost); text after a `<title>` in head is dropped - by: any
- [ ] B-121 (M3-02) `http._Decoder` chooses zlib or raw deflate from the first chunk (a one-byte first chunk is taken as raw), and a multi-member gzip body is cut after the first member - by: any
- [ ] B-122 (M3-02) A `Retry-After` wait (up to 30 s) is not shortened to the call's deadline - by: any
- [ ] B-123 (M3-03) Add a pasted-region fixture off the 16 px block grid, to test the mask's bounding box and area where blocks are cut - by: any
- [ ] B-124 (M3-03) `align.compare` warps candidates to the subject's full size; align on reduced copies if large subjects make matching slow or memory-heavy (M3-16: 11-65 s per case) - by: any
- [ ] B-125 (M3-03) `match.py` checks only that `intake/intake.json` is a recorded output, not that it lists this subject (tracing still holds through the subject input) - by: any
- [ ] B-126 (M3-04) Per-host pacing waits before requests the cache answers, and the client's retries are paced by its backoff, not the throttle; refine if runs with many cached candidates are slow - by: any
- [ ] B-128 (M3-02, M3-04) `network.requests[].url` (from server `Location` headers) is not passed through `fetch.safe_url` (percent-encoded visible ASCII) in the `fetch.py` and `firstseen.py` envelopes - by: any
- [ ] B-131 (M3-07) `tests/fixtures/case_ooc_0001.py` restates the case's pipeline as function calls instead of reading `case.json`, so the two can drift (only the "every recording is used" test and the case notice); a recording mode in `scripts/dev/run_case.py` (a transport per case) would remove the copy - by: any
- [ ] B-132 (M3-16) The Cloud Vision Web Detection price (USD 3.50 per 1,000 after the free 1,000) still rests on third-party listings: read Google's price table in a browser and update `docs/DATA-SOURCES.md` - by: any
- [ ] B-141 (M3-08) Commit the CDX answers recorded in M3-08 (`irr-runs/recordings/cdx/` on the maintainer's machine, C1's named copy) as fixtures when a task adds tests that read them (`tests/fixtures/http/README.md`, "Recording") - by: any
- [x] B-142 (M3-10) The conflict note's `ORIGIN_TRACED` reason ("an attributed earliest copy says a person's capture", ADR-0016 section 4) says more than the predicate checks: a credit can name the person who generated an AI work; reword the note (and the ADR's sentence) - by: M6-02 (placed in M6-02)
- [x] B-143 (M3-11) An unsigned XMP `compositeWithTrainedAlgorithmicMedia` declaration gives no tag (only AI-generated types give `META_AI`); decide whether an unsigned generative-edit declaration should appear as a note - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-230 with the M6-05 data
- [ ] B-144 (M3-11) `intake.generative_edit_in` duplicates `gates.intake._generative_edit`: share one helper; the `intake.md` row "on the provenance chain" does not say whether `C2PA_AI_EDIT` follows (trust, chain health) - by: any
- [ ] B-145 (M3-17, M3-16) Consent pages and languages are unverified: no consent dialog appeared on the maintainer's network, so the structural consent markers (Bing `#bnp_container`, Google's form posting to `consent.google.com`) and the "Reject all" labels rest on synthetic fixtures, and Bing's `setlang=en` was never needed; a session on an EU network records one consent page per engine - by: any
- [x] B-146 (M3-16) Bing sometimes answers with a tile variant (`istk` keys) without page (`purl`) or picture address (`mediaurl`), read as `parse_failed`: 2 of 3 headless searches (C1, C3; saved pages in those runs), not known whether it reaches a window. Check whether the variant holds the addresses elsewhere (another attribute or a script block); if so, add a parser version with a trimmed fixture - by: M6-01 (moved to M6-05: the saved pages are on the maintainer's machine); re-filed as B-231 with the M6-05 data
- [x] B-147 (M3-16, M3-17) Google Lens showed a picture puzzle on every visible search (5 of 5, 40-100 s, up to 5 attempts, correct answers rejected at first; C6 about 100 s of the 120 s `VERIFY_WAIT_S`): `SKILL.md` tells the person to expect it and that it may take several tries (with B-103); the maintainer decides whether `VERIFY_WAIT_S` grows - by: M6-01 (placed in M6-01)
- [x] B-148 (M3-16) [ARCH] Browser mode alone found far fewer earlier copies than M3-08's manual search: the named copy in 1 of 5 cases, `EARLIER_COPY` rows in 2 (one doubtful) against five `OUT_OF_CONTEXT` verdicts in M3-08; most default-view candidates are similar pictures (Bing 83 of 88 `different`). Decide how far `SKILL.md` and the report may rely on browser mode alone (provider order, wording of an `UNVERIFIED` without API mode); API mode was not measured (B-129) - by: M6-00 (ADR-0028 Q10; placed in M6-01 and M6-02)
- [ ] B-149 (M3-17) Each poll parses a Lens page twice (`parse` calls `page_state`, both decode the embedded data): on a live page of up to 10 MiB this costs CPU every 0.5 s while results settle; cache the decoded entries per HTML string if it shows - by: any
- [ ] B-150 (M3-18) The tone fit's population standard deviation (`ddof=0`) and its valid-block mask have no test of their own - by: any
- [ ] B-152 (M3-20) Test gaps of ADR-0020: an old `irr.fetch/1` record is checked by model validation only (`firstseen.py` ran on a rewritten old `irr.match/1` record whose fetch record has the new field); the throttle, size limit and cache of page pictures are covered only through the shared `Fetcher.fetch` - by: any
- [ ] B-154 (M3-99 review) Reserved side-file folders are guarded per script (`revsearch.py`, `browsersearch.py`, `match.py`, `intake.py`), so `fetch.py` or `firstseen.py` accept `--out search/upload/<sha8>.jpg`; move the folders into `RunDir.output_path` (with B-081). Also (M4-01, M4-05): `--out` may name an input the script reads and overwrite it (`intake/intake.json`, a keyframes record: `forensics.py`, `aigen.py`, as `match.py`), and `aigen.py` refuses only the current subject's `aigen/detectors-<sha8>.json`, not another subject's - by: any
- [ ] B-155 (M3-16) `browsersearch.py` saves its page and screenshot at a fixed path per engine and subject (`search/browser/<engine>-<sha8>.html`, `.png`), so a second search of the same engine and subject in one run replaces them and the first envelope's recorded hashes go stale; refuse it, or name the files by envelope - by: any
- [x] B-156 (M4-07 audit) [ARCH] Detector targets bind only the forensic and AI-detector family names and `forensics/maps/`, `aigen/plugin-input/`: a `detector` item of another family on the subject file or on a copy of a map elsewhere (or an `observed` item on a map) can still contradict `H:authentic`, and two such items (ln 5 after the cap) take `AUTHENTIC` from a signed capture at strength 20 (ADR-0021 section 3, I17); options: no `detector` item may contradict `H:authentic` or support it, or detector items on subject files take the forensic target; strict xfail in `tests/adversarial/test_board_m4_07_attacks.py` - by: M5-00 (decided by the maintainer on 2026-11-13 as recommended, ADR-0025; placed in M5-05)
- [x] B-159 (M4-11 audit) [ARCH] B-089 refuses a quote holding a whole echoed query value; a quote around part of an echoed value plus the page's words, or a `;`-separated value (`parse_qsl` splits on `&` only), is accepted. Options: compare word runs of the quote with the decoded query, split on `;` too. Strict xfail `test_a_quote_around_a_partial_echo_corroborates_meta_ai` in `tests/adversarial/test_board_m4_11_attacks.py` - by: M5-00 (decided by the maintainer on 2026-11-13 as recommended, ADR-0025; placed in M5-06)
- [x] B-160 (M4-11 audit) [ARCH] B-089 reads only the query and fragment of the recorded requested and final URLs: a search route in the path (`/search/<words>`), a `;q=` path parameter, or a query on an intermediate redirect (not recorded) echoes the agent's words with the site's origin. Options: record the redirect chain in `irr.fetch/1`; refuse quotes found in path segments after a search-like route. Strict xfail `test_a_search_echo_outside_the_recorded_query_corroborates_meta_ai` - by: M5-00 (decided by the maintainer on 2026-11-13 as recommended, ADR-0025; placed in M5-06)
- [x] B-161 (M4-11 audit) [ARCH] B-090 maps only Wayback Machine captures to the archived site: a copy on archive.today, Archive-It or Ghostarchive is a second origin for one publisher's story. Option: a closed list of archive URL forms in `origin.py`. Strict xfail `test_another_web_archive_copy_is_a_second_origin` - by: M5-00 (decided by the maintainer on 2026-11-13 as recommended, ADR-0025; placed in M5-06)
- [x] B-162 (M4-11 audit) [ARCH] B-091 needs two redirect targets in the run: one fetch through a site's own open redirect merges it with an unrelated site (verdict `AUTHENTIC` in the test). Options: merge links only for redirects whose requested URL the run did not choose (an engine's page URL), or no merges from redirects of a query-carrying URL. Strict xfail `test_one_open_redirect_merges_two_independent_sites` - by: M5-00 (decided by the maintainer on 2026-11-13 as recommended, ADR-0025; placed in M5-06)
- [x] B-163 (M4-11 audit) [ARCH] The `same_domain` basis (ADR-0023 section 2.1) lets an imported page on a shared host (upload/commons.wikimedia.org, `*.github.io`, `*.wordpress.com`, whose registrable domain is the host's) lend its credit to an unrelated picture, so `ORIGIN_TRACED` is reachable. Options: `same_domain` only for the same host name, or not for credits. Strict xfail `test_an_unrelated_page_on_a_shared_host_lends_its_credit` - by: M5-00 (decided by the maintainer on 2026-11-13 as recommended, ADR-0025; placed in M5-06)
- [x] B-164 (M4-05 audit, M4-07) [ARCH] The AI-detector target for items that are not `detector` kind: ADR-0021 section 7 says any item citing `irr.detectors/1` or a copy under `aigen/plugin-input/` must support `H:ai_generated`; EVIDENCE-RULES section 4 and `board_gates.detector_targets` bind `detector` items only, so `observed` and `inferred` items on a plugin's picture or manifest copy are accepted for any target (origin `agent`, cap 3 or 2, never gates; the same items may already cite `input/`). Decide, then align the ADR or the rule (with B-156) - by: M5-00 (decided by the maintainer on 2026-11-13: the ADR is aligned to the rule, no behaviour change; ADR-0025 section 2, ADR-0021 section 7 reworded; pinned by a test in M5-05)
- [ ] B-165 (M4-01) `forensics.py` and `aigen.py` hash their inputs (the intake and keyframes records, keyframe PNGs) and then open them again, so a file changed in between is not seen (the pattern of the other scripts); hash the bytes that are read - by: any
- [x] B-166 (M4-01) `tests/test_board_traced_outputs.py` uses `irr.context/1` as a production schema without registrations; when M5 registers it, the test needs another unregistered name - by: M5-00 (placed in M5-01)
- [ ] B-167 (M4-03) `copy_move` finds only a single copy of an area: g2NN keeps neighbours while each ratio is below 0.5 from `d_1 / d_2`, so an area stamped twice or more gives `d_1 ~ d_2` and no pair (Amerini et al. intend the walk to stop at the jump between the copies and the rest). in M4-06 two of three hand clone-stamp retouches were missed at every inlier floor (cause not established). A rule change needs a spec and a measurement - by: any
- [x] B-168 (M4-03) `copy_move` boxes are the keypoints' bounding boxes, inset from the copied area by the descriptor radius (101x102 px for a 120 px block); the evidence image may grow them by the keypoints' sizes - by: M6-03 (placed in M6-03)
- [ ] B-169 (M4-03) `copy_move` test gaps: the ranking of several pairs (verified first), a pair below the correlation threshold, the 32 px pair drop and the minimum-translation rejection on their own; the model does not check the ranking order or the orientation rule its docstring states; the tiled-pattern test asserts only determinism, so its documented false positive (5 pairs) could vanish on another OpenCV build unnoticed - by: any
- [ ] B-170 (M4-04) `aigen.py` tests for a video subject (keyframes) and its exit-2 cases (missing or changed keyframes, several subject files without `--file`), as `test_forensics.py` has them; AC4 (no match on unwatermarked pictures) covers the `MediaFixtures` JPEG and PNG and the seeded pictures only: extend it to the forensics fixtures and other formats - by: any
- [ ] B-171 (M4-04) `forensics.py` keeps its own copies of the subject-picture helpers that `irr_common/pictures.py` holds for `aigen.py` (`choose_subject`, `intake_record`, `subject_pictures`); move `forensics.py` onto `pictures.py` - by: any
- [ ] B-172 (M4-05 review) Detector plugins inherit the whole environment, service keys (`IRR_*_API_KEY`) included: give them a minimal one. A plugin can also rewrite the shared PNG copy the next plugin reads (its sha256 is taken before any plugin runs): one copy per plugin, or re-hash after each run - by: any
- [ ] B-173 (M4-05 audit) One plugin reading can count in two `subject` groups: through its record (`irr.aigen/1` group) and through `input/<subject>` cited with family `ai-detector:<name>` (`irr.intake/1` group); ln 5 at most, within the detector cap - by: any
- [x] B-174 (M4-05 audit) A `detector` item may name another plugin's family than the result at its pointer, or cite a `failed` result (same group and score, but the stored family misnames the plugin); a board check of family and `status` needs a predicate-like reader for `irr.detectors/1` - by: M6-00 (placed in M6-06 (ADR-0028))
- [ ] B-175 (M4-05) No overall deadline over all plugins and keyframes (each plugin has its `timeout_s` per picture, at most 600 s, up to 8 plugins); add one if real plugins prove slow (M4-06 ran none) - by: any
- [x] B-176 (M4-06) `tests/test_check_inline_deps.py::test_real_repository_passes_quickly` (M0-07 AC4, under 2 s by wall clock) took 2.41 s on the Windows runner and 2.57 s in a local Windows run under load (about 1.15 s idle); consider `time.process_time()` or a budget per platform (changing the criterion is the maintainer's call) - by: any (done in `fix/machine-independent-time-limits`, the maintainer's request on 2026-11-17: 10 s of CPU time by `time.process_time()`, measured 0.2-2.7 s; `docs/TESTING.md`)
- [ ] B-177 (M4-08 review) `c2pa_read._actions` accepts a template with `action: ""` as a named default; harmless (only actions whose own `action` is not a string, refused anyway, could take it, and their type only blocks capture), but treating an empty string as malformed would be stricter - by: any
- [ ] B-178 (M4-12) `unmatched_reason` `safeguard_rejected` is read from the attempt `align_pair` returns: a safeguard that refused a discarded attempt (the second similarity of `_align_upright`, an orientation retry) shows as `pixels_differ` - by: any
- [ ] B-179 (M4-12) `align._tone_map` is used only by tests since M4-12 (`compare` uses `_tone_fit` and the bounds itself); fold it into its callers or keep it as the tested definition - by: any
- [x] B-180 (M4-12, M4-14) `SKILL.md` and the references tell the agent what `unmatched_reason`, `near_threshold` and `NEAR_LIMIT_HOLD` mean, and the report says why a row was not confirmed and that a row near a limit decides nothing (ADR-0023 sections 4.1, 4.3). Also (M4-04): an `observed` item about a visible stock-agency watermark must not name family `watermark`, which only supports `H:ai_generated` (EVIDENCE-RULES section 4) - by: M6-01 (report: M6-02; placed in M6-01 (procedure) and M6-02 (report))
- [x] B-181 (M4-13 audit) A run needing more than `MAX_MATCH_CANDIDATES` (or `MAX_TIMELINE_CANDIDATES`) must split `match.py` calls, and every split timeline is then partial for good; `match.py` without `--fetch` exits 2 as soon as one recorded fetch output changed. Revisit with real M6 runs - by: M6-00 (placed in M6-01 (how to split) and M6-05 (counts for the decision)); re-filed as B-232 with the M6-05 data
- [ ] B-182 (M4-13 review) Test helpers that call `derive_verdict(board, tags)` without `run_facts` (`tests/test_board_detectors.py`, `tests/test_aigen.py`, the M4-04 and M4-07 attack files) do not model the `verdict` path of B-099 and B-100; a shared `verdict_of(run)` helper in `tests/conftest.py` would - by: any
- [x] B-183 (M4-14 audit) [ARCH] An agent can avoid `ORIGIN_AI`, `LOCAL_EDIT` and `NEAR_LIMIT_HOLD` by not citing `/result/earliest` or the edited candidate of a firstseen record (tags exist at cited pointers only; older than M4-14); closing it needs a board rule over every timeline of the run, as B-100 has - by: M5-00 (decided by the maintainer on 2026-11-13 as recommended, ADR-0025; placed in M5-05)
- [ ] B-184 (M4-14 review) `irr.match/1` records that a row is flagged (`near_threshold`), not why (a margin, or the tone map decided, refused or nearly reached it: `Comparison.fallback`, `tone_near`); writing both out would help audits - by: any
- [ ] B-185 (M4-15) `keyframes.py`'s motion pass decodes the video a second time with its own timeout (worst case about 1800 s instead of 1200 s; sharing pass 1's decode with a `split` filter would avoid it), and on long videos samples fewer frames (`MOTION_MAX_FRAMES`), so a fast pan may move more than half a frame between samples, which phase correlation cannot follow - by: any
- [ ] B-186 (M4-15 review) `phase_shift` does not check the strength of its peak: on low-texture or noisy frames, and with the long gaps between samples of a very long video, random shifts can add up to `change` frames (more extraction and a `capped` warning, no wrong frame) - by: any
- [ ] B-187 (M4-15 review) Motion sample times count from the first decoded frame while scene times are absolute pts: a stream that does not start at 0 shifts the drift resets and the sharpness windows - by: any
- [ ] B-188 (M4-99) `data/ai-watermarks.json` `checked` still says `max_bit_errors` is provisional (M4-06 kept every limit); update it when the table next changes, since a new table hash makes earlier `irr.aigen/1` records give no tags - by: any
- [x] B-189 (M5-02 audit) `RunDir.output_path` does not refuse `board.json`, so a script's `--out board.json` replaces the board with its record; `context.py` now refuses it itself (exit 4), the other scripts were not probed; decide on a general refusal - by: M6-00 (placed in M6-06 (ADR-0028))
- [x] B-190 (M5-05 audit) [ARCH] ADR-0025 section 1 bars detector items from `H:authentic` only: a signed capture also supports its own time claim with `C2PA_CAPTURE` (strength 20), and two detector items of renamed families (`error-level`, `noise-map`) contradicting that claim (ln 5 together) take `AUTHENTIC` away through it (ln 4 < T). Options: no `detector` item contradicts a claim either, or detector items on a claim keep the family targets only. Strict xfail `test_renamed_forensic_families_cannot_take_authentic_away_through_the_time_claim` in `tests/adversarial/test_board_m5_05_attacks.py` - by: M5-05 (decided by the maintainer on 2026-11-17 as recommended, ADR-0025 amendment A1: a detector item targets a claim only through a schema with an item rule; placed in M5-05)
- [x] B-191 (M5-05 audit) [ARCH] An `observed` (or `inferred`) item on a forensic map contradicting `H:authentic` (cap 3) still takes `AUTHENTIC` from a signed capture of strength 20 (ln 20 - ln 3 < T), as the same item on `input/` does (ADR-0025 section 2 keeps it); B-156 named this route. Decide whether weak agent items may contradict `H:authentic` at all, or the rule text "detector output cannot take a correct AUTHENTIC away" is narrowed. Strict xfail `test_an_observed_item_on_a_forensic_map_cannot_take_authentic_away` - by: M5-05 (decided by the maintainer on 2026-11-17 as recommended, ADR-0025 amendment A2: kept, weak items may lower AUTHENTIC; the xfail is a passing test; placed in M5-05)
- [x] B-192 (M5-05 audit) [ARCH] A firstseen record whose earliest copy ties (same second, different copies, ADR-0018) has no earliest copy, so an AI statement on one tied copy gives no `ORIGIN_AI` and, unlike a flagged row (B-106), no `NEAR_LIMIT_HOLD`: a signed capture stays `AUTHENTIC` with an AI statement in the run. Option: a tie with an AI statement on a tied copy shows `NEAR_LIMIT_HOLD` (or a hold tag) at `/result/earliest`. Strict xfail `test_a_tie_for_the_earliest_copy_cannot_hide_an_ai_statement` - by: M5-05 (decided by the maintainer on 2026-11-17 as recommended, ADR-0025 amendment A3: a tie with an AI statement shows NEAR_LIMIT_HOLD at /result/earliest; placed in M5-05)
- [x] B-193 (M5-05 amendment audit) [ARCH] A `detector` item of a renamed family (`error-level` on a crop) may contradict `H:manipulated` or `H:ai_generated` (section 4 fixes the direction only for listed families and files); on a board where an outside page holds `H:manipulated` at ln 10 (blocking `AUTHENTIC_CAPTURE`, 8.1 step 4), one such item at ln 3 lowers it below T and a signed capture becomes `AUTHENTIC`: a third route around I17. Options: every `detector` item supports only (no `contradicts`); or a contradiction of `H:manipulated`/`H:ai_generated` never lifts the 8.1 step 4 block. Strict xfail `test_a1_a_renamed_detector_contradicting_the_other_hypothesis_never_gives_authentic` in `tests/adversarial/test_board_m5_05_attacks.py` - by: M5-05 (decided by the maintainer on 2026-11-17, ADR-0025 amendment A4: 8.1 step 4 counts the supporting evidence of H:manipulated and H:ai_generated only; placed in M5-05)
- [x] B-194 (M5-05 amendment audit) [ARCH] The same with an `observed` (cap 3) or `inferred` (cap 2) item contradicting `H:manipulated`: the agent's own note lifts the block and gives `AUTHENTIC`. Decide with B-193 (e.g. the 8.1 step 4 block counts only supporting evidence, or weak items never contradict a hypothesis). Strict xfail `test_a2_a_weak_item_contradicting_h_manipulated_never_raises_to_authentic` - by: M5-05 (decided with B-193, ADR-0025 amendment A4; placed in M5-05)
- [x] B-195 (M5-05 amendment audit) [ARCH] Sibling of B-192: a whole copy whose archive lookup failed (`archive_status: unavailable`) and that carries an AI statement could be the earliest copy (B-138 a already withholds `ORIGIN_TRACED` for it), but gives no `ORIGIN_AI` and no hold, so a signed capture stays `AUTHENTIC`. Option: such a copy shows `NEAR_LIMIT_HOLD` at `/result/earliest`, as A3 does for a tie. Strict xfail `test_a3_an_ai_copy_whose_lookup_failed_holds_like_a_tie` - by: M5-05 (decided by the maintainer on 2026-11-17 as recommended, ADR-0025 amendment A5: such a copy shows NEAR_LIMIT_HOLD at /result/earliest; placed in M5-05)
- [x] B-196 (M5-05 amendment audit) [ARCH] The B-192/B-195 gap for `LOCAL_EDIT`: a dated `edited` row archived before every copy gives `CONFLICT` against a signed capture, but when its order is unknown (its own lookup failed; a same-second tie with the only copy, B-138 c; a copy's lookup failed, B-102) there is no `LOCAL_EDIT` and no hold unless a row is flagged, so the verdict stays `AUTHENTIC` (an archive outage turns `CONFLICT` into `AUTHENTIC`). Option: such an `edited` row shows `NEAR_LIMIT_HOLD` at its candidate, as A3/A5 do for AI statements. Strict xfail `test_a5_sibling_an_edited_row_of_unknown_order_holds_like_an_ai_copy` in `tests/adversarial/test_board_m5_05_attacks.py` - by: M6-00 (placed in M6-06 (ADR-0028))
- [x] B-197 (M5-07, N-6) Agent guidance for fact-check search, from the M5-07 cases: review pages behind bot protection (AFP and Africa Check answered 403 to plain HTTP) never reach `FACTCHECK_MATCH`; Fact Check Explorer found nothing for three 5-6 word queries (shorter queries not tried); Bing ignored `site:` in one browser session; the API and Explorer listed different reviews for one query - by: M6-01 (placed in M6-01)
- [x] B-198 (M5-08 spec review; the real Aos Fatos fixture pins today's behaviour in `tests/test_factcheck_real_pages.py`, which changes with the fix) A review page's ClaimReview `image` is never fetched when the page's HTML does not show it (`page_image_urls` reads og, twitter, img, srcset and lazy attributes only), so `FACTCHECK_MATCH` cannot hold for a review whose markup names a picture the page does not display (Aos Fatos in M5-07; its rating hid it). Option: add the reviews' named images to the page-picture queue - by: M6-00 (placed in M6-06 (ADR-0028))
- [x] B-199 (M5-08 audit) [ARCH] A URL longer than `MAX_URL_CHARS` is recorded as `(URL too long)` and the echo rule reads none of it, so a padded, redirected search URL hides the agent's words (strict xfail `test_a_url_too_long_to_record_hides_the_echo` in `tests/adversarial/test_board_m5_08_attacks.py`). Options: refuse `read` quotes from a fetch whose requested URL or a hop was not recorded; record a bounded form - by: M6-00 (decided by the maintainer on 2026-11-19, in the maintainer's session, as recommended: refuse a `read` quote from a fetch whose requested URL or a hop was not recorded; the EVIDENCE-RULES section 4 change and the xfail turned into a test belong to the M6 task M6-00 places it in; placed in M6-06 (ADR-0028))
- [x] B-200 (M5-08 audit) The echo rule reads query parameter names only within the whole query string: words in a name that the page repeats with a small change are not caught; a stated gap in EVIDENCE-RULES section 4, or read names as values - by: M6-00 (placed in M6-06 (ADR-0028))
- [ ] B-201 (M5-01 review) Open-Meteo's `precipitation`, `rain` and `snowfall` are sums of the hour before the stamp, and the weather window ends at the last hour at or before the claim's `end`: for an instant at 14:30 the only row is 14:00, and rain at 14:30 is in the 15:00 row, which is not asked for (`--help` says so); decide whether the window also takes the hour after `end` - by: any
- [x] B-202 (M5-01, M5-02 reviews) [ARCH] The weather and sun item rules and `CONTEXT_CONTRA` compare only the target claim's value with the record: a record made for another interval can be cited against its place claim, and a sun item against the time claim survives a later change of the check's place claim (stated in EVIDENCE-RULES section 4); options: the conflict check or `board.py check` reads both claims of the record (I9 keeps the other claim out of predicates) - by: M6-00 (placed in M6-06 (ADR-0028))
- [x] B-203 (M5-01 audit) [ARCH] The detector family `weather` is bound only on the weather record: a `detector` item of family `weather` on another file is an ordinary detector item (stated in EVIDENCE-RULES section 5); decide whether the family is bound wherever it is used, as the forensic families are - by: M6-00 (placed in M6-06 (ADR-0028))
- [x] B-204 (M5-00, M5-01) `SKILL.md` gives Open-Meteo's commercial-use notice and the CC BY credit (ADR-0026 section 5) - by: M6-01 (placed in M6-01)
- [ ] B-205 (M5-02 review) The whole-day sun case (M5-02 AC7) is tested on `elevation_range` at one longitude, not through `context.py sun` - by: any
- [x] B-206 (M5-03 review) [ARCH] `context.py`, `match.py` and `revsearch.py` take an `--out` that names a recorded output of another schema (only `fetch.py` and `factcheck.py` refuse; `context.py` refuses `board.json`); a general guard in `RunDir.write_output` (never replace a recorded output of another schema) would close it for every script, a script-contract change; decide with B-189 - by: M6-00 (placed in M6-06 (ADR-0028))
- [ ] B-207 (M5-03) At the next `scripts/dev/refresh_factcheckers.py` run, check the publishers it prints with "no word of its name" and whether more shared hosts (university or portal domains) must be keyed by exact host, as `sapo.pt`, `uol.com.br` and `hkbu.edu.hk` are - by: any (next table refresh)
- [x] B-208 (M5-04 review) Verdict notes are plain strings in `report/verdict.json` (`TagNote.text`, `VerdictReport.notes`), not marked `untrusted: true`, although `FACTCHECK_MATCH` notes quote page text (cleaned, one line, quotes made single, cut); decide a marker for notes that carry external text - by: M6-02 (placed in M6-02)
- [ ] B-209 (M5-04, M5-07) `irr_common/sun.py` states its accuracy for 1950 to 2050 and the predicate accepts any year; a parity test against `astral` for 1840-1950 would confirm that the 2 and 10 degree margins hold over the photographic era - by: any
- [x] B-210 (M5-06 audit) [ARCH] Search words in a query parameter redacted as a secret (`?key=<words>`, also on a hop) are recorded as `REDACTED`, so the echo is unseen (stated gap in EVIDENCE-RULES section 4; strict xfail `test_a_redacted_query_value_hides_the_echo` in `tests/adversarial/test_board_m5_06_attacks.py`); decide with real cases - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-233 with the M6-05 data
- [x] B-211 (M5-06 audit) [ARCH] Search routes off the closed list (`/search.php/`, `/search-results/`, `/busqueda/`, `/поиск/`, `/sök/`, `search%2F`) echo the agent's words (strict xfail `test_a_search_route_off_the_closed_list_echoes_the_agents_words`) - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-234 with the M6-05 data
- [x] B-212 (M5-06 audit) [ARCH] A sentence split over several query values (advanced-search forms) passes the 4-word rule (strict xfail `test_an_echo_split_over_several_query_values_corroborates_meta_ai`) - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-235 with the M6-05 data
- [x] B-213 (M5-06 audit) [ARCH] A results page fetched again at its own URL (ADR-0025's `/results/77` case) is not covered once the search URL is gone (strict xfail `test_a_result_page_fetched_again_at_its_own_url_corroborates_meta_ai`) - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-236 with the M6-05 data
- [x] B-214 (M5-06 audit) [ARCH] Query values encoded twice, or in base64 (a single-page app's search state), are not compared (strict xfail `test_an_encoded_query_value_hides_the_echo`) - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-237 with the M6-05 data
- [x] B-215 (M5-06 audit) [ARCH] A copy on an unlisted archive or proxy (Arquivo.pt, the UK National Archives, Wikiwix, `translate.goog`, an AMP cache, a reader proxy) is a second origin, so one publisher gives `SUPPORTED` (strict xfail `test_a_proxy_or_unlisted_archive_copy_is_a_second_origin`) - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-238 with the M6-05 data
- [x] B-216 (M5-06 audit) [ARCH] An open redirect whose target is base64-encoded names nothing readable and merges two sites (strict xfail `test_an_open_redirect_with_a_base64_target_merges_two_sites`) - by: M6-05 (placed in M6-05 (data for the decision, ADR-0028 "Deferred")); re-filed as B-239 with the M6-05 data
- [ ] B-217 (M5-09 review) The trimmer's closed social host list (`SOCIAL_HOSTS`) holds no CDN hosts that serve post or profile pictures (`pbs.twimg.com/profile_images`, `fbcdn.net`, `cdninstagram.com`); adding them changes the M5-09 rule - by: any (before the next committed recording)
- [ ] B-218 (M5-09 review) An `itemReviewed.author` organisation named exactly like the page's `og:site_name` counts as the publisher in the trimmer and the check, and keeps its `sameAs` post links - by: any (before the next committed recording)
- [ ] B-219 (M5-09 review) A JSON-LD node of any type other than `Person` keeps `name` and `url` in a trimmed page (`{"@type": "Thing", "name": ...}`); within the allowlist and read by eye, but limiting top-level node types to those the fact-check code reads would be safer - by: any
- [ ] B-220 (M5-10 review) The trimmer leaves `"image": {}` where Yoast's `#primaryimage` reference was (CORRECTIV fixture); drop empty `ImageObject` references as bare publisher references are dropped - by: any
- [x] B-221 (M5-03, M5-07) `scripts/dev/factchecker-review-domains.json` still marks the Reuters and AP Fact Check section addresses as not opened ("M5-07 opens it"); M5-07 opened both and named both publishers. Replace each entry's `review_url` with a review URL and update `checked` (not done at the M5 close: a non-docs change after the release checks) - by: M6-00 (placed in M6-06 (ADR-0028))
- [ ] B-222 (M5-09, M5-11) Two tests fail under machine load against `docs/TESTING.md`'s rule that time limits measure CPU time: `test_detector_clamp_loop_terminates` (a 20 s wall-clock subprocess timeout) and `test_results_that_never_settle_are_read_at_the_deadline` (reads counted within a 0.2 s wall deadline); make them robust to load, as B-176 did - by: any
- [ ] B-223 (M5-99) Non-docs text left at the M5 close (a non-docs change would void the release checks): the `scripts/dev/factcheck_tables.py` docstring names the deleted M5-07 runbook path (its results are in `docs/VALIDATION.md`); the fixture README's Full Fact and Aos Fatos rows could carry the notes `docs/TESTING.md` now holds (the changed live page, the public-figure file names) - by: any
- [x] B-224 (M6-06 review) [ARCH] A picture only a review page's ClaimReview markup names (`named_by: claim_review`, ADR-0028 Q13) is not a page picture for B-139, so a stamped review picture archived before every copy can give `LOCAL_EDIT`; decide whether `firstseen.py` copies the marker and `LOCAL_EDIT` excludes it. Strict xfail `test_a_picture_only_a_claimreview_names_gives_no_local_edit` - by: M6-05 (decided by the maintainer on 2026-11-20, option (a): implemented in M6-06)
- [x] B-225 (M6-06 audit) `RunDir.check_replace` does not protect the board's outputs under `report/` (not in the ledger): any script can write `--out report/verdict.json` (the verdict cannot be forged: `board.py verdict` re-derives it). Refuse script outputs under `report/` except the board's and the report scripts' own, when `report.py` and `evidence.py` define them - by: M6-02 (done in M6-02: only the board's own schemas are written under `report/`)
- [x] B-226 (M6-02 review, C3) A hand edit of `board.json`'s recorded `report` setting (then `board.py verdict` again) changes the report mode undetected; `board.py init` records the settings in the output ledger (or an init record) and `report.py` refuses a mismatch. Strict xfail `test_a_hand_edited_report_setting_in_board_json_changes_the_mode`; stops casual edits, not a forger (as the ledger) - by: M6-11 (moved from M6-05: a code item the runbook does not cover) (placed in M6-15 by M6-11)
- [ ] B-227 (fix/evidence-out-spelling-windows review) `report.py --out REPORT/r.json` is accepted on Windows (resolving gives the existing `report/` folder's spelling) and refused on Linux; `evidence.py` now reads the caller's spelling of the first part inside the run (`spelled_first`, which also reads links inside the run by the name typed). Share that check so one command gets one exit code on every platform - by: M7
- [x] B-228 (M6-05) [ARCH] "Strength above 1" has no margin (was B-019; ADR-0028 "Deferred"). M6-05 data (16 runs): no strength strictly between 1 and 1.5; three items at exactly 1.5 (two `observed`, one `detector`) and four at 1; every deciding gate rested on 10-20; strengths above what the cited file shows in 4 runs (gates held). Strict xfail `test_strength_just_above_one_adds_no_weight_and_decides_nothing` - by: M6-11 (decided in M6-11: floor 1.5, ADR-0030 section 7; implemented by M6-20)
- [ ] B-229 (M6-05) [ARCH] Bundling the C2PA interim trust list (was B-087). M6-05 data: one signed subject (Pixel 10 Pro camera, Commons) read `Trusted`; no file read `Valid` only - by: any (M6-11: no bundling until a Valid-only case appears)
- [ ] B-230 (M6-05) An unsigned XMP `compositeWithTrainedAlgorithmicMedia` declaration gives no note (was B-143). M6-05 data: none met in 8 items - by: any (M6-11: kept)
- [ ] B-231 (M6-05) Bing's tile variant without addresses (was B-146). M6-05 data: 17 Bing searches with a window, 0 `parse_failed`; the M3-16 saved pages stay the only examples - by: any (M6-11: kept)
- [x] B-232 (M6-05) Splitting `match.py` and `firstseen.py` calls over the limits (was B-181). M6-05 data: largest `match.py` call 128 rows (4 fetch outputs), largest timeline 12 candidates; no refusal, no split - by: M6-11 (closed in M6-11: real calls stay far below the limits)
- [ ] B-233 (M6-05) [ARCH] A search word in a redacted query value hides the echo (was B-210). M6-05 data: one `?token=REDACTED` on an image CDN address, not a search URL, no effect; strict xfail `test_a_redacted_query_value_hides_the_echo` - by: M7-01 (M6-11: keep the strict xfail; benchmark data)
- [ ] B-234 (M6-05) [ARCH] Search routes off the closed list echo the agent's words (was B-211). M6-05 data: none met; strict xfail `test_a_search_route_off_the_closed_list_echoes_the_agents_words` - by: M7-01 (M6-11: keep the strict xfail; benchmark data)
- [ ] B-235 (M6-05) [ARCH] A sentence split over several query values (was B-212). M6-05 data: none met; strict xfail `test_an_echo_split_over_several_query_values_corroborates_meta_ai` - by: M7-01 (M6-11: keep the strict xfail; benchmark data)
- [ ] B-236 (M6-05) [ARCH] A results page fetched again at its own URL (was B-213). M6-05 data: none met; strict xfail `test_a_result_page_fetched_again_at_its_own_url_corroborates_meta_ai` - by: M7-01 (M6-11: keep the strict xfail; benchmark data)
- [ ] B-237 (M6-05) [ARCH] Query values encoded twice or in base64 (was B-214). M6-05 data: none met; strict xfail `test_an_encoded_query_value_hides_the_echo` - by: M7-01 (M6-11: keep the strict xfail; benchmark data)
- [ ] B-238 (M6-05) [ARCH] A copy on an unlisted archive or proxy is a second origin (was B-215). M6-05 data: none met (a publisher's own `/amp/` page is not a cache); strict xfail `test_a_proxy_or_unlisted_archive_copy_is_a_second_origin` - by: M7-01 (M6-11: keep the strict xfail; benchmark data)
- [ ] B-239 (M6-05) [ARCH] An open redirect with a base64 target merges two sites (was B-216). M6-05 data: none met; strict xfail `test_an_open_redirect_with_a_base64_target_merges_two_sites` - by: M7-01 (M6-11: keep the strict xfail; benchmark data)
- [ ] B-240 (M6-11, G15) An original with a colour or tone shift (an agency still re-graded with a logo) matches as `different`/`near_duplicate`, so a located edit against it gives no `LOCAL_EDIT` (M6-05 R6; matching after a tone fit stays off, M4-14); revisit with M7-01's benchmark if edit cases without a fact-check matter - by: M7-01
- [ ] B-241 (M6-11 verify) `tests/test_browsersearch.py::test_results_that_never_settle_are_read_at_the_deadline` asserts more than 5 page reads inside a 0.2 s wall-clock deadline; it failed once in a full Windows run under load (1 of 7452) and passed 3 of 3 alone and 67 of 67 in its file; count reads with a fake clock instead of wall time - by: any

Parked options with no deadline (ideas that may never be built) are in `docs/dev/IDEAS.md`.
