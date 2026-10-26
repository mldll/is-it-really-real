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

- Status: parked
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
