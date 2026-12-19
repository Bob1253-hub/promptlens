"""Deterministic assertions and the suite runner."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Protocol

from .models import (
    CaseResult,
    CheckResult,
    ProviderResponse,
    RuleSet,
    RunSummary,
    Suite,
    TestCase,
)


class ProviderProtocol(Protocol):
    name: str
    model: str | None
    provider_detail: dict[str, str]

    def generate(self, case: TestCase, system_prompt: str) -> ProviderResponse:
        ...


def _contains(haystack: str, needle: str) -> bool:
    return needle.casefold() in haystack.casefold()


def extract_json(text: str) -> object:
    """Parse a JSON value, tolerating one surrounding Markdown code fence."""

    candidate = text.strip()
    if candidate.startswith("```") and candidate.endswith("```"):
        lines = candidate.splitlines()
        if len(lines) >= 3:
            candidate = "\n".join(lines[1:-1]).strip()
    return json.loads(candidate)


def evaluate_response(rules: RuleSet, text: str) -> tuple[CheckResult, ...]:
    """Return one audit-friendly check per configured assertion plus non-empty."""

    checks: list[CheckResult] = [
        CheckResult("response_non_empty", bool(text and text.strip()), "Response contains text.")
        if text and text.strip()
        else CheckResult("response_non_empty", False, "Response is empty.")
    ]

    if rules.must_include_all:
        missing = [phrase for phrase in rules.must_include_all if not _contains(text, phrase)]
        checks.append(
            CheckResult(
                "must_include_all",
                not missing,
                f"Found all {len(rules.must_include_all)} required phrase(s)."
                if not missing
                else "Missing required phrase(s): " + ", ".join(repr(x) for x in missing),
            )
        )

    if rules.must_include_any:
        matched = [phrase for phrase in rules.must_include_any if _contains(text, phrase)]
        checks.append(
            CheckResult(
                "must_include_any",
                bool(matched),
                f"Matched alternative: {matched[0]!r}."
                if matched
                else "None of the expected phrases were found: "
                + ", ".join(repr(x) for x in rules.must_include_any),
            )
        )

    if rules.must_exclude:
        found = [phrase for phrase in rules.must_exclude if _contains(text, phrase)]
        checks.append(
            CheckResult(
                "must_exclude",
                not found,
                "No forbidden phrases found."
                if not found
                else "Found forbidden phrase(s): " + ", ".join(repr(x) for x in found),
            )
        )

    if rules.regex:
        unmatched: list[str] = []
        for pattern in rules.regex:
            if re.search(pattern, text, flags=re.IGNORECASE) is None:
                unmatched.append(pattern)
        checks.append(
            CheckResult(
                "regex",
                not unmatched,
                f"Matched all {len(rules.regex)} regular expression(s)."
                if not unmatched
                else "Unmatched regular expression(s): " + ", ".join(repr(x) for x in unmatched),
            )
        )

    if rules.json_required_keys:
        try:
            payload = extract_json(text)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            checks.append(
                CheckResult("json_required_keys", False, f"Response is not valid JSON: {exc}")
            )
        else:
            if not isinstance(payload, dict):
                checks.append(
                    CheckResult(
                        "json_required_keys",
                        False,
                        f"Expected a JSON object, got {type(payload).__name__}.",
                    )
                )
            else:
                missing_keys = [key for key in rules.json_required_keys if key not in payload]
                checks.append(
                    CheckResult(
                        "json_required_keys",
                        not missing_keys,
                        f"JSON object contains all {len(rules.json_required_keys)} required key(s)."
                        if not missing_keys
                        else "Missing JSON key(s): " + ", ".join(repr(x) for x in missing_keys),
                    )
                )

    if rules.max_chars is not None:
        length = len(text.strip())
        checks.append(
            CheckResult(
                "max_chars",
                length <= rules.max_chars,
                f"Response length {length} is within the {rules.max_chars}-character limit."
                if length <= rules.max_chars
                else f"Response length {length} exceeds the {rules.max_chars}-character limit.",
            )
        )

    return tuple(checks)


class Runner:
    """Execute every case with a provider and evaluate the recorded answers."""

    def __init__(self, provider: ProviderProtocol):
        self.provider = provider

    def run_case(self, suite: Suite, case: TestCase) -> CaseResult:
        try:
            response = self.provider.generate(case, suite.system_prompt)
        except Exception as exc:  # keep the suite running after an adapter failure
            return CaseResult(
                case=case,
                response=None,
                latency_ms=0.0,
                model=self.provider.model,
                error=f"{type(exc).__name__}: {exc}",
            )
        return CaseResult(
            case=case,
            response=response.text,
            latency_ms=response.latency_ms,
            model=response.model or self.provider.model,
            checks=evaluate_response(case.rules, response.text),
        )

    def run(self, suite: Suite) -> RunSummary:
        results = tuple(self.run_case(suite, case) for case in suite.cases)
        return RunSummary(
            suite=suite,
            results=results,
            provider_name=self.provider.name,
            model=self.provider.model,
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            provider_detail=dict(self.provider.provider_detail),
        )

