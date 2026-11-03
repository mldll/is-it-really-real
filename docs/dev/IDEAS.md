# Ideas (parked options)

Options that were considered and deliberately **not** planned: they are not needed now, but a
concrete situation could make them worth building. Unlike the backlog in `docs/dev/PLAN.md`
(committed follow-ups, each with the milestone it must be done by), an idea has no deadline
and may never be built.

- Each idea states the problem with a concrete use case, the proposal, why it is parked, and
  the **trigger**: the observation that should bring it back (a validation result, a regression
  case, a decision in a milestone kickoff).
- Milestone kickoff tasks (`Mx-00`) read the ideas whose trigger names their milestone or
  their subject. An idea that is taken up becomes a task or backlog item; mark it
  `Status: taken up in <task>`. An idea that is rejected for good is marked
  `Status: rejected (<reason>)`, not deleted, so it is not proposed again.
- Adding an idea needs no approval; building one follows the normal task workflow (an `[ARCH]`
  decision if it changes architecture, rules or scope).

Format: `## I-<NNN> <title>` with the fields below.

## I-001 Alias table for platform and service names

- Status: parked (M3-00: stays parked; ADR-0015 derives `domain:` origins from fetched URLs and
  counts one platform as one origin, which this table would refine)
- Origin: M1-02 evidence-auditor finding; discussed with the maintainer on 2026-10-26
- Related: backlog B-013 (origins derived from cited files, M3-00);
  `tests/adversarial/test_board_evidence_attacks.py::test_platform_and_service_aliases_have_one_key`

**Problem.** Origins are typed by the agent. Since the M1-02 follow-up fix, platform and
service names must be words joined by hyphens (`x`, `open-meteo`), which refuses domain and
underscore spellings (`x.com`, `open_meteo`). Aliases are still distinct keys:
`account:twitter/bbcnews` and `account:x/bbcnews` are one account but two origins, and so
are `service:openmeteo` and `service:open-meteo`. Items from them form two groups, so one
source counts twice (EVIDENCE-RULES section 5, invariant I3).

**Use case.** Claim C1 "the photo was taken on 1 March 2026". The only dating evidence is one
post by @BBCNews, found directly and again embedded in a quote-post. The agent records two
`read` items, strength 10 each, one as `account:x/bbcnews`, one as `account:twitter/bbcnews`.

| | Two keys (aliases unresolved) | One key |
|---|---|---|
| Groups for C1 | 2 | 1 |
| Score of C1 | ln 10 + ln 10 = 4.61 | ln 10 = 2.30 |
| Distinct `read` origins | 2 | 1 |
| C1 status (section 8.2) | SUPPORTED | UNVERIFIED |
| Final verdict, if integrity is `AUTHENTIC_CAPTURE` | AUTHENTIC, confidence high | UNVERIFIED |

One post is presented as two independent confirmations. Verdicts that need gate tags
(`OUT_OF_CONTEXT`, `AI_GENERATED`, `MANIPULATED`) still need their tag, which aliases cannot
create; but once the tag is present, a duplicated alias can push a score that was below T over
it (EVIDENCE-RULES sections 8.1 and 8.2), and it can raise any confidence.

**Proposal.** A closed table in `skills/is-it-really-real/data/` mapping aliases to one
canonical name, e.g. platforms `x` <- `twitter`; `youtube` <- `yt`; `telegram` <- `tg`, and
services `open-meteo` <- `openmeteo`. `normalize_origin` replaces an alias by its canonical
name; unknown names are either accepted with a `check` warning or refused (to decide).

**Why parked.**

- It is world knowledge that must be maintained by hand (new platforms, renames), which the
  maintainer prefers to avoid.
- It only fixes honest spelling variants. An agent can still name one source in two
  unrelated ways (`account:x/bbcnews` and `account:x/bbc-mirror` for the same post); no
  table catches that. B-013 (origins derived from the cited file's recorded URL, domain only)
  addresses both and needs no list: redirects already map `twitter.com` to `x.com`.
- Until then the agent can declare such copies with `board.py origins merge` (M1-04), and a
  wrong merge only lowers independence.

**Trigger.** Reconsider if, after B-013 (M3-00 onwards), regression cases or `[MAINTAINER]`
validation runs (M3-08, M6-05) show the same account or service counted twice under alias
names, or if per-account origins on one platform (`account:` instead of `domain:x.com`) are
needed and cannot be derived from the cited file alone.

## I-002 A trusted capture time or place that differs from the claim contradicts it

- Status: parked (M3-00: stays parked, ADR-0016 section 6; no real recycled file with a trusted
  capture manifest yet)
- Origin: M2-00 (ADR-0013, section 4)
- Related: EVIDENCE-RULES 8.2 (`CONTRADICTED` gates)

**Problem.** A trusted C2PA capture manifest whose signed capture time is 2019 says the photo
was not taken in 2026, but under ADR-0013 it only withholds `C2PA_CAPTURE` from the 2026 time
claim. `CONTRADICTED` needs `EARLIER_COPY`, `CONTEXT_CONTRA` or `FACTCHECK_MATCH`, so the claim
stays `UNVERIFIED` unless an earlier copy is found online.

**Use case.** A recycled photo from a newsroom camera with signed capture, reposted as "taken
today"; no earlier copy is indexed. The signed time alone settles the claim.

**Proposal.** A tag `C2PA_TIME_CONTRA` (and a place counterpart) from `irr.intake/1`: a trusted
capture with a signed, zoned capture time outside the claim's interval by more than a tolerance;
accepted by 8.2 as a `CONTRADICTED` gate.

**Why parked.** A new gate tag is a rules change; M2 first needs real data on how many real
files reach `Trusted` at all (M2-08), and camera clocks are often wrong (the tolerance needs
data).

**Trigger.** M2-08 or M3-08 validation finds trusted capture manifests on recycled media, or
M3-00 designs `EARLIER_COPY` and its tolerance.

## I-003 A composite with AI elements as a manipulation signal

- Status: taken up in M3-11, placed by M3-00 (backlog B-049; direction approved by the maintainer on
  2026-10-27: tag `C2PA_AI_EDIT`, a `MANIPULATED` gate, ADR-0013 section 2); M2-08 found a
  real signed composite (B-049)
- Origin: M2-00 (ADR-0013, section 2)

**Problem.** A trusted C2PA manifest declaring `compositeWithTrainedAlgorithmicMedia` (for
example a photo with a generative fill) gets no gate tag: it is neither a capture nor wholly
AI-generated. The signed declaration is strong evidence that the picture was altered.

**Use case.** A press photo edited with a generative fill tool that signs its edits; the report
should say it was altered, while `MANIPULATED` today needs `LOCAL_EDIT` from `match.py`.

**Proposal.** A tag (for example `C2PA_EDIT_AI`) accepted by 8.1 step 3 as a `MANIPULATED`
gate, or a `LOCAL_EDIT`-like reading of the manifest's region-of-interest assertions.

**Why parked.** Needs a rules change and the M3 definition of `LOCAL_EDIT`, and real signed
composites to look at.

**Trigger.** M3-00 (`LOCAL_EDIT`) or M4-00 (manipulation signals), or M2-08 finds such files.

## I-004 `write_output` checks the envelope's run ID

- Status: parked
- Origin: M2-10 (optional follow-up)

**Problem.** `RunDir.write_output` records any envelope it is given, also one whose `run_id`
names another run.

**Use case.** A script that builds its envelope from another run's data would record an output
the board then refuses as an envelope of another run, with a less direct message.

**Proposal.** Refuse an envelope whose `run_id` differs from the run's in `write_output`.

**Why parked.** The board already refuses envelopes of another run, so nothing wrong can be
counted; no script builds envelopes that way.

**Trigger.** A script writes envelopes built from another run's data.

## I-005 Shorter error text for a malformed ledger line

- Status: parked
- Origin: M2-10 (optional follow-up)

**Problem.** A malformed line of `.irr/outputs.jsonl` is reported with pydantic's validation
text on stderr, as invalid envelopes are; the ledger is untrusted, so that text can echo
whatever the line holds.

**Use case.** An agent reads stderr of a run whose ledger someone edited.

**Proposal.** Report the line number and the failing field names only.

**Why parked.** The text is bounded and goes to stderr, not into outputs; no case of harm.

**Trigger.** Ledger or envelope errors reach an agent from untrusted runs.

## I-006 Yandex Cloud Search API for reverse image search

- Status: parked
- Origin: M3-00 (ADR-0014 decision 3)

**Problem.** API mode offers TinEye and Google Cloud Vision. Yandex finds copies on Russian- and
Ukrainian-language sites that the two others index poorly.

**Use case.** A photo from the war in Ukraine recycled on Telegram channels and Russian news
sites; manual search on Yandex finds it, the two APIs do not.

**Proposal.** A third engine adapter for the official `searchByImage` method of the Yandex Cloud
Search API (service account, API key, billing account; about USD 7.50 per 1,000 searches),
behind `--allow-upload` like the others.

**Why parked.** It needs a billing account in a jurisdiction Yandex Cloud serves, and returns no
dates; manual Yandex links already cover the use case.

**Trigger.** M3-08 or M6-05 cases where only Yandex found the earlier copy, and a maintainer or
contributor who can hold a Yandex Cloud account.

## I-007 Engine crawl dates or declared page dates as gate times

- Status: parked
- Origin: M3-00 (ADR-0016 section 2, "Alternatives")

**Problem.** `EARLIER_COPY` uses only a Wayback capture of the image URL whose digest matches
the fetched bytes. TinEye's `crawl_date` and a page's declared publication date are ignored by
the gates, so an earlier copy that the Wayback Machine never stored cannot decide
`OUT_OF_CONTEXT`.

**Use case.** A news photo from 2019, on a regional site never archived as an image, found by
TinEye with a 2019 crawl date, reposted in 2026 as new.

**Proposal.** Accept a TinEye crawl date (a third party's record, but of a page that may have
changed) or a declared date older than the claim by a larger tolerance (for example 30 days) as
a weaker `EARLIER_COPY` source, possibly needing two of them from distinct origins.

**Why parked.** Both can be wrong in ways the board cannot check (a page edited later, a
backdated article), and M3 has no real data on how often archive captures are missing.

**Trigger.** M3-08's archive-cost table shows that many genuine earlier copies have no
digest-matched capture.

## I-008 Save Page Now for pages the skill relies on

- Status: parked
- Origin: M3-00 (ADR-0014 decision 6)

**Problem.** A page cited as `read` evidence can change or disappear after the run; the run keeps
its own copy, but no third party does.

**Use case.** A report shared with others cites a page that is edited the next day; an archive
capture made during the run would let readers check it.

**Proposal.** An opt-in `fetch.py --archive` that asks the Wayback Machine's Save Page Now 2 to
capture each fetched page (account keys from the environment), and records the capture URL.

**Why parked.** It publishes the URL to a public archive (a privacy decision for the person),
needs an account, and is rate limited; nothing in the verdict needs it.

**Trigger.** M6 report design asks for durable links, or users ask for it.

## I-009 Baidu in browser mode

- Status: parked
- Origin: M3-14 (ADR-0019 section 2)

**Problem.** Browser mode searches Bing and Google Lens. Baidu indexes Chinese-language pages that
both cover poorly.

**Use case.** A picture recycled on Chinese-language news sites or social platforms, where the
earlier copy is only on such pages.

**Proposal.** A third adapter and parser (`irr_common/engines/baidu_web.py`) for Baidu's image
search page, built like the Bing and Google Lens ones (M3-15, M3-17).

**Trigger.** A validation or user case where the earlier copy is found only on Chinese-language
pages.
