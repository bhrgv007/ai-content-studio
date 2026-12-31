"""Unified LLM Model Adapter supporting OpenRouter, OpenAI, Groq, Together, and self-hosted endpoints.

Keys are read from per-request user config (never stored on server) OR environment variables:
  OPENROUTER_API_KEY / OPENAI_API_KEY
  LLM_BASE_URL (default: https://openrouter.ai/api/v1)
  LLM_MODEL    (default: openai/gpt-4o-mini)
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "openai/gpt-4o-mini"

# Strict SSRF allowlist for outbound LLM requests. Override/extend via ALLOWED_LLM_HOSTS env var.
_DEFAULT_ALLOWED_HOSTS = {
    "openrouter.ai",
    "api.openai.com",
    "api.groq.com",
    "api.together.xyz",
    "generativelanguage.googleapis.com",
}


MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB cap on outbound LLM JSON responses


def validate_base_url(base_url: str) -> str:
    """Validate LLM base URL to block SSRF, plain HTTP, IP literals, userinfo, non-443 ports, and non-allowlisted hosts."""
    parsed = urllib.parse.urlparse((base_url or "").strip())
    if parsed.scheme.lower() != "https":
        raise ValueError("LLM base URL must use https://")
    if parsed.username or parsed.password:
        raise ValueError("LLM base URL must not contain embedded credentials.")
    if parsed.port not in (None, 443):
        raise ValueError("LLM base URL must use standard HTTPS port 443.")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host:
        raise ValueError("LLM base URL is missing a valid hostname.")
    if host in ("localhost", "127.0.0.1", "0.0.0.0"):
        raise ValueError("Local/loopback LLM hosts are blocked for security.")
    try:
        ipaddress.ip_address(host)
        raise ValueError("Raw IP literals are not allowed for LLM base URLs.")
    except ValueError as ip_err:
        if "not allowed" in str(ip_err):
            raise
    extra = {h.strip().lower() for h in os.environ.get("ALLOWED_LLM_HOSTS", "").split(",") if h.strip()}
    allowed = _DEFAULT_ALLOWED_HOSTS | extra
    if host not in allowed:
        raise ValueError(f"LLM host '{host}' is not in the allowlist ({', '.join(sorted(allowed))}).")
    return base_url.rstrip("/")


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

    url = f"{validate_base_url(cfg['base_url'])}/chat/completions"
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
    raw = None
    last_err: Optional[Exception] = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body_bytes = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(body_bytes) > MAX_RESPONSE_BYTES:
                    raise RuntimeError("LLM response exceeded 2 MB safety limit.")
                raw = json.loads(body_bytes.decode("utf-8"))
                break
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", errors="ignore")[:300]
            if cfg["api_key"] and cfg["api_key"] in detail:
                detail = detail.replace(cfg["api_key"], "[REDACTED]")
            last_err = RuntimeError(f"LLM API error ({err.code}): {detail}")
            if err.code in (429, 502, 503, 504) and attempt == 0:
                time.sleep(0.6)
                continue
            raise last_err from err
        except RuntimeError:
            raise
        except Exception as exc:
            msg = str(exc)
            if cfg["api_key"] and cfg["api_key"] in msg:
                msg = msg.replace(cfg["api_key"], "[REDACTED]")
            last_err = RuntimeError(f"LLM request failed: {msg}")
            if attempt == 0:
                time.sleep(0.4)
                continue
            raise last_err from exc
    if raw is None:
        raise last_err or RuntimeError("LLM request failed.")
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
