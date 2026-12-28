# 0039. Claims mode, extended

- Status: accepted
- Date: 2026-12-26
- Task: M11-00; implemented by M11-01 (section 1), M11-02 (section 2), M11-03 (section 3), M11-05 (section 5), M11-06
  (section 4); section 1 amended by M11-07, sections 1 and 2 by M11-10
- Decided by the maintainer on 2026-12-26: every section below; on 2026-12-27 and 28: figures compared as numbers (section 1); on
  2026-12-28: letters that a PDF does not name (section 2)
- Amends: ADR-0036 sections 2, 4 and 5 (not-checked entries, origins, gates), ADR-0025 section 4 (the closed list of archives
  and proxies)

## Context

The first claims-mode pilot gave no wrong verdict. Seven of the rules' eight misses were one case: a figure that one
statistics office produces, checked in that office's own release, where no second source can exist. Seven fetches met a PDF,
which the skill could not read. The adversarial tests held known gaps: copies on archives and proxies outside the closed list, and
pages that repost a text under 40 words.

## Decision

### 1. A listed statistics office supports its own figure alone

`data/statistics-offices.json` lists statistics offices with their web addresses. In claims mode a `read` item that quotes a
fetched page of a listed office carries `OFFICE_RECORD`, beside `SOURCE_QUOTED`, when its claim is a `number` claim and the quote
holds every figure of the claim's words (first "a figure"; see below). One supporting gate item with that tag is enough for
`SUPPORTED`, where every other claim needs two canonical origins.

- It supports only: `CONTRADICTED` keeps its conditions.
- The path is closed while a gate item contradicts the claim, and its confidence is at most `medium`.
- It holds when the office's site is the text's own site. The verdict then says that the office publishes the figure, not that
  somebody else confirmed it, and the report says so.
- An archived or proxied copy of an office's page does not carry the tag.
- The figures are compared strictly (decided by the maintainer on 2026-12-26, after the audits of M11-01): the quote holds
  every figure of the claim's words, years too, and a year alone is not enough; each is a whole number where it stands in the
  page and in the checked text; and a figure that the page's address already holds as a search word or parameter does not
  count, a plain year in it (`2026`, not `1,950`) excepted. Without this a date shared with the claim, a number cut short, or a search page repeating the request passed as the
  office's record. On a fetched page only a line break keeps two numbers apart, a stated limit.
- They are compared as numbers (decided by the maintainer on 2026-12-27, after the pilot of this mode; M11-07). At first every
  separator was removed, and an office's "7,2 %" supported a text's "72 %". A figure of the page now shows the claim's when both
  are the same number and the page gives at least as many decimals, since it may have rounded. A comma or a point before exactly
  three digits can mark thousands or decimals, so `1,234`, `1.234` and `1234` count as equal and a factor of 1,000 can still
  pass, a stated limit: refusing them would lose true matches between the number formats of different languages. Such a figure
  is compared as the whole number, so `7,200` never shows `7.2` (decided on 2026-12-28, with the smaller points of how a figure
  is read; EVIDENCE-RULES 11.5). A year is a whole number from 1900 to 2099 (`2,026`, not `20.26`).
- The list is the offices of a fixed membership (Eurostat; the national statistical offices of EU, EFTA and other OECD states; for
  the United States also the Bureau of Labor Statistics and the Bureau of Economic Analysis). Nobody grades single offices.

The costs: this is the only verdict that can rest on one source. An office can be wrong or under pressure. The board compares
numbers, not meaning, so a quote with the right number for another period passes the board, and the agent must see it.

### 2. The text of a PDF, in claims mode

`fetch.py` reads a PDF's text with `pypdfium2`, pinned to one version, in a child process with a time limit. Text that a reader
cannot see (invisible or transparent, tiny, outside the page) is dropped, as on web pages (rule 6). Scans whose recognised text is
stored as invisible text therefore give none. Media runs keep refusing PDFs.

A font can draw a glyph without saying which letter it is, and PDFium then gives the glyph's code as if it were a character: two of
three older papers were stored as `!#"$$&%`, and a sign read as a digit. Decided by the maintainer on 2026-12-28 (M11-10):

- PDFium's own flag tells such a glyph, not a guess at words: no list of languages, and tables of figures stay readable.
- A page with more than two thirds of its visible characters unnamed gives no text, and the note `pdf_letters_unknown` says so. In
  31 files the readable ones had at most 44 % on a page, the unreadable ones 92.5 % or more on every page.
- On any other page each unnamed character is stored as `�`, so the text shows the gap instead of a wrong digit or letter.
- A figure beside `�` is not whole and carries no office's record (section 1), directly or behind one separator on either side. The
  `�` can be a digit: without the separator a page's "1 200 people" whose 1 has no name supported "200 people". The cost: a true
  figure right behind an unnamed bullet (`� 200 people`) has no record either. For the same reason a point behind `� -` opens no
  decimal, and a claim whose words hold a `�` has no record: a figure may be missing there.

The flag has gaps, which the implementation closes: a drawn glyph of code 0, for which PDFium sets no flag, is unnamed as well, and
so is one whose code is that of white space, unless it draws nothing. One gap stays, a stated limit: in a line from right to left
(Hebrew, Arabic) PDFium loses the flag for spaces, brackets and most other signs between words, so such a glyph is still stored as
its code. A font that names its glyphs wrongly is not found out, and the letters are not recognised from their shapes.

### 3. More copies are credited to their site

The closed list of archives and proxies gains the UK Government Web Archive, Jina Reader and Arquivo.pt's extracted text. A cache
page of Wikiwix, whose address form is not documented, gives no origin.

### 4. A page that reposts a short text is a stated limit

A text under 40 words is not compared with the fetched pages. A rule that gives a page holding such a text the text's own
origin would take the support of fact-checks that quote a short post. The method tells the agent not to cite reposts.

### 5. A statement about a private person is never a claim

The board refuses a claim whose words overlap a not-checked entry with the reason `private`, and such an entry over the words of
an existing claim. Once a claim stands, a new run is needed.

## Consequences

- Strict mode can answer "is this official figure right?".
- The list of offices, the pinned PDF library and the address forms need a look at each release.
- A short text's repost can count as a source when the agent cites it against the method.

## Alternatives considered

- **The agent names the body a figure belongs to:** the exception would rest on the agent's word.
- **A note instead of a verdict for a single office:** changes nothing for the reader of a strict answer.
- **An office's page may contradict alone:** periods, definitions and units differ too easily.
- **`pypdf`, or the system's `pdftotext`:** the first needs code of our own to tell invisible text, the second is missing on most
  machines.
- **No origin for any address that holds another address:** ordinary pages would lose theirs.
