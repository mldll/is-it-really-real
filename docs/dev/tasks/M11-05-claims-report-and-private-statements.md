# M11-05: Claims report and private statements

- Status: done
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

- **Order of the reasons.** The spec orders four of the five. "A source against it" is named first, and only when the claim would
  be `SUPPORTED` without the gate items that contradict it: that source is then all that keeps it undecided. Otherwise the order of
  the spec holds (`board_rules_claims.Undecided`).
- **Unknown tags first of all.** While the gate tags of an item on a claim (or of a latest output of the run) could not be computed,
  the line says that and nothing else: the source it would ask for may already be on the board (EVIDENCE-RULES 11.6, step 0).
- **For or against.** A line speaks of the status the claim's evidence leans to, so one denial reads "only one independent source
  contradicts it" (`UndecidedBy.direction`).
- **The checks name their conditions.** `_Check.failed` is filled where `missing` is, so the line and the notes cannot disagree.
- **Strict runs only.** The new line is not in the `answer.md` of an open run (its format is out of scope); `report.json` holds the
  reason in both. The line for an office's figure is M11-01's, unchanged, and stays in both.
- **Which addresses are links.** `page_link` is stricter than `autolink`: visible ASCII without `[`, `]` and `*`, and no HTML
  entity (GitHub decodes one inside a link). An address with a quote mark, an apostrophe or `|` is text too, as `autolink` has
  it. In an address shown as text, `www.` and `@` are kept from becoming links of their own and `~` from striking text through.
  `_`, `(` and `)` stay, since ordinary addresses hold them. An invisible character or a space is shown as U+FFFD, not dropped,
  since the address without it is another one.
- **Withdrawn items** keep their address in the report, marked as the withdrawn item's; `SKILL.md` leaves them out of the answer.
- **A page only.** An item that cites a fetched picture has no page address.

## Outcome

- `report.json` and `report.md` of a claims run show the address of each cited page (`report_claims.py`, `report_render.page_link`).
- The strict `answer.md` says in one fixed line why each undecided claim is so (`board_rules_claims.Undecided`,
  `report_text.UNDECIDED_LINES`); `SKILL.md` takes the links from the report.
- `claim add` and `skip add --reason private` refuse overlapping spans (`board_evidence.check_private_overlap`,
  `textnorm.spans_overlap`; EVIDENCE-RULES 11.2 and 11.3).
- Beyond the spec's list of conditions: a line for a claim whose items' gate tags could not be computed ("Decisions").
- Tests: `test_report_claims_answer.py`, `test_board_claims_private.py`, `adversarial/test_board_m11_05_attacks.py`.

## Follow-ups

- By the close of M11: `report_render.escape` leaves a `www.` after `_` and a mail address as they are, and GitHub links both. Page
  addresses are covered here; the other escaped text of media and claims reports is not (it would change media bytes).
- By the close of M11: `claims_counts` reads the board again for each undecided claim that has a denial (0.4 s for 30 such claims,
  6 s for 120); `rank`, `show` and `verdict` do not need the reason.
- By the close of M11: when only a predicate error keeps the verdict `UNVERIFIED` and every claim is decided, `answer.md` does not
  name the error; `report.md` does.
- A page address with a redacted parameter is a link that may not open; decide at the close of M11 whether to mark it.
