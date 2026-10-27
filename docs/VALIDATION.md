# Real-data validation

What the skill has been checked against outside the offline test suite: real photos and videos,
real services, and the platforms it runs on. Offline tests (`docs/TESTING.md`) prove the logic on
synthetic inputs; this page records how the tools behaved on real material.

Entries are added when a milestone closes (`docs/dev/WORKFLOW.md`, "Milestone close"). They link
published fact-checks rather than reproducing media, and never include material about private
individuals.

## Results by milestone

No product validation yet: the first real-data validation is M2-08 (intake on real photos, AI
images and a video).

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
