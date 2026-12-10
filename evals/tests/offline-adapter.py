#!/usr/bin/env python3
"""Deterministic transport fixture for the eval tests. It makes no diagnoses."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys


def emit(event):
    print(json.dumps(event))


def read_guide(path, number):
    content = Path(path).read_text()
    read_id = str(number)
    emit({"type": "assistant", "message": {"model": "offline-test-double", "content": [
        {"type": "tool_use", "name": "Read", "id": read_id, "input": {"file_path": path}}]}})
    emit({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": read_id, "content": content}]}})


prompt = sys.stdin.read()
if "===== RUBRIC =====" in prompt:
    # Exercise verdict parsing for both groups with a constant, explicitly labelled grade.
    outcome = re.search(r"^EXPECTED OUTCOME: (confirmed|unresolved)$", prompt, re.M)[1]
    print("Scripted transport test")
    for group in ("confirmed", "unresolved"):
        print(group.upper(), "PASS" if group == outcome else "N/A", sep=": ")
    print("OVERALL: PASS")
    sys.exit()

if prompt.startswith("Available skills"):
    # The synthetic unit request lists the precise reads to exercise.
    for i, path in enumerate(re.findall(r"TEST_READ (\S+)", prompt)):
        read_guide(path, i)
elif prompt.startswith("You are debugging a ClickHouse incident"):
    read_guide(re.search(r"^METHOD: use Read to open (.+?/SKILL\.md)\.", prompt, re.M)[1], 1)
    wrapper = Path(os.environ["EVAL_PROBE_SCRIPTS"]) / "chq.sh"
    query = re.search(r"^SELECT .+$", prompt, re.M)[0]
    subprocess.run([wrapper, query], stdout=subprocess.DEVNULL, check=True)
    miss = subprocess.run([wrapper, "SELECT 'intentional fixture miss'"], capture_output=True)
    if miss.returncode != 3:
        sys.exit("Expected a replay miss")
else:
    sys.exit("Unexpected test payload")

emit({"type": "result", "subtype": "success", "num_turns": 2, "duration_ms": 100,
      "modelUsage": {"offline-test-double": {}},
      "result": "Scripted transport test"})
