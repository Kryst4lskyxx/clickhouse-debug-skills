#!/usr/bin/env bash
# Exercise every committed diagnostic record via the public wrappers.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
scripts="$root/skills/clickhouse-debug/scripts"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
records=0
for scn in "$root"/evals/scenarios/*; do
  export CH_REPLAY_DIR="$scn/fixtures"
  while IFS=$'\t' read -r key logical; do
    case "$logical" in
      SELECT*|EXPLAIN*|SHOW*) "$scripts/chq.sh" "$logical" > "$tmp/result" ;;
      *'|window|'*) IFS='|' read -r expr mode start end step <<< "$logical"; "$scripts/promq.sh" "$expr" window "$start" "$end" "$step" > "$tmp/result" ;;
      *'|range|'*) IFS='|' read -r expr mode span step <<< "$logical"; "$scripts/promq.sh" "$expr" range "$span" "$step" > "$tmp/result" ;;
      *'|instant||') "$scripts/promq.sh" "${logical%|instant||}" > "$tmp/result" ;;
      *) echo "unknown fixture input $logical" >&2; exit 1 ;;
    esac
    cmp "$tmp/result" "$CH_REPLAY_DIR/$key.tsv"
    records=$((records + 1))
  done < "$scn/fixtures/index.tsv"
  outcome="$(sed -n 's/^outcome: //p' "$scn/meta.yaml")"
  family="$(sed -n 's/^family: //p' "$scn/meta.yaml")"
  touch "$tmp/$family-$outcome"
done
for family in memory replication slow-queries ingestion; do
  for outcome in confirmed unresolved; do test -f "$tmp/$family-$outcome"; done
done
mkdir "$tmp/judgments"
printf 'CONFIRMED: PASS\nUNRESOLVED: N/A\nOVERALL: PASS\n' > "$tmp/judgments/range-join-oom.txt"
printf 'CONFIRMED: N/A\nUNRESOLVED: FAIL\nOVERALL: FAIL\n' > "$tmp/judgments/memory-missing-history.txt"
score="$(python3 "$root/evals/scorecard.py" "$tmp/judgments")"
[[ "$score" == *"confirmed: 1/1 graded passed"* && "$score" == *"unresolved: 0/1 graded passed"* ]]
echo "PASS: $records diagnostic records, four families with both outcomes, separate score denominators"
