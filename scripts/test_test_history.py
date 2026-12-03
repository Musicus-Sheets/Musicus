#!/usr/bin/env python3
"""Tests of scripts/test-history.py (a-test-history). Standard library only; run directly or through
`cargo test` (crates/musicus-server/tests/ci_tools.rs)."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("test_history", HERE / "test-history.py")
th = importlib.util.module_from_spec(spec)
spec.loader.exec_module(th)


def report(tests: dict[str, str], hit: int = 70, goals: dict | None = None) -> dict:
    counts = {s: sum(1 for v in tests.values() if v == s) for s in ("failed", "flaky", "passed", "skipped")}
    rep = {"format": 1, "counts": counts, "tests": tests,
           "coverage": {"lines": 100, "hit": hit, "groups": {"musicus-api": {"lines": 100, "hit": hit}}},
           "requirements": {"total": 4, "tested": 3, "passing": 3}}
    if goals is not None:
        rep["requirements"]["goals"] = goals
    return rep


def run(i: int, conclusion: str = "success", title: str = "") -> dict:
    return {"databaseId": 100 + i, "number": i, "headSha": f"{i:07d}abc", "conclusion": conclusion,
            "createdAt": f"2026-12-{i + 1:02d}T10:00:00Z", "url": f"https://example.invalid/run/{i}",
            "displayTitle": title or f"Merge pull request #{i} from x/y"}


GOALS = {"G-001": {"title": "Library <&>", "status": "accepted", "passing": 3, "failing": 0, "not in this run": 1, "untested": 1},
         "G-007": {"title": "Offline", "status": "proposed", "passing": 0, "failing": 0, "not in this run": 0, "untested": 0}}


class History(unittest.TestCase):
    def setUp(self) -> None:
        self.d = Path(tempfile.mkdtemp())

    def write(self, runs: list[dict], reports: dict[int, dict]) -> None:
        (self.d / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
        for rid, rep in reports.items():
            (self.d / "reports" / str(rid)).mkdir(parents=True)
            (self.d / "reports" / str(rid) / "report.json").write_text(json.dumps(rep), encoding="utf-8")

    def generate(self, limit: int = 15) -> str:
        args = ["--runs", str(self.d / "runs.json"), "--reports", str(self.d / "reports"), "--limit", str(limit),
                "--image-base", "https://img.invalid/42/", "--out", str(self.d / "out")]
        self.assertEqual(th.main(args), 0)
        return (self.d / "out" / "issue.md").read_text(encoding="utf-8")

    def test_pr_numbers(self) -> None:
        self.assertEqual(th.pr_of("Merge pull request #33 from Musicus-Sheets/ci/test-reports"), "#33")
        self.assertEqual(th.pr_of("Tests: one report (#12)"), "#12")
        self.assertEqual(th.pr_of("Point submodules to merged docs"), "")

    def test_long_test_names_keep_their_suite(self) -> None:
        name = "musicus-server::import::tests::score_input_trims_the_archive_number"
        short = th.shorten(name, 45)
        self.assertEqual(len(short), 45)
        self.assertTrue(short.startswith("musicus-server::…"))
        self.assertTrue(short.endswith("archive_number"))
        self.assertEqual(th.shorten("s::a", 45), "s::a")

    def test_results_of_runs(self) -> None:
        def res(conclusion: str, rep: dict | None) -> str:
            return th.result({"conclusion": conclusion, "report": rep})[1]
        self.assertEqual(res("success", report({"a": "passed"})), "✓")
        self.assertEqual(res("failure", report({"a": "failed", "b": "failed"})), "✗ 2")
        self.assertEqual(res("failure", report({"a": "flaky"})), "! 1")
        self.assertEqual(res("failure", report({"a": "passed"})), "✗")  # results missing, doctests
        self.assertEqual(res("cancelled", None), "–")
        self.assertEqual(res("failure", None), "✗")
        self.assertEqual(res("success", None), "?")
        self.assertEqual(res("", report({"a": "passed"})), "✓")  # the current run: conclusion not known yet

    def test_window_order_and_charts(self) -> None:
        runs = [run(i) for i in range(1, 19)]
        runs[14]["conclusion"] = "cancelled"
        runs[15]["conclusion"] = "failure"
        runs.append(dict(run(19), conclusion="skipped"))
        reports = {r["databaseId"]: report({"s::a": "passed", "s::b": "passed"}, hit=60 + i, goals=GOALS)
                   for i, r in enumerate(runs) if r["conclusion"] in ("success",)}
        reports[runs[15]["databaseId"]] = report({"s::a": "failed", "s::b": "passed"}, goals=GOALS)
        reports[runs[17]["databaseId"]] = report({"s::a": "passed", "s::b": "flaky", "s::c": "passed"}, hit=80, goals=GOALS)
        self.write(list(reversed(runs)), reports)
        text = self.generate()
        out = self.d / "out"
        self.assertEqual(sorted(p.name for p in out.iterdir()),
                         ["coverage.svg", "crates.svg", "goals.svg", "issue.md", "runs.svg", "tiles.svg", "unstable.svg"])
        for svg in out.glob("*.svg"):
            ET.parse(svg)  # well-formed XML (escaped titles)
        self.assertTrue(text.startswith(th.MARKER))
        self.assertIn("## Tests on main: last 15 runs", text)
        self.assertIn("![Tests that were not always green, one square per run](https://img.invalid/42/unstable.svg)", text)
        table = text[text.index("<details>"):]
        # Newest first; the skipped run and the three oldest are left out.
        self.assertLess(table.index("`0000018`"), table.index("`0000004`"))
        self.assertNotIn("`0000003`", table)
        self.assertNotIn("`0000019`", table)
        self.assertIn("| ⏹ | `0000015` | #15 | – |", table)
        self.assertIn("| ❌ | `0000016` | #16 | 2 | 1 | 0 |", table)
        unstable = (out / "unstable.svg").read_text(encoding="utf-8")
        self.assertIn("Not always green (2 tests)", unstable)
        goals = (out / "goals.svg").read_text(encoding="utf-8")
        self.assertIn("Library &lt;&amp;&gt;", goals)
        self.assertIn("no implemented requirements yet (goal proposed)", goals)
        self.assertIn(">4 of 5<", goals)  # passing + tested outside this report
        tiles = (out / "tiles.svg").read_text(encoding="utf-8")
        self.assertIn("! flaky", tiles)
        self.assertIn("Green streak", tiles)

    def test_all_green_and_old_reports_without_goals(self) -> None:
        runs = [run(1), run(2)]
        old = report({"s::a": "passed"})
        self.write(runs, {101: old, 102: report({"s::a": "passed"}, goals=GOALS)})
        text = self.generate()
        self.assertIn("Every test passed in every run of these 2.", text)
        self.assertFalse((self.d / "out" / "unstable.svg").exists())
        self.assertNotIn("tick =", (self.d / "out" / "goals.svg").read_text(encoding="utf-8"))

    def test_history_outlives_the_artifacts(self) -> None:
        # First run: reports from artifacts; the window is saved (branch test-history).
        self.write([run(1), run(2)], {101: report({"s::a": "passed"}, hit=60), 102: report({"s::a": "failed"})})
        store = self.d / "store"
        self.assertEqual(th.main(["--runs", str(self.d / "runs.json"), "--reports", str(self.d / "reports"),
                                  "--out", str(self.d / "o1"), "--save", str(store), "--limit", "2"]), 0)
        # Months later every artifact has expired and `gh run list` no longer lists the old runs:
        # only the new run is fresh; the old ones come from the store. The oldest leaves the window.
        fresh = self.d / "fresh"
        (fresh / "reports" / "103").mkdir(parents=True)
        (fresh / "reports" / "103" / "report.json").write_text(json.dumps(report({"s::a": "passed"}, hit=80)), encoding="utf-8")
        (fresh / "runs.json").write_text(json.dumps([dict(run(3), conclusion="")]), encoding="utf-8")
        next_store = self.d / "store2"
        self.assertEqual(th.main(["--runs", str(store / "runs.json"), "--runs", str(fresh / "runs.json"),
                                  "--reports", str(store / "reports"), "--reports", str(fresh / "reports"),
                                  "--out", str(self.d / "o2"), "--save", str(next_store), "--limit", "2"]), 0)
        text = (self.d / "o2" / "issue.md").read_text(encoding="utf-8")
        self.assertIn("| ❌ | `0000002` | #2 | 1 | 1 |", text)  # report from the store, no artifact
        self.assertNotIn("`0000001`", text)
        self.assertEqual([r["databaseId"] for r in json.loads((next_store / "runs.json").read_text(encoding="utf-8"))], [102, 103])
        self.assertEqual(sorted(p.name for p in (next_store / "reports").iterdir()), ["102", "103"])
        self.assertNotIn("report", json.loads((next_store / "runs.json").read_text(encoding="utf-8"))[0])

    def test_coverage_not_compared_across_report_formats(self) -> None:
        # Format 1 measured the unit tests only, format 2 unit and browser tests together.
        runs = [run(i) for i in range(1, 5)]
        reps = {101: report({"s::a": "passed"}, hit=50), 102: report({"s::a": "passed"}, hit=51),
                103: dict(report({"s::a": "passed"}, hit=60), format=2), 104: dict(report({"s::a": "passed"}, hit=62), format=2)}
        self.write(runs, reps)
        self.generate()
        out = self.d / "out"
        coverage = (out / "coverage.svg").read_text(encoding="utf-8")
        self.assertIn(">new</text>", coverage)  # run 3: measured differently, no +9.0 bar
        self.assertNotIn("+9.0", coverage)
        self.assertIn("+2.0", coverage)
        self.assertIn("+2.0 pp in 2 runs", (out / "tiles.svg").read_text(encoding="utf-8"))
        crates = (out / "crates.svg").read_text(encoding="utf-8")
        self.assertIn("tick = 2 runs ago", crates)
        self.assertIn("+2.0 pp", crates)

    def test_no_report_at_all(self) -> None:
        self.write([run(1, "cancelled")], {})
        args = ["--runs", str(self.d / "runs.json"), "--reports", str(self.d / "reports"), "--out", str(self.d / "out")]
        self.assertEqual(th.main(args), 1)


if __name__ == "__main__":
    unittest.main()
