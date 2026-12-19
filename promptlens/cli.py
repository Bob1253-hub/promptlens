"""Command-line entry point for PromptLens."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .evaluator import Runner
from .loader import SuiteValidationError, load_suite
from .providers import OpenAICompatibleProvider, ProviderError, ReplayProvider
from .reporting import (
    baseline_from_report,
    render_console,
    render_html,
    summary_to_dict,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="promptlens",
        description="Deterministic regression checks for LLM responses.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="validate a suite JSON file")
    validate.add_argument("suite", help="path to the test-suite JSON document")

    run = subparsers.add_parser("run", help="run a suite and optionally write reports")
    run.add_argument("suite", help="path to the test-suite JSON document")
    run.add_argument(
        "--provider",
        choices=("replay", "openai"),
        default="replay",
        help="response source (default: replay)",
    )
    run.add_argument(
        "--fixture",
        help="recorded responses JSON keyed by test id (required with --provider replay)",
    )
    run.add_argument(
        "--model",
        default=os.environ.get("PROMPTLENS_MODEL", ""),
        help="model name for the OpenAI-compatible provider",
    )
    run.add_argument(
        "--base-url",
        default=os.environ.get("PROMPTLENS_BASE_URL", "https://api.openai.com/v1"),
        help="base URL for an OpenAI-compatible /chat/completions endpoint",
    )
    run.add_argument(
        "--api-key-env",
        default="PROMPTLENS_API_KEY",
        help="environment variable that holds the API key (falls back to OPENAI_API_KEY)",
    )
    run.add_argument("--temperature", type=float, default=0.0)
    run.add_argument("--max-tokens", type=int, default=None)
    run.add_argument("--timeout", type=float, default=30.0)
    run.add_argument("--report", help="path for a self-contained HTML report")
    run.add_argument("--json-out", help="path for a machine-readable JSON report")
    run.add_argument("--baseline", help="prior JSON report used to calculate score delta")
    run.add_argument(
        "--fail-under",
        type=float,
        default=None,
        help="exit non-zero when weighted pass rate is below this value (0–1)",
    )
    return parser


def _make_provider(args: argparse.Namespace, parser: argparse.ArgumentParser):
    if args.provider == "replay":
        if not args.fixture:
            parser.error("--fixture is required when --provider replay is used")
        return ReplayProvider(args.fixture)

    if args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    if args.temperature < 0:
        parser.error("--temperature must be zero or greater")
    if args.max_tokens is not None and args.max_tokens <= 0:
        parser.error("--max-tokens must be a positive integer")
    api_key = os.environ.get(args.api_key_env) or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise ProviderError(
            f"Set {args.api_key_env} or OPENAI_API_KEY before using --provider openai"
        )
    if not args.model:
        raise ProviderError("Pass --model or set PROMPTLENS_MODEL before using --provider openai")
    return OpenAICompatibleProvider(
        api_key,
        args.model,
        args.base_url,
        temperature=args.temperature,
        max_tokens=args.max_tokens,
        timeout=args.timeout,
    )


def _write_text(path: str, text: str) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        suite = load_suite(args.suite)
        if args.command == "validate":
            print(
                f"Valid suite: {suite.name} ({suite.id}) — "
                f"{len(suite.cases)} test case(s)"
            )
            return 0

        if args.fail_under is not None and not 0.0 <= args.fail_under <= 1.0:
            parser.error("--fail-under must be between 0 and 1")
        baseline = baseline_from_report(args.baseline) if args.baseline else None
        provider = _make_provider(args, parser)
        summary = Runner(provider).run(suite)
        report = summary_to_dict(summary, baseline)

        print(render_console(summary, baseline))
        if args.report:
            _write_text(args.report, render_html(summary, baseline))
            print(f"HTML report: {args.report}")
        if args.json_out:
            _write_text(args.json_out, json.dumps(report, indent=2, ensure_ascii=False) + "\n")
            print(f"JSON report: {args.json_out}")
        if args.fail_under is not None and summary.weighted_pass_rate < args.fail_under:
            print(
                f"Quality gate failed: {summary.weighted_pass_rate * 100:.1f}% < "
                f"{args.fail_under * 100:.1f}%",
                file=sys.stderr,
            )
            return 1
        return 0
    except (SuiteValidationError, ProviderError, ValueError, OSError) as exc:
        print(f"promptlens: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

