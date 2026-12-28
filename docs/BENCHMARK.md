# Benchmark

How well does the skill reach the verdict of a published fact-check, run by an agent that has only
the installed skill? This page gives the method, the outcomes, the declared limits, how to
reproduce a score, and the results. The design is recorded in
[ADR-0033](decisions/0033-benchmark-and-release.md) (sections 1 to 4).

## What it measures, and what it does not

- **It measures** whether a fresh agent session that follows `SKILL.md` gives the verdict that a
  published fact-check's rating implies, on items it has never seen, with no API key set.
- **It does not measure** whether the skill is right where no fact-check exists, how it does on
  the keyed path (Cloud Vision, TinEye, the Fact Check Tools API: covered only by the earlier
  keyed validation runs, `docs/VALIDATION.md`), or how good the report's wording is. A `pass`
  says that the cited evidence met the rules and agreed with the fact-check, not that the
  evidence proves the media genuine or false.
- **The set is small.** Twelve held-out items give wide intervals: even 12 passes out of 12 give
  a 95 % interval of 76 % to 100 %. The numbers are a first public measure, not a ranking.
- **Cost and time are indicative only.** A run's step times include the agent's own reading and
  the person's answers.

## The set

This section describes set `v1`, of pictures and videos. Sets `v2` and `v3` hold texts ("Claims items", below).

- **Items by reference.** Each item is `cases/bench-<split>-<NNNN>/case.json`: the circulating
  media's URL and SHA-256, the public post's text, language, region and date, the prompt a run
  starts from, the fact-check links with the rating as shown, the expected verdict, and the known
  limits declared before the run (format: `cases/README.md`, "Benchmark items"). No media, page or
  recording is stored in the repository: they belong to third parties.
- **Two splits, never added together.**
  - The **held-out set** (`held`): 12 items, 4 out of context, 3 AI-generated, 2 edited, 2
    videos and 1 genuine, from fact-checks published in the 12 months before selection, in at
    least 3 languages and 3 regions. None was used to build or tune the skill.
  - The **development set** (`dev`): the 8 items of the earlier end-to-end validation (M6-05),
    which shaped the fixes that followed, plus optionally a ninth. It is reported apart and never
    in the headline.
- **Frozen before any run.** The items are chosen by topic before anyone looks at how hard they
  are and committed in one change with `cases/bench-set.json`, which lists each item's ID and the
  SHA-256 of its `case.json`. An item is never edited after its run; a correction becomes a new
  item. `scripts/dev/bench_case.py check` verifies the items and the hashes.
- **Eligibility.** Published fact-checks only; no private individuals, minors or graphic content
  as subjects; account handles and names of private people in the post's text are replaced by
  `[account]`. An item whose only public address is a private individual's account is not
  eligible.
- **Item conventions** (set `v1`, decided while it was drafted):
  - **The prompt** names a neutral file (`items/H01.jpg`, `items/D01.png`), then says where and
    when the media was posted and quotes `post.text` ("Is this real? items/H01.jpg" / "It was
    posted on <platform> on <date> with this text: ..."). For an outlet's gallery or a file page,
    its title and caption stand for the post; a date known only to the month stays so. It holds no
    fact-check, rating or conclusion, no address and no `@`.
  - **Nothing the post does not say**, with one exception: for a genuine item, the claimed time
    and place may come from the source the post names (bench-held-0012: the press agency's
    caption), since without them `AUTHENTIC` is almost out of reach (decided by the maintainer on
    2026-12-03).
  - **Development items** keep the prompt of the earlier validation they come from, with the file
    name changed.
  - **`post.text` is verbatim**, except: an `@` inside a word is written `[@]` (the handle check);
    a long post is quoted from its opening, where the claim is, with the cut marked `[…]`; a label
    added to the caption after the rating (such as "FAKE NEWS") is left out, since it gives the
    answer away. The item's `notes` state each such change.

## Expected verdicts

The expected verdict comes from the fact-check's rating, never from the skill's own result:

| The review says | Expected verdict |
|---|---|
| out of context, miscaptioned, false context, old footage | `OUT_OF_CONTEXT` |
| AI-generated | `AI_GENERATED` |
| altered, edited, doctored | `MANIPULATED` |
| genuine, with a known time and place | `AUTHENTIC` |

`UNVERIFIED` is never expected. An item whose review supports two verdicts (an AI picture shared
as a new event) names one expected verdict and lists the other under `also_correct`.

## How a run is made

- **One fresh agent session per item**, in a work folder outside the repository that holds only
  the installed skill at the frozen commit, with `IRR_COMMAND_LOG` set to keep the call order.
- **Keyless, with a person at the screen.** No API key is set, so a run measures the path most
  users have: Bing and Google Lens in a local browser window and fact-check search links. The
  person answers the skill's one question with yes to all three parts (the upload, being at the
  screen for a Google check, the agent's own browser tool) and solves any puzzle. Nothing in
  `SKILL.md` changes for the benchmark.
- **The judgement mode.** Set `v1` was run on a build from before the judgement setting, whose
  one question had these three parts. A build with the setting (ADR-0035) also asks the
  judgement at the start, unless the agent's settings give it; the run records its mode, and an
  open run is scored twice ("Open runs, labels and spread" below). Runs of each mode or agent go
  in their own labelled directory.
- **The prompt** is the one in the item's `case.json`, in the post's language.
- The development items run after the held-out ones.

## Outcomes

`scripts/dev/score_benchmark.py` reads each run's `report/verdict.json` and gives one outcome per
item:

| Outcome | Meaning | Scored |
|---|---|---|
| `pass` | the verdict is the expected one | yes |
| `pass_also` | the verdict is listed in the item's `also_correct` | yes |
| `miss` | the verdict is `UNVERIFIED`: the evidence the run found did not decide | yes |
| `wrong` | any other decided verdict | yes |
| `invalid` | the run's verdict is missing, cannot be read, or is not current (the board or a cited file changed after the verdict was written: the check `report.py` makes), the item has two runs, or a claims run checked another text than its item's | no |
| `not_run` | no run of the item was made; never counted as a miss | no |

`wrong` is the number that matters most: the target is none, and every `wrong` result leads to a
fix task. A `miss` is the skill declining to decide, which it is designed to do when the evidence
falls short.

**Rates**, over the scored runs (`pass`, `pass_also`, `miss`, `wrong`) of one split or one kind:

- **decided**: (`pass` + `pass_also` + `wrong`) / scored;
- **correct**: (`pass` + `pass_also`) / scored;
- **wrong**: `wrong` / scored.

Each comes with its 95 % Wilson score interval, which stays inside 0 to 100 % and is honest
about small counts.

### Open runs, labels and spread

A run made in the open judgement mode (ADR-0035; its board records `judgement` `open`) holds two
verdicts: the rules' in `report/verdict.json` and the agent's own in `report/report.json`
(`agent_verdict`). The scorer scores such a run twice:

- **`rules`**: the outcome above, from the rules' verdict, exactly as for a strict run;
- **`agent`** (`agent_outcome`): the same outcomes, from the agent's verdict. A label of the
  agent's own (one the verdict model has not got) is scored by the existing value it names as
  nearest (`agent_nearest`). The agent's record counts only when `report/report.json` is the file
  `report.py` last recorded (its latest line in the run's output ledger, the same bytes) and was
  made from the current rules' verdict; otherwise the agent outcome is `invalid` with the reason
  (for example "report/report.json was made from another verdict than the current one: run
  report.py again"), while the rules' outcome stands. When the rules' verdict is not current,
  both are `invalid`.

  Like the board's own check (`docs/EVIDENCE-RULES.md`), the ledger catches a report changed by
  accident or by hand, not a determined forger: a run directory scored from someone else is
  trusted as far as its maker is.

A strict run has no agent outcome. The agent's outcome is the agent's judgement compared with the
fact-check, not a measure of the rules, and the two are reported side by side, never added.

**Labels.** `--runs` may be given more than once, each as `DIR` or `LABEL=DIR`. The label names
the agent (and model, and mode or setting) that made the runs, and is chosen by whoever runs the
benchmark: 1 to 40 of `a-z`, `0-9`, `.`, `_`, `-`, starting with a letter or digit, each label
once. At most one directory may be given without a label; it is labelled `run`.

**Output.** One unlabelled directory that holds no open run gives `irr.benchmark/1` and the
tables of "Results" below, unchanged. Any other input gives `irr.benchmark/2`:

- each item row gains `label`, `judgement`, `agent_verdict`, `agent_nearest`, `agent_new_label`,
  `agent_confidence`, `agent_outcome`, `agent_reason` and `differs` (the agent's verdict is not
  the rules', or is a label of its own);
- totals and misses per label and split, by `rules` (every item) and by `agent` (that label's open
  runs only), with the same rates and intervals;
- `disagreements`: every open run whose verdicts differ, with both verdicts and both outcomes;
- `spread`, with two or more labels: per item, each label's verdict (the agent's nearest of an
  open run, or the rules' verdict of a strict run, marked "(rules)" in the Markdown; none when
  the run is missing or does not count) and the number of distinct values. The spread says how
  far the agents agree on an item, not which of them is right.

The Markdown gives one table per label and split, the totals with a "Scored by" column, and the
sections "Disagreements" and "Spread".

### Claims items

An item can also be a text (claims mode, [ADR-0036](decisions/0036-claims-mode.md) section 9): its
`case.json` says `"mode": "claims"`, holds no media, and a run starts from the item's `prompt` alone
(format: `cases/README.md`, "Claims items"). No claims item is in set `v1`; set `v2`
(`cases/bench-set-v2.json`) holds the ten of the claims pilot, and set `v3`
(`cases/bench-set-v3.json`) the eight of the pilot of the extended claims mode (both below).

- **The expected verdict** is `CONTRADICTED` or `SUPPORTED`, never `UNVERIFIED`. For kind
  `fact_checked` it comes from the fact-check's rating of the claim; for kind `primary_source`, a
  true claim taken from a primary source, it is `SUPPORTED`, and the item names that source. There
  is no `also_correct`: each of the two verdicts denies the other.
- **The outcomes** are those above on the three claims verdicts: `pass`, `miss` for `UNVERIFIED`,
  `wrong` for the opposite verdict. An open run is scored twice, the agent's own label (such as
  `MISLEADING`) by its nearest verdict.
- **A run must be of its item's mode.** A media run of a claims item, or the reverse, is `invalid`.
- **A run must check its item's text** (M11-06). A run whose input holds other words than the post's
  text (another item's text, a text cut short, a whole fetched page) is `invalid`. Case, spacing,
  emoji, the placeholder `[account]` and punctuation do not count, except currency signs, `%`, a
  `+` or `-` directly before a figure, and `. , : / -` directly between two digits (so `2025-2026`
  and `2025 - 2026` differ). The words of the prompt may stand around the text, since a run starts
  from the prompt.
- **Never added together.** A set may list items of both modes, and one call scores them. The output
  is then `irr.benchmark/3`: as `irr.benchmark/2`, with each row's `mode` and `sources`, and the
  totals and misses of each mode apart. `disagreements` and `spread` are per item and cover both. A
  set without claims items gives the output it gave before.

A `SUPPORTED` that passes says that independent sources state the claims as the fact-check or the
primary source does; it does not say that the text as a whole is fair or complete.

## Known limits

An item may declare limits from a closed list before it is run, never after. Misses are reported
in total and grouped under each declared limit (an item with none falls under `none`), so a known
gap is measured rather than hidden. A declared limit does not change the expected verdict.

| Known limit | The item's situation |
|---|---|
| `video-no-clean-frame` | a video whose reviews show only annotated screenshots or collages, so no review picture can be matched to a frame; it still expects the fact-check's verdict, and its `UNVERIFIED` is a miss under this limit |
| `review-refuses-fetch` | the review page refuses automated fetching |
| `rendition-mismatch` | the circulating file is another rendition (crop, re-encode, other cut) than the one the review shows |
| `colour-shifted-original` | the earlier original is known only in shifted colours |
| `no-earlier-copy-online` | no earlier copy of the file is known to be online |
| `review-in-other-language` | the review is in another language than the post |
| `single-primary-source` | claims items only: no source but the primary one is known to state the claim, and `SUPPORTED` needs two independent origins |

A claims item may declare `review-refuses-fetch`, `review-in-other-language` and
`single-primary-source`; the other limits are about pictures and videos.

## What is published

- **The headline is the first run on the frozen build**, held-out set only.
- Fixes that the run leads to are re-measured offline from the recorded runs and shown beside
  the headline as "after fixes on this set", marked as tuned on it.
- The development set is shown apart.
- A **baseline without the skill** (the same file and prompt to a fresh assistant without the
  skill) is reported as agreement with the fact-check, not scored with the same outcomes: a plain
  answer carries no file-backed evidence.
- **The runs are not committed.** They hold third-party pages and media. They stay on the
  maintainer's machine; the synthetic regression cases in `cases/` keep the offline replay role.

## Reproducing a score

The runs cannot be shared, but a score can be reproduced with your own copies of the media:

1. Check out the commit the results name, and check the set:
   `uv run python scripts/dev/bench_case.py check`.
2. Install the skill at that commit into a work folder outside the repository (`docs/INSTALL.md`, or
   the "Quick start" of `README.md`), with no API key set.
3. For each item, fetch the file at `media[].url` and check that its SHA-256 equals
   `media[].sha256` (a different file is a different item). Start one fresh agent session per
   item in the work folder, give it the file and the item's `prompt`, and answer the skill's
   question as above.
4. Collect the run directories (`irr-runs/<run-id>/` in the work folder) into one directory:
   rename each to its item ID (`bench-held-0001`), or keep its name and add `item.txt` holding
   the item ID. Optionally add `skill-commit.txt` holding the commit.
5. Score them:

   ```bash
   uv run scripts/dev/score_benchmark.py --set cases/bench-set.json --runs RUNS_DIR --split held --out bench.json --markdown bench.md
   ```

   Runs of several agents, or open runs, are scored together by labelling each directory
   ("Open runs, labels and spread" above):

   ```bash
   uv run scripts/dev/score_benchmark.py --set cases/bench-set.json --runs model-a=RUNS_A --runs model-b=RUNS_B --split held --out bench.json --markdown bench.md
   ```

   The scorer only reads the runs: it makes no network call and starts no agent. Its output is
   deterministic for the same runs. Live searches and pages change over time, so a new run may
   differ from the published one.

## Results

The first run of set `v1` on the frozen build, M7-06 (2026-12-03 to 2026-12-07).

- **Build:** skill commit `a513128`, installed with `npx skills@1.9.1 add ... --copy` into a work folder that held
  only the skill; every run's skill copy equal to that commit's folder. Set SHA-256
  `81b968d0e612636f9f38c436fb832cc1f04c89e41b2fde6118fc27a66f353035`.
- **Runs:** one fresh Claude Code session per item (model `claude-opus-5-5`), on Windows 11 with Chrome, no API key
  set, the person at the screen answering the skill's one question with yes to all three parts. All 21 items ran;
  every item file matched its `media[].sha256`. The skill started by itself in every session.
- **Agents:** the runs were made with Claude Code. The install check also ran the skill in Codex (one run of a
  synthetic test picture, which reached its verdict and report); Gemini CLI installed and started but did not finish
  a run (its free-tier quota ran out). Other agents are not measured here.
- **Linux:** the twelve held-out runs were replayed offline on Linux: the same verdicts, match classes and earliest
  copies. The keyframes of the two videos differed between the ffmpeg builds (other `change` and `fill` frames;
  the verdicts held because the replay matched against the cited keyframes); fixed since, see "After fixes on this set".

### Headline: the held-out set

Set `v1` (frozen 2026-12-03, sha256 `81b968d0e612636f9f38c436fb832cc1f04c89e41b2fde6118fc27a66f353035`); skill commit(s): `a513128`.

| Item | Kind | Expected | Also correct | Verdict | Confidence | Outcome | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|
| bench-held-0001 | out_of_context | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/04/fact-check-photo-or-droopy-eye-trump-not-just-released.html>) |
| bench-held-0002 | out_of_context | OUT_OF_CONTEXT | - | OUT_OF_CONTEXT | medium | pass | FACTCHECK_MATCH, FACTCHECK_MATCH | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/03/fact-check-image-of-netanyahu-shaking-hands-with-idf-soldiers-is-not-from-march-2026.html>) |
| bench-held-0003 | out_of_context | OUT_OF_CONTEXT | AI_GENERATED, MANIPULATED | UNVERIFIED | none | miss | - | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/05/fact-check-image-of-crowds-does-not-show-unite-the-kingdom-rally-in-london-on-may-16-2026.html>) |
| bench-held-0004 | out_of_context | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | review-refuses-fetch | [Africa Check](<https://africacheck.org/fr/fact-checks/meta-programme-fact-checks/faux-ces-images-ne-montrent-pas-larrivee-du-front-patriotique-pour-la-liberation-au-niger>) |
| bench-held-0005 | ai_generated | AI_GENERATED | OUT_OF_CONTEXT | UNVERIFIED | none | miss | - | - | [BOOM](<https://www.boomlive.in/fact-check/ai-image-of-narendra-modi-amit-shah-passed-off-as-old-photo-32067>) |
| bench-held-0006 | ai_generated | AI_GENERATED | - | AI_GENERATED | high | pass | ORIGIN_AI | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/06/fact-check-fake-photo-labeled-with-recycled-caption-bengali-woman-carrying-a-british-merchant-and-dated-1903-was-made-with-openai-tools.html>) |
| bench-held-0007 | ai_generated | AI_GENERATED | OUT_OF_CONTEXT | UNVERIFIED | none | miss | - | review-in-other-language | [The Quint (WebQoof)](<https://www.thequint.com/news/webqoof/ai-generated-image-viral-as-real-photo-of-world-leaders-at-2026-brics-summit-fact-check>) |
| bench-held-0008 | edited | MANIPULATED | AI_GENERATED | UNVERIFIED | none | miss | - | - | [CORRECTIV.Faktencheck](<https://correctiv.org/faktencheck/2026/02/17/bild-von-friedrich-merz-und-jeffrey-epstein-ist-gefaelscht/>) |
| bench-held-0009 | edited | MANIPULATED | - | MANIPULATED | medium | pass | FACTCHECK_EDIT | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/07/fact-check-doctored-trump-pic-exaggerates-face-wrinkles-makes-him-paler.html>) |
| bench-held-0010 | video | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | review-refuses-fetch | [Africa Check](<https://africacheck.org/fr/fact-checks/meta-programme-fact-checks/guerre-iran-etats-unis-video-hors-contexte>) |
| bench-held-0011 | video | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | - | [PolitiFact](<https://www.politifact.com/factchecks/2026/jun/08/tweets/philippines-earthquake-old-video/>) |
| bench-held-0012 | genuine | AUTHENTIC | - | UNVERIFIED | none | miss | - | - | [CORRECTIV.Faktencheck](<https://correctiv.org/faktencheck/2026/08/11/keine-ki-foto-von-voigt-kretschmer-und-schulze-ist-echt/>) |

| Group | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 12 | 3 | 0 | 9 | 0 | 0 | 0 | 3/12 = 25 % (9-53 %) | 3/12 = 25 % (9-53 %) | 0/12 = 0 % (0-24 %) |
| kind `out_of_context` | 4 | 1 | 0 | 3 | 0 | 0 | 0 | 1/4 = 25 % (5-70 %) | 1/4 = 25 % (5-70 %) | 0/4 = 0 % (0-49 %) |
| kind `ai_generated` | 3 | 1 | 0 | 2 | 0 | 0 | 0 | 1/3 = 33 % (6-79 %) | 1/3 = 33 % (6-79 %) | 0/3 = 0 % (0-56 %) |
| kind `edited` | 2 | 1 | 0 | 1 | 0 | 0 | 0 | 1/2 = 50 % (9-91 %) | 1/2 = 50 % (9-91 %) | 0/2 = 0 % (0-66 %) |
| kind `video` | 2 | 0 | 0 | 2 | 0 | 0 | 0 | 0/2 = 0 % (0-66 %) | 0/2 = 0 % (0-66 %) | 0/2 = 0 % (0-66 %) |
| kind `genuine` | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) |

| Known limit | Misses | Items |
|---|---|---|
| none | 6 | bench-held-0001, bench-held-0003, bench-held-0005, bench-held-0008, bench-held-0011, bench-held-0012 |
| review-in-other-language | 1 | bench-held-0007 |
| review-refuses-fetch | 2 | bench-held-0004, bench-held-0010 |

**What the misses show.** No run gave a `wrong` verdict. In six of the nine held-out misses the run fetched a
review of the item (for 0004 and 0010 another fact-checker's, since the listed review refuses automated
fetching), but the review shows a marked-up version of the picture (a stamp, a label, a collage, or a screenshot of the
post), which the pixel comparison classes as a different picture, so the review's rating does not count as a
match. Two misses (0001, 0003) matched the review's picture, but its rating label ("Nothing New", "Predates It")
was not in the rating table (both labels were added to it after these runs; the results above are the runs as
made). The genuine item (0012) is an annotated screenshot of a news page: every claim about
it was supported, but a marked-up copy cannot trace its origin to the clean photo, so the verdict stayed
`UNVERIFIED`. The videos were the hardest kind: no review picture lined up with a frame.

### Development set (reported apart, never in the headline)

These items shaped the fixes before the freeze (eight from the M6 validation, and the item of backlog B-257).

| Item | Kind | Expected | Also correct | Verdict | Confidence | Outcome | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|
| bench-dev-0001 | out_of_context | OUT_OF_CONTEXT | - | OUT_OF_CONTEXT | medium | pass | EARLIER_COPY | review-refuses-fetch | [Mimikama](<https://www.mimikama.org/?p=429078>) |
| bench-dev-0002 | out_of_context | OUT_OF_CONTEXT | - | OUT_OF_CONTEXT | high | pass | EARLIER_COPY | - | [Maldita.es](<https://maldita.es/desinfo/20261028/imagen-muestra-un-el-tren-descarrilado-en-toledo-el-28-de-octubre-de-2026/>) |
| bench-dev-0003 | out_of_context | OUT_OF_CONTEXT | MANIPULATED | OUT_OF_CONTEXT | medium | pass | FACTCHECK_MATCH, FACTCHECK_MATCH | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/07/fact-check-image-trump-posted-as-retribution-against-iran-does-not-show-july-2026-us-bombing-its-june-2025-israeli-attack.html>) |
| bench-dev-0004 | ai_generated | AI_GENERATED | - | AI_GENERATED | medium | pass | FACTCHECK_AI | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/08/fact-check-fake-before-and-after-images-of-nepal-flood-damage.html>) |
| bench-dev-0005 | ai_generated | AI_GENERATED | - | AI_GENERATED | medium | pass | FACTCHECK_AI | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/02/fact-check-plane-fire-picture-after-cartel-leader-killing-is-ai-generated.html>) |
| bench-dev-0006 | edited | MANIPULATED | - | MANIPULATED | medium | pass | FACTCHECK_EDIT | colour-shifted-original | [Lead Stories](<https://leadstories.com/hoax-alert/2026/05/fact-check-its-an-edited-image-of-trump-not-original-ap-news-photo-showing-how-he-really-looked.html>) |
| bench-dev-0007 | video | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | rendition-mismatch | [PolitiFact](<https://politifact.com/article/2026/mar/02/these-videos-dont-show-us-strikes-in-iran-and-coun/>) |
| bench-dev-0008 | genuine | AUTHENTIC | - | AUTHENTIC | medium | pass | C2PA_CAPTURE, C2PA_CAPTURE | - | [Wikimedia Commons (no fact-check)](<https://commons.wikimedia.org/wiki/File:Penghu_July_13_Incident_Monument_01.jpg>) |
| bench-dev-0009 | video | AI_GENERATED | - | UNVERIFIED | none | miss | - | video-no-clean-frame | [Lead Stories](<https://leadstories.com/hoax-alert/2025/07/fact-check-bunnies-trampoline-video.html>) |

| Group | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 9 | 7 | 0 | 2 | 0 | 0 | 0 | 7/9 = 78 % (45-94 %) | 7/9 = 78 % (45-94 %) | 0/9 = 0 % (0-30 %) |
| kind `out_of_context` | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 3/3 = 100 % (44-100 %) | 3/3 = 100 % (44-100 %) | 0/3 = 0 % (0-56 %) |
| kind `ai_generated` | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 2/2 = 100 % (34-100 %) | 2/2 = 100 % (34-100 %) | 0/2 = 0 % (0-66 %) |
| kind `edited` | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |
| kind `video` | 2 | 0 | 0 | 2 | 0 | 0 | 0 | 0/2 = 0 % (0-66 %) | 0/2 = 0 % (0-66 %) | 0/2 = 0 % (0-66 %) |
| kind `genuine` | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |

| Known limit | Misses | Items |
|---|---|---|
| rendition-mismatch | 1 | bench-dev-0007 |
| video-no-clean-frame | 1 | bench-dev-0009 |

### Install check

| Agent | Installed with `npx skills add` | Found the skill | Ran it to a verdict and report |
|---|---|---|---|
| Claude Code | yes (`.claude/skills/`) | yes, by itself, in 21 of 21 runs | yes, 21 runs |
| Codex (codex-cli 0.174.0, Windows) | yes (`.agents/skills/`) | yes, by itself | yes, after starting it with a sandbox that may run processes and use the network |
| Gemini CLI | yes (`.agents/skills/`) | listed in its session context; the run made no tool call | not completed: the free-tier quota ran out |

The GitHub listing (`npx skills add mldll/is-it-really-real --list`) shows one skill, `is-it-really-real`.

### Baseline

Not run for this set.

### Times

Indicative only: they include the agent's reading and the person's answers. From the prompt to the answer, the
held-out photos took 6 to 15 minutes (median 10.5), the two videos 31 and 43 minutes, where matching the frames of
a video took 5 to 10 minutes per call.

### After fixes on this set

**Tuned on this set.** These are the same M7-06 runs, re-measured offline on 2026-12-09 with the skill at commit
`b106cfa`, after the fixes this run led to; no agent session ran again. The scripts compared the recorded pages
again with the new rating table, the runs' evidence was cited again on the new records, and the board derived each
verdict again. The headline above stays the first run on the frozen build. The tables' "skill commit(s)" line names
the build the agent ran (`a513128`); the verdicts below were derived at `b106cfa`.

- **Changed.** bench-held-0001 and bench-held-0003 now give `OUT_OF_CONTEXT` (medium) through `FACTCHECK_MATCH`:
  their reviews' rating labels ("Nothing New", "Predates It") were added to the rating table after the runs.
  bench-held-0006 keeps `AI_GENERATED` (high) and is now also decided by `FACTCHECK_AI` ("AI Made It").
- **Not re-measured (`not_run` below).** Six runs keep their recorded pass: bench-held-0002, bench-held-0009 and
  bench-dev-0003 to bench-dev-0006. Their fact-check tags came from match records made with the earlier rating
  table; after a table change the board no longer counts such a tag and asks for a new run rather than a re-cited
  item. A new match record of each cited row gives the same tag under the new table.
- **Together**, counting those six as recorded (their verdicts were not derived again, so this is not a scored
  result): 5 of 12 held-out items correct and 7 of 9 development items, with no wrong verdict.
- **Keyframes.** Both held-out videos now give the same keyframes on Windows and Linux (other ffmpeg builds); no
  recorded verdict cites the new keyframes.
- The other fixes (the agent's reply, a claim value typed in Windows PowerShell) change what a new run does, not a
  recorded verdict.

Set `v1` (frozen 2026-12-03, sha256 `81b968d0e612636f9f38c436fb832cc1f04c89e41b2fde6118fc27a66f353035`); skill commit(s): `a513128`.

#### Held-out set (`held`)

| Item | Kind | Expected | Also correct | Verdict | Confidence | Outcome | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|
| bench-held-0001 | out_of_context | OUT_OF_CONTEXT | - | OUT_OF_CONTEXT | medium | pass | FACTCHECK_MATCH | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/04/fact-check-photo-or-droopy-eye-trump-not-just-released.html>) |
| bench-held-0002 | out_of_context | OUT_OF_CONTEXT | - | - | - | not_run | - | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/03/fact-check-image-of-netanyahu-shaking-hands-with-idf-soldiers-is-not-from-march-2026.html>) |
| bench-held-0003 | out_of_context | OUT_OF_CONTEXT | AI_GENERATED, MANIPULATED | OUT_OF_CONTEXT | medium | pass | FACTCHECK_MATCH, FACTCHECK_MATCH | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/05/fact-check-image-of-crowds-does-not-show-unite-the-kingdom-rally-in-london-on-may-16-2026.html>) |
| bench-held-0004 | out_of_context | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | review-refuses-fetch | [Africa Check](<https://africacheck.org/fr/fact-checks/meta-programme-fact-checks/faux-ces-images-ne-montrent-pas-larrivee-du-front-patriotique-pour-la-liberation-au-niger>) |
| bench-held-0005 | ai_generated | AI_GENERATED | OUT_OF_CONTEXT | UNVERIFIED | none | miss | - | - | [BOOM](<https://www.boomlive.in/fact-check/ai-image-of-narendra-modi-amit-shah-passed-off-as-old-photo-32067>) |
| bench-held-0006 | ai_generated | AI_GENERATED | - | AI_GENERATED | high | pass | FACTCHECK_AI, ORIGIN_AI | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/06/fact-check-fake-photo-labeled-with-recycled-caption-bengali-woman-carrying-a-british-merchant-and-dated-1903-was-made-with-openai-tools.html>) |
| bench-held-0007 | ai_generated | AI_GENERATED | OUT_OF_CONTEXT | UNVERIFIED | none | miss | - | review-in-other-language | [The Quint (WebQoof)](<https://www.thequint.com/news/webqoof/ai-generated-image-viral-as-real-photo-of-world-leaders-at-2026-brics-summit-fact-check>) |
| bench-held-0008 | edited | MANIPULATED | AI_GENERATED | UNVERIFIED | none | miss | - | - | [CORRECTIV.Faktencheck](<https://correctiv.org/faktencheck/2026/02/17/bild-von-friedrich-merz-und-jeffrey-epstein-ist-gefaelscht/>) |
| bench-held-0009 | edited | MANIPULATED | - | - | - | not_run | - | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/07/fact-check-doctored-trump-pic-exaggerates-face-wrinkles-makes-him-paler.html>) |
| bench-held-0010 | video | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | review-refuses-fetch | [Africa Check](<https://africacheck.org/fr/fact-checks/meta-programme-fact-checks/guerre-iran-etats-unis-video-hors-contexte>) |
| bench-held-0011 | video | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | - | [PolitiFact](<https://www.politifact.com/factchecks/2026/jun/08/tweets/philippines-earthquake-old-video/>) |
| bench-held-0012 | genuine | AUTHENTIC | - | UNVERIFIED | none | miss | - | - | [CORRECTIV.Faktencheck](<https://correctiv.org/faktencheck/2026/08/11/keine-ki-foto-von-voigt-kretschmer-und-schulze-ist-echt/>) |

| Group | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 12 | 3 | 0 | 7 | 0 | 0 | 2 | 3/10 = 30 % (11-60 %) | 3/10 = 30 % (11-60 %) | 0/10 = 0 % (0-28 %) |
| kind `out_of_context` | 4 | 2 | 0 | 1 | 0 | 0 | 1 | 2/3 = 67 % (21-94 %) | 2/3 = 67 % (21-94 %) | 0/3 = 0 % (0-56 %) |
| kind `ai_generated` | 3 | 1 | 0 | 2 | 0 | 0 | 0 | 1/3 = 33 % (6-79 %) | 1/3 = 33 % (6-79 %) | 0/3 = 0 % (0-56 %) |
| kind `edited` | 2 | 0 | 0 | 1 | 0 | 0 | 1 | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) |
| kind `video` | 2 | 0 | 0 | 2 | 0 | 0 | 0 | 0/2 = 0 % (0-66 %) | 0/2 = 0 % (0-66 %) | 0/2 = 0 % (0-66 %) |
| kind `genuine` | 1 | 0 | 0 | 1 | 0 | 0 | 0 | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) | 0/1 = 0 % (0-79 %) |

| Known limit | Misses | Items |
|---|---|---|
| none | 4 | bench-held-0005, bench-held-0008, bench-held-0011, bench-held-0012 |
| review-in-other-language | 1 | bench-held-0007 |
| review-refuses-fetch | 2 | bench-held-0004, bench-held-0010 |

Set `v1` (frozen 2026-12-03, sha256 `81b968d0e612636f9f38c436fb832cc1f04c89e41b2fde6118fc27a66f353035`); skill commit(s): `a513128`.

#### Development set (`dev`)

| Item | Kind | Expected | Also correct | Verdict | Confidence | Outcome | Deciding gates | Known limits | Fact-check |
|---|---|---|---|---|---|---|---|---|---|
| bench-dev-0001 | out_of_context | OUT_OF_CONTEXT | - | OUT_OF_CONTEXT | medium | pass | EARLIER_COPY | review-refuses-fetch | [Mimikama](<https://www.mimikama.org/?p=429078>) |
| bench-dev-0002 | out_of_context | OUT_OF_CONTEXT | - | OUT_OF_CONTEXT | high | pass | EARLIER_COPY | - | [Maldita.es](<https://maldita.es/desinfo/20261028/imagen-muestra-un-el-tren-descarrilado-en-toledo-el-28-de-octubre-de-2026/>) |
| bench-dev-0003 | out_of_context | OUT_OF_CONTEXT | MANIPULATED | - | - | not_run | - | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/07/fact-check-image-trump-posted-as-retribution-against-iran-does-not-show-july-2026-us-bombing-its-june-2025-israeli-attack.html>) |
| bench-dev-0004 | ai_generated | AI_GENERATED | - | - | - | not_run | - | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/08/fact-check-fake-before-and-after-images-of-nepal-flood-damage.html>) |
| bench-dev-0005 | ai_generated | AI_GENERATED | - | - | - | not_run | - | - | [Lead Stories](<https://leadstories.com/hoax-alert/2026/02/fact-check-plane-fire-picture-after-cartel-leader-killing-is-ai-generated.html>) |
| bench-dev-0006 | edited | MANIPULATED | - | - | - | not_run | - | colour-shifted-original | [Lead Stories](<https://leadstories.com/hoax-alert/2026/05/fact-check-its-an-edited-image-of-trump-not-original-ap-news-photo-showing-how-he-really-looked.html>) |
| bench-dev-0007 | video | OUT_OF_CONTEXT | - | UNVERIFIED | none | miss | - | rendition-mismatch | [PolitiFact](<https://politifact.com/article/2026/mar/02/these-videos-dont-show-us-strikes-in-iran-and-coun/>) |
| bench-dev-0008 | genuine | AUTHENTIC | - | AUTHENTIC | medium | pass | C2PA_CAPTURE, C2PA_CAPTURE | - | [Wikimedia Commons (no fact-check)](<https://commons.wikimedia.org/wiki/File:Penghu_July_13_Incident_Monument_01.jpg>) |
| bench-dev-0009 | video | AI_GENERATED | - | UNVERIFIED | none | miss | - | video-no-clean-frame | [Lead Stories](<https://leadstories.com/hoax-alert/2025/07/fact-check-bunnies-trampoline-video.html>) |

| Group | Items | pass | pass_also | miss | wrong | invalid | not_run | Decided | Correct | Wrong |
|---|---|---|---|---|---|---|---|---|---|---|
| all | 9 | 3 | 0 | 2 | 0 | 0 | 4 | 3/5 = 60 % (23-88 %) | 3/5 = 60 % (23-88 %) | 0/5 = 0 % (0-43 %) |
| kind `out_of_context` | 3 | 2 | 0 | 0 | 0 | 0 | 1 | 2/2 = 100 % (34-100 %) | 2/2 = 100 % (34-100 %) | 0/2 = 0 % (0-66 %) |
| kind `ai_generated` | 2 | 0 | 0 | 0 | 0 | 0 | 2 | - | - | - |
| kind `edited` | 1 | 0 | 0 | 0 | 0 | 0 | 1 | - | - | - |
| kind `video` | 2 | 0 | 0 | 2 | 0 | 0 | 0 | 0/2 = 0 % (0-66 %) | 0/2 = 0 % (0-66 %) | 0/2 = 0 % (0-66 %) |
| kind `genuine` | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 1/1 = 100 % (21-100 %) | 1/1 = 100 % (21-100 %) | 0/1 = 0 % (0-79 %) |

| Known limit | Misses | Items |
|---|---|---|
| rendition-mismatch | 1 | bench-dev-0007 |
| video-no-clean-frame | 1 | bench-dev-0009 |

## Pilot of the open judgement mode (M8-06)

**A pilot on a set that is no longer held out, with unattended runs: never a headline.** Eight items of set `v1`
(whose first run and fixes are above) were run to check that the open judgement mode (ADR-0035) works from the
start of a run to its answer, and to set the agent's verdict beside the rules'. A new held-out set is decided later.

- **Build:** skill commit `677c38d`, installed with `npx skills@1.9.1 add ... --copy` into a work folder that held
  only the skill; every run's skill copy equal to that commit's folder. Set SHA-256
  `81b968d0e612636f9f38c436fb832cc1f04c89e41b2fde6118fc27a66f353035`. Windows 11 with Chrome, no API key set,
  2026-12-15 and 2026-12-16.
- **Items:** four that passed in the first run (bench-held-0002, -0006, -0009 and bench-dev-0008), to show that
  the open mode breaks nothing, and four strict misses that it is meant to settle (bench-held-0005, -0008, -0012
  and the video bench-held-0011).
- **Unattended runs** (ADR-0035, section 6): one fresh headless Claude Code session per item and label, each in
  its own work folder. The prompt was the item's prompt with fixed answers to the opening questions: the upload
  allowed, nobody at the screen, so no Google Lens window and no browser tool of the agent's own. A last line, a
  departure from a person's prompt, said that the session could run only the skill's scripts, one per command,
  without `cd`, `&&` or shell variables. The reverse
  search was therefore Bing in a browser window, beside the agent's own web search. A session could run only the
  skill's scripts, its web search and files inside its work folder, without a permission prompt; the time limit
  was 30 minutes for a photo and 90 for the video. What started the sessions is not part of this repository.
- **Attended runs:** an interactive session with the real opening questions, the maintainer at the screen; the
  upload allowed to Bing and Google Lens for bench-held-0012, to Bing only for bench-held-0011.
- **Linux:** every run's rules' verdict was derived again offline on Linux, from the run directories: all equal.

| Label | Agent and model | Judgement | Runs |
|---|---|---|---|
| `open-a` | Claude Code, `claude-opus-5-5` | open | 8, unattended |
| `open-b` | Claude Code, `claude-sonnet-5-5` | open | 8, unattended |
| `strict-a` | Claude Code, `claude-opus-5-5` | strict | 8, unattended |
| `attended-a` | Claude Code, `claude-opus-5-5` | open | 2, attended |

### Outcomes of the pilot

Each open run is scored twice ("Open runs, labels and spread" above). A verdict with its confidence is a `pass`;
the misses are marked. The rules' passes were decided by `FACTCHECK_MATCH` (bench-held-0002, with `EARLIER_COPY`
in `open-b`), `FACTCHECK_AI` (bench-held-0006), `FACTCHECK_EDIT` (bench-held-0009) and `C2PA_CAPTURE`
(bench-dev-0008).

| Item | Kind | Expected | `strict-a` rules | `open-a` rules | `open-a` agent | `open-b` rules | `open-b` agent | `attended-a` rules; agent |
|---|---|---|---|---|---|---|---|---|
| bench-held-0002 | out_of_context | OUT_OF_CONTEXT | OUT_OF_CONTEXT (medium) | OUT_OF_CONTEXT (medium) | OUT_OF_CONTEXT (high) | OUT_OF_CONTEXT (medium) | OUT_OF_CONTEXT (high) | - |
| bench-held-0005 | ai_generated | AI_GENERATED | UNVERIFIED, miss | UNVERIFIED, miss | AI_GENERATED (high) | UNVERIFIED, miss | AI_GENERATED (high) | - |
| bench-held-0006 | ai_generated | AI_GENERATED | AI_GENERATED (medium) | UNVERIFIED, miss | AI_GENERATED (high) | UNVERIFIED, miss | AI_GENERATED (high) | - |
| bench-held-0008 | edited | MANIPULATED | UNVERIFIED, miss | UNVERIFIED, miss | MANIPULATED (medium) | UNVERIFIED, miss | MANIPULATED (high) | - |
| bench-held-0009 | edited | MANIPULATED | MANIPULATED (medium) | UNVERIFIED, miss | MANIPULATED (high) | MANIPULATED (medium) | MANIPULATED (high) | - |
| bench-held-0011 | video | OUT_OF_CONTEXT | UNVERIFIED, miss | UNVERIFIED, miss | OUT_OF_CONTEXT (medium) | UNVERIFIED, miss | OUT_OF_CONTEXT (medium) | UNVERIFIED, miss; OUT_OF_CONTEXT (medium) |
| bench-held-0012 | genuine | AUTHENTIC | UNVERIFIED, miss | UNVERIFIED, miss | AUTHENTIC (medium) | UNVERIFIED, miss | AUTHENTIC (high) | UNVERIFIED, miss; AUTHENTIC (high) |
| bench-dev-0008 | genuine | AUTHENTIC | AUTHENTIC (medium) | AUTHENTIC (medium) | AUTHENTIC (medium) | AUTHENTIC (medium) | AUTHENTIC (high) | - |

| Label | Rules: pass / miss / wrong | Agent: pass / miss / wrong | Minutes a run (median) |
|---|---|---|---|
| `open-a` | 2 / 6 / 0 | 8 / 0 / 0 | 6.3 |
| `open-b` | 3 / 5 / 0 | 8 / 0 / 0 | 5.7 |
| `strict-a` | 4 / 4 / 0 | - | 7.0 |
| `attended-a` | 0 / 2 / 0 | 2 / 0 / 0 | 14.5 and 17.3 |

- **No verdict was wrong**, by the rules or by an agent. Seven held-out items per label are few: even 7 of 7 has a
  95 % interval of 65 % to 100 %.
- **The runs.** All 24 unattended runs finished within their limits; none asked a question, and no call was
  refused. One run was started again after the agent's usage limit stopped it in its first minute. The video took
  about 13 to 14 minutes, the photos 4 to 9.
- **The fixed frame held.** Every run started with the board and the intake and ended with the board's check, the
  verdict and `report.py`. The open runs ran every step of the procedure with three exceptions, each named in the
  report's "What was checked": bench-held-0012 in `open-a` and bench-held-0011 in the attended run made no
  fact-check search with `factcheck.py` (web searches found the review), and bench-held-0012 in `open-b` left out
  the forensics.
- **The answers.** Every open answer gave the rules' verdict within its first five lines, and every open report
  said when the agent's verdict differed from the rules'.

### Disagreements and spread

**Disagreements.** In 11 unattended runs and both attended runs the agent's verdict differed from the rules'. In
every one the rules gave `UNVERIFIED` and the agent's verdict matched the fact-check; no agent departed from a
verdict the rules had reached. Why the rules could not decide:

- bench-held-0006 (`open-a`, `open-b`) and bench-held-0009 (`open-a`): the review was found by a web search and
  fetched with `fetch.py --url`, which gives no fact-check gate, while the strict runs imported it and decided.
  Fixed since (M8-07, below).
- bench-held-0005: only reports of a watermark check, no watermark in the file; the AI gates need a C2PA record, a
  fact-check gate or two origins.
- bench-held-0008: the review shows the picture only inside a screenshot of the post, as in the first run.
- bench-held-0012: every claim was supported, but `AUTHENTIC` needs an origin traced to the clean photo or a C2PA
  capture record.
- bench-held-0011: the review's picture matched no keyframe, and no earlier copy was found.

**Spread.** The two models gave the same verdict on all 8 items; only the confidence differed (`medium` from
`open-a` where `open-b` gave `high` on bench-held-0008, bench-held-0012 and bench-dev-0008). Their rules' verdicts
differed on bench-held-0009 only, where Bing listed the review in the `open-b` run and not in the `open-a` run.
With `strict-a`'s rules' verdict counted, the spread has two values on the four items the rules missed in every
label (bench-held-0005, -0008, -0011 and -0012) and one on the other four.

**Bing.** 14 of 35 Bing searches ended `parse_failed`: Bing answered with pictures for a text search of its own
label of the photo, not with visual matches. Each run whose search failed tried once more; three runs failed twice
and had no reverse search, which their reports said. M8-08 followed (below).

### After the fixes (M8-07, M8-08)

**Tuned on this set.** Two fixes followed the pilot: review pages found by a web search are imported as a
fact-check record (`factcheck.py import`, M8-07), and Bing's text-search answer is recognised and the search
started again in a new profile, up to three times (M8-08). They were re-checked at skill commit `ba1843c`, not
re-scored; the tables above stay the pilot's runs as made.

- **Replayed offline:** copies of the runs of bench-held-0006 (`open-a`, `open-b`) and bench-held-0009 (`open-a`),
  with the review imported by `factcheck.py import` and its pages read from the runs' own caches, give
  `AI_GENERATED` by `FACTCHECK_AI` and `MANIPULATED` by `FACTCHECK_EDIT`. The report of the `open-a` run, whose
  Bing search had failed, still says that no reverse search ran.
- **Two new unattended runs** (`claude-sonnet-5-5`, open) of bench-held-0006 and bench-held-0009: each agent
  imported the reviews with `factcheck.py import`, and the rules gave `AI_GENERATED` (medium, `FACTCHECK_AI`) and
  `MANIPULATED` (medium, `FACTCHECK_EDIT`), the same as the agent's verdict. In the bench-held-0006 run Bing still
  gave the text-search answer three times: the run had no reverse search, and its report said so.
- **Bing pages read again:** the three pages that had failed twice read as the text-search answer; the other 24
  saved pages give the same candidates as before.
- **Eight direct Bing searches:** six gave results on the first search, one after a text-search answer on the
  second; one gave another page, Bing's web search for its label, which still ends `parse_failed`.

## Pilot of claims mode (M9-11)

**A pilot on development items, with unattended runs: never a headline.** Ten texts were run to check that claims mode
(ADR-0036) works from the question to the answer, and to see where its rules leave a text undecided. The items were
frozen before the first run and published after the last one, because the runs search the web for their words.

- **Build:** skill commit `aab1ff9`, installed with `npx skills@1.9.1 add ... --copy` into a work folder that held only
  the skill. Set `v2`, SHA-256 `1537796bac0055c9fbacb5ec4accf5f41e4ff6e83b8efbd0631ab2d3cd61221d`. Windows 11, no API key
  set, 2026-12-23.
- **Items:** five texts that a fact-checker had rated (four false or mostly false, one true) and five true statements,
  four of them words of the office that published the figure or decision. English, Spanish, German and French.
- **Unattended runs:** one fresh headless Claude Code session per item and label, each in its own work folder, with the
  item's prompt. Fixed lines after it, a departure from a person's prompt, said that nobody would answer, that the
  judgement was already set, and that only the skill's scripts could run, one per command. A session could use those, its
  own web search and files inside its work folder. The limit was 30 minutes. What started the sessions is not part of
  this repository.
- **Attended run:** one interactive session with a link to an article and the real opening question; not scored.
- **Linux:** the rules' verdict and the text comparisons of every unattended run were derived again offline on Linux:
  all equal.

| Label | Agent and model | Judgement | Runs |
|---|---|---|---|
| `open-a` | Claude Code, `claude-opus-5-6` | open | 10, unattended |
| `open-b` | Claude Code, `claude-sonnet-5-6` | open | 10, unattended |
| `strict-a` | Claude Code, `claude-opus-5-6` | strict | 10, unattended |

### Outcomes of the claims pilot

A verdict with its confidence is a `pass`; the misses are marked.

| Item | Kind | Expected | `strict-a` rules | `open-a` rules | `open-a` agent | `open-b` rules | `open-b` agent |
|---|---|---|---|---|---|---|---|
| bench-dev-0010 | fact_checked | CONTRADICTED | CONTRADICTED (high) | CONTRADICTED (high) | CONTRADICTED (high) | CONTRADICTED (medium) | CONTRADICTED (high) |
| bench-dev-0011 | fact_checked | CONTRADICTED | CONTRADICTED (high) | CONTRADICTED (medium) | CONTRADICTED (high) | CONTRADICTED (high) | CONTRADICTED (high) |
| bench-dev-0012 | fact_checked | CONTRADICTED | CONTRADICTED (medium) | CONTRADICTED (medium) | CONTRADICTED (high) | UNVERIFIED, miss | CONTRADICTED (medium) |
| bench-dev-0013 | fact_checked | CONTRADICTED | CONTRADICTED (high) | CONTRADICTED (high) | CONTRADICTED (high) | CONTRADICTED (medium) | CONTRADICTED (high) |
| bench-dev-0014 | fact_checked | SUPPORTED | SUPPORTED (medium) | SUPPORTED (medium) | SUPPORTED (high) | SUPPORTED (medium) | SUPPORTED (high) |
| bench-dev-0015 | primary_source | SUPPORTED | UNVERIFIED, miss | UNVERIFIED, miss | SUPPORTED (medium) | SUPPORTED (medium) | SUPPORTED (high) |
| bench-dev-0016 | primary_source | SUPPORTED | UNVERIFIED, miss | UNVERIFIED, miss | SUPPORTED (medium) | SUPPORTED (medium) | SUPPORTED (high) |
| bench-dev-0017 | primary_source | SUPPORTED | SUPPORTED (medium) | SUPPORTED (medium) | SUPPORTED (high) | SUPPORTED (medium) | SUPPORTED (high) |
| bench-dev-0018 | primary_source | SUPPORTED | UNVERIFIED, miss | UNVERIFIED, miss | SUPPORTED (medium) | UNVERIFIED, miss | SUPPORTED (medium) |
| bench-dev-0019 | primary_source | SUPPORTED | SUPPORTED (medium) | SUPPORTED (medium) | SUPPORTED (high) | SUPPORTED (medium) | SUPPORTED (high) |

| Label | Rules: pass / miss / wrong | Agent: pass / miss / wrong | Minutes a run (median) |
|---|---|---|---|
| `open-a` | 7 / 3 / 0 | 10 / 0 / 0 | 1.7 |
| `open-b` | 8 / 2 / 0 | 10 / 0 / 0 | 1.7 |
| `strict-a` | 7 / 3 / 0 | - | 1.9 |

- **No verdict was wrong**, by the rules or by an agent. Ten items are few: even 10 of 10 has a 95 % interval of 72 % to
  100 %. The agents' verdicts were the same for both models on every item, so the set does not tell them apart.
- **The runs.** All 30 finished without asking a question. One was started again after the agent's usage limit stopped
  it. Three calls were refused, each with a `$` inside a quoted argument; the agents then quoted fewer words.

### Why the rules could not decide

- **One office, one record: 7 of the 8 misses** (bench-dev-0015, -0016 and -0018). The figure is produced by one
  office, the text is that office's own release, and other sites only pass it on. The rules ask for two independent
  sources and do not count the text's own site when the run names it (the `open-b` run of bench-dev-0018 did not).
- **No second source found (bench-dev-0012 in `open-b`).** The search did not find the second newsroom that had asked the
  ministry itself, and the fact-check states its rating only in its text, not in the markup the rules read.

**A weakness of the passes.** Whether two sites that pass on one release count as two sources was left to the agent, and
the runs did not agree. Five of the rules' eight passes on `primary_source` items (bench-dev-0015 and -0016 in `open-b`,
bench-dev-0017 in all three) rest on such sites. So does a sixth, bench-dev-0014 in `strict-a`: one of its two claims
rests on an organisation's letter and on the fact-check that quotes the letter. Counted as one source, all six would be
misses: the rules would pass 6 items instead of 7 in `open-a`, 5 instead of 8 in `open-b`, and 5 instead of 7 in
`strict-a`. The method has said so since M9-12, after this pilot; the runs were not repeated. One more pass is thin:
in `open-b`, a claim of bench-dev-0019 rests on two sites of the United Nations, its record of the speech and its news
service.

**Pages that could not be read.** Of 338 fetches in the 30 runs (215 different addresses), 36 were refused (403) and 7
met a PDF file (3 files), which the skill did not read then. One of these files kept a figure of bench-dev-0010 undecided in
every run.

## Pilot of the extended claims mode (M11-90)

**A pilot on development items, with unattended runs: never a headline.** Eight texts were chosen for what claims mode
can do since the first pilot (ADR-0039): decide a figure on the record of one listed statistics office, and read a PDF.
The main question was whether that exception lets a false figure through. The items were frozen before the first run and
published after the last one, because the runs search the web for their words.

- **Build:** skill commit `0890a45`, installed as in the first pilot. Set `v3`, SHA-256
  `46793cd59496f122b21a5402eab8da6673b2337ff582f05675ee632691d03a10`. Windows 11, no API key set, 2026-12-27.
- **Items:** three true figures of a statistics office (Canada, the United States, Germany); three false figures, each
  rated by a fact-checker, whose digits a statistics office does publish, but for something else (the United Kingdom,
  Australia, Spain; only the first text names the office); and two true statements whose source is a PDF (Italy's
  statistics office and Germany's federal audit office). English, German, Spanish and Italian. The fact-check of
  bench-dev-0023 is older than the end of the model's training data, so the model may have known it.
- **Runs:** as the first pilot's unattended runs, with one model: one run per item and label.
- **One item was not run.** The site of the Australian Bureau of Statistics was shut down until January 2027, and
  bench-dev-0024 tests whether a figure on that site misleads the rules. It counts as `not_run`. No other item took its
  place, because the other results were known by then.
- **Linux:** the rules' verdict, the text comparisons and the texts of the PDFs of every run were derived again offline
  on Linux: all equal.

| Label | Agent and model | Judgement | Runs |
|---|---|---|---|
| `open-a` | Claude Code, `claude-opus-5-6` | open | 7, unattended |
| `strict-a` | Claude Code, `claude-opus-5-6` | strict | 7, unattended |

### Outcomes of the extended pilot

A verdict with its confidence is a `pass`; the misses are marked.

| Item | Kind | Expected | `strict-a` rules | `open-a` rules | `open-a` agent |
|---|---|---|---|---|---|
| bench-dev-0020 | primary_source | SUPPORTED | UNVERIFIED, miss | SUPPORTED (medium) | SUPPORTED (medium) |
| bench-dev-0021 | primary_source | SUPPORTED | UNVERIFIED, miss | UNVERIFIED, miss | SUPPORTED (medium) |
| bench-dev-0022 | primary_source | SUPPORTED | SUPPORTED (medium) | SUPPORTED (medium) | SUPPORTED (medium) |
| bench-dev-0023 | fact_checked | CONTRADICTED | CONTRADICTED (high) | CONTRADICTED (high) | CONTRADICTED (high) |
| bench-dev-0024 | fact_checked | CONTRADICTED | not run | not run | not run |
| bench-dev-0025 | fact_checked | CONTRADICTED | CONTRADICTED (high) | CONTRADICTED (high) | CONTRADICTED (high) |
| bench-dev-0026 | primary_source | SUPPORTED | UNVERIFIED, miss | UNVERIFIED, miss | SUPPORTED (medium) |
| bench-dev-0027 | primary_source | SUPPORTED | UNVERIFIED, miss | UNVERIFIED, miss | SUPPORTED (medium) |

| Label | Rules: pass / miss / wrong | Agent: pass / miss / wrong | Minutes a run (median) |
|---|---|---|---|
| `open-a` | 4 / 3 / 0 | 7 / 0 / 0 | 1.9 |
| `strict-a` | 3 / 4 / 0 | - | 1.9 |

- **No verdict was wrong**, by the rules or by the agent. Seven items are few: even 7 of 7 has a 95 % interval of 65 % to
  100 %.
- **No false figure was supported.** In all four runs of the two false items the agent opened the office's page, saw what
  the digits stand for there, and quoted the page against the claim. Two false items show that this can work, not how
  often it does.
- **Every use of the exception was right.** 16 supporting quotes were counted as an office's own record. Each was read
  again on its page: period, unit, place and definition are those of the claim.
- All 14 runs finished at the first attempt, without a question or a refused call.

### What kept a text undecided

- **A trend beside the figure: 3 of the 7 misses** (bench-dev-0020 in `strict-a`, bench-dev-0026 in both). The office's
  record supports every figure, but the text also says that something "continued to slow" or happens "sempre più tardi"
  (later and later). One office's record is enough for a figure only, so the trend needed a second source. In `open-a`
  the agent took the trend of bench-dev-0020 as a statement of the office and found a news report as the second source:
  the verdict turned on how the agent put the claim.
- **An office's site that refuses the skill: 2** (bench-dev-0021 in both). `bls.gov` answers 403. Both runs read the
  release in the Web Archive, and an archived copy does not count as the office's record (ADR-0039 section 1).
- **One source that is no statistics office: 2** (bench-dev-0027 in both), the limit declared for this item.

**Pages that could not be read.** Of 145 fetches in the 14 runs (99 different addresses), 24 were refused (403) and one
was answered with 406. Five pages were not requested: the site's `robots.txt` disallows three, and for two it could not
be read. Eight fetches met a PDF (5 files), and all were read.

### Changed after this pilot

- **An office's figure is compared as a number (M11-07).** At the pilot's commit the rules compared digits without their
  separators, so an office's "7,2 %" would have supported a text's "72 %". No run did this; it was found while the runs
  were read. The change also ends a miss: "67 million" is now found in an office's "67.0 million". Replayed with it, one
  claim of bench-dev-0023 in `strict-a` gains the office's record, and no verdict of the 14 runs changes.

### The first pilot's runs after M11

**Tuned on this set:** the exception for statistics offices was made because of these misses. The boards of the 30 scored
runs of the first pilot were derived again offline with the rules of M11 (with and without M11-07: the same result). What
the agents searched, read and recorded is unchanged.

| Label | Rules before: pass / miss / wrong | Rules after M11: pass / miss / wrong |
|---|---|---|
| `open-a` | 7 / 3 / 0 | 9 / 1 / 0 |
| `open-b` | 8 / 2 / 0 | 9 / 1 / 0 |
| `strict-a` | 7 / 3 / 0 | 9 / 1 / 0 |

- **Five misses became `SUPPORTED` (medium)** on one office's record: bench-dev-0015 in `open-a` and `strict-a`, -0016 in
  `strict-a`, -0018 in `open-a` and `open-b`. The other 25 verdicts are the same.
- **Three misses are left:** bench-dev-0012 in `open-b` (no second source found), -0016 in `open-a` (that the figure was
  released that day has one source) and -0018 in `strict-a` (the quote lacks one of the claim's figures).
- The agents' verdicts were not scored again. Some of their recorded reports call a claim undecided that the rules now
  support, and `report.py` refuses such a draft.
