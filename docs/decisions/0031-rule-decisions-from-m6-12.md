# 0031. Rule decisions from the M6-12 re-validation

- Status: accepted
- Approved: maintainer, 2026-11-28 (M6-12, after tiers A and B, with the use cases below, the options and a
  recommendation). Section 1 is the recommended option; its scope after a skill update (the broad option with the
  re-run instruction, over the narrow option and the broad option without it) was confirmed by the maintainer the
  same day, after the use cases of a stricter clamp, a gate that reads more, a changed table and a changed
  algorithm. For section 2 the maintainer chose the broader option, the
  same article slug, over the recommended label-to-path equivalence. The maintainer approves decisions, not words:
  Claude writes the EVIDENCE-RULES wording in the implementing task (`docs/dev/WORKFLOW.md`, "Merge policy").
- Date: 2026-11-28
- Task: M6-12; implemented by M6-25 (section 1) and M6-27 (section 2)
- Amends: ADR-0030 section 8 and ADR-0013 section 8 (section 1), ADR-0030 section 11 (3) (section 2); EVIDENCE-RULES
  section 3 ("Withdrawn items"), section 7 (the `FACTCHECK_MATCH`, `FACTCHECK_AI` and `FACTCHECK_EDIT` rows), section
  9 ("One skill version per run", the remedies of `check`'s violation list, I25)

## Context

M6-12 re-measured the 16 M6-05 runs offline on the fixed build (tier A) and ran four live sessions (tier B). No
verdict was wrong. Two findings were rule questions:

- **F1, a withdrawn item still blocks `verdict`.** In five tier-A copies, an M6-05 item that a later rule made
  invalid was withdrawn and added again, as the `STRENGTH_UNCLAMPED` hint and ADR-0030 section 12's consequences
  say. `check` still reported the withdrawn item's own violations, so `verdict` refused for good:
  - `STRENGTH_UNCLAMPED`: keyless R2, keyless R3, keyed R3;
  - `GATES_CHANGED`: both R8 runs.

  `board_check.check_board` runs every item check on withdrawn items too. A board that spans a rule change or a
  skill update cannot recover.
- **F3, a review reached under another host spelling.** In keyless R5 the agent fetched Lead Stories' review at
  `hoax-alert.leadstories.com/2026/02/<slug>.html`, while the review's own `url` names
  `leadstories.com/hoax-alert/2026/02/<slug>.html`. The page's identical copy of the subject therefore got no
  `FACTCHECK_AI`: ADR-0030 section 11 (3) keeps the host exact. That is a stated cost of the section. Keyed R5 in
  tier B reached the same review under `leadstories.com` and got `FACTCHECK_AI`, so whether the gate holds depended
  on which address a search engine returned.

## Decision

1. **A withdrawn item is checked only for its file** (F1). On a withdrawn item, `board.py check` raises only the
   violations that make its recomputed tags untrustworthy. These still matter, because its tags count in the
   conflict check (ADR-0030 section 8):
   - the cited file missing, outside the run or changed;
   - the cited schema changed;
   - a board output cited;
   - the pointer unresolved;
   - a `computed` item's record that no longer traces to the subject (`OUTPUT_UNTRACED`) or is no output envelope
     (`COMPUTED_NOT_OUTPUT`): such a record yields no tags (B-093). Added by the maintainer on 2026-11-28, after
     the M6-25 audit: an upstream script re-run onto the path of the record's input emptied a withdrawn item's
     conflict tags without a violation.

   It raises none of the violations about how the item would count, because a withdrawn item counts for nothing:
   - its strength (the caps, the floor, `STRENGTH_UNCLAMPED`);
   - its stored gate tags (`GATES_CHANGED`: the conflict check reads the tags recomputed from the verified bytes,
     never the stored ones), except when the recomputed tags lack a stored tag. Then `GATES_CHANGED` stays: a lost
     tag could hide a conflict, for example when an upstream script re-run onto its input's path leaves an
     `inferred` item's record untraced, with no tags (decided by the maintainer on 2026-11-28, after the M6-25
     re-audit). Tags that are only gained, as in R8, still recover by withdrawing and adding again;
   - its origin;
   - the citation, detector, quote and item rules, and a family the cited schema does not declare.

   Since its stored origin is no longer compared, the `NEAR_LIMIT_HOLD` of a withdrawn item withholds the origin
   the rules derive for it (its stored one where the agent chooses it). When none can be derived, no item counts
   among the two origins of `AI_GENERATED`'s corroboration. This only lowers or keeps a verdict (confirmed by the
   maintainer on 2026-11-28, after the M6-25 review).

   Board-level checks (an unknown target, a family split, merges) and every warning are unchanged.

   The remedy for a counting violation of an active item, `GATES_CHANGED` after a skill update included, is then
   either a new run or withdrawing the item and adding it again. The new item stores the tags that the installed
   version computes. No command re-tags an existing item: the withdrawn item keeps its stored tags, and ADR-0013
   section 8's "a run uses one version" now holds for each active item, not for the whole board. A record made
   with other tables than the installed ones still yields no tags for the new item (ADR-0013 section 8).

   **The re-run instruction.** Before adding an item again after `GATES_CHANGED`, the agent runs the script whose
   output the item cites again, onto a new path, and the new item cites that record. Its tags then come from the
   installed version's scripts and gate code together, without repeating the searches or the upload. This is an
   instruction to the agent (the `GATES_CHANGED` hint and `references/evidence-for-agents.md`), not a check: an
   output record does not name the skill build that wrote it (every envelope carries `tool_version` 0.0.1).
2. **A review's own URL names its page by the same article slug** (F3). ADR-0030 section 11 (3) says a page lends
   its review's rating to a body picture only when the review's own `url` is the page's final URL. The two now also
   count as the same page when all three hold:
   - both hosts fall under the same fact-checker table entry (`factcheck_rules.publisher_for`);
   - the query is exact;
   - the last non-empty path segment of both URLs, after `tie_url`, is the same article slug.

   A generic last segment never counts as a slug. A versioned data table names these (`index.html`, `amp`, ...),
   with its sha256 in the match record's `tools` as for the other tables. A minimum slug length, which M6-27 sets
   with its tests and records in EVIDENCE-RULES, can only narrow the rule. The slug path applies only to a match
   record whose sha256 of that table equals the installed one. A record without it, or with another one, keeps
   today's exact comparison: it loses only the slug path, so a stale record never reaches a tag more easily.
   Everything else in section 11 (3) is unchanged:
   - a review of another article lends its rating only to the pictures it names or to the page's lead pictures;
   - the rating-class and denial rules apply as before.

## Consequences

- With section 1, withdraw and add again is the working recovery for a board that spans a rule change or a skill
  update. A withdrawn item still never hides a conflict or an earlier copy, because its tags are recomputed from
  verified bytes. The five projected tier-A verdicts become direct ones (M6-28 re-checks them).
- With section 2, keyless R5's review copy gets `FACTCHECK_AI` whichever host spelling the engine returned.
- Stated cost of section 2: two different articles of one fact-checker with the same slug under different paths
  (for example `/2025/<slug>` and `/2026/<slug>`) count as one page. Then the review of one lends its rating to
  the other page's body picture. This is limited to a listed fact-checker, a non-generic slug, one rating class or a
  single review on the page, and a match row of a `NEAR_DUP` class not near a limit. For a fact-checker listed by
  its whole registrable domain, `publisher_for` takes every host of that domain, so the cost covers any article
  of the domain with the same slug, not only its reviews.
- Stated cost of section 1: a re-added item can carry tags that the installed gate code computes from a record an
  older script wrote, when the agent skips the re-run instruction. For R8 this is correct (the signature time was in
  the older intake record). It goes wrong only if the newer gate code reads a field the older script wrote
  differently, which usually yields no tag or a predicate error (the safe side), but not always. A new run removes
  this cost, at the price of the searches and the upload again.
- Not changed, and not caused by section 1: a script whose algorithm changed while the tags of its old record did
  not (for example, an alignment that would now give `crop` for an `edited` row) goes unnoticed, with or without
  withdraw. "One skill version per run" stays an instruction there. Enforcing it would need a skill-content hash
  in every output record (idea I-025).
- Not decided here, and kept as backlog or ideas:
  - F2 and F4, renditions of a video that the matcher does not align (B-254, M7-01's benchmark);
  - F4's review site that refuses automated fetches (I-024).

## Alternatives considered

- Section 1, dropping only `STRENGTH_UNCLAMPED` and `GATES_CHANGED` on a withdrawn item: it fixes the five tier-A
  boards, but a withdrawn item would still block `verdict` on the next counting rule that changes. Not chosen.
- Section 1, the narrow option (a withdrawn item still raises `GATES_CHANGED`, so a new run stays the only remedy
  after a gate or table change): it fixes clamp changes only (keyless R2, R3, keyed R3), not R8. Not chosen.
- Section 1, the broad option without the re-run instruction: re-added items would read older records with newer
  gate code more often. Not chosen.
- Section 1, a new run as the only remedy (no change): the M6-05 restarts that ADR-0030 section 8 was written to
  avoid would return for every rule change under a long run. Not chosen.
- Section 2, the label-to-path equivalence (`sub.domain/P` = `domain/sub/P`, the query exact): the narrowest
  option. It fixes the Lead Stories layout only. It was recommended, but the maintainer chose the slug.
- Section 2, a subdomain of the review's host with the path exact (offered in the second question): it would not
  fix keyless R5, because the path differs as well. Not chosen.
- Section 2, a procedure only (the agent also fetches the review's own URL; offered and recommended in the first
  question): no rule change, but it depends on the agent and on one more fetch per review. Not chosen by the
  maintainer.
- Section 2, the backlog (the cost stays as ADR-0030 section 11 states it; offered in the first question): not
  chosen by the maintainer.
