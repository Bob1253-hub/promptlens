import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from promptlens.models import RuleSet, TestCase
from promptlens.providers import (
    OpenAICompatibleProvider,
    ProviderError,
    ReplayProvider,
)


ROOT = Path(__file__).resolve().parents[1]


class ReplayProviderTests(unittest.TestCase):
    def test_replays_response_by_test_id(self):
        provider = ReplayProvider(ROOT / "examples" / "good_responses.json")
        case = TestCase("annual-refund-window", "x", "p", RuleSet(max_chars=10))
        response = provider.generate(case, "system")
        self.assertIn("30 days", response.text)
        self.assertEqual(response.latency_ms, 298)
        self.assertEqual(response.model, "recorded-baseline")

    def test_missing_recorded_response_fails(self):
        provider = ReplayProvider(ROOT / "examples" / "good_responses.json")
        case = TestCase("not-in-fixture", "x", "p", RuleSet(max_chars=10))
        with self.assertRaisesRegex(ProviderError, "No recorded response"):
            provider.generate(case, "")

    def test_bad_fixture_shape_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.json"
            path.write_text("{}")
            with self.assertRaisesRegex(ProviderError, "responses"):
                ReplayProvider(path)


class _FakeHTTPResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


class OpenAIProviderTests(unittest.TestCase):
    def test_request_shape_and_response_parsing(self):
        case = TestCase("say-hi", "Greeting", "Say hi", RuleSet(must_include_all=["hi"]))
        body = {
            "model": "demo-model-2026",
            "choices": [{"message": {"role": "assistant", "content": "Hi there!"}}],
        }
        fake = _FakeHTTPResponse(json.dumps(body).encode())
        with patch("promptlens.providers.urllib.request.urlopen", return_value=fake) as call:
            provider = OpenAICompatibleProvider(
                "sk-test-not-secret",
                "demo-model",
                "https://llm.example.test/v1/",
                temperature=0.2,
                max_tokens=42,
                timeout=9,
            )
            result = provider.generate(case, "Be friendly.")

        self.assertEqual(result.text, "Hi there!")
        self.assertEqual(result.model, "demo-model-2026")
        self.assertGreaterEqual(result.latency_ms, 0)
        request = call.call_args.args[0]
        self.assertEqual(request.full_url, "https://llm.example.test/v1/chat/completions")
        self.assertEqual(request.headers["Authorization"], "Bearer sk-test-not-secret")
        sent = json.loads(request.data.decode("utf-8"))
        self.assertEqual(sent["model"], "demo-model")
        self.assertEqual(sent["temperature"], 0.2)
        self.assertEqual(sent["max_tokens"], 42)
        self.assertEqual(
            sent["messages"],
            [
                {"role": "system", "content": "Be friendly."},
                {"role": "user", "content": "Say hi"},
            ],
        )
        self.assertEqual(call.call_args.kwargs["timeout"], 9)

    def test_missing_key_or_model_fails_early(self):
        with self.assertRaisesRegex(ProviderError, "API key"):
            OpenAICompatibleProvider("", "gpt-demo")
        with self.assertRaisesRegex(ProviderError, "model name"):
            OpenAICompatibleProvider("sk-demo", "")


if __name__ == "__main__":
    unittest.main()

