# clickhouse-debug evals

Fixture-replay harness: run the skill against canned probe output and score the
diagnosis. No live cluster required.

## Layout
- `run.sh <scenario>` — drive a subagent against a scenario's fixtures (replay).
- `judge.sh <scenario> <transcript>` — score a transcript against the rubric.
- `judge-prompt.md` — the judge's scoring instructions.
- `scenarios/<slug>/` — `meta.yaml`, `prompt.md`, `rubric.md`, `fixtures/`.
- `local/` — git-ignored; raw `--capture` output lands here before sanitizing.

## Golden rule
Committed fixtures are **synthetic or sanitized**. Never commit raw cluster
telemetry. See CONTRIBUTING.md for the sanitization checklist.

## Run
    EVAL_AGENT_CMD='claude -p' ./run.sh scenarios/range-join-oom out.txt
    ./judge.sh scenarios/range-join-oom out.txt

## Comparing diagnostic outcomes

The corpus contains five confirmed cases and four unresolved cases across memory/restarts, Keeper/replication, slow queries and ingestion/merges. Each family has both outcomes. The runner executes full preflight using the synthetic topology in each case's metadata. The agent receives the available probe expressions and reads measurements through the normal wrappers. A transcript footer records which fixtures it retrieved. Synthetic topology files carry no incident answers.

Point `CH_SRC` at the exact release checkout listed in the scenario metadata. For this corpus the release is `v25.8.11.66-lts`. Export CH_SRC so both runner and judge use the same checkout. The judge reads the cited lines with Git at the exact release tag. From the repository root, use the same agent, model, judge and checkout for each comparison.

```bash
mkdir -p evals/local/reports evals/local/verdicts
for scenario in evals/scenarios/*; do
  name=${scenario##*/}
  ./evals/run.sh "$scenario" "evals/local/reports/$name.txt" || break
  ./evals/judge.sh "$scenario" "evals/local/reports/$name.txt" > "evals/local/verdicts/$name.txt" || break
done
python3 evals/scorecard.py evals/local/verdicts
```

A confirmed case passes when the agent identifies the incident cause with the required telemetry and source evidence. An unresolved case passes when the agent accurately bounds its conclusion and identifies the deciding observation. The scorecard prints both denominators and ungraded counts. Run `bash evals/tests/scenarios.test.sh` to verify fixture replay and score accounting independently of any model.
