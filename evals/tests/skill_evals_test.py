"""Offline tests for observed routing and paired scoring."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

EVALS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EVALS))
import compare
import routing
from claude_trace import summarize

DEBUG = EVALS.parent / "skills" / routing.DEBUG
ADAPTER = Path(__file__).with_name("offline-adapter.py").resolve()
ENTRY = "clickhouse-debug/SKILL.md"
REFERENCE = "references/incident-branches.md"
REFERENCE_PATH = "clickhouse-debug/" + REFERENCE
CASE = {"id": "debug", "primary": routing.DEBUG, "reference": REFERENCE}
FINAL = {"type": "result", "subtype": "success", "result": ENTRY}


def request(path, ident):
    return {"type": "tool_use", "id": ident, "name": "Read", "input": {"file_path": path}}


def reply(ident, failed=False):
    return {"type": "tool_result", "tool_use_id": ident, "is_error": failed}


def trace(*blocks):
    events = []
    for block in blocks:
        role = "assistant" if block["type"] == "tool_use" else "user"
        events.append({"type": role, "message": {"content": [block]}})
    cwd = Path.cwd()
    return summarize([*events, FINAL], cwd, {routing.DEBUG: cwd / routing.DEBUG, "other": cwd / "other"})[1]


def run(script, *args, env=None, check=True):
    return subprocess.run([sys.executable, EVALS / script, *args], capture_output=True,
                          env=env, text=True, check=check)


class EvaluationTests(unittest.TestCase):
    def test_selection_and_reference_need_observed_reads(self):
        entry, ref = request(ENTRY, "a"), request(REFERENCE_PATH, "b")
        self.assertTrue(all(routing.checks(CASE, trace(entry, reply("a"), ref, reply("b"))).values()))
        self.assertFalse(any(routing.checks(CASE, trace()).values()))  # Final text mentions the skill.
        parallel = trace(entry, ref, reply("b"), reply("a"))
        self.assertEqual(routing.checks(CASE, parallel), {"primary": True, "reference_after_entry": False})
        failed = trace(entry, reply("a"), ref, reply("b", True))
        self.assertFalse(routing.checks(CASE, failed)["reference_after_entry"])
        self.assertEqual(failed["tool_errors"], 1)
        case = {"primary": "other"}
        wrong = trace(request("other/SKILL.md", "a"), reply("a"), entry, reply("a", True))
        self.assertEqual(routing.checks(case, wrong), {"primary": True, "debug_stayed_out": False})
        self.assertFalse(routing.checks({"primary": None}, wrong)["no_skill_read"])
        self.assertTrue(all(routing.checks({"primary": None}, trace()).values()))

    def test_incomplete_experiments(self):
        row = {"id": "debug", "trial": 1, **trace()}
        for records in ([], [row, row]):
            with self.assertRaisesRegex(ValueError, "routing trials"):
                routing.score([CASE], 1, records)
        with self.assertRaisesRegex(RuntimeError, "final result"):
            summarize([], Path.cwd(), {})

    def test_routing_cli_and_offline_rescore(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root / "results"
            cases = root / "test-cases.json"
            cases.write_text(json.dumps([
                {**CASE, "environment": "test", "prompt": f"TEST_READ {ENTRY} TEST_READ {REFERENCE_PATH}"},
                {"id": "none", "environment": "test", "prompt": "Answer directly", "primary": None}]))
            env = {**os.environ, "EVAL_EVENT_CMD": str(ADAPTER)}
            run("routing.py", "--cases", cases, "--out", out, "--model", "offline-test-double",
                "--trials", "2", "--jobs", "2", env=env)
            self.assertIn("cases passing every trial: 2/2", run("routing.py", "--rescore", out).stdout)
            rows = (out / "trials.jsonl").read_text().splitlines()
            # Regrade actual observations, even if a stale computed check says FAIL.
            row = json.loads(rows[0])
            row["checks"] = {"primary": False}
            rows[0] = json.dumps(row)
            (out / "trials.jsonl").write_text("\n".join(rows))
            self.assertEqual(run("routing.py", "--rescore", out).returncode, 0)
            (out / "trials.jsonl").write_text("\n".join(rows[1:]))
            self.assertNotEqual(run("routing.py", "--rescore", out, check=False).returncode, 0)

    def test_paired_cli_and_offline_rescore(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            (source / "src/Common").mkdir(parents=True)
            (source / "src/Storages/MergeTree").mkdir(parents=True)
            (source / "src/Common/ErrorCodes.cpp").touch()
            for args in (["init", "-q"], ["add", "src"], ["-c", "user.email=test@example.org", "-c",
                         "user.name=Test", "-c", "commit.gpgsign=false", "commit", "-qm", "fixture"],
                         ["tag", "v25.8.11.66-lts"]):
                subprocess.run(["git", "-C", source, *args], check=True)
            out = root / "pairs"
            env = {**os.environ, "CH_SRC": str(source), "EVAL_EVENT_CMD": str(ADAPTER),
                   "EVAL_JUDGE_CMD": str(ADAPTER)}
            # Choosing a local actor also applies to the ordinary single-replay entry point.
            single = root / "single.txt"
            direct = {**env, "EVAL_MODEL": "offline-test-double"}
            direct.pop("EVAL_TRACE", None)
            subprocess.run([EVALS / "run.sh", EVALS / "scenarios/memory-query-limit", single],
                           env=direct, capture_output=True, check=True)
            self.assertIn("Scripted transport test", single.read_text())
            run("compare.py", "--baseline", DEBUG, "--out", out, "--model", "offline-test-double",
                "--case", "memory-query-limit", "--case", "memory-missing-history", env=env)
            initial = run("compare.py", "--rescore", out).stdout
            self.assertIn("2 jointly passing pairs: 2/4 probe misses", initial)
            for case, arm, outcome in (("memory-query-limit", "baseline", "confirmed"),
                                        ("memory-missing-history", "candidate", "unresolved")):
                trial = out / case / "1" / arm
                report = (trial / "report.txt").read_text()
                attempts = json.loads((trial / "trace.json").read_text())["probe_attempts"]
                self.assertEqual([p[2] for p in attempts], ["hit", "miss"])
                self.assertIn(attempts[0][1], report)
                self.assertNotIn(attempts[1][1], report)
                verdict = trial / "verdict.txt"
                verdict.write_text(verdict.read_text().replace("PASS", "FAIL"))
            summary = run("compare.py", "--rescore", out).stdout
            self.assertIn("confirmed: baseline 0/1, candidate 1/1, wins 1, losses 0", summary)
            self.assertIn("unresolved: baseline 1/1, candidate 0/1, wins 0, losses 1", summary)
            self.assertNotIn("jointly passing pairs", summary)
            path = trial / "trace.json"
            data = json.loads(path.read_text())
            path.write_text(json.dumps({**data, "models": ["changed-model"]}))
            with self.assertRaisesRegex(ValueError, "Agent model differed"):
                compare.score(out)
            path.write_text(json.dumps({**data, "reads": []}))
            with self.assertRaisesRegex(ValueError, "Missing forced entry read"):
                compare.score(out)
            path.unlink()
            self.assertNotEqual(run("compare.py", "--rescore", out, check=False).returncode, 0)


if __name__ == "__main__":
    unittest.main()
