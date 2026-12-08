# M7-09: Rating labels met in the benchmark runs

- Status: ready
- Tags: none. ADR-0030 section 3 makes the ratings table classify the labels met on real review pages, as M6-18 did
  for the M6-05 labels (Wording R-3). The fix before the release was chosen by the maintainer on 2026-12-08.
- Depends on: M7-06 (results merged)
- Read first:
  - the M7-06 runbook: "Misses, by cause" and "Data for open items" (B-259, I-027, the unclassed labels);
  - `skills/is-it-really-real/data/factcheck-ratings.json` (`classes.<class>.<language>` patterns, `excluding`,
    `denials`, `checked`; `matching` describes how patterns match);
  - `skills/is-it-really-real/scripts/irr_common/gates/match.py` (the fact-check gates read the record's
    `tools.factcheck_ratings_sha256`);
  - `skills/is-it-really-real/scripts/irr_common/factcheck_rules.py` (`classify_rating`);
  - ADR-0030 section 3 and Wording R-3; ADR-0030 section 11 (denials);
  - `tests/test_factcheck_rules.py`.

## Goal

The Lead Stories rating labels that the M7-06 runs met get the class they state, so a matched review with one of
them gives its fact-check tag.

Use case: in bench-held-0001 and bench-held-0003 the review's own picture matched the subject (near-duplicate,
resized) and the page carried ClaimReview markup, rated "Nothing New" and "Predates It". Neither label is in the
table, so `FACTCHECK_MATCH` did not arise and both runs ended `UNVERIFIED` (misses). "AI Made It"
(bench-held-0006) and "AI Clip" (bench-dev-0009, B-259) are AI ratings the table also leaves unclassed.

## Deliverables

- `data/factcheck-ratings.json`:
  - `classes.false_context.en`: "nothing new", "predates it";
  - `classes.ai_generated.en`: "ai made it", "ai clip";
  - `version` raised by one; `checked` gains a dated line: the labels, where they were met (M7-06, the item IDs), and
    that the rest of the unclassed labels stay out (below).
- `tests/test_factcheck_rules.py`: each new label alone gives its class. Its negated or denied forms stay
  `ambiguous` ("Not AI Clip", "Wrongly called an AI clip"). "Nothing new here, it is real" stays `ambiguous` (an
  authenticity word wins, as the table's order says).
- A test that the two misses' rows would now carry the tag. Build an `irr.match/1` row with the recorded fields
  (class `resized` or `recompressed`, the page's ClaimReview with the label, and `tools.factcheck_ratings_sha256`
  of the new table), offline, from a fixture written in the documented format. Do not use the M7-06 runs (they stay
  on the maintainer's machine).
- The `evidence-auditor` subagent runs on the change (it touches what a gate reads, CLAUDE.md).
- `docs/EVIDENCE-RULES.md` and `docs/DATA-SOURCES.md`: only if they list the labels by name.

## Acceptance criteria

1. `classify_rating("Nothing New")` and `classify_rating("Predates It")` give `false_context`;
   `classify_rating("AI Made It")` and `classify_rating("AI Clip")` give `ai_generated`.
2. The denial and negation tests above hold; every existing rating test passes unchanged.
3. The fixture rows give `FACTCHECK_MATCH` (false context) and `FACTCHECK_AI` (AI) under the existing conditions.
4. `checked` names M7-06 and the four labels.

## Out of scope

- Labels whose class is unclear: "Misinformation" (Thai PBS), "SynthID" (made or edited with Google's AI: AI or
  altered?), "Yanlış" (Turkish; the table holds no Turkish), "Відеофейк". They go to the M7-06 follow-ups.
- A rating that rates a claim of fakery about a genuine picture ("Falsch" on "this photo is AI-made", M7-06
  bench-held-0012): a rule question, in the M7-06 follow-ups.
- Re-scoring the M7-06 runs: M7-11 does that (tier A).

## Decisions

## Outcome

## Follow-ups
