#!/usr/bin/env bash
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/assert.sh"
. "$HERE/../_fixture.sh"
PROMQ="$HERE/../promq.sh"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT

# Instant-mode logical key is "promq|up|instant||".
mkdir -p "$tmp/fx"
key="$(_fixture_key promq "up|instant||")"
printf 'VALUE          SERIES\n1.0000         instance=ch-07\n' > "$tmp/fx/$key.tsv"

out="$(CH_REPLAY_DIR="$tmp/fx" bash "$PROMQ" 'up')"; rc=$?
assert_rc "instant replay hit exits 0" 0 "$rc"
assert_contains "instant replay body" "$out" "instance=ch-07"

# Range-mode key uses effective span/step, NOT resolved epochs.
keyr="$(_fixture_key promq "node_mem|range|1h|60s")"
printf 'AVG  MAX  SERIES\n' > "$tmp/fx/$keyr.tsv"
out="$(CH_REPLAY_DIR="$tmp/fx" bash "$PROMQ" 'node_mem' range 1h 60s)"; rc=$?
assert_rc "range replay hit exits 0" 0 "$rc"
assert_contains "range replay body" "$out" "SERIES"

# Miss exits 3.
err="$(CH_REPLAY_DIR="$tmp/fx" bash "$PROMQ" 'nope' 2>&1)"; rc=$?
assert_rc "replay miss exits 3" 3 "$rc"
assert_contains "miss names query" "$err" "nope"

mkdir "$tmp/bin"
cat > "$tmp/bin/curl" <<'STUB'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$ARGS"
printf '%s\n' '{"status":"success","data":{"resultType":"matrix","result":[{"metric":{"instance":"ch-01"},"values":[[120,"80"],[180,"1"],[240,"40"]]}]}}'
STUB
chmod +x "$tmp/bin/curl"
export PATH="$tmp/bin:$PATH" ARGS="$tmp/args" PROM="http://fixture"
out="$(CH_CAPTURE_DIR="$tmp/cap" bash "$PROMQ" 'free' window 1970-01-01T00:02:00Z 240 60s)"
assert_contains "fixed start sent" "$(cat "$ARGS")" 'start=120'
assert_contains "fixed end sent" "$(cat "$ARGS")" 'end=240'
assert_contains "timing and minimum survive formatting" "$out" $'1970-01-01T00:03:00Z\t1\tinstance=ch-01'
again="$(CH_REPLAY_DIR="$tmp/cap" bash "$PROMQ" 'free' window 120 240 60s)"
assert_eq "equivalent UTC and epochs replay identically" "$out" "$again"
for args in 'window 240 120 60s' 'window 0 60001 60s' 'window bad 240 60s' 'range 2x 5s'; do
  bash "$PROMQ" free $args >/dev/null 2>&1
  assert_rc "reject invalid arguments $args" 2 "$?"
done
finish "promq-replay.test.sh"
