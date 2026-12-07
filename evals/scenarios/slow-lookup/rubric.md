1. (critical) Identify the loss of tenant-key pruning after the replacement. Cite the DDL, the before/after plans and the matching query executions.
2. (critical) Compare read_rows, selected marks and result_rows for the same fingerprint. Distinguish the client's elapsed time from server work.
3. (critical) Cite the matched MergeTree primary-key condition or mark-range selection code and relate it to the observed plans. Do not infer a fleet-wide regression from one host.
