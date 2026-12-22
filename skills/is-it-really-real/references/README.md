# References

Method documents that `SKILL.md` points the agent to when a step needs them (progressive
disclosure). Each is linked from `SKILL.md` only, one level deep: no reference links another,
and every file over 100 lines starts with a table of contents of its `##` headings
(checked by the project's tests).

| File | Content |
|---|---|
| `media-method.md` | Every step of the `SKILL.md` checklist in full: commands and options, decisions between steps, exit codes, re-running and splitting `match.py`, writing the report |
| `search-strategy.md` | The reverse search procedure (stages, the stop test "copies that can decide"), the consent question and its three answers (asked at the start), run hygiene (one run per subject, only the named tools), the APIs and keys, Bing and Google Lens in the browser, the Google check, the agent's own browser (Google Lens first), saved result pages, what browser mode alone can show, fact-check search including the text search for reviews |
| `open-mode.md` | The open judgement mode: what is fixed and what is the agent's choice, choosing steps, the agent's own tools and bringing leads into the run, judging beside the rules' verdict, the agent's verdict and new labels, the free answer |
| `reading-results.md` | What each script's result fields mean for the next step |
| `evidence-for-agents.md` | Claims, targets, kinds, caps and strengths, citations, families, origins, quotes, gate items, merges, recipes, refusals, violations and warnings |
| `observation-checklist.md` | What to look at in the picture, cutting crops, the sun vocabulary, what an observation can show |
| `claims-method.md` | Claims mode, for a text: every step in full with its commands, neutral claims and spans, lateral reading (SIFT), queries, comparing page texts, evidence and strengths, reading a fact-check and its rating class, the report, the open mode's labels for a text, what not to do |
| `detector-plugins.md` | Local AI-image detector plugins and their manifest (for the person who installs one) |
