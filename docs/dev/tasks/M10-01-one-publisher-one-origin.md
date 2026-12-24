# M10-01: Claims mode: one fact-checker entry is one origin

- Status: done
- Tags: none
- Depends on: none
- Read first: `docs/decisions/0038-rule-decisions-after-claims-mode.md` sections 1-2, `docs/EVIDENCE-RULES.md` sections 5
  and 11.5, `irr_common/board_rules_claims.py` (`_read_board`, `_Origins`, `_input_keys`, `_uncounted_origins`),
  `irr_common/board_textmatch.py` (`with_text_merges`), `irr_common/factcheck_rules.py` (`publisher_for`),
  `references/claims-method.md` steps 5 and 6

## Goal

Two pages of one news agency are no longer two sources for a claim. `data/factcheckers.json` lists AP under `ap.org`
and `apnews.com` and Reuters under `reuters.com` and `reutersagency.com`; in claims mode the board counts the domains of
one entry as one origin. The method covers the cases no table can (B-379, B-380).

## Deliverables

- `irr_common/factcheck_rules.py`: an accessor for the domains of every entry that has two or more.
- `irr_common/board_rules_claims.py`: the merge; report wording in `irr_common/report_text.py` and
  `irr_common/report_claims.py` where "near-identical texts or a recorded merge" would be untrue.
- `references/claims-method.md`: section 2 of the ADR; `docs/EVIDENCE-RULES.md` 11.5 and a new invariant.
- `tests/test_board_claims.py` (or a new `tests/test_board_claims_publishers.py`), `tests/test_report_claims.py`,
  `tests/test_claims_procedure.py`; the evidence-auditor's attacks.

## Interface

`factcheck_rules.publisher_domains() -> tuple[tuple[str, tuple[str, ...]], ...]`: (publisher name, its domains sorted),
only entries with two or more domains, sorted by name. An entry given as a host on a shared domain
(`poligrafo.sapo.pt`) is left out: `domain_origin` of the host names the shared domain, not the publisher.

**The merge.** Where the board's canonical origins are built, after the declared and the text merges, and before
anything counts:

- for each entry, the origins `domain:<d>` of its domains that are **present** on the board (an item's origin, an
  origin in a merge, the input's origin or the origin of its URL) become one group when two or more are present;
- the same for the supporting and the contradicting map, so `verdict`, `rank`, `show` and `report.py` agree;
- the group's canonical origin follows the existing rule for merged origins;
- it is derived on every read, never written to `board.json`, and media-mode boards never reach it.

Consequences, each already a rule: weights count once per group; an item of one domain does not support a text from
another domain of the entry, and adds no weight then; an entry one of whose origins is merged with a listed influence
network follows 11.5 for merged origins.

**Notes.** `verdict` and the report say why the two are one: `<publisher> publishes both <a> and <b>`, in the forms the
existing notes have. An item that is both of a listed network and of the input's own origin gets **one** `not counted:`
note, the network's (B-364, second part).

**Method.** Step 5 ("One record, many pages") gains: sites of one organisation are one source (the board knows this
only for listed fact-checkers); pages that rest on one denial or statement are one source, also when each quotes it at
length and neither is listed. Step 6: the further pages get strength 1.

## Acceptance criteria

1. Two supporting `SOURCE_QUOTED` items from `ap.org` and `apnews.com`: `UNVERIFIED`; the same with `reuters.com` and
   `apnews.com`: `SUPPORTED`. The same pair against a claim, from pages without a rating: `UNVERIFIED` and
   `CONTRADICTED`.
2. A claim supported by both AP domains and one other origin is decided as with one AP domain, with the same score and
   confidence.
3. A text with `--url` on `reuters.com` is not supported by an item from `reutersagency.com`: the item adds no weight and
   has the note of the input's own origin. A contradicting item from there still counts.
4. One `FACTCHECK_RATED` item of a false class still decides `CONTRADICTED` alone.
5. A board with one domain of an entry gives byte-identical `verdict`, `rank`, `show` and report output before and after.
6. The same two items on a media-mode board stay two origins (a test pins it).
7. `poligrafo.sapo.pt` and another page of `sapo.pt` are not joined by this rule.
8. The report names the publisher as the reason, never near-identical texts or a recorded merge.
9. An item of both kinds in "Notes" has one `not counted:` note.
10. A property test: over random boards of listed and unlisted domains, the merge never raises the number of gate origins
    of a claim.
11. The method holds the two rules of ADR-0038 section 2, each in its step (a test).
12. The evidence-auditor finds no way to a verdict 11.5 forbids; `bash scripts/dev/verify.sh` passes.

## Out of scope

Media mode; new entries in `factcheckers.json`; joining domains of other organisations in code; comparing quoted
passages.

## Decisions

- The rule holds for a claim and against it, although two denials on one publisher's domains then weigh as one and the
  other side can reach a verdict more easily (decided by the maintainer on 2026-12-24, after the review found that the
  ADR's context said otherwise). ADR-0038 section 1 and EVIDENCE-RULES 11.5 state the cost.
- A new note form, `one source: <publisher> publishes both <a> and <b>, so E<n>, E<m> count as one origin`, written only
  where the rule joins origins, so other boards read as before. It names items on two domains, on one side of one claim.
- `board_textmatch` leaves the pages of every domain of an entry out of the contradicting clusters when a merge joins one
  of them to a listed site (`with_all_publishers`). Without it an unlisted outlet's denial was dropped as a network item
  through its shared wording with the publisher's other domain (found by the reviewer and the evidence-auditor).
- An item both of a listed network and of the input's own origin has the network's note alone;
  `tests/test_board_claims_networks.py` pinned both notes and was changed to the spec.
- In `report.json`, a network row has a `publisher` only when one is part of the reason, so other reports keep their bytes.

## Outcome

Pages on two domains of one entry of `data/factcheckers.json` are one origin in claims mode, for and against a claim and
for the input's own origin (`publisher_domains`, `_with_publisher_merges`; invariant I31). The verdict and the report name
the publisher. The method tells the agent to count sites of one organisation, and pages resting on one statement, as one
source. Media mode and stored boards are unchanged. The evidence-auditor's 33 attacks are in
`tests/adversarial/test_board_m10_01_attacks.py`.

## Follow-ups

Each by the milestone close (M10-99), to place or drop:

- In a long chain of merges the report's reason can name a publisher that is joined to the group but does not link the
  item to the listed site or the input: true, not relevant.
- `docs/LIMITATIONS.md` does not say that sites of one organisation other than a listed fact-checker, and pages resting on
  one statement, are the agent's to sort (ADR-0038 section 2).
- A redirect of a listed site to an outlet's domain, once declared as a merge, takes the outlet's weight, denials included
  (an older rule, 11.5; it now reaches the publisher's other domain).
