# M7-12: [ARCH] Split the planning documents into a private repository

- Status: outline
- Tags: [ARCH]
- Depends on: nothing for the decision; the move (M7-13) runs after M7-07 to M7-11 and before M7-99
- Read first: the maintainer's private planning repository (task M7-12 there)

## Goal

Before the release, internal planning documents (plan details, open questions, validation runbooks and notes) move
to a private repository of the maintainer. This repository keeps the skill, its user and design documents, and
tasks once they are properly formulated. The documents already committed stay in this repository's history.

The details of this task (what moves, how the two repositories work together, the contribution model) are kept in
the private planning repository. Sessions that cannot read it stop and ask the maintainer.

## Deliverables

Decided in the private task. In this repository: an ADR recording the decision (merged as `proposed`) and the
spec of M7-13, the move itself (files, links, tests, `CLAUDE.md`, the task tooling). M7-13 starts only after the
maintainer approves the ADR. The move changes documents, tests and tooling, not the skill, so the M7-11 release
checks do not need repeating; M7-04's audit runs on the result.

## Decisions

## Outcome

## Follow-ups
