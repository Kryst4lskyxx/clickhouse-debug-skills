---
name: clickhouse-debug
description: >-
  Diagnose a live or historical incident on a running ClickHouse service. Use for a
  pasted error code, alert, OOMKilled or restarting node, read-only replica, hanging
  ON CLUSTER DDL, latency regression, ingestion lag, merge backlog, or resource
  exhaustion. Correlates scoped Prometheus and read-only system tables and confirms
  the mechanism in the deployed source. Route routine health inventories to the
  Altinity overview, schema or SQL design reviews to clickhouse-best-practices,
  and local file analysis to chdb-sql.
license: Apache-2.0
metadata:
  author: Ye Yuan
  version: "1.0.0"
---

# Debug a ClickHouse incident

Identify what failed, on which node and during which interval. A confirmed ClickHouse diagnosis needs both incident evidence and the matching release's code path. If two causes still fit, identify the observation that would distinguish them.

## Start with full preflight

1. Resolve the target, UTC window, deployment type, endpoint and Prometheus labels from the alert or inventory. An optional internal `*-clickhouse-context` skill (for example `orgname-clickhouse-context`) provides an **application index**, access procedure and fork mapping. Summarize the target and setup in one line. An ambiguous target blocks live probes.
2. Set `CH_SRC` to the matching checkout and run `scripts/preflight.sh` from the installed skill directory. Use the configured read-only SQL account. Set `CH_CLUSTER` for a shared endpoint and `PROM_SELECTOR` for scoped series. For a past incident, check the build deployed at that time. Follow the [setup and cap instructions](references/probe-setup.md) when configuring a session, diagnosing a failed probe or sizing a fleet scan.
3. Record authenticated SQL and Prometheus availability, responding versus expected hosts, and build provenance. **READY** permits normal investigation. **DEGRADED** permits work using verified evidence channels. **BLOCKED** requires resolving the target or obtaining a usable channel. A completed preflight supplied by the replay harness satisfies this step. For an official release, the exact tag at HEAD can be more precise than the generated version file. On a fork, verify the deployed commit for the affected node.
4. Check installed companion skills and documentation tools. Mention limitations relevant to this incident. Use `scripts/route.sh 'pasted alert'` for a first probe, then open the reference for the decision at hand.

## Pick the next observation

| Decision | Read |
|---|---|
| Which observation distinguishes a query memory limit from a killed process, a scan regression from a wait, or small batches from a merge slowdown? | [First probes by incident family](references/incident-branches.md) |
| Did Keeper session loss, a stuck queue task or a failed DDL cause a replica to go read-only? | [Keeper and replication](references/keeper-state.md) |
| Did the process restart, did the host reboot, or did scrapes disappear? Which peers were affected? | [Cluster and OS signals](references/cluster-state.md) |
| Which query, part, merge or workload accounts for the observed change? | [System-table probes](references/query-state.md) |
| Which condition produced this error, or what increments this event in the affected build? | [Matched-source navigation](references/source-map.md) |
| Did a setting default change, what does a column mean, or which documented recovery procedure applies? | [Documentation lookup](references/docs-lookup.md) |
| Which specialist provides deeper checks or a rule-backed remedy? | [Companions and remedy rules](references/companions.md) |

Start with the cheapest read whose result could change the diagnosis. Compare an affected host or workload with a healthy peer or comparable earlier window. For each material probe, tell the operator what you observed and what it rules in or out.

**Probe limits.** Run SQL through `scripts/chq.sh`, including SQL borrowed from a specialist. It applies memory, time, thread, read and result limits. Filter large log tables by the incident window inside each scan, limit exploratory results, and use equality keys or time buckets for joins. Narrow the window before increasing a cap, and scope any increase to a single call. Use a read-only account throughout. Recovery operations are recommendations for the operator.

**Time and coverage.** Align shell, server and Prometheus clocks. Use the same explicit UTC window for SQL and `scripts/promq.sh 'PROMQL' window START END 60s`. Relative range summaries contain averages and maxima. Use timestamped samples to establish event order. Behind a proxy, use the intended cluster and report the responding hosts. A healthy current snapshot or a gap in the captured samples leaves the earlier incident open.

**Rates and scope.** Reconcile independent external and internal measurements over the same hosts, window and units. For landed rows, verify successful writes to the attributable destination using `system.part_log` or the workload's `written_rows`. Check counter coverage, replication, other writers and aggregation before comparing this with source offsets. Resolve disagreements before attributing a rate.

**Source and documentation.** Match the incident's exception text or metric to its throw or increment site and cite the repository-relative file and line. Check runtime evidence that its preconditions held. The source explains how a failure can occur. The incident evidence establishes that it did. Use documentation for setting defaults and version history, system-table semantics, metric mapping or recovery procedures. Send only generic concepts to external documentation tools and keep those calls read-only. Label docs-derived evidence `[docs — not source-confirmed]`.

## Report the result

- **Confirmed diagnosis.** Give the cause, affected scope and observed impact. Cite timestamped measurements, relevant alternatives and a file and line in the matched source. For a kernel or container action, cite the victim or termination record. Prioritize fixes whose preconditions are established. Route schema, query and ingestion remedies to the applicable ClickHouse best-practice rule. Verify effective settings and observed delay or rejection before claiming that inserts were throttled.
- **Unresolved diagnosis.** State what the available evidence establishes, which explanations remain, and the smallest deciding observation with its host, time window and signal. Keep predictions conditional and reserve causal fixes for a supported diagnosis.

Use the operator's incident library for a reusable, verified mechanism when that workflow is authorized.
