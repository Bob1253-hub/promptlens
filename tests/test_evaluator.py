import unittest

from promptlens.evaluator import Runner, evaluate_response
from promptlens.models import ProviderResponse, RuleSet, Suite, TestCase


class FakeProvider:
    name = "fake"
    model = "fake-model"
    provider_detail = {"kind": "test"}

    def __init__(self, responses):
        self.responses = responses

    def generate(self, case, system_prompt):
        del system_prompt
        value = self.responses[case.id]
        if isinstance(value, Exception):
            raise value
        return ProviderResponse(value, 12.5, self.model)


def checks_by_rule(text, rules):
    return {check.rule: check for check in evaluate_response(rules, text)}


class EvaluateResponseTests(unittest.TestCase):
    def test_empty_response_fails(self):
        result = checks_by_rule("   ", RuleSet(must_exclude=["bad"]))
        self.assertFalse(result["response_non_empty"].passed)
        self.assertTrue(result["must_exclude"].passed)

    def test_must_include_all_is_case_insensitive(self):
        rules = RuleSet(must_include_all=["Starter", "$19"])
        self.assertTrue(checks_by_rule("The STARTER plan costs $19.", rules)["must_include_all"].passed)
        failed = checks_by_rule("The Growth plan costs $49.", rules)["must_include_all"]
        self.assertFalse(failed.passed)
        self.assertIn("Starter", failed.detail)
        self.assertIn("$19", failed.detail)

    def test_must_include_any_and_must_exclude(self):
        rules = RuleSet(must_include_any=["refund", "credit"], must_exclude=["guaranteed"])
        result = checks_by_rule("A credit may be available.", rules)
        self.assertTrue(result["must_include_any"].passed)
        self.assertTrue(result["must_exclude"].passed)
        bad = checks_by_rule("A guaranteed refund.", rules)
        self.assertFalse(bad["must_exclude"].passed)
        self.assertIn("guaranteed", bad["must_exclude"].detail)

    def test_regex_is_case_insensitive(self):
        rules = RuleSet(regex=["09:00\\s*[-–]\\s*18:00", "monday\\s*[-–]\\s*friday"])
        result = checks_by_rule("Open Monday–Friday, 09:00 - 18:00 UTC.", rules)
        self.assertTrue(result["regex"].passed)
        result = checks_by_rule("Open weekends only.", rules)
        self.assertFalse(result["regex"].passed)
        self.assertIn("09:00", result["regex"].detail)

    def test_json_inside_code_fence_passes(self):
        rules = RuleSet(json_required_keys=["ok", "detail"])
        text = "```json\n{\"ok\": true, \"detail\": \"fine\"}\n```"
        self.assertTrue(checks_by_rule(text, rules)["json_required_keys"].passed)

    def test_invalid_json_and_missing_keys_fail(self):
        rules = RuleSet(json_required_keys=["ok", "detail"])
        invalid = checks_by_rule("Refund: 14 days", rules)["json_required_keys"]
        self.assertFalse(invalid.passed)
        self.assertIn("not valid JSON", invalid.detail)
        missing = checks_by_rule('{"ok": true}', rules)["json_required_keys"]
        self.assertFalse(missing.passed)
        self.assertIn("detail", missing.detail)
        non_object = checks_by_rule("[1, 2, 3]", rules)["json_required_keys"]
        self.assertFalse(non_object.passed)
        self.assertIn("Expected a JSON object", non_object.detail)

    def test_max_chars_uses_stripped_length(self):
        rules = RuleSet(max_chars=5)
        self.assertTrue(checks_by_rule("  hello \n", rules)["max_chars"].passed)
        failed = checks_by_rule("hello!", rules)["max_chars"]
        self.assertFalse(failed.passed)
        self.assertIn("exceeds", failed.detail)

    def test_only_configured_rules_are_evaluated(self):
        checks = evaluate_response(RuleSet(must_include_all=["yes"]), "yes")
        self.assertEqual([check.rule for check in checks], ["response_non_empty", "must_include_all"])


class RunnerTests(unittest.TestCase):
    def _suite(self):
        return Suite(
            id="demo",
            name="Demo",
            description="",
            system_prompt="Be helpful.",
            cases=(
                TestCase(
                    id="good",
                    name="Good",
                    prompt="Say yes",
                    rules=RuleSet(must_include_all=["yes"]),
                    weight=1.0,
                ),
                TestCase(
                    id="bad",
                    name="Bad",
                    prompt="Say no",
                    rules=RuleSet(must_include_all=["no"]),
                    weight=3.0,
                ),
            ),
        )

    def test_weighted_score_and_result_fields(self):
        summary = Runner(FakeProvider({"good": "yes", "bad": "yes"})).run(self._suite())
        self.assertEqual(summary.total, 2)
        self.assertEqual(summary.passed, 1)
        self.assertEqual(summary.failed, 1)
        self.assertAlmostEqual(summary.weighted_pass_rate, 0.25)
        self.assertEqual(summary.checks_passed, 3)
        self.assertEqual(summary.checks_total, 4)
        self.assertEqual(summary.results[0].latency_ms, 12.5)

    def test_provider_exception_is_captured_per_case(self):
        summary = Runner(
            FakeProvider({"good": RuntimeError("boom"), "bad": "no"})
        ).run(self._suite())
        first = summary.results[0]
        self.assertFalse(first.passed)
        self.assertIn("RuntimeError: boom", first.error)
        self.assertEqual(first.checks, ())
        self.assertEqual(summary.passed, 1)
        self.assertAlmostEqual(summary.weighted_pass_rate, 0.75)


if __name__ == "__main__":
    unittest.main()

