# M7-00: [ARCH] Expand M7 specs (benchmark design, release checklist)

- Status: done
- Tags: [ARCH]
- Depends on: M6-99
- Read first: `docs/dev/tasks/README.md` ("Milestone kickoff tasks"), `docs/dev/PLAN.md` (M7 and the backlog items
  targeted at M7 and its tasks), `docs/ARCHITECTURE.md`, `docs/EVIDENCE-RULES.md`, `docs/DATA-SOURCES.md`,
  `docs/VALIDATION.md`, `docs/dev/IDEAS.md`

## Goal

Ready specs for every M7 task, the rule questions carried over from the M6 audits decided, and the benchmark,
installation and release designed, so that M7 can be implemented without further decisions once the maintainer
approves ADR-0033.

## Deliverables

- ADR-0032 (`accepted` 2026-11-30): twelve rule questions (Q1-Q12) and three wording changes (W1-W3), with the
  maintainer's decisions.
- ADR-0033 (`accepted` 2026-11-30, after PR #175): the benchmark (a frozen held-out set scored against published fact-checks, outcomes, known
  limits, the published headline), keyless attended runs, installation with `npx skills add`, the release
  procedure. The four points the maintainer decided in this session are marked in it.
- `ready` specs:
  - M7-01 (benchmark format and scorer; narrowed: the set is chosen and run in M7-06);
  - M7-02 (README);
  - M7-03 (installation and the installed-folder contract);
  - M7-04 (history audit and release).

  New tasks:
  - M7-05: the board rules of ADR-0032;
  - M7-06 [MAINTAINER]: benchmark runs, multi-agent install check, release checks.

  `PLAN.md` order: M7-05, M7-01, M7-03, M7-02, M7-06, M7-99, M7-04.
- Every backlog item targeted at M7, M7-00, M7-01 or M7-02 (34 items) is placed in a spec and ticked with a pointer.
- Ideas I-024 to I-027 read (below). `docs/DATA-SOURCES.md` re-check of 2026-11-30.

## Decisions

### Maintainer's answers (2026-11-30)

Asked in the maintainer's session in four rounds. Each question gave the use case, the behaviour today, the options
and a recommendation.
- **ADR-0032.** Q1-Q6 and Q8-Q12 as recommended. Q7: option (b), every timeline kept, over the recommended (a), the
  stated gap. The review then showed that (b) keeps an archive outage's hold for good, so the documented outage
  remedy would no longer work. Asked again, the maintainer chose (b'): every timeline is kept, and an outage hold
  is lifted by a later timeline on the same match record that answers the lookup. W1-W3 are written in M7-05.
- **B-258.** A video whose reviews show no clean frame is scored against the fact-check's rating; its
  `UNVERIFIED` is a miss under the declared limit `video-no-clean-frame`.
- **Headline.** The first run on the frozen build; fixes are re-measured and shown separately.
- **Development skills.** Marked `metadata.internal: true`, and the README command names `--skill
  is-it-really-real`.
- **Set size and runs.** Discussed separately: 12 new and 8 earlier items, all keyless, with the maintainer at the
  screen answering yes to the one question and solving any Google check. Unattended keyed runs were not chosen. A
  local Claude session with a browser tool selects and drafts items and does every check it can; the maintainer
  approves items and does the live runs and the checks that need their machine. The maintainer writes the prompts
  for those sessions; the runbook only has to hold every step and check, marked AI or Maintainer.

### Placement of the backlog items

| Item | Placed in |
|---|---|
| B-270, B-271, B-274, B-275, B-276, B-281, B-287, B-288, B-294, B-295, B-296, B-302 | M7-05 (ADR-0032 Q1-Q12) |
| B-286, B-290, B-299 | M7-05 (ADR-0032 W1-W3) |
| B-258, B-260 | M7-01 |
| B-227 | M7-03 |
| B-263, B-273 | M7-02 |
| B-233 to B-240, B-254, B-257, B-259, B-262, B-289, B-306 | M7-06 (data from the benchmark runs; B-257 as an optional development item) |

### Ideas

- I-024 (archive copy of a refusing review page): stays parked; M7-06 counts items with that limit.
- I-025 (skill-content hash): its trigger, automatic updates, is not met (`npx skills update` is manual); stays
  parked.
- I-026 (TikTok AI label) and I-027 (non-English denials): stay parked; their trigger moves from M7-01 to M7-06,
  which records the data.

### Choices made in this task (conventional, not asked)

- **Item format.** Benchmark items live in `cases/bench-<split>-<NNNN>/` with `case.json` only; the scorer is
  development tooling in `scripts/dev/`, outside the skill folder.
- **Order.** M7-05 comes first, so the frozen build carries the decided rules. M7-02 comes before M7-06, because
  `README.md` lies outside `docs/` and a later edit would void the release checks. The benchmark numbers go to
  `docs/BENCHMARK.md`.
- **Video quota.** 2 of the 12 held-out items are videos, in line with the M6-05 mix.
- **Q7.** Realised by never replacing a recorded timeline (`write_output` refuses; `firstseen.py` writes a re-run
  to a free path), because a superseded record's bytes cannot be re-read (ADR-0032 "Consequences").
- **Q5's `read` exception.** Q5's option (b) keeps `read` items with a checked quote as origins, so ADR-0029's
  decided quote path stays (`e2e-0002` variant `watermark-gallery-quote`).

## Outcome

M7 is specified: ADR-0032 accepted (twelve rule questions and three wordings decided on 2026-11-30); ADR-0033
accepted by the maintainer on 2026-11-30 after PR #175. Ready specs exist for M7-01 to M7-06, two of them new
(M7-05 and M7-06), and the plan order is M7-05, M7-01, M7-03, M7-02, M7-06, M7-99, M7-04. 34 backlog items are
placed. Deviation from the plan line: M7-01 no longer selects or runs items, which moved to M7-06.

### Review

The `reviewer` found five blocking issues, all fixed before the PR:
- verify failed on references to pages that M7-01 and M7-03 create;
- Q2 could not be realised: a fallback run overwrites the exiftool record, so an output guard was added;
- Q7's cost to the outage remedy and to the re-check practice had not been shown (asked again: (b'));
- Q3 swapped the removed origin instead of removing both;
- M7-01 misquoted the privacy rule of `cases/README.md`.

The fourteen non-blocking findings were fixed in the same pass. Q11 now covers both directions `report.py`
compares; this stays within the decision "one answer from all three commands" and is listed in the PR.

## Follow-ups
