# M6-17: Search procedure and run hygiene

- Status: done
- Tags: none
- Depends on: M6-11; M6-15 (the `evidence withdraw` command and the one-question clause)
- Read first: M6-11 (G2 option 2, G11/G14, G26 rule, G29, G31; I-010 note in IDEAS.md); `SKILL.md`,
  `references/search-strategy.md`, `references/media-method.md`; ADR-0019 (the window and its temporary profile)

## Goal

The search must not stop on copies that cannot decide (M6-05 R2, R6, R7), and Google's check should appear only when
it cannot be avoided (13 of 13 Lens searches in the `browsersearch.py` window showed it; none in the person's own
signed-in Chrome). Agents also need named steps for what they did anyway (an open text search for reviews) and
rules that keep one run per subject.

## Deliverables (skill text; scripts only where a step needs a flag)

- **The one question** stays one question, asked once after intake: (1) upload to reverse search, (2) at the screen
  for a possible Google check, (3) the agent's own browser in the person's browser and account; plus M6-15's text
  clause. The answers decide the providers; nothing is asked later. Answer (1) gates every reverse search, Lens in
  the person's own browser included; (3) alone allows no upload (privacy, `CLAUDE.md` rule 7).
- **Search order (G2, option 2):** APIs with keys; Bing (`browsersearch.py`); `match.py`; `firstseen.py`. Stop if
  the timeline holds a copy that can decide (a `NEAR_DUP` class not near a limit, archived or dated before the
  claimed time). Otherwise Google Lens: in the person's own browser when (3) is yes and the agent has a browser tool
  (results imported with `revsearch.py import --engine google-lens`); in the `browsersearch.py` window only when (3)
  is no and (2) is yes; skipped with the reason in the report when both are no. Then `match.py`, `firstseen.py`. If
  still nothing can decide and (3) is yes: the own browser's further views (Lens and Bing exact matches, a video's
  later keyframes as search inputs), then `match.py`, `firstseen.py` a last time.
- `firstseen.py` may run after each stage that added candidates (at most three times); the last record is cited.
  `references/media-method.md` and the "once" wording updated; `firstseen.py`'s help text too.
- **G11/G14** step 4 names a text-only web search for reviews of the claim (3-5 word queries in the claim's language
  and English, the agent's own web search tool), results imported with `revsearch.py import --engine manual`, pages
  untrusted; no upload consent needed (no picture is sent), announced in the one question.
- **G29** step 4 runs in every run, also when a review came through reverse search.
- **G31** use only the skill's scripts and the browser and web-search steps named in the skill.
- **G26** never start a second run for the same subject: retry a failed search in the same run; withdraw a wrong item
  (`board.py evidence withdraw`, M6-15) instead of starting over.
- `references/search-strategy.md` "The agent's own browser tool" rewritten for its new role (Lens first when allowed);
  ADR-0019 gets an amendment note that carries the decision itself: the order and stop test above, Lens in the
  person's own browser when allowed (no Google check there, against 13 of 13 in the window in M6-05), the window as the
  fallback, "amended by ADR-0030 section 9".

## Acceptance criteria

1. (R2, R6, R7) `SKILL.md` and the references state the order, the stop test and the three-question mapping exactly as above
   (repository contract tests for the step list and the question text).
2. `firstseen.py` run three times in one run: the last record is the one `check` treats as latest; no
   `PARTIAL_TIMELINE` when the last covers every fetch output (test).
3. (R2) A recorded dogfood-style fixture (synthetic) where Bing's only copy is `edited`: the documented procedure reaches
   Lens (a test of the procedure table in `search-strategy.md`, or of a helper that decides the next step from a
   timeline, if one is added).
4. The texts for G11/G14, G26, G29, G31 present; the reference index updated.

## Out of scope

Rule changes (M6-18 to M6-20); headless or profile changes of the window (ADR-0019 stays).

## Decisions

1. (Superseded in part by "Decisions after the merge", D2a and D2c: a page's date and the no-time-claim case.) **The stop test is code, not prose** (`CLAUDE.md` rule 2; acceptance criterion 3, "a helper
   that decides the next step from a timeline"). `firstseen.deciding_copies` and the summary line
   `copies that can decide: <n> (...)` / `none`: a near-duplicate class, not `near_threshold`,
   archived (`archived_at`) or dated by its page (`declared_published_at`) more than 24 hours
   (`EARLIER_COPY_MARGIN`, the gate's margin) before the start of one of the board's time
   claims. "Dated" follows G2's "archived or dated before the claimed time": a page date is no
   gate input, but it can back a `read` item, so it may stop the search. **With no time claim
   value** any archived or dated near-duplicate copy stops it (no claimed time to compare; the
   spec assumes one). Summary only: the `irr.firstseen/1` result and every gate are unchanged.
   `firstseen.py` now reads the board's time claims before any request (no board: exit 2), so its
   PEP 723 header gains `tldextract` (the board model imports it).
2. (Superseded by "Decisions after the merge", D1: the stages record nothing.) **Each stage's timeline keeps its own path** (acceptance criterion 2; changed after the
   review). A first draft named the timeline after the match record's *file*, so each stage's
   timeline superseded the one before at one path (EVIDENCE-RULES 8.1 step 1: only the latest line
   of each path counts). The evidence-auditor broke it three ways
   (`tests/adversarial/test_board_m6_17_attacks.py`): a two-file subject's other timeline, a
   damaged old timeline (the guard returned early) and a later stage that loses an AI-labelled
   copy's archive date without new information each gave `AUTHENTIC` against a conflict, and an
   item citing the timeline was overwritten by the next stage (`FILE_CHANGED`, no way forward).
   So the name stays the match record's *bytes* (`timeline/firstseen-<match sha8>.json`, as
   before): every stage's timeline stays a latest record and its conflict-side tags still count.
   This only lowers a verdict, never raises one. Its cost:
   `test_an_earlier_stages_timeline_still_counts_in_the_conflict_check` (Bing's repost labelled
   AI, then the agency's earlier credited copy) gives `CONFLICT` where the last timeline alone
   would give `AUTHENTIC` (was the strict xfail `test_the_last_complete_timeline_would_decide_alone`; now `test_one_recorded_timeline_lets_the_last_stage_decide`);
   the report's limits say so. Whether the last, complete timeline may supersede the earlier
   ones is a rule question for the maintainer (Follow-ups). Criterion 2 holds as "the last record
   is the one cited, and citing it gives no `PARTIAL_TIMELINE`"; the check still reads every
   stage's timeline for conflicts.
3. **A timeline replaces a recorded one only as a re-run.** `RunDir.check_rerun` (M6-06's "a
   narrower run is no re-run") now refuses (exit 4, before any request: `firstseen.py` calls
   `check_rerun_inputs` early) an `irr.firstseen/1` output that leaves out any input of the
   timeline it replaces (its match record and fetch outputs), and any write onto a timeline,
   intake or watermark record that cannot be read as recorded (fail closed: replacing it would
   remove its predicate error; the auditor's re-audit showed it for a deleted watermark record
   replaced by `aigen.py --file <other file> --out`, `AUTHENTIC` against `WATERMARK_AI`). This closes the `--out` form of the auditor's attacks. SCRIPT-CONTRACT section 9 and
   ARCHITECTURE say so; EVIDENCE-RULES is unchanged (its stated gap, "a newer record at the same
   path supersedes", now needs the same match record).
4. (Superseded by "Decisions after the merge", D1: one recorded timeline per run.) **At most three `firstseen.py` runs**: after Bing (stage 2), after Google Lens (stage 3), and
   step 5's last one after step 4 and the own browser's further views (stage 4 has no timeline of
   its own), so the count holds when step 4 fetched pages. Step 5 is not needed when nothing was
   fetched since the last timeline.
5. **Answer (3) "yes" without a browser tool** counts as "no" (the procedure table's "own
   browser" = (3) yes and a browser tool); the agent leaves (3) out of the question when it has no
   browser tool. A failed stage (exit 3) is retried once in the same run, then counts as having
   found nothing.
6. **G26 and the "start a new run" hints.** Hints of scripts that find a run broken (a changed
   fetch output, `board.json` edited by hand, `GATES_CHANGED`) stay: rule 8 allows a new run only
   when a script's hint says "start a new run". The two agent-facing places that suggested a new
   run for a wrong item or claim (`media-method.md` step 9, `evidence-for-agents.md` "Claims") now
   say withdraw, or leave the claim untested.
7. **Tests that encode the old procedure were updated, not removed**: `CHECKLIST_ORDER` in
   `tests/test_skill_docs.py` (firstseen.py now runs in step 3, before factcheck.py; ADR-0027
   section 1's order as amended by ADR-0030 section 9) and the B-103 and B-148 placed phrases
   ("each only while no copy has been found", "runs **once**", "Ask for the agent's own browser
   tool"), which ADR-0030 section 9 supersedes.
8. The procedure is a table in `search-strategy.md` ("The procedure") with a fixed condition
   vocabulary (`(n) yes|no`, `own browser`, `no own browser`, `none can decide`), which the test
   walks for each set of answers. SKILL.md keeps the short form (300-line body limit).

## Decisions after the merge (maintainer, 2026-11-26; fix/search-stop-test)

The maintainer approved the recommendations given after the PR (the case, options and
before/after for each):

- **D1, B-242: option (b), no rule change.** The stages after Bing and Google Lens run
  `firstseen.py --stop-test` (`firstseen.stop_test`), which prints the summary with the stop line
  and writes and records nothing; the run records one timeline, after the last `match.py`.
  Bing's repost labelled AI then sits in no timeline of its own, and the agency's earlier
  credited copy decides (`AUTHENTIC` instead of `CONFLICT`,
  `test_one_recorded_timeline_lets_the_last_stage_decide`).
- **D2a: a page's own date no longer stops the search.** Decision 1 above accepted it, but a time
  claim becomes `CONTRADICTED` only through `EARLIER_COPY`, `CONTEXT_CONTRA` or `FACTCHECK_MATCH`,
  and `EARLIER_COPY` needs an archive date: a copy dated only by its page cannot decide (and the
  date can be forged). The stop test is now exactly the rows that give `EARLIER_COPY`.
- **D2b: the 24-hour margin stays** (the gate's margin).
- **D2c: without a time claim value nothing stops the search** (Decision 1 stopped on any archived
  copy; a later stage can still change the earliest copy).
- **D3, B-243: fixed.** `firstseen.Archive.image` skips a mod_pagespeed name's original-name
  lookup only when another candidate is the same copy under that URL: **every field of its
  timeline row except the image URL and what dating sets is equal, and so are the bytes**, as when
  one page lists both names (`firstseen.CopyKey`; field lists missed `page_image_index` in a third
  audit, so the key now takes every field); a hotlink with other bytes no longer takes the
  AI-labelled copy's date, and one on another page with the same bytes ties with it (no earliest
  copy, the A3 hold) instead of taking the date alone, as does one page fetched twice with other
  statements (evidence-auditor, `tests/adversarial/test_firstseen_stop_test_attacks.py`; the
  M6-14 test's same-page row is `M2`, since the test helper gives `M1` statements of its own, and
  keeps the pagespeed row's class)
  (`test_one_timeline_over_every_copy_keeps_the_ai_labelled_copys_date`, both variants).

## Outcome

The skill text states the decided search: the one question with three answers and their mapping
(`SKILL.md`, `references/search-strategy.md` "The consent question"), the stages as a table with
the stop test (`search-strategy.md` "The procedure"), Lens in the person's own browser first, the
text search for reviews in every run, run hygiene (hard rules 8, 9). The stop test is code:
`firstseen.deciding_copies`, the summary line `copies that can decide`. Deviation: each stage's
timeline keeps its own path (Decision 2; since D1 the stages record nothing) and `RunDir.check_rerun` fails closed for timeline,
intake and watermark records (Decision 3), after the evidence-auditor's attacks; ADR-0019
carries the amendment.

## Follow-ups

- Done (see "Decisions after the merge"). B-242 [ARCH] May the last timeline of a run, which covers every fetch output, supersede an earlier
  stage's timeline in the conflict check (EVIDENCE-RULES 8.1 step 1)? Today every stage's timeline
  counts, so an earlier stage's `ORIGIN_AI` can withhold `AUTHENTIC` through `ORIGIN_TRACED`
  (was the strict xfail `test_the_last_complete_timeline_would_decide_alone`; now `test_one_recorded_timeline_lets_the_last_stage_decide`). Any rule must survive the
  three attacks in `tests/adversarial/test_board_m6_17_attacks.py`. Data: M6-12.
- Done (see "Decisions after the merge"). B-243, pre-existing (M6-14): `firstseen.Archive.image` skips a mod_pagespeed row's original-name lookup
  when another candidate names that URL, even when that row's bytes differ (`digest_mismatch`); a
  single timeline over every copy then loses the AI-labelled copy's date and gives `AUTHENTIC`
  (was the strict xfail `test_one_timeline_over_every_copy_loses_the_ai_labelled_copys_date`; now `test_one_timeline_over_every_copy_keeps_the_ai_labelled_copys_date`). Fix: skip
  only when the other row's own lookup found a capture of this digest.
- Stated gap (EVIDENCE-RULES 8.1 step 1, "a newer record at the same path supersedes"): a re-run
  on the same match record after the archive lost a capture (CDX `[]`, `none`, not
  `unavailable`) turns `ORIGIN_AI` into `ORIGIN_TRACED` (strict xfail
  `test_a_rerun_on_the_same_match_record_after_the_archive_lost_a_capture`; within a run the
  7-day cache returns the same answers).
- Stated gap, maintainer to decide (evidence-auditor on fix/search-stop-test; strict xfail
  `test_a_capture_with_only_stop_tested_copies_hides_an_earlier_edited_variant`): no rule makes a
  recorded timeline mandatory. An agent that skips step 5 after stop tests leaves the run with no
  timeline, so an earlier `edited` variant's `LOCAL_EDIT` never meets a signed capture. Before
  B-242 the same was possible by skipping `firstseen.py`; now the only recorded timeline is step
  5's. Option: `verdict` refuses (or answers `UNVERIFIED`) while the run holds fetched pictures
  and no recorded timeline covers them (an EVIDENCE-RULES change, [ARCH]).
- Done (see "Decisions after the merge", D2). Wording drift to confirm: the stop test's margin
  and a page's declared date.
