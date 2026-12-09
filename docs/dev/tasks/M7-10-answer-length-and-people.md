# M7-10: The answer: at most eight lines, and no statements about a person beyond the picture

- Status: done
- Tags: none (agent-facing wording; no rule changes)
- Depends on: M7-06 (results merged)
- Read first:
  - the M7-06 runbook, "Departures" (the answer rows) and step 6's answer checks;
  - `skills/is-it-really-real/SKILL.md`, "Answer", and the principles "Privacy" and "Describe media, not people";
  - `skills/is-it-really-real/scripts/irr_common/report_render.py` (`ANSWER_EVIDENCE_LINES`,
    `ANSWER_MISSING_LINES`, the answer text);
  - the tests that read `SKILL.md` (`tests/test_skill_docs.py`: the body stays under 300 lines; it is close to
    that limit now).

## Goal

The agent's final reply stays short, with the detail in the report. It adds no information about a private
person beyond what the claim or post contains, and no statements about any person beyond the picture.

Use case (M7-06, 21 runs with Claude Code):
- `answer.md` holds at most three evidence lines and two missing lines. 17 of 21 replies carried more than those
  five lines (over all 21 replies: 2 to 14 bullets, median 7). `SKILL.md` says "reword its lines, but add no
  evidence", which neither matches what agents do nor what the maintainer wants: a somewhat longer reply is fine,
  a copy of the report is not.
- One reply's "Outside this check" line went beyond the picture to the person shown: other fact-checked pictures of
  that person, and statements about the person from other sources (bench-held-0008).
  Sourced and harmless here, the same habit could repeat an accusation in another case. Two other replies were
  reviewed and are fine: one names a public official whose hand is in the picture, as the review names him
  (bench-held-0012); one says "The person is real, but the skin you see is not" about an altered news photo
  (bench-held-0009), which describes the picture.

## Deliverables

- `SKILL.md`, "Answer" (decided by the maintainer on 2026-12-08):
  - the reply is at most eight lines (a line is one bullet or sentence line; `answer.md`'s skip notice counts)
    besides the verdict line and the paths, built from `answer.md` and reworded
    in the person's language, plus the one optional "Outside this check" line. No other evidence than the board's,
    and the report is where the detail is;
  - no information about a private person (name, identity, account, other details) beyond what the claim or post
    already contains. A public figure may be named as the claim or the review names them; when it is unclear
    whether someone is a public figure, the private-person rule applies;
  - the "Outside this check" line is about the picture and its context, never about what a person did, their
    reputation or legal matters, even when a source says it.

  Keep the section short: the body stays under 300 lines (`tests/test_skill_docs.py`); replace words rather than
  add lines.
- `references/media-method.md`, "Writing the report": one sentence that the same two person rules hold in the
  agent's text of the report.
- `docs/dev/validation/README.md` (or the next runbook template): the step 6 answer check counts the reply's lines
  against the limit of eight.

## Acceptance criteria

1. `SKILL.md`, "Answer", states the eight-line limit (with the verdict line, the paths and the "Outside this check"
   line outside it), the private-person rule with the public-figure exception, and the topic limit of the
   "Outside this check" line. A test pins each of the three by its words.
2. "Reword its lines, but add no evidence" is gone from `SKILL.md`; the new text still says the reply adds no
   evidence beyond the board's. A test pins both.
3. `references/media-method.md` states that the two person rules hold in the agent's text of the report, and the
   validation README's step 6 answer check names the limit of eight lines; a test pins each by its words.
4. `SKILL.md` stays within its length limit (the new statements replace text); every existing `SKILL.md` test passes.

## Out of scope

- A script that checks the agent's reply: the reply never passes through a script.
- The length of `answer.md` itself (`ANSWER_EVIDENCE_LINES`, `ANSWER_MISSING_LINES`): unchanged.
- The report's own wording check (B-262).

## Decisions

- 2026-12-08, the maintainer: relax the length to "up to N lines" (N = 8, proposed in the task, accepted by the maintainer); for people,
  only private-person information and statements about a person beyond the picture are excluded (after reviewing
  the three M7-06 replies).
- `SKILL.md` length: the body was 297 lines (the test requires fewer than 300). The new Answer text is 9 lines where
  the old one was 6, so one line had to come from elsewhere:
  - hard rule 9 drops ", nothing else", which its "Only" already says, and fits on one line (its pinned words
    stay, `tests/test_search_procedure_m6_17.py`);
  - the body ends at 299.

  Reflowing the opening paragraph was tried and dropped, because it split the `uv run ${CLAUDE_SKILL_DIR}/...` code
  span across two lines.
- Two wordings in the Answer are shorter than the spec's, in the same sense:
  - "keep the skip notice, which counts" for "`answer.md`'s skip notice counts";
  - "anyone not clearly public is private" for "when it is unclear whether someone is a public figure, the
    private-person rule applies".
- The reviewer found that the first draft dropped two parts of the decision, and both are restored and pinned:
  - "even when a source says it", which bench-held-0008's sourced statements show is needed;
  - in the report sentence, the scope "beyond the picture", without which saying what a person does in the
    picture would read as banned.
- "Describe media, not people" stays in hard rule 7 and leaves the Answer, which now states the rule's two concrete
  forms.
- ADR-0027 section 6 said "at most five lines" for the reply. It gains an amendment with the maintainer's decision
  of 2026-12-08, and its header names it.
- The answer check of a live-agent validation is a bullet of the validation README's "End-to-end runs with a live
  agent". The next runbook (M7-11) copies it into its own step.

## Outcome

`SKILL.md`, "Answer", now limits the reply to eight lines besides the verdict line and the paths, plus the one
optional "Outside this check" line. That line is about the picture and its context only, even when a source says
more, and the reply adds nothing about a private person beyond the claim or post (a public figure only as the claim
or review names them). Hard rule 9 is one line shorter.

The same two person rules are one sentence in `references/media-method.md`, "Writing the report". The answer check
is a bullet in `docs/dev/validation/README.md`, and ADR-0027 section 6 records the amendment.

Tests: `tests/test_m7_10_answer.py`. No code changed; `answer.md` is unchanged.

## Follow-ups

- For the backlog at M7-99 (reviewer, non-blocking): the lines relayed from `answer.md` carry the agent's own
  `why.text`, which could name a private person, such as a photographer credited on a cited page. The Answer
  does not say whether relaying such a line counts as adding; decide whether the private-person rule also applies to
  the evidence text the agent records.
- For M7-11: copy the validation README's answer check (eight lines, the two person rules) into the runbook's answer
  step, which in M7-06 still said "at most five lines".
