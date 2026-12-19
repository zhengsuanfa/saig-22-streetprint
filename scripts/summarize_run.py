#!/usr/bin/env python3
"""Summarise one `scripts/sp test` run directory into per-layer counts (used for evidence/test-report.md).

Usage: python3 scripts/summarize_run.py evidence/test-runs/<stamp> [console-log-of-sp-test]
Reads pytest.xml (junit) and e2e-results.json (Playwright JSON reporter). Prints a Markdown table.
"""
import json
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

LAYER = {"unit": "单元", "api": "API 契约与接口", "integration": "进程级集成", "independent": "独立验收", "blind": "盲测（未见主题）"}


def pytest_counts(xml: Path):
    out = defaultdict(lambda: {"total": 0, "pass": 0, "fail": 0, "skip": 0, "time": 0.0})
    for tc in ET.parse(xml).getroot().iter("testcase"):
        cls = tc.get("classname", "")
        layer = cls.split(".")[1] if cls.startswith("tests.") else cls.split(".")[0]
        c = out[layer]
        c["total"] += 1
        c["time"] += float(tc.get("time", 0))
        if tc.find("failure") is not None or tc.find("error") is not None:
            c["fail"] += 1
        elif tc.find("skipped") is not None:
            c["skip"] += 1
        else:
            c["pass"] += 1
    return out


def e2e_counts(js: Path):
    data = json.loads(js.read_text())
    c = {"total": 0, "pass": 0, "fail": 0, "skip": 0, "flaky": 0}

    def walk(suite):
        for s in suite.get("suites", []):
            walk(s)
        for spec in suite.get("specs", []):
            for t in spec.get("tests", []):
                c["total"] += 1
                st = t.get("status")
                if st == "expected":
                    c["pass"] += 1
                elif st == "skipped":
                    c["skip"] += 1
                elif st == "flaky":
                    c["flaky"] += 1
                    c["pass"] += 1
                else:
                    c["fail"] += 1
    for s in data.get("suites", []):
        walk(s)
    return c


def main(run: Path):
    rows = ["| 层 | 用例 | 通过 | 失败 | 跳过 | 阻塞 |", "| --- | --- | --- | --- | --- | --- |"]
    # verify.py prints a one-line summary and signals failure by exit code; sp test records it as static=<rc>
    log = Path(sys.argv[2]).read_text() if len(sys.argv) > 2 else ""
    ok = "static=0" in log if log else (run / "00-static.txt").read_text().startswith("#22:")
    rows.append(f"| 静态交接检查 `tests/verify.py` | 1 | {int(ok)} | {int(not ok)} | 0 | 0 |")
    if (run / "pytest.xml").exists():
        for k, c in sorted(pytest_counts(run / "pytest.xml").items()):
            rows.append(f"| {LAYER.get(k, k)} `backend/tests/{k}` | {c['total']} | {c['pass']} | {c['fail']} | {c['skip']} | 0 |")
    if (run / "e2e-results.json").exists():
        c = e2e_counts(run / "e2e-results.json")
        rows.append(f"| 浏览器端到端 `frontend/e2e` | {c['total']} | {c['pass']} | {c['fail']} | {c['skip']} | 0 |" + (f"（含 {c['flaky']} 个重试后通过）" if c["flaky"] else ""))
    print("\n".join(rows))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
