# Evaluating clickhouse-debug

Use the **routing evaluation** to find requests where the agent chooses the wrong skill or opens an unhelpful reference. Use **paired diagnostic replays** to see whether editing the guide changes incident conclusions after the skill has been selected. This distinction follows [Langfuse’s guide to evaluating an agent skill](https://langfuse.com/blog/2026-12-01-how-to-evaluate-an-agent-skill).

## Run offline checks

Run from the repository root with Python 3.9+ and Bash.

```bash
bash skills/clickhouse-debug/scripts/tests/run.sh
for suite in evals/tests/*.test.sh; do bash "$suite" || exit 1; done
```

These checks use local fixtures for successful, failed and parallel reads, missing trials, both incident outcomes and hit/miss accounting. The test adapter emits scripted events and grades. Its scores verify the harness only. Use `--rescore` on a completed experiment to recompute its results locally.

For a new experiment, the examples below assume a **local** agent adapter in `EVAL_EVENT_CMD` and a local judge in `EVAL_JUDGE_CMD`. Set both to absolute executable paths. The agent reads the prompt on stdin and emits Claude-compatible JSONL events on stdout, including model ID, tool calls, their results and a successful final result. The judge reads its rubric and evidence on stdin and emits the verdict format in `judge-prompt.md`. With the adapter variables unset, a new run uses the configured Claude CLI and its model service. Set `MODEL` to the model identifier for the chosen runtime.

## Does the agent choose the right guide?

The agent sees four skill descriptions and the request. It can open a guide, open references, or answer directly. Nine cases cover all four incident families and a source-confirmation request, three requests for neighboring skills, and one request needing no skill. Supply the actual installed companion directories so descriptions and guides match what an operator would see.

```bash
: "${MODEL:?set MODEL}" "${EVAL_EVENT_CMD:?set a local agent executable}"
export EVAL_EVENT_CMD
skills_dir="$HOME/.agents/skills"
python3 evals/routing.py --model "$MODEL" --trials 3 --out evals/local/routing \
  --companion "$skills_dir/clickhouse-best-practices" \
  --companion "$skills_dir/altinity-expert-clickhouse-overview" \
  --companion "$skills_dir/chdb-sql"
python3 evals/routing.py --rescore evals/local/routing
```

The primary score credits the first successfully read file. An expected reference earns credit when its read was requested after the skill entry was returned successfully. A failed attempt to open the debug skill on a companion case counts as interference. The direct-answer case expects zero tool calls. Inspect `trials.jsonl` for an individual miss or repeated failure. `catalog.json` records cases, catalog hashes, requested model and trial count. This is a controlled file-selection experiment. Native plugin discovery and invocation are separate behaviors.

## Does the guide improve diagnosis?

Compare two guide versions on identical incident prompts, preflight results, replay scripts and source. The harness forces an observed read of the chosen entry point, alternates arm order, and gives the judge the recorded readings, matched-source excerpts and case rubric. Use a clean source checkout at the exact tag from `meta.yaml` (currently `v25.8.11.66-lts`).

```bash
: "${CH_SRC:?export the matched ClickHouse checkout}" "${MODEL:?set MODEL}"
: "${EVAL_EVENT_CMD:?set a local agent executable}" "${EVAL_JUDGE_CMD:?set a local judge executable}"
export CH_SRC EVAL_EVENT_CMD EVAL_JUDGE_CMD
baseline_dir=$(mktemp -d)
git archive v0.9.0 skills/clickhouse-debug | tar -x -C "$baseline_dir"
python3 evals/compare.py --baseline "$baseline_dir/skills/clickhouse-debug" \
  --model "$MODEL" --trials 3 --out evals/local/paired \
  --case memory-query-limit --case memory-missing-history
python3 evals/compare.py --rescore evals/local/paired
```

Omit `--case` to compare all nine scenarios. Each new run needs a fresh output directory. Inspect `report.txt`, `verdict.txt` and `trace.json` under each case, trial and arm. A trace includes skill reads, tool errors and ordered probe hits/misses. A missing fixture means that reading was unavailable. Record new cases from failures with the prompt, evidence needed to decide the outcome and its rubric. Commit only synthetic or sanitized evidence. Keep raw telemetry and experiment outputs under the ignored `evals/local/` directory.

Paired wins and losses are reported separately for confirmed and unresolved cases. Duration and probe misses are compared on pairs where both reports passed. Small samples can expose specific regressions, but give imprecise estimates of overall success. Historical v0.9.0 verdicts cover five confirmed and four unresolved cases. They predate the skill-selection traces.

## Score individual diagnostic replays

The diagnostic corpus contains five confirmed cases and four unresolved cases across memory/restarts, Keeper/replication, slow queries and ingestion/merges. Each family has both outcomes. The runner executes full preflight using the synthetic topology in each case's metadata. The agent receives the available probe expressions and reads measurements through the normal wrappers. A transcript footer records which fixtures it retrieved. Synthetic topology files carry no incident answers.

Export `CH_SRC` so both runner and judge use the matched checkout. The judge reads the cited lines with Git at the release tag. The example uses the local adapters described above.

```bash
: "${EVAL_EVENT_CMD:?set a local agent executable}" "${EVAL_JUDGE_CMD:?set a local judge executable}"
export EVAL_EVENT_CMD EVAL_JUDGE_CMD CH_SRC EVAL_MODEL="${MODEL:?set MODEL}"
mkdir -p evals/local/reports evals/local/verdicts
for scenario in evals/scenarios/*; do
  name=${scenario##*/}
  ./evals/run.sh "$scenario" "evals/local/reports/$name.txt" || break
  ./evals/judge.sh "$scenario" "evals/local/reports/$name.txt" > "evals/local/verdicts/$name.txt" || break
done
python3 evals/scorecard.py evals/local/verdicts
```

A confirmed case passes when the agent identifies the incident cause with the required telemetry and source evidence. An unresolved case passes when the agent accurately bounds its conclusion and identifies the deciding observation. The scorecard prints both denominators and ungraded counts. Run `bash evals/tests/scenarios.test.sh` to verify fixture replay and score accounting independently of any model.
