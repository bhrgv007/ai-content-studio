"""Unified LLM Model Adapter supporting OpenRouter, OpenAI, Groq, Together, and self-hosted endpoints.

Keys are read from per-request user config (never stored on server) OR environment variables:
  OPENROUTER_API_KEY / OPENAI_API_KEY
  LLM_BASE_URL (default: https://openrouter.ai/api/v1)
  LLM_MODEL    (default: openai/gpt-4o-mini)
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-4o-mini"


def resolve_llm_config(user_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    cfg = user_cfg or {}
    api_key = (
        str(cfg.get("api_key") or "").strip()
        or os.environ.get("OPENROUTER_API_KEY", "").strip()
        or os.environ.get("OPENAI_API_KEY", "").strip()
    )
    base_url = (
        str(cfg.get("base_url") or "").strip()
        or os.environ.get("LLM_BASE_URL", "").strip()
        or (DEFAULT_BASE_URL if os.environ.get("OPENROUTER_API_KEY") or not os.environ.get("OPENAI_API_KEY") else "https://api.openai.com/v1")
    ).rstrip("/")
    model = (
        str(cfg.get("model") or "").strip()
        or os.environ.get("LLM_MODEL", "").strip()
        or DEFAULT_MODEL
    )
    return {"api_key": api_key, "base_url": base_url, "model": model}


def chat_json(
    *,
    system_prompt: str,
    user_prompt: str,
    user_cfg: Optional[Dict[str, Any]] = None,
    timeout: int = 45,
) -> Dict[str, Any]:
    """Call any OpenAI/OpenRouter-compatible chat completions endpoint and parse JSON."""
    cfg = resolve_llm_config(user_cfg)
    if not cfg["api_key"]:
        raise ValueError(
            "No LLM API key configured. Open Model settings to enter an OpenRouter or OpenAI-compatible API key "
            "(or set OPENROUTER_API_KEY on the server)."
        )

    url = f"{cfg['base_url']}/chat/completions"
    payload = {
        "model": cfg["model"],
        "temperature": 0.4,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg['api_key']}",
    }
    if "openrouter.ai" in cfg["base_url"]:
        headers["HTTP-Referer"] = "https://ai-content-studio-two-woad.vercel.app"
        headers["X-Title"] = "AI Content Studio"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="ignore")[:300]
        raise RuntimeError(f"LLM API error ({err.code}): {detail}") from err
    except Exception as exc:
        raise RuntimeError(f"LLM request failed: {exc}") from exc
    latency_ms = round((time.monotonic() - t0) * 1000)
    usage = raw.get("usage") or {}
    telemetry = {
        "model": cfg["model"],
        "base_url": cfg["base_url"],
        "latency_ms": latency_ms,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "total_tokens": usage.get("total_tokens"),
    }

    choices = raw.get("choices") or []
    if not choices:
        raise RuntimeError("LLM returned no choices.")
    content = str(choices[0].get("message", {}).get("content", "")).strip()
    if not content:
        raise RuntimeError("LLM returned empty content.")

    # Strip optional markdown code fences before parsing JSON
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.I | re.S).strip()
    try:
        return {"model": cfg["model"], "base_url": cfg["base_url"], "telemetry": telemetry, "data": json.loads(cleaned)}
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", cleaned)
        if m:
            return {"model": cfg["model"], "base_url": cfg["base_url"], "telemetry": telemetry, "data": json.loads(m.group(0))}
        raise RuntimeError("LLM response was not valid JSON.")


def test_connection(user_cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    res = chat_json(
        system_prompt="Respond strictly with JSON: {\"ok\": true, \"message\": \"ready\"}",
        user_prompt="Ping",
        user_cfg=user_cfg,
        timeout=20,
    )
    return {"ok": True, "model": res["model"], "base_url": res["base_url"], "reply": res["data"]}
