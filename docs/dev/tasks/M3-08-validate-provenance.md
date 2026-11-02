# M3-08: [MAINTAINER] Live validation on published out-of-context cases

- Status: awaiting-maintainer
- Tags: [MAINTAINER]
- Depends on: M3-07, M3-05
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
  other than 404 and 410, 5xx) are expected offline misses there. The container image warms up
  every M3 script (`match.py` needs OpenCV), not only the README's three.
- Cases are chosen by the maintainer from published fact-checks by the criteria in the
  runbook's input table (a named earlier copy with a URL and a date; at least a crop, an old
  page, a video and an edited picture); the runbook names no fact-checks itself.
- `fetch.py` downloads only image URLs given in the import list, so the runbook asks for
  `PAGE_URL<TAB>IMAGE_URL` lines and lists the fact-check's named copies under a comment when
  no engine returned them (so engine recall is recorded too).
- Two read-only helpers are given inline in the runbook (not committed as code): one prints a
  run's match, timeline and evidence rows, one records the CDX queries `firstseen.py` sends
  (checked against `cases/ooc-0001/recorded/`: same cache key) and one TinEye answer through
  `HttpClient(record_dir=...)`. Recordings stay under `irr-runs/recordings/` until a task adds
  tests that read them.

## Outcome

## Follow-ups
