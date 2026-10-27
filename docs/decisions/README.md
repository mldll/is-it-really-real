# Architecture decision records

One file per decision: `NNNN-short-title.md`, never renumbered. Status is one of `proposed`,
`accepted`, `superseded by NNNN`. A decision that changes `docs/EVIDENCE-RULES.md` or the verdict
model needs maintainer approval before its status becomes `accepted`.

Template:

```markdown
# NNNN. Title

- Status: proposed
- Date: YYYY-MM-DD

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
| [0005](0005-ci-system-tools.md) | CI installs no system tools until M2 (revisit at M2-00) | accepted |
| [0006](0006-windows-runtime-support.md) | Skill scripts run on Windows; development stays on Linux | accepted |
| [0007](0007-gate-items-and-tag-inputs.md) | Gate tags count only on gate items; predicates see no agent-chosen fields | accepted |
| [0008](0008-verdict-rule-gaps.md) | Unsigned AI metadata conflicts with a capture; AUTHENTIC needs a context claim; weightless items decide nothing | accepted |
| [0009](0009-check-violations.md) | `check` re-applies every add-time file rule; changed merge files and stored tags are violations | accepted |
