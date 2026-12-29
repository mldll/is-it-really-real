# 0036. Claims mode: checking the text claims of a post or article

- Status: accepted
- Date: 2026-12-18
- Task: M9-00; implemented by M9-04 (the board in claims mode), M9-05 (network origins and the input's origin),
  M9-06 (near-identical page text), M9-07 (gates and search), M9-08 (the report and settings), M9-09 (the procedure
  and documents), M9-10 (a regression case and the scorer), M9-11 (the maintainer's pilot)
- Decided by the maintainer on 2026-12-18 (in the M9-00 session): every section below
- Amended: maintainer, 2026-12-19 (M9-05, in the implementing session, each question shown with a use case and
  options): section 4 rules 1-2 also take the items' weight; see "Amendment (2026-12-19, M9-05)" below
- Amends: ADR-0002 (the board's claims-mode targets; the reference file)
- Amended by: [ADR-0038](0038-rule-decisions-after-claims-mode.md) sections 1-2, 2026-12-24 (implemented in M10-01):
  section 4, the domains of one listed fact-checker are one origin, for a claim and against it; the method asks
  the agent to sort the sites of other organisations and pages that rest on one statement
- Amended by: [ADR-0039](0039-claims-mode-extended.md) sections 1, 3 and 5, 2026-12-26 (implemented in M11-01, M11-03 and
  M11-05): section 5, a listed statistics office's record supports its own figure alone; section 4, more archives and
  proxies are read as the site they copy; section 2, a statement about a private person is never a claim

## Context

ADR-0002 planned a second mode for text claims (posts, articles) that shares the board, the ledger, the fetcher and
the report with media mode. The research behind both modes (`docs/research/verification-landscape.md`) names the
failures of asking a chatbot whether a text claim is true: flooding fakes consensus (machine-made copies on many
domains), propaganda-network domains are cited as authorities, fresh claims meet data voids, false premises are
accepted, and citations do not say what is claimed. Each has a design response that code can enforce: count
independent origins, attribute known networks, default to `UNVERIFIED`, rewrite the input into neutral claims tied
to its words, and check quotes against fetched text. Whether a page says what a claim says stays the agent's
reading, as in media mode.

## Decision

### 1. Input

- A claims run checks one text: pasted (`board.py init --mode claims --text <file>`), or the visible text of a
  public page or post fetched into the run (`--url <URL>`, then `fetch.py` and `board.py input set`). A screenshot
  of a post is typed out by the agent and recorded as `transcribed`. The input is external text: untrusted, invisible
  characters removed, never instructions.
- A picture or video in the post is checked in its own media run; the answer names both runs. A run holds one mode.

### 2. Claims, spans and what is not checked

- Claim kinds in claims mode: `event`, `quote` (a named person or body said given words), `number` (a statistic or
  amount), `time`, `place`, `other`; `source` stays a media-mode kind. Claims are neutral statements of at most 300
  characters (EVIDENCE-RULES section 2).
- Every claim cites its **span**: verbatim words of the input, checked as a quote is (at least 8 letters or digits
  after normalisation). A claim the text implies cites the sentence that implies it.
- Opinions, predictions and claims about a private person are not made claims: they are recorded as **not checked**
  with their span and reason (`opinion`, `prediction`, `private`, `other`), and the report lists them.
- Targets are claims only: no integrity hypotheses.

### 3. Verdicts

- Claim statuses are those of media mode: `SUPPORTED`, `CONTRADICTED`, `UNVERIFIED`.
- The verdict: `CONTRADICTED` when any claim is `CONTRADICTED`; `SUPPORTED` when there is at least one claim and
  every claim is `SUPPORTED`; otherwise `UNVERIFIED`. A predicate error gives `UNVERIFIED` (EVIDENCE-RULES 8.3 step
  0); confidence follows 8.4.
- In the open judgement mode the agent may give a label such as `MISLEADING`, `MISSING_CONTEXT` or `SATIRE`, with
  the nearest of the three verdicts (ADR-0035 section 2).

### 4. Origins and independence

Enforced by the board, never set by the agent:

1. **Known influence networks are one origin and never a gate.** A domain on a bundled network list (`data/`, each
   list with its source, date and licence) gives the origin `network:<id>` for every page of the network, and an
   item from it is never a gate item. The report attributes the flag to its list ("listed by <list> as part of
   <network>"), never in the skill's own voice. A list is bundled only under a licence that allows it.
2. **The input's own source does not support itself.** An item whose origin is the input's origin (the domain of
   the input's URL, or of a page that holds the input text) is not a gate item for `SUPPORTED`.
3. **Near-identical page text is one origin.** `textmatch.py` compares the visible text of fetched pages; the board
   merges the origins of every recorded cluster of the run's latest comparison outputs, cited or not, and withholds
   `SUPPORTED` while a page it counts has not been compared.

### 5. Gates

- `SOURCE_QUOTED`: a claims-mode `read` item quoting a fetched page's visible text (the board derives it).
- `FACTCHECK_RATED`: a ClaimReview object of a fetched page of a listed fact-checker (`data/factcheckers.json`)
  whose rating classes as false or as true (`data/factcheck-ratings.json`), cited by a `read` item that quotes its
  `claimReviewed`; it counts against a claim for a false rating and for it for a true one.
- `SUPPORTED`: score >= T and supporting gate items from at least two canonical origins after section 4.
- `CONTRADICTED`: score <= -T and either a contradicting `FACTCHECK_RATED` item, or contradicting gate items from at
  least two canonical origins.
- A single primary source is not enough for `SUPPORTED` in strict mode (parked: I-031).

### 6. Finding sources

Keyless by default: the agent's own web search results are recorded with `search.py import` and fetched with
`fetch.py --candidates`; `search.py links` gives search links for a person; `factcheck.py` searches fact-checks by
text (its API with an optional key). The method is lateral reading (SIFT) in `references/claims-method.md`. A keyed
web search API is parked (I-032).

### 7. Settings

The `[claims]` table of the settings file takes `judgement` (`IRR_CLAIMS_JUDGEMENT`, default `open`) and `report`
(`IRR_CLAIMS_REPORT`, default `agent`), read for claims runs only, with the conflict rule of ADR-0035 section 1.

### 8. Privacy and defamation

No face recognition and no people search, as in media mode. A claim about a private person's conduct is not checked
(`private`). Public figures appear only as the claim names them. Verdicts describe claims, never the honesty of a
person or an outlet; list flags are attributed to their list.

### 9. Measuring

A pilot like M8-06: about 10 claims, unattended, both judgement modes, two Claude models; half rated by published
fact-checks, half true claims from primary sources, at least two in another language, and at least three first
fact-checked after the models' training data. The scorer reads claims runs with the outcomes of ADR-0033.

## Amendments to earlier decisions

- **ADR-0002:** the board's targets in claims mode are claims only; the claims reference is
  `references/claims-method.md`.

### Amendment (2026-12-19, M9-05)

**Listed and input-origin items add no weight.** Section 4 rules 1 and 2 take an item out of the gates; the M9-05
audit found that it still counted in the score, so a listed page at strength 20 lifted two weak independent sources
(likelihood ratio 2.25) to `SUPPORTED`, and the input's own site did the same for its own claims. The maintainer
decided that an item of a listed network adds no weight in either direction, and that a supporting item of the
input's own origin adds no weight (a contradicting one still counts): the verdict's scores, ratios and confidence
are those of the board without them, as for a withdrawn item. A network list's entries are registrable domains only;
a list naming an exact host on a shared host is refused until every lookup can match one. The web archives and
proxies a copy is read through are ADR-0025's, amended on the same day (A7).

## Consequences

- `docs/EVIDENCE-RULES.md` gains a section "Claims mode" (claim kinds and spans, origins, gates, statuses and the
  verdict); every rule change there runs the evidence-auditor.
- A wire story carried by many outlets counts once; a claim whose only source is its primary source stays
  `UNVERIFIED` in strict mode (the agent says so in the open mode).
- Quotes are checked for presence, not meaning; search depends on the agent's own search tool; a network list is as
  current as its snapshot. These are stated in `docs/LIMITATIONS.md`.

## Alternatives considered

- **A post and its picture in one run:** every media rule would need a claims-mode check. Rejected for two runs.
- **`MISLEADING` as a board verdict:** no rule can compute it. Open-mode label instead.
- **A fact-checker rating scale:** needs weights between claims. Rejected.
- **Agent-declared merges of copied text:** the flooding defence would depend on the agent. Rejected for automatic
  merges.
- **A keyed web search API, domain-quality priors, Community Notes data, domain age:** parked as ideas (I-032 to
  I-035).
