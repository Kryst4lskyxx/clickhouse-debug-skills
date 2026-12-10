"""Run the same synthetic cases with two forced skill versions, or rescore locally."""
import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
from tempfile import TemporaryDirectory

from routing import DEBUG, stage
from scorecard import verdict

HERE = Path(__file__).resolve().parent
ARMS = ("baseline", "candidate")


def score(out):
    spec = json.loads((out / "experiment.json").read_text())
    if not spec["cases"] or spec["trials"] < 1:
        raise ValueError("Expected at least one complete pair")
    print(f"Model {spec['model']}, judge {spec['judge']}, {spec['trials']} trial(s) per case")
    totals = {g: {"pairs": 0, "wins": 0, "losses": 0, "baseline": 0, "candidate": 0}
              for g in ("confirmed", "unresolved")}
    efficiency = {arm: [] for arm in ARMS}
    for case, group in spec["cases"].items():
        for i in range(1, spec["trials"] + 1):
            records = []
            passed = []
            judges = []
            for arm in ARMS:
                run = out / case / str(i) / arm
                trace = json.loads((run / "trace.json").read_text())
                if "clickhouse-debug/SKILL.md" not in trace["reads"]:
                    raise ValueError(f"Missing forced entry read in {run}")
                records.append(trace)
                if spec["observed_judge_model"]:
                    judges.append(json.loads((run / "judge-model.json").read_text()))
                passed.append(verdict(run / "verdict.txt", group) == "PASS")
            if not records[0]["models"] or records[0]["models"] != records[1]["models"]:
                raise ValueError(f"Agent model differed or was unrecorded in {case}, trial {i}")
            if judges and (not judges[0] or judges[0] != judges[1]):
                raise ValueError(f"Judge model differed or was unrecorded in {case}, trial {i}")
            left, right = passed
            total = totals[group]
            total["pairs"] += 1
            total["baseline"] += left
            total["candidate"] += right
            total["wins"] += right and not left
            total["losses"] += left and not right
            if left and right:
                for arm, trace in zip(ARMS, records):
                    efficiency[arm].append(trace)
    for group, t in totals.items():
        n = t["pairs"]
        if n:
            print(f"{group}: baseline {t['baseline']}/{n}, candidate {t['candidate']}/{n}, "
                  f"wins {t['wins']}, losses {t['losses']}, change {100 * (t['wins'] - t['losses']) / n:+.1f} pp")
    for arm, traces in efficiency.items():
        if traces:
            probes = [p for trace in traces for p in trace["probe_attempts"]]
            misses = sum(p[2] == "miss" for p in probes)
            durations = [t["duration_ms"] for t in traces if t.get("duration_ms") is not None]
            duration = f", median {statistics.median(durations) / 1000:.1f}s" if len(durations) == len(traces) else ""
            print(f"{arm}, {len(traces)} jointly passing pairs: {misses}/{len(probes)} probe misses, "
                  f"{sum(t['tool_errors'] for t in traces)} tool errors{duration}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--rescore", type=Path)
    parser.add_argument("--baseline", type=Path, help="Baseline skill directory containing SKILL.md")
    parser.add_argument("--candidate", type=Path, default=HERE.parent / "skills" / DEBUG)
    parser.add_argument("--model")
    scenarios = sorted(p.name for p in (HERE / "scenarios").iterdir() if p.is_dir())
    parser.add_argument("--case", action="append", choices=scenarios)
    parser.add_argument("--trials", type=int, default=1)
    args = parser.parse_args()
    if args.rescore:
        score(args.rescore)
        return
    if not args.baseline or not args.model or args.trials < 1 or not os.environ.get("CH_SRC"):
        parser.error("New experiments require --baseline, --model, positive --trials, and a matched CH_SRC")
    if bool(os.environ.get("EVAL_EVENT_CMD")) != bool(os.environ.get("EVAL_JUDGE_CMD")):
        parser.error("For an adapter-based experiment set both EVAL_EVENT_CMD and EVAL_JUDGE_CMD")
    skills = dict(zip(ARMS, (args.baseline.resolve(), args.candidate.resolve())))
    for skill in skills.values():
        if not (skill / "SKILL.md").is_file():
            parser.error(f"Missing SKILL.md in {skill}")
    source = Path(os.environ["CH_SRC"]).resolve()
    if subprocess.check_output(["git", "-C", source, "status", "--porcelain", "--untracked-files=normal",
                                "--", "src", "base", "programs"], text=True).strip():
        parser.error("CH_SRC has local changes to source used by the actor or judge")

    def revision(ref):
        return subprocess.check_output(["git", "-C", source, "rev-parse", "--verify", ref], text=True).strip()
    cases = {}
    head = revision("HEAD")
    for case in args.case or scenarios:
        lines = (HERE / "scenarios" / case / "meta.yaml").read_text().splitlines()
        meta = dict(line.split(": ", 1) for line in lines if ": " in line)
        version = meta["version"].strip('"')
        if revision(f"refs/tags/v{version}^{{commit}}") != head:
            parser.error(f"{case} requires the checkout at v{version}")
        cases[case] = meta["outcome"]
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    env = {**os.environ, "CH_SRC": str(source), "EVAL_MODEL": args.model}
    env.pop("EVAL_AGENT_CMD", None)
    if env.get("EVAL_JUDGE_CMD"):
        env.pop("EVAL_JUDGE_MODEL", None)
    else:
        env["EVAL_JUDGE_MODEL"] = args.model
    with TemporaryDirectory() as temp:
        # Snapshot once so the hashed guides are the ones used in every trial.
        snapshots = {}
        digests = {}
        for arm, skill in skills.items():
            root = Path(temp) / arm
            catalog = stage(root, [skill])
            if DEBUG not in catalog:
                parser.error(f"{skill} must contain the {DEBUG} skill")
            snapshots[arm] = root / DEBUG
            digests[arm] = catalog[DEBUG]["sha256"]

        spec = {
            "guides": digests, "cases": cases, "trials": args.trials,
            "model": args.model, "source": head,
            "actor": env.get("EVAL_EVENT_CMD") or "claude",
            "judge": env.get("EVAL_JUDGE_CMD") or args.model,
            "observed_judge_model": not bool(env.get("EVAL_JUDGE_CMD")),
        }
        (out / "experiment.json").write_text(json.dumps(spec, indent=2) + "\n")
        for idx, case in enumerate(cases):
            scn = HERE / "scenarios" / case
            for i in range(1, args.trials + 1):
                # Alternate order to avoid always giving one version the first run.
                for arm in (ARMS if (idx + i) % 2 else ARMS[::-1]):
                    run = out / case / str(i) / arm
                    run.mkdir(parents=True)
                    # Give each arm the same visible path and expose only its guides.
                    guide = Path(temp) / "clickhouse-debug"
                    shutil.copytree(snapshots[arm], guide)
                    env.update(EVAL_SKILL_DIR=str(guide), EVAL_TRACE=str(run / "trace.json"))
                    env["EVAL_JUDGE_TRACE"] = str(run / "judge-model.json")
                    report = run / "report.txt"
                    subprocess.run([HERE / "run.sh", scn, report], env=env, cwd=temp,
                                   stdout=subprocess.DEVNULL, check=True)
                    shutil.rmtree(guide)
                    with (run / "verdict.txt").open("w") as dest:
                        subprocess.run([HERE / "judge.sh", scn, report], env=env, cwd=temp, stdout=dest, check=True)
    score(out)


if __name__ == "__main__":
    main()
