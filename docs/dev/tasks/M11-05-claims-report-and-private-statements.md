# M11-05: Claims report and private statements

- Status: ready
- Tags: none
- Depends on: M11-01
- Read first: `docs/decisions/0039-claims-mode-extended.md` section 5, `irr_common/report_claims.py`, `irr_common/report_build.py`
  (`evidence_rows`), `irr_common/report_render.py` (`evidence_lines`, `autolink`), `irr_common/report_model.py` (`EvidenceRow`),
  `irr_common/board_model.py` (`add_claim`, `add_not_checked`), `irr_common/board_evidence.py` (`check_span`), `SKILL.md`
  ("Answer")

## Goal

The strict answer can be written from the report alone, with its links and reasons. A statement about a private person can never
be a claim at the same time.

## Deliverables

- The report's model, builder and renderers; the strict answer (`answer.md`); `board.py claim add` and `skip add`; `SKILL.md`,
  "Answer"; `docs/EVIDENCE-RULES.md` 11.2 and 11.3.
- Tests.

## Interface

**Page addresses.** An evidence row of a claims report gains `page`: the recorded `final_url` of the fetched page the item quotes
or cites, as untrusted text with the length limit of other addresses, or null when the item has none. `report.md` shows it with
`autolink` under the item's quote. A withdrawn item keeps its address out of the answer. Media reports keep their bytes.

**The strict answer.** `SKILL.md` tells the agent to take links from the report's page addresses, no longer from the fetch record.
`answer.md` gains two kinds of fixed lines, chosen by the rules' result, never by the agent:

| When | The line says |
|---|---|
| a claim is `UNVERIFIED` | which condition failed: too little weight, one independent source where two are needed, no text comparison, or a source against it |
| a claim is `SUPPORTED` through `OFFICE_RECORD` | the figure rests on the office that publishes it; nobody else confirmed it |

With several failed conditions the line names the first in this order: no source, too little weight, one source, no comparison.

**Private statements.** Two spans *overlap* when some occurrence of one in the input shares a character with some occurrence of the
other.

- `claim add` with a `--span` that overlaps a not-checked entry with the reason `private` is refused (exit 2). The message names
  the entry by its ID only and does not repeat the words.
- `skip add --reason private` over the span of an existing claim is refused (exit 2). The hint: start a new run without that claim,
  since a claim cannot be removed.
- Other reasons are not affected. A board stored before this change is read as before.

## Acceptance criteria

1. Each item of a claims report that quotes a page shows that page's address in `report.json` and `report.md`; an address with
   Markdown, control characters or over the limit is shown as escaped, cut text and never as a link.
2. `answer.md` holds the right line for each failed condition and for an office's figure, on synthetic boards; it holds no address
   that the report lacks.
3. Both refusals hold for equal, contained and partly shared spans, and for a span that occurs twice; adjacent spans pass. Neither
   message holds a word of the statement.
4. Media-mode reports and answers are byte for byte as before.
5. `bash scripts/dev/verify.sh` passes.

## Out of scope

Removing a claim; withholding words in `board.json`; the open answer's format.

## Decisions

## Outcome

## Follow-ups
