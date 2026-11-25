# M6-15: Board and report input checks; answer and verdict wording

- Status: ready
- Tags: none (includes ADR-0030 section 8, R-8: a maintainer-role session may merge when EVIDENCE-RULES equals the
  approved wording, `docs/dev/WORKFLOW.md`)
- Depends on: M6-11
- Read first: M6-11 (G6, G9, G12, G19, G20, G23, G26 command, G30, B-226; round 1 and round 2 decisions);
  `scripts/board.py`, `scripts/irr_common/board_evidence.py`, `board_store.py`, `outputs.py`;
  `scripts/report.py`, `scripts/irr_common/report_text.py`, `report_render.py`, `report_build.py`; `SKILL.md`
  ("The one question", "Answer")

## Goal

Make the board and report refuse wrong input clearly, let an agent withdraw a wrong item instead of restarting the
run, and make the answer and the UNVERIFIED wording say what the run found (M6-05: answers of 13-16 lines,
"Verdict: No verdict ... Confidence: none" read as "found nothing", "no API keys" said with the Fact Check key set,
two restarts in keyed R8).

## Deliverables

- **G19** `board.py evidence add --family`: only the known families are accepted (exit 2 naming them).
- **G30** a wrong subcommand or a script name given as a subcommand (`board.py intake.py`) is refused with a hint
  naming the script meant.
- **G20** `report.py` refusing a draft (exit 1) names the phrase, its line and the rule on stderr.
- **G9** an agent heading is prefixed "(the agent's heading)" only when it equals a board heading exactly.
- **G26** `board.py evidence withdraw --run <run> --id <E> --why <text>`: the item stays in `board.json` and the
  ledger marked `withdrawn` with the reason and time; it adds no score, satisfies no gate, is no origin and no corroboration; its tags still count in the conflict
  check and its timeline still withholds `AUTHENTIC` (R-8); the report lists it
  under "Withdrawn"; a withdrawn item cannot be withdrawn again or cited by `--supersedes`.
- **R-8 (ADR-0030 section 8)** EVIDENCE-RULES section 3 gets the approved paragraph "Withdrawn items" word for word
  (ADR-0030, "Approved wording"); a withdrawn item's tags still count in the conflict check and a timeline it cites
  still withholds `AUTHENTIC`; ADR-0011 gets an "amended by ADR-0030 section 8" note; the `evidence-auditor` subagent
  tries to reach a forbidden verdict by withdrawing.
- **B-226** `board.py init` records the run's settings in the output ledger (or an init record); `report.py` refuses
  a mismatch with `board.json` (exit 1); the strict xfail
  `test_a_hand_edited_report_setting_in_board_json_changes_the_mode` becomes a passing test.
- **G12** `report_text.py`: the UNVERIFIED sentence "Not decided: ..."; when the verdict carries an `open:` note
  that a claim or hypothesis reaches the threshold without its gate, the sentence states the direction from that
  note ("Not decided: the evidence points against the claimed time (likelihood ratio 1/<n>), but it does not meet
  the rules for a verdict (UNVERIFIED). Missing: <the note's missing gate, one line>."); otherwise "Not decided: the
  evidence found does not meet the rules for any verdict yet (UNVERIFIED). This is no finding that the media is
  real or fake." Report header for UNVERIFIED: `**Verdict: UNVERIFIED** (not decided).` (the word "confidence"
  only for decided verdicts). `NOT_MEANING` adjusted.
- **G6** `report.py` also writes `report/answer.md` (in the ledger like the other report outputs): the verdict
  sentence; "Deciding evidence" (at most 3 lines from the cited items that decide, else the strongest); "Missing"
  (at most 2 lines from the `missing:`/`open:` notes); "Earliest copy" or "none found"; "Files" (image, report,
  run); the skip notice when reverse search did not run. Board facts only, no advice.
  `SKILL.md` "Answer": relay `report/answer.md` in the person's language; keep the verdict word as printed; reword
  lines but add no evidence and no other verdict; at most one line "Outside this check: ..." that never contradicts
  the verdict.
- **G23** `SKILL.md` "The one question": always add "I will also search the web for fact-checks by text; no picture
  is sent.", with "and Google's fact-check database" after "the web" when `IRR_FACTCHECK_API_KEY` is set (M6-17 uses
  the same clause); without reverse-search keys say "no reverse-search API key is set", never "no API keys".

## Interface

- `board.py evidence withdraw --run DIR --id E<n> --why TEXT` (exit 0; 2 for an unknown or already withdrawn ID,
  an empty reason); `board.json` items gain `withdrawn: {at, why}`; the ledger gets a `withdraw` line; `board.py show`
  and the report mark withdrawn items.
- `report/answer.md` (Markdown, in the ledger, written by `report.py` with `report.json`):
  `<verdict sentence>` / `Deciding evidence:` up to 3 `- E<n>: <one line>` / `Missing:` up to 2 lines /
  `Earliest copy: <id, date, domain> | none found` / `Files: report/evidence.jpg, report/report.md, run <path>` /
  the skip notice when given.

## Acceptance criteria

1. (R7) `--family` outside the list, `board.py intake.py`, `board.py intake --help`: exit 2 with the hint (tests).
2. (R4, R7, R9, keyed R2/R4/R5) A refused draft: stderr names phrase, line and rule (test per refusal rule).
3. (keyed R5, R8) Withdraw: a withdrawn item adds no score, satisfies no gate, is no origin and no corroboration;
   its tags still count in the conflict check and its timeline still withholds `AUTHENTIC` (R-8); report lists it; ledger records it; double
   withdraw and unknown ID refused (tests). A board with a withdrawn item re-verifies to the same verdict.
4. B-226: the strict xfail passes; a hand-edited `report` setting makes `report.py` exit 1.
5. G12: the R3-shaped board (C1 score <= -T, no gate) gives the "points against" sentence; the R6 shape
   (`H:manipulated` ratio 300, no edit tag) "points to an edit"; an empty board the plain sentence; the header has no
   "confidence: none".
6. (all M6-05 answers: 13-16 lines) G6: `answer.md` for each verdict kind (fixtures), at most 3 + 2 bullet lines, no line that is not from the board;
   the skip notice when `--search-skipped` is given.
7. (keyed R2) `SKILL.md` texts (G6, G23) as decided; the repository contract tests pass.
8. EVIDENCE-RULES equals the approved R-8 wording; the `evidence-auditor` run reports no forbidden verdict.

## Out of scope

The search procedure (M6-17); the evidence image (M6-16).

## Decisions

## Outcome

## Follow-ups
