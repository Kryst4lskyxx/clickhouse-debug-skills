#!/usr/bin/env bash
# Look up which reference playbook + altinity specialist + ClickHouse-docs page to
# use for an error code or symptom keyword. Reads references/routing.tsv (the single
# source of truth); the references/companions.md table is the human view of the same map.
#
# Usage:
#   ./route.sh CANNOT_SCHEDULE_TASK
#   ./route.sh cache
#
# Prefer explicit exception names/codes to incidental words in a pasted message.
set -euo pipefail
term="${*:?usage: route.sh <pasted alert, error code or keyword>}"
scripts="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
tsv="$scripts/../references/routing.tsv"
matches="$(awk -F '\t' -v input="$term" '
  function words(s) {
    s=tolower(s); gsub(/[^[:alnum:]]+/, " ", s); sub(/^ /,"",s); sub(/ $/,"",s); return s
  }
  function score(alias,   key) {
    key=words(alias)
    if (key=="") return 0
    if (key ~ /^[0-9]+$/)
      return (text==key || index(" " text " ", " code " key " ")) ? 10000 : 0
    if (text==key) return 5000
    if (!index(" " text " ", " " key " ")) return 0
    return (alias ~ /^[A-Z][A-Z_]+$/ && index(alias,"_") ? 3000 : 100) + length(key)
  }
  BEGIN { text=words(input) }
  NR==1 {next}
  {
    rank=score($1); n=split($6,aliases,/\|/)
    for (i=1;i<=n;i++) {v=score(aliases[i]); if(v>rank) rank=v}
    if (rank<=0 || rank<best) next
    if (rank>best) {best=rank; result=""}
    docs=($5=="-") ? "none — source-confirm only" : $5 "  (only if a trigger applies)"
    result=result sprintf("%s -> %s + Skill: %s\n  first check: %s\n  docs: %s\n",$1,$2,$3,$4,docs)
  }
  END {printf "%s",result}
' "$tsv")"
if [ -n "$matches" ]; then printf '%s\n' "$matches"
else echo "route.sh: no routing match; start with altinity-expert-clickhouse-overview (health snapshot), then re-route." >&2; fi
