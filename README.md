# is-it-really-real

[![CI](https://github.com/mldll/is-it-really-real/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mldll/is-it-really-real/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/mldll/is-it-really-real)](https://github.com/mldll/is-it-really-real/releases/latest)
[![Licence](https://img.shields.io/github/license/mldll/is-it-really-real)](LICENSE)

**Is it real, edited, AI-made, or just out of context?**

> **Status: v0.3.0.** The install command below follows releases: `npx skills update` brings the next one, never unreleased work.

An agent skill that checks whether a photo or video is what it claims to be, and shows its
evidence. Give your coding agent an image or a video plus the claim that came with it
("taken in this city yesterday after the storm"), and it comes back with a verdict, the earliest
copies it could find, and a table of evidence in which every line points at a file a script
produced.

## Quick start

1. Install [`uv`](https://docs.astral.sh/uv/). It is the one tool the skill needs beforehand: every
   script, the setup check included, runs through it, and it fetches Python and each script's
   packages on first use.
2. Add the skill to your project (`npx` needs Node.js; `-g` adds it for every project):

   ```bash
   npx skills add 'mldll/is-it-really-real#stable' --skill is-it-really-real
   ```

3. Check the machine. `doctor.py` looks for exiftool and ffmpeg, which every run needs, and for
   a browser, which only the keyless reverse search uses; for each one that is missing it prints
   an install command (it installs nothing itself):

   ```bash
   uv run .claude/skills/is-it-really-real/scripts/doctor.py
   ```

   This is the Claude Code project folder (`~/.claude/skills/` after `-g`);
   [`docs/INSTALL.md`](docs/INSTALL.md) lists the folders of other agents, manual installation,
   pinned versions, updates and removal.
4. Give your agent a photo or video and ask, for example, "Is this photo really from the flood
   in Valencia yesterday?". It asks once before uploading anything.

`npx skills` only places the skill folder (a copy or a link to one); it runs no install step. exiftool and ffmpeg are
system programs, so they come from your package manager (`apt-get`, `brew`, `winget`).

## What it does

The skill is a standard [Agent Skill](https://agentskills.io) folder: a `SKILL.md` that tells the
agent what to do, and Python scripts run with [`uv`](https://docs.astral.sh/uv/). It works with
any agent that reads `SKILL.md` files and runs shell commands. In one run the agent:

1. turns the claim that came with the media into claims of time, place and event;
2. reads the file: metadata, C2PA provenance, AI declarations, a video's keyframes;
3. looks for earlier copies by reverse image search (with your consent), fetches them, compares
   them pixel by pixel and dates them in web archives;
4. searches for published fact-checks of the claim;
5. runs forensic and AI-watermark checks, and sun and weather checks for the claimed time and
   place;
6. records each finding on an evidence board, which decides which verdict the cited files
   allow;
7. writes a report and an evidence image, and gives you a short answer.

No model or AI service is called by the scripts: the agent that runs the skill is the judge,
and the board limits what it may conclude.

## Verdicts

| Verdict | Meaning |
|---|---|
| `AUTHENTIC` | Genuine capture, and the claimed time, place and event are supported |
| `OUT_OF_CONTEXT` | Real media, but it predates or contradicts the claimed context |
| `MANIPULATED` | Content was altered compared with an earlier version |
| `AI_GENERATED` | Synthetic media, established by provenance, not by a detector alone |
| `UNVERIFIED` | Not enough evidence for any of the above |

A second mode **checks text claims** (posts and news articles). Paste the text or give its link;
the verdict is `SUPPORTED`, `CONTRADICTED` or `UNVERIFIED`.

## Why

- Most misleading media is **real media with the wrong context**: an old photo from another
  country, a video from a different event. Asking "is it fake?" misses it; the useful question is
  "is this what it claims to be?".
- **AI-image detectors are not reliable enough to decide alone.** Independent tests have found
  leading detectors labelling authentic photos as AI-generated in a large share of cases.
- **Chatbots asked "is this true?" repeat false claims** and accept false premises, especially on
  fresh or obscure stories (see [`docs/research/`](docs/research/verification-landscape.md)).

## How it decides

The skill is built around three rules:

1. **Scripts perceive and rank; the model only judges among the top results.** Deterministic
   scripts read metadata and provenance records, find and rank earlier copies, compute
   near-duplicate matches, run forensic checks and context checks (weather, sun position).
2. **An evidence board decides what verdicts are allowed.** Evidence must cite a file produced in
   the run; detector output is capped; copies from the same origin count once; each verdict has a
   gate it must pass.
3. **`UNVERIFIED` is a first-class answer.** When the evidence is not there, the report says what
   was established and what is missing.

## Demo

A worked example you can replay on your own machine, offline and with no third-party media. A
picture is shared with the words "Yesterday's flood in Lausanne. The river burst its banks." A
Bing search leads to a copy of the same picture on a news page that a web archive stored in
2016, nine years before the claimed day. The board therefore allows `OUT_OF_CONTEXT`: the claimed
time is contradicted by an earlier copy. Confidence is medium, since the copy comes from one site
only; the place and the event stay unverified, and the report says what would settle them.

The picture is a generated test pattern and the pages are made-up pages on reserved test domains
(`example.org`, `example.net`), recorded once so that the replay needs no network. The commands
are those an agent ran while following `SKILL.md` ([`cases/e2e-0001`](cases/README.md)). After
cloning the repository, one command replays them and writes the full transcript, from
`board.py init` to the answer (it needs uv and exiftool):

```bash
uv run python scripts/dev/readme_demo.py --out demo
```

Two steps of the transcript: dating the copies, then the verdict.

```text
$ uv run ${CLAUDE_SKILL_DIR}/scripts/firstseen.py --run irr-runs/20260101T000000Z-0000000a --match match/match-3f4254b2.json --out timeline/firstseen-22f520d4.json
candidates dated: 2 (2 with an archived copy of the same bytes; archive: offline)
M3 recompressed 2016-04-12T09:30:00Z: https://www.example.org/news/2016/04/river-flood
M1 resized 2025-06-03T08:15:00Z: https://forum.example.net/t/flood-pictures/88
earliest copy: M3 2016-04-12T09:30:00Z

$ uv run ${CLAUDE_SKILL_DIR}/scripts/board.py verdict --run irr-runs/20260101T000000Z-0000000a
verdict: OUT_OF_CONTEXT
confidence: medium
integrity: UNKNOWN
claim C1 (time): CONTRADICTED
claim C2 (place): UNVERIFIED
claim C3 (event): UNVERIFIED
deciding: EARLIER_COPY for C1 (E1)
```

The committed transcript is
[`docs/assets/readme/e2e-0001-transcript.txt`](docs/assets/readme/e2e-0001-transcript.txt), and
the evidence image the run draws (the picture beside its earliest copy, the timeline of the
copies and the crop the agent looked at) is
[`docs/assets/readme/e2e-0001-evidence.jpg`](docs/assets/readme/e2e-0001-evidence.jpg).

## Results

How the skill does on real, fact-checked media, and what it cannot do:

- [`docs/BENCHMARK.md`](docs/BENCHMARK.md): the public benchmark, run on held-out items with
  published fact-checks; method, outcomes and how to reproduce a score.
- [`docs/VALIDATION.md`](docs/VALIDATION.md): every real-data validation so far, by milestone:
  real files, real services, both platforms.
- [`docs/CASE-STUDIES.md`](docs/CASE-STUDIES.md): four fact-checked items followed from claim to
  verdict, including a miss.
- [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md): what the skill cannot do, and where each limit
  is stated.

The validation runs and the benchmark were made mostly with Claude Code. Before the first release
the skill was also installed into Codex and Gemini CLI, and it ran to a verdict in Codex; other
agents are tested less so far ([`docs/INSTALL.md`](docs/INSTALL.md), section 5).

## Reverse image search: what to expect

To find earlier copies of a picture, the skill uploads a copy of it, with all metadata removed,
to reverse image search services. It does this only after you agree: the skill asks all its
questions at the start, in one message per picture (the upload is one of them), and asks nothing
while the search runs.

- **With an API key, nothing appears on screen.** With a Google Cloud Vision key (the first
  1,000 searches a month are free) or a TinEye key (prepaid), searches run in the background,
  with no browser window and no verification checks. This is the smoothest way to use it.
- **Without a key, a browser window opens.** The skill searches Bing, and Google Lens if
  needed, through their public web pages in a Chromium-based browser on your machine (Chrome,
  Edge or Chromium), one search per engine. The window shows what is uploaded and searched.
  Each search uses a fresh temporary browser profile, and optional cookies are declined.
- **The automation is not hidden.** The browser identifies itself as automated. The project
  does not use stealth browsers, changed fingerprints, proxies or CAPTCHA-solving services. As a
  result, an engine may show a verification page. Google Lens usually does: expect a picture
  puzzle that can take more than one try. You have 2 minutes to solve it in the window;
  otherwise that engine is skipped and the next one is tried.
- **If those searches find no copy,** an agent that has a browser tool of its own can run them
  in your browser instead and import the results, if you allowed it in the same first question.
- **If no search can run** (no key, no browser, every engine blocked, and no browser tool), the
  report says that earlier copies were not looked for, so the result cannot show that the
  picture is older than claimed.

## Responsible use

Use it on media you are allowed to analyse. The skill does not do face recognition or search for
people, and it uploads media to third-party search services only when explicitly allowed.
Verdicts describe media and its context, never the honesty of a person.

## Documentation

- [`docs/INSTALL.md`](docs/INSTALL.md): installing, updating and removing the skill
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): layers, data flow, scripts
- [`docs/EVIDENCE-RULES.md`](docs/EVIDENCE-RULES.md): the verdict model and its rules
- [`docs/SCRIPT-CONTRACT.md`](docs/SCRIPT-CONTRACT.md): what every script must do
- [`docs/DATA-SOURCES.md`](docs/DATA-SOURCES.md): the external services, their terms and limits
- [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) and [`docs/CASE-STUDIES.md`](docs/CASE-STUDIES.md):
  what the skill cannot do, and four real items from claim to verdict
- [`docs/TESTING.md`](docs/TESTING.md), [`docs/VALIDATION.md`](docs/VALIDATION.md) and
  [`docs/BENCHMARK.md`](docs/BENCHMARK.md): how it is tested, offline, on real data and on a
  public benchmark
- [`docs/decisions/`](docs/decisions/README.md) and [`docs/research/`](docs/research/verification-landscape.md):
  why it is built this way

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). The project is developed with AI coding agents under a
spec, test and review workflow; the process documents are in [`docs/dev/`](docs/dev/WORKFLOW.md), and
the tasks open to take are the published specs in [`docs/dev/tasks/`](docs/dev/tasks/README.md).

## License

[MIT](LICENSE)
