#!/usr/bin/env python3
"""Follow-up bench blocks for the free-LLM-APIs article.

Mode subq: re-run SubQ with provider-valid config (temperature 1 is
mandatory on Savant; max_tokens 4096 so always-on reasoning is not
truncated). The first run's temperature-0 calls all returned HTTP 400;
those stay in the JSON as config-error evidence.

Mode zai-probe: post-429 recovery probe for Z.AI direct (json-summary
retry + toolcall x2 + 5-turn loop), pacing 10s, stop on 429. Run only
after a genuine cooldown; results labeled attempt_2 with timestamps.

Both modes merge into free-llm-apis-bench-2026-12-08.json.
Keys read from mode-600 files, never printed.
"""
import json
import os
import statistics
import sys
import time
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench_fresh as bf

CST = timezone(timedelta(hours=8))
OUT_PATH = bf.OUT_PATH


def load_out():
    with open(OUT_PATH) as f:
        return json.load(f)


def save_out(out):
    with open(OUT_PATH, "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)


def clean(obj):
    if isinstance(obj, dict):
        return {("pass" if k == "pass_" else k): clean(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    return obj


def subq_mode():
    bf.PACE_S = 5
    route = {
        "id": "subq",
        "model": "subq-savant-1.4",
        "url": "https://api.subq.ai/v1/chat/completions",
        "key": bf.read_key_file(bf.SUBQ_KEY_FILE),
        "timeout": 120,
        "max_tokens": 4096,
        "extra_body": {},
        "calls_made": 0,
        "stopped_429": False,
        "rate_limit_hits": 0,
    }
    # Savant rejects any temperature != 1 (HTTP 400); patch payload builders.
    orig_chat_payload = bf.chat_payload

    def subq_payload(rt, prompt):
        p = orig_chat_payload(rt, prompt)
        p["temperature"] = 1
        return p

    bf.chat_payload = subq_payload
    orig_run_loop = bf.run_loop

    def subq_loop(rt):
        # run_loop builds its own payload with temperature 0; wrap post_paced
        # to rewrite temperature for this route.
        orig_post_paced = bf.post_paced

        def patched(r, payload):
            payload = dict(payload)
            payload["temperature"] = 1
            return orig_post_paced(r, payload)

        bf.post_paced = patched
        try:
            return orig_run_loop(rt)
        finally:
            bf.post_paced = orig_post_paced

    print("== subq corrected: chat x3 (temperature 1, max_tokens 4096) ==", flush=True)
    chat = [bf.run_chat(route, t) for t in bf.CHAT_TASKS]
    for r in chat:
        print(f"  {r['task']}: pass={r.get('pass_')} http={r.get('http_status')} ms={r.get('latency_ms')} err={r.get('error')} out={r.get('output_excerpt','')[:80]!r}", flush=True)
    print("== subq corrected: toolcall x2 ==", flush=True)
    tc = [bf.run_toolcall(route, t) for t in bf.TOOLCALL_TASKS]
    for r in tc:
        print(f"  {r['task']}: pass={r.get('pass_')} http={r.get('http_status')} ms={r.get('latency_ms')} err={r.get('error')}", flush=True)
    print("== subq corrected: 5-turn loop ==", flush=True)
    loop = subq_loop(route)
    print(f"  appends={loop['appends_completed']}/5 finished={loop['finished']} malformed={loop['malformed_events']} total_ms={loop['total_latency_ms']} 429={loop['rate_limit_hit']}", flush=True)

    out = load_out()
    block = {
        "ran_at": datetime.now(CST).isoformat(timespec="seconds"),
        "config": "temperature 1 (provider-mandatory; any other value returns HTTP 400), max_tokens 4096, reasoning default (high, always on), timeout 120s",
        "why_rerun": "First run sent temperature 0; all 6 calls returned HTTP 400 unsupported_value. That was a client config error against a documented provider constraint, not a provider outage. First-run records kept under routes.subq.",
        "chat_runs": chat,
        "toolcall_runs": tc,
        "loop": loop,
        "summary": bf.summarize_direct(chat, tc, loop, route),
    }
    out["routes"]["subq"]["corrected_rerun"] = clean(block)
    save_out(out)
    print(f"Merged subq corrected_rerun into {OUT_PATH}")
    return 0


def zai_probe_mode():
    bf.PACE_S = 10
    route = {
        "id": "zai-direct",
        "model": "glm-4.5-flash",
        "url": "https://api.z.ai/api/paas/v4/chat/completions",
        "key": bf.read_key_file(bf.ZAI_KEY_FILE),
        "timeout": 60,
        "max_tokens": 512,
        "extra_body": {"thinking": {"type": "disabled"}},
        "calls_made": 0,
        "stopped_429": False,
        "rate_limit_hits": 0,
    }
    print("== zai probe (attempt 2, post-429 cooldown): json-summary retry ==", flush=True)
    json_task = [t for t in bf.CHAT_TASKS if t["id"] == "json-summary"][0]
    chat_retry = [bf.run_chat(route, json_task)]
    for r in chat_retry:
        print(f"  {r['task']}: pass={r.get('pass_')} http={r.get('http_status')} ms={r.get('latency_ms')} err={r.get('error')} out={r.get('output_excerpt','')[:80]!r}", flush=True)
    print("== zai probe: toolcall x2 ==", flush=True)
    tc = [bf.run_toolcall(route, t) for t in bf.TOOLCALL_TASKS]
    for r in tc:
        print(f"  {r['task']}: pass={r.get('pass_')} http={r.get('http_status')} ms={r.get('latency_ms')} err={r.get('error')}", flush=True)
    print("== zai probe: 5-turn loop ==", flush=True)
    loop = bf.run_loop(route)
    print(f"  appends={loop['appends_completed']}/5 finished={loop['finished']} malformed={loop['malformed_events']} total_ms={loop['total_latency_ms']} 429={loop['rate_limit_hit']}", flush=True)

    out = load_out()
    block = {
        "ran_at": datetime.now(CST).isoformat(timespec="seconds"),
        "config": "thinking disabled, max_tokens 512, temperature 0, pacing 10s, stop on 429",
        "why": "Attempt 1 hit HTTP 429 (code 1305, service overloaded) on the 3rd call; route stopped per policy, toolcall+loop unmeasured. This probe ran after a cooldown to complete the tool-calling and loop measurements. Attempt-1 results stand as the rate-limit evidence.",
        "chat_retry_runs": chat_retry,
        "toolcall_runs": tc,
        "loop": loop,
        "summary": {
            "toolcall_pass": f"{sum(1 for r in tc if r.get('pass_'))}/{len(tc)}",
            "loop_pass": bool(loop.get("pass_")),
            "loop_appends_completed": loop.get("appends_completed"),
            "loop_malformed_events": loop.get("malformed_events"),
            "loop_total_latency_ms": loop.get("total_latency_ms"),
            "rate_limit_hits": route["rate_limit_hits"],
            "total_api_calls": route["calls_made"],
        },
    }
    out["routes"]["zai-direct"]["recovery_probe_attempt_2"] = clean(block)
    save_out(out)
    print(f"Merged zai recovery_probe_attempt_2 into {OUT_PATH}")
    return 0


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "subq":
        sys.exit(subq_mode())
    if mode == "zai-probe":
        sys.exit(zai_probe_mode())
    print("usage: bench_followup.py subq|zai-probe")
    sys.exit(2)
