import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CLITests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "promptlens", *args],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_validate_command(self):
        result = self.run_cli("validate", "examples/support_suite.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Valid suite", result.stdout)
        self.assertIn("8 test case", result.stdout)

    def test_replay_run_writes_html_and_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            html_path = Path(tmp) / "nested" / "report.html"
            json_path = Path(tmp) / "report.json"
            result = self.run_cli(
                "run",
                "examples/support_suite.json",
                "--provider",
                "replay",
                "--fixture",
                "examples/good_responses.json",
                "--report",
                str(html_path),
                "--json-out",
                str(json_path),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("100.0%", result.stdout)
            self.assertTrue(html_path.is_file())
            self.assertIn("Weighted pass rate", html_path.read_text())
            data = json.loads(json_path.read_text())
            self.assertEqual(data["summary"]["passed"], 8)

    def test_quality_gate_exits_one_on_regression(self):
        with tempfile.TemporaryDirectory() as tmp:
            baseline = Path(tmp) / "baseline.json"
            self.assertEqual(
                self.run_cli(
                    "run",
                    "examples/support_suite.json",
                    "--fixture",
                    "examples/good_responses.json",
                    "--json-out",
                    str(baseline),
                ).returncode,
                0,
            )
            result = self.run_cli(
                "run",
                "examples/support_suite.json",
                "--fixture",
                "examples/regressed_responses.json",
                "--baseline",
                str(baseline),
                "--fail-under",
                "0.9",
            )
        self.assertEqual(result.returncode, 1)
        self.assertIn("Quality gate failed", result.stderr)
        self.assertIn("-22.2 percentage points", result.stdout)

    def test_missing_openai_key_is_reported(self):
        result = subprocess.run(
            [sys.executable, "-m", "promptlens", "run", "examples/support_suite.json", "--provider", "openai", "--model", "demo"],
            cwd=ROOT,
            env={"PATH": "/usr/bin:/bin"},
            capture_output=True,
            text=True,
            timeout=20,
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("Set PROMPTLENS_API_KEY or OPENAI_API_KEY", result.stderr)


if __name__ == "__main__":
    unittest.main()
