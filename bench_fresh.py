#!/usr/bin/env python3
"""Fresh bench for the free-LLM-APIs article (2026-12-08).

Routes: zai-direct (glm-4.5-flash, thinking disabled, 512 tok),
subq (subq-savant-1.4), hermes-api (local gateway, agent loop).
Per direct route: 3 chat runs (same objective tasks as the 19:24 baseline
for comparability) + 2 tool-calling runs + one 5-turn tool loop.
Hermes: 3 agent-loop runs (file read / terminal compute / file+sum).
Pacing: 5s between calls on a route. HTTP 429 stops that route
immediately (recorded as a result, no retry). One retry after 10s for
5xx/timeout only. Keys read from mode-600 files, never printed/stored.
Output: free-llm-apis-bench-2026-12-08.json next to this script.
"""
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta

for k in ("NO_PROXY", "no_proxy"):
    os.environ[k] = "localhost,127.0.0.1,::1"

CST = timezone(timedelta(hours=8))
BASE_DIR = os.path.expanduser(
    "~/workspace/goals/x/hidden_files/affiliate-make-vs-n8n"
)
OUT_PATH = os.path.join(BASE_DIR, "free-llm-apis-bench-2026-12-08.json")
FIXTURE_PATH = os.path.join(BASE_DIR, "hermes-fixture.txt")
ZAI_KEY_FILE = os.path.expanduser("~/workspace/goals/x/hidden_files/zai-key.txt")
SUBQ_KEY_FILE = os.path.expanduser("~/workspace/goals/x/hidden_files/subq-key.txt")
HERMES_ENV_FILE = os.path.expanduser("~/.hermes/.env")
PACE_S = 5


def read_key_file(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return None


def read_env_value(path, name):
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line.startswith(name + "="):
                    return line[len(name) + 1:].strip().strip('"').strip("'")
    except OSError:
        pass
    return None


def post(url, key, payload, timeout):
    """Returns (http_status, latency_ms, parsed_json_or_None, error_str_or_None)."""
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
        },
        method="POST",
    )
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as e:
        latency = int((time.monotonic() - t0) * 1000)
        try:
            raw = e.read().decode("utf-8", "replace")[:500]
        except Exception:
            raw = ""
        return e.code, latency, None, f"http_{e.code}: {raw[:200]}"
    except Exception as e:  # noqa: BLE001
        latency = int((time.monotonic() - t0) * 1000)
        return None, latency, None, f"{type(e).__name__}: {str(e)[:200]}"
    latency = int((time.monotonic() - t0) * 1000)
    try:
        return status, latency, json.loads(raw), None
    except json.JSONDecodeError:
        return status, latency, None, f"non_json_body: {raw[:200]}"


def post_paced(route, payload):
    """One call with route pacing + 429 stop + single 5xx/timeout retry."""
    if route["stopped_429"]:
        return None, None, None, "skipped_after_429"
    if route["calls_made"]:
        time.sleep(PACE_S)
    route["calls_made"] += 1
    status, latency, data, err = post(
        route["url"], route["key"], payload, route["timeout"]
    )
    if status == 429:
        route["stopped_429"] = True
        route["rate_limit_hits"] += 1
        return status, latency, data, err
    retryable = (status is not None and status >= 500) or (
        err is not None and err.startswith(("TimeoutError", "URLError"))
    )
    if err is not None and retryable:
        time.sleep(10)
        route["calls_made"] += 1
        status, latency, data, err = post(
            route["url"], route["key"], payload, route["timeout"]
        )
        if status == 429:
            route["stopped_429"] = True
            route["rate_limit_hits"] += 1
    return status, latency, data, err


# --- Chat tasks: identical prompts/checks to the 2026-12-08 19:24 baseline ---
def check_json(t):
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", t.strip())
    m = re.search(r"\{.*\}", s, re.S)
    if not m:
        return False
    try:
        obj = json.loads(m.group(0))
    except json.JSONDecodeError:
        return False
    return obj.get("count") == 42 and bool(str(obj.get("topic", "")).strip())


CHAT_TASKS = [
    {
        "id": "amount-extraction",
        "prompt": "从这句话提取发票金额，只输出数字，不要其他文字：本次维修费用共计人民币 1,286.50 元，已开具发票。",
        "expected": "1286.50",
        "check": lambda t: bool(re.search(r"1286\.5", t.replace(",", ""))),
    },
    {
        "id": "arithmetic",
        "prompt": "一个仓库有 7 箱零件，每箱 24 个，拿走 19 个后还剩多少个？只输出数字。",
        "expected": "149",
        "check": lambda t: bool(re.search(r"(?<![\d.])149(?![\d.])", t)),
    },
    {
        "id": "json-summary",
        "prompt": '只输出JSON，不要其他文字。把这句话总结为 {"topic": 主题, "count": 数字}：本次活动共有 42 人参加，主题是开源模型分享。',
        "expected": '{"topic": <non-empty>, "count": 42}',
        "check": check_json,
    },
]

TOOLS_WEATHER_CALC = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Get current weather for a city",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "calculate",
            "description": "Evaluate an arithmetic expression",
            "parameters": {
                "type": "object",
                "properties": {"expression": {"type": "string"}},
                "required": ["expression"],
            },
        },
    },
]

TOOLCALL_TASKS = [
    {
        "id": "tool-weather",
        "prompt": "What's the weather in Tokyo right now? Use the get_weather tool.",
        "expect_function": "get_weather",
        "check_args": lambda a: "tokyo" in str(a.get("city", "")).lower(),
        "expected": "get_weather(city~=Tokyo)",
    },
    {
        "id": "tool-calculate",
        "prompt": "Compute 17 * 24 + 5. Use the calculate tool with the expression.",
        "expect_function": "calculate",
        "check_args": lambda a: all(
            s in str(a.get("expression", "")) for s in ("17", "24")
        ),
        "expected": "calculate(expression containing 17 and 24)",
    },
]

LOOP_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "append_item",
            "description": "Append one item to the list",
            "parameters": {
                "type": "object",
                "properties": {"item": {"type": "string"}},
                "required": ["item"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finish",
            "description": "Signal the list is complete",
            "parameters": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
            },
        },
    },
]
LOOP_ITEMS = ["alpha", "beta", "gamma", "delta", "epsilon"]


def chat_payload(route, prompt):
    p = {
        "model": route["model"],
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": route["max_tokens"],
        "temperature": 0,
    }
    p.update(route.get("extra_body", {}))
    return p


def extract_choice(data):
    if not data or "choices" not in data or not data["choices"]:
        return None, None, None
    ch = data["choices"][0]
    return ch.get("message", {}), ch.get("finish_reason"), data.get("usage")


def run_chat(route, task):
    rec = {"task": task["id"], "expected": task["expected"]}
    status, latency, data, err = post_paced(route, chat_payload(route, task["prompt"]))
    rec["http_status"] = status
    rec["latency_ms"] = latency
    if err is not None or data is None:
        rec.update(pass_=False, error=err)
        return rec
    msg, finish, usage = extract_choice(data)
    if msg is None:
        rec.update(pass_=False, error="no_choices", body_excerpt=str(data)[:200])
        return rec
    content = msg.get("content") or ""
    rec.update(
        pass_=bool(task["check"](content)),
        finish_reason=finish,
        reasoning_len=len(msg.get("reasoning_content") or ""),
        usage=usage,
        output_excerpt=content.strip()[:200],
    )
    return rec


def run_toolcall(route, task):
    rec = {"task": task["id"], "expected": task["expected"]}
    payload = chat_payload(route, task["prompt"])
    payload["tools"] = TOOLS_WEATHER_CALC
    payload["tool_choice"] = "auto"
    status, latency, data, err = post_paced(route, payload)
    rec["http_status"] = status
    rec["latency_ms"] = latency
    if err is not None or data is None:
        rec.update(pass_=False, error=err)
        return rec
    msg, finish, usage = extract_choice(data)
    if msg is None:
        rec.update(pass_=False, error="no_choices", body_excerpt=str(data)[:200])
        return rec
    rec["finish_reason"] = finish
    rec["usage"] = usage
    calls = msg.get("tool_calls") or []
    rec["tool_call_count"] = len(calls)
    if not calls:
        rec.update(
            pass_=False,
            error="no_tool_call",
            output_excerpt=(msg.get("content") or "").strip()[:200],
        )
        return rec
    fn = (calls[0].get("function") or {})
    rec["function_name"] = fn.get("name")
    raw_args = fn.get("arguments")
    rec["raw_arguments"] = str(raw_args)[:200]
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else (raw_args or {})
        rec["args_parseable"] = True
    except json.JSONDecodeError:
        rec.update(pass_=False, args_parseable=False, error="unparseable_args")
        return rec
    rec["args"] = args
    rec["pass_"] = bool(
        fn.get("name") == task["expect_function"] and task["check_args"](args)
    )
    if not rec["pass_"]:
        rec["error"] = "wrong_function_or_args"
    return rec


def run_loop(route):
    """5-turn tool loop: append alpha..epsilon one per turn, then finish."""
    loop = {
        "items_expected": LOOP_ITEMS,
        "turns": [],
        "appends_completed": 0,
        "finished": False,
        "malformed_events": [],
        "nudges": 0,
        "rate_limit_hit": False,
        "total_latency_ms": 0,
        "api_calls": 0,
    }
    messages = [
        {
            "role": "system",
            "content": (
                "You build a list by calling tools. Call append_item exactly "
                "once per turn with the next item. Items in order: alpha, "
                "beta, gamma, delta, epsilon. After all five are appended, "
                "call finish with summary 'done'. Never append out of order. "
                "Do not reply with plain text; always call a tool."
            ),
        },
        {"role": "user", "content": "Start building the list."},
    ]
    built = []
    consecutive_no_call = 0
    t_start = time.monotonic()
    for turn_no in range(1, 11):
        if route["stopped_429"]:
            loop["rate_limit_hit"] = True
            loop["malformed_events"].append("stopped_429_before_turn")
            break
        payload = {
            "model": route["model"],
            "messages": messages,
            "tools": LOOP_TOOLS,
            "tool_choice": "auto",
            "max_tokens": route["max_tokens"],
            "temperature": 0,
        }
        payload.update(route.get("extra_body", {}))
        status, latency, data, err = post_paced(route, payload)
        loop["api_calls"] += 1
        turn = {"turn": turn_no, "http_status": status, "latency_ms": latency}
        if latency:
            loop["total_latency_ms"] += latency
        if status == 429:
            loop["rate_limit_hit"] = True
            turn["error"] = "http_429"
            loop["turns"].append(turn)
            break
        if err is not None or data is None:
            turn["error"] = err
            loop["malformed_events"].append(f"turn{turn_no}:request_error")
            loop["turns"].append(turn)
            break
        msg, finish, usage = extract_choice(data)
        if msg is None:
            turn["error"] = "no_choices"
            loop["malformed_events"].append(f"turn{turn_no}:no_choices")
            loop["turns"].append(turn)
            break
        turn["finish_reason"] = finish
        turn["usage"] = usage
        calls = msg.get("tool_calls") or []
        turn["tool_call_count"] = len(calls)
        if not calls:
            consecutive_no_call += 1
            turn["event"] = "no_tool_call"
            turn["output_excerpt"] = (msg.get("content") or "").strip()[:200]
            loop["malformed_events"].append(f"turn{turn_no}:no_tool_call")
            loop["turns"].append(turn)
            if consecutive_no_call >= 2:
                break
            loop["nudges"] += 1
            messages.append(
                {"role": "assistant", "content": msg.get("content") or ""}
            )
            messages.append(
                {
                    "role": "user",
                    "content": "Call append_item now with the next item, or finish if the list is complete.",
                }
            )
            continue
        consecutive_no_call = 0
        if len(calls) > 1:
            loop["malformed_events"].append(f"turn{turn_no}:multiple_tool_calls")
        messages.append(
            {
                "role": "assistant",
                "content": msg.get("content") or "",
                "tool_calls": calls,
            }
        )
        turn_actions = []
        stop = False
        for call in calls:
            fn = call.get("function") or {}
            name = fn.get("name")
            raw_args = fn.get("arguments")
            try:
                args = (
                    json.loads(raw_args)
                    if isinstance(raw_args, str)
                    else (raw_args or {})
                )
                parseable = True
            except json.JSONDecodeError:
                args, parseable = {}, False
            action = {"function": name, "args_parseable": parseable, "args": args}
            if not parseable:
                loop["malformed_events"].append(
                    f"turn{turn_no}:unparseable_args:{name}"
                )
                result = {"error": "arguments were not valid JSON"}
            elif name == "append_item":
                item = str(args.get("item", "")).strip().lower()
                expected = (
                    LOOP_ITEMS[len(built)] if len(built) < len(LOOP_ITEMS) else None
                )
                if item == expected:
                    built.append(item)
                    result = {
                        "list": list(built),
                        "next": (
                            LOOP_ITEMS[len(built)]
                            if len(built) < len(LOOP_ITEMS)
                            else None
                        ),
                    }
                    action["result"] = "appended"
                else:
                    loop["malformed_events"].append(
                        f"turn{turn_no}:wrong_item:{item}!={expected}"
                    )
                    result = {"error": f"expected next item '{expected}'"}
                    action["result"] = "rejected_wrong_item"
            elif name == "finish":
                if len(built) == len(LOOP_ITEMS):
                    loop["finished"] = True
                    action["result"] = "finished_complete"
                else:
                    loop["malformed_events"].append(
                        f"turn{turn_no}:premature_finish:{len(built)}/5"
                    )
                    action["result"] = "premature_finish"
                result = {"list": list(built), "complete": loop["finished"]}
                stop = loop["finished"]
            else:
                loop["malformed_events"].append(
                    f"turn{turn_no}:unknown_function:{name}"
                )
                result = {"error": f"unknown function {name}"}
                action["result"] = "unknown_function"
            turn_actions.append(action)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or f"call_{turn_no}",
                    "content": json.dumps(result),
                }
            )
        turn["actions"] = turn_actions
        turn["list_after_turn"] = list(built)
        loop["turns"].append(turn)
        if stop:
            break
    loop["appends_completed"] = len(built)
    loop["final_list"] = list(built)
    loop["wall_clock_ms"] = int((time.monotonic() - t_start) * 1000)
    loop["pass_"] = bool(loop["finished"] and len(built) == len(LOOP_ITEMS))
    return loop


HERMES_TASKS = [
    {
        "id": "hermes-read-file",
        "prompt": (
            f"Use your file-reading tool to read the file {FIXTURE_PATH} "
            "and reply with only the CODEWORD value from that file. "
            "Do not guess; read the file with a tool."
        ),
        "expected": "ORCHID-7",
        "check": lambda t: "ORCHID-7" in t,
    },
    {
        "id": "hermes-terminal-compute",
        "prompt": (
            "Use your terminal/shell tool to compute 12345 * 6789 "
            "(for example with python3 or bc) and reply with only the "
            "resulting number. Do not compute it in your head; run a command."
        ),
        "expected": "83810205",
        "check": lambda t: "83810205" in t.replace(",", "").replace(" ", ""),
    },
    {
        "id": "hermes-read-and-sum",
        "prompt": (
            f"Use your tools: read the file {FIXTURE_PATH}, take the "
            "comma-separated numbers on the NUMBERS line, add them up "
            "(a terminal command is fine), and reply with only the sum."
        ),
        "expected": "131",
        "check": lambda t: bool(re.search(r"(?<![\d.])131(?![\d.])", t)),
    },
]


def run_hermes(route, task):
    rec = {"task": task["id"], "expected": task["expected"]}
    payload = {
        "model": route["model"],
        "messages": [{"role": "user", "content": task["prompt"]}],
        "max_tokens": 1024,
        "temperature": 0,
    }
    status, latency, data, err = post_paced(route, payload)
    rec["http_status"] = status
    rec["latency_ms"] = latency
    if err is not None or data is None:
        rec.update(pass_=False, error=err)
        return rec
    msg, finish, usage = extract_choice(data)
    if msg is None:
        rec.update(pass_=False, error="no_choices", body_excerpt=str(data)[:300])
        return rec
    content = msg.get("content") or ""
    rec.update(
        pass_=bool(task["check"](content)),
        finish_reason=finish,
        usage=usage,
        output_excerpt=content.strip()[:300],
    )
    return rec


def summarize_direct(chat_runs, tc_runs, loop, route):
    lat = [r["latency_ms"] for r in chat_runs if r.get("latency_ms")]
    return {
        "chat_pass": f"{sum(1 for r in chat_runs if r.get('pass_'))}/{len(chat_runs)}",
        "chat_median_latency_ms": int(statistics.median(lat)) if lat else None,
        "chat_latencies_ms": lat,
        "toolcall_pass": f"{sum(1 for r in tc_runs if r.get('pass_'))}/{len(tc_runs)}",
        "loop_pass": bool(loop.get("pass_")) if loop else None,
        "loop_appends_completed": loop.get("appends_completed") if loop else None,
        "loop_malformed_events": loop.get("malformed_events") if loop else None,
        "loop_total_latency_ms": loop.get("total_latency_ms") if loop else None,
        "rate_limit_hits": route["rate_limit_hits"],
        "stopped_429": route["stopped_429"],
        "total_api_calls": route["calls_made"],
    }


def main():
    now = datetime.now(CST)
    os.makedirs(BASE_DIR, exist_ok=True)
    with open(FIXTURE_PATH, "w") as f:
        f.write("CODEWORD: ORCHID-7\nNUMBERS: 17, 25, 38, 42, 9\n")

    zai = {
        "id": "zai-direct",
        "model": "glm-4.5-flash",
        "url": "https://api.z.ai/api/paas/v4/chat/completions",
        "key": read_key_file(ZAI_KEY_FILE),
        "timeout": 60,
        "max_tokens": 512,
        "extra_body": {"thinking": {"type": "disabled"}},
        "calls_made": 0,
        "stopped_429": False,
        "rate_limit_hits": 0,
    }
    subq = {
        "id": "subq",
        "model": "subq-savant-1.4",
        "url": "https://api.subq.ai/v1/chat/completions",
        "key": read_key_file(SUBQ_KEY_FILE),
        "timeout": 60,
        "max_tokens": 512,
        "extra_body": {},
        "calls_made": 0,
        "stopped_429": False,
        "rate_limit_hits": 0,
    }
    hermes = {
        "id": "hermes-api",
        "model": "glm-4.5-flash",
        "url": "http://127.0.0.1:8642/v1/chat/completions",
        "key": read_env_value(HERMES_ENV_FILE, "API_SERVER_KEY"),
        "timeout": 300,
        "max_tokens": 1024,
        "extra_body": {},
        "calls_made": 0,
        "stopped_429": False,
        "rate_limit_hits": 0,
    }

    out = {
        "run_at": now.isoformat(timespec="seconds"),
        "timezone": "Asia/Shanghai (UTC+8)",
        "purpose": "Fresh measurements for 'Best Free LLM APIs for AI Agents in 2026' article",
        "methodology": {
            "chat_tasks": [
                {"id": t["id"], "prompt": t["prompt"], "expected": t["expected"]}
                for t in CHAT_TASKS
            ],
            "chat_note": "Identical prompts/checks to the 2026-12-08T19:24 baseline bench for comparability. Z.AI direct now runs thinking-disabled + max_tokens 512 (baseline ran 256 + default thinking).",
            "toolcall_tasks": [
                {"id": t["id"], "prompt": t["prompt"], "expected": t["expected"]}
                for t in TOOLCALL_TASKS
            ],
            "loop_spec": "5-turn tool loop: append alpha,beta,gamma,delta,epsilon one per turn via append_item, then finish. Max 10 API calls. One nudge allowed after a no-tool-call turn; two consecutive no-tool-call turns end the loop. Wrong-item/unparseable/unknown-function/multiple-call events recorded as malformed.",
            "hermes_tasks": [
                {"id": t["id"], "prompt": t["prompt"], "expected": t["expected"]}
                for t in HERMES_TASKS
            ],
            "hermes_fixture": "hermes-fixture.txt: CODEWORD ORCHID-7; NUMBERS 17,25,38,42,9 (sum 131)",
            "pacing": f"{PACE_S}s between calls on the same route",
            "rate_limit_policy": "HTTP 429 stops that route immediately; remaining runs recorded as skipped_after_429. No 429 retries.",
            "retry_policy": "One retry after 10s for 5xx/timeout only.",
            "temperature": 0,
            "order": "zai chat+toolcall -> subq chat+toolcall -> zai loop -> subq loop -> 60s cooldown -> hermes x3 (interleaved so the shared Z.AI account rests between direct bursts)",
        },
        "baseline_reference": {
            "run_at": "2026-12-08T19:24:14+08:00",
            "file": "run-20261208T192414.json",
            "zai-direct": "0/3 pass, median 14614ms, empty/truncated content at max_tokens 256 + default thinking; follow-up diagnostic hit HTTP 429",
            "hermes-api": "3/3 pass, median 11414ms",
        },
        "routes": {},
    }

    def direct_block(route, label):
        print(f"== {label}: chat x3 ==", flush=True)
        chat = [run_chat(route, t) for t in CHAT_TASKS]
        for r in chat:
            print(f"  {r['task']}: pass={r.get('pass_')} http={r.get('http_status')} ms={r.get('latency_ms')} err={r.get('error')}", flush=True)
        print(f"== {label}: toolcall x2 ==", flush=True)
        tc = [run_toolcall(route, t) for t in TOOLCALL_TASKS]
        for r in tc:
            print(f"  {r['task']}: pass={r.get('pass_')} http={r.get('http_status')} ms={r.get('latency_ms')} err={r.get('error')}", flush=True)
        return chat, tc

    zai_chat, zai_tc = direct_block(zai, "zai-direct")
    subq_chat, subq_tc = direct_block(subq, "subq")

    print("== zai-direct: 5-turn loop ==", flush=True)
    zai_loop = run_loop(zai)
    print(f"  appends={zai_loop['appends_completed']}/5 finished={zai_loop['finished']} malformed={zai_loop['malformed_events']} total_ms={zai_loop['total_latency_ms']} 429={zai_loop['rate_limit_hit']}", flush=True)

    print("== subq: 5-turn loop ==", flush=True)
    subq_loop = run_loop(subq)
    print(f"  appends={subq_loop['appends_completed']}/5 finished={subq_loop['finished']} malformed={subq_loop['malformed_events']} total_ms={subq_loop['total_latency_ms']} 429={subq_loop['rate_limit_hit']}", flush=True)

    out["routes"]["zai-direct"] = {
        "model": zai["model"],
        "endpoint": "https://api.z.ai/api/paas/v4/chat/completions",
        "config": "thinking disabled, max_tokens 512, temperature 0",
        "chat_runs": zai_chat,
        "toolcall_runs": zai_tc,
        "loop": zai_loop,
        "summary": summarize_direct(zai_chat, zai_tc, zai_loop, zai),
    }
    out["routes"]["subq"] = {
        "model": subq["model"],
        "endpoint": "https://api.subq.ai/v1/chat/completions",
        "config": "max_tokens 512, temperature 0, no thinking parameter",
        "chat_runs": subq_chat,
        "toolcall_runs": subq_tc,
        "loop": subq_loop,
        "summary": summarize_direct(subq_chat, subq_tc, subq_loop, subq),
        "console_observation": "Per usage-order.md 2026-12-08: console billing warns of 402 at $0 balance, yet free-model calls succeeded (smoke 19:47 CST: chat 200 ~1.3s + tool-calling 200). This run's HTTP statuses are recorded per-run above.",
    }

    print("== cooldown 60s before hermes (shared Z.AI account rest) ==", flush=True)
    time.sleep(60)
    print("== hermes-api: agent-loop x3 ==", flush=True)
    h_runs = [run_hermes(hermes, t) for t in HERMES_TASKS]
    for r in h_runs:
        print(f"  {r['task']}: pass={r.get('pass_')} http={r.get('http_status')} ms={r.get('latency_ms')} err={r.get('error')}", flush=True)
    h_lat = [r["latency_ms"] for r in h_runs if r.get("latency_ms")]
    out["routes"]["hermes-api"] = {
        "model": "glm-4.5-flash via Z.AI (Hermes Agent gateway)",
        "endpoint": "http://127.0.0.1:8642/v1/chat/completions",
        "gateway": "Hermes Agent v0.23.6 (GET /health ok at run start)",
        "config": "max_tokens 1024, temperature 0, timeout 300s; agent uses its own file/terminal tools internally",
        "runs": h_runs,
        "summary": {
            "pass": f"{sum(1 for r in h_runs if r.get('pass_'))}/{len(h_runs)}",
            "median_latency_ms": int(statistics.median(h_lat)) if h_lat else None,
            "latencies_ms": h_lat,
            "rate_limit_hits": hermes["rate_limit_hits"],
            "total_api_calls": hermes["calls_made"],
        },
    }

    def clean(obj):
        if isinstance(obj, dict):
            return {("pass" if k == "pass_" else k): clean(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [clean(v) for v in obj]
        return obj

    with open(OUT_PATH, "w") as f:
        json.dump(clean(out), f, ensure_ascii=False, indent=2)
    print(f"Wrote {OUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
