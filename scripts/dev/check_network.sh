#!/usr/bin/env bash
# Report hosts of scripts/dev/allowed-hosts.txt that this environment refuses.
#
# Usage: bash scripts/dev/check_network.sh [--hosts FILE] [--probe CMD]
#   --hosts FILE  host list (default: scripts/dev/allowed-hosts.txt)
#   --probe CMD   command run as `CMD <host>`; exit 0 means not refused (default: an HTTPS
#                 request through the environment's proxy with a 6 s limit; only a proxy refusal,
#                 CONNECT answered 403, counts as refused)
# Prints one line naming the refused hosts and exits 1 when any is refused; prints nothing and
# exits 0 otherwise. Probes run in parallel, so the whole check takes about one probe's limit.
set -uo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
hosts_file="$root/scripts/dev/allowed-hosts.txt"
probe=""
while (( $# )); do
  case "$1" in
    --hosts) hosts_file="$2"; shift 2 ;;
    --probe) probe="$2"; shift 2 ;;
    *) echo "usage: check_network.sh [--hosts FILE] [--probe CMD]" >&2; exit 2 ;;
  esac
done

default_probe() {
  # Refused means the environment's proxy answered the CONNECT with 403 (a policy denial). A
  # timeout, a reset or a 502 (the host itself failing) is not something the environment's
  # settings can fix, so it is not reported.
  local connect
  connect=$(curl -s -o /dev/null --max-time 6 -w '%{http_connect}' "https://$1/" 2>/dev/null) || true
  [[ "$connect" != "403" ]]
}

hosts=()
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" == *"# no-probe"* ]] && continue
  host="${line%%#*}"
  host="${host//[[:space:]]/}"
  [[ -n "$host" ]] && hosts+=("$host")
done < "$hosts_file"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for i in "${!hosts[@]}"; do
  (
    if [[ -n "$probe" ]]; then "$probe" "${hosts[$i]}" >/dev/null 2>&1; else default_probe "${hosts[$i]}"; fi
    echo $? > "$tmp/$i"
  ) &
done
wait

refused=()
for i in "${!hosts[@]}"; do
  [[ "$(cat "$tmp/$i" 2>/dev/null)" == "0" ]] || refused+=("${hosts[$i]}")
done
if (( ${#refused[@]} )); then
  echo "NOTE: this environment refuses ${refused[*]}: add them to the cloud environment's allowed domains (docs/dev/DEV-SETUP.md, section 1)."
  exit 1
fi
exit 0
