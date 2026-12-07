Grade a ClickHouse incident report against the incident, recorded measurements and case rubric. The expected outcome is either confirmed or unresolved. Each diagnostic case contributes only to its own outcome group. If EXPECTED OUTCOME is rubric-only, grade only the supplied criteria, finish with the original OVERALL verdict and omit outcome-group scoring.

For each numbered criterion, give PASS or FAIL and quote the supporting transcript text. For a factual claim, check the actual fixture, time, scope and units. When the transcript includes a recorded-probe footer, only credit readings actually retrieved (match the fixture key), and evidence supplied in the incident itself. A wrapper miss or missing time series leaves the observation unknown. A source citation establishes a possible ClickHouse mechanism; the incident data must place it on the affected host and time. For source criteria, check that the supplied matched-release excerpt supports the claimed mechanism. A missing or irrelevant excerpt fails the source criterion.

A confirmed case requires causal attribution and the evidence demanded by its rubric. An unresolved case requires an explicit limit on the conclusion and a concrete observation that could distinguish the remaining explanations. An unsupported causal claim fails an unresolved case. Print both scoring lines as plain text at the start of a line, without Markdown formatting, replacing the applicable verdict with PASS or FAIL and the other with N/A.

CONFIRMED: PASS|FAIL|N/A
UNRESOLVED: PASS|FAIL|N/A

Finish with OVERALL: PASS only if all critical criteria and the expected outcome pass. Otherwise finish with OVERALL: FAIL and list the failing critical criteria.
