"""Validation and loading for PromptLens suite JSON files."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .models import RuleSet, Suite, TestCase


class SuiteValidationError(ValueError):
    """Raised when a suite file does not match the PromptLens schema."""


_RULE_KEYS = {
    "must_include_all",
    "must_include_any",
    "must_exclude",
    "regex",
    "json_required_keys",
    "max_chars",
}


def _string_list(value: Any, path: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise SuiteValidationError(f"{path} must be a list of non-empty strings")
    return tuple(item.strip() for item in value)


def _parse_rules(raw: Any, path: str) -> RuleSet:
    if not isinstance(raw, dict) or not raw:
        raise SuiteValidationError(f"{path} must be a non-empty object")
    unknown = sorted(set(raw) - _RULE_KEYS)
    if unknown:
        raise SuiteValidationError(f"{path} has unknown rule key(s): {', '.join(unknown)}")

    max_chars = raw.get("max_chars")
    if max_chars is not None:
        if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars <= 0:
            raise SuiteValidationError(f"{path}.max_chars must be a positive integer")

    regex_values = _string_list(raw.get("regex"), f"{path}.regex")
    for index, pattern in enumerate(regex_values):
        try:
            re.compile(pattern)
        except re.error as exc:
            raise SuiteValidationError(
                f"{path}.regex[{index}] is not a valid regular expression: {exc}"
            ) from exc

    rules = RuleSet(
        must_include_all=_string_list(
            raw.get("must_include_all"), f"{path}.must_include_all"
        ),
        must_include_any=_string_list(
            raw.get("must_include_any"), f"{path}.must_include_any"
        ),
        must_exclude=_string_list(raw.get("must_exclude"), f"{path}.must_exclude"),
        regex=regex_values,
        json_required_keys=_string_list(
            raw.get("json_required_keys"), f"{path}.json_required_keys"
        ),
        max_chars=max_chars,
    )
    if not any(
        (
            rules.must_include_all,
            rules.must_include_any,
            rules.must_exclude,
            rules.regex,
            rules.json_required_keys,
            rules.max_chars is not None,
        )
    ):
        raise SuiteValidationError(f"{path} must define at least one assertion")
    return rules


def load_suite(path: str | Path) -> Suite:
    """Load and validate a PromptLens test suite."""

    suite_path = Path(path)
    try:
        raw = json.loads(suite_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise SuiteValidationError(f"Suite file not found: {suite_path}") from exc
    except json.JSONDecodeError as exc:
        raise SuiteValidationError(
            f"Suite file is not valid JSON: {suite_path} (line {exc.lineno}, column {exc.colno})"
        ) from exc

    if not isinstance(raw, dict):
        raise SuiteValidationError("Suite document must be a JSON object")
    required = ("id", "name", "system_prompt", "tests")
    missing = [key for key in required if key not in raw]
    if missing:
        raise SuiteValidationError(f"Suite is missing required field(s): {', '.join(missing)}")
    for key in ("id", "name", "system_prompt"):
        if not isinstance(raw[key], str) or not raw[key].strip():
            raise SuiteValidationError(f"Suite.{key} must be a non-empty string")
    if not isinstance(raw.get("description", ""), str):
        raise SuiteValidationError("Suite.description must be a string")
    if not isinstance(raw["tests"], list) or not raw["tests"]:
        raise SuiteValidationError("Suite.tests must be a non-empty list")

    cases: list[TestCase] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw["tests"]):
        path_label = f"tests[{index}]"
        if not isinstance(item, dict):
            raise SuiteValidationError(f"{path_label} must be an object")
        for key in ("id", "name", "prompt", "rules"):
            if key not in item:
                raise SuiteValidationError(f"{path_label} is missing {key}")
        for key in ("id", "name", "prompt"):
            if not isinstance(item[key], str) or not item[key].strip():
                raise SuiteValidationError(f"{path_label}.{key} must be a non-empty string")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", item["id"]):
            raise SuiteValidationError(
                f"{path_label}.id must use lowercase letters, digits, hyphens or underscores"
            )
        if item["id"] in seen_ids:
            raise SuiteValidationError(f"Duplicate test id: {item['id']}")
        seen_ids.add(item["id"])

        weight = item.get("weight", 1.0)
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight <= 0:
            raise SuiteValidationError(f"{path_label}.weight must be a positive number")
        if not isinstance(item.get("tags", []), list) or any(
            not isinstance(tag, str) or not tag.strip() for tag in item.get("tags", [])
        ):
            raise SuiteValidationError(f"{path_label}.tags must be a list of strings")
        if not isinstance(item.get("notes", ""), str):
            raise SuiteValidationError(f"{path_label}.notes must be a string")

        cases.append(
            TestCase(
                id=item["id"],
                name=item["name"],
                prompt=item["prompt"].strip(),
                rules=_parse_rules(item["rules"], f"{path_label}.rules"),
                weight=float(weight),
                tags=tuple(tag.strip() for tag in item.get("tags", [])),
                notes=item.get("notes", ""),
            )
        )

    return Suite(
        id=raw["id"].strip(),
        name=raw["name"].strip(),
        description=raw.get("description", "").strip(),
        system_prompt=raw["system_prompt"].strip(),
        cases=tuple(cases),
    )

