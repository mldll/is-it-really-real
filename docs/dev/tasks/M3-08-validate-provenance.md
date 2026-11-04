# M3-08: [MAINTAINER] Live validation on published out-of-context cases

- Status: awaiting-maintainer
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

## Outcome

## Follow-ups

- Runbook review (2026-11-02, first round): all blocking and non-blocking findings were applied
  to the runbook before merge.
- Runbook review (2026-11-02, second round, with M3-12 to M3-14 planned): two blocking findings
  in the M3-13 spec (a copy listed twice must not count as a tie for B-101; the B-100 guard
  must not depend on the `LOCAL_EDIT` tag, which B-102 can withhold) and the non-blocking ones
  were applied before merge. Notes for M3-12 (record defaults, evidence-auditor run) are in
  its PR.
- After the run (M4-00): decide B-096, B-098, B-099 and the `EARLIER_COPY` part of B-100 with
  the step 2.9 numbers (one ADR); also whether a fetched image cited directly as a file should
  count with its candidate (M3-13 leaves it apart).
- Before the run: re-run the `windows` workflow on the `main` that has M3-12, M3-13, M3-18 and
  the key-fragment test fix, and link it in the runbook (done 2026-11-04, see the runbook's
  "Windows check").
- For M4-00, with the run's numbers: the spread rule (`SUPPORT_CELLS`) and the linear tone
  map, measured on the case above (two genuine copies `different`).
