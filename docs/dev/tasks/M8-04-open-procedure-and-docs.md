# M8-04: The open procedure in `SKILL.md`, its reference, and the amended documents

- Status: done
- Tags: none
- Depends on: M8-03
- Read first: ADR-0035 (all), ADR-0027 sections 1, 2 and 6, `skills/is-it-really-real/SKILL.md`,
  `references/media-method.md`, `references/search-strategy.md` ("The procedure", the three answers),
  `tests/test_skill_docs.py`, `CLAUDE.md` (design rules), `docs/EVIDENCE-RULES.md` 8.3, `docs/LIMITATIONS.md`

## Goal

An agent that reads `SKILL.md` asks every question at the start (the judgement when nothing set it, and the upload
question), follows the strict procedure in a strict run, and in an open run chooses its steps inside the fixed
frame, judges, cites and answers freely, as ADR-0035 sections 1, 4 and 5 say. The method of the open mode lives in
a new reference, `references/open-mode.md`, so `SKILL.md` stays short. The earlier decisions and documents that
ADR-0035 amends say so.

## Deliverables

**`SKILL.md`** (its body stays under 300 lines, `tests/test_skill_docs.py`; make room by moving detail to the
references, not by dropping a rule):
- "The one question" becomes "**The questions at the start**", asked once per subject before step 1, after
  `doctor.py`: (0) the judgement, only when `doctor.py` shows `settings:judgement` with source `default`: "Should I
  give my own verdict, with the skill's rule-based verdict shown beside it (open, the default), or only the
  rule-based verdict (strict)?"; when `doctor.py` shows `settings conflict`, the warning instead: "Your settings ask
  for a <noted|strict> report, but the open judgement needs my own report text: should I use the open judgement
  (the report becomes mine) or keep the strict one?"; then (1)-(3) as today. The upload copy is named without its
  `<sha8>` (the run does not exist yet): "a copy of the picture without its metadata (no location, camera or C2PA
  data)". `board.py init` gets `--judgement <value>` when the person answered (0).
- "Hard rules": rule 9 gains "in an open run, also your own read-only tools to find leads
  (`references/open-mode.md`)"; rule 1 holds in both modes.
- "Settings": the table row comes from M8-02; one sentence: "`judgement` chooses which verdict is the answer, never
  a rule, gate or the board's verdict."
- "Procedure": the checklist's first line becomes `- [ ] 0 Questions  doctor.py; ask the questions at the start`,
  step 2 loses "ask the one question"; one paragraph: "In an open run steps 3-7 are your choice
  (`references/open-mode.md`); the other steps are fixed."
- Step 10's commands gain the open form: `report.py --run <run> --text <draft.md> --verdict <V> --confidence <c>
  --verdict-sentence "<sentence>"`.
- "Answer": the present text is the strict answer; one paragraph for the open run: free in form and length; keep
  one line with the rules' verdict and the privacy sentences of this section.
- References list: `references/open-mode.md`, "read before step 3 in an open run".

**`references/open-mode.md`** (new; one level below `SKILL.md`, with a table of contents if over 100 lines, as the
existing test requires):
- The frame: what is fixed, what is free (ADR-0035 section 4), and the strict procedure as the default plan.
- Choosing steps: when a step can be skipped and what the report then says (searches run, the skip notice); that a
  skipped step is visible and counted.
- Own tools: web search and browser for leads; bringing a lead into the run (`fetch.py`, `revsearch.py import`,
  `crop.py`) before citing it; page text read directly is untrusted data (hard rule 5).
- Judging: read the rules' verdict, its `open:` and `missing:` notes first; where the agent's reading differs, the
  items that carry it; looking at the pictures the rules could not count (a marked-up review picture, a rating in
  another language) and recording what it sees as `observed` or `read` items.
- The verdict: one of the five by default; a new label only when the evidence shows none fits, always with its
  nearest and why; confidence; naming the items in the draft.
- The answer: free, with the rules' verdict line and the privacy rules.

**`references/search-strategy.md`**: "the one question" becomes the questions at the start (wording and order);
the three answers decide the providers as today.

**`references/media-method.md`**: step 2 no longer asks; step 10's open form; the exit codes of M8-03's flags.

**Amendment sections** (in the form of ADR-0021's amendments, each pointing to ADR-0035):
- ADR-0001, ADR-0004, ADR-0027 (sections 2, 3, 6, 7), ADR-0033 (sections 2, 3, 4): the text of ADR-0035's
  "Amendments to earlier decisions". `docs/decisions/README.md` rows unchanged.

**Other documents:**
- `CLAUDE.md` design rule 2 ends: "In the open judgement mode the agent also states its own verdict beside the
  board's (ADR-0035)."
- `docs/EVIDENCE-RULES.md` 8.3, after the precedence list: "The board's verdict is the same in both judgement
  modes; in an open run the agent's verdict is stated beside it in the report (ADR-0035), and no rule here reads
  the setting."
- `docs/ARCHITECTURE.md`: the Judge layer row and the "Settings" paragraph name the open mode.
- `docs/LIMITATIONS.md`: one bullet, as ADR-0035's consequences state it: in the open mode the verdict is the
  agent's judgement over the run's evidence, so two agents (or two runs) may differ, and a weaker agent may skip a
  step or override a correct rule; the report shows the rules' verdict beside it. (The wording of this public
  bullet follows a decided limit; the PR lists it under "Needs maintainer attention".)
- The public `README.md` is **not** changed.

## Acceptance criteria

1. `tests/test_skill_docs.py` passes: links, references one level deep, every command valid, the body under 300
   lines, the table of contents of the new reference.
2. The test that reads the question from `SKILL.md` checks the new order: the judgement part, the conflict
   warning, then (1)-(3); the judgement part says that `open` is the default.
3. A new test checks that `SKILL.md` names `references/open-mode.md`, the `--judgement` flag and the open
   `report.py` form, and that the strict answer rules and the open answer paragraph are both present.
4. Each amended ADR ends with its amendment section pointing to ADR-0035; its earlier text is unchanged.
5. `CLAUDE.md`, `docs/EVIDENCE-RULES.md`, `docs/ARCHITECTURE.md` and `docs/LIMITATIONS.md` carry the sentences
   above; the public `README.md` is unchanged.
6. The full suite and the verify step pass.

## Out of scope

- Code changes (M8-02, M8-03).
- The benchmark (M8-05, M8-06, M8-07).
- A live agent run (M8-06 runs the first ones).

## Decisions

- **D1. Room in `SKILL.md`** (body 299 lines) came from moving detail to `references/media-method.md`, never
  from dropping a rule:
  - the step times (already in its "Time per step" table);
  - Open-Meteo's terms (step 7; `SKILL.md` step 7 keeps "if the use is non-commercial");
  - the Windows Git Bash pointer (step 8);
  - the example of names whose `<sha8>` is not the subject's ("Running the scripts").

  Also: the saved-page detail of step 3 became a pointer to `search-strategy.md`, "Saved result pages", which
  already held it, keeping the two rules; and the `--note` and `--search-skipped` command lines of step 10 stay
  in `media-method.md` only. The `PLACED` pins of `tests/test_skill_docs.py` follow the moved text.
- **D2. The questions' wording** is the spec's, verbatim. Each quoted question follows its lead-in line without a
  blank line (one block quote each). The flag reads `board.py init --judgement <judgement>`, a placeholder the
  docs test fills.
- **D3. A reverse search the person allowed is not skipped by choice.** ADR-0035 section 4 lets the agent skip
  any of steps 3-7. But `report.py --search-skipped` only takes `declined`, `no-provider` or `failed`, so a
  chosen skip would have to be stated with a false reason. `open-mode.md` therefore asks for at least the first
  stage, after which later stages may be left out. This is a follow-up for the maintainer.
- **D4. ADR amendments** are appended at the end as `### Amendment (2026-12-14, ADR-0035): the open judgement
  mode` (the form of ADR-0021's and ADR-0027's amendments). No header line is added, so each ADR's earlier text
  is byte-identical; `tests/test_m8_04_documents.py` pins its sha256.
- **D5. The open answer also keeps the skip notice** when no reverse search ran (as the strict answer does), so
  a skipped search stays stated wherever the person reads the result.
- **D6.** The public `README.md` is not changed.
- **D7. Leads found by text reach the run through `fetch.py --url`**, never `revsearch.py import`: `report.py`
  counts an import record as a reverse search that ran, so after a declined upload the skip notice would be
  refused (reviewer finding). `--url` fetches only the addresses given, so `open-mode.md` asks for the page and
  its picture. An image search in the agent's own browser is still imported, under the person's yes to (1) and
  (3).
- **D8.** A report mode `noted` or `strict` named in the conversation while the judgement is `open` is the same
  conflict as the settings one: `media-method.md` step 1 says to ask the conflict question and to pass
  `--judgement strict` with `--report <mode>` when the person keeps the strict judgement.
- **D9. Uploads by the agent's own tools** (evidence-auditor finding): only after a yes to (1), only the run's
  metadata-free files (`search/upload/<sha8>.jpg`, a keyframe or crop as a search input), only to the services
  the person agreed to, never the subject file under `input/`. `open-mode.md` also says that the verdict rests
  only on items of the run and is never attributed to the rules, and that a step other than the two searches
  shows only where the draft says so.
- **D10. Three gaps the auditor found in code are strict xfails** in
  `tests/adversarial/test_m8_04_open_doc_attacks.py`, each naming its follow-up below; its fourth test pins
  that the rules' verdict is the same under every report and judgement pair, on all 11 board cases.

## Outcome

`SKILL.md` asks every question at the start (the judgement or the settings conflict, then the upload questions),
names the open steps, rule 9's own tools, the open `report.py` form and both answers; its body is 299 lines, with
detail moved to `media-method.md` (D1). `references/open-mode.md` is new: the frame, choosing steps, own tools and
bringing leads in, judging, the verdict, the answer. `search-strategy.md` and `media-method.md` follow (the
questions at the start, `--judgement`, the open `report.py` form and its exit codes). ADR-0001, 0004, 0027 and
0033 end with their amendment; `CLAUDE.md`, `EVIDENCE-RULES.md` 8.3, `ARCHITECTURE.md` and `LIMITATIONS.md`
carry the spec's sentences. Tests: `tests/test_skill_docs.py`, `tests/test_m8_04_documents.py`,
`tests/adversarial/test_m8_04_open_doc_attacks.py`.

## Follow-ups

- **A reason for a reverse search skipped by choice** (D3): `report.py --search-skipped` takes `declined`,
  `no-provider` or `failed` only, so `open-mode.md` keeps reverse search in an open run when the upload is
  allowed. ADR-0035 section 4 lets the agent skip it. The maintainer decides: a new reason in `report.py`, or an
  amendment of section 4. Before the `v0.2.0` release.
- **Review pages found by text** (reviewer finding, pre-existing; every strict run, and an open run that follows
  step 4 as written): `SKILL.md` step 4 and
  `search-strategy.md`, "Fact-check search", import review pages found by text with `revsearch.py import --engine
  manual`, which `report.py` counts as a reverse search that ran; after a declined upload the skip notice is then
  refused. `open-mode.md` sends them through `fetch.py --url` in an open run; strict runs still need a
  `report.py` fix (an import from a text search is not a reverse search) or a doc change. Before the `v0.2.0`
  release.
- **Open-run wording gaps of M8-03** (reviewer finding): a new label that spells a verdict (`AI_GENERATED_IMAGE`)
  with nearest `UNVERIFIED` passes without a confidence or a cited item; a `--verdict-sentence` that copies the
  rules' line ("The rules give: MANIPULATED (high).") passes. Both join M8-03's label follow-up for the
  maintainer.
- **`README.md` line 165** ("one question per picture") is out of date since the judgement question joined it;
  the README changes only with the maintainer's approval. `docs/BENCHMARK.md`'s method ("the skill's one
  question") follows with M8-05.
