# 0029. Open notes in every verdict, and two origins for an unsigned AI signal

- Status: accepted
- Approved: maintainer, 2026-11-23 (M6-04 PR discussion, with the use cases, the logic, options
  and the result before and after on the e2e cases' recordings): notes option C, corroboration
  option B
- Date: 2026-11-23
- Task: M6-04 (found by the dogfooding sessions); implemented by M6-10
- Implemented: M6-10 (2026-11-23); the change to `docs/EVIDENCE-RULES.md` waits for the
  maintainer's approval of its PR
- Amends: ADR-0013 section 7, ADR-0015 section 6, ADR-0016 section 3, ADR-0021 section 6 (the
  corroboration rule); EVIDENCE-RULES 8.1 step 2, 8.3 and I15

## Context

The three dogfooding sessions of M6-04 (agents that followed `SKILL.md` alone, on synthetic
cases) showed two gaps in what `board.py verdict` tells an agent.

1. **What is missing.** `missing:` notes were written only for an `UNVERIFIED` verdict, and then
   only for the verdict whose relevant score is closest. In e2e-0003 (a photo shared as "Geneva
   this afternoon", the upload declined) the agent's honest doubt that the picture is a
   photograph pushed the `AUTHENTIC` notes out, so the notes, and the strict report's "What would
   settle it", spoke of AI and edits, which the person never asked about. An `OUT_OF_CONTEXT`
   verdict (e2e-0001) said nothing about the place and event claims it left open, and a
   hypothesis over T without its gate (e2e-0002, round 1: two counted AI tags, integrity
   `UNKNOWN`) had no note at all. Every session wrote "what is missing" from the references.
2. **AI corroboration depended on what was cited.** A weak AI tag (`META_AI`, `ORIGIN_AI`,
   `WATERMARK_AI`) needed a supporting gate item from an outside origin that no item carrying one
   of those tags had. On the e2e-0002 recordings (the SDXL watermark, a gallery page stating it
   was generated with Stable Diffusion XL):

   | Items for H:ai_generated | Before |
   |---|---|
   | watermark | `OUT_OF_CONTEXT`, integrity `UNKNOWN` |
   | watermark + the gallery's `ORIGIN_AI` | `OUT_OF_CONTEXT`, `UNKNOWN` |
   | watermark + a `read` quote of the gallery page | `AI_GENERATED` |
   | watermark + `ORIGIN_AI` + the same quote | `OUT_OF_CONTEXT`, `UNKNOWN` |

   Adding a true item removed the verdict: an agent that left `ORIGIN_AI` out was rewarded.

## Decision

**Open notes (option C).** Every verdict lists, besides its other notes:

- one `open:` note per `time`, `place` or `event` claim whose status is `UNVERIFIED`: what
  `SUPPORTED` needs and what `CONTRADICTED` needs (the conditions of 8.2 it misses) and the items
  that cite it, grouped by direction, kind and counted origin;
- one `open:` note per hypothesis at or beyond T whose status does not hold: the condition it
  misses.

`UNVERIFIED` keeps its `missing:` notes. Open notes decide nothing. `report.py` lists them under
"What is missing" with a fixed hint each (`report_text.OPEN_HINTS`); its own open-claim row stays
for a `source` or `other` claim, which gets no open note.

**Two origins (option B).** `META_AI`, `ORIGIN_AI` or `WATERMARK_AI` on a supporting gate item
decides `AI_GENERATED` when the supporting gate items for `H:ai_generated` come from at least
two distinct canonical origins, at least one of them outside (`domain:`, `account:`,
`service:`), as `SUPPORTED` needs two origins. Two readings of one file (`subject`) or of one
site stay one origin; an item of origin `agent` counts as none, and so does every item of the
canonical origin of an item carrying `NEAR_LIMIT_HOLD` (a withheld `ORIGIN_AI`, M4-14). Adding
a supporting gate item never removes `AI_GENERATED`, except an item carrying `NEAR_LIMIT_HOLD`,
which removes its origin. On the table above, after: `OUT_OF_CONTEXT` for the watermark alone, and
`AI_GENERATED` for each of the other three.

## Options weighed

- Notes: A keep; B per-claim notes; C per-claim and threshold notes (chosen); D the same notes
  built by `report.py` only (smaller, but the agent sees them only after the report).
- Corroboration: A keep; B two origins (chosen); C keep the rule and exclude the domain of every
  earliest copy whose page states AI, cited or not (monotone, stricter: the gallery statement
  could never corroborate).

## Consequences

- Stated cost of B: the open watermark payload, or a metadata declaration, and a page of another
  site saying the picture was made with AI are two origins, so `AI_GENERATED` from them is as
  strong as those two sources. Someone who embeds the payload and posts the picture with "made
  with AI" on their own site gets `AI_GENERATED`, as they already could through a `read` quote
  before. Two sites that each state "AI-generated" are two origins too.
- Tests that encoded the replaced rule now assert the new one (M6-10 PR lists them); the
  invariant I15 reads the new rule; the walkthrough's notes and the golden reports gain `open:`
  notes, with no verdict changed.
- The notes grow longer reports; an agent's draft explains them in its own words.
- Stated gap, open for the maintainer: the `NEAR_LIMIT_HOLD` exclusion reads cited items only.
  Citing a flagged timeline row removes its origin, and leaving the row out keeps it, so an
  agent can still be rewarded for leaving out a held row (M6-10 review). Reading the uncited
  `NEAR_LIMIT_HOLD` of the run's latest timelines too, as the conflict check already does
  (8.1 step 1), would close it; that is a rule change.
- Stated gap, open for the maintainer (M6-10 audit, the remaining gap of ADR-0023 section 2.1):
  `firstseen.py` reads a fetched page's AI statements whatever the row's `page_origin_basis`,
  while a row without a basis has the origin of the picture's host. A page that states "made
  with AI" but does not list the picture, served from another host, then gives `ORIGIN_AI` of
  the host's origin, and a quote of the page is a second origin: one site counts twice. The
  replaced rule left the same gap. Options: give such a row the page's origin when its
  statement comes from the page, or read no page AI statement without a basis (strict xfail
  `test_origin_ai_read_from_a_page_without_origin_basis_and_a_quote_of_it_are_one_site`).
