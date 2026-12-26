# Architecture decision records

One file per decision: `NNNN-short-title.md`, never renumbered. Status is one of `proposed`,
`accepted`, `superseded by NNNN`. An ADR records a decision about how the skill works or how this
repository works for contributors (evidence rules, architecture, the checks a PR must pass). From
M7-13 on it is published once the maintainer has decided, with `Status: accepted`; its options are
worked out before that in the maintainer's planning (`docs/dev/WORKFLOW.md`, "Task lifecycle").
Earlier ADRs were merged as `proposed` and accepted later.

Template:

```markdown
# NNNN. Title

- Status: accepted
- Date: YYYY-MM-DD
- Decided by the maintainer on YYYY-MM-DD

## Context
What forces the decision.

## Decision
What we do.

## Consequences
What becomes easier, harder, or riskier.

## Alternatives considered
Each with the reason it was not chosen.
```

| ADR | Title | Status |
|---|---|---|
| [0001](0001-agent-skill-packaging.md) | Package as an Agent Skill; no model calls in project code | accepted |
| [0002](0002-single-skill-two-modes.md) | One skill with media and claims modes | accepted |
| [0003](0003-offline-first-testing.md) | Offline-first testing; real data validated by the maintainer | accepted |
| [0004](0004-gated-two-axis-verdicts.md) | Gated, two-axis verdict model with `UNVERIFIED` default | accepted |
| [0005](0005-ci-system-tools.md) | CI installs no system tools until M2 (revisit at M2-00) | superseded by 0010 |
| [0006](0006-windows-runtime-support.md) | Skill scripts run on Windows; development stays on Linux | accepted |
| [0007](0007-gate-items-and-tag-inputs.md) | Gate tags count only on gate items; predicates see no agent-chosen fields | accepted |
| [0008](0008-verdict-rule-gaps.md) | Unsigned AI metadata conflicts with a capture; AUTHENTIC needs a context claim; weightless items decide nothing | accepted |
| [0009](0009-check-violations.md) | `check` re-applies every add-time file rule; changed merge files and stored tags are violations | accepted |
| [0010](0010-ci-system-tools-restored.md) | CI installs exiftool and ffmpeg again: Ubuntu packages on Linux, Chocolatey on Windows | accepted |
| [0011](0011-output-ledger.md) | Script outputs are tied to script runs and to the subject; families are declared per schema | accepted |
| [0012](0012-predicate-errors-unverified.md) | A failing gate predicate makes the verdict UNVERIFIED | accepted |
| [0013](0013-c2pa-and-metadata-gates.md) | C2PA tags need a trusted signer; intake tags are computed per subject file; the conflict check reads every kind | accepted |
| [0014](0014-reverse-search-engines-and-upload-policy.md) | Reverse image search: manual links by default, official APIs behind an upload opt-in, no browser automation | accepted |
| [0015](0015-fetched-files-and-derived-origins.md) | Read evidence cites fetched files; origins of outside sources come from recorded URLs | accepted |
| [0016](0016-matching-timeline-and-provenance-tags.md) | Match classes, archive-backed first-seen times and the provenance tags | accepted |
| [0017](0017-intake-gate-revisions.md) | Intake gates after real files: a signed generative edit is a manipulation, capture needs a clean store | accepted |
| [0018](0018-provenance-rule-fixes.md) | Provenance rule fixes from the M3 audits: one picture counts once, no earliest copy on a tie, edits wait for every lookup | accepted |
| [0019](0019-reverse-search-browser-mode.md) | Reverse image search in a local browser by default, official APIs in addition, the agent's browser tool as fallback | accepted |
| [0020](0020-pictures-of-page-only-candidates.md) | A candidate that names only a page is compared through the pictures its page lists | accepted |
| [0021](0021-forensic-and-ai-generation-signals.md) | Forensic signals are capped detector evidence of the subject; open generator watermarks are an unsigned AI declaration | accepted |
| [0022](0022-intake-source-type-and-template-revisions.md) | Intake: retired and composite source types, malformed action templates | accepted |
| [0023](0023-provenance-rule-decisions-from-m3.md) | Provenance rules after M3: the agent's own items, archives, redirect hubs, pictures without a page, the earliest copy and matching | accepted |
| [0024](0024-ci-modes-and-local-gate.md) | CI modes: the session's full verify is the gate while the repository is private | accepted |
| [0025](0025-rule-decisions-from-m4.md) | Rule decisions after M4: detector targets, search echoes, web archives, open redirects, shared hosts, uncited timelines | accepted |
| [0026](0026-context-and-factcheck-gates.md) | Context and fact-check gates: the sun decides day or night, weather informs, a fact-check counts when its page shows the picture | accepted |
| [0027](0027-agent-procedure-report-and-evidence-image.md) | Agent integration: `SKILL.md` as a checklist with one-level references, a report from a current verdict in three user-selectable modes, a settings file, an evidence image, and a crop tool | accepted |
| [0028](0028-rule-decisions-carried-into-m6.md) | Rule decisions carried into M6: observed items cite pictures, captures need exiftool, every subject file counts, output guards, and the open echo and context gaps | accepted |
| [0029](0029-open-notes-and-two-origin-ai.md) | Open notes in every verdict, and two origins for an unsigned AI signal | accepted |
| [0030](0030-rule-decisions-from-m6-05.md) | Rule decisions from the M6-05 runs: border overlays, a review's own picture, fact-check AI and edit ratings, video frames, alignment stability, the signature time of a capture, a strength floor and clamps | accepted |
| [0031](0031-rule-decisions-from-m6-12.md) | Rule decisions from the M6-12 re-validation: a withdrawn item is checked only for its file, a review page named by its article slug | accepted |
| [0032](0032-rule-decisions-carried-into-m7.md) | Rule decisions carried into M7: what measures the subject, the origins of an unsigned AI signal, a timeline for every matched copy, every timeline kept, video frames between keyframes, withdrawal checks | accepted |
| [0033](0033-benchmark-and-release.md) | Benchmark, installation and the first release: a frozen held-out set scored against published fact-checks, `npx skills add`, the release procedure | accepted |
| [0034](0034-releases-and-update-channels.md) | Releases and update channels: a `stable` branch for updates, one minor release per milestone, a version-only release PR | accepted |
| [0035](0035-open-judgement-mode.md) | The open judgement mode: the agent's own verdict beside the board's, the setting `judgement` (default `open`), every question at the start, scoring per mode | accepted |
| [0036](0036-claims-mode.md) | Claims mode: text claims of a post or article, claims tied to their words, influence-network and copied-text origins, claims-mode gates and verdicts | accepted |
| [0037](0037-one-python-version.md) | One Python version, 3.14, for running and testing: `requires-python = "==3.14.*"`, Linux and Windows tested on 3.14 alone, Windows with `pytest -n auto` | accepted |
| [0038](0038-rule-decisions-after-claims-mode.md) | Rule decisions after claims mode: one fact-checker entry is one origin, a "false" rating of a fakery claim gives no tag, names with `ß`, translated copies that hide the site, new labels | accepted |
| [0039](0039-claims-mode-extended.md) | Claims mode, extended: a listed statistics office supports its own figure alone, the text of a PDF, more archive and proxy forms, no comparison of short texts, a statement about a private person is never a claim | accepted |
