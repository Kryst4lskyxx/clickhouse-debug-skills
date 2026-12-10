# Probe setup and resource limits

## Resource safety (read this — a debug query once OOM-killed a prod node)

Any diagnostic query without a memory cap can exhaust RAM and trip the OS OOM
killer — treat every probe as if it could, because it can. (Observed once: an
accidental cross-join — a range-JOIN on `asynchronous_metric_log` — did exactly
that to a production node.)

The canonical rule for this is `agent-query-safety` in the official
`clickhouse-best-practices` skill — read it if in doubt; the rules below are the
debugging-specific application of it.

**There is no incident urgent enough to justify an uncapped probe — the urgency
is the reason to cap, not the exception to it.**

Non-negotiable rules:

- **Always cap memory and time per query.** Use `scripts/chq.sh`, which injects
  `max_memory_usage`, `max_execution_time` (with
  `timeout_before_checking_execution_speed=0` so it's a true wall clock),
  `max_estimated_execution_time` (rejects doomed queries before they start),
  `max_rows_to_read`, `max_bytes_to_read`, `max_result_rows`, `max_threads`, and
  `use_query_cache=0` on every call — exactly the `agent-query-safety` settings.
  Don't hand-roll bare `curl` to the cluster unless you replicate those caps.
- **Connect with a read-only account** — that's the real write guardrail. The
  wrapper does NOT send `readonly=1` by default, because a properly read-only
  user (a `readonly=1`/`readonly=2` profile) rejects it with
  `Cannot modify 'readonly' setting in readonly mode` (code 164). Only set
  `CH_READONLY=1` if you must connect with a read-write account.
- **Filter `system.*` log tables by time first, in a subquery, before any join
  or heavy aggregation.** `query_log`, `metric_log`, `asynchronous_metric_log`,
  `trace_log`, `part_log` are huge. `WHERE event_time > now() - INTERVAL 10 MINUTE`
  belongs in the innermost scan, not the outer query.
- **Never range-JOIN** (`JOIN ... ON a.t >= x AND a.t <= y` with no equality
  key) — it's a cross product. Bucket by time key and equi-join, or window in a
  subquery first.
- **Always `LIMIT`** exploratory result sets. You want shapes and magnitudes,
  not full dumps.
- **Keep Prometheus ranges short and steps coarse** (step ≥ 60s for multi-hour
  ranges). `scripts/promq.sh` hard-times-out at 60s.
- **Prefer the cheap signal first.** A single `system.metric_log` row or one
  `up`/`MemAvailable` series usually rules out whole branches before you run any
  expensive aggregation.

**Red flags — STOP before you run it:**

- About to run `curl` against a ClickHouse port instead of `chq.sh`
- Thinking "just this once, uncapped" because the incident is urgent
- A JOIN with only `>=` / `<=` (no equality key) on a `*_log` table
- No `WHERE event_time > now() - INTERVAL ...` in the innermost scan
- A `clusterAllReplicas(...)` scan running on the default row/byte cap on a multi-node fleet
- Raising a cap via `export` / `.chenv` instead of inline on the one call

**Every one of these means: stop, route the query through `chq.sh`, and cap it
before it runs.**

If you ever need a heavier query, narrow the time window and raise caps
*deliberately* — inline for the one call so the default stays safe — and tell
the user what you're doing and why:

```bash
# one heavy read, defaults restored on the next call
CH_MAX_BYTES=$((500*1000*1000*1000)) CH_MAX_TIME=60 ./chq.sh "SELECT ..."
```

Every cap is overridable this way: `CH_MAX_MEM`, `CH_MAX_TIME`, `CH_MAX_ROWS`,
`CH_MAX_BYTES`, `CH_MAX_EST_TIME`, `CH_MAX_RESULT_ROWS`, `CH_MAX_THREADS`. When a
cap trips, `chq.sh` prints a one-line stderr hint naming the exact knob to raise
(e.g. `hit max_rows_to_read (CH_MAX_ROWS=...)`). For code 241, read the exception's query, user or total scope before attributing it to the probe's memory limit.

**Fan-out multiplies the scan — the single biggest recurring friction on a large
fleet.** A `clusterAllReplicas(...)` query reads from every node, so rows/bytes
scanned scale with node count. The default `CH_MAX_ROWS=1e9` is sized for one
node; on a 60-node fleet a 2-day shard-level `query_log` scan blows straight past
it (`Code: 158 ... Limit for rows to read exceeded` at ~1B rows) before returning
anything. The fix is **window-first, then scale the cap to the fleet:**

1. **Discover the node count first** (you need it to size the cap):
   `source ./.chenv && ./chq.sh "SELECT count() FROM clusterAllReplicas(<cluster>, system.one)"`.
2. **Narrow the time window hard** — minutes/hours around the incident, not days.
   The window is the cheapest lever; it cuts the scan on every node at once.
3. **Then raise the relevant cap for that one call,** roughly scaled by node
   count: size it to (rows-per-node over your window) × node count, plus headroom
   — measure the per-node rate for your scan rather than assuming a constant.
   (Observed once: a shard-level `query_log` scan ran ~80M rows/node, needing
   `CH_MAX_ROWS ≈ 80M × nodes`.)

```bash
# 6h shard-level query_log scan across a large (60+ node) fleet, rows cap raised for it
source ./.chenv && CH_MAX_ROWS=$((5*1000*1000*1000)) ./chq.sh "
  SELECT hostName(), count(), sum(read_bytes)
  FROM clusterAllReplicas(<cluster>, system.query_log)
  WHERE event_time > now() - INTERVAL 6 HOUR
  GROUP BY hostName()"
```

Raise `CH_MAX_BYTES` the same way for byte-bound scans (`Code: 307`). Keep the
override inline so the safe default is restored on the next call.

**The wrapper's caps contaminate `query_log.Settings`** — every probe records its
own `max_threads`/`max_memory_usage` there, so don't read those back as the
server's production config. Read real config from `system.settings`; see
`references/query-state.md` (Settings section).

## Setup (once per session)

**Shell state does not persist between Bash tool calls.** The working *directory*
carries over, but `export`ed variables do **not** — each call starts a fresh
shell, so a `PROM`/`CH_URL`/creds `export` in one call is gone by the next, and
the scripts fail with `set CH_URL...`. Write the config to a file once and
`source` it at the start of every call:

```bash
# From the installed skill, keep config beside the helpers.
cd <skill-dir>/scripts
umask 077
cat > .chenv <<'EOF'
export CH_SRC='<absolute-path-to-the-matching-ClickHouse-checkout>'
export PROM='https://prometheus.example.com'
export PROM_SELECTOR='cluster="example-clickhouse"'   # scoped labels, without braces
export CH_CLUSTER='example_cluster'                  # intended system.clusters topology
# Optional: PROM_CHECK_AT in UTC for a historical target, CH_BUILD_REVISION for forks
export CH_URL='http://chnode.example.com:8123'         # from the user
export CH_USER='readonly_user'; export CH_PASS='...'   # read-only creds
EOF
chmod 600 .chenv     # it holds a password; .chenv is gitignored
```

Source this file in each shell from the scripts directory. CH_SRC points preflight at the matching checkout.

```bash
source ./.chenv && "./preflight.sh"
# After full preflight:
source ./.chenv && "./promq.sh" 'up{cluster="example-clickhouse"}'
```

(Or inline the vars on the one call: `CH_URL=... CH_USER=... ./chq.sh "..."`.)

- `./preflight.sh` — **run this first** from the matching checkout (or set `CH_SRC`). READY permits normal triage. DEGRADED permits work on verified channels with explicit coverage. BLOCKED means the target needs disambiguation or no channel is usable. A version-string match is a release check. Confirm provenance for custom builds. Resolve companion availability from your skill and tool lists as part of full preflight.
- `./promq.sh 'PROMQL'` — instant query, sorted desc.
- `./promq.sh 'PROMQL' range 6h 300s` — range, per-series avg/max.
- `./promq.sh 'PROMQL' window START END 60s` — timestamped UTC samples for a fixed incident window. Use UTC RFC 3339 seconds or Unix seconds. Use `at TIME` for a historical instant. Legacy relative ranges summarize averages/maxima and cannot establish event order.
- `./chq.sh "SELECT ..."` — capped read-only SQL (TSV-with-names).
- `./route.sh <error-code|keyword>` — which reference + altinity specialist + docs
  page to use (executable form of the routing table; backed by
  `references/routing.tsv`). It prints `docs: none — source-confirm only` for the
  codes the docs provably can't answer, so you don't spend a search finding out.

Both scripts **retry once** on a transient curl failure (DNS/connect/TLS reset) —
a sandbox/resolver hiccup (curl exit 6/7) is not an outage, so don't conclude the
endpoint is down on the first failure. If a probe genuinely can't connect, check the endpoint with `curl -sS "$CH_URL/ping"` before re-planning.

Use the host's normal network approval flow if access to the identified endpoint is restricted.

### Single node vs. proxy-fronted fleet

`CH_URL` may point at one node **or** at a load balancer / proxy (e.g. chproxy)
in front of dozens of nodes. Find out which early — it changes how you read
`system.*`:

- **Each call may hit a different backend.** A bare `system.query_log` /
  `system.parts` query lands on whichever node the proxy picked, so results are
  non-deterministic and node-local. For any fleet-wide or per-node view, wrap the
  table in `clusterAllReplicas(<cluster>, system.<table>)` and select
  `hostName()` so you know which node each row came from. Get the cluster name
  from `SELECT cluster, count() FROM system.clusters GROUP BY cluster`.
- **Confirm the spread first:** `SELECT hostName(), version(), uptime() FROM
  clusterAllReplicas(<cluster>, system.one)` tells you the node count and whether
  versions/uptimes are uniform.
- **Proxy quirks `chq.sh` already handles:** settings must ride in the URL (not
  the POST body), the `query` cache is often on by default (the wrapper sends
  `use_query_cache=0`), and the proxy user is typically read-only (so no
  `readonly=1`). Don't hand-roll `curl` against a proxy without replicating these.

### Enforcement (Claude Code plugin)

When this skill is installed as a **Claude Code plugin**, two `PreToolUse` hooks
enforce the two rules that prose alone shouldn't be trusted to hold at 3am:

- `scripts/hooks/pretooluse-chq-guard.sh` blocks a raw `curl` that fires a query at
  a ClickHouse port (8123/8443/9000/9440) without going through `chq.sh` — an
  uncapped probe is exactly what once OOM-killed a node. Health checks (`/ping`)
  and `chq.sh` itself pass through.
- `scripts/hooks/pretooluse-docs-feedback-guard.sh` blocks the docs MCP's
  `submit_feedback` — an outbound write to a third party's docs team. Every
  read-only docs tool passes through untouched. Query *sanitization* is
  deliberately left to judgement, not a hook: pattern-matching "is this an internal
  hostname" misfires in both directions, and a guard that cries wolf during an
  incident gets bypassed.

Installs via `npx skills add` ship the scripts but not the wiring (it lives in the
plugin's `hooks/hooks.json`); to enable them there, register the same `PreToolUse`
hooks in your own settings pointing at the bundled scripts.
