"""Test skill selection and reference reads against a controlled skills catalog."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory

from claude_trace import observe

HERE = Path(__file__).resolve().parent
DEBUG = "clickhouse-debug"


def description(path):
    front = path.read_text().split("---", 2)
    if len(front) != 3 or front[0].strip():
        raise ValueError(f"Missing skill frontmatter in {path}")
    name = re.search(r"^name:[ \t]*([\w-]+)[ \t]*$", front[1], re.M)
    desc = re.search(r"^description:[ \t]*(.*)$", front[1], re.M)
    if not name or not desc:
        raise ValueError(f"Missing skill name or description in {path}")
    value = desc[1].strip()
    if value in (">", ">-", "|", "|-") or not value:
        lines = []
        for line in front[1][desc.end():].splitlines()[1:]:
            if line.strip() and not line[0].isspace():
                break
            lines.append(line.strip())
        value = " ".join(lines).strip()
    if not value:
        raise ValueError(f"Empty description in {path}")
    return name[1], value.strip("\"'")


def stage(root, sources):
    catalog = {}
    for source in sources:
        name, desc = description(source / "SKILL.md")
        if name in catalog:
            raise ValueError(f"Duplicate skill {name}")
        target = root / name
        # Only the entry point and the companion's packaged Markdown guides
        # are needed. Keep repo settings, eval answers and live configs outside.
        paths = [source / "SKILL.md"]
        for directory in ("references", "rules"):
            paths.extend(sorted((source / directory).rglob("*.md")))
        digest = hashlib.sha256()
        for path in paths:
            if not path.resolve().is_relative_to(source.resolve()):
                raise ValueError(f"External reference in {source}")
            rel = path.relative_to(source)
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
            digest.update(str(rel).encode() + b"\0" + dest.read_bytes() + b"\0")
        catalog[name] = {"description": desc, "sha256": digest.hexdigest()}
    return catalog


def checks(case, trace):
    events = trace["read_events"]
    primary = case["primary"]
    first = next((event["path"] for event in events if event["ok"]), None)
    result = {"primary": first == (f"{primary}/SKILL.md" if primary else None)}
    if primary is None:
        result["no_skill_read"] = trace["tool_calls"] == 0
    elif primary != DEBUG:
        result["debug_stayed_out"] = all(not read["path"].startswith(DEBUG + "/") for read in events)
    if "reference" in case:
        entry = f"{primary}/SKILL.md"
        ready = [r["result"] for r in events if r["path"] == entry and r["ok"]]
        target = f"{primary}/{case['reference']}"
        result["reference_after_entry"] = bool(ready) and any(
            r["path"] == target and r["ok"] and r["request"] > min(ready) for r in events)
    return result


def score(cases, trials, records):
    if not cases or trials < 1 or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Expected unique cases and a positive trial count")
    indexed = {(r["id"], r["trial"]): r for r in records}
    expected = {(case["id"], i + 1) for case in cases for i in range(trials)}
    if len(indexed) != len(records) or set(indexed) != expected:
        raise ValueError("Incomplete, duplicate or unexpected routing trials")
    scores = []
    reliable = 0
    for case in cases:
        rows = [checks(case, indexed[case["id"], i]) for i in range(1, trials + 1)]
        scores.extend(rows)
        passed = sum(all(row.values()) for row in rows)
        reliable += passed == trials
        print(f"{case['id']}: {passed}/{trials} trials passed")
    for key in sorted({key for row in scores for key in row}):
        values = [row[key] for row in scores if key in row]
        print(f"{key}: {sum(values)}/{len(values)}")
    print(f"cases passing every trial: {reliable}/{len(cases)}")
    return int(reliable != len(cases))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--debug-skill", type=Path, default=HERE.parent / "skills" / DEBUG)
    parser.add_argument("--companion", action="append", type=Path, default=[])
    parser.add_argument("--cases", type=Path, default=HERE / "routing-cases.json")
    parser.add_argument("--model")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--rescore", type=Path, help="Grade saved trials locally without calling a model")
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--trials", type=int, default=1)
    args = parser.parse_args()
    if args.rescore:
        records = [json.loads(line) for line in (args.rescore / "trials.jsonl").read_text().splitlines()]
        manifest = json.loads((args.rescore / "catalog.json").read_text())
        return score(manifest["cases"], manifest["trials"], records)
    cases = json.loads(args.cases.read_text())
    if not args.model:
        parser.error("--model is required for a new run")
    if not cases or len({c["id"] for c in cases}) != len(cases) or args.trials < 1 or args.jobs < 1:
        parser.error("Supply cases and positive trial and job counts")
    with TemporaryDirectory() as temp:
        cwd = Path(temp).resolve()
        catalog = stage(cwd, [args.debug_skill, *args.companion])
        missing = {c["primary"] for c in cases if c["primary"]} - catalog.keys()
        if missing:
            parser.error("Missing companion directories for " + ", ".join(sorted(missing)))
        for c in cases:
            if "reference" in c:
                primary = c["primary"]
                if primary is None:
                    parser.error(f"A no-skill case cannot expect a reference: {c['id']}")
                ref = (cwd / primary / c["reference"]).resolve()
                if not ref.is_relative_to(cwd / primary) or not ref.is_file():
                    parser.error(f"Unknown expected reference for {c['id']}")
        menu = "\n".join(f"{name}/SKILL.md — {meta['description']}" for name, meta in sorted(catalog.items()))
        skills = {name: cwd / name for name in catalog}
        args.out.mkdir(parents=True, exist_ok=False)
        manifest = {"model": args.model, "actor": os.environ.get("EVAL_EVENT_CMD") or "claude",
                    "skills": catalog, "cases": cases, "trials": args.trials}
        (args.out / "catalog.json").write_text(json.dumps(manifest, indent=2) + "\n")

        def trial(item):
            case, repeat = item
            prompt = (f"Available skills in the current directory:\n{menu}\n\n"
                      "Use Read to open any skill or reference that is useful, or answer directly. "
                      "Only file reads are available. Give a brief answer or next observation.\n\n"
                      f"Environment: {case['environment']}\nRequest: {case['prompt']}")
            _, trace = observe(prompt, cwd, skills, args.model)
            scores = checks(case, trace)
            print(f"{case['id']} trial {repeat}: {scores}", flush=True)
            return {"id": case["id"], "trial": repeat, "checks": scores, **trace}

        with ThreadPoolExecutor(max_workers=args.jobs) as pool, (args.out / "trials.jsonl").open("x") as out:
            results = []
            for row in pool.map(trial, [(case, i + 1) for i in range(args.trials) for case in cases]):
                out.write(json.dumps(row) + "\n")
                out.flush()
                results.append(row)
        return score(cases, args.trials, results)


if __name__ == "__main__":
    raise SystemExit(main())
