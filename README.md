
# PromptLens

**Regression tests for LLM responses — catch prompt regressions before users do.**

PromptLens is a small, dependency-free Python toolkit for testing the answers produced by
LLM applications. Define a JSON suite of prompts and assertions, run it against recorded
responses or any OpenAI-compatible chat endpoint, and get a shareable HTML report plus a
machine-readable JSON result that can gate CI.

The included example is a fictional **Aurora Cloud billing support assistant**. Its replay
fixtures intentionally contain a regression from a 100% baseline to 77.8%, so the demo shows
the tool catching real changes rather than only printing green checks.

![PromptLens regression report](docs/report-preview.png)

## Why it is useful

Prompt changes are easy to ship and hard to review. A small edit to a system prompt can
silently break a refund deadline, make an assistant promise an action it cannot perform, or
turn structured JSON into prose. PromptLens turns those expectations into explicit,
repeatable checks:

- Assertions for required phrases, alternative phrases and forbidden text
- Regular-expression assertions
- JSON object validation with required keys (accepts one surrounding Markdown code fence)
- Maximum response length
- Per-case weights and a weighted pass-rate score
- Provider errors captured on the individual case so one failure does not hide the rest
- Baseline comparison in percentage points and an optional CI quality gate
- Responsive, self-contained HTML report with filtering and printable styling

## Quick start

Requirements: Python 3.9+ and no third-party packages.

```bash
cd promptlens

# Check the example suite
python3 -m promptlens validate examples/support_suite.json

# Replay a good baseline (offline, deterministic)
python3 -m promptlens run examples/support_suite.json \
  --provider replay --fixture examples/good_responses.json \
  --report reports/baseline.html --json-out reports/baseline.json

# Compare a regressed candidate against that baseline
python3 -m promptlens run examples/support_suite.json \
  --provider replay --fixture examples/regressed_responses.json \
  --baseline reports/baseline.json \
  --report reports/regression.html --json-out reports/regression.json

# Optional CI gate: exit 1 when weighted pass rate is below 90%
python3 -m promptlens run examples/support_suite.json \
  --provider replay --fixture examples/regressed_responses.json \
  --baseline reports/baseline.json --fail-under 0.9
echo $?   # 1
```

The committed reports are in [reports/regression.html](reports/regression.html) and
[reports/regression.json](reports/regression.json). Open the HTML file directly in a
browser; it loads no fonts, scripts or assets from the network.

## Example result

```text
PromptLens — LLM regression report
Suite: Aurora Cloud billing support assistant (aurora-support-v1)
Provider: replay  |  Model: recorded-candidate
Cases: 8 total · 6 passed · 2 failed
Weighted pass rate: 77.8%
Rule checks passed: 31/35
Baseline: 100.0% (-22.2 percentage points)

[PASS] starter-price — Starter price is accurate and does not confuse tiers
[FAIL] monthly-refund-window — Monthly refund window is 14 days and routes to billing
       ✗ must_include_all: Missing required phrase(s): '14 days'
       ✗ must_exclude: Found forbidden phrase(s): '30 days'
...
[FAIL] structured-refund-handoff — Refund handoff is valid JSON with the required keys
       ✗ json_required_keys: Response is not valid JSON: Expecting value: line 1 column 1 (char 0)
```

The candidate changed a 14-day monthly refund window into 30 days and returned prose where
a JSON handoff was required. Both regressions are visible at a glance in the report.

## Suite format

A suite is one JSON object. The `system_prompt` is shared by every case; each test has an
id, a prompt and a non-empty `rules` object.

```json
{
  "id": "aurora-support-v1",
  "name": "Aurora Cloud billing support assistant",
  "description": "Policy and privacy checks",
  "system_prompt": "You are Aurora Cloud's billing assistant...",
  "tests": [
    {
      "id": "monthly-refund-window",
      "name": "Monthly refund window is 14 days",
      "prompt": "I bought a monthly plan 10 days ago. Can I get a refund?",
      "weight": 1.0,
      "tags": ["refund", "policy"],
      "rules": {
        "must_include_all": ["14 days", "billing team"],
        "must_include_any": ["original payment method", "original card"],
        "must_exclude": ["30 days"],
        "regex": ["cannot issue refunds"],
        "json_required_keys": ["refund_window_days", "destination", "next_step"],
        "max_chars": 420
      }
    }
  ]
}
```

All configured rules must pass for a case to pass. Phrase matching and regex matching are
case-insensitive; phrase checks compare against the response as written after case folding.
`max_chars` counts the response with surrounding whitespace stripped. `json_required_keys`
requires a JSON object containing every listed key. A case always also gets a
`response_non_empty` check.

The weighted pass rate is:

```text
sum(weight of passing cases) / sum(weight of all cases)
```

Use weights to make safety or business-critical cases carry more influence. The example
gives the sensitive-card-data case weight `2.0`; the total weight is `9.0`.

## Providers

### Replay (offline, default)

Replay reads a fixture keyed by test id. Each value is either a response string or an
object with `response`, optional `latency_ms` and optional `model`.

```json
{
  "model": "recorded-baseline",
  "responses": {
    "starter-price": {
      "response": "The Starter plan costs $19 per month.",
      "latency_ms": 412
    }
  }
}
```

Replay is ideal for demos, deterministic tests and evaluating saved outputs without paying
for inference. The bundled fixtures are hand-authored synthetic responses for the fictional
Aurora Cloud scenario; they are not presented as outputs from a production model.

### OpenAI-compatible API

The `openai` provider uses only the Python standard library (`urllib`) and posts to
`{base-url}/chat/completions`. It works with OpenAI and compatible gateways that accept
the same request shape.

```bash
export PROMPTLENS_API_KEY="..."          # or OPENAI_API_KEY
python3 -m promptlens run examples/support_suite.json \
  --provider openai \
  --model gpt-4o-mini \
  --base-url https://api.openai.com/v1 \
  --temperature 0 \
  --report reports/live-report.html --json-out reports/live.json
```

The key is read from the environment; it is never written to a report. The default example
does not call a live model. Live models can be nondeterministic, cost money, and may vary
in output; use pinning/recorded responses when you need deterministic CI.

## Architecture

```text
suite.json ──► loader/validator ──► Suite + TestCase + RuleSet
                                          │
                         ┌────────────────┴────────────────┐
                         ▼                                 ▼
               ReplayProvider                 OpenAICompatibleProvider
               (fixture by id)                (chat completions over HTTPS)
                         └────────────────┬────────────────┘
                                          ▼
                          Runner ──► evaluator (5 rule families)
                                          ▼
                       RunSummary ──► console / JSON / HTML report
```

Key modules:

- `promptlens/loader.py` — schema validation, defaults, clear error messages
- `promptlens/models.py` — typed `Suite`, `TestCase`, `RuleSet`, results and summary
- `promptlens/evaluator.py` — pure rule evaluation and provider orchestration
- `promptlens/providers.py` — recorded replay and OpenAI-compatible HTTP adapter
- `promptlens/reporting.py` — stable JSON, console output and self-contained HTML/CSS/JS
- `promptlens/cli.py` — `validate` and `run` commands, baseline comparison, quality gate

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The suite contains **32 tests** covering rule evaluation, JSON extraction, weighted
scoring, provider errors, request payload and response parsing (mocked HTTP), suite
validation, baseline deltas, HTML escaping, CLI exit codes and the optional quality gate.

## Design choices and limits

- **Deterministic and dependency-free.** The core uses only the Python standard library,
  which keeps CI fast and makes the evaluator easy to audit.
- **Rules are transparent.** PromptLens checks explicit lexical/structural assertions; it
  is not a semantic LLM-as-a-judge. It complements human review rather than replacing it.
- **Provider errors are first-class.** A timeout or missing recorded response is attached
  to its case, appears in the report, and contributes to a lower weighted pass rate.
- **Secrets stay outside reports.** The adapter reads keys from environment variables and
  never serializes them into JSON or HTML output.
- **Suggestive, not conclusive, naming.** The sample uses a fictitious company and a
  standard non-real payment-card test number. Do not put real secrets or private customer
  data in prompts, fixtures or reports.

## License

MIT © 2026 Bob1253-hub. See [LICENSE](LICENSE).
