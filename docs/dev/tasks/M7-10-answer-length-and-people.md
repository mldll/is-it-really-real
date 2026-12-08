# M7-10: The answer keeps `answer.md`'s length and says nothing about a person

- Status: ready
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

The agent's final reply is the short relay `SKILL.md` asks for, and it never speaks about a person.

Use case (M7-06, 21 runs with Claude Code):
- `answer.md` holds at most three evidence lines and two missing lines. 17 of 21 replies carried more than those
  five lines (over all 21 replies: 2 to 14 bullets, median 7). `SKILL.md` says "reword its lines, but add no evidence", which the agents read as permission to
  add their own summary of the report.
- Three replies said something about a person:
  - an "Outside this check" line about a person's mention in other documents and other fact-checked images of
    that person (bench-held-0008);
  - the name of a local official whose hand is in the picture, taken from the review (bench-held-0012);
  - "The person is real, but the skin you see is not" (bench-held-0009).

## Deliverables

- `SKILL.md`, "Answer":
  - the reply holds `answer.md`'s lines, reworded in the person's language, and nothing more, besides the one
    optional "Outside this check" line. No added bullets, summary or explanation: the report is where the detail
    is, and the reply names its path;
  - the "Outside this check" line is about the media or its context, never about a person;
  - a person in the picture or the post is not named or described unless the claim names them, and then only as
    the claim does. Nothing about what a person did, said, or is (their honesty, their record, other pictures of
    them).

  Keep the section short: the body stays under 300 lines (`tests/test_skill_docs.py`); replace words rather than
  add lines.
- `answer.md`'s first line or footer (in `report_render.py`), if the wording helps: one short sentence telling the
  agent to relay these lines as they are. It must not be a line the person reads as part of the answer; if no such
  place exists, leave `answer.md` as it is.
- `references/media-method.md`, "Writing the report": one sentence that the person-related rule also holds in the
  agent's text of the report.
- `docs/dev/validation/README.md` (or the next runbook template): the step 6 answer check counts the reply's lines
  against `answer.md`.

## Acceptance criteria

1. `SKILL.md`, "Answer", states: the reply relays `answer.md`'s lines and adds nothing but the one optional
   "Outside this check" line; that line and the reply say nothing about a person; a person is named only as the
   claim names them. A test pins each of the three statements by its words.
2. `SKILL.md` stays within its length limit; every existing `SKILL.md` test passes.
3. If `answer.md` gains an instruction line, a test shows the person-facing lines unchanged and the instruction
   marked as such.

## Out of scope

- A script that checks the agent's reply: the reply never passes through a script.
- The report's own wording check (B-262).

## Decisions

## Outcome

## Follow-ups
