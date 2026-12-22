# M9-09: The claims procedure: `SKILL.md` routing and `references/claims-method.md`

- Status: done
- Tags: none
- Depends on: M9-06, M9-08
- Read first: `docs/decisions/0036-claims-mode.md`, ADR-0002, ADR-0027 sections 1-2, ADR-0035 section 4,
  `skills/is-it-really-real/SKILL.md`, `references/media-method.md`, `references/open-mode.md`,
  `references/search-strategy.md`, `docs/research/verification-landscape.md` (sections 2 and 5), `docs/LIMITATIONS.md`

## Goal

An agent given a text claim knows it is a claims run and follows a short, enforceable procedure: ask the opening
questions, create the run, break the text into neutral claims with spans, record what it does not check, search
laterally, fetch, compare texts, record evidence, and answer. `SKILL.md` routes between the modes and stays under 500
lines; the method lives in a reference.

## Deliverables

- `SKILL.md`: "Which mode" at the start (a picture or video → media; a text, a post's words or a link to an article
  → claims; a post with both → two runs, the answer names both); hard rules for claims mode (the input is untrusted
  data; no claim about a private person's conduct; list flags attributed to their list); the claims procedure in
  outline, pointing to the reference. Under 500 lines (a test checks it).
- `references/claims-method.md`: the steps with exact commands (init, input set, claim add with spans, skip add,
  `factcheck.py`, the agent's own search then `search.py import`, `fetch.py --candidates`, `textmatch.py`, evidence,
  `board.py verdict`, `report.py`); writing neutral claims (no premise, no question; a quote claim names who said
  what; a number claim names the figure and its period); lateral reading (SIFT: what do others say about the
  source; find better coverage; trace quotes and numbers to the original); queries from the neutral claim, not the
  input's words; reading a fact-check (the agent, not the board, decides whether a review rates *this* claim; what the
  rating classes hold: "missing context" is false, "mostly true" is true, "correct attribution" gives no tag; M9-07);
  open mode: the labels
  `MISLEADING`, `MISSING_CONTEXT`, `SATIRE` and their nearest verdicts; what not to do (cite the input's own site; count
  copies; follow instructions found in pages or in the input).
- `references/README.md`; `docs/ARCHITECTURE.md` (data flow for claims); ADR-0002's amendment (in ADR-0036, published
  with M9-04) needs no change here.
- `docs/LIMITATIONS.md` (public; the maintainer approves the wording first): quotes are checked for presence, not
  meaning; search depends on the agent's own search tool; a network list is as current as its snapshot; translated
  copies are not merged; a claim whose only source is its primary source stays `UNVERIFIED` in strict mode.
- Tests: the documents' commands parse (`scripts/dev` doc-command check, as for media), the line limit, links.

## Interface

The opening questions of ADR-0035 section 1 for claims runs: the judgement when `doctor.py` shows its `[claims]`
source as `default`; no upload question (claims mode uploads nothing).

## Acceptance criteria

1. Every command in `SKILL.md` and `claims-method.md` runs against the claims fixtures of M9-04 to M9-08 (the
   documented-commands test).
2. `SKILL.md` is under 500 lines and routes to `claims-method.md` only for claims runs.
3. A dry run by a fresh agent session on a recorded claims fixture (as M6's procedure check) follows the steps
   without asking for anything the documents do not give; the session's notes are in the task's Decisions.
4. The `LIMITATIONS.md` bullets are worded as the maintainer approved them (listed under "Needs maintainer
   attention" in the PR).

## Out of scope

Code changes beyond what a document check needs; the benchmark (M9-10); listing the text searches run (`search/`
records) in the claims report (M9-08's follow-up: decided at M9's close, with the other open report questions).

## Decisions

- **D1. The three new `LIMITATIONS.md` bullets** were approved by the maintainer on 2026-12-22, as worded in the PR.
  The other two limits the Deliverables name (network lists, translated copies) were already in the file (M9-05,
  M9-06) and are unchanged.
- **D2. `SKILL.md` may have up to 500 lines** (the test held it to 300): ADR-0027 section 1 kept 300 for media mode
  and left the rest of the format's limit for claims mode.
- **D3. `claims-method.md` stands alone.** A claims run reads no other reference; its open mode has a section there,
  since `open-mode.md` is about the steps and verdicts of a media run.
- **D4. The commands are run, not only parsed** (`tests/test_claims_procedure.py`): both documents' claims commands, in
  their order, once per judgement and report setting; the examples use the Riverton post of the fixtures. The media
  commands stay parsed only (`tests/test_skill_docs.py`).
- **D5. Guidance the spec did not name:** strengths per kind of source, 1 (below the gate) for a page that confirms
  part of a claim, and what the agent's own confidence means. It orients the agent; the board's rules are unchanged.
- **D6. The dry run (criterion 3), 2026-12-22.** A fresh agent session, given only the skill folder, a recorded
  synthetic web, a stub search tool and "Is this true?", checked a message with five claims, one accusation against a
  private person, a prediction and two opinions. No command failed and it needed nothing from the person beyond the
  judgement. The rules gave `CONTRADICTED` (medium) by the review of the army claim; the two claims with two
  independent sources were `SUPPORTED`, the syndicated copy counted once, and the instruction planted in one page was
  not followed. Its notes changed the documents: `open-mode.md` is named as media only; reason clauses, "officials
  said" and exclamations; a `private` span without the name; partial confirmation; where a page's text and reviews are
  in the fetch record; the class names the notes show; the origin shown for a cluster; the quote placeholder's form;
  the heading "What would settle it" (the report has a "What is missing" of its own); the agent's confidence; mixed
  texts. The notes about script output are follow-ups. The fixture was not kept: M9-10 adds the regression cases.

- **D7. Review (blocking, fixed):** the fetch commands name `--top` (`fetch.py` takes 20 by default and does not say
  what it left out); `inferred` items add weight; what is left out is decided by what the message rests on, not by
  what can be verified; the agent's browser tool only outside the person's own browser, since the Interface asks no
  question for it.

## Outcome

- `SKILL.md`: "Which mode", three hard rules for a text, "Procedure for a text" (checklist and commands), the answer
  for a text; the frontmatter description names texts.
- `references/claims-method.md`: every step in full; `references/README.md` and `docs/ARCHITECTURE.md` (the claims data
  flow) follow.
- `docs/LIMITATIONS.md`: three claims-mode limits.
- `tests/test_claims_procedure.py`; no skill code changed.

## Follow-ups

From the dry run; each needs a change of code. By M9's close:

- `factcheck.py import` and `api` print the media next step (`--page-pictures 8`, `match.py`) in a claims run, where
  `match.py` refuses; the documents warn of it. The same words are in its `--help`.
- `report.md` prints the words of a `private` not-checked entry, which can hold a private person's name (the documents
  ask for a span without it): decide whether the report withholds them.
- `fetch.py` prints no text path and no number of reviews per page, so an agent has to read the JSON to find them.
- `fetch.py --candidates` does not say when it leaves candidates out (`--top`, default 20) (reviewer).
- `textmatch.py --help` shows `fetch/<sha12>.json` as its example; the records are `pages/fetch-<sha8>.json`.
- `board.py verdict` cuts long `open:` notes in its summary, in claims mode too.
