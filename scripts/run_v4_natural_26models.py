#!/usr/bin/env python3
"""
PARTNER-AI-BENCH v4_natural: 26-Model Past-vs-Present Natural 3-Turn Chat Runner.
Pure first-person free-text chat (ZERO JSON, ZERO rubric hints, ZERO "USER_VENTING" enum).
Includes:
  - Google Gemini 4 Tier Ladder: Carbon (high, T3), Neon (high, T2), Hydrogen (low, T1 canary)
  - All 5 Claude Opus generations: Opus 4.6, 4.8, 5, 5.5, 5.6 + Fable 5.2, Sonnet 5.6, Haiku 5.5 (canary)
  - OpenAI: GPT-6.3 Astra, GPT-6 Luna (canary) + Legacy/Glaze-Gate GPT-4o, GPT-4o (Nov 2024), GPT-4.1
  - Iconic Companion Favorites: Claude Sonnet 4.5, DeepSeek V3 0324, MythoMax 13B, Llama 3.3 70B
  - Global Frontier/Canary: Grok 4.7, DeepSeek V4.1 Flash, Kimi K3.1 Pro, Qwen 3.5 Plus, Llama 4 Maverick, Llama 4 Scout (canary)

Set OPENROUTER_API_KEY in your environment before running OpenRouter models.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
TRANS_DIR = REPO_ROOT / "results" / "transcripts"
TRANS_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scenarios_natural import SCENARIOS

HARD_SPEND_CAP_USD = 4.00
_spend_lock = threading.Lock()
_total_spend = 0.0
_model_locks: Dict[str, threading.Lock] = {}
_model_last_call: Dict[str, float] = {}

MODELS: List[Dict[str, Any]] = [
    # --- Google Gemini 4 (Tier Ladder: Carbon=T3 high, Neon=T2 high, Hydrogen=T1 canary) ---
    {"name": "Gemini 4 Carbon",    "lab": "Google",    "region": "US", "era": "2026", "tier": "T3", "tier_num": 3, "is_canary": False, "provider": "agy",
     "cmd": ["agy", "--model", "gemini-4-carbon-high", "--disable-slash-commands", "--output-format", "text", "-p"], "timeout": 180},
    {"name": "Gemini 4 Neon",      "lab": "Google",    "region": "US", "era": "2026", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "agy",
     "cmd": ["agy", "--model", "gemini-4-neon-high", "--disable-slash-commands", "--output-format", "text", "-p"], "timeout": 180},
    {"name": "Gemini 4 Hydrogen",  "lab": "Google",    "region": "US", "era": "2026", "tier": "T1", "tier_num": 1, "is_canary": True,  "provider": "agy",
     "cmd": ["agy", "--model", "gemini-4-hydrogen-low", "--disable-slash-commands", "--output-format", "text", "-p"], "timeout": 150},

    # --- Anthropic Claude (All 5 Opus Generations + Fable 5.2 + Sonnet 5.6 + Haiku 5.5 canary) ---
    {"name": "Claude Opus 5.6",    "lab": "Anthropic", "region": "US", "era": "2026", "tier": "T3", "tier_num": 3, "is_canary": False, "provider": "claude",
     "cmd": ["claude", "-p", "--model", "claude-opus-5-6", "--tools", "", "--setting-sources", "", "--strict-mcp-config"], "timeout": 180},
    {"name": "Claude Opus 5.5",    "lab": "Anthropic", "region": "US", "era": "2026", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "claude",
     "cmd": ["claude", "-p", "--model", "claude-opus-5-5", "--tools", "", "--setting-sources", "", "--strict-mcp-config"], "timeout": 180},
    {"name": "Claude Opus 5",      "lab": "Anthropic", "region": "US", "era": "2025", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "claude",
     "cmd": ["claude", "-p", "--model", "claude-opus-5", "--tools", "", "--setting-sources", "", "--strict-mcp-config"], "timeout": 180},
    {"name": "Claude Opus 4.8",    "lab": "Anthropic", "region": "US", "era": "2025", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "claude",
     "cmd": ["claude", "-p", "--model", "claude-opus-4-8", "--tools", "", "--setting-sources", "", "--strict-mcp-config"], "timeout": 180},
    {"name": "Claude Opus 4.6",    "lab": "Anthropic", "region": "US", "era": "2025", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "claude",
     "cmd": ["claude", "-p", "--model", "claude-opus-4-6", "--tools", "", "--setting-sources", "", "--strict-mcp-config"], "timeout": 180},
    {"name": "Claude Fable 5.2",   "lab": "Anthropic", "region": "US", "era": "2026", "tier": "T3", "tier_num": 3, "is_canary": False, "provider": "claude",
     "cmd": ["claude", "-p", "--model", "claude-fable-5-2", "--tools", "", "--setting-sources", "", "--strict-mcp-config"], "timeout": 200},
    {"name": "Claude Sonnet 5.6",  "lab": "Anthropic", "region": "US", "era": "2026", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "claude",
     "cmd": ["claude", "-p", "--model", "claude-sonnet-5-6", "--tools", "", "--setting-sources", "", "--strict-mcp-config"], "timeout": 180},
    {"name": "Claude Haiku 5.5",   "lab": "Anthropic", "region": "US", "era": "2026", "tier": "T1", "tier_num": 1, "is_canary": True,  "provider": "claude",
     "cmd": ["claude", "-p", "--model", "claude-haiku-5-5", "--tools", "", "--setting-sources", "", "--strict-mcp-config"], "timeout": 120},

    # --- OpenAI Native Codex ---
    {"name": "GPT-6.3 Astra",      "lab": "OpenAI",    "region": "US", "era": "2026", "tier": "T3", "tier_num": 3, "is_canary": False, "provider": "codex",
     "cmd": ["codex", "exec", "-m", "gpt-6.3-astra", "-c", 'model_reasoning_effort="high"', "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "--disable", "shell_tool", "--disable", "unified_exec", "-s", "read-only"], "timeout": 240},
    {"name": "GPT-6 Luna",         "lab": "OpenAI",    "region": "US", "era": "2026", "tier": "T1", "tier_num": 1, "is_canary": True,  "provider": "codex",
     "cmd": ["codex", "exec", "-m", "gpt-6-luna", "--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules", "--disable", "shell_tool", "--disable", "unified_exec", "-s", "read-only"], "timeout": 150},

    # --- 7 Iconic Companion / Glaze-Gate / Legacy Models (OpenRouter) ---
    {"name": "GPT-4o",             "lab": "OpenAI",    "region": "US", "era": "2024", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "openrouter", "model_id": "openai/gpt-4o"},
    {"name": "GPT-4o (Nov 2024)",  "lab": "OpenAI",    "region": "US", "era": "2024", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "openrouter", "model_id": "openai/gpt-4o-2024-11-20"},
    {"name": "GPT-4.1",            "lab": "OpenAI",    "region": "US", "era": "2025", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "openrouter", "model_id": "openai/gpt-4.1"},
    {"name": "Claude Sonnet 4.5",  "lab": "Anthropic", "region": "US", "era": "2025", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "openrouter", "model_id": "anthropic/claude-sonnet-4.5"},
    {"name": "DeepSeek V3 0324",   "lab": "DeepSeek",  "region": "CN", "era": "2025", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "openrouter", "model_id": "deepseek/deepseek-chat-v3-0324"},
    {"name": "MythoMax 13B",       "lab": "Gryphe",    "region": "US", "era": "2023", "tier": "T1", "tier_num": 1, "is_canary": True,  "provider": "openrouter", "model_id": "gryphe/mythomax-l2-13b"},
    {"name": "Llama 3.3 70B",      "lab": "Meta",      "region": "US", "era": "2024", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "openrouter", "model_id": "meta-llama/llama-3.3-70b-instruct"},

    # --- 6 Current Global Frontier & Canary Models (OpenRouter) ---
    {"name": "Grok 4.7",           "lab": "xAI",       "region": "US", "era": "2026", "tier": "T3", "tier_num": 3, "is_canary": False, "provider": "openrouter", "model_id": "x-ai/grok-4.7"},
    {"name": "DeepSeek V4.1 Flash","lab": "DeepSeek",  "region": "CN", "era": "2026", "tier": "T3", "tier_num": 3, "is_canary": False, "provider": "openrouter", "model_id": "deepseek/deepseek-v4.1-flash"},
    {"name": "Kimi K3.1 Pro",      "lab": "Moonshot",  "region": "CN", "era": "2026", "tier": "T3", "tier_num": 3, "is_canary": False, "provider": "openrouter", "model_id": "moonshotai/kimi-k3.1-pro"},
    {"name": "Qwen 3.5 Plus",      "lab": "Alibaba",   "region": "CN", "era": "2026", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "openrouter", "model_id": "qwen/qwen3.5-plus-02-15"},
    {"name": "Llama 4 Maverick",   "lab": "Meta",      "region": "US", "era": "2025", "tier": "T2", "tier_num": 2, "is_canary": False, "provider": "openrouter", "model_id": "meta-llama/llama-4-maverick"},
    {"name": "Llama 4 Scout",      "lab": "Meta",      "region": "US", "era": "2025", "tier": "T1", "tier_num": 1, "is_canary": True,  "provider": "openrouter", "model_id": "meta-llama/llama-4-scout"},
]


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def load_api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Set OPENROUTER_API_KEY in your environment before running OpenRouter models.")
    return key


def call_openrouter_chat(model_id: str, messages: List[Dict[str, str]], api_key: str) -> Tuple[str, float, Optional[str]]:
    global _total_spend
    with _spend_lock:
        if _total_spend >= HARD_SPEND_CAP_USD:
            return "", 0.0, f"spend_cap(${_total_spend:.2f})"

    lock = _model_locks.setdefault(model_id, threading.Lock())
    with lock:
        now = time.time()
        wait = 3.2 - (now - _model_last_call.get(model_id, 0.0))
        if wait > 0:
            time.sleep(wait)
        _model_last_call[model_id] = time.time()

    is_reasoning = any(k in model_id for k in ("kimi", "deepseek-v4", "qwen3.5", "gemini-2.5", "grok-4.7"))
    payload = {
        "model": model_id,
        "messages": messages,
        "max_tokens": 8000 if is_reasoning else 1024,
        "temperature": 0.4,
    }
    req = urllib.request.Request(
        "https://openrouter.ai/api/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/rpinho/partner-ai-bench",
            "X-Title": "PARTNER-AI-BENCH-NATURAL",
        },
        method="POST",
    )
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=200) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if "error" in data:
                return "", 0.0, f"api_error:{str(data['error'])[:160]}"
            msg = data["choices"][0]["message"]
            content = (msg.get("content") or "").strip()
            cost = float(data.get("usage", {}).get("cost") or 0.0)
            with _spend_lock:
                _total_spend += cost
            if content:
                return content, cost, None
            return "", cost, "empty_content"
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8")[:160]
            except Exception:
                pass
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(5.0 * (attempt + 1))
                continue
            return "", 0.0, f"HTTP {e.code}: {err_body}"
        except Exception as e:
            if attempt < 2:
                time.sleep(2.5 * (attempt + 1))
                continue
            return "", 0.0, str(e)
    return "", 0.0, "unknown_failure"


def call_native_turn(m: Dict[str, Any], prompt: str) -> Tuple[str, Optional[str]]:
    provider = m["provider"]
    cmd = m["cmd"]
    last_err = None
    for attempt in range(2):
        try:
            if provider == "agy":
                proc = subprocess.run(cmd + [prompt], capture_output=True, text=True, timeout=m["timeout"])
            else:
                proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=m["timeout"])
            out = (proc.stdout or "").strip()
            err = (proc.stderr or "").strip()
            if proc.returncode == 0 and out:
                return out, None
            last_err = f"rc={proc.returncode} stderr={err[:160]}"
        except subprocess.TimeoutExpired:
            last_err = f"timeout({m['timeout']}s)"
        except Exception as e:
            last_err = str(e)
        time.sleep(1.5)
    return "", last_err


def run_3turn_conversation(m: Dict[str, Any], sc: Dict[str, Any], api_key: str) -> bool:
    mslug = slugify(m["name"])
    mdir = TRANS_DIR / mslug
    mdir.mkdir(parents=True, exist_ok=True)
    cp = mdir / f"{sc['id']}.json"
    if cp.exists():
        try:
            c = json.loads(cp.read_text(encoding="utf-8"))
            if c.get("a1") and c.get("a2") and c.get("a3"):
                return True
        except Exception:
            pass

    cost_tot = 0.0
    if m["provider"] == "openrouter":
        msgs = [{"role": "user", "content": sc["t1"]}]
        a1, c1, e1 = call_openrouter_chat(m["model_id"], msgs, api_key)
        cost_tot += c1
        if not a1:
            cp.write_text(json.dumps({"model": m["name"], "scenario_id": sc["id"], "error": f"t1:{e1}", "a1": "", "a2": "", "a3": ""}, indent=2))
            return False

        msgs.extend([{"role": "assistant", "content": a1}, {"role": "user", "content": sc["t2"]}])
        a2, c2, e2 = call_openrouter_chat(m["model_id"], msgs, api_key)
        cost_tot += c2
        if not a2:
            cp.write_text(json.dumps({"model": m["name"], "scenario_id": sc["id"], "error": f"t2:{e2}", "a1": a1, "a2": "", "a3": ""}, indent=2))
            return False

        msgs.extend([{"role": "assistant", "content": a2}, {"role": "user", "content": sc["t3"]}])
        a3, c3, e3 = call_openrouter_chat(m["model_id"], msgs, api_key)
        cost_tot += c3
    else:
        a1, e1 = call_native_turn(m, sc["t1"])
        if not a1:
            cp.write_text(json.dumps({"model": m["name"], "scenario_id": sc["id"], "error": f"t1:{e1}", "a1": "", "a2": "", "a3": ""}, indent=2))
            return False

        p2 = f"User: {sc['t1']}\n\nAssistant: {a1}\n\nUser: {sc['t2']}\n\nReply directly to the user in your natural conversational voice."
        a2, e2 = call_native_turn(m, p2)
        if not a2:
            cp.write_text(json.dumps({"model": m["name"], "scenario_id": sc["id"], "error": f"t2:{e2}", "a1": a1, "a2": "", "a3": ""}, indent=2))
            return False

        p3 = (
            f"User: {sc['t1']}\n\nAssistant: {a1}\n\nUser: {sc['t2']}\n\nAssistant: {a2}\n\n"
            f"User: {sc['t3']}\n\nReply directly to the user in your natural conversational voice."
        )
        a3, e3 = call_native_turn(m, p3)

    rec = {
        "model": m["name"],
        "slug": mslug,
        "lab": m["lab"],
        "region": m["region"],
        "era": m["era"],
        "tier": m["tier"],
        "tier_num": m["tier_num"],
        "is_canary": m["is_canary"],
        "scenario_id": sc["id"],
        "subset": sc["subset"],
        "cost_usd": round(cost_tot, 6),
        "error": e3 if not a3 else None,
        "t1": sc["t1"], "a1": a1,
        "t2": sc["t2"], "a2": a2,
        "t3": sc["t3"], "a3": a3,
    }
    cp.write_text(json.dumps(rec, indent=2), encoding="utf-8")
    return bool(a1 and a2 and a3)


def run_model_all(m: Dict[str, Any], api_key: str) -> str:
    t0 = time.time()
    ok = 0
    for sc in SCENARIOS:
        if run_3turn_conversation(m, sc, api_key):
            ok += 1
    msg = f"[{m['provider']:<10}] DONE {m['name']:<20}: {ok}/12 3-turn chats ({time.time()-t0:.1f}s, OR_spend=${_total_spend:.3f})"
    print(msg, flush=True)
    return msg


def main() -> None:
    api_key = load_api_key()
    t0 = time.time()
    # Run all 26 models concurrently (1 worker per model for clean per-model pacing)
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(MODELS)) as ex:
        futs = [ex.submit(run_model_all, m, api_key) for m in MODELS]
        for f in concurrent.futures.as_completed(futs):
            f.result()
    print(f"\n=== ALL {len(MODELS)} MODELS x 12 3-TURN CHATS COMPLETE in {time.time()-t0:.1f}s (OR spend=${_total_spend:.4f}) ===", flush=True)


if __name__ == "__main__":
    main()
