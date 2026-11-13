# M5-00: [ARCH] Expand M5 specs

- Status: in-progress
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

- Part 1 (done, this PR): ADR-0025 with the eight rule decisions from M4 (approved by the
  maintainer on 2026-11-13); ADR-0021 section 7 reworded (B-164); specs M5-05 and M5-06 `ready`;
  backlog B-156, B-159 to B-164 and B-183 ticked with their task.
- Part 2 (remaining): specs M5-01 to M5-04 `ready` (interfaces, models, thresholds with
  rationale, acceptance criteria, fixtures and recorded responses); `docs/DATA-SOURCES.md`
  re-verified for the weather, sun-position and Fact Check Tools services, with links; an ADR for
  any architecture, rule, privacy or scope decision (the two new gate tags change
  EVIDENCE-RULES); the remaining backlog items targeted at M5: B-007 (`SECRET_PARAMS` for the
  Fact Check Tools key, into M5-03) and B-166 (`irr.context/1` in
  `tests/test_board_traced_outputs.py`, into M5-01); the ideas whose trigger names M5 or its
  subject (none found on a first pass; check again); PLAN order (M5-05 and M5-06 can run in
  parallel with M5-01 to M5-04).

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

### Task split

Two implementation tasks: M5-05 (the board: detector kind rule, uncited timelines) and M5-06
(provenance: echoes, archives, redirects, credits, which touch `fetch.py`, `origin.py`,
`textnorm.py` and `firstseen.py`). Both change EVIDENCE-RULES, so their PRs wait for the
maintainer; neither depends on M5-01 to M5-04.

## Outcome

## Follow-ups
