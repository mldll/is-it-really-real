# M7-12: [ARCH] Split the planning documents into a private repository

- Status: awaiting-maintainer (decisions recorded in the private planning repository; approval sets this spec to
  `done`)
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

Decided and recorded in the private task: the decision concerns planning, not how the skill works, so it has no
public ADR. In this repository: the spec of M7-13, the move itself (files, links, tests, `CLAUDE.md`, the task
tooling). M7-13 starts only after the maintainer approves this task. The move changes documents, tests and
tooling, and in the skill only four comments and docstrings, so the M7-11 release checks do not need repeating
(the exception is stated in M7-13's spec; the maintainer confirms at M7-99); M7-04's audit runs on the result.

## Decisions

- Decided by the maintainer on 2026-12-10, in this task's session, after options with trade-offs. The record is
  the private planning repository's task M7-12 (the options, the decisions, the walk-through and the private side
  of the move); no ADR, because the decision concerns planning, not how the skill or the public checks work.
  The public consequences are specified in M7-13.

## Outcome

- The decisions, in short: published specs are the public task list; the plan, backlog, parked ideas, runbooks
  and planning skills are private; implementation happens in sessions on this repository, planning in sessions on
  the private one; contributing after the release as specified in M7-13.
- `docs/dev/tasks/M7-13-move-planning-documents.md` (`ready`, starts when this task is approved): the public PR of
  the move. Its private side is specified in the private repository.

## Follow-ups

- Kept in the private repository's task M7-12 (a public roadmap, publishing from a cloud session, claims for
  outside contributors) - by: after M7-99.
