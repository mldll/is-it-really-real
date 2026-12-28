# M11-07: An office's figure is compared as a number

- Status: done
- Tags: none
- Depends on: M11-01, M11-06
- Read first: `docs/decisions/0039-claims-mode-extended.md` section 1, `docs/EVIDENCE-RULES.md` section 11.5 ("A statistics
  office's own record") and I33, `irr_common/offices.py` (`figures`, `_whole_figures`, `_requested`, `holds_figures`),
  `irr_common/board_gates.py` (`_office_record`), `tests/test_offices.py`, `tests/adversarial/test_board_m11_01_attacks.py`

## Goal

A figure that is wrong by a factor of ten no longer passes as a statistics office's own record. Today the comparison removes
every separator, so `7,2` and `72` are the same figure: with an office's page that says "7,2 %" cited as support, a text that
says "72 %" gets `OFFICE_RECORD` and `SUPPORTED (medium)`. A misplaced decimal point is a common error in posts, and this is
the only verdict that can rest on one source. After this task the board compares numbers. The same change ends a miss: "67
million" against a page's "67.0 million". It comes before the release, because no released version gives the tag yet: a later
change would alter the tags of recorded runs.

## Deliverables

- `irr_common/offices.py`: `readings`, `same_figure`, and `holds_figures` on top of them. `figures`, which only tests call, goes.
- `docs/EVIDENCE-RULES.md` 11.5 ("The figure", "The comparison", "Its limits") and the `OFFICE_RECORD` row of section 7;
  `docs/decisions/0039-claims-mode-extended.md` section 1 and its "costs"; `docs/LIMITATIONS.md`; the paragraph "It compares
  digits, not meaning" of `references/claims-method.md`.
- Tests; the evidence-auditor's attacks.

## Interface

**A figure** is found as now (runs of digits joined by single separators, in any script's decimal digits), with two additions:

- A middle dot between two digits joins them (`3·7`). It is a decimal mark only.
- A point directly before a digit belongs to the number when no letter, digit or other point stands before it: `.5` is 0.5,
  the 5 of `No.5` stays 5.

**`readings(figure: str) -> tuple[Decimal, ...]`** gives the numbers a figure can stand for, none, one or two:

1. *A whole number:* digits without a separator, or groups: one to three digits, then groups of exactly three, all joined by the
   same kind of separator (the four spaces are one kind, the two apostrophes one).
2. *A decimal:* the last separator is `.`, `,` or `·`, the figure holds that mark once, and the part before it is a whole number by
   1. Any number of digits may follow.

A number of more than one digit that begins with `0` is no whole number (`007`, `01`), and `0` starts no group: `0,123` is only
0.123.

| Figure | Readings |
|---|---|
| `72` | 72 |
| `7,2`, `7.2` | 7.2 |
| `389,200`, `389.200` | 389200 and 389.200 |
| `389 200`, `389'200`, `389200` | 389200 |
| `1,234,567.89`, `1.234.567,89` | 1234567.89 |
| `12,34` | 12.34 |
| `3.5.2026`, `2026 389,200`, `1,200 000`, `007` | none |

**`same_figure(claimed: str, shown: str) -> bool`** says whether a figure of the page shows a claim's figure:

- They share a reading, and the page's shows at least as many decimals as the claim's in it: a page's `67.0` shows `67`, a page's
  `67` does not show `67.0`, since it may be rounded.
- When neither has a reading, their runs of digits are the same, one by one (a date `3.5.2026`). When only one has none, they
  differ.

**`holds_figures`** keeps its signature and the three conditions of 11.5. What changes:

- (1) uses `same_figure`. A year is a figure with a whole-number reading from 1900 to 2099. So `2,026` is still read as a year, and
  `20.26` no longer is.
- (2) is unchanged: only whole figures count, read where the words stand; line breaks, tabs, wider gaps and fractions as now.
- (3) still compares digits, so an address with `6.7` takes the tag from `67` too: the comparison may only withhold more there. For
  a figure whose one reading is a decimal, its digits without the zeros at its end are looked for as well (`67.0` in `?q=67`).

The time to compare stays linear in the number of figures of the quote and the span.

**The limit that stays.** A separator before exactly three digits can mean either (`1,234`), so `1,234`, `1.234` and `1234` count as
equal. That keeps an office's `389.200` for a text's `389,200`. A figure wrong by a factor of 1,000 can pass this way.

**Wording.** `docs/LIMITATIONS.md`, "A statistics office's own figure can rest on that office alone": the sentence "The rules
compare the digits, not the period, ..." becomes:

> The rules compare the number, not the period, the unit, the place or the definition: that reading is the agent's. A comma or
> point before exactly three digits can mark thousands or decimals, so `1,234`, `1.234` and `1234` count as equal.

The method's paragraph becomes "It compares numbers, not meaning", with the same limit in one sentence.

## Acceptance criteria

1. On a synthetic run whose office page says "7,2 %", a `number` claim over "72 %" gets no `OFFICE_RECORD` and is `UNVERIFIED`; one
   over "7,2 %" or "7.2 %" is `SUPPORTED`, `medium`.
2. No tag, in both directions: `72`/`7,2`, `25`/`2.5`, `67`/`6.7`, `1,234`/`12,34`, `5`/`.5`, `7`/`3·7`, `2026 72`/`2026 7,2`.
3. A tag: `67` with the page's `67.0`, `7.2` with `7.20`, `1,200` with `1,200.00`, `0.5` with `.5`, `3.7` with `3·7`, `389.200` with
   `389,200`, `1.234.567,89` with `1,234,567.89`. None the other way round for the first three.
4. `readings` gives the table above, and the same for Arabic-Indic and full-width digits.
5. `2026`, `2,026` and `1.950` alone give no tag; `20.26` alone does.
6. Addresses: `?q=67` takes the tag from the figure `67.0`, `?q=6.7` from `6.7` and `67`; `?page=12` takes nothing from `1,200`.
7. Every other expectation of `tests/test_offices.py`, `tests/test_board_claims_offices.py` and
   `tests/adversarial/test_board_m11_01_attacks.py` holds unchanged. The test that pins `1,234` and `12,34` as equal by design is
   replaced by criterion 2; the four strict xfails stay.
8. Every recorded claims run in `tests/` keeps its verdict and confidence.
9. The evidence-auditor finds no page figure that supports a claim's figure of another value, beyond the limit above and those
   that 11.5 already states; `bash scripts/dev/verify.sh` passes.

## Out of scope

- Which mark a page or its language uses for decimals, to settle `1,234`.
- Units and scale words ("7.3 million" against "7 300 000"), signs (`-6,000` and `6,000`), numbers in words.
- A year right before a number ("2026 389,200"), read as one figure: a stated limit. Groups of two digits (`12,34,567`).
- A note that says why a quote got no tag.

## Decisions

Decided by the maintainer on 2026-12-27, with the publication of this spec:

- **An office's figure is compared as a number**, not by its digits (amends ADR-0039 section 1, EVIDENCE-RULES 11.5).
- **Rounding counts one way:** the page shows at least as many decimals as the claim (`67.0` for `67`, not the reverse).
- **A separator before exactly three digits stays ambiguous**, so `1,234`, `1.234` and `1234` count as equal: a stated limit. To
  refuse them would lose true matches between number formats of different languages.
- **A year is a whole number from 1900 to 2099:** `20.26` is no year, `2,026` still is.
- **The wording of the public limitation** under "Interface".

Decided by the maintainer on 2026-12-28, during the implementation, each different from "Interface":

- **A figure that can be either is compared as the whole number.** `readings` still gives both, but the decimal one alone
  matches nothing: under "they share a reading" a page's `7,200` would have shown a claim's `7.2`, a wrong tag the old
  comparison never gave. `1,234`, `1.234` and `1234` stay equal. The cost is a miss: a page's `1.250` does not show `1.25`.
- **A comma or a middle dot before the digits** (`,5`, `·5`) after a gap or an opening bracket can be a decimal mark, a bullet or
  a slip. Nobody can tell, so the figure shows nothing. After anything else the mark ends what stands before it (`10%,5%`).
- **An address spells a decimal with further zeros too, behind a mark**, because a page that repeats the search would now show it:
  `?q=6,70` takes the tag from a text's `6.7`. Narrowed below.
- **Two figures without a reading** must have the same marks as well as the same digits (a comma and a point are one mark), so
  `5 6.7` does not show `5.6 7`.
- **A point before the digits is a decimal mark only where a number can begin** (found by the evidence-auditor): at the start,
  after an opening bracket or a gap, also with a dash, a currency or a mathematical sign there. Under "Interface" the full stop
  of a sentence made 0.3 of a note mark: "(Table A-1).³ The number fell" is stored as `.3` and supported a claim of 0.3 points.
  Elsewhere, and behind a digit or a point and a space (`7 .2`), nobody can tell, and the figure shows nothing. After a letter or
  another point the point is not theirs, as in "Interface".
- **A plain year in an address takes no decimal away** (`?from=2020` and `20.2`, `?year=2026` and `20.26`).
- **Two stated limits** (EVIDENCE-RULES 11.5): a mark between two numbers of a list or a date reads as a decimal mark, and a mark
  that the list of marks lacks cuts a number in two.

The maintainer also decided on 2026-12-28 that further small cases are settled during the implementation, as long as the change
withholds the tag more often or brings back how it worked before this task. Settled that way:

- **A currency sign or a plus after a gap** can stand behind a word ("5.2 billion €.³", "aged 65 and +.³"), so nobody can tell
  whether the point behind it is a decimal mark, and the figure shows nothing. A line break is such a gap: a PDF's text has one
  wherever its lines end.
- **A comma or a middle dot behind a sign** that stands after a gap (`-,5`, also `7 -,5` in a row) is as unreadable as one without
  the sign. Behind a currency sign that follows a number (`10 €,5 €`) it still ends that number.
- **The page's own figure is looked for in the address too:** a page's `6.70` with `?q=670` or `?q=6,70` gives a text's `6.7`
  nothing. Further zeros behind a mark (`?q=6,700`) count only where the quote does not hold the text's figures digit for digit,
  so only for a match that the old comparison did not give. Where both write `1.2`, `?page=1&size=20` takes nothing, as before.
- **`.2026` is read as a year**, as `2026` is.

A cost of the rule for a point, found by the evidence-auditor and stated in 11.5: a dash or a mathematical sign that stands for itself
at the end of a sentence (`shown as –.³`, `marked ~.³`) opens a decimal too. The rule stays, since `-.5` is common in tables.

## Outcome

`irr_common/offices.py` reads a figure as a number (`readings`) and compares numbers (`same_figure`); `holds_figures` uses both,
with its signature unchanged; its conditions hold as "Interface" and "Decisions" say. `figures` is gone. An office's "7,2 %" no
longer gives a text's "72 %" the tag, and "67 million" gets it from "67.0 million". EVIDENCE-RULES 7 and 11.5, ADR-0039 section 1,
LIMITATIONS, ARCHITECTURE and `claims-method.md` say so. The recorded claims runs in `tests/` keep their verdicts. The auditor's
attacks are in `tests/adversarial/test_board_m11_07_attacks.py`: 187 hold, 15 are strict xfails for limits that 11.5 states.

## Follow-ups

- Marks that the list lacks (`7´200`, `7⋅2`, the Arabic separators) cut a number in two, as before this task. Decide whether they
  are read as the marks they stand for - by: M11-99
