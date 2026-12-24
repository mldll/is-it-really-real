# 0038. Rule decisions after claims mode

- Status: accepted
- Date: 2026-12-24
- Task: M10-00; implemented by M10-01 (sections 1-2), M10-02 (section 3), M10-03 (sections 4-5), M10-05 (section 6)
- Decided by the maintainer on 2026-12-24: every section below (the rule of section 3 on 2026-12-11, its word list on
  2026-12-24)
- Amends: ADR-0036 section 4 (origins in claims mode), ADR-0026 section 6 and ADR-0030 (`FACTCHECK_MATCH`), ADR-0025
  amendment A7 (the Google Translate proxy), ADR-0035 section 2 (new labels)

## Context

The first claims-mode pilot and the reviews of its tasks left open cases in which the rules count one source twice,
read a rating as its opposite, or credit a page to the wrong site. Each change below makes a verdict harder to reach,
except section 1 where the publisher is on the other side (see its cost), section 3 on a time claim (see its cost) and
section 4, which separates two sites that were read as one.

## Decision

### 1. One listed fact-checker is one origin in claims mode

An entry of `data/factcheckers.json` can list several domains of one publisher (AP: `ap.org`, `apnews.com`; Reuters:
`reuters.com`, `reutersagency.com`). In claims mode the board counts all domains of one entry as one origin, for a
claim and against it. The board derives it from the installed table; the agent declares nothing and nothing is stored.
The input's own origin follows the same rule: a text from one domain of an entry is not supported by another. Media
mode is unchanged.

The cost (found in M10-01; the maintainer kept the rule for both sides on 2026-12-24): two denials on one publisher's
domains weigh as one, so the other side can reach a verdict where two origins would have left the claim `UNVERIFIED`.
It is one newsroom, whichever side it is on.

### 2. Other organisations, and quoted denials, stay with the agent

No table lists which domains belong to other organisations, and the board cannot tell whose words a page repeats. The
method (`references/claims-method.md`) tells the agent to count as one source:

- sites of one organisation (two sites of the United Nations);
- pages that rest on one denial or statement, however much of it each quotes.

The further pages get strength 1, as pages that pass on a record do.

### 3. A "false" rating of a fakery claim is no false context

`FACTCHECK_MATCH` reads a "false" rating as "the picture is shown in a false context". When the reviewed claim says that
the picture is fake, AI-made or edited, "false" means the opposite: the picture is genuine. A review rated in the class
`false_context` whose `claimReviewed` holds a fakery word is therefore read as `ambiguous`, which gives no tag and, like
every ambiguous review, keeps the page's other reviews from giving one.

The fakery words are the patterns of the classes `ai_generated` and `altered` and a list `fakery_claims` in
`data/factcheck-ratings.json` ("fake" and its equivalents, AI and montage wordings and claims that a scene was staged,
in the table's languages). The rule can only remove a tag. Its costs: an old photo whose claim holds such a word ("the
photo shows fake ballots") gives no tag either; only the stored 500 characters of the claim are read; a fakery claim in
other words is still read as before. Ratings of the classes `ai_generated` and `altered`, and claims mode's
`FACTCHECK_RATED`, are unchanged.

One more cost (found in M10-02; accepted by the maintainer on 2026-12-24): a match item against a time claim counts at
most 2 unless it carries `FACTCHECK_MATCH` or `EARLIER_COPY`. Without the tag a time claim with strong support can
therefore be `SUPPORTED`, and with a signed capture that fits it `AUTHENTIC` be reached, where the tag left the board
`UNVERIFIED`. That is right for a genuine picture that was called fake, and wrong for an old picture whose caption holds
a listed word ("a protest was staged in London"); such a picture should not have a signed capture that fits the claim.

### 4. A name with `ß` is its own site

A domain name with `ß` or `ς` (`straße.de`, `xn--strae-oqa.de`) is a different registration from its `ss` or `σ` spelling
(`strasse.de`) under IDNA 2008, which browsers follow. Its origin is its own ASCII form
(`domain:xn--strae-oqa.de`), no longer the other site's. A look-alike site is then shown under its own name.
The cost: one owner who holds both names counts as two origins, as with any two domains.

### 5. Copies on the Google Translate proxy that hide the site

Google documents how a `translate.goog` host encodes a site. Two of its forms cannot be read from the host alone: an
internationalised name (flag `0` in `_x_tr_enc`, host prefix `0-`) and a name too long for one label (its start is in
`_x_tr_hp`, a parameter that whoever writes the address can set). Until now such a copy was credited to another site
name. It now gives no origin, as amendment A7 already decided for internationalised names. The prefix `1-` with flag
`1` is removed as documented.

### 6. A new label names no other verdict

In an open run a new label (ADR-0035 section 2) may hold the name of a verdict or claim status only when that name is
its nearest verdict: `AI_GENERATED_IMAGE` with the nearest `UNVERIFIED` is refused. A label that differs from a name only
in separators (`SUPPORTED_`), or that is a single word of the wording lists (`NOT`), is refused too.

## Consequences

- Fewer claims are decided: some `SUPPORTED` or `CONTRADICTED` claims that rested on two domains of one agency
  become `UNVERIFIED`, or lose `high` confidence.
- The changed ratings table has a new hash. A match record made with the old table gives no fact-check tag until
  `match.py` runs again (EVIDENCE-RULES section 7).
- A stored board with an item from a `ß` name, or from a copy of section 5, fails `board.py check` with
  `ORIGIN_MISMATCH`; the item is added again.

## Alternatives considered

- **Section 1: a declared merge by the agent.** The defence would rest on the agent.
- **Section 1: a table of every organisation's domains.** Never complete, and wrong entries would join sources that are
  independent.
- **Section 2: joining pages by the words they quote.** Pages that quote the same statement can each have reporting of
  their own; the board would drop them.
- **Section 3: reading the review as support for a genuine picture.** It would make a verdict easier to reach on a
  word list.
- **Section 4: keeping the `ss` name.** It never adds an origin, but shows an imitation as the site it imitates.
- **Section 5: decoding both forms.** `_x_tr_hp` would let the writer of an address choose the origin.
