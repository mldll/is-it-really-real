# Limitations

What the skill cannot do, or does only in part. Each item comes from a rule's stated cost or from
the real-data validation, and links the document that states it. A limitation usually shows as an
`UNVERIFIED` verdict, the skill declining to decide, rather than a wrong one.

- **Detectors never decide.** Forensic regions, AI-image detector scores and the weather are
  capped and never pass a gate: no detector score moves a verdict out of `UNVERIFIED`
  ([`EVIDENCE-RULES.md`](EVIDENCE-RULES.md#4-evidence-kinds-and-caps)).
- **The keyless browser path is limited.** Without an API key the skill searches Bing and Google
  Lens in a visible browser window: Bing returns mostly similar pictures rather than copies, and
  Google Lens usually shows a picture puzzle that a person must solve within 2 minutes
  ([`VALIDATION.md`](VALIDATION.md#m3-provenance-closed-2026-11-05)).
- **Another rendition of a video does not match.** A still, a crop or a re-encode of the footage
  that a news or review page shows can differ too much in pixels from the circulating file to
  count as a copy ([`VALIDATION.md`](VALIDATION.md#m6-agent-integration-closed-2026-11-30)).
- **Edits against colour-shifted originals are not located.** An original known only in other
  colours or tones (a re-graded agency still) may not be confirmed as the same photo, and an edit
  against it is not located ([`VALIDATION.md`](VALIDATION.md#m6-agent-integration-closed-2026-11-30)).
- **A marked-up copy of a genuine photo stays unverified.** When the file is a screenshot or an
  annotated copy of a genuine photo (a news page with its caption, arrows or a stamp), the clean
  copies match only part of it (a crop that does not cover the whole file), so its origin is not
  traced to them and `AUTHENTIC` is out of reach even when every claim about it is supported
  ([`BENCHMARK.md`](BENCHMARK.md#headline-the-held-out-set), the genuine item).
- **Review sites that refuse fetches lend no rating.** A fact-check page that refuses automated
  clients cannot be read, so its rating counts for nothing
  ([`BENCHMARK.md`](BENCHMARK.md#known-limits), `review-refuses-fetch`).
- **Rating denials are read in English only.** A non-English rating such as "Faussement présenté
  comme généré par IA" (French for "falsely presented as AI-generated") can be read as an AI rating
  ([`DATA-SOURCES.md`](DATA-SOURCES.md#web-services-media-mode), "Fact-check ratings").
- **Some "false" ratings are still misread as false context.** A review that rates as false the claim
  that a genuine picture is fake, AI-made, edited or staged is left out only when that claim, in the
  page's markup, holds a listed word in one of six languages. Said in other words, it can count
  against the picture's stated context, so the agent has to check what was rated; and a review of an
  old picture whose caption holds such a word ("fake ballots", "a protest was staged") does not count,
  so it no longer holds back an "authentic" verdict on the picture's time
  ([`DATA-SOURCES.md`](DATA-SOURCES.md#web-services-media-mode), "Fact-check ratings").
- **No geolocation step.** The skill does not locate a picture from what it shows; a place claim
  is decided only by provenance, earlier copies, reviews or the sun check, and shadow directions
  are information only ([`EVIDENCE-RULES.md`](EVIDENCE-RULES.md#4-evidence-kinds-and-caps), the sun
  record).
- **One skill version per run.** Updating the skill in the middle of a run can change the
  evidence the board accepts; finish a run with the version that started it
  ([`INSTALL.md`](INSTALL.md#7-updates)).
- **In the open mode the verdict is the agent's judgement.** With `judgement` `open` (the
  default), the verdict is the agent's judgement over the run's evidence, so two agents, or two
  runs of one agent, may give different verdicts on the same files, and a weaker agent may skip a
  step that mattered or override a correct rule. The report shows the rules' verdict beside it
  ([`ADR-0035`](decisions/0035-open-judgement-mode.md#consequences)).
- **Validated on Windows and Linux, not macOS.** Real-data runs were made on Windows 11 and
  replayed on Ubuntu; the offline tests run on both. macOS is expected to work but is untested
  ([`VALIDATION.md`](VALIDATION.md)).
- **Influence-network lists are snapshots.** In claims mode only the sites a bundled list names
  are known as part of an influence network (today the Portal Kombat network, from VIGINUM's
  February 2024 list and project entries cited to public reports); a site the lists miss, or a
  network's newer site, counts as an independent source
  ([`DATA-SOURCES.md`](DATA-SOURCES.md#claims-mode),
  [`EVIDENCE-RULES.md`](EVIDENCE-RULES.md#115-gate-tags)).
- **Copies are found by shared wording only.** In claims mode two pages count as one origin when
  `textmatch.py` finds most of their wording shared; a translated, summarised or rewritten copy of a
  story shares few word sequences and counts as an independent source, and a text under 40 words
  (often a whole social media post) is not compared. A page that reposts such a text is therefore
  not found to be its copy and can count as a source for the text's own claims; the method tells the
  agent not to cite reposts ([`ADR-0039`](decisions/0039-claims-mode-extended.md#decision)). A page
  that reproduces several stories, such as an aggregator, can join independent reports into one
  source, so a claim can stay unverified although two outlets reported or denied it independently.
  Two copies of a text that is mostly, or partly, the post's own words, such as a statement the post
  quotes or a short debunk, can count as separate sources against it. A copy of the post with a few
  words changed is not recognised, so a repost can keep two denials from counting as two sources
  (the claim stays unverified) ([`EVIDENCE-RULES.md`](EVIDENCE-RULES.md#115-gate-tags)).
- **Who is behind a source is mostly the agent's reading.** In claims mode the rules join the sites
  of one publisher only for a listed fact-checker (Reuters' two, AP's two). Two sites of any other
  organisation, and pages that rest on one denial or statement without sharing most of their
  wording, count as independent sources unless the agent sorts them
  ([`ADR-0038`](decisions/0038-rule-decisions-after-claims-mode.md#decision)).
- **PDFs are read for their visible text only, and scans not at all.** In claims mode the skill
  reads the text of a fetched PDF (the first 300 pages) and drops what a reader cannot see. A scan
  gives no text, even when recognised text is stored behind the picture, because that text is
  invisible; tables lose their columns, and a word divided at a line end is joined, its hyphen
  removed. Notes and filled form fields laid over a page are not read. White text on white, text
  under a picture, cut away by a clip or a mask, or on a hidden layer, and letters that a font draws
  as other letters are not found out, so a file can hold words that no reader saw. Where a font does
  not say which letters it draws, the skill stores `�` for each, and leaves out a page made mostly
  of them and says so. In a line written from right to left (Hebrew, Arabic) such a sign can be
  missed and be stored as another character, even a digit. In media mode PDFs are not read
  ([`ADR-0039`](decisions/0039-claims-mode-extended.md#decision)).
- **Quotes are checked for presence, not meaning.** In claims mode the board checks that a quoted
  sentence is on the fetched page, not that it says what the claim says, nor that a fact-check
  rated this claim and not a similar one: that reading is the agent's. A rating is read by its
  words: "missing context" counts as false although the facts named may be right, and "mostly
  true" as true ([`EVIDENCE-RULES.md`](EVIDENCE-RULES.md#115-gate-tags)).
- **Text search depends on the agent's own search tool.** The skill queries no web search engine
  itself: it records the pages the agent's search found, or search links for a person to open.
  Without either, a claims run finds little and most claims stay unverified, and two agents with
  different tools can find different pages ([`ADR-0036`](decisions/0036-claims-mode.md)).
- **One primary source is not enough, except a listed statistics office for its own figure.** A
  true claim whose only source is its primary source (a court ruling, a ministry's notice) stays
  unverified by the rules, which ask for two independent sources; in the open mode the agent can
  say so and give its own verdict beside theirs
  ([`EVIDENCE-RULES.md`](EVIDENCE-RULES.md#116-statuses-verdict-and-confidence)).
- **A statistics office's own figure can rest on that office alone.** In claims mode a figure
  counts as supported when a quoted page of a listed office shows every figure of the claim's words
  and no cited source contradicts it. An office can be wrong or under pressure. The rules compare
  the number, not the period, the unit, the place or the definition: that reading is the agent's.
  A comma or point before exactly three digits can mark thousands or decimals, so `1,234`, `1.234`
  and `1234` count as equal.
  Two numbers that a page sets side by side in one line, or a number and its raised note mark, can
  be read as one, since the stored text keeps only line breaks. The report says when a claim rests on one office
  ([`ADR-0039`](decisions/0039-claims-mode-extended.md#decision)).
- **The list of statistics offices is short and dated.** It holds the addresses of the offices of
  a fixed membership on the day they were read. A page on another address of an office, a figure
  from 1900 to 2099 on its own (read as a year), a number written in words and a figure that the page's
  address already holds as a search word or parameter get no such support
  ([`EVIDENCE-RULES.md`](EVIDENCE-RULES.md#115-gate-tags)).
- **The public benchmark is small.** It has 12 held-out items, so its rates come with wide
  intervals ([`BENCHMARK.md`](BENCHMARK.md)).
