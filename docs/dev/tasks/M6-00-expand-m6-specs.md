# M6-00: [ARCH] Expand M6 specs (SKILL.md structure, report format)

- Status: done
- Tags: [ARCH]
- Depends on: M5-99
- Read first: `docs/dev/tasks/README.md` ("Milestone kickoff tasks"), `docs/dev/PLAN.md` (M6 and
  the backlog items targeted at M6 and its tasks), `docs/ARCHITECTURE.md`, `docs/EVIDENCE-RULES.md`,
  `docs/DATA-SOURCES.md`, `docs/VALIDATION.md`, `docs/dev/IDEAS.md`

## Goal

Ready specs for every M6 task: the agent procedure in `SKILL.md` and its references, `report.py`,
`evidence.py`, a crop tool, the dogfooding setup and the maintainer's real runs, plus the rule
questions carried over from M2-M5, so that M6 can be implemented without further decisions once
the maintainer has answered them.

## Deliverables

- ADR-0027 (`accepted` 2026-11-20): `SKILL.md` as a checklist with one-level references, the one
  question, the report from a current verdict in three user-selectable modes (`agent` default,
  `noted`, `strict`) with marked untrusted text, the skill's settings file, the evidence image,
  `crop.py`, the agent's answer.
- ADR-0028 (`accepted` 2026-11-20): questions Q1-Q13 with the maintainer's decisions (Q7 decided
  on 2026-11-19), and the items deferred to M6-05.
- `ready` specs M6-01 to M6-08; three new tasks: M6-06 (the board rules and output guards of
  ADR-0028), M6-07 (`crop.py`), M6-08 (the settings file); PLAN order changed so dependencies come
  first.
- Every backlog item targeted at M6, M6-00, M6-01, M6-02, M6-03 or M6-05 placed in a spec and
  ticked with a pointer (46 items).
- Ideas read: I-001, I-008, I-017, I-018, I-019 (below).
- `docs/DATA-SOURCES.md`: re-check of 2026-11-20; `docs/ARCHITECTURE.md`: inventory rows for
  `crop.py`, `report.py`, `evidence.py` and the run directory's `crops/` and `report/` files;
  `references/README.md`: the planned files of ADR-0027.

## Decisions

### Maintainer's answers (2026-11-20)

Asked in the maintainer's session in four groups (the agent's procedure; the report and the
image; what the board accepts; gaps where the rules decide wrongly), each question with a use
case, the logic today, options, the proposed fix and the result before and after, after a
reviewer pass had corrected Q2, Q11, Q13 and the skip-notice condition. Recorded in ADR-0027 and
ADR-0028 (both `accepted`):

- Group 1 (`SKILL.md`): as recommended: the checklist with one-level references; one question
  before any search; the provider order with the browser-only sentence (ADR-0028 Q10);
  `WIDE_CLAIM` at 31 days and 50 km (Q9); every keyframe looked at (I-017 stays parked).
- Group 2 (report and image): the current-verdict rule and no intake re-run (B-034, B-046),
  untrusted text (B-023, B-025, B-142, B-208), the evidence image and `crop.py`, and the
  skip-notice condition as recommended. The report's author **changed**: the agent's report is
  the default (`agent`), the user can switch to `noted` (template report with a labelled agent's
  note) or `strict` (templates only); `agent` mode keeps the board header and the wording check
  that refuses a draft naming another verdict; the choice comes from a general settings file of the
  skill (conversation or slash-command argument > `IRR_REPORT` > project `irr.toml` > user
  `config.toml` > default), recorded per run (new task M6-08).
- Group 3 (what the board accepts): Q1, Q4 with Q12, Q5 as recommended; Q3 **changed** to (b):
  several subject files stay allowed and every rule covers all of them.
- Group 4 (gaps): Q2 (a) with (b), Q6, Q8, Q11 (a) as recommended; Q13 (a) with every guard of
  ADR-0026 section 6 required and tested on named-picture rows, and the picture tied to the
  ClaimReview whose rating is read.

### Placement of the backlog items

| Item | Placed in |
|---|---|
| B-017, B-041, B-069, B-103, B-114, B-115, B-116, B-147, B-180 (procedure part), B-197, B-204 | M6-01 |
| B-023, B-025, B-034, B-104, B-142, B-180 (report part), B-208 | M6-02 |
| B-168 | M6-03 |
| B-026, B-046 with B-067, B-068, B-174, B-189 with B-206, B-196, B-198, B-199, B-200, B-202, B-203, B-221 | M6-06 (ADR-0028 Q1-Q8, Q11-Q13) |
| B-048 | M6-06 (warning, ADR-0028 Q9), M6-01 (claim precision), M6-02 (width shown) |
| B-148 | ADR-0028 Q10; M6-01 (`search-strategy.md`), M6-02 (the browser-only sentence) |
| B-181 | M6-01 (how to split), M6-05 (counts for the decision) |
| B-019, B-087, B-143, B-146, B-210 to B-216 | M6-05 (data for a decision after the runs) |

B-146 (the Bing tile variant) moves from M6-01 to M6-05: the saved pages that show it are on the
maintainer's machine, so the variant can only be studied with pages M6-05 keeps.

### Ideas

- I-001 (aliases): stays parked; M6-05 records any double counting.
- I-008 (Save Page Now): stays parked (ADR-0027, "Alternatives"): the report links the run's own
  copies and the original URLs; nothing in the verdict needs durable links.
- I-017 (faster `copy_move`): stays parked; step 1's trigger ("M6-01 decides how the agent
  chooses frames") is decided: the agent looks at every keyframe intake made, and `forensics.py`
  runs on all of them. M6-05 records video run times.
- I-018 (shadow direction) and I-019 (weather rules): stay parked; M6-05 records any case that
  would need them.

### Services re-checked (2026-11-20)

M6 adds no service. Pages read from the cloud session: Open-Meteo terms (limits unchanged:
fewer than 10,000 calls a day, 5,000 an hour, 600 a minute; CC BY 4.0), Fact Check Tools
`claims:search` and `claims:imageSearch` (parameters unchanged; `imageSearch` warns that external
image URLs may fail), Claude's skill authoring best practices (ADR-0027 Context). Not reachable
from the session: `agentskills.io`, `tineye.com` and `services.tineye.com` (did not resolve), and
the Cloud Vision pricing page (rendered empty); their rows keep the M3-16 check, and M6-05 runs
them live.

### Choices made in this task (conventional, not asked)

- The report and the image are board outputs (never citable), like `verdict.json`.
- `report.py` and `evidence.py` share one "current verdict" check (`irr_common/report_inputs.py`).
- Bitmap font in the image: no font file to bundle or licence.
- `IRR_COMMAND_LOG` records the agent's commands for regression cases (M6-04); off by default.
- Three cases for M6-04: out of context, AI-generated and nothing found, the three answers a
  person most needs to read correctly.

### Task order

M6-06, M6-07 and M6-08 first (independent of each other); then M6-03, M6-02, M6-01, M6-04, M6-05. M6-06, M6-03 and M6-02 change `docs/EVIDENCE-RULES.md` (M6-03 and M6-02
only its list of board-output schemas), so their PRs wait for the maintainer.

## Outcome

M6 is specified for implementation without further decisions: ADR-0027 and ADR-0028 accepted by
the maintainer on 2026-11-20, specs M6-01 to M6-08 `ready`, 46 backlog items placed.

## Follow-ups

None. The reviewer's findings (five blocking: Q2 could let unsigned metadata override a capture,
Q13 widens a gate, B-168 had no recorded keypoint sizes, the skip-notice condition, factual slips
in Q1 and Q11; nineteen non-blocking) were fixed in this PR before the maintainer answered.
