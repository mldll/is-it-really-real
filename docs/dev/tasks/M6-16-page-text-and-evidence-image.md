# M6-16: Page text and the evidence image

- Status: done
- Tags: none
- Depends on: M6-11
- Read first: M6-11 (G7, G8, G16, G18); `scripts/fetch.py`, `scripts/irr_common/visible_text.py`,
  `firstseen.py` (credits), `scripts/evidence.py`, `scripts/irr_common/evidence_draw.py`, `evidence_model.py`

## Goal

Make page text and credits readable and quotable, and make the evidence image show what decided (M6-05: "14 Aug
2015Updated" refused a date quote; credits made of archive lists and footers, repeated; panels numbered 1, 3, 5;
claim windows labelled in UTC a day off; blank half panels; no panel for the compared original (R6) or for the
deciding signature (R8, which showed only a crop)).

## Deliverables

- **G18** visible text: block-level elements are separated by a newline (or a space within inline runs), so
  adjacent blocks never glue; quotes check against the separated text.
- **G8** credit excerpts: an excerpt that is only navigation, archive lists or footer boilerplate is dropped by
  fixed rules; identical excerpts of one candidate are kept once.
- **G7** evidence image: panels numbered in order of appearance; a claim's window labelled in the claim's own offset
  (the stored value), with UTC only in a note; a panel that has nothing to show is left out, not drawn blank.
- **G16** a panel for a cited crop's source picture when the crop is from another picture than the subject (the
  compared original, R6), and a signature panel when a C2PA tag decides (signer, state, signature time, source
  type; text only, from intake); the subject panel always present.

## Acceptance criteria

1. (R7) Page text of a fixture with `<p>Published: 12:45pm, 14 Aug 2015</p><p>Updated: 1:20pm, 14 Aug 2015</p>`
   holds the two lines apart; a `read` quote of "Published: 12:45pm, 14 Aug 2015" is accepted.
2. (R1, R5) A fixture page whose credit areas are a sidebar archive list and a footer gives no credit excerpt from them; two
   identical excerpts appear once.
3. Evidence image fixtures: panels numbered 1..n without gaps; an R1-shaped claim (start 2026-05-10 +02:00) is
   labelled 2026-05-10; no empty half panel; an R8-shaped board (C2PA decides, only a crop cited) shows the subject
   and a signature panel; an R6-shaped board (a crop of a page picture cited) shows that picture's panel.
4. Linux and Windows render the same panel list (pixels may differ).

## Out of scope

Report wording (M6-15).

## Decisions

- **G18, what glued in R7.** The criterion's `<p>`/`<p>` fixture already separated before this task
  (block elements ended a line since M3-02); R7's saved page is not in the repository, so its exact
  markup is unknown. Two changes cover the likely causes: more block elements (`caption`, `center`,
  `details`, `dialog`, `fieldset`, `hgroup`, `legend`, `menu`, `search`, `summary`, `tbody`,
  `tfoot`, `thead`), and a space between two inline elements that follow each other with no text
  between them (`</span><span>`), only where a letter or digit meets a letter or digit: the audit
  showed that `<span>AI</span><span>-generated</span>` otherwise read "AI -generated" and lost its
  AI statement, which could lift a conflict. Text running into an inline element (`un<b>true</b>`) stays one
  word, so the quote word-boundary check keeps its strength; `<b>un</b><b>true</b>` now reads
  "un true" (rare, accepted).
- **G8, chrome by fixed markers.** `PageFacts.content_text` drops `nav`, `role` navigation/menu/
  menubar and whole `class` names or `id`s in `NAV_NAMES` anywhere, and `footer`, `aside`, `role`
  contentinfo/complementary and names in `SIDE_NAMES` (footer, site-footer, sidebar, widget,
  colophon, ...) outside an `article`. Names are compared whole and `html`, `body`, `main` are
  never chrome: the first version matched parts of names, and a WordPress body class such as
  `ast-no-sidebar` emptied the whole page's credits (review finding). `header` is not chrome
  (article headers without `<article>` are common). On a page whose visible text was cut at
  1,000,000 characters, the credit rules read the cut text, chrome included: otherwise a credit
  past the AI rules' cut could give `ORIGIN_TRACED` without the `ORIGIN_AI` of a statement next
  to it (audit finding, `tests/adversarial/test_board_m6_16_attacks.py`). Only credit
  rules read it; the `.txt` (quotes) and the AI-statement rules keep the full visible text, so no
  AI statement can be hidden by marking it as chrome. Consequence: a page whose only credit match
  was a footer copyright line no longer gives `ORIGIN_TRACED`.
- **G8, "kept once".** `fetch.py` keeps one statement per rule (the rule IDs are informative, and
  on a short page every rule's 300-character window is the same text); `firstseen.py` keeps each
  credit excerpt once per candidate (first rule listed) and `report.py` shows each excerpt once
  (also for older timelines). AI statements keep the exact old dedupe: gates read their rule IDs.
- **G7, the claim's own offset.** The board stored only UTC, so the offset is now kept on the
  claim, not on its value: `Claim.offset` (`+HH:MM`, taken by `board.py claim add` from `start`
  before conversion; None for UTC, omitted from the JSON then, so boards written before stay
  byte-identical). A first version put it on `TimeValue`; verify showed that sun and weather
  records compare and copy the value as stored, so an offset there changed `GATES_CHANGED` and
  `CONTEXT_RULE` results for the same instant. No rule reads `Claim.offset`; a given `offset`
  key in `--value` is refused like any unknown key. Labels read "C1 claimed 2026-05-10 to 2026-05-10 (+02:00)", with
  "C1 in UTC: ..." in a note; a claim in UTC reads "(UTC)".
- **G7/G16, the subject panel.** The subject panel (kind `copy`, kept for schema compatibility)
  comes first whenever any other panel is drawn; with nothing else drawable the exit stays 1
  ("nothing to draw"). Without a cited match it is the board's first subject file (keyframe 0 of
  the first keyframes record for a video; a file the skill cannot decode is named, not drawn).
  Without a copy, the subject is drawn at its fitted size with its labels beside it.
- **G16, compared and signature panels.** `compared`: fetched pictures (`pages/images/`, a crop of
  a crop followed to its first source) a cited crop was cut from, next to the subject, with the
  direct crops' boxes and the domain of the fetch record listing the picture; at most 2.
  `signature`: intake records cited at `/result/files/<i>` by an item that is not withdrawn and
  carries a C2PA tag that a deciding gate use names or whose integrity status is the verdict's
  integrity (R8: `UNVERIFIED` with `AUTHENTIC_CAPTURE`); at most 4, in two columns.
- **Signer names are untrusted.** The signature panel draws the certificate's common name and
  issuer, but `irr.evidence/1` records them only in `Panel.untrusted` (`UntrustedText`), the label
  reading `signer: [untrusted 0] | [untrusted 1]` (SCRIPT-CONTRACT, CLAUDE.md rule 6). State,
  signature time and source types are pattern-checked fields and stay plain labels.
- **EVIDENCE-RULES unchanged.** The claim's offset is display data outside the rules, documented
  in `board_model.Claim`, ADR-0027's amendment and the agent reference; `docs/EVIDENCE-RULES.md`
  is not edited (a change there needs the maintainer's approval).
- **AC4.** No platform-dependent input enters the panel list (run-relative paths, dates formatted
  by hand); the Windows suite of M6-12's release checks covers the rendering.
- Tests were written alongside the implementation, not strictly before it.

## Outcome

Page text (`irr_common/visible_text.py`): more block elements and a space where two adjacent inline
elements join letters or digits; `content_text` (text without marked chrome) for the credit rules in
`fetch.py`; `firstseen.py` and `report.py` list each credit excerpt once per candidate. The claim
keeps the offset its time was written in (`Claim.offset`, display only). `evidence.py`: panels
numbered at render, claim windows in their own offset, the subject panel always first and never
next to an empty box, new `compared` and `signature` panels. Deviation: the offset lives on the
claim, not on its value (see Decisions); `docs/EVIDENCE-RULES.md` is unchanged.

## Follow-ups

- Without a copy, the subject panel and a `compared` panel both draw the subject; merging the
  compared picture into the subject panel's right column would save a panel (non-blocking).
- A `compared` panel for a video subject without recorded keyframes draws the subject's label
  without a picture on the left (rare: a crop of a fetched picture with no intake keyframes).
- A credit excerpt from `content_text` can differ from the `.txt` where inline chrome sat inside
  the sentence; a `read` quote must then quote the `.txt` (the excerpt is never quoted itself).
- `docs/EVIDENCE-RULES.md` section 7 (`ORIGIN_TRACED`) could say that credit lines are read
  without page chrome; left for the maintainer (a rules-document change).
