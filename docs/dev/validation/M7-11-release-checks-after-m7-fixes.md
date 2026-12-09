# M7-11: Release checks and the tier-A re-measure after M7-07 to M7-10

- Status: done
- Prepared by: Claude, 2026-12-09
- Run by: a local Claude session on the maintainer's machine (steps A and B), the maintainer (step C), 2026-12-09

## Purpose

Show, on one commit of `main` with M7-07 to M7-10 and this runbook merged, that:

- the M7-09 rating labels do on the recorded M7-06 runs what they promise: bench-held-0001 ("Nothing New") and
  bench-held-0003 ("Predates It") give `OUT_OF_CONTEXT` through `FACTCHECK_MATCH`, and no other copy changes its
  outcome without a stated reason (acceptance criterion 1);
- `docs/BENCHMARK.md` can show the re-measured tables under "After fixes on this set", marked as tuned on this set,
  beside the unchanged headline (acceptance criterion 2);
- M7-08's keyframes of bench-held-0010 and bench-held-0011 have the same times, reasons and perceptual hashes on
  Windows and in the Linux container;
- the milestone's release checks and the `windows` workflow pass on that commit (acceptance criterion 3).

Everything in step A runs offline, from the records of the M7-06 runs (tier A, `docs/dev/validation/README.md`,
"Re-checking fixes on recorded runs"). No live session and no key.

M7-07 (a claim value typed without JSON quoting) and M7-10 (the agent's answer) change what an agent does, not a
recorded verdict. Tier A cannot measure them; later live runs show their effect.

Out of scope: new live runs of the benchmark (tier B), new items, new searches, and fixing what the re-measure finds
(a backlog item or a fix task before M7-99). Changing a rule, cap, gate or table entry is out of scope too
(`docs/dev/WORKFLOW.md`, "Real-data validation").

## Six runs that cannot be re-measured

The fact-check gates count a match row only when the record's `tools.factcheck_ratings_sha256` is the installed
rating table's (ADR-0026 section 6, `irr_common/gates/match.py`). M7-09 changed the table, so every M7-06 match
record now gives no `FACTCHECK_*` tag. Six runs hold items that carried such a tag: bench-held-0002, bench-held-0009
and bench-dev-0003 to bench-dev-0006. At the new commit:

- `check` finds `GATES_CHANGED` on those items before anything is changed;
- withdrawing them does not help: a withdrawn item whose tags lost one keeps `GATES_CHANGED`, and the remedy is a
  new run (ADR-0031 section 1; `docs/EVIDENCE-RULES.md`, "Withdrawn items").

So `verdict` refuses on these six, and the scorer would class them `invalid`. The maintainer decided on 2026-12-09
to change no rule for this: the six are **recorded apart**. Their M7-06 outcome (pass) stands with this reason,
and a new match record of each shows whether its row still gives the tag under the new table (step A.3b). They are
not in the re-measured scores. The README's "Re-checking fixes on recorded runs" states this limit.

## Prerequisites

- **Repository.** `main` with M7-07 to M7-10 and this runbook merged (`git switch main && git pull`), on the
  Windows machine, `uv sync` run once. `uv run skills/is-it-really-real/scripts/doctor.py` exits 0. Every step
  runs on this one commit.
- **M7-06's local data**, kept until M7 closes (M7-06 runbook, "After the results"):
  - `~/irr-m7-06/scored/`: the 21 renamed copies (`bench-held-0001` to `0012`, `bench-dev-0001` to `0009`), each
    with its M7-06 `report/verdict.json`. They are read here, never changed.
- **Docker Desktop**, started, for step A.6 (the Linux keyframes) and step B (the Linux full suite).
- **An idle machine** for step B.

## Conventions

- **Platform.** Step A runs on native Windows, except the Linux half of A.6; step B runs on both.
- **Work folder** `~/irr-m7-06/m711/`, created once by A.1 (A.1 stops if it exists):

  | Folder | Holds |
  |---|---|
  | `skill/` | the skill at the commit (`git archive`) |
  | `irr-runs/` | the 15 re-measured copies, each under its run ID, with `item.txt` naming its item (the scorer's second form of a run directory) |
  | `apart/` | the six copies recorded apart, under their run IDs, never scored |
  | `kf/` | two more copies, of the videos, for the keyframes of step A.6 only |
  | `validatectx/`, `release/` | the Linux image of step A.6, the release-check logs of step B |

- **Why copies under their run ID.** The scripts refuse a directory that is not named like a run ID
  (`YYYYMMDDTHHMMSSZ-hex8`), so the renamed copies in `scored/` cannot be worked on in place. The scorer reads a
  directory named by its run ID when it holds `item.txt`.
- **Records.** New records go to new paths (`match/match-m711.json`, `report/report-m711.json`). The verdict is
  written to the default `report/verdict.json` of each copy, because the scorer reads only that file. The M7-06
  verdict to compare with stays in `~/irr-m7-06/scored/<item>/report/verdict.json`.
- **`skill-commit.txt`** stays `a513128` in every copy: it names the build the agent ran. The commit of the
  re-measure goes into the Results header and into `docs/BENCHMARK.md`.
- **Commands are Git Bash**, from the repository root. A Claude session's shell keeps no variables between calls:
  each block sets `M` and `S` in its first line and runs in one call.
- **Privacy.** Read records and print only what the tables need: verdicts, tags, classes, item IDs, dates and
  domains. Open no picture (M7-06 runbook, "Who does what"). Results name no person: the verdict notes quote review
  titles, which can name people, so a changed note is described without its quote.

## Steps

### A. Tier-A re-measure (offline; a local Claude session)

**A.1 Setup.** The copies, the skill at the commit, and a one-line draft that stands in for the agent's report text
(the report's lines come from the board, not from the draft):

```bash
commit=$(git rev-parse --short HEAD); echo "commit $commit"
M=~/irr-m7-06/m711
if [ -e "$M" ]; then echo "$M exists: A.1 already ran; stop"; else
mkdir -p "$M/skill" "$M/irr-runs" "$M/apart" "$M/kf"
git archive HEAD skills/is-it-really-real | tar -x -C "$M/skill"
printf '%s\n' "M7-11 tier-A re-measure of a recorded run; the agent's own text is not part of it." > "$M/draft.md"
for d in ~/irr-m7-06/scored/bench-*; do
  id=$(basename "$d")
  run=$(uv run python -c "import json,sys; print(json.load(open(sys.argv[1],encoding='utf-8'))['run_id'])" "$d/board.json")
  case "$id" in
    bench-held-0002|bench-held-0009|bench-dev-0003|bench-dev-0004|bench-dev-0005|bench-dev-0006) to=apart ;;
    *) to=irr-runs ;;
  esac
  cp -r "$d" "$M/$to/$run" && echo "$id" > "$M/$to/$run/item.txt" && echo "$id $to $run"
done
ls "$M/irr-runs" | wc -l; ls "$M/apart" | wc -l
fi
```

Expected: 21 lines `<item> <folder> <run ID>` that agree with the run IDs in the tables below, then the counts 15
and 6. Write the commit into the Results header.

**A.2 New match records.** Eleven copies cite match rows. `match.py` compares the recorded fetch outputs again,
with no network, and takes the same `--fetch` list as the cited record (a record made from fewer outputs is a
partial timeline). Per copy, set `dir`, `run`, `old` and `idx` from this table:

| Item | `dir` | `run` | `old` (cited record) | `idx` (cited rows) |
|---|---|---|---|---|
| bench-held-0001 | `irr-runs` | `20261203T195408Z-9481a9c5` | `match/match-9481a9c5.json` | `21` |
| bench-held-0003 | `irr-runs` | `20261203T204153Z-660a6b64` | `match/match-660a6b64.json` | `51` |
| bench-held-0006 | `irr-runs` | `20261203T212457Z-4dd562a0` | `match/match-4dd562a0.json` | `1` |
| bench-held-0010 | `irr-runs` | `20261204T130611Z-ada13d4e` | `match/match-factcheck.json` | `5` |
| bench-held-0012 | `irr-runs` | `20261204T152207Z-385d8c72` | `match/match-final.json` | `0` |
| bench-held-0002 | `apart` | `20261203T202408Z-59b48ea6` | `match/match-all.json` | `50` |
| bench-held-0009 | `apart` | `20261203T220617Z-1f39f851` | `match/match-1f39f851.json` | `28` |
| bench-dev-0003 | `apart` | `20261204T161914Z-ddeb649f` | `match/match-3.json` | `55` |
| bench-dev-0004 | `apart` | `20261204T165254Z-436b7b87` | `match/match-436b7b87.json` | `15` |
| bench-dev-0005 | `apart` | `20261204T181632Z-9ecc3753` | `match/match-3.json` | `26 77` |
| bench-dev-0006 | `apart` | `20261204T190154Z-26731cc2` | `match/match-full.json` | `122` |

```bash
M=~/irr-m7-06/m711; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts")
dir=irr-runs; run=20261203T195408Z-9481a9c5; old=match/match-9481a9c5.json; idx="21"
r=$(cygpath -m "$M/$dir/$run")
fetch=$(uv run python -c "import json,sys; print(' '.join('--fetch '+p for p in json.load(open(sys.argv[1],encoding='utf-8'))['params']['fetch']))" "$r/$old"); echo "$fetch"
MSYS_NO_PATHCONV=1 uv run "$S/match.py" --run "$r" $fetch --out match/match-m711.json | head -3; echo "match exit ${PIPESTATUS[0]}"
uv run python -c "import json,sys; o=json.load(open(sys.argv[1],encoding='utf-8'))['result']; n=json.load(open(sys.argv[2],encoding='utf-8'))['result']; [print('old', i, o['candidates'][i]['id'], o['candidates'][i]['class'], o['candidates'][i]['near_threshold'], '| new rows (index, id, class, near_threshold):', [(k,c['id'],c['class'],c['near_threshold']) for k,c in enumerate(n['candidates']) if (c['page_url'],c['image_url'])==(o['candidates'][i]['page_url'],o['candidates'][i]['image_url'])]) for i in map(int,sys.argv[3:])]; print('ratings table:', n['tools']['factcheck_ratings_sha256'])" "$r/$old" "$r/match/match-m711.json" $idx
sha256sum "$M/skill/skills/is-it-really-real/data/factcheck-ratings.json"
```

- **Expected:** `match exit 0`; per cited row, at least one new row of the same page and image address, with the
  old class and the old `near_threshold`; the ratings-table hash equal to the `sha256sum` line.
- **Which new row.** The row with the old row's ID (`M<n>`) when it is among them (bench-held-0001 has two rows of
  the same page and image: take `M22`); otherwise the first, recorded in Notes. A changed class or a changed
  `near_threshold` is a finding (the same build compared the same files).
- bench-held-0010's cited row (`M6`, `crop`) is `near_threshold` already in M7-06: it gives no gate tag, and its
  item (strength 1) decides nothing.
- **No Linux re-run of the rows.** The M7-06 Linux replay gave every held-out run the same match classes on both
  builds (M7-06 runbook, "Linux replay"), and no deciding row here is `near_threshold`, so the README's platform
  rule ("a run whose deciding row depends on the platform") needs no container run.
- **Time.** About 1-2 minutes per photo. bench-held-0010 is a video: its frames near the keyframes are decoded
  again, which can take several minutes (the limit is 600 s).

**A.3a Re-cite the items of the re-measured copies.** Each item that cites the old record is withdrawn and added
again on the new record, with the same target, direction, kind, strength (the strength it asked for) and pointer
kind (README, "Re-checking fixes on recorded runs"). The board derives the tags again from the new row. Per item,
set the variables from this table and `i` from the new row's index of A.2:

| Item | `run` | `e` | `target` | `dir` | `s` | old row |
|---|---|---|---|---|---|---|
| bench-held-0001 | `20261203T195408Z-9481a9c5` | `E1` | `C1` | `contradicts` | `10` | 21 |
| bench-held-0003 | `20261203T204153Z-660a6b64` | `E1` | `C1` | `contradicts` | `10` | 51 |
| bench-held-0003 | `20261203T204153Z-660a6b64` | `E2` | `C3` | `contradicts` | `10` | 51 |
| bench-held-0006 | `20261203T212457Z-4dd562a0` | `E1` | `H:ai_generated` | `supports` | `20` | 1 |
| bench-held-0006 | `20261203T212457Z-4dd562a0` | `E4` | `C1` | `contradicts` | `10` | 1 |
| bench-held-0010 | `20261204T130611Z-ada13d4e` | `E5` | `C1` | `contradicts` | `1` | 5 |
| bench-held-0012 | `20261204T152207Z-385d8c72` | `E12` | `H:authentic` | `supports` | `2` | 0 |

```bash
M=~/irr-m7-06/m711; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts")
run=20261203T195408Z-9481a9c5; e=E1; target=C1; dir=contradicts; s=10; i=<the new row's index>
r=$(cygpath -m "$M/irr-runs/$run")
MSYS_NO_PATHCONV=1 uv run "$S/board.py" evidence withdraw --run "$r" --id $e --why "M7-11: re-cited on a match record made with the installed rating table (M7-09)" | head -1
MSYS_NO_PATHCONV=1 uv run "$S/board.py" evidence add --run "$r" --target "$target" --direction $dir --kind computed --strength $s --family match --file match/match-m711.json --pointer /result/candidates/$i --why "M7-11: $e re-cited on the match record of the installed rating table" | head -2
```

- The `evidence add` output names the new item (`E<n> added`) and its tags. Write `new=old` into the copy's `map`
  (for example `E5=E1`): step A.4 compares the verdicts through it, since the deciding gates and notes name items.
- **Expected tags:** the old item's tags, and in addition:
  - bench-held-0001 and bench-held-0003: `FACTCHECK_MATCH` ("Nothing New", "Predates It" are `false_context` now);
  - bench-held-0006: `FACTCHECK_AI` ("AI Made It" is `ai_generated` now).

  A tag lost, or any other tag gained, is a finding.
- **No item is added.** M7-09's two items already cite the review's row: bench-held-0001's E1 (on C1) and
  bench-held-0003's E1 and E2 (on C1 and C3) cite the Lead Stories page's own picture. The re-cite gives them the
  fact-check tag. The task spec's added item is needed only where no old item covers the row (README, "Re-checking
  fixes on recorded runs"), so none is added; it is recorded in the Results.

**A.3b The six copies recorded apart: does the row still give the tag?** On the `apart/` copies only. Each old item
is added once more, on the new record, without withdrawing the old one (the copy is never scored, so its board is
only read for the new item's tags):

| Item | `run` | `e` | `target` | `dir` | `s` | old row | M7-06 tags |
|---|---|---|---|---|---|---|---|
| bench-held-0002 | `20261203T202408Z-59b48ea6` | `E1` | `C1` | `contradicts` | `20` | 50 | `FACTCHECK_MATCH`, `NEAR_DUP` |
| bench-held-0002 | `20261203T202408Z-59b48ea6` | `E2` | `C2` | `contradicts` | `20` | 50 | `FACTCHECK_MATCH`, `NEAR_DUP` |
| bench-held-0009 | `20261203T220617Z-1f39f851` | `E1` | `H:manipulated` | `supports` | `20` | 28 | `FACTCHECK_EDIT`, `NEAR_DUP` |
| bench-held-0009 | `20261203T220617Z-1f39f851` | `E5` | `C2` | `contradicts` | `10` | 28 | `FACTCHECK_EDIT`, `NEAR_DUP` |
| bench-dev-0003 | `20261204T161914Z-ddeb649f` | `E1` | `C2` | `contradicts` | `20` | 55 | `FACTCHECK_MATCH`, `NEAR_DUP` |
| bench-dev-0003 | `20261204T161914Z-ddeb649f` | `E2` | `C1` | `contradicts` | `20` | 55 | `FACTCHECK_MATCH`, `NEAR_DUP` |
| bench-dev-0004 | `20261204T165254Z-436b7b87` | `E1` | `H:ai_generated` | `supports` | `20` | 15 | `FACTCHECK_AI`, `NEAR_DUP` |
| bench-dev-0005 | `20261204T181632Z-9ecc3753` | `E1` | `H:ai_generated` | `supports` | `20` | 26 | `FACTCHECK_AI`, `NEAR_DUP` |
| bench-dev-0005 | `20261204T181632Z-9ecc3753` | `E2` | `C1` | `contradicts` | `10` | 77 | `FACTCHECK_MATCH`, `NEAR_DUP` |
| bench-dev-0006 | `20261204T190154Z-26731cc2` | `E1` | `H:manipulated` | `supports` | `15` | 122 | `FACTCHECK_EDIT`, `NEAR_DUP` |

```bash
M=~/irr-m7-06/m711; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts")
run=20261203T202408Z-59b48ea6; e=E1; target=C1; dir=contradicts; s=20; i=<the new row's index>
r=$(cygpath -m "$M/apart/$run")
MSYS_NO_PATHCONV=1 uv run "$S/board.py" evidence add --run "$r" --target "$target" --direction $dir --kind computed --strength $s --family match --file match/match-m711.json --pointer /result/candidates/$i --why "M7-11: is the tag of $e still given under the installed rating table?" | head -2
```

Then once per copy:

```bash
M=~/irr-m7-06/m711; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts")
run=20261203T202408Z-59b48ea6
MSYS_NO_PATHCONV=1 uv run "$S/board.py" check --run "$(cygpath -m "$M/apart/$run")" | grep "^violation\|violation(s)" | cut -c1-160
```

- **Expected:** each new item shows the M7-06 tags of the table. The reason to expect it: M7-09's diff of the
  table only adds labels and negation words, and a check of bench-held-0009 on 2026-12-09 gave its new item
  `FACTCHECK_EDIT` again. A.3b tests it on every row. `check` lists `GATES_CHANGED`
  for the old items only (their stale hash), which is why the copy is recorded apart; any other violation is
  recorded.
- A new item without its fact-check tag is a finding: the table change took the tag from that row, and the M7-06
  outcome no longer stands for it.

**A.4 Every re-measured copy: `check`, `verdict`, compare, `report.py`.** The 15 copies in `irr-runs/`, in the order
of the A.4 table below. Set `id`, `run` and `map` (empty for a copy with no re-cited item):

```bash
M=~/irr-m7-06/m711; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts")
id=bench-held-0001; run=20261203T195408Z-9481a9c5; map="E5=E1"
r=$(cygpath -m "$M/irr-runs/$run")
MSYS_NO_PATHCONV=1 uv run "$S/board.py" check --run "$r" | grep -v "^->"; echo "check exit ${PIPESTATUS[0]}"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" verdict --run "$r" | grep "^verdict\|^confidence\|^deciding"; v=${PIPESTATUS[0]}; echo "verdict exit $v"
if [ "$v" = 0 ]; then uv run python -c "import json,re,sys; m=dict(p.split('=') for p in sys.argv[3:]); a=json.load(open(sys.argv[1],encoding='utf-8'))['result']; t=open(sys.argv[2],encoding='utf-8').read(); b=json.loads(re.sub(r'\bE\d+\b', lambda x: m.get(x.group(), x.group()), t))['result']; d=[k for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)]; print(a['verdict'], a['confidence'], '->', b['verdict'], b['confidence'], '|', 'result equal' if not d else 'result differs in: '+', '.join(d))" ~/irr-m7-06/scored/$id/report/verdict.json "$r/report/verdict.json" $map; else echo "no new verdict: nothing compared (a finding)"; fi
MSYS_NO_PATHCONV=1 uv run "$S/report.py" --run "$r" --text "$(cygpath -m "$M/draft.md")" --out report/report-m711.json | head -1; echo "report exit ${PIPESTATUS[0]}"
```

- **`check`:** no violation. A withdrawn item may keep its M7-06 warning (in the dry run, bench-held-0001's and
  bench-held-0003's withdrawn E1 kept `STRENGTH_CLAMPED`, 10 to 2); it is a warning about the old item.
- **Compare:** only after `verdict exit 0`, because the copy still holds the M7-06 `report/verdict.json` until
  `verdict` writes a new one. The M7-06 `result` is compared with the new one, with the new item IDs mapped back to
  the withdrawn ones. "Unchanged" means `result equal` (every key: verdict, confidence, claims, deciding gates,
  secondary findings, scores, integrity, notes).
- **Expected:**

  | Item | M7-06 | Expected now | Why |
  |---|---|---|---|
  | bench-held-0001 | UNVERIFIED (none) | OUT_OF_CONTEXT (medium), `FACTCHECK_MATCH` on C1 | M7-09: "Nothing New" |
  | bench-held-0003 | UNVERIFIED (none) | OUT_OF_CONTEXT (medium), `FACTCHECK_MATCH` on C1 and C3 | M7-09: "Predates It" |
  | bench-held-0006 | AI_GENERATED (high) | AI_GENERATED (high); `deciding_gates` and `notes` differ: `FACTCHECK_AI` decides beside `ORIGIN_AI` | M7-09: "AI Made It" |
  | the other 12 | as recorded | `result equal` | the table change touches no other cited row |

  A dry run at `fe80859` on scratch copies of bench-held-0001, -0003, -0006 and -0004 (2026-12-09, while the
  runbook was written) gave exactly these rows for those four. Any other difference is a finding. A difference in
  `notes` alone is recorded by what changed, without the quoted review title; it is a finding only if a note now
  says something the run does not show.
- **`report.py`:** exit 0. Its summary line repeats the verdict. "evidence image: not made" is expected where the
  verdict changed (the run's evidence image is of the old verdict; it is not drawn again). A refusal is recorded
  as printed.

**A.5 Score both splits** from the repository root (the commit's scorer), on the 15 re-measured copies:

```bash
M=~/irr-m7-06/m711
uv run scripts/dev/score_benchmark.py --set cases/bench-set.json --runs "$M/irr-runs" --split held --out "$M/bench-held.json" --markdown "$M/bench-held.md"; echo "exit $?"
uv run scripts/dev/score_benchmark.py --set cases/bench-set.json --runs "$M/irr-runs" --split dev --out "$M/bench-dev.json" --markdown "$M/bench-dev.md"; echo "exit $?"
```

- **Expected:** exit 0 and no `invalid`. The six copies recorded apart are not in `irr-runs/`, so they are
  `not_run` (not scored, never a miss).
  - Held-out: 3 pass (0001, 0003, 0006), 7 miss, 0 wrong, 2 `not_run` (0002, 0009; M7-06: pass).
  - Development: 3 pass (0001, 0002, 0008), 2 miss, 0 wrong, 4 `not_run` (0003 to 0006; M7-06: pass).
- An `invalid` run is traced to its cause first: a verdict not current (A.4 not run to the end on that copy), or two
  copies of one item (the `apart/` and `kf/` copies must stay outside `irr-runs/`).

**A.6 Keyframes on both builds (M7-08).** On two further copies of the videos, so the copies of A.4 stay as scored:

```bash
M=~/irr-m7-06/m711
cp -r ~/irr-m7-06/scored/bench-held-0010 "$M/kf/20261204T130611Z-ada13d4e"
cp -r ~/irr-m7-06/scored/bench-held-0011 "$M/kf/20261204T144609Z-9585ab0d"
```

The Linux image, built from the commit as in `docs/dev/validation/README.md` ("Linux run with private inputs"),
with `keyframes.py` warmed up:

```bash
M=~/irr-m7-06/m711; mkdir -p "$M/validatectx"
git archive --format=tar -o "$M/validatectx/repo.tar" HEAD skills pyproject.toml uv.lock
cat > "$M/validatectx/Dockerfile" <<'EOF'
FROM ubuntu:24.04
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl \
 && apt-get install -y libimage-exiftool-perl \
 && apt-get install -y --no-install-recommends ffmpeg
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH=/root/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
WORKDIR /work
COPY repo.tar /tmp/repo.tar
RUN tar -xf /tmp/repo.tar && rm /tmp/repo.tar
RUN uv run skills/is-it-really-real/scripts/doctor.py \
 && uv run skills/is-it-really-real/scripts/keyframes.py --help > /dev/null
ENV UV_OFFLINE=1
EOF
docker build -t irr-validate:m711 "$M/validatectx" > "$M/validate-build.log" 2>&1; echo "build exit $?"
```

Per video, set `run` and `video`:

| Item | `run` | `video` |
|---|---|---|
| bench-held-0010 | `20261204T130611Z-ada13d4e` | `H10.mp4` |
| bench-held-0011 | `20261204T144609Z-9585ab0d` | `H11.mp4` |

```bash
M=~/irr-m7-06/m711; S=$(cygpath -m "$M/skill/skills/is-it-really-real/scripts")
run=20261204T130611Z-ada13d4e; video=H10.mp4
MSYS_NO_PATHCONV=1 uv run "$S/keyframes.py" --run "$(cygpath -m "$M/kf/$run")" --file input/$video --out m711-windows/keyframes.json | head -2; echo "windows exit ${PIPESTATUS[0]}"
MSYS_NO_PATHCONV=1 docker run --rm --network none \
  --mount "type=bind,src=$(cygpath -m "$M/kf"),dst=/work/irr-runs" \
  -e run="$run" -e video="$video" \
  irr-validate:m711 bash -c 'set -o pipefail; ffmpeg -version | head -1; uv run skills/is-it-really-real/scripts/keyframes.py --run irr-runs/$run --file input/$video --out m711-linux/keyframes.json | head -2'; echo "linux exit $?"
uv run python -c "import json,sys,collections; w,l=(json.load(open(p,encoding='utf-8'))['result'] for p in sys.argv[1:]); f=lambda r:[(x['pts_s'],x['reason'],x['phash']) for x in r['frames']]; c=lambda r:dict(sorted(collections.Counter(x['reason'] for x in r['frames']).items())); [print(n, len(r['frames']), c(r), 'dropped', r['dropped_duplicates']) for n,r in (('windows',w),('linux',l))]; print('times, reasons and phashes equal' if f(w)==f(l) else 'differ: windows only '+str(sorted(set(f(w))-set(f(l))))+'; linux only '+str(sorted(set(f(l))-set(f(w)))))" "$M/kf/$run/m711-windows/keyframes.json" "$M/kf/$run/m711-linux/keyframes.json"
```

- **Expected (M7-08, Outcome):** bench-held-0010 36 frames on both (first 1, scene 1, change 11, fill 23; one
  duplicate dropped on each); bench-held-0011 13 on both (first 1, scene 4, change 7, fill 1; none dropped); the
  last line `times, reasons and phashes equal`. Only the PNG bytes differ.
- Any other difference is a finding. These keyframes are not cited by any verdict: the recorded runs keep their
  M7-06 keyframes.

### B. Release checks (the maintainer; one after another, idle machine)

The template's checks (`docs/dev/validation/README.md`, "Release checks") at the commit, from the repository root,
logs in `~/irr-m7-06/m711/release/`. Start Docker Desktop first. The Linux full suite:

```bash
R=~/irr-m7-06/m711/release; mkdir -p "$R/verifyctx"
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
docker build -t irr-verify:m711 "$R/verifyctx" > "$R/linux-build.log" 2>&1
MSYS_NO_PATHCONV=1 docker run --rm -e IRR_REQUIRE_TOOLS=1 irr-verify:m711 bash -c 'grep PRETTY /etc/os-release; uv run --frozen python -V; bash scripts/dev/verify.sh' > "$R/linux.log" 2>&1; echo "exit $?" >> "$R/linux.log"
tail -n 3 "$R/linux.log"
```

Then the Windows suites. The installed-folder tests run the skill's scripts offline, so the uv cache is warmed for
each Python version first:

```bash
R=~/irr-m7-06/m711/release; V=$(cygpath -m "$R")
for v in 3.11 3.14; do for s in skills/is-it-really-real/scripts/*.py; do uv sync --quiet --python $v --script "$s" || break 2; done; done
IRR_REQUIRE_TOOLS=1 UV_PROJECT_ENVIRONMENT="$V/venv-3.11" uv run --frozen --python 3.11 pytest -q -p no:cacheprovider > "$R/win311.log" 2>&1; echo "exit $?" >> "$R/win311.log"
IRR_REQUIRE_TOOLS=1 UV_PROJECT_ENVIRONMENT="$V/venv-3.14" uv run --frozen --python 3.14 pytest -q -p no:cacheprovider > "$R/win314.log" 2>&1; echo "exit $?" >> "$R/win314.log"
tail -n 3 "$R/linux.log" "$R/win311.log" "$R/win314.log"
```

- The three suites take long. A Claude session may start each one alone in the background and wait for it to end
  before the next; nothing else runs meanwhile (step A is finished first).
- Under load, the template's two timing tests fail (`test_detector_clamp_loop_terminates`,
  `test_results_that_never_settle_are_read_at_the_deadline`) and pass alone; so did `exiftool -ver` timing out
  after 30 s once in M7-10's verify. Run a failure alone before recording it, with the same environment:

  ```bash
  V=$(cygpath -m ~/irr-m7-06/m711/release)
  IRR_REQUIRE_TOOLS=1 UV_PROJECT_ENVIRONMENT="$V/venv-3.11" uv run --frozen --python 3.11 pytest -q -p no:cacheprovider "<the failing test's node ID>"
  ```

### C. The `windows` workflow (the maintainer)

Run workflow `windows` on `main` once, while `main`'s head is the commit of steps A and B (it runs at the head, not
at a chosen commit): about 200 included minutes. Record its link and the commit the run shows. If it fails while
the local suites pass, record it: it becomes a fix task before M7-99.

## What to check

- **AC1.** bench-held-0001 and bench-held-0003 give OUT_OF_CONTEXT through `FACTCHECK_MATCH` (A.4), or the cause
  is recorded. bench-held-0006 gains `FACTCHECK_AI` with the same verdict. The other 12 re-measured copies give
  `result equal`. The six copies recorded apart keep their fact-check tag on a new record (A.3b), so their M7-06
  outcome stands with the stated reason.
- **AC2.** Both splits score with no `invalid` (A.5), and the results PR puts the tables into `docs/BENCHMARK.md`
  (see "After the results").
- **M7-08.** Both videos have equal keyframe times, reasons and perceptual hashes on the two builds (A.6).
- **AC3.** The three release checks pass on the commit (a timing test that fails under load passes alone), and the
  `windows` workflow passes on it.

## Results (filled in by the maintainer, with the AI steps)

Commit of `main`: `b106cfa` (the runbook's merge; the results were taken from a checkout of it). Date: 2026-12-09.
Run by: a local Claude session (steps A and B), the maintainer (step C). Platform: Windows 11 (step A), and the
Linux container `irr-validate:m711` (Ubuntu 24.04, ffmpeg 6.1.1) for A.6; Windows ffmpeg 9.0.2.

Tally: every step passed as expected. bench-held-0001 and bench-held-0003 give OUT_OF_CONTEXT (medium) through
`FACTCHECK_MATCH`; bench-held-0006 gains `FACTCHECK_AI` with the same verdict; the six copies recorded apart keep
their fact-check tag on a new record; 11 of the other 12 re-measured copies give `result equal`, and
bench-held-0012 differs only by one explained note. Both videos give equal keyframes on both builds. No finding.

### A.2 and A.3a New match records and re-cited items

| Item | Rows: old index, new index, class, `near_threshold` | Ratings table equal? | Items: withdrawn -> new, tags | Pass? | Notes |
|---|---|---|---|---|---|
| bench-held-0001 | 21, 21, `M22` `recompressed`, false | yes | E1 -> E5: `FACTCHECK_MATCH`, `NEAR_DUP` | pass | a second row of the same page and image (`M45`, index 44) not used |
| bench-held-0003 | 51, 51, `M52` `resized`, false | yes | E1 -> E8, E2 -> E9: `FACTCHECK_MATCH`, `NEAR_DUP` | pass | - |
| bench-held-0006 | 1, 1, `M2` `resized`, false | yes | E1 -> E7, E4 -> E8: `FACTCHECK_AI`, `NEAR_DUP` | pass | - |
| bench-held-0010 | 5, 5, `M6` `crop`, true | yes | E5 -> E9: no tag (as in M7-06) | pass | a video: frames sampled again, exit 0 |
| bench-held-0012 | 0, 0, `M1` `crop`, false | yes | E12 -> E15: `NEAR_DUP` | pass | two more rows of the same page and image (`M54`, `M58`) not used |

### A.2 and A.3b The six copies recorded apart

| Item | Rows: old index, new index, class | Ratings table equal? | New items and their tags | `check` violations | Tag kept? | Notes |
|---|---|---|---|---|---|---|
| bench-held-0002 | 50, 50, `M51` `resized` | yes | E6 (for E1), E7 (for E2): `FACTCHECK_MATCH`, `NEAR_DUP` | `GATES_CHANGED` E1, E2 | yes | - |
| bench-held-0009 | 28, 28, `M29` `crop` | yes | E7 (for E1), E8 (for E5): `FACTCHECK_EDIT`, `NEAR_DUP` | `GATES_CHANGED` E1, E5 | yes | a second row of the same page and image (`M42`) |
| bench-dev-0003 | 55, 55, `M56` `recompressed` | yes | E8 (for E1), E9 (for E2): `FACTCHECK_MATCH`, `NEAR_DUP` | `GATES_CHANGED` E1, E2 | yes | - |
| bench-dev-0004 | 15, 15, `M16` `recompressed` | yes | E3 (for E1): `FACTCHECK_AI`, `NEAR_DUP` | `GATES_CHANGED` E1 | yes | a second row (`M54`) |
| bench-dev-0005 | 26, 26, `M27` `identical`; 77, 77, `M78` `resized` | yes | E5 (for E1): `FACTCHECK_AI`, `NEAR_DUP`; E6 (for E2): `FACTCHECK_MATCH`, `NEAR_DUP` | `GATES_CHANGED` E1, E2 | yes | a second row of `M27`'s page and image (`M44`) |
| bench-dev-0006 | 122, 122, `M123` `identical` | yes | E4 (for E1): `FACTCHECK_EDIT`, `NEAR_DUP` | `GATES_CHANGED` E1 | yes | - |

### A.4 The re-measured copies

| Item | `check` | M7-06 verdict | Verdict now (confidence), deciding gates | Result equal? | `report.py` | Pass? | Notes |
|---|---|---|---|---|---|---|---|
| bench-held-0001 | 0 violations, 1 warning (`STRENGTH_CLAMPED` on the withdrawn E1) | UNVERIFIED (none) | OUT_OF_CONTEXT (medium), `FACTCHECK_MATCH` on C1 (E5) | differs as expected: verdict, confidence, claims, deciding gates, scores, notes | exit 0 | pass | M7-09: "Nothing New" |
| bench-held-0003 | 0 violations, 2 warnings (`CLAIM_UNTESTED` C4; `STRENGTH_CLAMPED` on the withdrawn E1) | UNVERIFIED (none) | OUT_OF_CONTEXT (medium), `FACTCHECK_MATCH` on C1 (E8) and C3 (E9) | differs as expected (as for 0001) | exit 0 | pass | M7-09: "Predates It" |
| bench-held-0004 | 0 violations, 1 warning (`WIDE_CLAIM`) | UNVERIFIED (none) | UNVERIFIED (none) | yes | exit 0 | pass | - |
| bench-held-0005 | 0 violations, 1 warning (`WIDE_CLAIM`) | UNVERIFIED (none) | UNVERIFIED (none) | yes | exit 0 | pass | - |
| bench-held-0006 | 0 violations | AI_GENERATED (high) | AI_GENERATED (high), `FACTCHECK_AI` (E7) and `ORIGIN_AI` (E2, corroborated by E3) | differs as expected: deciding gates, notes | exit 0 | pass | M7-09: "AI Made It" |
| bench-held-0007 | 0 violations, 2 warnings (`CLAIM_UNTESTED`, `WIDE_CLAIM`) | UNVERIFIED (none) | UNVERIFIED (none) | yes | exit 0 | pass | - |
| bench-held-0008 | 0 violations | UNVERIFIED (none) | UNVERIFIED (none) | yes | exit 0 | pass | - |
| bench-held-0010 | 0 violations, 1 warning (`WIDE_CLAIM`) | UNVERIFIED (none) | UNVERIFIED (none) | yes | exit 0 | pass | - |
| bench-held-0011 | 0 violations, 2 warnings (`WEAK_ONLY`, `WIDE_CLAIM`) | UNVERIFIED (none) | UNVERIFIED (none) | yes | exit 0 | pass | - |
| bench-held-0012 | 0 violations | UNVERIFIED (none) | UNVERIFIED (none) | `notes` only | exit 0 | pass | one note added: AUTHENTIC needs a recorded timeline of every copy the run matched, and the new record `match/match-m711.json` has none (the run's timeline was made from the old record). True of the copy; a side effect of the re-cite, not of a fix |
| bench-dev-0001 | 0 violations, 2 warnings (`CLAIM_UNTESTED`, `WIDE_CLAIM`) | OUT_OF_CONTEXT (medium) | OUT_OF_CONTEXT (medium), `EARLIER_COPY` | yes | exit 0 | pass | - |
| bench-dev-0002 | 0 violations, 1 warning (`CLAIM_UNTESTED`) | OUT_OF_CONTEXT (high) | OUT_OF_CONTEXT (high), `EARLIER_COPY` | yes | exit 0 | pass | - |
| bench-dev-0007 | 0 violations | UNVERIFIED (none) | UNVERIFIED (none) | yes | exit 0 | pass | - |
| bench-dev-0008 | 0 violations | AUTHENTIC (medium) | AUTHENTIC (medium), `C2PA_CAPTURE` on `H:authentic` and C1 | yes | exit 0 | pass | - |
| bench-dev-0009 | 0 violations, 2 warnings (`CLAIM_UNTESTED`) | UNVERIFIED (none) | UNVERIFIED (none) | yes | exit 0 | pass | - |

The run IDs of A.4 are those of A.1's output (the same as in the tables of A.2 and A.3a for the copies there).
`report.py` printed "evidence image: not made" for every copy (the runs' images are of their M7-06 verdict files).

### A.5 Scores

| Split | pass | pass_also | miss | wrong | invalid | not_run | Decided and correct | Wrong |
|---|---|---|---|---|---|---|---|---|
| held-out | 3 | 0 | 7 | 0 | 0 | 2 (0002, 0009: recorded apart) | 3/10 = 30 % (11-60 %) | 0/10 = 0 % (0-28 %) |
| development | 3 | 0 | 2 | 0 | 0 | 4 (0003 to 0006: recorded apart) | 3/5 = 60 % (23-88 %) | 0/5 = 0 % (0-43 %) |

### A.6 Keyframes (M7-08)

| Item | Windows: frames (first, scene, change, fill), dropped | Linux: frames, dropped, ffmpeg | Times, reasons, phashes equal? | Pass? | Notes |
|---|---|---|---|---|---|
| bench-held-0010 | 36 (1, 1, 11, 23), 1 dropped | 36, 1 dropped, ffmpeg 6.1.1-3ubuntu5 | yes | pass | Windows ffmpeg 9.0.2 |
| bench-held-0011 | 13 (1, 4, 7, 1), 0 dropped | 13, 0 dropped, ffmpeg 6.1.1-3ubuntu5 | yes | pass | - |

## Release checks (filled in by the maintainer)

The commands are in steps B and C. These rows extend the M7-06 runbook's table: that table holds the frozen
commit's checks, this one the checks after the M7 fixes. The milestone close reads both and re-runs nothing
(`docs/dev/WORKFLOW.md`, "Checks").

| Check | Commit of `main` | Where (local / run link) | Result | Notes |
|---|---|---|---|---|
| Linux full suite | `b106cfa` | local container (Ubuntu 24.04.5, Python 3.15.2) | format, lint, mypy clean; 9,707 passed, 9 skipped, 40 xfailed | - |
| Windows, Python 3.11 | `b106cfa` | local, Git Bash | 9,607 passed, 109 skipped, 6 deselected, 40 xfailed (1:02:36) | - |
| Windows, Python 3.14 | `b106cfa` | local, Git Bash | 9,630 passed, 86 skipped, 6 deselected, 40 xfailed (0:48:42) | - |
| Workflow `windows` | `b106cfa` | [run 48377715174](https://github.com/mldll/is-it-really-real/actions/runs/48377715174) | success: 3.14 (44:36), 3.11 (54:16) | started by the maintainer |

## After the results

The results PR is opened on `task/M7-11`, claimed again from the latest `main` (`bash scripts/dev/claim.sh take
M7-11`). It:

- fills in every table above and sets this runbook to `Status: done`;
- replaces "Pending" in `docs/BENCHMARK.md`, "After fixes on this set", with:
  - one line saying these are the M7-06 runs re-measured offline at the commit, with the fixes M7-09 (the rating
    labels) and M7-08 (keyframes; no recorded verdict cites a new keyframe), marked as tuned on this set, and that
    the headline above stays the first run;
  - the scorer's Markdown of both splits as A.5 wrote it, held-out first, the development set apart;
  - the six runs recorded apart, in one paragraph: their M7-06 outcome (pass) stands; they are `not_run` in the
    tables because a run whose fact-check tag came from a record made with the earlier rating table cannot be
    re-measured after the table changed (the board asks for a new run); and what A.3b showed: a new match record of
    each row gives the same tag (a row that lost its tag no longer has a standing M7-06 pass, and is stated so);
  - per changed item, one line: what changed and why (bench-held-0001, -0003: `FACTCHECK_MATCH` from a rating label
    added after the run; bench-held-0006: `FACTCHECK_AI` added to an already correct verdict);
  - the M7-07 and M7-10 sentence as it stands (they change what an agent does, not a recorded verdict);
- writes the task spec's "Outcome", sets it to `Status: done` and ticks M7-11 in `docs/dev/PLAN.md`;
- turns any finding into a backlog item or a fix task before M7-99 (task spec, deliverable 4).

`~/irr-m7-06/m711/` stays with the rest of `~/irr-m7-06/` until M7 closes (M7-06 runbook, "After the results").

## Follow-ups

Issues found and the tasks or backlog items created for them.

None from the results: every step passed. The question of the rating-table hash pin is in the task spec's
"Follow-ups", for M7-99.
