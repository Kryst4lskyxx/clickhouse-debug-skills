"""Give the judge the cited lines from the exact scenario release."""
import os
import re
import subprocess
import sys
from pathlib import Path

scenario, transcript = map(Path, sys.argv[1:])
source = os.environ.get("CH_SRC")
meta = scenario / "meta.yaml"
version = re.search(r'^version: "?([0-9A-Za-z.-]+)"?$', meta.read_text(), re.M) if meta.exists() else None
if not source or not version:
    print("Source unverified: release or CH_SRC unavailable.")
    sys.exit(0)


def git(*args):
    result = subprocess.run(["git", "-C", source, *args], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else ""


ref = "refs/tags/v" + version[1].removeprefix("v")
commit = git("rev-parse", "--verify", ref + "^{commit}").strip()
if not commit or commit != git("rev-parse", "--verify", "HEAD").strip():
    print("Source unverified: checkout does not match " + ref)
    sys.exit(0)

print("Matched release", ref, commit)
pattern = r"\b((?:src|base|programs)/[\w./-]+\.(?:cpp|h|hpp|cc|cxx|inc))(?::(?:L)?|#L)([0-9]{1,7})"
citations = dict.fromkeys(re.findall(pattern, transcript.read_text()))
for path, raw_line in list(citations)[:20]:
    if ".." in Path(path).parts:
        continue
    lines = git("show", commit + ":" + path).splitlines()
    line = int(raw_line)
    if 1 <= line <= len(lines):
        print(f"\n{path}:{line}")
        for i in range(max(0, line - 4), min(len(lines), line + 3)):
            print(f"{i + 1} {lines[i][:350]}")
    else:
        print(f"Unverified citation {path}:{line}")
