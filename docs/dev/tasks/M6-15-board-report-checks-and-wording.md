# M6-15: Board and report input checks; answer and verdict wording

- Status: done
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

- **Ledger records (B-226, G26).** `board.py init` writes `board/init.json` (`irr.board-init/1`:
  mode and settings) and `evidence withdraw` writes `board/withdraw-E<n>.json`
  (`irr.board-withdraw/1`: ID, `{at, why}`, the saved revision), both through
  `RunDir.write_output`, so each is a ledger line. Both schemas join `BOARD_SCHEMA_PREFIXES`
  (never evidence), and `check_replace` refuses any other schema under `board/`.
- **report.py fails closed on the records.** A run without a recorded `board/init.json` (one
  made before M6-15, or a removed ledger line) is exit 1, as is a settings mismatch. It also
  compares every withdrawal on the board with its record and the reverse, so a hand edit that
  un-withdraws an item, changes the reason or withdraws by hand is exit 1. `board.py
  check`/`verdict` do not compare them: that would be a new violation code, a rule change
  (follow-up).
- **What reads every item, withdrawn ones too.** The conflict check (R-8), the cited timelines'
  copies (R-8, computed by `check` from every item), and, beyond the R-8 text, the
  `NEAR_LIMIT_HOLD` origin removal of 8.1 step 2, a shown `C2PA_AI_EDIT` (ADR-0028 Q3 (b) 3) and
  a predicate error on a withdrawn item. All of these only withhold or lower a verdict, as R-8's
  "withdrawing never hides a conflict or an earlier copy" intends. A withdrawn contradicting item
  lowers nothing (it adds no score in either direction). `CLAIM_UNTESTED` and `WEAK_ONLY` read
  the items that are not withdrawn.
- **"Superseded".** The board has no `--supersedes` option, so "cannot be superseded" holds by
  construction; a withdrawal is final, and a corrected item is a new `evidence add`.
- **G19.** Known families are those a production schema declares (computed and detector) plus
  `ai-detector:<name>`; an item citing a test schema (`irr.test/<n>`) takes any family, as
  `declared_families` does. The check runs in the CLI after `add_evidence`'s own refusals, so
  the refusal for a computed item's undeclared family stays the more specific one. `exif` and
  `wayback`, which the old help text named, are refused now.
- **G30.** `board.py` checks the command words before argparse: a word that names a skill script
  (`intake.py`, `intake`) is exit 2 with `uv run ${CLAUDE_SKILL_DIR}/scripts/<name>.py`; other
  unknown commands and subcommands get the closest command (difflib).
- **G12.** The direction comes from the verdict's `open:` notes only: a hypothesis note "reaches
  the threshold", or a claim note whose `CONTRADICTED needs` (or `SUPPORTED needs`) names no
  score condition. Several notes: the one with the largest |score|. The ratio is read from the
  verdict's scores (`1/1280`, `300`). The board's notes are unchanged. Header
  `**Verdict: UNVERIFIED** (not decided).` in section 1 and in the agent header; `report.py`'s
  summary prints `verdict: UNVERIFIED (not decided)` instead of a confidence. NOT_MEANING for
  UNVERIFIED: "UNVERIFIED does not mean that nothing was found: ...".
- **G6.** `answer.md` starts with the verdict mark and the sentence. Under `UNVERIFIED` the
  evidence lines are headed "Strongest evidence (it decides nothing):" instead of "Deciding
  evidence:", so no line calls an item deciding when nothing decided. The `missing:`/`open:`
  prefixes are dropped, lines are cut at 300 characters, and paths are code spans. Another
  `--out` writes `<stem>-answer.md`; the stem `answer` is reserved. The sha256 is in the record's
  params, as `report.md`'s is.
- **G9.** An exact clash means that the heading text equals a heading `render` writes, with its
  number ("6. Evidence", "From the board and the cited files", "Withdrawn"), case-sensitive; an
  escaped `6\.` counts. "Verdict" or "Evidence" alone stays as written.
- **G20.** Each refused phrase is reported with the first line of the draft (or note) that shows
  it when checked alone, else "across lines", and the rule in words.
- **Fixtures.** The golden reports were regenerated (only the UNVERIFIED sentence and the line
  saying what it does not mean changed). The `e2e-0003` checkpoint has the new sentence. The
  cases' recorded `answer.md` files stay as recorded (M6-04 agent answers). The placement tests
  of the M6-04 answer wording now hold the G6 and G23 wording.

## Outcome

All deliverables implemented: `board.py evidence withdraw` (R-8 word for word in EVIDENCE-RULES
section 3, ADR-0011 amended), the `board/init.json` and `board/withdraw-E<n>.json` ledger
records with `report.py`'s checks (B-226; the strict xfail is a passing test), `--family` and
command hints, wording findings with line and rule, exact heading clashes, "Not decided"
sentences and headers, `report/answer.md`, and the SKILL.md "Answer" and one-question texts.
Tests: `tests/test_board_withdraw.py`, `tests/test_report_m6_15.py`.

AC8: the `evidence-auditor` found no withdrawal sequence that reaches a forbidden verdict (12
attempts held: both sides of a conflict withdrawn, a withdrawn capture against an uncited AI
tag, a withdrawn predicate error, a withdrawn changed file, a withdrawn second origin, merged
origins, a withdrawn `NEAR_LIMIT_HOLD`, shuffled order, re-verification, a forged hand
withdrawal, re-running init). Two attacks succeeded and were fixed: a withdrawal replaced by
un-withdrawing by hand and withdrawing again (the CLI now refuses an ID the ledger records,
and `report.py` refuses a withdraw path recorded twice), and the report's sentence for a
withdrawn item's tags ("conflict check only"). Its tests are in
`tests/adversarial/test_board_m6_15_attacks.py`. The reviewer's non-blocking findings were
fixed except those listed below. `report.py` refuses a board that changed between its two
reads.

## Follow-ups

- `board.py check` and `verdict` do not compare withdrawals with their ledger records; only
  `report.py` does (exit 1). A check violation for it would change EVIDENCE-RULES section 9.
- `board.py verdict`'s summary still prints `confidence: none` for UNVERIFIED (the report and
  answer no longer do).
- `evidence.py` draws withdrawn items' panels without marking them and does not run
  `check_board_records` (M6-16).
- A withdraw record names the ID, time and reason, not the item's content: a hand edit that
  swaps a withdrawn and an active item's contents is not caught (hand edits of item contents
  are not caught anyway; outside B-226).
- A failure between `save_board` and the record's write leaves a withdrawn item without its
  record: the run fails closed (report exit 1) and needs a new run.
- M6-17: SKILL.md procedure "withdraw a wrong item instead of starting over" (G26 procedure part).
