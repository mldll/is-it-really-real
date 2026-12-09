# M7-09: Rating labels met in the benchmark runs

- Status: done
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

- The labels are whole phrases ("nothing new", "predates it", "ai made it", "ai clip"), not their words: "Nothing",
  "New", "Predates", "AI", "Clip" alone and "AI clips" keep no class (tested), so no common word gains a class.
- The fixture rows are a Lead Stories page's lead picture (`leadstories.com` is a listed publisher) with placeholder
  URLs, in the shape the M7-06 runbook records (`resized` for 0001, `recompressed` for 0003). The AI labels get the
  same row test (`FACTCHECK_AI`); bench-dev-0009's real rows were `different`, so that run would still give no tag
  (also tested).
- A record written under the previous table (its `tools.factcheck_ratings_sha256`) still gives no tag: the gate is
  unchanged, so the M7-06 runs are not re-read; M7-11 re-runs them.
- The `evidence-auditor` found two holes the new patterns opened, and one that was there before.
  Tests: `tests/adversarial/test_board_m7_09_attacks.py`.
  - "AI made it up" (an invented caption) gave `FACTCHECK_AI` and, from one review, an `AI_GENERATED` verdict.
  - "Unaltered: nothing new added" (an edit denied in other words) gave `FACTCHECK_MATCH`.
  - Already there before M7-09: the apostrophe-less negations "doesnt", "didnt", "arent", "werent" were missing
    from `ambiguous` ("AI-generated? Doesnt seem so" gave `FACTCHECK_AI`). They are added here because they belong
    in the same list.
- The first fix put "unaltered", "unedited" and "made it up" in `ambiguous`. The reviewer found that this is option
  (b), which ADR-0030 section 11 rejected: denial words in `ambiguous` take `FACTCHECK_MATCH` from false-context
  ratings ("Unedited video shared out of context", "False: he made it up").
- **The maintainer decided on 2026-12-09:** "made it up" goes into `denials`, a list read only for the AI and edit
  classes, and "unaltered" and "unedited" stay out. "Unaltered: nothing new added" becomes a stated cost (strict
  xfail). ADR-0030 section 11 (2) and its header record the amendment; `checked` records it in the table.
- Further stated costs, recorded in `checked`:
  - "nothing new" in the sense "no new findings" ("Unproven: nothing new") is `false_context` (strict xfail);
  - "ai made it" opens any clause, so "AI made it sharper" is `ai_generated`, as "AI-Doctored" is (tested in
    `test_what_the_m7_09_decision_keeps`);
  - denial words outside the closed English list ("wrongfully", "misidentified") still give `FACTCHECK_AI`, as
    they did for "AI-generated" before.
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

- The labels are whole phrases ("nothing new", "predates it", "ai made it", "ai clip"), not their words: "Nothing",
  "New", "Predates", "AI", "Clip" alone and "AI clips" keep no class (tested), so no common word gains a class.
- The fixture rows are a Lead Stories page's lead picture (`leadstories.com` is a listed publisher) with placeholder
  URLs, in the shape the M7-06 runbook records (`resized` for 0001, `recompressed` for 0003). The AI labels get the
  same row test (`FACTCHECK_AI`); bench-dev-0009's real rows were `different`, so that run would still give no tag
  (also tested).
- A record written under the previous table (its `tools.factcheck_ratings_sha256`) still gives no tag: the gate is
  unchanged, so the M7-06 runs are not re-read; M7-11 re-runs them.
- The `evidence-auditor` found that the new patterns opened two holes, and both are closed in the same table version (in
  `ambiguous`, recorded in `checked`):
  - "Unaltered: nothing new added" (an edit denied with "nothing new") gave `FACTCHECK_MATCH`; the authenticity
    words "unaltered" and "unedited" now win, as "real" and "genuine" do, so "Unaltered old photo" gives no tag either.
  - "AI made it up" (an invented caption) gave `FACTCHECK_AI` and an `AI_GENERATED` verdict; "made it up" now wins.

  It also found a hole that predates M7-09, closed here because it is the same list: the apostrophe-less negations
  "doesnt", "didnt", "arent", "werent" were missing ("AI-generated? Doesnt seem so" gave `FACTCHECK_AI`). Its
  tests are in `tests/adversarial/test_board_m7_09_attacks.py`.
- Stated costs, recorded in `checked` with a strict xfail: "nothing new" meaning "no new findings" ("Unproven:
  nothing new") is `false_context`; "ai made it" opens any clause ("AI made it sharper" is `ai_generated`, as
  "AI-Doctored" is). Denial words outside the closed English list ("wrongfully", "misidentified") still give
  `FACTCHECK_AI`, as they did for "AI-generated" before (ADR-0030 section 11).
- `docs/EVIDENCE-RULES.md` and `docs/DATA-SOURCES.md` list no rating labels by name: unchanged. `docs/BENCHMARK.md`'s
  misses paragraph notes that the two labels were added after the runs, the results staying as made.

## Outcome

`data/factcheck-ratings.json` version 4 adds "nothing new" and "predates it" (`false_context`) and "ai made it" and
"ai clip" (`ai_generated`). It also adds the negations doesnt, didnt, arent and werent to `ambiguous` and "made it
up" to `denials`, by the maintainer's decision recorded in ADR-0030 section 11 (2). Tests:
- `tests/test_factcheck_rules.py`: the labels, their negated and denied forms, and what the decision keeps;
- `tests/test_m7_09_rating_labels.py`: Lead Stories `irr.match/1` rows that give `FACTCHECK_MATCH` and `FACTCHECK_AI`;
- `tests/adversarial/test_board_m7_09_attacks.py`: the audit.

No code changed. Beyond the spec, `docs/BENCHMARK.md` notes the labels were added after the runs.

## Follow-ups

- For M7-11: the tier-A re-measure should now give bench-held-0001 and bench-held-0003 their `FACTCHECK_MATCH`.
  The runs must be made again: records written under table version 3 carry its hash, so they are not re-read.
- For the backlog at M7-99 (from the audit, not blocking):
  - other English denial words, "wrongfully", "misidentified", "in error", "debunked", give `FACTCHECK_AI` with
    an AI label;
  - "hardly" and "nobody" are not negations of the table;
  - a homoglyph inside a negation ("Nоt" with a Cyrillic о) is not read as one.
- The labels still unclassed, the "Falsch" rule question, and re-scoring the runs stay as the spec's "Out of scope"
  says.
