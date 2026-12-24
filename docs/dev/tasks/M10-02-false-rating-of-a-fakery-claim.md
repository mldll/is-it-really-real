# M10-02: A "false" rating of a fakery claim gives no `FACTCHECK_MATCH`

- Status: ready
- Tags: none
- Depends on: none
- Read first: `docs/decisions/0038-rule-decisions-after-claims-mode.md` section 3, `docs/EVIDENCE-RULES.md` section 7
  (`FACTCHECK_MATCH`, `FACTCHECK_AI`, `FACTCHECK_EDIT`) and its invariants, `irr_common/gates/match.py`
  (`factcheck_review`), `irr_common/factcheck_rules.py`, `data/factcheck-ratings.json`,
  `docs/DATA-SOURCES.md` ("Fact-check ratings"), `docs/LIMITATIONS.md` ("A 'false' rating is read as false context")

## Goal

A fact-checker rates "False" the claim that a genuine photo is AI-made. Today that review can tag the photo's match
`FACTCHECK_MATCH`, which says the photo is shown in a false context: the opposite of what the review found (B-343). After
this task such a review gives no tag. The rule can only remove a tag.

## Deliverables

- `data/factcheck-ratings.json`: the key `fakery_claims`, version 5, `checked` and `matching` extended.
- `irr_common/factcheck_rules.py`, `irr_common/gates/match.py`.
- `docs/EVIDENCE-RULES.md` section 7 and a new invariant; `references/reading-results.md`; the stated costs in
  `docs/DATA-SOURCES.md` and `docs/LIMITATIONS.md` (the bullet now states what is left, see Interface).
- `tests/test_factcheck_rules.py`, `tests/test_factcheck_tables.py`, `tests/test_gates_factcheck_match.py`; the
  evidence-auditor's attacks.

## Interface

`factcheck_rules.claims_fakery(text: object) -> bool`: True when the text, normalised as a rating is, matches a pattern
of the classes `ai_generated` or `altered` in any language, or of `fakery_claims`. False for a value that is not text.

In `factcheck_review`, a review's class is that of its rating, except: `false_context` with a `claim_reviewed` for which
`claims_fakery` is True becomes `ambiguous`. It then follows the existing rules of that class: no tag from this review,
and none from another review of the same page.

Starting list for `fakery_claims` (same pattern syntax; whole words, `*` at the end only):

| | Patterns |
|---|---|
| en | fake, faked, forged, artificial intelligence, created by ai, created with ai, made by ai, ai image, ai photo, ai picture, ai video, photoshop*, photomontage, manipulated, is staged, was staged, were staged, staged photo, staged video, staged scene |
| es | inteligencia artificial, por ia, con ia, de ia, montaje, fotomontaje, manipulad*, editad*, trucad*, foto falsa, imagen falsa, video falso, escenificad* |
| fr | intelligence artificielle, par ia, par l'ia, avec l'ia, montage, photomontage, truqué*, retouché*, fausse photo, fausse image, fausse vidéo, mise en scène |
| de | künstliche intelligenz, künstlicher intelligenz, ki-generiert*, ki-bild, ki-foto, ki-video, mit ki, von ki, durch ki, fälschung, gefälscht*, montage, fotomontage, manipuliert*, bearbeitet*, inszeniert* |
| pt | inteligência artificial, por ia, com ia, de ia, montagem, fotomontagem, manipulad*, editad*, adulterad*, foto falsa, imagem falsa, vídeo falso, encenad* |
| uk | фейк*, підробк*, підроблен*, згенерован*, штучним інтелектом, ші, фотошоп*, змонтован*, монтаж*, постановочн* |

"staged" alone is left out: "protesters staged a sit-in" is an ordinary claim.

**Checking the list.** Compare it with real `claimReviewed` texts or headlines of both kinds: a genuine picture called
fake, and an old picture with a false caption. Sources: the recorded pages in `tests/fixtures/`, and pages found by an
ordinary web search. Never the keyed Fact Check Tools API. Record the texts used, with links, in the table's `checked`.
Known so far: Correctiv, 2026-08-11, "Ein Foto mit ... sei mit Künstlicher Intelligenz manipuliert worden", rated "Falsch"
(<https://correctiv.org/faktencheck/2026/08/11/keine-ki-foto-von-voigt-kretschmer-und-schulze-ist-echt/>). For a language
without a real example of the first kind, `checked` says so. A pattern that hits ordinary captions is dropped, with a
line in Decisions.

**The stated cost that is left:** a fakery claim in words outside the lists, a claim the page does not state in its
markup, or one cut before the word (500 characters) is still read as false context; and a caption that holds a listed
word gives no tag though the photo is old.

## Acceptance criteria

1. For each language, a near-duplicate row whose page rates a fakery claim "false" (in that language) gives no fact-check
   tag; the same row with an ordinary caption claim gives `FACTCHECK_MATCH`.
2. The Correctiv wording above gives no tag.
3. A page with two reviews rated "false", one of a caption claim and one of a fakery claim, gives no tag.
4. A review rated `ai_generated` or `altered` whose claim holds a fakery word keeps `FACTCHECK_AI` or `FACTCHECK_EDIT`.
5. A review without `claimReviewed` is read as before.
6. A property test: for any rating and claim text, the set of tags with the rule is a subset of the set without it.
7. Claims mode: `FACTCHECK_RATED` and its class are the same for every fixture before and after.
8. Every `FACTCHECK_MATCH` of the recorded real review pages stays, or each lost one is named in Decisions.
9. The table validator refuses an unknown language key and an empty pattern in `fakery_claims`.
10. The evidence-auditor finds no way to a new tag; `bash scripts/dev/verify.sh` passes.

## Out of scope

Reading the rating as support for a genuine picture; denials in other languages (`denials` stays English); claims mode;
calls to the keyed API; the benchmark's published results.

## Decisions

## Outcome

## Follow-ups
