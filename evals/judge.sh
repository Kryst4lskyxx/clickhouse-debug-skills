#!/usr/bin/env bash
# Score a diagnosis transcript against a scenario rubric using an LLM judge.
# Usage: judge.sh <scenario-dir> <transcript-file>
# Judge command is injectable for testing: EVAL_JUDGE_CMD (default: claude -p).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

scn="${1:-}"; transcript="${2:-}"
if [ -z "$scn" ] || [ -z "$transcript" ]; then
  echo "usage: judge.sh <scenario-dir> <transcript-file>" >&2; exit 2
fi
[ -f "$scn/rubric.md" ] || { echo "judge.sh: no rubric at $scn/rubric.md" >&2; exit 2; }
[ -f "$transcript" ]    || { echo "judge.sh: no transcript at $transcript" >&2; exit 2; }

outcome="$(sed -n 's/^outcome: //p' "$scn/meta.yaml" 2>/dev/null || true)"
payload="$(
  cat "$HERE/judge-prompt.md"
  printf '\nEXPECTED OUTCOME: %s\n' "${outcome:-rubric-only}"
  if [ -f "$scn/prompt.md" ]; then cat "$scn/prompt.md"; fi
  if [ -f "$scn/fixtures/index.tsv" ]; then
    while IFS=$'\t' read -r key probe; do
      printf '\n[%s.tsv] %s\n' "$key" "$probe"
      cat "$scn/fixtures/$key.tsv"
    done < "$scn/fixtures/index.tsv"
  fi
  printf '\n===== MATCHED SOURCE EXCERPTS =====\n'
  python3 "$HERE/source_evidence.py" "$scn" "$transcript"
  printf '\n===== RUBRIC =====\n'; cat "$scn/rubric.md"
  printf '\n===== TRANSCRIPT =====\n'; cat "$transcript"
)"
printf '%s' "$payload" | ${EVAL_JUDGE_CMD:-claude -p}
