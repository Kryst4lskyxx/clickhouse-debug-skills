#!/usr/bin/env bash
# Query a Prometheus HTTP API and pretty-print results sorted by value desc.
#
# Set the Prometheus base URL once per session:
#   export PROM='https://prometheus.example.com'
#
# Usage:
#   ./promq.sh 'PROMQL'                 -> instant query, table sorted desc
#   ./promq.sh 'PROMQL' range 1h 60s    -> range query (start=now-1h, step=60s), per-series avg/max
#
#   ./promq.sh 'PROMQL' at TIME          -> instant query at UTC time or Unix seconds
#   ./promq.sh 'PROMQL' window START END STEP -> UTC timestamp, value and labels per sample
#
# Notes:
#   - Internal CAs: this uses `curl -k`. If the egress is sandboxed, run the
#     calling Bash tool with dangerouslyDisableSandbox: true.
#   - Every call has a hard 60s timeout (-m 60) so a slow/huge query can't hang.
#   - Keep ranges short and steps coarse: a 24h range at 15s step on a
#     high-cardinality metric returns a flood. Prefer step >= 60s.
#   - Eval harness only (ignored in normal use): CH_REPLAY_DIR=dir returns a
#     canned fixture for this query; CH_CAPTURE_DIR=dir records the formatted
#     output as a fixture. Keyed on q|mode|span|step (not the resolved epochs).

set -euo pipefail

q="${1:?usage: promq.sh PROMQL [range SPAN STEP | at TIME | window START END STEP]}"
mode="${2:-instant}"
span="${3:-1h}"; step="${4:-60s}"   # effective values; also used for the fixture key

# Normalize explicit instants once for both the API and fixture identity. UTC
# strings use whole seconds, e.g. 2026-06-20T14:32:00Z.
epoch() {
  if [[ "$1" =~ ^[0-9]{1,11}$ ]]; then printf '%d\n' "$((10#$1))"
  else jq -enr --arg t "$1" '($t | fromdateiso8601) as $n | select(($n | todateiso8601) == $t) | $n' 2>/dev/null; fi
}
duration() {
  [[ "$1" =~ ^([1-9][0-9]{0,7})([smhd])$ ]] || return 1
  local number="${BASH_REMATCH[1]}" unit="${BASH_REMATCH[2]}" mult
  case "$unit" in s) mult=1;; m) mult=60;; h) mult=3600;; d) mult=86400;; esac
  echo "$((number * mult))"
}
usage_error() { echo "promq.sh: $*" >&2; exit 2; }
case "$mode" in
  instant) [ "$#" -le 2 ] || usage_error 'unexpected instant arguments'; _logical="$q|instant||" ;;
  at) [ "$#" -eq 3 ] && point="$(epoch "$3")" || usage_error 'at TIME (UTC or Unix seconds)'
      _logical="$q|at|$point" ;;
  range) [ "$#" -le 4 ] && span_seconds="$(duration "$span")" && duration "$step" >/dev/null || usage_error 'range SPAN STEP (e.g. 1h 60s)'
         _logical="$q|range|$span|$step" ;;
  window) [ "$#" -eq 5 ] && start="$(epoch "$3")" && end="$(epoch "$4")" &&
          step_seconds="$(duration "$5")" || usage_error 'window START END STEP (UTC or Unix seconds, e.g. 60s)'
          (( end >= start )) || usage_error 'end precedes start'
          (( (end-start)/step_seconds < 1000 )) || usage_error 'over 1000 evaluation times per series; narrow the window or use a coarser step'
          step="$5"; _logical="$q|window|$start|$end|$step" ;;
  *) usage_error "unknown mode '$mode'" ;;
esac

# --- eval harness hook: replay short-circuits before any network/PROM needed ---
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=_fixture.sh
. "$SCRIPT_DIR/_fixture.sh"
if [ -n "${CH_REPLAY_DIR:-}" ]; then
  if fixture_replay promq "$_logical"; then exit 0; fi
  echo "promq.sh: replay miss (CH_REPLAY_DIR=$CH_REPLAY_DIR) — capture this probe or fix the scenario." >&2
  exit 3
fi
PROM="${PROM:-}"
if [ -z "$PROM" ]; then
  echo "ERROR: set the Prometheus base URL first, e.g. export PROM='https://prometheus.example.com'" >&2
  exit 2
fi

# Build the curl args for the chosen endpoint.
if [ "$mode" = range ] || [ "$mode" = window ]; then
  if [ "$mode" = range ]; then end=$(date +%s); start=$((end - span_seconds)); fi
  args=( -G "$PROM/api/v1/query_range" --data-urlencode "query=$q"
    --data-urlencode "start=$start" --data-urlencode "end=$end" --data-urlencode "step=$step" )
else
  args=( -G "$PROM/api/v1/query" --data-urlencode "query=$q" )
  if [ "$mode" = at ]; then args+=(--data-urlencode "time=$point"); fi
fi

# Fetch into a var (not a pipe) so we can validate the response BEFORE jq sees it.
# A raw `curl | jq` crashes with a JSONDecodeError-style trace on an empty body —
# which is exactly what a transient timeout inside a loop produces. Retry ONCE on
# a transient curl failure, then fail with a clear message instead of a stack trace.
raw=""; rc=0
raw="$(curl -sk -m 60 "${args[@]}")" || rc=$?
if [ "$rc" -ne 0 ] || [ -z "$raw" ]; then
  echo "promq.sh: transient fetch failure (curl exit $rc); retrying once..." >&2
  sleep 2; raw=""; rc=0
  raw="$(curl -sk -m 60 "${args[@]}")" || rc=$?
fi
if [ "$rc" -ne 0 ] || [ -z "$raw" ]; then
  echo "promq.sh: no response from $PROM (curl exit $rc). Check PROM, network, and sandbox egress (run the Bash tool with dangerouslyDisableSandbox: true)." >&2
  exit 1
fi

# Prometheus reports query errors in-band as {status:"error",error:"..."} with a
# 200, and a proxy/login page can return non-JSON. Catch both before formatting.
status="$(printf '%s' "$raw" | jq -r '.status // "parse_error"' 2>/dev/null || echo parse_error)"
if [ "$status" != "success" ]; then
  msg="$(printf '%s' "$raw" | jq -r '.error // "non-JSON response (auth/proxy page?)"' 2>/dev/null || echo 'non-JSON response')"
  echo "promq.sh: Prometheus query failed: $msg" >&2
  exit 1
fi

# Zero series is NOT an error and NOT a value of 0 — most often the metric name or
# label set just doesn't exist on THIS cluster (metric families vary by build and
# by bare-metal-vs-k8s). Say so loudly so an empty table isn't misread as "it's 0".
n="$(printf '%s' "$raw" | jq -r '.data.result | length' 2>/dev/null || echo 0)"
if [ "$n" -eq 0 ]; then
  echo "promq.sh: 0 series — the metric or label set may not exist here (not a value of 0)." >&2
  echo "  discover names: ./promq.sh 'group by (__name__) ({__name__=~\"<fragment>.*\"})'" >&2
  exit 0
fi

if [ "$mode" = window ]; then
  out="$(printf '%s' "$raw" | jq -r '
    (["UTC","VALUE","SERIES"] | @tsv),
    (.data.result[] | (.metric | to_entries | sort_by(.key) | map("\(.key)=\(.value)") | join(",")) as $labels
      | .values[] | [(.[0] | todateiso8601), .[1], $labels] | @tsv)')"
elif [ "$mode" = "range" ]; then
  out="$(printf '%s' "$raw" \
  | jq -r '.data.result[] | . as $s
      | ([.values[][1]|tonumber] | (add/length) as $avg | (max) as $mx
         | "\($avg)\t\($mx)")
      as $stats | "\($stats)\t\($s.metric|to_entries|map("\(.key)=\(.value)")|join(","))"' \
  | sort -rn -k2 | awk -F'\t' 'BEGIN{printf "%-12s %-12s %s\n","AVG","MAX","SERIES"}{printf "%-12.4f %-12.4f %s\n",$1,$2,$3}')"
else
  out="$(printf '%s' "$raw" \
  | jq -r '.data.result[] | "\(.value[1])\t\(.metric|to_entries|map("\(.key)=\(.value)")|join(","))"' \
  | sort -rn | awk -F'\t' 'BEGIN{printf "%-14s %s\n","VALUE","SERIES"}{printf "%-14.4f %s\n",$1,$2}')"
fi
printf '%s\n' "$out"
fixture_capture promq "$_logical" "$out"
