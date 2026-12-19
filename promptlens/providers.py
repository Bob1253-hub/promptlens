"""Provider adapters: deterministic replay and OpenAI-compatible chat completions."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .models import ProviderResponse, TestCase


class ProviderError(RuntimeError):
    """Raised when a provider cannot return a usable response."""


class ReplayProvider:
    """Replay recorded responses by test id for deterministic, offline evaluation."""

    name = "replay"

    def __init__(self, fixture_path: str | Path):
        self.fixture_path = Path(fixture_path)
        try:
            raw = json.loads(self.fixture_path.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ProviderError(f"Replay fixture not found: {self.fixture_path}") from exc
        except json.JSONDecodeError as exc:
            raise ProviderError(f"Replay fixture is not valid JSON: {exc}") from exc
        responses = raw.get("responses") if isinstance(raw, dict) else None
        if not isinstance(responses, dict):
            raise ProviderError("Replay fixture must contain a 'responses' object keyed by test id")
        self.responses: dict[str, Any] = responses
        self.model = raw.get("model") if isinstance(raw.get("model"), str) else None
        self.provider_detail = {"fixture": str(self.fixture_path)}

    def generate(self, case: TestCase, system_prompt: str) -> ProviderResponse:
        del system_prompt
        if case.id not in self.responses:
            raise ProviderError(f"No recorded response for test id {case.id!r}")
        raw = self.responses[case.id]
        if isinstance(raw, str):
            return ProviderResponse(text=raw, latency_ms=0.0, model=self.model)
        if isinstance(raw, dict) and isinstance(raw.get("response"), str):
            latency = raw.get("latency_ms", 0.0)
            if isinstance(latency, bool) or not isinstance(latency, (int, float)):
                latency = 0.0
            return ProviderResponse(
                text=raw["response"],
                latency_ms=float(latency),
                model=raw.get("model", self.model),
            )
        raise ProviderError(
            f"Recorded response for {case.id!r} must be a string or an object with a 'response' string"
        )


class OpenAICompatibleProvider:
    """Minimal dependency-free adapter for OpenAI-compatible chat completion APIs."""

    name = "openai-compatible"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        *,
        temperature: float = 0.0,
        max_tokens: int | None = None,
        timeout: float = 30.0,
    ):
        if not api_key:
            raise ProviderError("An API key is required for the OpenAI-compatible provider")
        if not model:
            raise ProviderError("A model name is required for the OpenAI-compatible provider")
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.provider_detail = {"base_url": self.base_url, "temperature": str(temperature)}

    def generate(self, case: TestCase, system_prompt: str) -> ProviderResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": case.prompt},
            ],
            "temperature": self.temperature,
        }
        if self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            method="POST",
        )
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw_body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            detail = exc.read(1200).decode("utf-8", errors="replace")
            raise ProviderError(f"LLM endpoint returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError as exc:
            raise ProviderError(f"Could not reach LLM endpoint: {exc.reason}") from exc
        except TimeoutError as exc:
            raise ProviderError(f"LLM request timed out after {self.timeout} seconds") from exc
        latency_ms = (time.perf_counter() - started) * 1000.0
        try:
            data = json.loads(raw_body)
            message = data["choices"][0]["message"]
            content = message.get("content", "")
            if isinstance(content, list):
                content = "".join(
                    part.get("text", "")
                    for part in content
                    if isinstance(part, dict) and isinstance(part.get("text"), str)
                )
            if not isinstance(content, str):
                raise TypeError("message content is not text")
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            raise ProviderError(
                f"LLM endpoint returned an unexpected response shape: {exc}"
            ) from exc
        returned_model = data.get("model") if isinstance(data.get("model"), str) else self.model
        return ProviderResponse(text=content, latency_ms=latency_ms, model=returned_model)
