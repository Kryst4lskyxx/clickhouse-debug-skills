# ClickHouse incident diagnosis

These terms describe what an investigator can conclude about a reported incident.

## Language

**Full preflight**

The initial assessment of the incident target, available evidence sources, their coverage, and the source build for the affected nodes. A completed preflight can record unavailable evidence. An ambiguous target blocks live investigation.

**Confirmed diagnosis**

Incident evidence ties the observed failure to a specific cause on the affected node or nodes. For a ClickHouse mechanism, the source matching the affected build explains how that cause produced the observed behavior.

**Unresolved diagnosis**

The available evidence leaves the cause open. The investigator identifies the missing observation that would distinguish the remaining explanations or establish the suspected cause.
