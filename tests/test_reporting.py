import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from promptlens.evaluator import Runner
from promptlens.loader import load_suite
from promptlens.providers import ReplayProvider
from promptlens.reporting import (
    baseline_from_report,
    render_console,
    render_html,
    summary_to_dict,
)


ROOT = Path(__file__).resolve().parents[1]


class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.suite = load_suite(ROOT / "examples" / "support_suite.json")
        self.good = Runner(
            ReplayProvider(ROOT / "examples" / "good_responses.json")
        ).run(self.suite)
        self.candidate = Runner(
            ReplayProvider(ROOT / "examples" / "regressed_responses.json")
        ).run(self.suite)

    def test_json_summary_counts_and_structure(self):
        data = summary_to_dict(
            self.candidate,
            {
                "weighted_pass_rate": 1.0,
                "passed": 8,
                "total": 8,
                "generated_at": self.good.generated_at,
            },
        )
        summary = data["summary"]
        self.assertEqual((summary["total"], summary["passed"], summary["failed"]), (8, 6, 2))
        self.assertEqual(summary["weighted_pass_rate"], 7 / 9)
        self.assertAlmostEqual(summary["baseline"]["delta"], 7 / 9 - 1)
        failed = [case["id"] for case in data["cases"] if not case["passed"]]
        self.assertEqual(failed, ["monthly-refund-window", "structured-refund-handoff"])

    def test_html_report_is_self_contained_and_contains_results(self):
        text = render_html(
            self.candidate,
            {"weighted_pass_rate": 1.0, "passed": 8, "total": 8, "generated_at": "now"},
        )
        self.assertTrue(text.startswith("<!doctype html>"))
        self.assertIn("Aurora Cloud billing support assistant", text)
        self.assertIn("77.8%", text)
        self.assertIn("-22.2 pp", text)
        self.assertIn("monthly-refund-window", text)
        self.assertIn("Missing required phrase(s)", text)
        self.assertNotIn("https://fonts.", text)

    def test_html_escapes_model_output(self):
        suite = replace(self.suite, name='<script>alert("x")</script>')
        run = replace(self.good, suite=suite)
        text = render_html(run)
        self.assertIn("&lt;script&gt;alert", text)
        self.assertNotIn('<script>alert("x")</script>', text)

    def test_console_lists_failing_assertions_and_delta(self):
        text = render_console(
            self.candidate,
            {"weighted_pass_rate": 1.0, "passed": 8, "total": 8},
        )
        self.assertIn("[FAIL] monthly-refund-window", text)
        self.assertIn("Missing required phrase(s)", text)
        self.assertIn("-22.2 percentage points", text)

    def test_baseline_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.json"
            path.write_text(json.dumps(summary_to_dict(self.good)))
            baseline = baseline_from_report(path)
        self.assertEqual(baseline["weighted_pass_rate"], 1.0)
        self.assertEqual(baseline["passed"], 8)


if __name__ == "__main__":
    unittest.main()

