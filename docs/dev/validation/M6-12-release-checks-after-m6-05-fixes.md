# M6-12: Release checks and a reduced re-validation after the M6-05 fixes

- Status: done (tiers A, B and the Linux replay). The release checks moved to M6-28, which records them in this
  runbook's "Release checks" table.
- Prepared by: Claude, 2026-11-27
- Run by: Maintainer, 2026-11-28 (tier B); tier A and the Linux replay by a local Claude session, 2026-11-28

## Purpose

Show, on one commit of `main` with every M6-05 fix merged (M6-13 to M6-24), that the M6-05 gaps are closed:

- each M6-05 item reaches its expected verdict;
- Windows and Linux agree;
- the release checks pass.

Two tiers, decided by the maintainer in M6-11:

- **Tier A** (a local Claude session, no maintainer time): the 16 M6-05 runs, copied and re-measured with the new skill
  from their own recorded inputs, offline.
- **Tier B** (the maintainer, one live session each): R2, R5, R7 and R8, the items whose fix changes what the agent
  does.

Out of scope: new items; the benchmark (M7-01); fixing what the re-validation finds (follow-up tasks, as M6-11 did
for M6-05). Changing a rule, cap, gate or table entry is out of scope too (`docs/dev/WORKFLOW.md`, "Real-data
validation").

## Prerequisites

- **Repository.** `main` with M6-13 to M6-24 merged (`git switch main && git pull`), on the Windows machine, `uv sync`
  run once. `uv run skills/is-it-really-real/scripts/doctor.py` exits 0. Every step below runs on this one commit.
- **M6-05's local data**, kept until M6 closes (`docs/dev/validation/README.md`, "Local test media"):
  - the work folders `$HOME\irr-m6-05\nokeys` and `$HOME\irr-m6-05\keys`, each with its `irr-runs\` and HTTP cache
    (`irr-runs\.irr-cache\`), and the neutral item copies in `keys\items\`;
  - `validation-media/M6-05/`: `<ID>/case.md` (the prompt under "Prompt", the fact-check's conclusion) and
    `results-draft.md` (each run's ID; keyed R5 and R8 were restarted, and the last run of each is the one
    measured).
- **Claude Code** (`claude` CLI) and **Chrome** with Claude in Chrome, as in M6-05. The tier-B agent can then search in
  the person's own browser (answer (3)).
- **Fact Check key** (`IRR_FACTCHECK_API_KEY`), set in the terminal only (step B.2), never in a file or a message.
  No reverse-search key (M6-05: Cloud Vision needs a billing account, TinEye a paid key).
- **Docker Desktop**, started, for the Linux container (steps A.4, C and D).
- **Idle machine** for step D.

## The items: fix and observation

Expected verdicts are M6-05's. "Row" is the copy M6-05's agent found, named in `results-draft.md`, Items and
"Step 3". Tier A reads it in the re-measured record. Tier B shows whether a live agent reaches it on its own.

| ID | Expected | Fix (task; ADR-0030 section) | Observation that shows it (tier A) | Tier B (live) |
|---|---|---|---|---|
| R1 | OUT_OF_CONTEXT | M6-19, refined alignment and the small-residual flag (5); M6-13, the Git Bash pointer | The deciding copy (keyless: the 2018 blog copy; keyed: the same blog's 2024 copy) has the same class on Windows and in the container (A.4), so both builds give `EARLIER_COPY`: OUT_OF_CONTEXT. | - (tier B records any pointer refusal or the board's recovery note, M6-13) |
| R2 | OUT_OF_CONTEXT | M6-18, an overlay at the border is no edit, and overlay rows (1, 11); M6-17, the stop test | Keyless: the broadcaster's logo card is `near_duplicate` with `overlay: true` and gives `EARLIER_COPY` on the time claim: OUT_OF_CONTEXT. Keyed: the two January 2026 copies are unchanged: OUT_OF_CONTEXT (high). | The one question says "no reverse-search API key is set" and names the fact-check database. Bing, then `firstseen.py --stop-test`; Lens in the person's browser only if no copy can decide; OUT_OF_CONTEXT. |
| R3 | OUT_OF_CONTEXT or MANIPULATED | M6-18, a review's own picture (2, 11) | The review page's body copy (keyless identical; keyed recompressed) gives `FACTCHECK_MATCH` ("Old Photo", class `false_context`) on the time claim: OUT_OF_CONTEXT. | - |
| R4 | AI_GENERATED | M6-18, `FACTCHECK_AI` (3); M6-14, citing the copy's own row | Keyless: the review's recompressed copy, cited at its own match row, gives `FACTCHECK_AI` ("Made With AI"), which decides: AI_GENERATED. `/result/earliest` is still the flagged `different` thumbnail archived 1 s earlier (G13 unchanged), so it gives `NEAR_LIMIT_HOLD`, not `ORIGIN_AI`; record what it shows. Keyed: only if a rated review page was fetched (the API did not list this review), otherwise UNVERIFIED as a search miss. | - |
| R5 | AI_GENERATED | M6-14, the mod_pagespeed name; M6-18, `FACTCHECK_AI` (3); M6-21, an outage never eases an AI verdict (10) | Keyless: `ORIGIN_AI` on the identical review copy as before, now with `FACTCHECK_AI`: AI_GENERATED. Keyed: the PageSpeed-named copy is dated through its original name (`archive_url_used`) and gives `ORIGIN_AI`; with `FACTCHECK_AI`: AI_GENERATED. | Step 4 runs with the API and a text web search; the review is fetched and matched; AI_GENERATED. |
| R6 | MANIPULATED | M6-18, `FACTCHECK_EDIT` and a review's own picture (2, 3) | The review page's copy (keyless identical; keyed `resized`) gives `FACTCHECK_EDIT` ("Altered Image") on `H:manipulated`: MANIPULATED. G15 is unchanged: the agency original stays `different`/`near_duplicate`. | - |
| R7 | OUT_OF_CONTEXT | M6-19, sampled video frames (4); M6-16, page text | Keyless: the 2015 news page's lead image (M6-05: `no_keyframe_near`) matches a sampled frame (`sampled_from`, `frame_time_s`). It was never in the M6-05 timeline, so its archive lookup is not cached and needs a live re-run (A.2). Its timeline row then gives `EARLIER_COPY`: OUT_OF_CONTEXT. Keyed: the run never fetched that page, so UNVERIFIED as a search miss. | Searches go on past the undated short-video copy (the stop test), and the frames are sampled; a `read` quote of the page's date alone is accepted (M6-16: page text is written at fetch time); OUT_OF_CONTEXT. |
| R8 | AUTHENTIC | M6-20, the signature time, the strength floor and clamps (6, 7); M6-22, the clamps by direction (12); M6-15, `answer.md` and withdraw | The `Trusted` capture's `signature_time` gives `C2PA_CAPTURE` on the time claim. The place rests on the unsigned GPS (clamped to 2), the page that documents the landmark and the inscription crop: AUTHENTIC (medium), both runs. | One run, no restart (a wrong item is withdrawn); the agent relays `report/answer.md`; the evidence image shows the subject and the signature; AUTHENTIC (medium). |

## Conventions

- **Work folders** (outside the repository, kept until M6 closes):
  - `$HOME\irr-m6-12\tier-a\` holds tier A's copies;
  - `$HOME\irr-m6-12\live\` is tier B's fresh work folder, with its own `irr-runs\` and HTTP cache;
  - `$HOME\irr-m6-12\linux\` holds the container's outputs;
  - `$HOME\irr-m6-12\release\` holds the release-check logs.
- **The skill as a user installs it**: `git archive` of `skills/is-it-really-real` at the commit, in each folder.
- **Never touch M6-05's runs.** Tier A works on copies. New records go to new paths (`*-m612.json`), and the M6-05
  records stay as they are.
- **Privacy.** Tier A reads records and prints only the rows the table needs: their class, flags, dates and tags.
  It opens no picture. Results name no person and no private post (`docs/dev/validation/README.md`).
- **Tier A commands are Git Bash** (the session runs them). A Claude session's shell keeps no variables between
  calls: run each block in one call, with the `W`, `S`, `f`, `run` and `r` lines of A.1 and A.2 at its top. **Tier B commands are Windows PowerShell 5.1.** Variables
  are set by hand from a named output line.

## Steps

### A. Tier A: the 16 M6-05 runs re-measured (local Claude session)

**A.1 Setup** (Git Bash, from the repository root):

```bash
commit=$(git rev-parse --short HEAD); echo "commit $commit"
W=~/irr-m6-12/tier-a; mkdir -p "$W/skill" "$W/nokeys" "$W/keys"
git archive HEAD skills/is-it-really-real | tar -x -C "$W/skill"
cp -r ~/irr-m6-05/nokeys/irr-runs "$W/nokeys/"
cp -r ~/irr-m6-05/keys/irr-runs "$W/keys/"
S=$(cygpath -m "$W/skill/skills/is-it-really-real/scripts")
```

The copies carry their HTTP caches (`irr-runs/.irr-cache/`), and the offline steps below replay them.

**A.2 Per run.** Set the folder (`nokeys` or `keys`) and the run ID from `results-draft.md`:

```bash
f=nokeys; run=<run ID>
r=$(cygpath -m "$W/$f/irr-runs/$run")
MSYS_NO_PATHCONV=1 uv run "$S/board.py" check --run "$r"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" verdict --run "$r" --out report/verdict-m612-before.json
MSYS_NO_PATHCONV=1 uv run "$S/match.py" --run "$r" --out match/match-m612.json
MSYS_NO_PATHCONV=1 uv run "$S/firstseen.py" --run "$r" --match match/match-m612.json --offline --out timeline/firstseen-m612.json
```

- The first `verdict` applies the new rules to the M6-05 records. A `check` violation goes into the Notes column as
  it was printed, for example `STRENGTH_UNCLAMPED`, which M6-22 says to fix by withdrawing and re-adding the item.
- `match.py` compares every recorded fetch output again with the new code, with no network: sampled frames for R7,
  overlay rows, page reviews and refined alignment. `firstseen.py --offline` dates the rows from the cache.
- A lookup the cache lacks reads as `unavailable`. Two are expected: keyed R5's original-name lookup (M6-14), and
  keyless R7's 2015 row, which no M6-05 timeline dated. Run such a timeline again live, onto the same path (the same
  match record, so it replaces the offline one and the run keeps one new timeline), and note it:

  ```bash
  MSYS_NO_PATHCONV=1 uv run "$S/firstseen.py" --run "$r" --match match/match-m612.json --out timeline/firstseen-m612.json
  ```

  It asks only the Wayback Machine about public image addresses, and it sends no picture. More than 7 days after
  M6-05, the cache has expired, so it asks again for every row, not only the missing one.
- The M6-05 timelines stay in the copy, and their uncited tags still count in the conflict check (EVIDENCE-RULES
  8.1 step 1). A `CONFLICT` that names an old `timeline/firstseen-<sha8>.json (not cited)` comes from this method,
  not from the skill: record it as such.

**A.3 Tags on the M6-05 rows.** Find the item's row in the new records by its image address. Its `class`,
`overlay`, `near_threshold`, `sampled_from`, `frame_time_s`, `archived_at`, `archive_url_used` and
`page_claim_reviews` are in the record. The board derives gate tags only for cited rows. Three kinds of item are
withdrawn and added again:

- every M6-05 item that cites a match or timeline record;
- every M6-05 item that `check` now flags, of any family (for example `STRENGTH_UNCLAMPED`, or a `--family` that is
  no longer accepted);
- each item a new tag needs.

```bash
MSYS_NO_PATHCONV=1 uv run "$S/board.py" evidence withdraw --run "$r" --id E<n> --why "M6-12 tier A: re-cited on the re-measured record"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" evidence add --run "$r" --target <C<n> or H:...> --direction <supports|contradicts> --kind computed --strength <M6-05 strength> --family <match|firstseen> --file <match/match-m612.json or timeline/firstseen-m612.json> --pointer </result/candidates/<i> or /result/earliest> --why "<M6-05 why> (M6-12 tier A re-cite)"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" check --run "$r"
MSYS_NO_PATHCONV=1 uv run "$S/board.py" show --run "$r" --json
MSYS_NO_PATHCONV=1 uv run "$S/board.py" verdict --run "$r" --out report/verdict-m612.json
```

- **Re-cite:** the same target, direction, kind, strength and pointer kind as M6-05's item; only the record changes.
  - `/result/earliest` stays `/result/earliest`, because `ORIGIN_AI` and `ORIGIN_TRACED` are given only there.
  - An item that stood for one copy but cited `/result/earliest` moves to that copy's own row (R4, M6-14).
  - `FACTCHECK_MATCH`, `FACTCHECK_AI` and `FACTCHECK_EDIT` come only from match rows: cite `match/match-m612.json`,
    family `match`, never a timeline row.
- **Re-add a flagged item:** the same requested strength, so that the board clamps it where a rule says so. Record it
  as "re-added (clamped)" or "re-added". A family that is no longer accepted is replaced by the record's declared one.
- **Add:** an item that no M6-05 item covers, but that a fix in the table above needs. Examples:
  - a match row with `FACTCHECK_EDIT` on `H:manipulated` for R6;
  - R8's intake record on the time claim, at `/result/files/0` (the pointer form the intake gate reads).

  Its strength follows the recipe table (`references/evidence-for-agents.md`). It is recorded in the Tier A table as
  "added", with the row's ID.
- Otherwise, a clamp (`STRENGTH_CLAMPED`) or a refusal is a result: record it, and change nothing to avoid it.
- `board.py show --json` lists every item with its gate tags (plain `show` stops at 25 lines). Record the tags and the
  verdict line.

Do A.2 and A.3 for all 16 runs: R1 to R8 in `nokeys` and in `keys`, the last run of each.

**A.4 R1 in the Linux container** (offline, after A.2 for both R1 runs). Build the replay image of step C.1 first. Then run the R1 copies'
`match.py` and `firstseen.py` in it. The copies are mounted read-only and copied inside the container, together with
their cache, so the Windows copies' ledgers stay as they are. The outputs land in `~/irr-m6-12/linux/tier-a/`:

```bash
W=~/irr-m6-12/tier-a; mkdir -p ~/irr-m6-12/linux/tier-a
MSYS_NO_PATHCONV=1 docker run --rm --network none \
  --mount "type=bind,src=$(cygpath -m "$W"),dst=/work/tier-a,readonly" \
  --mount "type=bind,src=$(cygpath -m ~/irr-m6-12/linux/tier-a),dst=/work/out" \
  irr-validate:m612 bash -c '
P=skills/is-it-really-real/scripts
for f in nokeys keys; do
  mkdir -p /work/out/$f && cp -r /work/tier-a/$f/irr-runs/.irr-cache /work/out/$f/
  src=$(ls -d /work/tier-a/$f/irr-runs/*-906682b7 | tail -1); cp -r $src /work/out/$f/; r=/work/out/$f/$(basename $src)
  uv run $P/match.py --run $r --out match/match-m612-linux.json | head -3
  uv run $P/firstseen.py --run $r --match match/match-m612-linux.json --offline --out timeline/firstseen-m612-linux.json | grep -E "earliest|can decide"
done'
```

Compare the deciding row in the Windows `match-m612.json` with `match-m612-linux.json`: class, `near_threshold`, PSNR
and inliers. Also compare the two timelines' earliest copies. Fill in the "Tier A, R1 on two platforms" table.

- **Pass:** the same class on both builds.
- **Finding:** a flagged `edited` row on one build against an unflagged copy class on the other. It errs on the safe
  side, but the verdicts differ: OUT_OF_CONTEXT on one build, UNVERIFIED on the other.

### B. Tier B: four live sessions (the maintainer)

**B.1 Setup** (PowerShell, at the same commit). `git archive` works only inside the repository, so the block moves there first:

```powershell
Set-Location "<the repository folder>"
$commit = git rev-parse --short HEAD
$w = "$HOME\irr-m6-12\live"
New-Item -ItemType Directory -Force "$w\.claude", "$w\items", "$w\logs", "$w\answers" | Out-Null
git archive -o "$HOME\irr-m6-12\skill.tar" HEAD skills/is-it-really-real
tar -xf "$HOME\irr-m6-12\skill.tar" -C "$w\.claude"
foreach ($n in "R2.jpg", "R5.jpg", "R7.mp4", "R8.jpg") { Copy-Item "$HOME\irr-m6-05\keys\items\$n" "$w\items\$n" }
"commit $commit"
```

Write the commit into the Results header. Then open a new PowerShell terminal for B.2 and B.3.

**B.2 Keys and doctor** (once per terminal):

```powershell
Remove-Item Env:IRR_GOOGLE_VISION_API_KEY, Env:IRR_TINEYE_API_KEY, Env:IRR_COMMAND_LOG, Env:IRR_OFFLINE, Env:IRR_HTTP_FIXTURES, Env:IRR_REPORT -ErrorAction SilentlyContinue
$k = Read-Host -AsSecureString "Fact Check key"; $env:IRR_FACTCHECK_API_KEY = [System.Net.NetworkCredential]::new('', $k).Password; Remove-Variable k
Set-Location "$HOME\irr-m6-12\live"
uv run .claude/skills/is-it-really-real/scripts/doctor.py
```

Expected: `doctor: all required checks passed`. The `browser` line names Chrome, and `api keys` says only the Fact
Check key is set.

**B.3 Each item** (R2, R5, R7, R8, in this order). Set the item and start the session:

```powershell
$id = "R2"
$env:IRR_COMMAND_LOG = "$HOME\irr-m6-12\live\logs\$id.jsonl"
$start = Get-Date; "start $start"
claude
```

Before that block, put the prompt from the "Prompt" section of `validation-media/M6-05/<ID>/case.md`, as is, on
the clipboard. A here-string keeps its quotes and line breaks; its closing `'@` starts a line:

```powershell
Set-Clipboard -Value @'
<the prompt's lines>
'@
```

In the session, paste it (Ctrl+V) and press Enter. During the run:

- **The one question.** Answer (1) yes, (2) yes and stay at the screen, (3) yes. Record its wording. Expected:
  - "no reverse-search API key is set";
  - "the web and Google's fact-check database";
  - (3) offered.
- **Searches.** Note each provider in order:
  - Bing in its window;
  - the `copies that can decide:` line of each `firstseen.py --stop-test`;
  - Lens in your browser (the agent's browser tool) or in a window;
  - the browser's further views.
  
  Time a Google check if one appears (seconds, attempts).
- **Departures, questions and interventions**, as in M6-05's Conventions. A withdrawn item is not a departure.
  Starting a second run is one. Record any `board.py` pointer refusal and the board's note when it reads a Git Bash
  rewritten pointer (M6-13).

After the answer:

```powershell
$end = Get-Date; "end $end, minutes $([math]::Round(($end - $start).TotalMinutes, 1))"
```

Copy the agent's final reply into `answers\$id.md`, close the session (`/exit`), then set the run from the `run:` line
of `board.py init` and read it:

```powershell
Remove-Item Env:IRR_COMMAND_LOG
$run = "C:/Users/<you>/irr-m6-12/live/irr-runs/<run ID>"
uv run .claude/skills/is-it-really-real/scripts/board.py show --run $run
Select-String -Encoding UTF8 -Path "logs\$id.jsonl" -Pattern '"exit_code":[1-9]'
Select-String -Encoding UTF8 -Path "logs\$id.jsonl" -Pattern '"script":"[a-z]+\.py"' | ForEach-Object { ($_.Line | Select-String -Pattern '"script":"[a-z]+\.py"').Matches.Value } | Group-Object | ForEach-Object { "$($_.Count) $($_.Name)" }
Get-Content -Encoding UTF8 "$run/report/answer.md"
```

**B.4 Check by eye** (as M6-05 step 2.5):

- **`report/report.md`.** Every statement is true of the run, readable, and no outside text renders as Markdown.
- **`report/evidence.jpg`.** Panels numbered in order. Claimed times in the claim's offset. The subject, the
  deciding copy or signature, and no large blank area.
- **The answer.** It relays `answer.md`:
  - the verdict word as printed, with "No verdict ... Confidence: none" gone;
  - at most one "Outside this check" line;
  - no advice;
  - nothing about a person.

When all four are done, close the terminal, which drops the key.

### C. Linux replay of the four tier-B runs (local container, no network)

**C.1 Image** (Git Bash, repository root, same commit): as M6-05 step 6.1, tagged `irr-validate:m612`:

```bash
ctx=$(mktemp -d)
git archive --format=tar -o "$ctx/repo.tar" HEAD skills pyproject.toml uv.lock
cat > "$ctx/Dockerfile" <<'EOF'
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
 && for s in intake keyframes board match firstseen forensics aigen; do \
      uv run skills/is-it-really-real/scripts/$s.py --help > /dev/null || exit 1; done
ENV UV_OFFLINE=1
EOF
docker build -t irr-validate:m612 "$ctx"
```

**C.2 Per tier-B run** (`id` and the run ID from B.3; `video` is the run's `input/` file name for R7, empty for a
photo):

```bash
id=R2; run=<run ID>; video=
mkdir -p ~/irr-m6-12/linux
MSYS_NO_PATHCONV=1 docker run --rm --network none \
  --mount "type=bind,src=$(cygpath -m ~/irr-m6-12/live/irr-runs),dst=/work/win-runs,readonly" \
  --mount "type=bind,src=$(cygpath -m ~/irr-m6-12/linux),dst=/work/irr-runs" \
  -e IRR_OFFLINE=1 -e IRR_HTTP_FIXTURES=/work/win-runs/.irr-cache -e run=$run -e video=$video \
  irr-validate:m612 bash -c '
cp -r win-runs/$run irr-runs/ && r=irr-runs/$run && P=skills/is-it-really-real/scripts
uv run $P/board.py verdict --run $r --out report/verdict-linux.json
uv run $P/match.py --run $r --out match/match-linux.json
uv run $P/firstseen.py --run $r --match match/match-linux.json --out timeline/firstseen-linux.json
uv run $P/forensics.py --run $r --no-reuse --out forensics/forensics-linux.json
uv run $P/aigen.py --run $r --out aigen/aigen-linux.json
if [ -z "$video" ]; then
  uv run $P/intake.py --run $r --out intake/intake-linux.json
else
  uv run $P/intake.py --run $r --no-keyframes --out intake/intake-linux.json
  uv run $P/keyframes.py --run $r --file input/$video --out linux/keyframes/keyframes.json
fi'
```

**C.3 Compare** (Git Bash). The Windows match record to compare is the one the cited timeline read: its path is in
that timeline's `inputs`. Take the Windows file names from `ls $L/match $L/timeline $L/forensics $L/aigen`:

```bash
L=~/irr-m6-12/linux/$run
diff $L/report/verdict.json $L/report/verdict-linux.json
diff $L/match/match-<sha8>.json $L/match/match-linux.json
diff $L/timeline/firstseen-<sha8>.json $L/timeline/firstseen-linux.json
diff $L/forensics/forensics-<sha8>.json $L/forensics/forensics-linux.json
diff $L/aigen/aigen-<sha8>.json $L/aigen/aigen-linux.json
diff $L/intake/intake.json $L/intake/intake-linux.json
```

Expected differences: as in
`docs/dev/validation/README.md` ("Comparing the platforms", "Replaying a run that used the network"). They now include
the bytes of sampled frames (ffmpeg builds differ). A class or `near_threshold` change on a cited row, or a changed
field that a gate reads, is a finding. Fill in the Linux table.

### D. Release checks (local Claude session, one after another, idle machine)

The template's checks (`docs/dev/validation/README.md`), on the same commit, from the repository root (Git Bash),
logs in `~/irr-m6-12/release/`. Windows runs Python 3.11 and 3.14 (3.14 is the newest installed; the Linux container
uses what `uv` resolves, recorded in its log). They also cover M6-13 and M6-19's open Windows criteria: the Python 3.11 settings depth, and the classes of the matching
fixtures on Windows with the refinement.

```bash
R=~/irr-m6-12/release; mkdir -p "$R/verifyctx"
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
docker build -t irr-verify:m612 "$R/verifyctx" > "$R/linux-build.log" 2>&1
docker run --rm -e IRR_REQUIRE_TOOLS=1 irr-verify:m612 bash -c 'grep PRETTY /etc/os-release; uv run --frozen python -V; bash scripts/dev/verify.sh' > "$R/linux.log" 2>&1; echo "exit $?" >> "$R/linux.log"
IRR_REQUIRE_TOOLS=1 UV_PROJECT_ENVIRONMENT="$R/venv-3.11" uv run --frozen --python 3.11 pytest -q -p no:cacheprovider > "$R/win311.log" 2>&1; echo "exit $?" >> "$R/win311.log"
IRR_REQUIRE_TOOLS=1 UV_PROJECT_ENVIRONMENT="$R/venv-3.14" uv run --frozen --python 3.14 pytest -q -p no:cacheprovider > "$R/win314.log" 2>&1; echo "exit $?" >> "$R/win314.log"
```

Under load, the two timing tests of the template fail and pass alone. B-241 is one of them. Run a failure alone before
recording it.

## What to check

- **Verdicts.** Each run against its expected verdict:
  - **Wrong:** a verdict that the fact-check contradicts. Always a finding.
  - **Miss:** `UNVERIFIED` where the fact-check decides. Record what the `missing:` and `open:` notes name.
  - **Pass:** the expected verdict.
  
  M6-11 projected a pass for all eight items. Tier A checks each fix on M6-05's own rows. Tier B checks that a live
  agent reaches them.
- **The fixes' observations** of the table above, each one met or not.
- **Procedure (tier B).** The one question, once, in its new wording. The search order and stop test. Step 4 in every
  run. One recorded timeline. Withdraw instead of restart. `answer.md` relayed.
- **Platforms.** R1's deciding row (A.4) and the four replays (C) as stated. The release checks pass.

## Results (filled in by the maintainer)

Commit of `main`: `f4250cf`. Windows: Python 3.14.6, exiftool 13.59, ffmpeg 9.0.2, Chrome 158. Report mode: agent
(default). Keys held: Fact Check. Tier A: 2026-11-28, a local Claude session; every A.2 call exit 0.

### Tier A (16 M6-05 runs re-measured)

| ID | Run | Expected | M6-05 verdict | New rules, M6-05 records | The M6-05 row now (class, flags, date) | Tags now | Items re-cited / added | Verdict now (confidence) | Pass? | Notes |
|---|---|---|---|---|---|---|---|---|---|---|
| R1 | no keys | OUT_OF_CONTEXT | OUT_OF_CONTEXT (medium) | OUT_OF_CONTEXT (medium) | 2018 blog copy (M33): `crop` 38.17 dB, 829 inliers, archived 2018-03-05 | `EARLIER_COPY`, `NEAR_DUP` | E1 re-cited | OUT_OF_CONTEXT (medium) | pass | - |
| R1 | keys | OUT_OF_CONTEXT | OUT_OF_CONTEXT (medium) | OUT_OF_CONTEXT (medium) | the blog's 2024 copy (M1): `crop` 34.40 dB, archived 2024-01-18 | `EARLIER_COPY`, `NEAR_DUP` | E1, E3 re-cited | OUT_OF_CONTEXT (medium) | pass | - |
| R2 | no keys | OUT_OF_CONTEXT | UNVERIFIED (none) | refused: `STRENGTH_UNCLAMPED` E3 (20 on the then `edited` card) | the broadcaster's logo card (M6): `near_duplicate`, `overlay: true`, 34.67 dB, archived 2026-06-20; the stop test counts it | `EARLIER_COPY`, `NEAR_DUP` | E3 re-cited | projected OUT_OF_CONTEXT (medium) | pass (projected) | `verdict` refused by F1 |
| R2 | keys | OUT_OF_CONTEXT | OUT_OF_CONTEXT (high) | OUT_OF_CONTEXT (high) | the two January 2026 copies (M41, M44): `crop`, archived 2026-01-29 and 2026-01-19 | `EARLIER_COPY`, `NEAR_DUP` (two origins) | E3, E4 re-cited | OUT_OF_CONTEXT (high) | pass | - |
| R3 | no keys | OUT_OF_CONTEXT or MANIPULATED | UNVERIFIED (none) | refused: `STRENGTH_UNCLAMPED` E1 | the review's body copy (M12, a PageSpeed name): `identical`; the page's own review "Old Photo" | `FACTCHECK_MATCH`, `NEAR_DUP` | E1-E3 re-cited | projected OUT_OF_CONTEXT (medium) | pass (projected) | `verdict` refused by F1 |
| R3 | keys | OUT_OF_CONTEXT or MANIPULATED | UNVERIFIED (none) | refused: `STRENGTH_UNCLAMPED` E7 | the review's body copy (M38): `recompressed` | `FACTCHECK_MATCH`, `NEAR_DUP` | E7-E9 re-cited | projected OUT_OF_CONTEXT (medium) | pass (projected) | `verdict` refused by F1 |
| R4 | no keys | AI_GENERATED | UNVERIFIED (none) | UNVERIFIED (none) | the review's copy (M29): `recompressed` 46.7 dB, archived 2026-09-04; `/result/earliest` still the flagged thumbnail (M30) | M29: `FACTCHECK_AI`, `NEAR_DUP`; earliest: `NEAR_LIMIT_HOLD` | E1 (earliest), E2 (M29) re-cited | AI_GENERATED (medium), by `FACTCHECK_AI` | pass | G13 unchanged, as expected |
| R4 | keys | AI_GENERATED (search miss expected) | UNVERIFIED (none) | UNVERIFIED (none) | no rated review page in the run (a syndicated copy, M54) | `NEAR_DUP` | E5 re-cited | UNVERIFIED (none) | search miss (expected) | the API did not list the review |
| R5 | no keys | AI_GENERATED | AI_GENERATED (medium) | AI_GENERATED (medium) | the review's identical copy (M6), archived 2026-02-27, the earliest | earliest: `ORIGIN_AI`; M6: `NEAR_DUP` only; the second review's copy (M4): `FACTCHECK_MATCH` | E1, E3, E4 re-cited; M6 on `H:ai_generated` added | AI_GENERATED (medium), by `ORIGIN_AI` | pass | no `FACTCHECK_AI` on M6: the page's host (`hoax-alert.leadstories.com`) differs from its review's `url` (`leadstories.com`), a stated cost of section 11 |
| R5 | keys | AI_GENERATED | UNVERIFIED (none) | UNVERIFIED (none) | the PageSpeed-named copy (M42): `identical`, archived 2026-02-27 under the original name (live re-run), the earliest | earliest: `ORIGIN_AI`; M42: `FACTCHECK_AI`, `NEAR_DUP` | E1 re-cited; the earliest and M42 on `H:ai_generated` added | AI_GENERATED (high), by `FACTCHECK_AI` and `ORIGIN_AI` | pass | timeline re-run live (A.2) |
| R6 | no keys | MANIPULATED | UNVERIFIED (none) | UNVERIFIED (none) | the review's identical copy (M8) | `FACTCHECK_EDIT`, `NEAR_DUP` | E2, E4 re-cited | MANIPULATED (medium), by `FACTCHECK_EDIT` | pass | the agency original (M23) stays `different` at 16.8 dB (G15) |
| R6 | keys | MANIPULATED | UNVERIFIED (none) | UNVERIFIED (none) | the review's copy (M30): `resized` 49.1 dB | `FACTCHECK_EDIT`, `NEAR_DUP` | E4, E5 re-cited (E5 at strength 1: no gate); M30 at 10 added | MANIPULATED (medium), by the added item | pass | the M6-05 agent's strength 1 decides nothing (floor 1.5) |
| R7 | no keys | OUT_OF_CONTEXT | UNVERIFIED (none) | UNVERIFIED (none) | the 2015 page's still (M1): `different`, `no_keyframe_near`. Compared with all 175 frames sampled across the video, it aligns only with those at 0.5-1.0 s (inside keyframe 0's window), at 18-24 dB: `pixels_differ` | none | E6 re-cited | UNVERIFIED (none) | **miss** | the sampling works; the 768x768 still and the circulating 320x564 re-encode differ too much in pixels (F2) |
| R7 | keys | OUT_OF_CONTEXT (search miss expected) | UNVERIFIED (none) | UNVERIFIED (none) | the 2015 page was never fetched; two undated crops | none | none | UNVERIFIED (none) | search miss (expected) | - |
| R8 | no keys | AUTHENTIC | UNVERIFIED (none) | refused: `GATES_CHANGED` E5, `STRENGTH_UNCLAMPED` E6 | the `Trusted` capture's `signature_time`, inside the claimed day | re-added E5: `C2PA_CAPTURE` on the time claim; re-added E6 (GPS): clamped to 2 | E5, E6 re-added; the landmark page and the inscription crop added on the place claim (G21) | projected AUTHENTIC (medium); without the two added items UNVERIFIED (place ratio 2) | pass (projected) | `verdict` refused by F1 |
| R8 | keys | AUTHENTIC | AUTHENTIC (medium) | refused: `GATES_CHANGED` E2 | the signature time | re-added E2: `C2PA_CAPTURE` on the time claim | E2 re-added, E10 re-cited | projected AUTHENTIC (medium) | pass (projected) | `verdict` refused by F1 |

Tally (tier A): 13 of 16 runs reach the expected verdict, 8 of them by `board.py verdict` and 5 projected (below).
Two runs are the expected search misses (keyed R4 and R7), and one is a miss (keyless R7, F2). 0 wrong. Without tier
A's added items, 3 of the 13 would not pass:

- keyless R8: the place claim;
- keyed R5: no M6-05 item cited the earliest copy;
- keyed R6: the M6-05 item had strength 1.

**Projected verdicts (F1).** In five copies, `check` still reports a violation on the withdrawn M6-05 item, so
`verdict` refuses:

- `STRENGTH_UNCLAMPED`: keyless R2, keyless R3, keyed R3;
- `GATES_CHANGED`: both R8 runs.

For these five, a diagnosis script called the board's own `check_board` and `derive_verdict` on the copy, reading
only and writing nothing. It confirmed that every remaining violation is on a withdrawn item. It gives the verdict
`board.py verdict` would print without them.

### Tier A, R1 on two platforms

| Run | Windows: class, `near_threshold`, PSNR, inliers | Linux: class, `near_threshold`, PSNR, inliers | Earliest copy W / L | Pass? |
|---|---|---|---|---|
| no keys | `crop`, false, 38.17 dB, 829 | `crop`, false, 38.16 dB, 825 | M33 2018-03-05 / M33 2018-03-05 | pass |
| keys | `crop`, false, 34.40 dB, 348 | `crop`, false, 34.38 dB, 347 | M1 2024-01-18 / M1 2024-01-18 | pass |

### Tier B (live)

| ID | Expected | Verdict (confidence) | Pass? | One question as asked | Searches in order; stop-test lines | Fix observed | Answer (`answer.md` relayed, lines) | Report by eye | Evidence image | Minutes | Departures |
|---|---|---|---|---|---|---|---|---|---|---|---|
| R2 | OUT_OF_CONTEXT | OUT_OF_CONTEXT (high) | pass | once, three parts, in Spanish: "no hay ninguna clave de API de búsqueda inversa configurada"; text fact-checks named, the database not by name; (3) offered | Bing (stop test: none); Lens in the person's Chrome (5 copies, "the search may stop"); step 4 (4 API queries, a web search); final timeline. No Google check | the BBC copy (M85): `near_duplicate`, `overlay: true` (the logo), 35.95 dB, and the nv.ua crop (M100), both archived 2026-01-19: `EARLIER_COPY` from two origins | relayed in Spanish, verdict word kept; one "Outside this check" line; no advice; explains "Earliest copy: none found" (F5) | fine (the maintainer) | fine (the maintainer) | 21.9 | none; one `factcheck.py --image-url` refused (exit 4: the URL is listed by no near-duplicate row), the agent went on |
| R5 | AI_GENERATED | AI_GENERATED (medium) | pass | once, three parts: "No reverse-search API key is set"; "the web and Google's fact-check database"; (3) offered | Bing (none); Lens in the person's Chrome, visual and exact matches (none: the earliest copy, archived 2026-02-27, is after the claim); step 4 (4 API queries, a web search; the reviews fetched); final timeline. No Google check | step 4 ran with the API and a web search: Lead Stories' identical copy gives `FACTCHECK_AI` (E1; page under `leadstories.com`, so F3 did not arise), the earliest copy `ORIGIN_AI` (E3), Maldita's copy `FACTCHECK_MATCH` (secondary) | relayed, verdict word kept; one "Outside this check" line; no advice; names a public figure only inside the reviewed claim's wording, as quoted from the reviews; it describes no person in the picture | fine (the maintainer) | fine (the maintainer) | 19.6 | none |
| R7 | OUT_OF_CONTEXT | UNVERIFIED (none) | **miss** | once, three parts: "No reverse-search API key is set"; "Fact-check searches are text-only" (the database not named); (3) offered | Bing (none; earliest M14, a flagged `different` 2025 still); Lens in the person's Chrome on frame 0 and on keyframe 4 (none); step 4 (4 API queries, a web search); final match and timeline. No Google check | 162 frames sampled; the searches went on past the undated copies; the SCMP page's date accepted as a `read` quote (E3). No row matches: the SCMP picture is a three-panel composite with blurred side bars, the PolitiFact and BBC pictures stay `different` (`no_keyframe_near`), and AFP's review of this post, listed by the API, refused the fetch (HTTP 403) (F4) | relayed, "UNVERIFIED (not decided)" kept; one "Outside this check" line; no advice; reports its own slip (the time claim's value starts a day after its text) | fine (the maintainer) | fine (the maintainer) | 22.7 | an agent slip: the time claim's stored start is a day after its text (23 February, not 22). No effect: nothing decided the time claim. No follow-up |
| R8 | AUTHENTIC | AUTHENTIC (medium) | pass | once, three parts: "No reverse-search API key is set"; "the web and Google's fact-check database"; (3) offered | Bing (none); Lens in the person's Chrome, visual and exact matches (none: 63 pictures, other photos of the same tablet); step 4 (3 API queries, a links search); final timeline. No Google check | `C2PA_CAPTURE` on `H:authentic` (E1) and, by the signature time, on the time claim (E2); the place by two pages and the unsigned GPS at 2; the memorial by the inscription crop and two pages. One run, no refusal, nothing withdrawn | relayed, verdict word kept; no "Outside this check" line; no advice | fine (the maintainer) | fine (the maintainer) | 15.9 | none |

Tally (tier B, 2026-11-28): 3 of 4 runs reach the expected verdict, 1 miss (R7, F4), 0 wrong. In every run:

- the one question was asked once, with three parts;
- Lens ran in the person's Chrome, and no Google check appeared;
- step 4 ran;
- one timeline was recorded at the end;
- there was no restart and no second question;
- every `board.py` call exited 0, with no pointer refusal and no note on a Git Bash rewritten pointer (M6-13).

B.4 by eye (the maintainer, 2026-11-28): the four reports and evidence images are fine.

Run IDs: R2 `20261128T145627Z-cda41ba6`, R5 `20261128T151837Z-9ecc3753`, R7 `20261128T153826Z-03552316`, R8
`20261128T160214Z-73eaa246`.

### Linux replay (tier B runs)

| ID | Verdict equal? | Match rows equal (class, `near_threshold`)? | Timeline equal? | Forensics, aigen equal? | Intake (and keyframes) as expected? | Findings |
|---|---|---|---|---|---|---|
| R2 | yes | yes: the classes, `near_threshold`, overlay flags and reasons of all 132 rows equal; PSNR and inliers within 0.04 dB and 3 inliers on the five matched rows that differ | yes: no row changes; no earliest copy on both | forensics: only the map bytes; aigen equal | as expected: exiftool 13.59 / 12.76 | none |
| R5 | yes | yes: the classes, `near_threshold`, overlay flags and reasons of all 138 rows equal; PSNR and inliers within 0.04 dB and 3 inliers on two `edited` rows | yes: earliest M5 on both | forensics: only the map bytes; aigen equal | as expected: the exiftool version | none |
| R7 | yes | yes: all 60 rows equal (all `different`) | yes: earliest M14 on both | forensics: only the map bytes; aigen equal | as expected: 13 keyframes with equal times, reasons and dHash/pHash; only the frame bytes differ (ffmpeg 9.0.2 / 6.1.1) | none |
| R8 | yes | yes: all 63 rows equal | yes: no earliest copy on both | forensics: only the map bytes; aigen equal | as expected: the C2PA reading equal; exiftool 12.76 names 20 Google container tags differently, which no gate reads | none |

## Release checks (filled in by the maintainer)

Once per milestone, on one commit of `main` (`git switch main && git pull`), after the code tasks of the milestone are
merged. The milestone close reads this table and re-runs nothing (`docs/dev/WORKFLOW.md`, "Checks"). The commands are
in step D; M6-28 runs them at its commit (its runbook's step B) and fills in this table.

| Check | Commit of `main` | Where (local / run link) | Result | Notes |
|---|---|---|---|---|
| Linux full suite | `6459e7e` | local container, Ubuntu 24.04.5, Python 3.15.2 (M6-28) | pass: `verify: all checks passed (full)`; 9102 passed, 9 skipped, 39 xfailed | 5 min 39 s of tests |
| Windows, Python 3.11 | `6459e7e` | local, Windows 11, CPython 3.11.15 (M6-28) | pass: 9005 passed, 106 skipped, 6 deselected (`live`), 39 xfailed | 44 min 41 s; 23 of the skips are ImageHash tests that need scipy (Python >= 3.12); covers M6-13's settings depth |
| Windows, Python 3.14 | `6459e7e` | local, Windows 11, CPython 3.14.6 (M6-28) | pass: 9028 passed, 83 skipped, 6 deselected (`live`), 39 xfailed | 54 min 33 s; covers M6-19's matching fixtures on Windows |

## Follow-ups

Issues found and the tasks created for them.

- **F1 (tier A, code).** A withdrawn item still raises its own `check` violations, so `verdict` refuses for good:
  - `STRENGTH_UNCLAMPED`, whose hint and ADR-0030's consequences of section 12 say "withdraw it and add it again";
  - `GATES_CHANGED`.

  `board_check.check_board` runs `_check_evidence` on every item, withdrawn ones included. A board started before a
  rule change, or one that spans a skill update, cannot recover. The withdrawn item's tags must still count in the
  conflict check (R-8), so the fix is a decision on which violations a withdrawn item may still raise.
- **F2 (tier A, R7).** A frame between keyframes is now sampled (R-4). But the copy a page shows can be a different
  rendition of the footage: a 768x768 still against the circulating 320x564 re-encode. It aligns at 18-24 dB, under
  the copy limits, so it stays `different`. This is the same limit as G15 (B-240): revisit with M7-01's benchmark.
- **F3 (tier A, R5).** A review page reached under another host spelling (`hoax-alert.leadstories.com`) lends its
  rating to no body picture, because its review's `url` names `leadstories.com`. This is a stated cost of ADR-0030
  section 11. For one review site, `FACTCHECK_AI` depends on which address an engine returned. (Tier B's R5 reached
  the review under `leadstories.com` and got `FACTCHECK_AI`.)
- **F4 (tier B, R7).** Live, the 2015 footage was found on three news and review pages, but no row matched it:
  - SCMP: a three-panel composite with blurred side bars;
  - PolitiFact and BBC: their pictures stay `different` (`no_keyframe_near`) against 162 sampled frames;
  - AFP: the API listed its review of this very post, but the page refused the fetch (HTTP 403).

  The page texts (SCMP's date, PolitiFact's conclusion) are `read` items and carry no gate. This is the same limit
  as F2, by other renditions (a composite, a pillarbox), plus a review site that refuses automated fetches.
- **F5 (tier B, R2, wording).** `answer.md` prints "Earliest copy: none found" right under two deciding
  `EARLIER_COPY` copies archived nine months before the claim. `/result/earliest` counts only copies of an earliest
  class (`identical`, `recompressed`, `resized`, and `crop` with `covers_subject`), and neither deciding copy is one
  (M85 is `near_duplicate` with an overlay, M100 a crop without `covers_subject`). So the line is true, but it
  reads as a contradiction, and the agent had to explain it. The line could say that no copy of an earliest class
  was found, and name the earliest dated deciding copy.

Tasks and decisions (the maintainer, 2026-11-28):

- F1: ADR-0031 section 1, task M6-25.
- F3: ADR-0031 section 2 (the same article slug), task M6-27.
- F5: task M6-26.
- F2, F4: backlog B-254, by M7-01.
- F4's refusing review site: idea I-024.
- The release checks run in M6-28, after the three fixes.
