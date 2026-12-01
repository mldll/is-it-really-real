# is-it-really-real

**Is it real, edited, AI-made, or just out of context?**

> **Status: pre-release.** The first release, v0.1.0, is in preparation; until it is tagged, commands and outputs may still change.

An agent skill that checks whether a photo or video is what it claims to be, and shows its
evidence. Give your coding agent an image or a video plus the claim that came with it
("taken in this city yesterday after the storm"), and it comes back with a verdict, the earliest
copies it could find, and a table of evidence in which every line points at a file a script
produced.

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

A second mode for **checking text claims** (posts and news articles) is planned after the media
mode ships.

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

A synthetic case that anyone can replay, with no third-party media: a generated test picture is
shared as "Yesterday's flood in Lausanne. The river burst its banks." The person had already run
a Bing search and saved the result page. Bing's results lead to a copy of the same picture on a
news page (`example.org`) that the Wayback Machine archived in 2016, nine years before the
claimed day. The board allows `OUT_OF_CONTEXT` (medium confidence): one earlier copy, from one
site. The place and the event stay unverified, and the report says what would settle them.

The commands come from a dogfooding session in which an agent followed `SKILL.md` alone
([`cases/e2e-0001`](cases/README.md)). An excerpt of the transcript:

```text
$ uv run ${CLAUDE_SKILL_DIR}/scripts/match.py --run irr-runs/20260101T000000Z-0000000a
subject: input/no_meta.jpg
candidates: 3 (recompressed 1, resized 1, different 1)
copies: 2 (recompressed 1, resized 1)
M1 resized: https://forum.example.net/t/flood-pictures/88
M2 different: not confirmed as the same photo (pixels_differ): https://photos.example.com/river-landscape
M3 recompressed: https://www.example.org/news/2016/04/river-flood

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

The full transcript, from `board.py init` to the answer, is
[`docs/assets/readme/e2e-0001-transcript.txt`](docs/assets/readme/e2e-0001-transcript.txt). The
evidence image of the run shows the subject beside its earliest copy, the timeline of the copies
against the claimed day, and the crop the agent looked at:

![Evidence image of the synthetic case e2e-0001: the subject and its 2016 copy, the timeline of copies, and a crop](docs/assets/readme/e2e-0001-evidence.jpg)

Both files are regenerated offline from the case's committed recordings with one command, after
cloning the repository (it needs only [`uv`](https://docs.astral.sh/uv/) and exiftool):

```bash
uv run python scripts/dev/readme_demo.py --out demo
```

## Install

1. Install [`uv`](https://docs.astral.sh/uv/), exiftool and ffmpeg (a Chromium-based browser is optional).
2. Run `npx skills add mldll/is-it-really-real --skill is-it-really-real` in your project (`-g` installs it for every project).
3. Ask your agent "Is this photo really from ...?" with the file; it runs `doctor.py` first and asks before any upload.

Agent folders, manual installation, pinned versions, updates and removal:
[`docs/INSTALL.md`](docs/INSTALL.md).

## Case studies

Four items of the end-to-end validation of November 2026, each with a published fact-check: an
agent with only the installed skill checked the file and the claim that came with it, and the
maintainer answered the skill's one question. No media is reproduced here; each item links its
review. These items also shaped the fixes that followed, so they illustrate the skill rather than
measure it (the measure is the benchmark below). Details per run:
[`docs/VALIDATION.md`](docs/VALIDATION.md#m6-agent-integration-closed-2026-11-30).

**A train derailment photo shared with a new date.** The claim: the photo shows a train that
derailed near Toledo on 28 October 2026. The skill found copies of the same picture on two
independent news sites, both archived on 19 January 2026, nine months before the claimed day.
Verdict: `OUT_OF_CONTEXT` (high). The first run without API keys stopped on a broadcaster's
logo-branded card and ended `UNVERIFIED`; after two fixes (a search goes on past a copy that
cannot decide, and a logo overlay is no edit) a later run reached the verdict. Review: [Maldita](https://maldita.es/desinfo/20261028/imagen-muestra-un-el-tren-descarrilado-en-toledo-el-28-de-octubre-de-2026/).

**A picture of a burning plane after a cartel leader's death.** The claim: the picture shows an
aircraft on fire after the killing of a cartel leader in Mexico, February 2026. The skill found
the review's own identical copy, which is also the earliest archived copy, on a page that states
the picture was made with AI and rates it so, and a second fact-checker's copy as an independent
origin. No detector decided it.
Verdict: `AI_GENERATED` (medium). Review:
[Lead Stories](https://leadstories.com/hoax-alert/2026/02/fact-check-plane-fire-picture-after-cartel-leader-killing-is-ai-generated.html).

**A picture shared as an original news-agency photo.** The claim: the picture is an original AP
News photo of a US president. The skill found the agency original, but in shifted colours, so
the pixel comparison could not locate the edit, and the first runs ended `UNVERIFIED`. Since
then a review's own copy carrying an "altered" rating counts as evidence of an edit. Verdict:
`MANIPULATED` (medium), when the recorded runs were re-measured offline. Review:
[Lead Stories](https://leadstories.com/hoax-alert/2026/05/fact-check-its-an-edited-image-of-trump-not-original-ap-news-photo-showing-how-he-really-looked.html).

**A video shared as footage of US strikes in Iran.** The claim: the video shows recent US
strikes in Iran. The skill found a 2015 news page with a still of the same footage, but in
another rendition (a square still against the circulating vertical re-encode) that does not
align closely enough to count as a copy, and one fact-checker's review page refused automated
fetching. Verdict: `UNVERIFIED`, a miss: the review shows the video is older. Review:
[PolitiFact](https://politifact.com/article/2026/mar/02/these-videos-dont-show-us-strikes-in-iran-and-coun/).

## Results

The public benchmark, its method and its results on held-out fact-checked items are in
[`docs/BENCHMARK.md`](docs/BENCHMARK.md).

## Limitations

- **Detectors never decide.** Forensic regions, AI-image detector scores and the weather are
  capped and never pass a gate: no detector score moves a verdict out of `UNVERIFIED`
  ([`docs/EVIDENCE-RULES.md`](docs/EVIDENCE-RULES.md#4-evidence-kinds-and-caps)).
- **The keyless browser path is limited.** Without an API key the skill searches Bing and Google
  Lens in a visible browser window: Bing returns mostly similar pictures rather than copies, and
  Google Lens usually shows a picture puzzle that a person must solve within 2 minutes
  ([`docs/VALIDATION.md`](docs/VALIDATION.md#m3-provenance-closed-2026-11-05)).
- **Another rendition of a video does not match.** A still, a crop or a re-encode of the footage
  that a news or review page shows can differ too much in pixels from the circulating file to
  count as a copy
  ([`docs/VALIDATION.md`](docs/VALIDATION.md#m6-agent-integration-closed-2026-11-30)).
- **Edits against colour-shifted originals are not located.** An original known only in other
  colours or tones (a re-graded agency still) may not be confirmed as the same photo, and an edit
  against it is not located ([`docs/VALIDATION.md`](docs/VALIDATION.md#m6-agent-integration-closed-2026-11-30)).
- **Review sites that refuse fetches lend no rating.** A fact-check page that refuses automated
  clients cannot be read, so its rating counts for nothing
  ([`docs/dev/IDEAS.md`](docs/dev/IDEAS.md#i-024-a-web-archives-copy-of-a-review-page-that-refuses-automated-fetches)).
- **Rating denials are read in English only.** A non-English rating such as "falsely labelled as
  AI-generated" can be read as an AI rating
  ([`docs/dev/IDEAS.md`](docs/dev/IDEAS.md#i-027-rating-denials-in-the-ratings-tables-other-languages)).
- **No geolocation step.** The skill does not locate a picture from what it shows; a place claim
  is decided only by provenance, earlier copies, reviews or the sun check, and shadow directions
  are information only
  ([`docs/dev/IDEAS.md`](docs/dev/IDEAS.md#i-018-shadow-direction-as-a-decisive-sun-rule)).
- **One skill version per run.** Updating the skill in the middle of a run can change the
  evidence the board accepts; finish a run with the version that started it
  ([`docs/INSTALL.md`](docs/INSTALL.md#7-updates)).
- **Validated on Windows and Linux, not macOS.** Real-data runs were made on Windows 11 and
  replayed on Ubuntu; the offline tests run on both. macOS is expected to work but is untested
  ([`docs/VALIDATION.md`](docs/VALIDATION.md)).
- **The public benchmark is small.** It has 12 held-out items, so its rates come with wide
  intervals ([`docs/BENCHMARK.md`](docs/BENCHMARK.md)).

## Reverse image search: what to expect

To find earlier copies of a picture, the skill uploads a copy of it, with all metadata removed,
to reverse image search services. It does this only after you agree: one question per picture,
before any search, and nothing is asked while the search runs.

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
- [`docs/TESTING.md`](docs/TESTING.md), [`docs/VALIDATION.md`](docs/VALIDATION.md) and
  [`docs/BENCHMARK.md`](docs/BENCHMARK.md): how it is tested, offline, on real data and on a
  public benchmark
- [`docs/decisions/`](docs/decisions/README.md) and [`docs/research/`](docs/research/verification-landscape.md):
  why it is built this way

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). The project is developed with AI coding agents under a
spec, test and review workflow; the process documents are in [`docs/dev/`](docs/dev/WORKFLOW.md).

## License

[MIT](LICENSE)
