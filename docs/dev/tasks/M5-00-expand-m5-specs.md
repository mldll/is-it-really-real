# M5-00: [ARCH] Expand M5 specs

- Status: done
- Tags: [ARCH]
- Depends on: M4-99
- Read first: `docs/dev/tasks/README.md` ("Milestone kickoff tasks"), `docs/dev/PLAN.md` (M5 and
  the backlog items targeted at M5), `docs/ARCHITECTURE.md`, `docs/EVIDENCE-RULES.md`,
  `docs/DATA-SOURCES.md`, `docs/VALIDATION.md`, `docs/dev/IDEAS.md`

## Goal

Ready specs for every M5 task (`context.py` weather and sun position, `factcheck.py`, the
predicates `CONTEXT_CONTRA` and `FACTCHECK_MATCH`), with the services re-verified, plus the rule
decisions carried over from M4.

## Deliverables

- ADR-0025 (rule decisions carried over from M4) and ADR-0026 (context and fact-check gates), both
  approved by the maintainer on 2026-11-13; ADR-0021 section 7 reworded (B-164).
- `ready` specs M5-01 to M5-07; PLAN order and titles; backlog items targeted at M5 placed
  (B-007, B-156, B-159 to B-164, B-166, B-183).
- `docs/DATA-SOURCES.md` re-verified for Open-Meteo, the Fact Check Tools API, the NOAA equations
  and the fact-checker sites; `docs/ARCHITECTURE.md` inventory and run directory.
- Ideas: I-002 stays parked (note); new I-018 and I-019 record the Q2 rows the recommendation
  kept as information only (shadow direction; snow, rain, cloud, floods), with a trigger to
  reconsider them on M5-07's data; I-020 (no Open-Meteo subscription path).
- The `irr-dev` environment's allow list gained the M5 hosts (with the maintainer's approval);
  `scripts/dev/allowed-hosts.txt` and `docs/dev/DEV-SETUP.md` list them.

## Decisions

### Maintainer's answers (2026-11-13)

Asked in the maintainer's session after the M4 close (PR #113), item by item with a use case,
the logic today, options and the verdict before and after; every item as recommended. Recorded in
ADR-0025 (`accepted`):

- B-156: no `detector` item has target `H:authentic` (section 1).
- B-164: ADR-0021 section 7 aligned to the rule, which binds `detector` items; no behaviour
  change (section 2).
- B-159, B-160: one echo rule, 4 consecutive words, over query and fragment values (split on `&`
  and `;`), `;` path parameters and search-route path segments of every URL the fetch passed
  through; `fetch.py` records the redirect chain (section 3).
- B-161: a closed list of web-archive URL forms; hidden-URL forms get no origin (section 4).
- B-162: a redirect whose request names its target merges nothing (section 5).
- B-163: page credits and `ORIGIN_TRACED` need basis `engine` or `listed` (section 6).
- B-183: the conflict-side tags of every latest firstseen output of the run count in the
  conflict check, cited or not (section 7).

### Maintainer's answers on M5 (2026-11-13)

Asked the same way (Q1-Q7), every item as recommended; recorded in ADR-0026 (`accepted`):

- Q1: a closed observation vocabulary with a crop; `CONTEXT_CONTRA` from a decisive rule only.
- Q2: only the sun decides, `direct-sunlight` at or below -2 degrees and `night-sky` at or above
  +10 degrees over the whole interval and circle; shadow direction, snow, rain, cloud and floods
  are information (I-018, I-019).
- Q3: context checks only contradict.
- Q4: a sun mismatch contradicts the time or the place claim of the check.
- Q5: Open-Meteo free service, optional subscription key (superseded by the amendment below: no
  subscription path), the CC BY credit in the report, the place rounded to 0.1 degrees, no
  opt-in flag.
- Q6: `FACTCHECK_MATCH` needs the review page to show the picture (a `NEAR_DUP` row not near a
  limit), the page's own ClaimReview rating in `false_context` and no excluding class, a listed
  IFCN publisher, a claim target.
- Q7: links without a key, the API with `IRR_FACTCHECK_API_KEY` (text, or public URLs of copies
  already found); never the subject.

### Maintainer's answers after the review (2026-11-13)

- `FACTCHECK_MATCH` counts only the review's own picture (the ClaimReview's image, else the
  page's `og:image`/`twitter:image`), and the note shows the review's `claim_reviewed`
  (ADR-0026 section 6, condition 1).
- Confirmed: weather records only as `detector` evidence contradicting the check's claims; a
  `computed` sun item refused where no decisive rule holds; IFCN `In Renewal` publishers listed.
- Open-Meteo's subscription is skipped (no trial; ADR-0026 amendment, I-020).
- Global publishers first: the fact-checker tables, fixtures and M5-07 cover every region and
  several languages, Ukrainian ones among them, never specific to them.
- API keys: every feature works without a key; only `[MAINTAINER]` tasks create, use or
  validate a key (`CLAUDE.md` rule 5, `docs/dev/WORKFLOW.md` "API keys", ADR-0026 section 8).

### Choices made in this task (conventional, not asked)

- The sun position is the project's own NOAA implementation, checked against `astral` in tests.
- Weather records are cited only by `detector` items of family `weather` that contradict a claim
  of the check (cap 3): weak, never deciding.
- `data/factcheckers.json` counts IFCN statuses `Verified Signatory` and `In Renewal`.
- `FACTCHECK_MATCH` is computed on `irr.match/1` rows (the review page's markup copied into the
  row, as `page_origin_basis` is), not on `irr.factcheck/1`, which is discovery only; the
  EVIDENCE-RULES row changes its source in M5-04.
- A `computed` item citing a sun check is accepted only where `CONTEXT_CONTRA` holds, so a strong
  contradiction always rests on a decisive rule.
- A `[MAINTAINER]` task (M5-07) validates on real cases and carries the release checks.
- The environment's allow list gained the documentation hosts, the IFCN list and its API, and four
  fact-check sites, so the implementing sessions can record fixtures without asking.

### Task split

Two implementation tasks: M5-05 (the board: detector kind rule, uncited timelines) and M5-06
(provenance: echoes, archives, redirects, credits, which touch `fetch.py`, `origin.py`,
`textnorm.py` and `firstseen.py`). Both change EVIDENCE-RULES, so their PRs wait for the
maintainer; neither depends on M5-01 to M5-04.

## Outcome

M5 is specified for implementation without further decisions: ADR-0025 and ADR-0026 accepted,
specs M5-01 to M5-07 `ready`, services re-verified. Every code task of M5 (M5-01 to M5-06)
changes `docs/EVIDENCE-RULES.md`, so each PR waits for the maintainer's approval before it
merges, and branches never stack. Order: M5-01, M5-03, M5-05 and M5-06 can start at once; M5-02
starts after M5-01 is merged; M5-04 after M5-02 and M5-03 are merged; M5-07 after all.

## Follow-ups
