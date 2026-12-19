"""Typed models shared by the loader, evaluator, provider adapters and reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RuleSet:
    """Deterministic assertions applied to a single model response."""

    must_include_all: tuple[str, ...] = ()
    must_include_any: tuple[str, ...] = ()
    must_exclude: tuple[str, ...] = ()
    regex: tuple[str, ...] = ()
    json_required_keys: tuple[str, ...] = ()
    max_chars: int | None = None


@dataclass(frozen=True)
class TestCase:
    id: str
    name: str
    prompt: str
    rules: RuleSet
    weight: float = 1.0
    tags: tuple[str, ...] = ()
    notes: str = ""


@dataclass(frozen=True)
class Suite:
    id: str
    name: str
    description: str
    system_prompt: str
    cases: tuple[TestCase, ...] = ()


@dataclass(frozen=True)
class ProviderResponse:
    text: str
    latency_ms: float
    model: str | None = None


@dataclass(frozen=True)
class CheckResult:
    rule: str
    passed: bool
    detail: str


@dataclass(frozen=True)
class CaseResult:
    case: TestCase
    response: str | None
    latency_ms: float
    model: str | None
    checks: tuple[CheckResult, ...] = ()
    error: str | None = None

    @property
    def passed(self) -> bool:
        return self.error is None and bool(self.checks) and all(
            check.passed for check in self.checks
        )


@dataclass(frozen=True)
class RunSummary:
    suite: Suite
    results: tuple[CaseResult, ...]
    provider_name: str
    model: str | None
    generated_at: str
    provider_detail: dict[str, Any] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def passed(self) -> int:
        return sum(1 for result in self.results if result.passed)

    @property
    def failed(self) -> int:
        return self.total - self.passed

    @property
    def weighted_pass_rate(self) -> float:
        total_weight = sum(result.case.weight for result in self.results)
        if total_weight == 0:
            return 0.0
        earned = sum(
            result.case.weight for result in self.results if result.passed
        )
        return earned / total_weight

    @property
    def checks_passed(self) -> int:
        return sum(1 for result in self.results for check in result.checks if check.passed)

    @property
    def checks_total(self) -> int:
        return sum(len(result.checks) for result in self.results)

