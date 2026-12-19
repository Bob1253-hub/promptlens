import json
import tempfile
import unittest
from pathlib import Path

from promptlens.loader import SuiteValidationError, load_suite


ROOT = Path(__file__).resolve().parents[1]


class LoaderTests(unittest.TestCase):
    def test_bundled_suite_is_valid(self):
        suite = load_suite(ROOT / "examples" / "support_suite.json")
        self.assertEqual(suite.id, "aurora-support-v1")
        self.assertEqual(len(suite.cases), 8)
        self.assertEqual(sum(case.weight for case in suite.cases), 9.0)

    def _load_mutated(self, mutate):
        raw = json.loads((ROOT / "examples" / "support_suite.json").read_text())
        mutate(raw)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "suite.json"
            path.write_text(json.dumps(raw))
            return load_suite(path)

    def test_duplicate_ids_rejected(self):
        def mutate(raw):
            raw["tests"][1]["id"] = raw["tests"][0]["id"]

        with self.assertRaisesRegex(SuiteValidationError, "Duplicate test id"):
            self._load_mutated(mutate)

    def test_unknown_rule_rejected(self):
        def mutate(raw):
            raw["tests"][0]["rules"]["magic_semantic_test"] = True

        with self.assertRaisesRegex(SuiteValidationError, "unknown rule"):
            self._load_mutated(mutate)

    def test_invalid_regex_rejected(self):
        def mutate(raw):
            raw["tests"][0]["rules"]["regex"] = ["("]

        with self.assertRaisesRegex(SuiteValidationError, "not a valid regular expression"):
            self._load_mutated(mutate)

    def test_nonpositive_weight_rejected(self):
        def mutate(raw):
            raw["tests"][0]["weight"] = 0

        with self.assertRaisesRegex(SuiteValidationError, "positive number"):
            self._load_mutated(mutate)

    def test_empty_rule_set_rejected(self):
        def mutate(raw):
            raw["tests"][0]["rules"] = {}

        with self.assertRaisesRegex(SuiteValidationError, "non-empty object"):
            self._load_mutated(mutate)

    def test_missing_array_required_field_reported(self):
        def mutate(raw):
            raw["tests"][0].pop("rules")

        with self.assertRaisesRegex(SuiteValidationError, "missing rules"):
            self._load_mutated(mutate)

    def test_missing_file_is_clear(self):
        with self.assertRaisesRegex(SuiteValidationError, "Suite file not found"):
            load_suite("/definitely/not/here/suite.json")


if __name__ == "__main__":
    unittest.main()

