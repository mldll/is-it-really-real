# M6-17: Search procedure and run hygiene

- Status: in-progress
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

1. **The stop test is code, not prose** (`CLAUDE.md` rule 2; acceptance criterion 3, "a helper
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
2. **One timeline path per match path** (acceptance criterion 2). Before, a timeline was named
   after its match record's *content* hash, so each stage's timeline had its own path; every one
   stays a latest record of its path, and the conflict check (EVIDENCE-RULES 8.1 step 1, B-183)
   reads them all. Test: Bing finds only a repost labelled AI (timeline 1: `ORIGIN_AI` at
   `/result/earliest`), Google Lens the agency's earlier credited copy (timeline 2:
   `ORIGIN_TRACED`): with the old names the verdict was `UNVERIFIED` (conflict with the uncited
   `ORIGIN_AI` of timeline 1), with one path it is `AUTHENTIC`. `firstseen.default_out` now names
   the timeline after the match record's file (`match/match-<sha8>.json` gives
   `timeline/firstseen-<sha8>.json`, as before for the subject's sha8), so each re-run on the
   newer match record supersedes the one before ("a newer record at the same path supersedes the
   older one", 8.1 step 1, unchanged).
3. **The guard that keeps one path safe.** Superseding by path alone would let a narrower timeline
   (`match.py --fetch <one output>` onto the default match path) replace a broader one and hide its
   `LOCAL_EDIT` against a signed capture. `RunDir.check_rerun` (M6-06's "a narrower run is no
   re-run") now also refuses (exit 4, before any request) an `irr.firstseen/1` output that leaves
   out a recorded fetch output the timeline it replaces lists. SCRIPT-CONTRACT section 9 and
   ARCHITECTURE say so; EVIDENCE-RULES is unchanged.
4. **At most three `firstseen.py` runs**: after Bing (stage 2), after Google Lens (stage 3), and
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

## Outcome

## Follow-ups
