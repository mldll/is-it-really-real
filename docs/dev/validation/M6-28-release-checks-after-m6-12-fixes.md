# M6-28: Release checks and the tier-A re-check after M6-25 to M6-27

- Status: done
- Prepared by: Claude, 2026-11-30
- Run by: a local Claude session on the maintainer's machine, 2026-11-30

## Purpose

Show, on one commit of `main` with M6-25, M6-26 and M6-27 merged, that:

- the three fixes do on the M6-12 data what they promise (task spec, step 1):
  - M6-25: the five tier-A copies whose `verdict` refused (M6-12 F1) give their projected verdict directly;
  - M6-27: keyless R5's review copy gets `FACTCHECK_AI` on a match record made with the installed slug table, and
    the other tier-A records, made at `f4250cf` without it, keep every tag and verdict (M6-27 AC5);
  - M6-26: the answer of tier B's R2 names the earliest dated cited copy, M85;
- the milestone's release checks pass (the Linux full suite, and Windows on Python 3.11 and 3.14).

Everything runs offline, from records already on the machine. No live session and no key: the fixes change board
checks, a fact-check gate and report wording, which tier A's records cover.

Out of scope: new items, new searches, fixing what the re-check finds (backlog items or fix tasks before M6-99).
Changing a rule, cap, gate or table entry is out of scope too (`docs/dev/WORKFLOW.md`, "Real-data validation").

## Prerequisites

- **Repository.** `main` with M6-25 to M6-27 and this runbook merged (`git switch main && git pull`), on the Windows
  machine, `uv sync` run once. `uv run skills/is-it-really-real/scripts/doctor.py` exits 0. Every step runs on this
  one commit.
- **M6-12's local data**, kept until M6 closes (`docs/dev/validation/README.md`, "Local test media"):
  - `~/irr-m6-12/tier-a/{nokeys,keys}/irr-runs/`: the 16 tier-A copies with their M6-12 records (`*-m612.json`);
  - `~/irr-m6-12/live/irr-runs/`: the four tier-B runs.
- **Docker Desktop**, started, for step B (the Linux full suite).
- **Idle machine** for step B.

## Conventions

- **Work folder** `~/irr-m6-12/m628/`: the skill at the new commit (`skill/`) and the copy of tier B's R2
  (`irr-runs/`). The M6-12 skill in `~/irr-m6-12/tier-a/skill/` stays as it is.
- **Records.** Tier A works on its existing copies, as M6-12 did. New records go to new paths (`*-m628.json`); the
  M6-05 and M6-12 records stay as they are. Tier B's live runs are never touched: step A.5 works on a copy.
- **Commands are Git Bash**, from the repository root. A Claude session's shell keeps no variables between calls:
  each block of A.2 to A.5 sets `M`, `S` and `T` in its first line and runs in one call.
- **Privacy.** Read records and print only what the tables need: verdicts, tags, classes, candidate IDs, dates and
  domains. Open no picture. Results name no person and no private post.

## Steps

### A. Tier-A re-check (offline)

**A.1 Setup:**

```bash
commit=$(git rev-parse --short HEAD); echo "commit $commit"
M=~/irr-m6-12/m628; mkdir -p "$M/skill" "$M/irr-runs"
git archive HEAD skills/is-it-really-real | tar -x -C "$M/skill"
S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts")
T=~/irr-m6-12/tier-a
```

Write the commit into the Results header.

**A.2 The five copies whose `verdict` refused (M6-25).** Their M6-05 items are already withdrawn and added again
(M6-12 A.3). Per copy, set `f` and `run` from this table:

| ID | `f` | `run` | Projected in M6-12 |
|---|---|---|---|
| R2 | `nokeys` | `20261124T164919Z-cda41ba6` | OUT_OF_CONTEXT (medium) |
| R3 | `nokeys` | `20261124T171150Z-ddeb649f` | OUT_OF_CONTEXT (medium) |
| R3 | `keys` | `20261124T224249Z-ddeb649f` | OUT_OF_CONTEXT (medium) |
| R8 | `nokeys` | `20261124T202103Z-73eaa246` | AUTHENTIC (medium) |
| R8 | `keys` | `20261125T124057Z-73eaa246` | AUTHENTIC (medium) |

```bash
M=~/irr-m6-12/m628; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts"); T=~/irr-m6-12/tier-a
f=nokeys; run=20261124T164919Z-cda41ba6
r=$(cygpath -m "$T/$f/irr-runs/$run")
MSYS_NO_PATHCONV=1 uv run "$S/board.py" check --run "$r"; echo "check exit $?"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" verdict --run "$r" --out report/verdict-m628.json; echo "verdict exit $?"
```

- **Pass:** `check` reports no violation, and `verdict` exits 0 with the projected verdict and confidence.
- The withdrawn items' `STRENGTH_UNCLAMPED` (R2, R3) and `GATES_CHANGED` (R8: tags gained, none lost) are gone. A
  violation that remains goes into the Notes column as printed.

**A.3 The other eleven copies (M6-27 AC5).** Their records were made at `f4250cf`, without the slug table's
sha256, so they keep the exact page comparison: `check` and `verdict` must give what M6-12 recorded. Keyless R5 runs
here first, before step A.4 changes its board.

| ID | `f` | `run` | M6-12 verdict |
|---|---|---|---|
| R1 | `nokeys` | `20261124T155626Z-906682b7` | OUT_OF_CONTEXT (medium) |
| R4 | `nokeys` | `20261124T175945Z-436b7b87` | AI_GENERATED (medium) |
| R5 | `nokeys` | `20261124T192231Z-9ecc3753` | AI_GENERATED (medium) |
| R6 | `nokeys` | `20261124T194433Z-26731cc2` | MANIPULATED (medium) |
| R7 | `nokeys` | `20261124T195713Z-03552316` | UNVERIFIED (none) |
| R1 | `keys` | `20261124T220944Z-906682b7` | OUT_OF_CONTEXT (medium) |
| R2 | `keys` | `20261124T221823Z-cda41ba6` | OUT_OF_CONTEXT (high) |
| R4 | `keys` | `20261124T225245Z-436b7b87` | UNVERIFIED (none) |
| R5 | `keys` | `20261125T114441Z-9ecc3753` | AI_GENERATED (high) |
| R6 | `keys` | `20261125T115900Z-26731cc2` | MANIPULATED (medium) |
| R7 | `keys` | `20261125T121232Z-03552316` | UNVERIFIED (none) |

```bash
M=~/irr-m6-12/m628; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts"); T=~/irr-m6-12/tier-a
f=nokeys; run=20261124T155626Z-906682b7
r=$(cygpath -m "$T/$f/irr-runs/$run")
MSYS_NO_PATHCONV=1 uv run "$S/board.py" check --run "$r"; echo "check exit $?"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" verdict --run "$r" --out report/verdict-m628.json; echo "verdict exit $?"
uv run python -c "import json,sys; a,b=(json.load(open(p,encoding='utf-8'))['result'] for p in sys.argv[1:]); print('result equal' if a==b else 'result differs in: '+', '.join(k for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)))" "$r/report/verdict-m612.json" "$r/report/verdict-m628.json"
```

- **Pass:** `check` reports no violation, and the last line prints `result equal`: every key of the verdict's
  `result` (verdict, confidence, claims, deciding gates, secondary findings, scores, integrity, notes) is that of
  M6-12.
- **Finding:** a difference in any key other than `notes`. A difference in `notes` alone is recorded with the
  changed wording; it is a finding only if a note now says something the run does not show.
- If `verdict` refuses (exit 1), it writes nothing and the comparison fails on the missing file: record the `check`
  output as printed instead. That is a finding.

**A.4 Keyless R5 on a new match record (M6-27).** `match.py` compares the recorded fetch outputs again, with no
network, and its record now carries the slug table's sha256. The M6 item on `H:ai_generated` (E11, which cites
`match/match-m612.json` at `/result/candidates/5`) is withdrawn and added again on the new record. The row is taken
by its image URL, since its candidate number may change:

```bash
M=~/irr-m6-12/m628; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts"); T=~/irr-m6-12/tier-a
f=nokeys; run=20261124T192231Z-9ecc3753
r=$(cygpath -m "$T/$f/irr-runs/$run")
MSYS_NO_PATHCONV=1 uv run "$S/match.py" --run "$r" --out match/match-m628.json; echo "match exit $?"
uv run python -c "import json,sys; old=json.load(open(sys.argv[1],encoding='utf-8'))['result']['candidates'][5]; new=json.load(open(sys.argv[2],encoding='utf-8'))['result']; rows=[(n,c['id'],c['class']) for n,c in enumerate(new['candidates']) if c['image_url']==old['image_url']]; print('old', old['id'], old['class'], '| new rows (index, id, class):', rows, '| slug table:', new['tools'].get('factcheck_slugs_sha256'))" "$r/match/match-m612.json" "$r/match/match-m628.json"
sha256sum "$M/skill/skills/is-it-really-real/data/factcheck-generic-slugs.json"
```

Expected: one new row, class `identical`, and a slug-table sha256 equal to the installed table's (the `sha256sum`
line). Set `i` from its index:

```bash
M=~/irr-m6-12/m628; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts"); T=~/irr-m6-12/tier-a
f=nokeys; run=20261124T192231Z-9ecc3753; i=<the index printed>
r=$(cygpath -m "$T/$f/irr-runs/$run")
MSYS_NO_PATHCONV=1 uv run "$S/board.py" evidence withdraw --run "$r" --id E11 --why "M6-28: re-cited on a match record of the installed skill (M6-27)"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" evidence add --run "$r" --target H:ai_generated --direction supports --kind computed --strength 10 --family match --file match/match-m628.json --pointer /result/candidates/$i --why "The review page's identical copy of the picture (M6-28 re-cite of E11 on the M6-27 record)"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" check --run "$r"; echo "check exit $?"
uv run python -c "import json,sys; [print(e['id'], e['target'], e['file'], e.get('pointer'), 'withdrawn' if e.get('withdrawn') else 'active', e.get('gate_tags')) for e in json.load(open(sys.argv[1],encoding='utf-8'))['result']['evidence'] if e.get('family') in ('match','firstseen')]" "$r/board.json"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" verdict --run "$r" --out report/verdict-m628-recited.json; echo "verdict exit $?"
```

- **Pass:** the new item's tags are `FACTCHECK_AI` and `NEAR_DUP`; `check` reports no violation; the verdict is
  AI_GENERATED, with `FACTCHECK_AI` (the new item) and `ORIGIN_AI` (E8) among the deciding gates.
- The confidence is recorded as the board derives it (M6-27 left it open: M6 is both the review copy and the
  earliest copy).
- E10 (M6 on the claim, `NEAR_DUP`) and E9 (M4, `FACTCHECK_MATCH`) stay on `match/match-m612.json`.
- The item list prints only the match and timeline items, without page quotes (Conventions, "Privacy").

**A.5 The answer's earliest-copy line on tier B's R2 (M6-26).** On a copy of the live run. The answer's lines come
from the board, not from the agent's draft, so a one-line draft stands in for it:

```bash
M=~/irr-m6-12/m628; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts"); T=~/irr-m6-12/tier-a
run=20261128T145627Z-cda41ba6
cp -r ~/irr-m6-12/live/irr-runs/$run "$M/irr-runs/"
r=$(cygpath -m "$M/irr-runs/$run")
printf '%s\n' "M6-28 re-check of the answer's earliest-copy line." > "$M/R2-draft.md"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" check --run "$r"; echo "check exit $?"
MSYS_NO_PATHCONV=1 uv run "$S/report.py" --run "$r" --text "$(cygpath -m "$M/R2-draft.md")" --out report/report-m628.json; echo "report exit $?"
grep -n "^\*\*\|Earliest copy" "$r/report/report-m628-answer.md"
```

- If `report.py` exits 1 for a stale verdict, run these on the copy (in the same block, after the lines that set
  `M`, `S`, `run` and `r`), then `report.py` and `grep` again, and note it:

  ```bash
  MSYS_NO_PATHCONV=1 uv run "$S/board.py" verdict --run "$r"; echo "verdict exit $?"
  MSYS_NO_PATHCONV=1 uv run "$S/evidence.py" --run "$r"; echo "evidence exit $?"
  ```

- **Pass:** the verdict line is OUT_OF_CONTEXT (high), as in M6-12. The earliest-copy line reads "none of an
  earliest class (a whole copy or a crop that covers the subject); earliest dated copy cited: M85 of
  `timeline/firstseen-b750fc6d.json`, archived 2026-01-19T07:57:09Z, bbc.com (near_duplicate)".

### B. Release checks (one after another, idle machine)

Step D of the M6-12 runbook at the new commit, from the repository root, logs in `~/irr-m6-12/release/`. Windows runs
Python 3.11 and 3.14 (3.14 is the newest installed; the Linux container uses what `uv` resolves, recorded in its
log). They also cover M6-13 and M6-19's open Windows criteria: the Python 3.11 settings depth (M6-13), and the
classes of the matching fixtures on Windows with the refinement (M6-19). Start Docker Desktop first.

```bash
R=~/irr-m6-12/release; mkdir -p "$R/verifyctx"
git rev-parse --short HEAD > "$R/commit.txt"
git archive --format=tar -o "$R/verifyctx/repo.tar" HEAD
cat > "$R/verifyctx/Dockerfile" <<'EOF'
FROM ubuntu:24.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git \
 && apt-get install -y libimage-exiftool-perl \
 && apt-get install -y --no-install-recommends ffmpeg
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH=/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /repo
COPY repo.tar /tmp/repo.tar
RUN tar -xf /tmp/repo.tar && rm /tmp/repo.tar \
 && git init -q && git config user.email ci@example.invalid && git config user.name ci \
 && git add -A && git commit -qm archive
RUN uv sync --frozen
EOF
docker build -t irr-verify:m628 "$R/verifyctx" > "$R/linux-build.log" 2>&1
docker run --rm -e IRR_REQUIRE_TOOLS=1 irr-verify:m628 bash -c 'grep PRETTY /etc/os-release; uv run --frozen python -V; bash scripts/dev/verify.sh' > "$R/linux.log" 2>&1; echo "exit $?" >> "$R/linux.log"
IRR_REQUIRE_TOOLS=1 UV_PROJECT_ENVIRONMENT="$R/venv-3.11" uv run --frozen --python 3.11 pytest -q -p no:cacheprovider > "$R/win311.log" 2>&1; echo "exit $?" >> "$R/win311.log"
IRR_REQUIRE_TOOLS=1 UV_PROJECT_ENVIRONMENT="$R/venv-3.14" uv run --frozen --python 3.14 pytest -q -p no:cacheprovider > "$R/win314.log" 2>&1; echo "exit $?" >> "$R/win314.log"
tail -n 3 "$R/linux.log" "$R/win311.log" "$R/win314.log"
```

The three test commands take long. A Claude session runs each one alone in the background and waits for it to end
before the next. Under load, the two timing tests of the template (`docs/dev/validation/README.md`, "Release
checks") fail and pass alone; B-241 is one of them. Run a failure alone before recording it:

```bash
IRR_REQUIRE_TOOLS=1 UV_PROJECT_ENVIRONMENT=~/irr-m6-12/release/venv-3.11 uv run --frozen --python 3.11 pytest -q -p no:cacheprovider "<the failing test's node ID>"
```

## What to check

- **AC1.** The five copies of A.2 and keyless R5 (A.4) give the expected verdicts, and nothing else in tier A
  changes (A.3).
- **M6-26.** The answer line of A.5 names M85.
- **AC2.** The three release checks pass on one commit of `main`; a timing test that fails under load passes alone.

## Results (filled in by the maintainer)

Commit of `main`: `6459e7e`. Date: 2026-11-30. Run by: a local Claude session. Every command exited 0.

Tally (tier A): every check passes, on all 16 copies and the R2 copy. The five copies of A.2 give their projected
verdict directly. The eleven copies of A.3 give a `result` equal to M6-12's, so the M6-27 change gives no record made at `f4250cf` another tag. Keyless R5 is
decided by `FACTCHECK_AI` as well as `ORIGIN_AI` (A.4), and R2's answer names M85 (A.5). No finding.

### A.2 The five copies (M6-25)

| ID | Run | Projected (M6-12) | `check` | Verdict now (confidence) | Pass? | Notes |
|---|---|---|---|---|---|---|
| R2 | no keys | OUT_OF_CONTEXT (medium) | 0 violations, 0 warnings | OUT_OF_CONTEXT (medium), `EARLIER_COPY` (E4) | pass | - |
| R3 | no keys | OUT_OF_CONTEXT (medium) | 0 violations, 0 warnings | OUT_OF_CONTEXT (medium), `FACTCHECK_MATCH` on C1-C3 | pass | - |
| R3 | keys | OUT_OF_CONTEXT (medium) | 0 violations, 1 warning (`WEAK_ONLY` on `H:manipulated`) | OUT_OF_CONTEXT (medium), `FACTCHECK_MATCH` on C1-C3 | pass | the warning is the M6-05 observed item; it decides nothing |
| R8 | no keys | AUTHENTIC (medium) | 0 violations, 1 warning (`STRENGTH_CLAMPED` E8: 20 to 2, the unsigned GPS) | AUTHENTIC (medium), `C2PA_CAPTURE` on `H:authentic` and C1 | pass | the clamp M6-12 recorded |
| R8 | keys | AUTHENTIC (medium) | 0 violations, 0 warnings | AUTHENTIC (medium), `C2PA_CAPTURE` on `H:authentic` and C1 | pass | - |

### A.3 The other copies (M6-27 AC5)

| ID | Run | M6-12 verdict | `check` | Result equal? | Pass? | Notes |
|---|---|---|---|---|---|---|
| R1 | no keys | OUT_OF_CONTEXT (medium) | 0 violations | yes | pass | - |
| R4 | no keys | AI_GENERATED (medium) | 0 violations | yes | pass | - |
| R5 | no keys | AI_GENERATED (medium) | 0 violations | yes | pass | before A.4 |
| R6 | no keys | MANIPULATED (medium) | 0 violations | yes | pass | - |
| R7 | no keys | UNVERIFIED (none) | 0 violations | yes | pass | - |
| R1 | keys | OUT_OF_CONTEXT (medium) | 0 violations | yes | pass | - |
| R2 | keys | OUT_OF_CONTEXT (high) | 0 violations | yes | pass | - |
| R4 | keys | UNVERIFIED (none) | 0 violations | yes | pass | - |
| R5 | keys | AI_GENERATED (high) | 0 violations | yes | pass | - |
| R6 | keys | MANIPULATED (medium) | 0 violations | yes | pass | - |
| R7 | keys | UNVERIFIED (none) | 0 violations | yes | pass | - |

### A.4 Keyless R5 (M6-27)

| M6 row: old index, new index, class | Slug table in the record | New item: ID, tags | `check` | Verdict (confidence), deciding gates | Pass? | Notes |
|---|---|---|---|---|---|---|
| M6: 5, 5, `identical` | yes: `factcheck_slugs_sha256` equals the installed table's | E12 (E11 withdrawn): `FACTCHECK_AI`, `NEAR_DUP` | 0 violations, 0 warnings | AI_GENERATED (medium), by `FACTCHECK_AI` (E12) and `ORIGIN_AI` (E8, corroborated by E2) | pass | E9 (M4) stays the secondary `FACTCHECK_MATCH` on C1. The new match record has 76 rows (5 copies), and one row is near a limit |

### A.5 Tier B's R2 answer (M6-26)

| Verdict line | Earliest-copy line | Pass? | Notes |
|---|---|---|---|
| **OUT_OF_CONTEXT** (confidence: high) | "Earliest copy: none of an earliest class (a whole copy or a crop that covers the subject); earliest dated copy cited: M85 of `timeline/firstseen-b750fc6d.json`, archived 2026-01-19T07:57:09Z, bbc.com (near_duplicate)" | pass | `check` 0 violations; `report.py` exit 0 with the existing verdict (no fallback needed) |

## Release checks (filled in by the maintainer)

The commands are in step B. Record the results in the M6-12 runbook's "Release checks" table (replacing its three
"moved to M6-28" rows), as the task spec says; that table is the milestone's. The milestone close reads it and
re-runs nothing (`docs/dev/WORKFLOW.md`, "Checks").

Run on 2026-11-30 at `6459e7e`, one after another on an idle machine, logs in `~/irr-m6-12/release/`: all three
passed, with no failure to re-run alone (the M6-12 table holds the counts).

When every table is filled in, write a short summary of the results into the task spec's "Outcome" (spec, step 3)
and set it to `Status: done`.

## Follow-ups

Issues found and the tasks or backlog items created for them.

None: every tier-A check and every release check passed.
