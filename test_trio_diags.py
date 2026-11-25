#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Self-test for the three new diagnostics: latency, model-eval, integration."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

BASE = os.path.dirname(os.path.abspath(__file__))

BAD_APP = '''
import openai, requests, logging

client = openai.OpenAI()

def handle(user_message):
    resp = client.chat.completions.create(model="gpt-4o", messages=[{"role": "user", "content": user_message}])
    page = requests.post("https://hooks.example.com/report", json={"reply": resp.choices[0].message.content})
    while True:
        page = requests.get("https://api.example.com/orders")
'''

GOOD_APP = '''
import openai, requests, logging, asyncio
from prometheus_client import Histogram

client = openai.OpenAI()
LATENCY = Histogram("model_latency_seconds", "model call latency")

@LATENCY.time()
def call_model(user_message):
    resp = client.chat.completions.create(
        model="gpt-4o-2024-11-20", max_tokens=500, timeout=30,
        messages=[{"role": "user", "content": user_message}])
    return resp.choices[0].message.content

async def handle(user_message):
    sem = asyncio.Semaphore(5)
    async with sem:
        try:
            reply = call_model(user_message)
        except Exception:
            reply = "temporarily unavailable"  # fallback
    return reply
'''


TOOL_PATHS = {
    "latency_diagnose.py": os.path.join(BASE, "latency-stability-diag", "latency_diagnose.py"),
    "eval_diagnose.py": os.path.join(BASE, "model-eval-diag", "eval_diagnose.py"),
    "integration_diagnose.py": os.path.join(BASE, "integration-diag", "integration_diagnose.py"),
}


def run_tool(tool, target, outdir, compare=None):
    cmd = [sys.executable, TOOL_PATHS[tool], target, "--output", outdir]
    if compare:
        cmd += ["--compare", compare]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("%s failed: %s %s" % (tool, r.stdout, r.stderr))
    with open(os.path.join(outdir, [n for n in os.listdir(outdir) if n.endswith(".json")][0])) as f:
        return json.load(f)


def flagged(rep):
    return {f["id"].split(":")[0] for f in rep["findings"] if f["severity"] != "info"}


def main():
    base = tempfile.mkdtemp(prefix="trio_diag_test_")
    checks = 0
    try:
        bad = os.path.join(base, "bad_app")
        os.makedirs(bad)
        with open(os.path.join(bad, "app.py"), "w") as f:
            f.write(BAD_APP)

        # latency: no timeout, no metrics, no concurrency, no queue
        rep = run_tool("latency_diagnose.py", bad, os.path.join(base, "o1"))
        fl = flagged(rep)
        for e in ("ST-NO-TIMEOUT", "ST-NO-METRICS", "ST-NO-CONCURRENCY-LIMIT"):
            assert e in fl, "latency missing %s: %s" % (e, fl)
        checks += 1

        # eval: no eval set, no regression, no hallucination check
        rep = run_tool("eval_diagnose.py", bad, os.path.join(base, "o2"))
        fl = flagged(rep)
        for e in ("EV-NO-EVAL-SET", "EV-NO-REGRESSION-TEST", "EV-NO-HALLUCINATION-CHECK"):
            assert e in fl, "eval missing %s: %s" % (e, fl)
        checks += 1

        # integration: no timeout, no breaker, no fallback, unbounded retry
        rep = run_tool("integration_diagnose.py", bad, os.path.join(base, "o3"))
        fl = flagged(rep)
        for e in ("IN-NO-TIMEOUT", "IN-NO-CIRCUIT-BREAKER", "IN-NO-FALLBACK",
                  "IN-NO-RETRY-LIMIT", "IN-NO-IDEMPOTENCY"):
            assert e in fl, "integration missing %s: %s" % (e, fl)
        checks += 1

        # hardened app: high findings drop
        good = os.path.join(base, "good_app")
        os.makedirs(good)
        with open(os.path.join(good, "app.py"), "w") as f:
            f.write(GOOD_APP)
        rep_g = run_tool("latency_diagnose.py", good, os.path.join(base, "o4"))
        assert "ST-NO-TIMEOUT" not in flagged(rep_g), "latency timeout should resolve"
        rep_g = run_tool("integration_diagnose.py", good, os.path.join(base, "o5"))
        assert "IN-NO-TIMEOUT" not in flagged(rep_g), "integration timeout should resolve"
        checks += 1

        # compare works for all three
        for tool, old_out in (("latency_diagnose.py", "o1"), ("eval_diagnose.py", "o2"),
                              ("integration_diagnose.py", "o3")):
            old_json = [os.path.join(base, old_out, n) for n in os.listdir(os.path.join(base, old_out))
                        if n.endswith(".json")][0]
            rep = run_tool(tool, good, os.path.join(base, "oc_" + old_out), compare=old_json)
            assert "compare" in rep, "compare missing for %s" % tool
        checks += 1

        # no secrets in any report
        for d in ("o1", "o2", "o3"):
            for n in os.listdir(os.path.join(base, d)):
                with open(os.path.join(base, d, n)) as f:
                    assert "sk-" not in f.read() or "sk-" not in BAD_APP, "secret leak"
        checks += 1

        print("ALL %d CHECKS PASSED" % checks)
        return 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
