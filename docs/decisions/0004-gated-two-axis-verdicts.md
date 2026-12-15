# 0004. Gated, two-axis verdict model with `UNVERIFIED` default

- Status: accepted
- Date: 2026-10-22

## Context

- Most misleading media is authentic media placed in a false context, so "real or fake" is the
  wrong single question.
- AI-image and forensic detectors produce frequent false positives on authentic photos; they must
  not decide verdicts alone.
- Repetition across many sites can fake consensus; copies of one origin are not independent.
- Automated systems overstate confidence; "not enough evidence" must be an acceptable answer.

## Decision

- Model two axes: **integrity** of the pixels and **context claims** (time, place, event,
  source), combined by a fixed precedence into one verdict.
- Every verdict needs a **gate tag** computed by the board from script outputs; the agent cannot
  assert gate tags.
- Cap evidence strength by kind (computed > read > observed/detector > inferred), cap total
  detector contribution, and count each origin once.
- Default to `UNVERIFIED` and report what is missing.
- The exact rules live in `docs/EVIDENCE-RULES.md`, which is the specification for `board.py`.

## Consequences

- Some true fakes will be reported as `UNVERIFIED` when provenance cannot be found. This is
  intended: false confidence is worse than no verdict.
- Each new script that can satisfy a gate must register a predicate and tests.
- Thresholds and caps are explicit and testable; changing them requires an ADR.

## Alternatives considered

- **Single probability of "fake":** hides the reason and invites over-trust. Rejected.
- **Let the agent decide freely from evidence:** reproduces the failure modes of asking a chatbot.
  Rejected.

### Amendment (2026-12-14, ADR-0035): the open judgement mode

Decided by the maintainer on 2026-12-14 ([ADR-0035](0035-open-judgement-mode.md), "Amendments to
earlier decisions"; implemented by M8-02 to M8-04).

The rejected alternative "let the agent decide freely from evidence" is taken up as the open
mode, with the evidence still file-backed and the board's verdict still derived and shown.
