# M7-14: The example of the English-only rating denials in LIMITATIONS

- Status: done
- Tags: none (planning tags stay in the private plan; a published task is untagged)
- Depends on: M7-13
- Read first: `docs/LIMITATIONS.md` ("Rating denials are read in English only"), `docs/DATA-SOURCES.md`
  ("Fact-check ratings"), `docs/decisions/0030-rule-decisions-from-m6-05.md` (section 11, stated costs),
  `docs/decisions/0033-benchmark-and-release.md` (section 6), `skills/is-it-really-real/data/factcheck-ratings.json`
  (`matching`, `denials`)

## Goal

`docs/LIMITATIONS.md` illustrates the limit "Rating denials are read in English only" with an English rating,
"falsely labelled as AI-generated". The denials are English, so they catch it: `classify_rating` gives
`ambiguous` (no tag), and the example shows the opposite of the limit it names. After this task the bullet uses
the French example ADR-0030 section 11 already gives, which the skill reads as an AI rating. The wording was
approved by the maintainer on 2026-12-10.

## Deliverables

One change in `docs/LIMITATIONS.md`, in the bullet "Rating denials are read in English only":

- before: `A non-English rating such as "falsely labelled as AI-generated" can be read as an AI rating`
- after: `A non-English rating such as "Faussement présenté comme généré par IA" (French for "falsely presented as
  AI-generated") can be read as an AI rating`

The rest of the bullet (its link to `DATA-SOURCES.md`, "Fact-check ratings") stays as it is; lines are rewrapped
to the file's width.

## Interface

None.

## Acceptance criteria

1. The bullet holds the French example and its English gloss as above, and no English example.
2. The example is read as an AI rating. Run from `skills/is-it-really-real/scripts`:
   `uv run --project ../../.. python -c "from irr_common.factcheck_rules import classify_rating as c; print(c('Faussement présenté comme généré par IA'))"`
   prints `ai_generated`. The PR body shows the command and its output.
3. The bullet keeps its link (`tests/test_readme.py`, the `LIMITATIONS` map, passes unchanged), and the full
   verify passes.

## Out of scope

- Any file outside `docs/`. After M7-06 ADR 0033 section 6 allows only `docs/` changes until the release, so
  this task adds no test: criterion 2 is checked by the command in the PR body.
- Adding denials in other languages to the ratings table (a rule change).

## Decisions

- Lines rewrapped at the file's width counted in characters (96 and 99), not bytes; the accented
  letters make a byte count look longer.

## Outcome

- `docs/LIMITATIONS.md`, bullet "Rating denials are read in English only": the English example is
  replaced by "Faussement présenté comme généré par IA" with its English gloss; the link is unchanged.
- Checked: `classify_rating` gives `ai_generated` for the French example and `ambiguous` for the old
  English one (command and output in the PR body). No test added (out of scope, ADR-0033 section 6).

## Follow-ups

- After the release (ADR-0033 section 6 allows only `docs/` changes until then): add "Rating
  denials" to the `LIMITATIONS` map in `tests/test_readme.py`, so a test names this bullet's link.
