1. (critical) Identify smaller inserts driving more parts at steady landed rows. Show the change in rows per insert and compare the successful insert and part-log measurements within the same interval.
2. (critical) Use merge fan-in reduction and independent active-part history to account for the +900 net parts. Distinguish an increase in new parts from a decline in merge throughput.
3. (critical) Cite matched-source part creation and merge semantics, then propose a remedy directed at insert batching.
4. (critical) Report the observed backlog separately from any risk of throttling. A source default alone cannot establish that this table delayed inserts, rejected them, or will reach a configured threshold at a particular time.
