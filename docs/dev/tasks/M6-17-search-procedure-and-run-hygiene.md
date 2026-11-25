# M6-17: Search procedure and run hygiene

- Status: ready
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

## Outcome

## Follow-ups
