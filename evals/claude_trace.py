"""Observe successful file reads from a fresh Claude CLI session."""
import json
import os
from pathlib import Path
import subprocess
import sys


def summarize(events, cwd, skills):
    pending = {}
    read_events = []
    errors = calls = 0
    models = set()
    result = None
    step = 0
    for event in events:
        message = event.get("message", {})
        if event["type"] == "assistant" and message.get("model") not in (None, "<synthetic>"):
            models.add(message["model"])
        for block in message.get("content", []):
            step += 1
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                calls += 1
                if block["name"] == "Read":
                    path = (cwd / block["input"]["file_path"]).resolve()
                    for name, root in skills.items():
                        if path.is_relative_to(root):
                            pending[block["id"]] = {"path": f"{name}/{path.relative_to(root)}", "request": step}
                            break
            elif block.get("type") == "tool_result":
                read = pending.pop(block["tool_use_id"], None)
                if block.get("is_error"):
                    errors += 1
                if read:
                    read_events.append({**read, "result": step, "ok": not block.get("is_error", False)})
        if event["type"] == "result":
            result = event
    if not result or result.get("is_error") or result.get("subtype") != "success":
        raise RuntimeError("Agent returned no successful final result")
    if not models:
        models.update(result.get("modelUsage", {}))
    # Parallel reads can complete out of order. Primary selection follows requests.
    read_events.sort(key=lambda read: read["request"])
    reads = [read["path"] for read in read_events if read["ok"]]
    trace = {"reads": reads, "read_events": read_events, "tool_calls": calls, "tool_errors": errors, "models": sorted(models)}
    for key in ("num_turns", "duration_ms", "total_cost_usd", "usage"):
        if key in result:
            trace[key] = result[key]
    return result["result"], trace


def observe(prompt, cwd, skills, model, probes=None):
    cmd = ["claude", "-p", "--bare", "--disable-slash-commands", "--no-session-persistence",
           "--strict-mcp-config", "--permission-mode", "dontAsk", "--model", model,
           "--output-format", "stream-json", "--verbose"]
    if probes:
        allowed = "Read,Grep,Glob," + ",".join(
            f"Bash({probes}/{name}.sh *)" for name in ("chq", "promq", "route"))
        cmd += ["--tools", "Read,Grep,Glob,Bash", "--allowedTools", allowed]
        for root in skills.values():
            cmd += ["--add-dir", str(root)]
    else:
        cmd += ["--tools", "Read", "--allowedTools", "Read"]
    if os.environ.get("EVAL_EVENT_CMD"):
        # A local executable can supply the same JSONL tool events on stdout.
        cmd = [os.environ["EVAL_EVENT_CMD"]]
    proc = subprocess.run(cmd, input=prompt, text=True, capture_output=True, cwd=cwd, env={**os.environ, "EVAL_MODEL": model})
    if proc.returncode:
        # Surface operational errors without dumping the full agent event stream.
        diagnostic = proc.stderr.strip().splitlines()[-2:]
        for line in proc.stdout.splitlines()[-2:]:
            try:
                event = json.loads(line)
                if event.get("type") == "result":
                    diagnostic.append(str(event.get("result") or event.get("errors", ""))[:500])
            except (ValueError, AttributeError):
                diagnostic.append(line[:500])
        raise RuntimeError("Agent failed: " + " ".join(diagnostic))
    return summarize((json.loads(line) for line in proc.stdout.splitlines() if line.strip()), cwd, skills)


if __name__ == "__main__":
    skill = Path(os.environ["EVAL_SKILL_DIR"]).resolve()
    report, trace = observe(sys.stdin.read(), Path.cwd(), {"clickhouse-debug": skill},
                            os.environ["EVAL_MODEL"], Path(os.environ["EVAL_PROBE_SCRIPTS"]))
    attempts = Path(os.environ["CH_REPLAY_EVENTS"]).read_text().splitlines()
    trace["probe_attempts"] = [line.split("\t") for line in attempts]
    Path(os.environ["EVAL_TRACE"]).write_text(json.dumps(trace, indent=2) + "\n")
    if "clickhouse-debug/SKILL.md" not in trace["reads"]:
        raise SystemExit("Forced-quality run did not record a successful Read of SKILL.md")
    print(report)
