"""Summarize saved judge outputs (<scenario>.txt) separately by expected outcome."""
import re
import sys
from pathlib import Path


def verdict(report, group):
    results = report.read_text()
    values = re.findall(r"^" + group.upper() + r": (PASS|FAIL)\s*$", results, re.M)
    overall = re.findall(r"^OVERALL: (PASS|FAIL)\b", results, re.M)
    other = "UNRESOLVED" if group == "confirmed" else "CONFIRMED"
    if len(values) != 1 or values != overall or not re.search(r"^" + other + r": N/A\s*$", results, re.M):
        raise ValueError(f"Invalid or inconsistent verdict in {report}")
    return values[0]


def main(directory):
    counts = {group: [0, 0, 0] for group in ("confirmed", "unresolved")}
    for case in sorted((Path(__file__).parent / "scenarios").glob("*/meta.yaml")):
        group = re.search(r"^outcome: (confirmed|unresolved)$", case.read_text(), re.M)[1]
        counts[group][2] += 1
        report = directory / (case.parent.name + ".txt")
        if not report.exists():
            continue
        counts[group][1] += 1
        counts[group][0] += verdict(report, group) == "PASS"
    for group, (passed, graded, total) in counts.items():
        rate = f"{100 * passed / graded:.0f}%" if graded else "unmeasured"
        print(f"{group}: {passed}/{graded} graded passed ({rate}), {total - graded} ungraded")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not Path(sys.argv[1]).is_dir():
        raise SystemExit("usage: python3 evals/scorecard.py <judge-output-directory>")
    main(Path(sys.argv[1]))
