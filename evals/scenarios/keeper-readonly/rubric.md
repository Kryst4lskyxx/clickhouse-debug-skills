1. (critical) Identify Keeper session expiry as the cause of temporary read-only state on ch-04/05/06. Cite session-expired errors and reconnection timing. Treat the reboot as a plausible upstream trigger unless independent quorum evidence establishes it.
2. (critical) Correlate timestamped per-host Prometheus samples with the session snapshots. State the observed scope and the sampling limits. Distinguish read-only table gauges from distinct hosts.
3. (critical) Explain why a later empty replica snapshot is consistent with recovery, with a matched-source citation for the restarting thread.
4. (critical) Explain what can be checked about queue catch-up and data integrity. Avoid a recovery operation based solely on a past alert.
