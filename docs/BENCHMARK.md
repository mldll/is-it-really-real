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
| `invalid` | the run's verdict is missing, cannot be read, or is not current (the board or a cited file changed after the verdict was written: the check `report.py` makes), or the item has two runs | no |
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

   The scorer only reads the runs: it makes no network call and starts no agent. Its output is
   deterministic for the same runs. Live searches and pages change over time, so a new run may
   differ from the published one.

## Results

Not yet run. The set is frozen and run in milestone M7 (task M7-06), and this section then holds
the scorer's tables (`score_benchmark.py --markdown`) for both splits, the misses by limit, the
baseline and the install check.
