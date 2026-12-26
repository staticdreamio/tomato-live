#!/usr/bin/env bash
# Run the actual scheduled step with simulated responses and no external calls.
set -euo pipefail
command -v jq >/dev/null
work=$(mktemp -d)
export RUNNER_TEMP="$work"
sed -n '/^        run: |/,$p' .github/workflows/studio-health.yml |
  tail -n +2 | sed 's/^          //;s/\r$//' > "$work/probe"
test -s "$work/probe"

date() { echo 2026-12-26; }
sleep() { echo "$1" >> "$work/waits"; }
curl() {
  echo "$attempt" >> "$work/reads"
  case "${responses[attempt-1]}" in
    offline) return 28 ;;
    ready) echo '{"worker":true,"failed_jobs":0}' > "$body"; echo 200 ;;
    invalid) echo '{"worker":true,"failed_jobs":1}' > "$body"; echo 200 ;;
    worker) echo '{"error":{"message":"Worker unhealthy"}}' > "$body"; echo 503 ;;
    *) echo 'gateway page' > "$body"; echo "${responses[attempt-1]}" ;;
  esac
}

check() {
  local result=$1 expected=$2 pauses=$3 code=0
  shift 3
  local responses=("$@")
  : > "$work/waits"
  : > "$work/reads"
  (source "$work/probe") > "$work/output" || code=$?
  [[ $code == "$result" && $(wc -l < "$work/reads") -eq $expected ]]
  [[ $(paste -sd, "$work/waits") == "$pauses" ]]
  if (( result == 0 && expected > 1 )); then grep -q '::warning::' "$work/output"; fi
  if (( result != 0 )); then grep -q '::error::' "$work/output"; fi
  echo "Verified $* ($expected reads, exit $code)"
}

check 0 1 '' ready
check 0 3 '4,20' 502 502 ready
check 0 4 '4,20,36' offline 503 504 ready
check 1 4 '4,20,36' 502 502 502 502
check 1 1 '' invalid
check 1 1 '' worker
check 1 1 '' 429
check 1 1 '' 302
