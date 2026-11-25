#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Latency & Stability Diagnostic — local health-check for AI agent performance
and reliability under load.

Read-only survey. Report contains NO secret values and NO file contents.

Usage:
    python latency_diagnose.py [project_dir] [--output DIR] [--json]
    python latency_diagnose.py [project_dir] --compare OLD_REPORT.json
"""
import argparse
import json
import os
import re
import subprocess
import sys

TOOL_VERSION = "1.0.0"
SCHEMA_VERSION = 2
SEV_RANK = {"high": 0, "medium": 1, "low": 2, "info": 3}

SELF_FIX_HOURS = {
    "ST-NO-STACK": 0, "ST-STACK-OK": 0,
    "ST-NO-TIMEOUT": 1, "ST-NO-RETRY-BACKOFF": 2,
    "ST-NO-CONCURRENCY-LIMIT": 3, "ST-NO-METRICS": 3,
    "ST-NO-HEALTH-CHECK": 2, "ST-NO-QUEUE": 4,
}


def fix_hours(fid):
    return SELF_FIX_HOURS.get(fid.split(":", 1)[0], 0)


def finding(fid, severity, title, detail="", advice=""):
    return {"id": fid, "severity": severity, "title": title,
            "detail": detail, "advice": advice, "self_fix_hours": fix_hours(fid)}


def safe_read(path, limit=200_000):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(limit)
    except Exception:
        return ""


def walk_files(root, depth=2, max_files=2000):
    skip = {".git", "node_modules", "__pycache__", ".venv", "venv",
            "site-packages", "dist-info", ".cache", "data", "logs"}
    count = 0
    root_depth = root.rstrip(os.sep).count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        if dirpath.rstrip(os.sep).count(os.sep) - root_depth >= depth:
            dirnames[:] = []
        for name in filenames:
            yield os.path.join(dirpath, name)
            count += 1
            if count >= max_files:
                return


CODE_EXTS = (".py", ".js", ".ts")

MODEL_CALL_RE = re.compile(
    r"(chat\.completions\.create|messages\.create|generate_content|"
    r"ChatCompletion|invoke\(|\.generate\()", re.IGNORECASE)
TIMEOUT_RE = re.compile(r"timeout", re.IGNORECASE)
RETRY_GUARD_RE = re.compile(
    r"(max[_ ]?(retries|attempts|try)|backoff|tenacity|retrying|max_tries|"
    r"retry)", re.IGNORECASE)
CONCURRENCY_RE = re.compile(
    r"(semaphore|threadpool|ThreadPoolExecutor|asyncio\.Semaphore|"
    r"max[_ -]?concurr|BoundedSemaphore|p-limit|Queue\()", re.IGNORECASE)
METRICS_RE = re.compile(
    r"(prometheus|opentelemetry|otel|statsd|datadog|metrics|"
    r"histogram|latency_ms|p95|p99)", re.IGNORECASE)
HEALTH_RE = re.compile(
    r"(/health|/healthz|/ready|health_check|healthcheck|readiness|liveness)",
    re.IGNORECASE)
QUEUE_RE = re.compile(
    r"(celery|rq|bullmq|sidekiq|dramatiq|task_queue|background_tasks|"
    r"arq|dramatiq|kueue)", re.IGNORECASE)


def pip_packages():
    pkgs = set()
    try:
        out = subprocess.run([sys.executable, "-m", "pip", "list", "--format=freeze"],
                             capture_output=True, text=True, timeout=60)
        for line in out.stdout.splitlines():
            if "==" in line:
                pkgs.add(line.split("==", 1)[0].strip().lower())
    except Exception:
        pass
    return pkgs


def check_stack(project_dir, pip):
    findings, facts = [], {}
    has_client = bool(pip & {"openai", "anthropic", "dashscope", "litellm",
                             "cohere", "google-generativeai"})
    code_files = []
    for fp in walk_files(project_dir, depth=2):
        if not fp.endswith(CODE_EXTS):
            continue
        text = safe_read(fp, 100_000)
        if not text:
            continue
        code_files.append(fp)
        if MODEL_CALL_RE.search(text):
            has_client = True
    facts["llm_stack_detected"] = has_client
    facts["code_files_scanned"] = len(code_files)
    if not has_client:
        findings.append(finding(
            "ST-NO-STACK", "info",
            "No model-calling code detected in this directory",
            "No model API call patterns found in scanned files.",
            "If your agents run elsewhere, run this tool there too — one "
            "report per deployment."))
    else:
        findings.append(finding(
            "ST-STACK-OK", "info",
            "Model-calling code detected",
            "%d code file(s) scanned." % len(code_files),
            "Re-run after every architecture change — stability settings "
            "regress silently."))
    return findings, facts, code_files


def check_timeouts(project_dir, code_files):
    findings, facts = [], {}
    flagged = []
    for fp in code_files:
        text = safe_read(fp, 100_000)
        if not text:
            continue
        if MODEL_CALL_RE.search(text) and not TIMEOUT_RE.search(text):
            flagged.append(os.path.relpath(fp, project_dir))
    facts["no_timeout_files"] = flagged
    for rel in flagged:
        findings.append(finding(
            "ST-NO-TIMEOUT:%s" % rel.replace(os.sep, "-"),
            "high",
            "Model API calls with no timeout: %s" % rel,
            "The file calls a model API with no timeout setting detected. "
            "A hung connection holds the worker until the platform kills it.",
            "Set an explicit timeout on every model call (most clients "
            "default to none or far too long). Pick a value your users can "
            "tolerate, not one the network can."))
    if not flagged:
        findings.append(finding(
            "ST-NO-TIMEOUT", "info",
            "All model-calling files set a timeout",
            "No model call without a timeout was found.",
            "Review the values quarterly — a timeout tuned once can be "
            "wrong after a model change."))
    return findings, facts


def check_retry_backoff(project_dir, code_files):
    findings, facts = [], {}
    has_guard = any(RETRY_GUARD_RE.search(safe_read(fp, 100_000))
                    for fp in code_files)
    facts["retry_guard_found"] = has_guard
    if has_guard:
        findings.append(finding(
            "ST-NO-RETRY-BACKOFF", "info",
            "Retry/backoff handling detected",
            "Retry-related code found in the project.",
            "Verify retries are per-request-scoped and jittered — "
            "synchronized retries stampede the provider."))
    else:
        findings.append(finding(
            "ST-NO-RETRY-BACKOFF", "medium",
            "No retry/backoff handling for model calls",
            "No retry or backoff code found while the project calls model "
            "APIs. Transient 429/5xx errors surface directly to users.",
            "Add bounded retries with exponential backoff and jitter. "
            "Transient failures are normal — surfacing them to users is not."))
    return findings, facts


def check_concurrency(project_dir, code_files):
    findings, facts = [], {}
    has_limit = any(CONCURRENCY_RE.search(safe_read(fp, 100_000))
                    for fp in code_files)
    facts["concurrency_limit_found"] = has_limit
    if has_limit:
        findings.append(finding(
            "ST-NO-CONCURRENCY-LIMIT", "info",
            "Concurrency controls detected",
            "Semaphore/thread-pool/queue-based limiting found.",
            "Check the limit is per-instance AND global — per-instance "
            "limits multiply with autoscaling."))
    else:
        findings.append(finding(
            "ST-NO-CONCURRENCY-LIMIT", "medium",
            "No concurrency limit on model calls",
            "No semaphore, thread-pool cap or concurrency setting found. "
            "A traffic spike turns into a provider rate-limit storm.",
            "Cap concurrent model calls per instance (semaphore or pool) "
            "and queue the rest. Unbounded concurrency is how a good day "
            "becomes an outage."))
    return findings, facts


def check_metrics(project_dir, code_files):
    findings, facts = [], {}
    has_metrics = any(METRICS_RE.search(safe_read(fp, 100_000))
                      for fp in code_files)
    facts["metrics_found"] = has_metrics
    if has_metrics:
        findings.append(finding(
            "ST-NO-METRICS", "info",
            "Latency/error metrics detected",
            "Metrics or tracing code found.",
            "Track p95/p99 per workflow, not just averages — the tail is "
            "where users live."))
    else:
        findings.append(finding(
            "ST-NO-METRICS", "medium",
            "No latency or error-rate metrics detected",
            "No metrics/tracing library or latency recording found. You "
            "cannot see degradation until users report it.",
            "Record request latency and error rate per workflow, export to "
            "Prometheus/OpenTelemetry, and alert on p95 regression."))
    return findings, facts


def check_health(project_dir, code_files):
    findings, facts = [], {}
    has_health = any(HEALTH_RE.search(safe_read(fp, 100_000))
                     for fp in code_files)
    facts["health_check_found"] = has_health
    if has_health:
        findings.append(finding(
            "ST-NO-HEALTH-CHECK", "info",
            "Health/readiness endpoint detected",
            "Health-check route or function found.",
            "Make the readiness check verify model connectivity, not just "
            "process liveness."))
    else:
        findings.append(finding(
            "ST-NO-HEALTH-CHECK", "low",
            "No health/readiness endpoint found",
            "No /health or readiness route detected. Load balancers and "
            "orchestrators fly blind without one.",
            "Add a health endpoint that checks model connectivity and "
            "critical dependencies, so traffic stops before users notice."))
    return findings, facts


def check_queue(project_dir, code_files):
    findings, facts = [], {}
    has_queue = any(QUEUE_RE.search(safe_read(fp, 100_000))
                    for fp in code_files)
    facts["queue_found"] = has_queue
    if has_queue:
        findings.append(finding(
            "ST-NO-QUEUE", "info",
            "Background/queue processing detected",
            "Task-queue or background-job framework found.",
            "Check queue depth is monitored — a silent backlog is an outage "
            "in slow motion."))
    else:
        findings.append(finding(
            "ST-NO-QUEUE", "low",
            "No background queue for long-running agent tasks",
            "No task-queue framework found. Long agent runs inside the "
            "request cycle tie up workers and cause timeouts.",
            "Move multi-step agent runs to a background queue and stream "
            "progress to users. Requests should return fast or not at all."))
    return findings, facts


def compare_reports(current, old_path):
    with open(old_path, encoding="utf-8") as f:
        old = json.load(f)

    def idmap(rep):
        return {f["id"]: f for f in rep.get("findings", []) if f.get("id")}

    cur, oldm = idmap(current), idmap(old)
    new_ids = sorted(set(cur) - set(oldm))
    resolved_ids = sorted(set(oldm) - set(cur))
    persist_ids = sorted(set(cur) & set(oldm))
    sev_changed = [{"id": i, "from": oldm[i]["severity"], "to": cur[i]["severity"]}
                   for i in persist_ids if oldm[i]["severity"] != cur[i]["severity"]]
    return {
        "compared_against": os.path.abspath(old_path),
        "old_generated_at": old.get("generated_at"),
        "new": [cur[i] for i in new_ids],
        "resolved": [{"id": i, "severity": oldm[i]["severity"], "title": oldm[i]["title"]}
                     for i in resolved_ids],
        "persisting": [cur[i] for i in persist_ids],
        "severity_changed": sev_changed,
    }


def render_markdown(report):
    lines = [
        "# Latency & Stability Diagnostic Report",
        "",
        "Generated: %s  |  Project: %s  |  Tool: v%s (schema v%s)" % (
            report["generated_at"], report["facts"].get("project_dir", ""),
            report.get("tool_version", "?"), report.get("schema_version", "?")),
        "",
        "**Summary:** %d high · %d medium · %d low · %d info" % (
            report["summary"]["high"], report["summary"]["medium"],
            report["summary"]["low"], report["summary"]["info"]),
        "",
        "> %s" % report["note"],
        "",
    ]
    for f in report["findings"]:
        hours = f.get("self_fix_hours")
        hours_txt = " · self-fix ~%s h" % hours if hours else ""
        lines.append("### [%s] %s" % (f["severity"].upper(), f["title"]))
        lines.append("- Finding ID: `%s`%s" % (f.get("id", "?"), hours_txt))
        if f["detail"]:
            lines.append("- %s" % f["detail"])
        if f["advice"]:
            lines.append("- **Advice:** %s" % f["advice"])
        lines.append("")
    cmp_ = report.get("compare")
    if cmp_:
        lines += ["## Comparison with previous report", "",
                  "- Baseline: `%s` (generated %s)" % (
                      cmp_["compared_against"], cmp_.get("old_generated_at") or "unknown"), ""]
        for label, key in (("Resolved", "resolved"), ("New", "new")):
            if cmp_[key]:
                lines.append("**%s:**" % label)
                for r in cmp_[key]:
                    lines.append("- %s `%s` %s" % (label.upper(), r["id"], r["title"]))
                lines.append("")
        if cmp_["severity_changed"]:
            lines.append("**Severity changed:**")
            for s in cmp_["severity_changed"]:
                lines.append("- CHANGED `%s`: %s -> %s" % (s["id"], s["from"], s["to"]))
            lines.append("")
        if cmp_["persisting"]:
            lines.append("**Persisting** (not yet fixed, follow the advice):")
            for p in cmp_["persisting"]:
                lines.append("- `%s` %s" % (p["id"], p["title"]))
            lines.append("")
    return "\n".join(lines)


def build_report(project_dir):
    pip = pip_packages()
    all_findings = []
    facts = {"generated_at": __import__("datetime").datetime.now().isoformat(),
             "project_dir": os.path.abspath(project_dir)}
    stack_findings, stack_facts, code_files = check_stack(project_dir, pip)
    all_findings.extend(stack_findings)
    facts.update(stack_facts)
    for fn in (check_timeouts, check_retry_backoff, check_concurrency,
               check_metrics, check_health, check_queue):
        if fn is check_timeouts:
            f, fa = fn(project_dir, code_files)
        else:
            f, fa = fn(project_dir, code_files)
        all_findings.extend(f)
        facts.update(fa)
    all_findings.sort(key=lambda x: (SEV_RANK.get(x["severity"], 9), x.get("id", "")))
    summary = {s: sum(1 for f in all_findings if f["severity"] == s)
               for s in ("high", "medium", "low", "info")}
    return {
        "report_type": "latency_stability_diagnostic",
        "tool_version": TOOL_VERSION,
        "schema_version": SCHEMA_VERSION,
        "generated_at": facts["generated_at"],
        "summary": summary,
        "findings": all_findings,
        "facts": facts,
        "note": ("This report contains NO secret values and NO file contents — "
                 "only filenames, counts, pattern names and recommendations. "
                 "It is safe to share back for a remediation proposal."),
    }


def main():
    ap = argparse.ArgumentParser(description="Latency & stability diagnostic (read-only)")
    ap.add_argument("project_dir", nargs="?", default=os.getcwd())
    ap.add_argument("--output", default=None,
                    help="Directory for reports (default: <project_dir>/latency_diag_reports)")
    ap.add_argument("--compare", metavar="OLD_REPORT.json",
                    help="Compare with a previous JSON report (new/resolved/persisting)")
    ap.add_argument("--json", action="store_true", help="Also print JSON to stdout")
    args = ap.parse_args()

    report = build_report(args.project_dir)
    if args.compare:
        if not os.path.exists(args.compare):
            print("Compare failed: old report not found: %s" % args.compare)
            sys.exit(2)
        try:
            report["compare"] = compare_reports(report, args.compare)
        except Exception:
            print("Compare failed: old report unreadable (%s)" % type(e).__name__)
            sys.exit(2)

    outdir = args.output or os.path.join(args.project_dir, "latency_diag_reports")
    os.makedirs(outdir, exist_ok=True)
    md_path = os.path.join(outdir, "latency_stability_report.md")
    js_path = os.path.join(outdir, "latency_stability_report.json")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(render_markdown(report))
    with open(js_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    s = report["summary"]
    print("Latency & stability diagnostic complete.")
    print("  high: %d | medium: %d | low: %d | info: %d" % (
        s["high"], s["medium"], s["low"], s["info"]))
    cmp_ = report.get("compare")
    if cmp_:
        print("  compare: %d new | %d resolved | %d persisting" % (
            len(cmp_["new"]), len(cmp_["resolved"]), len(cmp_["persisting"])))
    print("Report: %s" % md_path)
    print("        %s" % js_path)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
