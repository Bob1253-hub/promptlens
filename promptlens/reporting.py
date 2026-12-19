"""JSON serialization, console output, and a dependency-free HTML report."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .models import CaseResult, RunSummary


def _percent(value: float) -> str:
    return f"{value * 100:.1f}%"


def baseline_from_report(path: str | Path) -> dict[str, Any]:
    """Read the comparable summary fields from a prior JSON report."""

    baseline_path = Path(path)
    try:
        raw = json.loads(baseline_path.read_text(encoding="utf-8"))
        summary = raw["summary"]
        rate = float(summary["weighted_pass_rate"])
        if not 0.0 <= rate <= 1.0:
            raise ValueError("weighted_pass_rate is out of range")
    except FileNotFoundError as exc:
        raise ValueError(f"Baseline report not found: {baseline_path}") from exc
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid baseline report: {baseline_path}: {exc}") from exc
    return {
        "weighted_pass_rate": rate,
        "passed": summary.get("passed"),
        "total": summary.get("total"),
        "generated_at": raw.get("generated_at"),
    }


def _case_to_dict(result: CaseResult) -> dict[str, Any]:
    rules = result.case.rules
    return {
        "id": result.case.id,
        "name": result.case.name,
        "prompt": result.case.prompt,
        "tags": list(result.case.tags),
        "weight": result.case.weight,
        "notes": result.case.notes,
        "rules": {
            "must_include_all": list(rules.must_include_all),
            "must_include_any": list(rules.must_include_any),
            "must_exclude": list(rules.must_exclude),
            "regex": list(rules.regex),
            "json_required_keys": list(rules.json_required_keys),
            "max_chars": rules.max_chars,
        },
        "passed": result.passed,
        "status": "passed" if result.passed else "failed",
        "error": result.error,
        "response": result.response,
        "latency_ms": round(result.latency_ms, 2),
        "model": result.model,
        "checks": [
            {"rule": check.rule, "passed": check.passed, "detail": check.detail}
            for check in result.checks
        ],
    }


def summary_to_dict(
    summary: RunSummary, baseline: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Convert a run into the stable JSON structure used by dashboards and CI."""

    suite = summary.suite
    summary_dict: dict[str, Any] = {
        "total": summary.total,
        "passed": summary.passed,
        "failed": summary.failed,
        "weighted_pass_rate": summary.weighted_pass_rate,
        "checks_passed": summary.checks_passed,
        "checks_total": summary.checks_total,
        "status": "passed" if summary.failed == 0 else "failed",
    }
    if baseline is not None:
        summary_dict["baseline"] = {
            **baseline,
            "delta": summary.weighted_pass_rate - baseline["weighted_pass_rate"],
        }
    return {
        "schema_version": "1.0",
        "generated_at": summary.generated_at,
        "suite": {
            "id": suite.id,
            "name": suite.name,
            "description": suite.description,
            "system_prompt": suite.system_prompt,
        },
        "provider": {
            "name": summary.provider_name,
            "model": summary.model,
            **summary.provider_detail,
        },
        "summary": summary_dict,
        "cases": [_case_to_dict(result) for result in summary.results],
    }


def render_console(summary: RunSummary, baseline: dict[str, Any] | None = None) -> str:
    """Render a compact terminal-friendly result with every failing check."""

    lines = [
        "PromptLens — LLM regression report",
        f"Suite: {summary.suite.name} ({summary.suite.id})",
        f"Provider: {summary.provider_name}  |  Model: {summary.model or 'n/a'}",
        f"Cases: {summary.total} total · {summary.passed} passed · {summary.failed} failed",
        f"Weighted pass rate: {_percent(summary.weighted_pass_rate)}",
        f"Rule checks passed: {summary.checks_passed}/{summary.checks_total}",
    ]
    if baseline is not None:
        delta = summary.weighted_pass_rate - baseline["weighted_pass_rate"]
        lines.append(
            f"Baseline: {_percent(baseline['weighted_pass_rate'])} "
            f"({delta * 100:+.1f} percentage points)"
        )
    lines.append("")
    for result in summary.results:
        label = "PASS" if result.passed else "FAIL"
        lines.append(f"[{label}] {result.case.id} — {result.case.name}")
        if result.error:
            lines.append(f"       Provider error: {result.error}")
        for check in result.checks:
            if not check.passed:
                lines.append(f"       ✗ {check.rule}: {check.detail}")
    return "\n".join(lines)


def _render_case(result: CaseResult, index: int) -> str:
    e = html.escape
    status = "passed" if result.passed else "failed"
    status_label = "PASSED" if result.passed else "FAILED"
    tags = "".join(
        f'<span class="tag">{e(tag)}</span>' for tag in result.case.tags
    )
    checks = "".join(
        '<li class="check {cls}"><span class="check-icon">{icon}</span>'
        '<span class="check-body"><strong>{rule}</strong><small>{detail}</small></span></li>'.format(
            cls="pass" if check.passed else "fail",
            icon="✓" if check.passed else "×",
            rule=e(check.rule),
            detail=e(check.detail),
        )
        for check in result.checks
    )
    if not checks:
        checks = (
            '<li class="check fail"><span class="check-icon">×</span>'
            '<span class="check-body"><strong>provider_error</strong>'
            f'<small>{e(result.error or "No result was produced.")}</small></span></li>'
        )
    response_block = (
        f'<div class="response"><span class="field-label">Observed response</span>'
        f"<pre>{e(result.response)}</pre></div>"
        if result.response is not None
        else ""
    )
    latency = (
        f"{result.latency_ms:.0f} ms" if result.latency_ms > 0 else "replayed"
    )
    return f"""
      <article class="case {status}" data-status="{status}" data-index="{index}">
        <div class="case-head">
          <div class="case-title">
            <span class="status-dot"></span>
            <div><span class="eyebrow">CASE {index + 1:02d}</span><h3>{e(result.case.name)}</h3></div>
          </div>
          <div class="case-meta"><span class="tag id">{e(result.case.id)}</span>{tags}
            <span class="tag">weight ×{result.case.weight:g}</span>
            <span class="tag neutral">{e(latency)}</span>
          </div>
          <span class="status-pill {status}">{status_label}</span>
        </div>
        <div class="prompt-row"><span class="field-label">Prompt</span><p>{e(result.case.prompt)}</p></div>
        {response_block}
        <div class="checks-block"><span class="field-label">Assertions</span><ul class="checks">{checks}</ul></div>
      </article>"""


def render_html(
    summary: RunSummary, baseline: dict[str, Any] | None = None
) -> str:
    """Build a self-contained, responsive report with no network dependencies."""

    data = summary_to_dict(summary, baseline)
    e = html.escape
    summary_data = data["summary"]
    overall = summary_data["status"]
    status_heading = (
        "All regression checks passed"
        if overall == "passed"
        else "Regression detected — review failed cases"
    )
    delta_html = ""
    if baseline is not None:
        delta = summary_data["baseline"]["delta"]
        delta_class = "good" if delta >= 0 else "bad"
        delta_html = f"""
        <div class="metric">
          <span class="metric-label">Baseline delta</span>
          <strong class="{delta_class}">{delta * 100:+.1f} pp</strong>
          <small>previous run: {_percent(baseline['weighted_pass_rate'])}</small>
        </div>"""
    if summary.total:
        case_count_class = "good" if summary.failed == 0 else "bad"
        case_count_note = (
            f"{summary.passed}/{summary.total} cases passed"
            if summary.failed
            else "Every test case passed"
        )
    else:
        case_count_class = ""
        case_count_note = ""
    checks_class = (
        "good" if summary.checks_passed == summary.checks_total else "bad"
    )
    cases_html = "".join(
        _render_case(result, index) for index, result in enumerate(summary.results)
    )
    provider_parts = [summary.provider_name]
    if summary.model:
        provider_parts.append(summary.model)
    provider_text = " · ".join(provider_parts)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PromptLens report · {e(summary.suite.name)}</title>
<style>
:root {{
  --ink:#122b3b; --muted:#5e7380; --paper:#edf3f5; --white:#fff;
  --navy:#0a2b3a; --teal:#087d89; --mint:#2ca58d; --green:#087b5b;
  --green-bg:#e9f8f1; --red:#b93b45; --red-bg:#fff0ef; --gold:#e4a541;
  --line:#dbe6ea; --shadow:0 18px 45px rgba(16, 48, 64, .09);
}}
* {{ box-sizing:border-box; }}
html {{ scroll-behavior:smooth; }}
body {{ margin:0; background:var(--paper); color:var(--ink);
  font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; line-height:1.5; }}
.hero {{ background:radial-gradient(circle at 84% 12%, rgba(44,165,141,.33), transparent 31%),
  linear-gradient(128deg,#082330 0%,#0a3c4b 58%,#075c68 100%); color:#fff;
  padding:46px 24px 112px; position:relative; overflow:hidden; }}
.hero::after {{ content:""; position:absolute; right:-90px; top:-130px; width:400px; height:400px;
  border:1px solid rgba(255,255,255,.12); border-radius:50%; box-shadow:0 0 0 46px rgba(255,255,255,.035),
  0 0 0 92px rgba(255,255,255,.022); }}
.hero-inner,.wrap {{ max-width:1080px; margin:0 auto; position:relative; z-index:1; }}
.brand {{ display:flex; align-items:center; gap:12px; letter-spacing:.04em; font-weight:700; font-size:14px; }}
.mark {{ display:grid; place-items:center; width:34px; height:34px; border-radius:10px;
  background:linear-gradient(135deg,#39c6aa,#25a1b5); color:#062631; font-weight:800; }}
.hero .kicker {{ text-transform:uppercase; letter-spacing:.18em; font-size:11px; font-weight:750;
  color:#9dddd4; margin:40px 0 8px; }}
.hero h1 {{ font-size:38px; line-height:1.12; margin:0 0 10px; letter-spacing:-.02em; max-width:850px; }}
.hero p {{ max-width:760px; color:#d0e6ea; margin:0; font-size:16px; }}
.hero .suite-meta {{ display:flex; gap:10px; flex-wrap:wrap; margin-top:23px; }}
.hero .suite-meta span {{ border:1px solid rgba(255,255,255,.22); background:rgba(255,255,255,.08);
  border-radius:999px; padding:6px 12px; font-size:12px; color:#e2f3f5; }}
.wrap {{ padding:0 24px 45px; }}
.metrics {{ display:grid; grid-template-columns:1.35fr 1fr 1fr 1fr; gap:14px; margin-top:-66px; }}
.metric {{ background:var(--white); padding:20px 21px; border-radius:16px; box-shadow:var(--shadow);
  border:1px solid rgba(210,225,231,.72); min-height:118px; }}
.metric-label {{ font-size:11px; text-transform:uppercase; letter-spacing:.1em; color:var(--muted);
  font-weight:700; display:block; margin-bottom:8px; }}
.metric strong {{ font-size:30px; letter-spacing:-.03em; line-height:1.1; display:block; color:var(--navy); }}
.metric small {{ display:block; color:var(--muted); margin-top:6px; font-size:12px; }}
.metric .good {{ color:var(--green); }} .metric .bad {{ color:var(--red); }}
.verdict {{ display:flex; align-items:center; gap:15px; margin:28px 2px 20px; flex-wrap:wrap; }}
.badge {{ display:inline-flex; align-items:center; gap:7px; padding:7px 12px; border-radius:999px;
  font-size:12px; font-weight:750; letter-spacing:.02em; }}
.badge.passed {{ background:var(--green-bg); color:var(--green); }}
.badge.failed {{ background:var(--red-bg); color:var(--red); }}
.badge::before {{ content:""; width:7px; height:7px; border-radius:50%; background:currentColor; }}
.verdict h2 {{ font-size:19px; margin:0; letter-spacing:-.01em; }}
.toolbar {{ display:flex; justify-content:space-between; align-items:center; gap:14px; margin:0 0 15px; flex-wrap:wrap; }}
.filters {{ display:flex; gap:7px; }}
.filter-btn {{ border:1px solid var(--line); background:#f8fbfc; color:var(--muted); border-radius:9px;
  padding:8px 13px; font-size:12px; font-weight:650; cursor:pointer; }}
.filter-btn.active {{ background:var(--navy); color:#fff; border-color:var(--navy); }}
.toolbar-note {{ font-size:12px; color:var(--muted); }}
.case {{ background:var(--white); border:1px solid var(--line); border-radius:16px; padding:22px 24px 23px;
  margin:0 0 15px; box-shadow:0 8px 26px rgba(16,48,64,.055); border-left:5px solid var(--green); }}
.case.failed {{ border-left-color:var(--red); }}
.case[hidden] {{ display:none; }}
.case-head {{ display:flex; align-items:flex-start; gap:12px; flex-wrap:wrap; justify-content:space-between; }}
.case-title {{ display:flex; gap:11px; align-items:flex-start; min-width:240px; flex:1; }}
.status-dot {{ width:9px; height:9px; border-radius:50%; background:var(--green); margin-top:5px; flex:none;
  box-shadow:0 0 0 4px var(--green-bg); }}
.case.failed .status-dot {{ background:var(--red); box-shadow:0 0 0 4px var(--red-bg); }}
.eyebrow {{ display:block; font-size:10px; letter-spacing:.14em; font-weight:750; color:var(--muted); }}
.case h3 {{ font-size:19px; margin:1px 0 0; letter-spacing:-.015em; }}
.case-meta {{ display:flex; flex-wrap:wrap; gap:6px; flex:1 1 380px; align-items:center; }}
.tag {{ background:#eef5f7; color:#3b5966; border-radius:6px; padding:3px 8px; font-size:11px; font-weight:600; }}
.tag.id {{ font-family:ui-monospace,SFMono-Regular,Menlo,monospace; color:#1c6a74; }}
.tag.neutral {{ color:#647b85; background:#f4f7f8; }}
.status-pill {{ border-radius:999px; padding:4px 9px; font-size:10px; font-weight:800; letter-spacing:.08em; }}
.status-pill.passed {{ color:var(--green); background:var(--green-bg); }}
.status-pill.failed {{ color:var(--red); background:var(--red-bg); }}
.field-label {{ display:block; font-size:10px; font-weight:750; text-transform:uppercase; letter-spacing:.12em;
  color:var(--muted); margin:0 0 5px; }}
.prompt-row {{ margin-top:21px; }} .prompt-row p {{ margin:0; font-size:15px; font-weight:560; color:#233f50; }}
.response {{ background:#f4f8f9; border:1px solid #e3edf0; border-radius:10px; padding:13px 15px; margin-top:15px; }}
.response pre {{ margin:0; white-space:pre-wrap; overflow-wrap:anywhere; font:13px/1.62
  ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; color:#213b4a; }}
.checks-block {{ margin-top:17px; }}
.checks {{ list-style:none; padding:0; margin:0; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; }}
.check {{ display:flex; align-items:flex-start; gap:9px; border-radius:9px; padding:10px 11px;
  background:#f4faf7; border:1px solid #deefe7; }}
.check.fail {{ background:var(--red-bg); border-color:#f4d8d9; }}
.check-icon {{ display:grid; place-items:center; width:18px; height:18px; border-radius:50%; flex:none;
  background:var(--green); color:#fff; font-weight:800; font-size:11px; margin-top:1px; }}
.check.fail .check-icon {{ background:var(--red); }}
.check-body strong {{ display:block; font-size:12px; color:#214954; }}
.check.fail .check-body strong {{ color:#8e2c37; }}
.check-body small {{ display:block; font-size:11.5px; color:#56727d; line-height:1.45; margin-top:2px; }}
.check.fail .check-body small {{ color:#9a4a51; }}
.footer {{ color:#6a808b; font-size:12px; padding:11px 2px 0; display:flex; justify-content:space-between; gap:16px; flex-wrap:wrap; }}
.footer code {{ color:#315968; }}
@media (max-width:820px) {{ .metrics {{ grid-template-columns:1fr 1fr; }} .checks {{ grid-template-columns:1fr; }}
  .hero h1 {{ font-size:31px; }} }}
@media (max-width:520px) {{ .metrics {{ grid-template-columns:1fr; margin-top:-48px; }} .wrap {{ padding:0 14px 30px; }}
  .hero {{ padding-left:18px; padding-right:18px; }} .case {{ padding:18px 16px; }} }}
@media print {{ body {{ background:#fff; }} .hero {{ padding-bottom:55px; color:#122b3b; background:#fff; }}
  .hero::after,.toolbar {{ display:none; }} .hero p,.hero .kicker {{ color:#516a75; }}
  .hero .suite-meta span {{ color:#31515f; border-color:#ccd9df; background:#f3f7f8; }}
  .metrics {{ margin-top:20px; }} .metric,.case {{ box-shadow:none; break-inside:avoid; }} }}
</style>
</head>
<body>
<header class="hero">
  <div class="hero-inner">
    <div class="brand"><span class="mark">P</span><span>PROMPTLENS</span></div>
    <div class="kicker">LLM regression report</div>
    <h1>{e(summary.suite.name)}</h1>
    <p>{e(summary.suite.description)}</p>
    <div class="suite-meta"><span>Suite · {e(summary.suite.id)}</span><span>Provider · {e(provider_text)}</span><span>Generated · {e(summary.generated_at)}</span></div>
  </div>
</header>
<main class="wrap">
  <section class="metrics" aria-label="Run summary">
    <div class="metric"><span class="metric-label">Weighted pass rate</span><strong class="{ 'good' if overall == 'passed' else 'bad' }">{_percent(summary.weighted_pass_rate)}</strong><small>{e(status_heading)}</small></div>
    <div class="metric"><span class="metric-label">Test cases</span><strong class="{case_count_class}">{summary.passed} / {summary.total}</strong><small>{e(case_count_note)}</small></div>
    <div class="metric"><span class="metric-label">Assertions passed</span><strong class="{checks_class}">{summary.checks_passed} / {summary.checks_total}</strong><small>deterministic checks</small></div>
    {delta_html if delta_html else f'<div class="metric"><span class="metric-label">Providers</span><strong style="font-size:21px;padding-top:5px">{e(summary.provider_name)}</strong><small>{e(summary.model or "offline replay")}</small></div>'}
  </section>
  <section class="verdict">
    <span class="badge {overall}">{'PASS' if overall == 'passed' else 'ATTENTION'}</span>
    <h2>{e(status_heading)}</h2>
  </section>
  <div class="toolbar">
    <div class="filters" aria-label="Filter test cases">
      <button class="filter-btn active" data-filter="all">All cases</button>
      <button class="filter-btn" data-filter="passed">Passed</button>
      <button class="filter-btn" data-filter="failed">Failed</button>
    </div>
    <span class="toolbar-note">Click a filter to inspect the run. Reports are self-contained.</span>
  </div>
  <section id="cases" aria-label="Test results">{cases_html}
  </section>
  <footer class="footer"><span>Generated by <strong>PromptLens</strong> · deterministic rule checks, not a substitute for human review.</span><code>python -m promptlens run … --report …</code></footer>
</main>
<script>
document.querySelectorAll('[data-filter]').forEach(function(button) {{
  button.addEventListener('click', function() {{
    var filter = button.getAttribute('data-filter');
    document.querySelectorAll('[data-filter]').forEach(function(b) {{ b.classList.toggle('active', b === button); }});
    document.querySelectorAll('.case').forEach(function(card) {{
      card.hidden = filter !== 'all' && card.getAttribute('data-status') !== filter;
    }});
  }});
}});
</script>
</body>
</html>
"""
