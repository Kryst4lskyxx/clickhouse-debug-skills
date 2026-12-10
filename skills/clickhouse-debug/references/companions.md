# Companion skills and remedy rules

## Companion skills

This skill owns the *diagnosis* — what's wrong, why, and where in the matched
source. It leans on companion skills for everything *around* that diagnosis.
These companions provide additional depth when installed:

```bash
npx skills add clickhouse/agent-skills                                 # Fix canon (best-practices)
npx skills add Altinity/altinity-skills/altinity-expert-clickhouse/    # deeper system.* playbooks
npx skills add Altinity/altinity-skills/altinity-profiler-clickhouse/  # per-cluster schema map
```

**1. `clickhouse-best-practices` (+ `clickhouse-architecture-advisor`) — the Fix
canon.** The canonical, versioned remedy rules maintained by ClickHouse Inc. This
skill does **not** re-derive schema/query/insert guidance. Lean on it in two places:

- **Resource safety** — the rule `agent-query-safety` is the authority for query
  caps; `scripts/chq.sh` implements it. (Also `agent-connect-mcp`,
  `agent-discovery-schema` for connection and schema discovery.)
- **The Fix stage** — when a fix touches schema, query shape, or ingestion,
  invoke it (via the Skill tool) and **cite the specific rule** rather than
  improvising. Mapping in the Fix section below.

**2. `altinity-expert-clickhouse-*` — diagnosis depth (a suite of domain
specialists).** Per-domain `system.*` playbooks (caches, dictionaries, kafka,
mutations, grants, index-analysis, ingestion, reporting, schema, storage, metrics,
part-log, logs, security, …), each shipping ready-made SQL. This skill's own
`references/query-state.md` covers the common incident signatures *with source
confirmation*; route into a specialist when the symptom lands in a domain those
references don't drill. Use the specialist routing table below. `altinity-expert-clickhouse-overview` is their entry point (health snapshot +
routing) when you don't yet know the domain.

> **Caps don't travel with their SQL.** The altinity specialists assume an
> *uncapped* MCP / `clickhouse-client` session (`event_date >= today() - 1`,
> `LIMIT 100`, no per-query memory/time/bytes cap). When you borrow one of their
> queries, run it through `chq.sh` (which injects the `agent-query-safety` caps) and
> wrap the table in `clusterAllReplicas(<cluster>, …)` if you're proxy-fronted —
> don't fire it raw at a production node.

**3. `altinity-profiler-clickhouse` — the cluster map (optional, for the Frame
stage).** Generates a per-cluster `<cluster>-analyst` knowledge base (tables,
engines, ORDER BY keys, join map, tenancy, aggregation idioms). It is **not** a live
debugger — but when a diagnosis hinges on schema you don't have memorized ("what
engine is this table, is `FINAL` the read idiom, which column prunes the index"),
load an existing `<cluster>-analyst` skill, or offer to run the profiler once while
the cluster is calm.

**4. An internal ClickHouse-context companion (optional, org-private).** Some orgs
ship a private companion (named per org, e.g. `orgname-clickhouse-context`) carrying
per-application cluster inventory (names, Prometheus label schemes, endpoints,
proxy/topology), dashboards/runbooks, the read-only credential retrieval process,
fork/source-tree mapping, and a known-incident library. It is **knowledge only** — it
runs no probes. If present, load it in the Frame stage: resolve the cluster/pod/app to
its real facts via its **application index** instead of asking the operator to recite
them, and scan its incident library before drilling from scratch. When it is absent, resolve the target during [full preflight](../SKILL.md#start-with-full-preflight).

### Routing into the altinity specialists (deeper system.* playbooks)

`references/query-state.md` is the source-confirmed core. When the symptom is in a
domain it doesn't drill (or you want a second, ready-made query set), invoke the
matching `altinity-expert-clickhouse-*` specialist via the Skill tool — then run any
SQL you adopt through `chq.sh` (caps + `clusterAllReplicas`, per the caveat above),
since the specialists assume an uncapped session. The table below is the human view
of `references/routing.tsv`; run `./route.sh <error-code|keyword>` to look a row up
from any error code the user pastes instead of reciting it.

| Symptom / finding | Specialist |
|---|---|
| Don't know where to start — want a health snapshot | `altinity-expert-clickhouse-overview` |
| Cache hit-ratio / mark / uncompressed / query cache | `altinity-expert-clickhouse-caches` |
| Dictionary load failure / high dictionary memory | `altinity-expert-clickhouse-dictionaries` |
| Kafka engine lag / consumer errors / thread starvation | `altinity-expert-clickhouse-kafka` |
| Stuck or slow mutations (`ALTER UPDATE/DELETE`) | `altinity-expert-clickhouse-mutations` |
| `ACCESS_DENIED` / `AUTHENTICATION_FAILED` / grants after upgrade | `altinity-expert-clickhouse-grants` |
| Scans larger than expected / ORDER BY / skip-index effectiveness | `altinity-expert-clickhouse-index-analysis` |
| Slow `INSERT` / high part-creation rate / batch sizing | `altinity-expert-clickhouse-ingestion` |
| Memory alert, query 241, process or pod OOM kill | `altinity-expert-clickhouse-memory` |
| Slow `SELECT` latency / query-pattern analysis | `altinity-expert-clickhouse-reporting` |
| Partitioning / ORDER BY / materialized-view anti-patterns | `altinity-expert-clickhouse-schema` |
| Disk usage / compression / part sizes / slow IO | `altinity-expert-clickhouse-storage` |
| Replicas read-only / hanging `ON CLUSTER` DDL / `KEEPER_EXCEPTION` / post-Keeper-restart | **lead with `references/keeper-state.md`**, then `altinity-expert-clickhouse-replication` |
| `part_log` forensics (micro-batch, merge backlog, znode growth) | `altinity-expert-clickhouse-part-log` |
| Load / connection saturation / queue buildup (live metrics) | `altinity-expert-clickhouse-metrics` |
| System-log TTL / unbounded log growth | `altinity-expert-clickhouse-logs` |
| Security-posture audit (users, grants, exposure) | `altinity-expert-clickhouse-security` |

Overlap, on purpose: **memory, merges, and replication** have both a specialist
*and* a source-confirmed section in `references/`. For those, lead with this skill's
references (they tie the symptom to a `file:line` in the matched tree) and pull the
specialist in for extra SQL or domain breadth. Whatever you route to, the value this
skill keeps is the same: Prometheus correlation, resource-capped HTTP probes, and
confirming the mechanism against the source you're standing in.

## The Fix stage: route through clickhouse-best-practices

Diagnosis is yours; the *remedy*, when it touches schema/query/ingestion, should
be rule-backed. Invoke `clickhouse-best-practices` and cite the rule by name
("Per `query-join-filter-before`…"). Common debug findings → rules:

| Diagnosis | Consult rule(s) |
|-----------|-----------------|
| Heavy/range-JOIN, cross product, slow JOIN | `query-join-filter-before`, `query-join-choose-algorithm`, `query-join-consider-alternatives` |
| `TOO_MANY_PARTS`, part pile-up, merge backlog | `insert-batch-size`, `insert-async-small-batches`, `schema-partition-lifecycle`, `schema-partition-query-tradeoffs` |
| `OPTIMIZE FINAL` / `FINAL` overuse | `insert-optimize-avoid-final` |
| Mutation storms (`ALTER UPDATE/DELETE`) | `insert-mutation-avoid-update`, `insert-mutation-avoid-delete` |
| Wrong/expensive primary key, poor filtering | `schema-pk-prioritize-filters`, `schema-pk-cardinality-order`, `schema-pk-filter-on-orderby` |
| Wide rows / type bloat / `Nullable` cost | `schema-types-lowcardinality`, `schema-types-avoid-nullable`, `schema-types-minimize-bitwidth` |
| JSON/Dynamic subcolumn fan-out (FD pressure) | `schema-json-when-to-use` |
| Slow scans missing skip indices | `query-index-skipping-indices` |

Operational/infra fixes that best-practices doesn't cover (per-query
`max_memory_usage` caps, `use_hedged_requests`, `max_concurrent_queries`, FD
limits, disk rebuilds, hardware tiers) stay in this skill's references — they're
the levers the diagnosis reference files document. Their **defaults and version
history** come from the `clickhouse-docs` MCP (see [documentation lookup](docs-lookup.md)): **never name a
value for a setting without first looking up its default for the version actually
running.** A recommendation to "raise `background_pool_size`" that silently
assumes the wrong baseline is how a fix becomes the next incident.
