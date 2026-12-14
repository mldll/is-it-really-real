# M8-03: The report and answer of an open run

- Status: done
- Tags: none
- Depends on: M8-02
- Read first: ADR-0035 sections 2 and 5, ADR-0027 sections 3 and 6, `skills/is-it-really-real/scripts/report.py`,
  `irr_common/report_model.py`, `irr_common/report_build.py`, `irr_common/report_render.py` (`render_answer`),
  `irr_common/report_text.py` (`AGENT_LINE`, the wording check), `data/report-verdict-terms.json`,
  `tests/test_report_modes.py`, `tests/test_report_m6_15.py`, `tests/test_m7_10_answer.py`

## Goal

In an open run the agent states its own verdict through `report.py`, and the report and `answer.md` show it beside
the rules' verdict (ADR-0035 sections 2 and 5). The agent's verdict is one of the five values, or a new label with
its nearest value; a decided one names the items it rests on. A strict run is unchanged, byte for byte.

## Deliverables

- `report.py`: the new flags, their checks, the open header and wording check, the module docstring, `--help`.
- `irr_common/report_model.py`: `ReportResult.judgement` and `ReportResult.agent_verdict`.
- `irr_common/report_build.py`, `report_render.py`, `report_text.py`: the open header, the answer's open lines, the
  new fixed sentences.
- `docs/ARCHITECTURE.md` (the `report.py` row and the run-directory note on `report/`).
- Tests: a new `tests/test_report_open.py`; the strict tests pass unchanged.

## Interface

**Flags** (taken in an open run only; each in a strict run is exit 2 `this run's judgement is strict: --verdict is
not taken`):

| Flag | Value | Rule |
|---|---|---|
| `--verdict` | one of the five verdict values, or a new label `^[A-Z][A-Z0-9_]{2,39}$` | required in an open run (exit 2 without it). A label may not be an integrity or claim-status name (`AUTHENTIC_CAPTURE`, `UNKNOWN`, `CONFLICT`, `SUPPORTED`, `CONTRADICTED`) |
| `--nearest` | one of the five | required with a new label, refused with one of the five |
| `--why-new` | text, at most 300 characters | required with a new label, refused with one of the five: why none of the five fits |
| `--confidence` | `low`, `medium`, `high` | required when the verdict (or its nearest) is not `UNVERIFIED`; refused for `UNVERIFIED` |
| `--verdict-sentence` | text, at most 300 characters | required in an open run: the verdict in the agent's words |

The run must have report mode `agent` (M8-02 guarantees it; `--text` stays required). Text flags are cleaned like
the draft (Unicode Cc and Cf removed, whitespace collapsed) and stored as the agent's words (`{"text", "agent":
true}`).

**Citations.** A decided agent verdict (the verdict, or its nearest, other than `UNVERIFIED`) needs the draft to
name at least one active evidence item, as `E<n>` or `{{quote:E<n>}}`. Exit 2 when none is named: `the agent's
verdict <V> names no evidence item: name the items it rests on (E<n>)`. Any `E<n>` the draft names that is not on
the board, or is withdrawn, is exit 2 naming it.

**The record** (`irr.report/1`, fields with defaults so earlier records still load):

```python
class AgentVerdict(BaseModel):
    value: str  # one of the five, or the new label
    nearest: Verdict  # = value for one of the five
    new_label: bool
    why_new: AgentText | None
    confidence: Literal["low", "medium", "high"] | None  # None for UNVERIFIED
    sentence: AgentText
    cited: list[str]  # the active E<n> the draft names, in order of first mention
    differs: bool  # nearest != the rules' verdict, or new_label


class ReportResult(BaseModel):
    ...
    judgement: Literal["strict", "open"] = "strict"
    agent_verdict: AgentVerdict | None = None  # set exactly when judgement is open
```

**The open header** of `report.md` (mode `agent`), replacing the strict header's first lines:

```
**Agent's verdict: <VALUE>** (<confidence>) - <sentence>
[New label; nearest verdict: <NEAREST>. Why none of the five fits: <why_new>]
The rules give: <BOARD VERDICT> (<board confidence>). [The agent's verdict differs from the rules'.]
Integrity (rules): ... ; claims (rules): C1 ..., C2 ...
The text below was written by the agent; the verdict above is the agent's, the rules' verdict is shown beside it.
```

The fixed sentences live in `report_text.py`. Sections 1-10 of `report.json` stay the rules' template report (the
same facts in both modes).

**The wording check in an open run** compares the draft and the flags' text with the agent's verdict: a phrase of
a verdict other than the agent's nearest and the rules' verdict is refused; the label itself is allowed;
claim-status names are not checked. A strict run's check is unchanged.

**`answer.md` in an open run** begins with two lines, then the board facts as today:

```
Agent's verdict: <VALUE> (<confidence>) - <sentence>   [+ " Nearest: <NEAREST>." for a new label]
The rules give: <BOARD VERDICT> (<board confidence>).  [+ " The agent's verdict differs from the rules'."]
```

## Acceptance criteria

1. In a strict run, every new flag is exit 2, and `report.json`, `report.md` and `answer.md` are byte-identical to
   today's for the existing fixtures (`judgement` and `agent_verdict` are not written when they hold their
   defaults, or the record's hash is unchanged by another means the task chooses and states).
2. In an open run: `--verdict` missing, `--confidence` missing or wrongly given, `--nearest` or `--why-new` missing
   with a label or given with one of the five, a refused label, text over 300 characters: each exit 2, nothing
   written.
3. A decided agent verdict without a named active item is exit 2; an unknown or withdrawn `E<n>` is exit 2 naming
   it; an `UNVERIFIED` agent verdict needs no item.
4. The header and the answer's two lines for: the same verdict as the rules'; a different one ("differs"); a new
   label with its nearest; an agent `UNVERIFIED` beside a decided rules' verdict.
5. The open wording check: the rules' verdict named in the draft passes; a third verdict's phrase is refused; a
   claim-status name passes.
6. `report.json` holds `judgement: "open"` and `agent_verdict` with `cited` in order of first mention and
   `differs` as defined; a strict record loads with `judgement: "strict"`.
7. The record and `answer.md` are deterministic (same inputs, same bytes) and their sha256 are in the params as
   today.

## Out of scope

- The procedure and the person's questions (M8-04); the scorer (M8-05).
- `evidence.py` (unchanged: it draws what the board cites).
- Any board rule.

## Decisions

- **D1. Strict records stay byte-identical** by leaving `judgement` and `agent_verdict` out of the JSON at their
  defaults (`ReportResult._strict_as_before`, the pattern of `Claim.offset`); a validator requires `agent_verdict`
  exactly when `judgement` is `open`. The existing golden and report tests pass unchanged.
- **D2. Header layout:** each header line is its own Markdown paragraph (blank lines between), so a viewer does not
  join them. `UNVERIFIED` (the agent's nearest or the rules') shows `(not decided)` where a confidence stands, as
  the strict header does (G12). Claims read `C1 (time) CONTRADICTED`, comma-separated, or `none`.
- **D3. An open report's first line** is its own (`OPEN_MODE_LINE`): the agent-mode line says "the board's header",
  which an open run no longer has. Strict and agent-strict reports keep theirs.
- **D4. `UNVERIFIED` in the open wording check:** tied to a claim ID in its sentence it is a claim status and is not
  checked; untied it reads as a verdict, allowed only when it is the agent's nearest or the rules' verdict.
  `SUPPORTED` and `CONTRADICTED` are never checked. The strict check is the same function with one allowed verdict
  (`wording_violations(..., also=None, label=None)`), unchanged in behaviour.
- **D5. The items a draft names** are read on the draft as `report.md` shows it (`clean_draft`, then `seen_text`),
  a quote placeholder read as its item, with web addresses removed: an `E<n>` in an HTML comment, a link target or a
  URL is no citation (reviewer finding). The first unknown or withdrawn one is named. An `UNVERIFIED` agent verdict
  may name items or none.
- **D6. Text flags** are measured after cleaning (Cc and Cf removed, whitespace collapsed): empty or over 300
  characters is exit 2. Order of checks: the flags (exit 2) before the verdict is read; then the items (exit 2);
  then the wording (exit 1), the draft first, then `--verdict-sentence` and `--why-new`.
- **D7.** `report.py`'s summary gains one line for an open run (`agent's verdict: <V> (nearest <N>[, differs from
  the rules' verdict])`); a strict run's summary is unchanged. `tests/test_report.py`'s `new_run` and `board_for` take a
  `judgement` argument (default `strict`).

- **D8. `AgentVerdict` checks its own fields:** a value of the five is its own nearest with no reason; a new label
  has a reason and differs; a confidence exactly when the nearest is decided.

## Outcome

`report.py` takes the agent's verdict in an open run (`--verdict`, `--confidence`, `--verdict-sentence`, and
`--nearest` with `--why-new` for a new label) and refuses each of them in a strict run. `report.md` opens with the
agent's verdict, then the rules' verdict, integrity and claim statuses, and says when the two verdicts differ.
`answer.md` gets the same two lines. A decided agent verdict must name the active items it rests on (`E<n>`). The
open wording check allows the agent's nearest verdict and the rules' verdict, and nothing else. The record gains
`judgement` and `agent_verdict`; a strict record is byte-identical to before. Tests: `tests/test_report_open.py`
(73 tests, by AC).

## Follow-ups

- **A label that is a wording-check phrase word or contains a verdict name** (e.g. `NOT`, `AUTHENTIC_COPY`) can
  hide words from the open wording check, because `_without_label` removes the label from the text before the
  check. Restricting which labels are allowed is a rule question for the maintainer (ADR-0035 section 2 names only
  the integrity and claim-status names).
- No test pins the order of checks across exit 2 and exit 1 when one input breaks several rules (D6).
- `SKILL.md` and `references/media-method.md` still describe `--report <mode>` alone and none of the open flags:
  M8-04.
