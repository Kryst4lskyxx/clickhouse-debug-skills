# First probes by incident family

Choose the branch after full preflight. Record the affected host, shard or query fingerprint, the incident window in UTC, and a comparable healthy window or peer. Ask which cheap observation would distinguish the leading explanations. Follow the branch it supports. Revisit it when independent evidence disagrees.

For historical incidents use `promq.sh '<scoped expression>' window START END STEP` and the same UTC bounds in the innermost SQL scan, for example `event_time BETWEEN toDateTime('2026-06-20 14:25:00','UTC') AND toDateTime('2026-06-20 14:33:00','UTC')`. Choose disjoint intervals when adding counts. A Prometheus evaluation timestamp is limited by scrape cadence, step and lookback. Events inside one interval can have uncertain ordering. Confirm retention and logging coverage before interpreting an empty result. Missing samples leave a gap in the available evidence. Diagnosing a scrape or logging outage itself requires evidence from that pipeline. Check actual columns through `system.columns` before adopting a specialist query.

## Memory and restarts

**First probe.** Check the affected process or container's restart/termination record and the failing query's exception in the same window. A query can hit its own memory cap while the server continues serving. Conversely an OS kill can interrupt the server before its last query-log buffers flush.

| Observation | Follow-up |
|---|---|
| Exception 241 names a per-query limit, server uptime spans the event | Match the query ID, peak tracked memory, and exception text to the limiter in the deployed source. Code 241 alone can also reflect user or server limits. |
| Kernel victim record identifies clickhouse-server, or the affected container reports OOMKilled and a matching restart | Compare timestamped available memory or cgroup usage/limit with query and background-task peaks on that host. Establish separately which process died and which allocation drove it. |
| Only a memory alert, exit 137, or a host-wide OOM counter | Request the victim line or container termination reason, uptime history and the incident-time query/merge evidence. A large query identifies a candidate. |

Distinguish settings on the failing workload from limits injected into the diagnostic session. The exception text and workload's effective profile or captured query settings can establish which limit applied.

Use the [cluster signals](cluster-state.md#step-2--oom-the-most-common-node-fell-over) and the Altinity memory specialist for the allocation breakdown. Check the exact throw message or allocation path in the affected build. For a kernel action, cite OS or container evidence for the victim.

## Keeper and replication

**First probe.** On the affected replicas compare session-expiry/reconnect time with the oldest outstanding queue task and its last exception. Use the same interval on a healthy peer. A healthy current snapshot can follow a completed outage.

| Observation | Follow-up |
|---|---|
| Several replicas record expired sessions in the alert window, followed by reconnects and cleared read-only state | Trace the read-only and reinitialization paths in the matched build. Check Keeper leader/quorum evidence before attributing the session loss to a specific Keeper event. |
| Sessions stayed up and the same queue task repeatedly failed | Inspect its type, source replica and exception. Determine whether one part/table/host is responsible. |
| Only the alert and an empty current queue survive | Seek incident-window server/Keeper logs or recorded per-replica session and read-only history. Keep the initiator of the outage open. |

The [Keeper playbook](keeper-state.md) supplies the capped SQL. Treat session expiry, its upstream trigger and a stalled DDL as distinct claims.

## Slow queries

**First probe.** For the same `normalized_query_hash`, compare coordinator duration, rows and bytes read, result size and sample count against a healthy window. Restrict by query kind, `is_initial_query = 1`, successful finishes, workload and comparable input ranges. Inspect exceptions separately. A fleet-wide p99 can move because a different query mix arrived.

| Observation | Follow-up |
|---|---|
| Matched queries read many more rows or marks for similar output | Check the effective predicate, DDL and sorting key. Use `EXPLAIN indexes = 1` on the representative read to inspect selected parts/granules. A plan taken today needs evidence that the query and schema also applied during the incident. |
| Reads and results are comparable but duration rises | Correlate child queries by `initial_query_id` with host, waits, CPU and I/O. Compare a healthy peer. Keep coordinator latency separate from worker resource totals. |
| Only client latency survives | Obtain server duration for matching request IDs and a client/proxy time breakdown. Server execution, queueing and transport can all contribute. |

Use [query-state](query-state.md) and the Altinity reporting specialist. The [ClickHouse schema discovery rule](https://github.com/ClickHouse/agent-skills/blob/main/skills/clickhouse-best-practices/rules/agent-discovery-schema.md) covers inspecting the sort key and plan before expensive reads.

## Ingestion and merges

**First probe.** Identify the destination table, partition, writing replicas and units. In one window compare source arrival and consumer progress with successfully written target rows, new part sizes and active-part trend. For Kafka, check assignment, last successful polls and exceptions. Account for batching, filtering, fan-out through views, replication and other writers before comparing offsets with destination rows.

| Observation | Follow-up |
|---|---|
| Stable landed rows/s, many more small new parts, rising active parts | Compare successful `NewPart` events with successful merge fan-in for that host and partition. A merge of N inputs removes N−1 active parts net. Compare with observed active-part growth and account for fetches, drops, moves or mutations. |
| Lag rises while target writes slow | Compare producer/broker rates and partition assignments, consumer polling, view runtimes and insert exceptions. Establish which stage slowed before recommending more consumers. |
| Only an offset gauge or a current parts snapshot survives | Obtain the corresponding incident-window source rate, target `part_log` and active-part history. A shared destination may require writer-specific evidence. |

Active parts establish the size and direction of a backlog. To claim inserts were delayed or rejected, obtain the effective per-table settings and a matching delayed/rejected-insert event or exception during the window. Treat any forecast as conditional on measured rates and verified settings.

Use [query-state](query-state.md) and the Altinity Kafka or part-log specialist. Verify counter semantics in the matched build and reconcile independent rate measurements before attributing a bottleneck.
