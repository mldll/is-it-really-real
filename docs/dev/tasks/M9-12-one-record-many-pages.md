# M9-12: The claims method: pages that pass on one record, and a `$` in a command

- Status: done
- Tags: none
- Depends on: M9-09, M9-10
- Read first: `skills/is-it-really-real/references/claims-method.md` (whole),
  `skills/is-it-really-real/SKILL.md` ("Procedure for a text"), `docs/decisions/0036-claims-mode.md` section 4,
  `docs/LIMITATIONS.md` (the claims-mode bullets), `tests/test_claims_procedure.py`, M9-09's Decisions (D4, D6)

## Goal

Two agents that find the same pages for the same claim record them the same way, and what an agent types reaches the
scripts unchanged. The claims pilot (M9-11) showed two gaps in the documents:

1. **One record, many pages.** When a statistics office or a regulator publishes a figure, news sites, trade sites and
   law firms write about it in their own words. `textmatch.py` cannot join such pages, so the agent decides whether
   they are second sources. In the pilot some runs counted two of them as two origins (`SUPPORTED`) and others, with
   the same kind of pages, did not (`UNVERIFIED`). The method says "Count copies ... is one source", but gives no test
   for a page that is worded afresh, and none for a page that does not name its source.
2. **A `$` in a double-quoted argument.** The shell replaces `$` and what follows. `--text "The fine was $85 million"`
   arrives as "The fine was 5 million" in bash and as "The fine was  million" in PowerShell. `--quote` and `--span` are
   compared with the page and the text, so a changed one is refused; `--text`, `--why` and `--verdict-sentence` are
   not, so a wrong figure can reach the report unnoticed. Three calls of the pilot were refused by the agent's
   permission check for this reason.

The board, the gates and the thresholds do not change.

## Deliverables

- `references/claims-method.md`: the changes under Interface.
- `SKILL.md`: one sentence for each gap: the `$` rule where it says how to run the scripts (it holds for a media run
  too), the source rule in "Procedure for a text". Still under 500 lines.
- `tests/test_claims_procedure.py`, `tests/test_skill_docs.py`: the acceptance criteria.

## Interface

Wording may be tightened; the rules may not change.

**Step 5, in place of its last paragraph: "One record, many pages".** For each page ask: how does it know?

| A source of its own | Passes on a record |
|---|---|
| its reporter was there, or asked the office or the person and prints the answer | it gives what an office, a company or an agency released ("according to", "figures from") |
| it holds a record of its own: its own measurement, its own part in the event | it sums up or analyses a release, a ruling or another outlet's report |
| | it states, without naming a source, a figure that only one office can have |

- Pages that pass on one record are one source with it, however each is worded, for a claim and against it.
- Cite the record itself, at its strength. Give a page that passes it on strength 1: it stays visible in the report
  and counts for no gate.
- When the record cannot be fetched, cite one page that passes it on, at 2-3.
- A claim about the release itself (that it was published, and when) is different: a page that reports on the release
  saw it, and counts.
- Do not reword a figure as "the office said ..." to get past this. Step 2 decides the claim, before the search.

**Step 4, "Stop":** for a figure that only one office produces, stop once you have its record and have searched for the
other side. There is no second source to find.

**Step 6, strengths:** the row for 1 also names a page that only passes on a record. **"What not to do", "Count
copies":** points to step 5.

**Open mode (D1).** Today the usual cases for differing from the rules name "a primary source that is the only
source"; the next sentence forbids "support from the text's own site". For an office's own release both apply. Add the
exception: when the text's own site is the office that makes the figure or took the decision, its record shows what
the office measured or decided, and the agent may rely on it, at confidence `medium` at most, and says in the answer
that no independent source exists. For every other text the ban stays.

**Before step 1, "Running the commands":**

- No `$`, backtick or double quote inside a double-quoted argument.
- In `--text`, `--why`, `--query` and `--verdict-sentence` write the currency in words: "85 million US dollars".
- In `--span` and `--quote`, which must match the source, choose words that start after the `$` or stop before it.
- Single quotes keep a `$`, but end at an apostrophe. A file (`--text <draft.md>`, the text itself) is not affected.

## Acceptance criteria

1. The method holds the rules above, each in its section (extend `test_the_method_holds_what_the_spec_places`).
2. The strengths have the effect the text says, on the board, with the Riverton fixtures: (a) the record at 10 and two
   pages that pass it on at 1: the claim is `UNVERIFIED`; (b) two pages with reporting of their own at 5: `SUPPORTED`;
   (c) the same two cases against a claim: `UNVERIFIED` and `CONTRADICTED`.
3. In every command of `SKILL.md` and `claims-method.md`, no argument holds a `$` other than `${CLAUDE_SKILL_DIR}`, nor
   a backtick (a test).
4. A `--quote` that starts right after a `$` on the page ("85 million" of "$85 million") is accepted, and so is such a
   `--span` (a test). If one is not, the method names what works instead.
5. "Open mode" and "What not to do" no longer contradict each other about an office's own release (D1).
6. A dry run by a fresh agent session on a recorded synthetic web, as in M9-09 D6, once `open` and once `strict`: the
   text is a statistics office's own release with a dollar amount; two pages pass it on, one without naming the
   office. Expected: the rules give `UNVERIFIED` in both, the open run's own verdict is `SUPPORTED` at `medium` at
   most, every figure in the report is the text's figure, and no command is refused. Notes go to Decisions.
7. `SKILL.md` is under 500 lines; `bash scripts/dev/verify.sh` passes.

## Out of scope

Code of the skill; a gate for a single primary source (ADR-0036, I-031); joining the domains of one organisation;
reading PDFs; running the pilot again; `docs/BENCHMARK.md` (the pilot measured the build before this change).

## Decisions

- **D1. The office's own release in an open run** (decided by the maintainer on 2026-12-23): the agent may rely on it,
  with the limits under "Open mode" above. Four open runs of the pilot did so, each at `medium`, and each said that no
  independent source exists. Rejected: forbidding it, which would leave a text quoted from an office's release
  `UNVERIFIED` in both modes whenever nobody else measured the figure.
- **D2.** The effect is accepted: after this change the rules leave more official figures `UNVERIFIED`, and do so in
  every run. `docs/LIMITATIONS.md` already says so ("One primary source is not enough"), so it needs no change.
- **D3. An office's record on the text's own site is cited in every run.** The first dry run found step 5 ("Cite the
  record itself") against "What not to do" (never the text's own site): the open run cited the office's table at 10,
  the strict one left it out. The method now says to cite it in both and to rely on it only in an open run.
- **D4. In a run without `--url` that record gets strength 1** (the review's blocking finding). The board knows the
  text's own site by `--url`, or when `textmatch.py` joins the page with the input, which it cannot for a text under
  40 words. Cited at 10 there, the text's own site would support itself, against ADR-0036 section 4. This is stricter
  than the Interface's wording; `test_the_record_on_the_texts_own_site_does_not_support_it` shows the case.
- **D5. Small additions:** "85 million dollars" when the text does not say whose dollars (an agent had written "US" into
  a claim); `--why-new` beside the listed arguments; the exception of D1 does not hold for "a site that only looks like"
  the office's; step 4 leaves out only pages that repeat the text's own words; the row for 2-3 asks for a source of its
  own; step 8 says that everyday and negated verdict words are refused ("not false" stopped a draft in a dry run).
- **D6. The dry runs (criterion 6), 2026-12-23.** Fresh agent sessions, given only the skill folder, a recorded
  synthetic web, a stub search tool and "Is this true?" with the link of the release: an invented statistics office's
  text ("spent $85 million on flood repairs"), its table, a newspaper that names the office, a trade magazine that does
  not, and an unrelated page. Three rounds, each once `open` and once `strict`, the text changed after rounds 1 and 2:

  | Round | Rules, both runs | Open run's own verdict | How the pages were recorded | Commands refused |
  |---|---|---|---|---|
  | 1 | `UNVERIFIED` | `SUPPORTED`, `medium` | table at 10 (open) or left out (strict); news pages at 1 | none (a fetch of a guessed address had no recording) |
  | 2 | `UNVERIFIED` | `SUPPORTED`, `medium` | table at 10, news pages at 1, in both | strict: one draft, for "does not mean that the figures are false" |
  | 3 | `UNVERIFIED` | `SUPPORTED`, `medium` | as in round 2 | open: one `evidence withdraw` with `--reason` in place of `--why` |

  No command failed over a `$`, and every figure in the reports is the text's or the table's. After round 3 only two
  passages changed, neither used in the runs' decisions: a sentence on fact-checks was removed (settled later, D7) and
  the step 8 addition was made exact. The fixture was not kept.
- **D7. A fact-checker's "true" review that rests only on the office's record is one source with it** (decided by the
  maintainer on 2026-12-23, after the merge): strength 1 beside the record. A review that rates a claim false is not
  part of the decision and still decides alone at 10 (EVIDENCE-RULES section 11).
- **D8. The same when the record is not cited** (decided by the maintainer on 2026-12-24): several "true" reviews that
  rest on one record are one source, so the record is fetched and cited. When it cannot be fetched, such a review, or
  one of several, is the one page cited in its place, and every other page that passes the record on gets 1. Its
  strength is that of any page in a record's place, 2-3 (step 5, unchanged).

## Outcome

- `references/claims-method.md`: "Running the commands" (a `$` in an argument), "One record, many pages" in step 5, the
  stop rule for a figure of one office, the strengths, the exception for an office's own release in an open run.
- `SKILL.md`: the shell rule where it says how to run the scripts, the source rule in "Procedure for a text" (382 lines).
- `tests/test_claims_procedure.py`, `tests/test_skill_docs.py`: criteria 1-5; the strengths and the `$` cases run on the
  board. No code of the skill, no rule, gate or threshold changed.

## Follow-ups

By M9's close:

- The notes of `board.py verdict` and the report ask for "two independent sources" also for a figure only one office
  produces, where the method says that there is no second one to find.
- The strict answer: `SKILL.md`, "Answer", says to relay `answer.md` and add no evidence, and for a text to link the
  sources, which `answer.md` does not hold; eight lines are few for four claims.
- Step 3 does not say what to record when no review is found (the agents used step 4's rule).
- `SKILL.md`, rule 9, sends a reader to `claims-method.md` for an open run's own read-only tools, which it does not
  cover; "read before step 1 (claims)" at `evidence-for-agents.md` reads as claims mode.
- `board.py skip add` takes `--reason`, `evidence withdraw` takes `--why`; the method shows no `withdraw` command.
