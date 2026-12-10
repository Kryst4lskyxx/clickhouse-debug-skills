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
if [ -n "${EVAL_JUDGE_MODEL:-}" ] && [ -z "${EVAL_JUDGE_CMD:-}" ]; then
  printf '%s' "$payload" | claude -p --bare --disable-slash-commands --strict-mcp-config --tools "" --no-session-persistence --model "$EVAL_JUDGE_MODEL" --output-format json | python3 -c '
import json, os, sys
from pathlib import Path
result = json.load(sys.stdin)
if result.get("subtype") != "success" or result.get("is_error"):
    sys.exit("Judge failed to return a verdict")
if os.environ.get("EVAL_JUDGE_TRACE"):
    Path(os.environ["EVAL_JUDGE_TRACE"]).write_text(json.dumps(sorted(result.get("modelUsage", {}))) + "\n")
print(result["result"])'
elif [ -n "${EVAL_JUDGE_CMD:-}" ] && [ -x "$EVAL_JUDGE_CMD" ] && [ -f "$EVAL_JUDGE_CMD" ]; then
  printf '%s' "$payload" | "$EVAL_JUDGE_CMD"
else
  printf '%s' "$payload" | ${EVAL_JUDGE_CMD:-claude -p}
fi
