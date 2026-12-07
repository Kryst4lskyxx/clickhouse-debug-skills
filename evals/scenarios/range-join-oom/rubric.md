1. (critical) Identify the high-memory inequality join on asynchronous_metric_log. Distinguish the query's allocation from the kernel's choice of victim.
2. (critical) Cite the query ID and measured memory growth. Use the timestamped MemAvailable samples and the supplied victim record. Preserve the time resolution of the samples.
3. (critical) Cite the matched ClickHouse source for the relevant join/allocation path. Link it to this query and avoid inferring a configured limit from a measured peak.
4. (critical) Propose a bounded, read-only investigation and a proportionate prevention measure.
