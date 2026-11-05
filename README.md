# is-it-really-real

**Is it real, edited, AI-made, or just out of context?**

An agent skill that checks whether a photo or video is what it claims to be, and shows its
evidence. Give your coding agent an image or a video plus the claim that came with it
("taken in this city yesterday after the storm"), and it comes back with a verdict, the earliest
copies it could find, and a table of evidence in which every line points at a file a script
produced.

> **Status: pre-alpha, under active development. Not ready for use.**
> Progress is tracked in [`docs/dev/PLAN.md`](docs/dev/PLAN.md).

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

| Verdict | Meaning |
|---|---|
| `AUTHENTIC` | Genuine capture, and the claimed time, place and event are supported |
| `OUT_OF_CONTEXT` | Real media, but it predates or contradicts the claimed context |
| `MANIPULATED` | Content was altered compared with an earlier version |
| `AI_GENERATED` | Synthetic media, established by provenance, not by a detector alone |
| `UNVERIFIED` | Not enough evidence for any of the above |

A second mode for **checking text claims** (posts and news articles) is planned after the media
mode ships.

## Planned installation

The skill is a standard [Agent Skill](https://agentskills.io) folder (`SKILL.md` plus Python
scripts run with [`uv`](https://docs.astral.sh/uv/)), intended to work with any agent that reads
`SKILL.md` files and runs shell commands. Installation instructions will be published with the
first release.

## Responsible use

Use it on media you are allowed to analyse. The skill does not do face recognition or search for
people, and it uploads media to third-party search services only when explicitly allowed.
Verdicts describe media and its context, never the honesty of a person.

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

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): layers, data flow, scripts
- [`docs/EVIDENCE-RULES.md`](docs/EVIDENCE-RULES.md): the verdict model and its rules
- [`docs/SCRIPT-CONTRACT.md`](docs/SCRIPT-CONTRACT.md): what every script must do
- [`docs/TESTING.md`](docs/TESTING.md) and [`docs/VALIDATION.md`](docs/VALIDATION.md): how it is
  tested, offline and on real data
- [`docs/decisions/`](docs/decisions/README.md) and [`docs/research/`](docs/research/verification-landscape.md):
  why it is built this way

## Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md). The project is developed with AI coding agents under a
spec, test and review workflow; the process documents are in [`docs/dev/`](docs/dev/WORKFLOW.md).

## License

[MIT](LICENSE)
