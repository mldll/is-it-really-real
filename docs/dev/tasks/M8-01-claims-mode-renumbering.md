# M8-01: Claims mode is milestone M9 in the public files

- Status: done
- Tags: none
- Depends on: none
- Read first: `CLAUDE.md`, `docs/ARCHITECTURE.md` ("Modes", "Cross-cutting concerns": Settings),
  `docs/DATA-SOURCES.md` ("Claims mode"), ADR-0002, ADR-0027 section 1, ADR-0034 section 2,
  `docs/decisions/0021-forensic-and-ai-generation-signals.md` (how an amendment is written)

## Goal

The maintainer moved claims mode from milestone M8 to M9 on 2026-12-11. M8 is now "Agent judgement", an open mode
beside today's strict one, and the optional MCP server is M10. Ten lines in eight public files still name claims
mode "M8". After this task, no public file names a milestone for claims mode other than M9, and ADR-0034's version
example names no mode. The task changes text only: no rule, behaviour or test.

## Deliverables

Text edited in place (each line names claims mode's milestone):

| File | Line today | Becomes |
|---|---|---|
| `CLAUDE.md` | "checking **text claims** (posts, news) follows in milestone M8" | "... follows in milestone M9" |
| `docs/ARCHITECTURE.md`, "Modes" table | `claims` ... `M8` | `M9` |
| `docs/ARCHITECTURE.md`, Settings | "`[claims]` accepted and not read until M8" | "... until M9" |
| `docs/DATA-SOURCES.md` | "## Claims mode (M8, planned)" | "## Claims mode (M9, planned)" |
| `skills/is-it-really-real/references/README.md` | "Claims mode (milestone M8) will add its own method file here." | "(milestone M9)" |
| `skills/is-it-really-real/scripts/board.py` | `help="board mode (only media for now; claims mode follows in M8)"` | "... follows in M9" |
| `skills/is-it-really-real/scripts/irr_common/settings.py`, two comments | "Reserved for claims mode (M8)", "`[claims]` is accepted and not read (M8)" | `M9` in both |

ADRs keep their decided text; each gets a short amendment section at its end, in the form of ADR-0021's
amendments:

- **ADR-0002** ("claims (milestone M8)", "claims mode defined in M8") and **ADR-0027** section 1 ("M8's claims
  mode"): `### Amendment (<date>, M8-01): claims mode is milestone M9`, saying that the maintainer moved claims
  mode to M9 on 2026-12-11, that M8 is the open judgement mode and M10 the optional MCP server, and that every
  "M8" of the ADR's claims mode reads M9.
- **ADR-0034** section 2 ("M7: `v0.1.0`; M8, claims mode: `v0.2.0`"): the same amendment, and its example reads
  "M7: `v0.1.0`; M8: `v0.2.0`" (one minor release per milestone, whatever the milestone holds).

## Interface

None. `board.py init --help` shows the new help text; no flag, value or output changes.

## Acceptance criteria

1. `git grep -n -I "M8"` over `CLAUDE.md`, `docs/` (except `docs/VALIDATION.md` and `docs/dev/tasks/`),
   `skills/` and `tests/` finds no line that names claims mode's milestone; each remaining hit is a candidate ID
   (`M1`-`M8` in `tests/fixtures/wayback_fixtures.py`, `tests/test_firstseen.py`,
   `tests/test_search_procedure_m6_17.py`) or an amendment section of this task.
2. ADR-0002, ADR-0027 and ADR-0034 each end with the amendment section above; their earlier text is unchanged.
3. `docs/decisions/README.md` is unchanged (titles and statuses stay).
4. The full suite and the verify step pass (`tests/test_skill_docs.py` keeps `references/README.md` valid).
5. The public `README.md` is not changed.

## Out of scope

- Anything about the open judgement mode itself (M8-00 decides it; later M8 tasks build it).
- `docs/VALIDATION.md` and archived specs: they record what was true when written.
- Test candidate IDs named `M8`.

## Decisions

- The amendment sections go at the very end of each ADR (after "Alternatives considered"), as the spec and
  criterion 2 ask, with the spec's `###` heading; earlier ADRs place amendments inside "Decision" (ADR-0021).
- Criterion 1's grep still hits four decided ADR lines that name "M8" for claims mode (ADR-0002 lines 17 and 27,
  ADR-0027 line 60, ADR-0034 line 33). Criterion 2 and the deliverables keep them as written, so criterion 2
  takes precedence; each ADR's amendment says how they read now.
- The grep's other hits name no milestone of claims mode: ADR-0035's M8 task IDs (the open judgement mode),
  candidate IDs (`M8` in the files criterion 1 names, `M85` in `tests/test_report_m6_26.py`) and base64 text in
  `skills/is-it-really-real/data/c2pa/*.pem`.
- No `- Amended:` line was added to the ADR headers (ADR-0021 has one): the header is earlier text, which
  criterion 2 keeps unchanged; the amendment heading at each ADR's end carries the change.

## Outcome

Eight lines in six files now name M9 for claims mode (`CLAUDE.md`, `docs/ARCHITECTURE.md` twice,
`docs/DATA-SOURCES.md`, `references/README.md`, `board.py`'s `--mode` help, two comments in `settings.py`).
ADR-0002, ADR-0027 and ADR-0034 each end with "Amendment (2026-12-14, M8-01): claims mode is milestone M9";
ADR-0034's amendment gives the version example without a mode. No rule, behaviour or test changed; the public
`README.md` and `docs/decisions/README.md` are unchanged.

## Follow-ups

None.
