#!/usr/bin/env python3
"""Join the per-environment test reports and fail if a test did not really run (D-131).

    python3 tests/check_every_test_ran.py report-pipeline.xml report-engine.xml report-paid-access.xml

A skip is only acceptable when another environment ran the same test. This exits 1 when a test
failed anywhere, when a test passed nowhere, or when a tests/test_*.py file contributed no test
(the two ways a suite can look green while checking nothing). Prints a Markdown summary, misses
first.
"""
from __future__ import annotations

import pathlib
import sys
import xml.etree.ElementTree as ET

TESTS = pathlib.Path(__file__).resolve().parent


def read(paths) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, int]]]:
    """{test id: {report: outcome}} and per-report totals. A module-level skip has no test id."""
    seen, totals = {}, {}
    for p in map(pathlib.Path, paths):
        n = totals[p.stem] = {"passed": 0, "failed": 0, "skipped": 0}
        for c in ET.parse(p).getroot().iter("testcase"):
            out = ("failed" if c.find("failure") is not None or c.find("error") is not None
                   else "skipped" if c.find("skipped") is not None else "passed")
            n[out] += 1
            if out == "skipped" and not c.get("classname"):
                continue   # a whole file skipped here; its tests must show up in another report
            seen.setdefault(f"{c.get('classname')}::{c.get('name')}", {})[p.stem] = out
    return seen, totals


def problems(seen, files) -> list[str]:
    bad = [f"failed: {t} ({', '.join(r for r, o in by.items() if o == 'failed')})"
           for t, by in sorted(seen.items()) if "failed" in by.values()]
    bad += [f"passed in no environment: {t}" for t, by in sorted(seen.items())
            if "passed" not in by.values() and "failed" not in by.values()]
    ran = {t.split("::")[0].split(".")[1] for t, by in seen.items()
           if "passed" in by.values() and t.startswith("tests.")}
    bad += [f"no test ran from: tests/{f}.py" for f in sorted(set(files) - ran)]
    return bad


def main(paths) -> int:
    seen, totals = read(paths)
    files = [f.stem for f in TESTS.glob("test_*.py")]
    bad = problems(seen, files)
    print(f"## Tests: {'PROBLEMS' if bad else 'every test ran and passed'}\n")
    for b in bad:
        print(f"- {b}")
    print(f"\n{len(seen)} distinct tests in {len(files)} files.\n")
    print("| Report | Passed | Failed | Skipped here |\n|---|---|---|---|")
    for r, n in totals.items():
        print(f"| {r} | {n['passed']} | {n['failed']} | {n['skipped']} |")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
