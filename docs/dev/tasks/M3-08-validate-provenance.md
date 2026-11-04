# M3-08: [MAINTAINER] Live validation on published out-of-context cases

- Status: done
- Tags: [MAINTAINER]
- Depends on: M3-07, M3-05; the run also waits for M3-12 and M3-13 (maintainer, 2026-11-02)
  and M3-18 (maintainer, 2026-11-03)
- Read first: `docs/dev/validation/README.md`, `docs/dev/WORKFLOW.md` ("Windows check",
  "Real-data validation"), ADR-0014, ADR-0016, `docs/VALIDATION.md` (M2 Intake)

## Goal

The M3 pipeline on real media: published fact-checks of recycled photos and videos reach
`OUT_OF_CONTEXT`, the provisional thresholds of ADR-0016 hold on real copies, and the cost of
the archive-only rule (copies without a digest-matched capture) is measured. Also covers the
keyframes repeat left from M2-08 (B-070) and records CDX and TinEye fixtures that cloud
sessions cannot record.

## Deliverables

Claude: run the `windows` workflow on `main` and link it; write the runbook
`docs/dev/validation/M3-08-validate-provenance.md`; merge it and stop. The maintainer runs it
and fills in the results.

The runbook covers, on native Windows and on Linux (a local container when inputs are private):

1. Five to ten cases from published fact-checks of recycled media (AFP Fact Check, Full Fact,
   Reuters Fact Check or similar; the fact-check is linked, the media is not committed): for
   each, manual mode (`links`, the person searches, `import`), `fetch.py`, `match.py`,
   `firstseen.py`, evidence and verdict. Record the verdict, the class and `archive_status` of
   the copy the fact-check names, and whether `EARLIER_COPY` fired.
2. The same for at least two cases with API mode, if the maintainer has a TinEye or Cloud
   Vision key (cost noted; `--allow-upload` given knowingly).
3. Threshold check: for every copy the fact-checks name, the PSNR, alignment and local-difference
   numbers of `match.py`; how many genuine copies fall below 30 dB or are `different`.
4. Archive cost: how many named earlier copies have no digest-matched image capture (they
   cannot give `EARLIER_COPY`), and whether a declared page date existed for them.
5. Keyframes repeat (B-070): a phone video panning across distinct scenes; keyframe count and
   spacing.
6. Fixture recording on the local machine: one CDX response and, with a sandbox key, one TinEye
   response, recorded with `record_dir` for the offline tests (secrets stripped).
7. If not done in M3-11: the IPTC term check (B-057) from the local machine.

## Interface

Runbook `docs/dev/validation/M3-08-validate-provenance.md` (template in
`docs/dev/validation/README.md`); inputs in the git-ignored `validation-media/M3-08/`; results
tables: cases (Platform, case, fact-check link, verdict, key gates, class and `archive_status` of
the named copy), thresholds (copy, relation, PSNR, inliers, local-difference area, class),
archive cost (copy, image capture with matching digest, page capture, declared date), and
`LOCAL_EDIT` risk (subjects that are originals but get `LOCAL_EDIT` from an archived edited
variant).

## Acceptance criteria

1. The runbook lists exact commands for both platforms, what to look at in each output, and a
   results table with a `Platform` column, plus a threshold table and an archive-cost table.
2. The `windows` workflow run on `main` is green and linked in the runbook.

## Out of scope

Changing thresholds (a rules change for the next milestone kickoff, with these numbers).

## Decisions

- Runbook: `docs/dev/validation/M3-08-validate-provenance.md`, prepared 2026-11-02.
- The Linux run replays the Windows run's HTTP cache offline (`IRR_OFFLINE=1`,
  `IRR_HTTP_FIXTURES` pointing at `irr-runs/.irr-cache/`) in the network-less container of
  `docs/dev/validation/README.md`, so both platforms see the same web answers; a live second run
  would compare two moments of changing pages and archives. Responses that are not cached (4xx
  other than 404 and 410, 429, 5xx) are expected offline misses there; an uncached `robots.txt`
  answer makes every URL of its host `unavailable` on Linux (the runbook says how to tell this
  from a finding). `revsearch.py api --offline` still asks for a key, so the replay sets a dummy
  one. The container image warms up every M3 script (`match.py` needs OpenCV), not only the
  README's three, and keeps the real `doctor.py` run.
- Cases are chosen by the maintainer from published fact-checks by the criteria in the
  runbook's input table (a named earlier copy with a URL and a date; at least a crop, an old
  page, a video and an edited picture); the runbook names no fact-checks itself.
- `fetch.py` downloads only image URLs given in the import list and takes at most 50 URLs per
  call, so the runbook asks for `PAGE_URL<TAB>IMAGE_URL` lines, one results file per engine of
  at most 25 lines plus one for the fact-check's named copies, one `fetch.py --top 25` per
  import, and every fetch output passed to one `match.py` call (repeated `--fetch`). Engine
  recall of the named copies is recorded too.
- Two helpers are given inline in the runbook (not committed as code): a read-only one prints a
  run's match, timeline and evidence rows (UTF-8 file output, so PowerShell 5 redirection is not
  needed); the other records the CDX queries `firstseen.py` sends (checked against
  `cases/ooc-0001/recorded/`: same cache key) and, only with an explicit `--tineye`, one TinEye
  answer through `HttpClient(record_dir=...)`. Recordings stay under `irr-runs/recordings/` until a task adds
  tests that read them.
- Maintainer, 2026-11-02: the "no minors" rule for inputs means no minor as the subject; crowd
  scenes are allowed. No edited case with a fetchable original was found, so step 5 is
  expected not to run.
- Input pre-screen (2026-11-02, local): five cases prepared from published fact-checks (Full
  Fact, Snopes) with their notes in the git-ignored `validation-media/M3-08/`. Two of the five
  named copies are the same picture turned by 90 or 180 degrees, which `match.py` classed
  `different`. The maintainer decided to fix that before the run (M3-12).
- Backlog items due by M3-08 (B-096 to B-102) were not in the first runbook. The maintainer
  decided on 2026-11-02:
  - B-097, B-101, B-102 and the `LOCAL_EDIT` part of B-100 are fixed before the run (M3-13);
  - B-096, B-098, B-099 are measured in the run (step 2.9) and decided in M4-00 with those
    numbers;
  - the `EARLIER_COPY` part of B-100 is decided in M4-00 too. A predicate does not see the
    board's time claims (I9), so it needs a board-level check or an I9 change.
- Reverse search without manual steps: manual mode is acceptable for this validation only. The
  design for the finished skill is M3-14 [ARCH].
- The maintainer runs the validation from `main` after M3-12 and M3-13 merge. This runbook PR is
  merged first, as `docs/dev/WORKFLOW.md` asks.
- Re-check of the inputs (2026-11-03, local, `main` at 080ea40 with M3-12 and M3-13):
  - Both turned copies now align: `crop`, 51.9 dB and, against the fact-check's own cut of the
    subject, 28.2 dB.
  - Genuine named copies still fell under the thresholds for two reasons in step 2 of
    ADR-0016 section 1:
    - resampling: a small copy compared with an original 5 to 7 times larger aliases in the
      warp, 25.6 and 26.4 dB;
    - tone: renderings of the same photo with other tones, 12.5 and 27.8 dB.
  - As prepared, at most one of the cases would reach `OUT_OF_CONTEXT`.
  - The maintainer decided to fix both before the run (M3-18; approved 2026-11-03): an
    area-reduced and a tone-mapped fallback, with safeguards from two review rounds. Pairs
    classed today keep their class, and neither fallback gives `edited`. A prototype gives
    30.3-35.7 dB on those copies.
- Inputs changed on 2026-11-03 (maintainer):
  - one of the cases now uses the circulating post's own file as its subject, instead of the
    fact-check's cut of it;
  - a sixth case was added (an iconic photo reused for a 2025 protest; it measures engine
    recall and the archive cost, since its named copy was never archived).
  - Other candidates were dropped:
    - an original whose page `robots.txt` closes to the project;
    - a face edit of a private person;
    - a video;
    - a fact-check site that refuses the fetch.
- Windows check: the `windows` run on `main` at 080ea40 (2026-11-03) was red. A test found a
  key fragment (`abc`) inside a SHA-256 by chance; the key was not leaked. The fix is on
  `fix/vision-key-test-fragments` (PR #72), merged before the run. The run is repeated after
  M3-18 merges.
- Re-check on merged `main` (2026-11-04, 3d92972, M3-18 merged; local, no runbook step):
  - one case reaches `OUT_OF_CONTEXT` as expected: its 918 px subject against the 6616 px
    original is `crop` (32.9 dB) through the area-reduced fallback, archived 2021;
  - the case whose two named copies differ in tone no longer does, unlike the M3-18
    prototype. Two safeguards added during M3-18 reject them:
    - the copy turned 180 degrees tone-maps to `crop` (31.2 dB), but its ORB inliers cover 3
      cells of the 3x3 grid, and `SUPPORT_CELLS` needs 4: the dark sea and space carry no
      features;
    - the brighter rendering is not linear, and 8.8 % of it is clipped. The trimmed fit keeps
      70 % of the pixels within 8 levels, and the rest leaves 4 small regions;
  - the run measures both as costs of the safeguards, for M4-00. No change is made before the
    run: these are rules the maintainer approved in M3-18;
  - the other cases are unchanged: `near_duplicate` archived only in 2026; a video whose
    earlier copy's thumbnail matches no keyframe; a copy turned 90 degrees on a page that
    refuses the fetch; a copy of an iconic photo whose page and picture were never archived.
  - Step 1 (smoke test) passes on that `main`. The local helper was saved again from the
    appendix (it gained the `tone` column).

- Run decisions (2026-11-04):
  - Engine searches by Claude in Chrome in the maintainer's browser, uploading the run's upload
    copy; Yandex not searched (needs a VPN). For Bing and Lens, whose result views list no
    picture addresses, each page's picture was picked by hand; from C3 on by ORB feature
    matching alone, so that genuine copies `match.py` cannot class are still listed (in C1's
    Lens file and C2 they were picked with `match.py`, which can drop such pages).
  - API mode skipped: the maintainer's Cloud Vision key did not work; no TinEye key.
  - The maintainer allowed Claude sessions to process the private V2 video locally (it stays
    off public access).
  - Cases whose named copy was not citable were still run to the verdict with engine copies;
    the named copy's page date was added as `read` evidence where the page states one.
  - The run's findings are added to the backlog now (B-105 to B-111) rather than at the
    milestone close, so that M4-00 and M3-19 can read them with their numbers.

## Outcome

Run on 2026-11-04 by the maintainer with a local Claude session, on `main` at `3d92972`
(M3-12, M3-13 and M3-18 merged); results in `docs/dev/validation/M3-08-validate-provenance.md`.

- Six cases, Windows: five `OUT_OF_CONTEXT` (through `EARLIER_COPY`) and one `UNVERIFIED`, each
  checked by eye by the maintainer. Four of the five rest on copies the engines found and the
  Wayback Machine archived before the claim, not on the copy the fact-check names: those were not archived as
  image bytes (7 of 9), not fetched (`robots.txt`), or not classed as the same picture.
- No unrelated picture reached a pixel class; no candidate was `edited`.
- M3-18's fallbacks carried two cases (area resampling for a small screenshot; the tone map for
  copies of a darker or washed-out rendering). Its safeguards rejected two genuine named copies
  in another case (the ORB spread rule; a non-linear rendering).
- Linux replay: the same verdicts wherever the cache holds the same answers. Feature matching
  differs between the Windows and Linux builds of OpenCV 4.14.0 (PSNR up to 1.3 dB, one class
  change).
- B-070 keyframes: fails. A phone video panning across five scenes gets 4 keyframes (one first,
  three fill), covering 2 scenes; scene detection never fires on pans.
- B-057 IPTC: every term is listed under the skill's spelling; `minorHumanEdits` is retired.
- API mode and step 5 (`LOCAL_EDIT` risk) were not run.

## Follow-ups

- Runbook reviews (2026-11-02, two rounds): all findings applied before merge; notes for M3-12
  are in its PR.
- Done before the run: the `windows` workflow on the `main` with M3-12, M3-13, M3-18 and the
  key-fragment test fix ([run 25](https://github.com/mldll/is-it-really-real/actions/runs/41818109094), green).
- By M3-17: M3-19 [ARCH] (new task). Browser-mode hits from Bing's "pages with this image" and
  Lens's "exact matches" carry a page address but no picture address, and `fetch.py` downloads
  only given picture addresses, so such hits cannot be matched (this run picked each page's
  picture by hand). Decide how a page-only hit gets its picture before the parsers are built.
- By M3-16 (local machine, browser mode): re-check the facts marked "(snippet)" in
  `docs/DATA-SOURCES.md` (not re-checked here); B-111 the Bing upload address.
- By M4-00 (with this run's numbers, one kickoff spec):
  - B-096, B-098, B-099 and the `EARLIER_COPY` part of B-100 (step 2.9 table), and whether a
    fetched image cited directly as a file counts with its candidate (M3-13 leaves it apart);
  - thresholds and M3-18's safeguards: the spread rule (`SUPPORT_CELLS`) and the linear tone
    map on the C3 named copies; engine copies of the same photo classed `different` (results
    "Thresholds");
  - B-105 keyframes on pans (B-070 failed); B-106 cross-platform ORB results (with M3-12's
    Linux margin); B-107 B-101 ties between one picture's http and https addresses; B-109
    offline replays; B-110 IPTC terms;
  - the `LOCAL_EDIT` risk (step 5, not run: no edited case with a fetchable original): find a
    case or decide to measure it on synthetic copies;
  - API mode (not run: the Cloud Vision key did not work, no TinEye key): decide whether to buy
    a TinEye key to confirm M3-05's open points (the `x-api-key` header, the field names, an
    empty multipart body with `image_url`) and re-record both engines' fixtures, or to leave
    them unverified and say so in `docs/DATA-SOURCES.md`;
  - M3-11's open check that `validation_status` holds no success codes: none of the M3-08
    subjects has C2PA, so it needs C2PA files with ingredients.
- By any (the task that adds tests reading them): commit `irr-runs/recordings/cdx/` as fixtures
  (`tests/fixtures/http/README.md`, "Recording").
- By any: M3-02's visible-text limits were not measured on real pages (the run only quoted dates
  from page text, all found); B-108 `firstseen.py`'s summary wording.
