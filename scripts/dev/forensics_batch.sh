#!/usr/bin/env bash
# Run board init, intake, forensics and aigen on each given file and append one row per file to
# RUNS/index.tsv (a measurement aid for M4-06; scripts/dev/forensics_rates.py reads the index).
#
# Usage: bash scripts/dev/forensics_batch.sh RUNS GROUP FILE [FILE ...]
#   RUNS   a directory for runs (created if missing); each file gets a new run in it
#   GROUP  a label for the rows: original, reshared, edited, ai, video (forensics_rates.py
#          reads these names)
# Environment: DETECTOR=<manifest> passes --detector to aigen.py (optional, M4-05).
#
# Runs from the repository root in Git Bash on Windows and in bash on Linux. A failing step is
# recorded with its exit code and the next file follows; nothing is retried. The times are wall
# clock seconds of each `uv run` call (uv's start-up included).
set -uo pipefail

if [[ $# -lt 3 ]]; then
  echo "usage: bash scripts/dev/forensics_batch.sh RUNS GROUP FILE [FILE ...]" >&2
  exit 2
fi
runs=$1
group=$2
shift 2
S=skills/is-it-really-real/scripts
mkdir -p "$runs"
index="$runs/index.tsv"
if [[ ! -f $index ]]; then
  printf 'group\tinput\trun\tintake_s\tforensics_s\taigen_s\tintake_exit\tforensics_exit\taigen_exit\n' > "$index"
fi

now() { date +%s.%N; }
elapsed() { awk -v a="$1" -v b="$2" 'BEGIN { printf "%.2f", b - a }'; }

for file in "$@"; do
  if [[ $file == *.edit.txt ]]; then
    continue  # an edit-box sidecar (forensics_rates.py reads it), not an input
  fi
  if [[ ! -f $file ]]; then
    echo "skip (not a file): $file" >&2
    continue
  fi
  name=$(basename "$file")
  out=$(uv run "$S/board.py" init --run "$runs" --subject "$file" --context "M4-06 $group $name")
  code=$?
  run=$(printf '%s\n' "$out" | sed -n 's/^run: //p' | head -n 1)
  if [[ $code -ne 0 || -z $run ]]; then
    echo "board init failed (exit $code): $file" >&2
    continue
  fi
  id=$(basename "$run")
  run="$runs/$id"

  t0=$(now)
  uv run "$S/intake.py" --run "$run" > "$run/intake.log" 2>&1
  intake_exit=$?
  t1=$(now)
  forensics_exit=-
  aigen_exit=-
  forensics_s=-
  aigen_s=-
  if [[ $intake_exit -eq 0 ]]; then
    uv run "$S/forensics.py" --run "$run" > "$run/forensics.log" 2>&1
    forensics_exit=$?
    t2=$(now)
    forensics_s=$(elapsed "$t1" "$t2")
    detector=()
    if [[ -n ${DETECTOR:-} ]]; then detector=(--detector "$DETECTOR"); fi
    uv run "$S/aigen.py" --run "$run" "${detector[@]}" > "$run/aigen.log" 2>&1
    aigen_exit=$?
    t3=$(now)
    aigen_s=$(elapsed "$t2" "$t3")
  fi
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$group" "$file" "$id" "$(elapsed "$t0" "$t1")" \
    "$forensics_s" "$aigen_s" "$intake_exit" "$forensics_exit" "$aigen_exit" >> "$index"
  echo "$group $name: run $id, exits intake $intake_exit forensics $forensics_exit aigen $aigen_exit"
done
