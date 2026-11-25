# M6-16: Page text and the evidence image

- Status: ready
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

## Outcome

## Follow-ups
