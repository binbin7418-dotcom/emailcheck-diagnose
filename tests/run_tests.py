#!/usr/bin/env python3
"""Regression runner for EmailCheck Diagnose.

Runs scripts/check.py twice over tests/samples.txt, asserts:
  * exit code 0 and no traceback on either run
  * the two runs agree (MX "unknown" degradation is the only tolerated
    difference, per the skill's acceptance rules)
  * at least 25 addresses were checked
Archives both runs under tests/ as the regression baseline.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check.py"
SAMPLES = ROOT / "tests" / "samples.txt"
TESTS = ROOT / "tests"


def run(tag):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--file", str(SAMPLES),
         "--report", str(TESTS / ("report-%s.json" % tag))],
        capture_output=True, text=True, timeout=300,
    )
    (TESTS / ("output-%s.jsonl" % tag)).write_text(proc.stdout, encoding="utf-8")
    (TESTS / ("output-%s-summary.txt" % tag)).write_text(proc.stderr, encoding="utf-8")
    assert proc.returncode == 0, "run %s exited %d" % (tag, proc.returncode)
    assert "Traceback" not in proc.stderr, "run %s crashed" % tag
    return [json.loads(line) for line in proc.stdout.splitlines() if line.strip()]


def comparable(r):
    r = dict(r)
    if r["mx"]["status"] == "unknown":
        r["mx"] = {"status": "unknown-or-any", "records": []}
        r["status"] = "unknown-tolerant"
        r["issues"] = [i for i in r["issues"] if i != "mx_unknown_network"]
    r.pop("deep", None)
    return r


def main():
    run1 = run("run1")
    run2 = run("run2")
    assert len(run1) >= 25, "only %d samples checked" % len(run1)
    assert len(run1) == len(run2)
    diffs = [a["email"] for a, b in zip(run1, run2)
             if comparable(a) != comparable(b)]
    assert not diffs, "runs disagree on: %s" % diffs
    print("PASS: %d samples, two runs consistent, exit code 0" % len(run1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
